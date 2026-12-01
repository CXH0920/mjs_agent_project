"""官方公告记录与百科快照管理。

- AnnouncementManager：公告 JSON 去重/持久化与状态机（pending → ready → applied）
- BaikeSnapshot：百科逐武将内容哈希快照（覆盖式，恒定大小）
"""

from __future__ import annotations

import logging
from datetime import date
from enum import Enum
from pathlib import Path

from pydantic import BaseModel, Field
from src.data.json_repository import atomic_write_text, preserve_corrupt_file
from src.data.manager import DEFAULT_DATA_DIR, DataManager

logger = logging.getLogger(__name__)

DEFAULT_ANNOUNCEMENTS_FILE = DEFAULT_DATA_DIR / "announcements.json"
DEFAULT_BAIKE_SNAPSHOT_FILE = DEFAULT_DATA_DIR / "baike_snapshot.json"


class AnnouncementStatus(str, Enum):
    """公告处理状态。"""

    PENDING = "pending"  # 待生效：公告已发布，百科尚未确认变更
    READY = "ready"  # 可更新：百科已确认变更
    APPLIED = "applied"  # 已处理：用户已完成武将数据更新


class HeroChange(BaseModel):
    """公告章节内解析出的武将变更。"""

    name: str
    change: str = "调整"
    known: bool = True


class Announcement(BaseModel):
    """一条公告记录。"""

    id: int = 0
    title: str
    content: str = ""
    url: str = ""
    publishdate: str = ""
    hero_related: bool = False
    matched_heroes: list[HeroChange] = Field(default_factory=list)
    # 已消费武将名（武将粒度更新：matched_heroes 全部消费完才置 APPLIED）
    applied_heroes: list[str] = Field(default_factory=list)
    content_missing: bool = False
    status: AnnouncementStatus = AnnouncementStatus.PENDING
    first_seen_at: str = Field(default_factory=lambda: date.today().isoformat())

    @staticmethod
    def stable_key(announcement: "Announcement") -> str:
        """以 URL 为主键（API 与回退模式均可稳定去重）。"""
        return announcement.url or f"id:{announcement.id}"


