# -*- coding: utf-8 -*-
"""知识库维护 JSON 仓库公共基类与原子写工具。

统一四个维护仓库（专属牌/武将分类/装备属性/卡牌点数）的：
- 原子写盘（mkstemp + fsync + replace，失败清理临时文件）——工具本体已
  下沉 src/config/atomic_write.py（config 为最底层），此处保留同名转出口，
  存量调用方 import 路径不变；
- load 读取骨架（状态重置、异常分级、根结构校验由子类负责）；
- 写盘失败内存回滚（_snapshot/_restore/_save_or_rollback）。

此前各仓库各持一份 _atomic_json_write / _issue 副本（全库最多 7 份），
后续写盘改进只需改原子写工具模块。
"""

from __future__ import annotations

import json
import logging
import shutil
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from src.config.atomic_write import atomic_write_json, atomic_write_text  # noqa: F401 -- 转出口
from src.data.issues import DataIssue

logger = logging.getLogger(__name__)


def snapshot_to_backups(source: Path | str, *, keep: int = 10) -> Path | None:
    """写前把数据文件快照到同目录 backups/，同 stem 仅保留最近 keep 份。

    命名 {stem}-{时间戳}{suffix} 与数据管理服务的备份、
    diff_source_data.newest_backup() 的 glob 约定一致。轮转只清匹配
    {stem}-[0-9]* 的自动快照，corrupt-* 改名件与手工抢救文件
    （如 *_polluted_*）不匹配该模式，永不会被清理。
    源文件不存在时不产生快照（首次采集无需备份旧数据）。
    """
    source = Path(source)
    if not source.exists():
        return None
    backup_dir = source.parent / "backups"
    backup_dir.mkdir(parents=True, exist_ok=True)
    moment = datetime.now()
    backup_path = backup_dir / f"{source.stem}-{moment.strftime('%Y%m%d-%H%M%S-%f')}{source.suffix}"
    while backup_path.exists():
        # 时钟粒度约 1ms：同一时刻的第二次快照不能同名覆盖前一份，微秒位顺延（文件名仍按时间可排序）
        moment += timedelta(microseconds=1)
        backup_path = backup_dir / f"{source.stem}-{moment.strftime('%Y%m%d-%H%M%S-%f')}{source.suffix}"
    shutil.copy2(source, backup_path)

    snapshots = sorted(backup_dir.glob(f"{source.stem}-[0-9]*{source.suffix}"))
    if keep > 0 and len(snapshots) > keep:
        for stale in snapshots[: len(snapshots) - keep]:
            try:
                stale.unlink()
            except OSError as error:
                logger.warning("清理旧快照失败 %s: %s", stale, error)
    return backup_path


def preserve_corrupt_file(path: Path | str) -> bool:
    """解析失败时把坏文件按原字节留底到 backups/；返回是否留底成功。

    模块级容错读函数（hero_timeline / baike_ignore_store / card_sync_store）
    的公共保底：这些函数损坏时降级返回空数据，随后的覆盖式保存会把降级
    数据原子写回，没有这份副本"读不出来的数据"就升级成"不可逆丢失"
    （语义同 JsonRepository._read_root 内的坏文件保底）。
    """
    try:
        backup_path = snapshot_to_backups(path)
    except OSError as error:
        logger.error("坏文件保底副本失败 %s: %s", path, error)
        return False
    if backup_path is not None:
        logger.warning("已留存坏文件副本: %s", backup_path)
        return True
    return False


