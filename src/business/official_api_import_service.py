"""官网榜单接口导入编排：拉取 → 名称校验 → 覆盖正式 CSV → 跨仓储联动。

与图片导入（OfficialDataImportService）产出同一组正式榜单 CSV，下游零感知。
数据同源同期，故先全量校验再落盘：任一门禁不过即不写任何文件。
"""

from __future__ import annotations

import csv
import io
import logging
import threading

from PySide6.QtCore import QObject, Signal
from src.business.recognition.name_resolution import HeroNameResolver
from src.config.atomic_write import atomic_write_text
from src.config.env import runtime_data_dir
from src.data.json_repository import snapshot_to_backups
from src.data.recommendation_index_repository import notify_official_outputs_written
from src.ocr.official_board_parser import LAYOUTS
from src.scraper.official_source.hero_ranking import (
    BOARD_TITLES_BY_MODE,
    fetch_latest_hero_rankings,
)

logger = logging.getLogger(__name__)

# 官网板块名 → 图片导入 key；输出文件名与列头取 LAYOUTS[key]（与图片导入同一事实源）
IMPORT_KEYS_BY_MODE = {"楚汉争霸": "2v2", "巅峰楚汉": "peak", "武将放逐": "exile"}


def _write_official_csv(output_name: str, fieldnames: list[str], rows: list[dict]) -> None:
    """覆盖正式榜单 CSV：写前快照旧数据，整体序列化后原子写。

    与图片导入 OfficialDataImportService._write_official_csv 同纪律；该方法为
    OCR 导入服务私有且该文件行数预算已满，故此处自带而非抽共享函数。
    """
    path = runtime_data_dir() / output_name
    snapshot_to_backups(path)
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=fieldnames, lineterminator="\n")
    writer.writeheader()
    writer.writerows(rows)
    atomic_write_text(path, buffer.getvalue())


def build_outputs(
    rankings: list[dict],
) -> tuple[dict[str, dict[str, dict]], dict[str, dict[str, int]]]:
    """官网榜单 → ({导入 key: {文件名: {"columns", "records"}}}, {导入 key: {榜单标题: 条数}})。

    records 与图片导入同构：胜率格式化为 xx.xx%，出场/放逐榜只有排名与武将。
    按导入 key 分组是为了写盘后逐组联动（见 _do_import）。
    """
    by_mode = {mode["mode_name"]: mode for mode in rankings}
    groups: dict[str, dict[str, dict]] = {}
    counts: dict[str, dict[str, int]] = {}
    for mode_name, key in IMPORT_KEYS_BY_MODE.items():
        layout = LAYOUTS[key]
        # 官网榜单标题与图片版式的面板按下标配对：面板 0 为胜率/放逐榜，面板 1 为
        # 出场榜（放逐榜两栏合写同一文件，版式里只有 1 个榜单标题，zip 随短侧结束）
        groups[key] = {}
        counts[key] = {}
        for title, output_name, columns in zip(
            BOARD_TITLES_BY_MODE[mode_name], layout.output_names, layout.columns, strict=False,
        ):
            records = []
            for row in by_mode[mode_name]["boards"][title]:
                record = {"排名": row["rank"], "武将": row["name"]}
                if "胜率" in columns:
                    record["胜率"] = f"{row['rate'] * 100:.2f}%"
                records.append(record)
            groups[key][output_name] = {"columns": list(columns), "records": records}
            counts[key][title] = len(records)
    return groups, counts


class OfficialApiImportService(QObject):
    """官网榜单接口导入：后台线程完成拉取、校验、写盘与联动，结果经信号回 GUI 线程。"""

    progress = Signal(str)
    completed = Signal(object)  # {"period_ranges": list[str], "counts": {导入 key: {榜单标题: 条数}}}
    failed = Signal(str)

    def __init__(self, name_resolver: HeroNameResolver | None = None, parent=None) -> None:
        super().__init__(parent)
        self._name_resolver = name_resolver
        self._thread: threading.Thread | None = None

    @property
    def is_busy(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def import_latest(self) -> bool:
        """后台执行一次官网榜单导入；返回 False 表示上一轮仍在执行（由调用方提示）。"""
        if self.is_busy:
            logger.warning("官网榜单导入正在进行，忽略重复请求")
            return False
        self._thread = threading.Thread(target=self._run_import, daemon=True)
        self._thread.start()
        return True

    def _run_import(self) -> None:
        """线程体：结果只经信号发出，由 GUI 线程消费。"""
        try:
            summary = self._do_import()
        except Exception as exc:
            logger.exception("官网榜单导入失败")
            # 接口/写盘错误（RuntimeError）与校验错误（ValueError）自带可操作文案；
            # 其余未预期错误只给兜底提示，细节看日志
            detail = (
                str(exc) if isinstance(exc, (ValueError, RuntimeError))
                else "官网榜单导入发生未预期错误，详见日志"
            )
            self.failed.emit(detail)
            return
        self.completed.emit(summary)

    def _do_import(self) -> dict:
        """同步执行一次导入；写盘前任一步失败都不留任何改动。"""
        self.progress.emit("正在从官网获取榜单...")
        rankings = fetch_latest_hero_rankings()
        self.progress.emit("正在校验武将名称...")
        groups, counts = build_outputs(rankings)
        outputs = {name: batch for group in groups.values() for name, batch in group.items()}
        # 词表按次加载而非启动时快照：同一会话内经公告检查更新武将后，无需重启即可通过门禁
        errors = (self._name_resolver or HeroNameResolver()).validate_output_names(outputs)
        if errors:
            message = "官网榜单名称校验失败：" + "；".join(errors)
            if any("存在未确认武将" in error for error in errors):
                message += "。请先通过「检查公告更新」同步武将数据后重试"
            raise ValueError(message)
        self.progress.emit("正在写入榜单文件...")
        written: list[str] = []
        try:
            for group in groups.values():
                for output_name, batch in group.items():
                    _write_official_csv(output_name, batch["columns"], batch["records"])
                    written.append(output_name)
                # 逐组联动，与图片导入各组落盘后各自通知一致：notify 以「本次输出不含
                # 巅峰赛胜率榜」判定是否标记待重建，五份文件合并成一次调用会漏标
                notify_official_outputs_written(group)
        except OSError as exc:
            # 各文件即写即生效、已写完的组联动已触发：报错明示已/未更新文件，重试即可补齐
            unwritten = [name for name in outputs if name not in written]
            hint = "，文件可能正被其他程序占用" if isinstance(exc, PermissionError) else ""
            raise RuntimeError(
                f"榜单写入失败{hint}：{exc}\n\n注意：{'、'.join(written) or '无'} 已更新；"
                f"{'、'.join(unwritten)} 未更新，重试即可补齐。"
            ) from exc
        logger.info(
            "官网榜单导入完成: %d 份文件 %d 条",
            len(outputs), sum(len(batch["records"]) for batch in outputs.values()),
        )
        return {
            "period_ranges": list(dict.fromkeys(mode["period_range"] for mode in rankings)),
            "counts": counts,
        }