class AnnouncementManager(DataManager[Announcement]):
    """公告数据管理器 —— 负责公告 CRUD、去重合并与状态推进。"""

    def __init__(self, file_path: str | Path = DEFAULT_ANNOUNCEMENTS_FILE):
        super().__init__(file_path, Announcement)

    def _parse_items(self, data: object) -> dict:
        return self._parse_models(data, Announcement.stable_key)

    # ---------------------------------------------------------------
    # 查询
    # ---------------------------------------------------------------

    def list_announcements(self) -> list[Announcement]:
        """按发布时间倒序返回全部公告。"""
        return sorted(
            self.list_all(),
            key=lambda ann: (ann.publishdate, ann.id),
            reverse=True,
        )

    def pending_count(self) -> int:
        return sum(1 for ann in self.list_all() if ann.status is AnnouncementStatus.PENDING)

    def ready_count(self) -> int:
        return sum(1 for ann in self.list_all() if ann.status is AnnouncementStatus.READY)

    # ---------------------------------------------------------------
    # 合并与状态推进
    # ---------------------------------------------------------------

    def merge_new(self, items: list[dict], baseline: bool = False) -> list[Announcement]:
        """合并新公告并返回新增列表。

        baseline=True 表示首次运行的历史基线：只记录、不提醒（状态置 applied）。
        非武将相关公告直接置 applied，避免长期停留在“待生效”。
        """
        new_announcements = []
        added = False
        with self._lock:
            snapshot = self.snapshot_items()
            for index, raw in enumerate(items):
                try:
                    announcement = Announcement.model_validate(raw)
                except Exception as error:
                    # 外部爬虫产出不可信：单条坏记录跳过并记 issue，不中断整批
                    # （与 DataManager._parse_models 的逐条容错约定一致）。
                    # from_disk=False：坏的是外部输入而非磁盘文件，不触发留底
                    self._record_issue("error", "invalid_record", str(error), index, from_disk=False)
                    continue
                if baseline or not announcement.hero_related:
                    announcement.status = AnnouncementStatus.APPLIED
                key = Announcement.stable_key(announcement)
                if key in self._items:
                    continue
                self._items[key] = announcement
                added = True
                if not baseline:
                    new_announcements.append(announcement)
            if added:
                try:
                    self.save()
                except Exception:
                    # 写盘失败回滚内存（VUL-B4-002）：UI 报"失败"后内存必须与
                    # 磁盘一致，否则下次任意保存会把未经确认的合并固化
                    self.restore_items(snapshot)
                    raise
        return new_announcements

    def mark_ready_if_updated(self, diff: dict, current_names: set[str] | None = None) -> bool:
        """公告提及的武将名与百科 diff 变更集匹配时，pending → ready。

        current_names 为当前百科武将名全集：公告的新增武将已全部落地百科时
        也提升，兜底基线快照已包含目标武将导致 diff 检测不到的场景
        （如基线用已手动采集的本地数据初始化）。
        有武将章节但一个名字都没解析出的 pending 公告没有可等的变更、也没有
        可消费的对象，直接收口为 applied——否则永远停在待生效，横幅常驻。
        """
        changed_names: set[str] = set()
        for group in ("added", "modified", "removed"):
            for entry in diff.get(group) or []:
                name = entry.get("name")
                if name:
                    changed_names.add(name)
        changed = False
        with self._lock:
            for announcement in list(self._items.values()):
                if announcement.status is not AnnouncementStatus.PENDING:
                    continue
                matched = list(announcement.matched_heroes)
                if not matched:
                    announcement.status = AnnouncementStatus.APPLIED
                    changed = True
                    continue
                matched_names = {change.name for change in matched}
                if matched_names & changed_names:
                    announcement.status = AnnouncementStatus.READY
                    changed = True
                    continue
                new_names = {change.name for change in matched if change.change == "新增"}
                if new_names and current_names is not None and new_names <= current_names:
                    announcement.status = AnnouncementStatus.READY
                    changed = True
            if changed:
                self.save()
        return changed

    def mark_applied(self, hero_names: set[str]) -> None:
        """采集完成后消费 ready 公告；pending 公告保留待百科确认。

        pending 公告可能仍处于百科滞后窗口（采集子进程成功不代表数据已落地），
        此时推进为终态会永久吞掉公告，故仅在百科已确认（ready）时推进。
        按武将消费——只记录名单内武将，公告提及的武将全部消费完才置
        APPLIED，否则保持 READY（用户跳过的武将下次检查仍会提示）。
        """
        changed = False
        with self._lock:
            for announcement in list(self._items.values()):
                if announcement.status is not AnnouncementStatus.READY:
                    continue
                matched_names = {change.name for change in announcement.matched_heroes}
                consumed = matched_names & hero_names
                if consumed:
                    announcement.applied_heroes = sorted(
                        set(announcement.applied_heroes) | consumed
                    )
                    changed = True
                # 无提及武将的 READY 公告无可跳过对象，直接整条消费
                if not matched_names or matched_names <= set(announcement.applied_heroes):
                    announcement.status = AnnouncementStatus.APPLIED
                    changed = True
            if changed:
                self.save()


# ============================================================
# 百科快照
# ============================================================


class BaikeHeroEntry(BaseModel):
    """单个武将的百科内容快照。"""

    name: str = ""
    hash: str = ""


class BaikeSnapshot(BaseModel):
    """百科全部武将的内容哈希快照（覆盖式保存）。"""

    checked_at: str = ""
    heroes: dict[str, BaikeHeroEntry] = Field(default_factory=dict)


def load_baike_snapshot(path: str | Path | None = None) -> BaikeSnapshot:
    """读取百科快照；文件缺失或损坏时返回空快照（由调用方重建基线）。"""
    snapshot_path = Path(path or DEFAULT_BAIKE_SNAPSHOT_FILE)
    if not snapshot_path.exists():
        return BaikeSnapshot()
    try:
        return BaikeSnapshot.model_validate_json(snapshot_path.read_text(encoding="utf-8"))
    except Exception:
        # 损坏时按原字节留底：调用方会把空快照当"首次启用"重建基线并覆盖写回，
        # 没有这份副本损坏前的官网基线就不可逆丢失（card_sync_store 同模式）
        preserve_corrupt_file(snapshot_path)
        logger.warning("百科快照解析失败，将重建基线: %s", snapshot_path)
        return BaikeSnapshot()


def save_baike_snapshot(snapshot: BaikeSnapshot, path: str | Path | None = None) -> None:
    """原子写入百科快照（UTF-8 无 BOM、LF）。

    统一走 json_repository 原子写：mkstemp 唯一名防并发保存互相覆盖，
    fsync 防断电留下半截文件。
    """
    snapshot_path = Path(path or DEFAULT_BAIKE_SNAPSHOT_FILE)
    atomic_write_text(snapshot_path, snapshot.model_dump_json(indent=2) + "\n")