class JsonRepository:
    """JSON 文件可写仓库基类。

    子类职责：
    - __init__ 中先 super().__init__(file_path)，再初始化自身数据字段；
    - load() 用 _read_root() 取 (root, ok)，随后做根结构校验与逐条解析；
    - save() 构造 payload 后调 save_payload(payload)；
    - 需要"先改内存后写盘、失败回滚"的 CRUD 用 _snapshot/_restore/_save_or_rollback。

    锁纪律：_lock 仅保证单次 _read_root / save_payload 的 IO 互斥；CRUD
    序列（check-改内存-写盘）不默认持锁。调用方须保证仓储实例单线程访问；
    存在跨线程读者的仓储（如 CardRepository 被 CardSyncService 检查线程
    读）须在子类自行对读写方法包锁（RLock 可重入，嵌套 save_payload 无死锁）。
    """

    def __init__(self, file_path: str | Path) -> None:
        self.file_path = Path(file_path)
        self.load_issues: list[DataIssue] = []
        self.available = False
        self._corrupt_preserved = False
        self._lock = threading.RLock()

    # ---------------------------------------------------------------
    # 问题收集与日志
    # ---------------------------------------------------------------
    def _issue(self, severity: str, kind: str, message: str, index: int | None = None,
               key: object | None = None) -> None:
        self.load_issues.append(DataIssue(severity, kind, self.file_path, message, index, key))
        issue_logger = logging.getLogger(self.__class__.__module__)
        (issue_logger.warning if severity == "warning" else issue_logger.error)(
            "%s 数据问题 [%s] %s", self.__class__.__name__, kind, message)
        # 坏文件保底副本收敛点：逐条 ValidationError 与整体读失败同构——
        # 坏记录被跳过后任意一次保存都会把它永久覆盖掉，先按原字节留底；
        # 仅成功留底才置位，失败保持可重试
        if severity == "error" and not self._corrupt_preserved:
            self._corrupt_preserved = preserve_corrupt_file(self.file_path)

    # ---------------------------------------------------------------
    # 读盘骨架（加锁，防止与写盘并发）
    # ---------------------------------------------------------------
    def _read_root(self) -> tuple[Any | None, bool]:
        """重置加载状态并读取 JSON；返回 (root, 是否成功)。

        文件缺失 → warning（返回 False）；读取/解析失败 → error（返回 False）。
        """
        with self._lock:
            self.load_issues = []
            self.available = False
            self._corrupt_preserved = False
            try:
                with self.file_path.open("r", encoding="utf-8") as stream:
                    return json.load(stream), True
            except FileNotFoundError:
                self._issue("warning", "file_missing", "文件不存在")
                return None, False
            except (OSError, json.JSONDecodeError, UnicodeDecodeError) as error:
                self._issue("error", "file_read_error", str(error))
                return None, False

    # ---------------------------------------------------------------
    # 写盘（加锁 + 原子写）
    # ---------------------------------------------------------------
    def save_payload(self, payload: Any, indent: int = 2) -> None:
        with self._lock:
            # 加载完整性守卫：加载存在 error 说明内存库是残缺子集（坏记录已被
            # 跳过、原始字节已留底 backups/），继续覆盖保存会静默丢弃坏记录
            errors = [issue for issue in self.load_issues if issue.severity == "error"]
            if errors:
                raise RuntimeError(
                    f"数据文件 {self.file_path} 加载异常（{len(errors)} 条 error），"
                    "已禁止覆盖保存；请修复该文件、或用 backups/ 目录中的最近快照"
                    "复原后重启应用"
                )
            atomic_write_json(self.file_path, payload, indent=indent)

    # ---------------------------------------------------------------
    # 写盘失败回滚（子类实现快照语义）
    # ---------------------------------------------------------------
    def _snapshot(self) -> Any:
        """写前内存快照；子类按自身数据字段实现。"""
        raise NotImplementedError

    def _restore(self, snapshot: Any) -> None:
        """写盘失败时恢复内存到快照；子类按自身数据字段实现。"""
        raise NotImplementedError

    def _save_or_rollback(self, snapshot: Any) -> None:
        """保存；失败时恢复内存快照并重新抛出（避免"看似失败、实际已变"的脏状态）。"""
        try:
            self.save()
        except Exception:
            self._restore(snapshot)
            raise
