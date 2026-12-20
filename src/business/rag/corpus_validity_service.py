# -*- coding: utf-8 -*-
"""语料有效性判定（武将攻略 / 组合语料）：待判定推导、判定证据装配与人工判定写回。

攻略与配队内容按历史版本撰写，武将调整后是否仍有效由人工确认：
- 待判定是运行时推导、不落盘——某武将在条目「基线日期」之后出现官方调整即待判定。
  基线 = 内容基线（攻略块 as_of / 配对 pub_date，缺省 CORPUS_BASE_DATE）与最近一次
  人工判定日期的较晚者；判「失效」是终态，之后的调整不再触发，只能人工翻案；
- 人工判定写在语料块的 validity 字段并绑定正文指纹：重建后文本未变沿用、变了作废
  （build 脚本经 hero_timeline.stamp_guide_block / stamp_combo_block 沿用）。失效同时
  写 is_current=false，复用检索层既有的版本过滤排除注入；
- 登场「新增」事件不触发待判定（hero_timeline.adjustments_after）；
- 只改标点 / 空白的措辞级调整同样不触发（hero_timeline.is_wording_only），单列在
  条目的 exempt_changes 里，供判定页说明「另有几次调整已自动豁免」。

纯函数、无 Qt：判定页（corpus_validity_dialog）与审计横幅（audit_service）共用。
"""

from __future__ import annotations

import json
import logging
import threading
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from src.data.hero_timeline import (
    CORPUS_BASE_DATE,
    VERDICTS,
    adjustments_after,
    block_validity,
    combo_content_md5,
    guide_content_md5,
    load_timeline,
    split_wording_only,
    stamp_validity,
)
from src.data.json_repository import atomic_write_json, snapshot_to_backups

logger = logging.getLogger(__name__)

KIND_GUIDE = "guide"
KIND_COMBO = "combo"
# 判定对象语料：kind → 语料文件名（data/rag_corpus 下）
CORPUS_FILES = {KIND_GUIDE: "武将攻略RAG语料.json", KIND_COMBO: "组合RAG语料.json"}

STATUS_PENDING = "pending"
STATUS_VALID = "valid"
STATUS_INVALID = "invalid"

# 人工判定结论（写入块 validity.verdict）
VERDICT_VALID, VERDICT_INVALID = VERDICTS

# AI 预判结论（Prejudgment.verdict）：不影响 / 可能影响 / 预判失败
PREJUDGE_NO_IMPACT, PREJUDGE_IMPACT, PREJUDGE_FAILED = "no_impact", "impact", "failed"
PREJUDGE_VERDICTS = (PREJUDGE_NO_IMPACT, PREJUDGE_IMPACT, PREJUDGE_FAILED)

# 语料读-改-写进程内互斥（Windows 下 os.replace 与并发读同文件会 PermissionError）
_VALIDITY_LOCK = threading.RLock()


@dataclass(frozen=True)
class ValidityChange:
    """触发待判定的一次官方调整；skills 为各技能的修改前/后文本或文字说明。"""

    hero: str
    date: str
    change_type: str
    title: str
    ref: str
    note: str = ""
    skills: tuple[dict, ...] = ()


@dataclass(frozen=True)
class ValidityBlock:
    """判定单元内的一个语料块（只读视图）。"""

    block_id: str
    label: str
    text: str
    status: str  # pending / valid / invalid
    baseline: str  # 内容基线：攻略块 as_of / 配对 pub_date（缺省 CORPUS_BASE_DATE）
    verdict: str  # 仍绑定于正文的人工判定；未判定或已作废为空串
    reviewed_at: str = ""
    note: str = ""
    staleness_reason: str = ""
    staleness_hint: str = ""


@dataclass(frozen=True)
class ValidityUnit:
    """判定单元：攻略按武将组、配队按武将对（含按曲拆的 _1..4 块）。"""

    kind: str
    label: str  # 清单展示名：攻略=武将名；配队="A + B"（武将名排序）
    heroes: tuple[str, ...]
    blocks: tuple[ValidityBlock, ...]
    status: str
    baseline: str  # 组内最早的内容基线
    last_change: str  # 触发待判定的最近调整日期；无触发为空串
    changes: tuple[ValidityChange, ...]
    reviewed_at: str = ""  # 组内全部块绑定同一判定时的判定日期，否则为空
    note: str = ""
    meta: dict = field(default_factory=dict)  # 配队附带信息：pub_date / bv / source_md
    exempt_changes: tuple[ValidityChange, ...] = ()  # 基线后的措辞级调整：已自动豁免，只作说明


@dataclass(frozen=True)
class Prejudgment:
    """一名武将的 AI 预判：不影响 / 可能影响（点名条目）/ 预判失败。

    只是建议，绝不自动改判定；由 validity_prejudge_service 写入本地缓存，
    判定页重读快照时挂到武将行上。
    """

    verdict: str
    affected: tuple[str, ...] = ()  # 被点名的条目名称（只含该武将名下确实存在的条目）
    reason: str = ""
    model: str = ""
    judged_at: str = ""
    truncated: int = 0  # 预判时超长只取了开头的语料块数：结论没有看全正文，不进批量


@dataclass(frozen=True)
class HeroGroup:
    """按被调整武将归并的待判定单元：一名武将的调整触发的全部条目一起看。

    清单区的读取接口与 ValidityUnit 对齐（label / heroes / status / blocks），
    「按武将」行直接复用清单的筛选与搜索。
    """

    hero: str
    units: tuple[ValidityUnit, ...]  # 该武将的调整触发的待判定单元（清单序）
    changes: tuple[ValidityChange, ...]  # 该武将的调整：证据在武将详情只展示一次
    status: str = field(default=STATUS_PENDING, init=False)
    prejudge: Prejudgment | None = None  # 仍对得上依据指纹的 AI 预判；没有为 None

    @property
    def label(self) -> str:
        return self.hero

    @property
    def heroes(self) -> tuple[str, ...]:
        return (self.hero,)

    @property
    def blocks(self) -> tuple[ValidityBlock, ...]:
        return tuple(block for unit in self.units for block in unit.blocks)

    @property
    def last_change(self) -> str:
        """该武将最近一次调整日期（清单排序依据）。"""
        return max((change.date for change in self.changes), default="")

    @property
    def whole(self) -> tuple[ValidityUnit, ...]:
        """只由该武将的调整触发的单元：可整将判定有效。"""
        return tuple(unit for unit in self.units
                     if all(change.hero == self.hero for change in unit.changes))

    @property
    def mixed(self) -> tuple[ValidityUnit, ...]:
        """另有其他武将的调整触发的单元：整将判定不覆盖，需逐条确认。"""
        return tuple(unit for unit in self.units if unit not in self.whole)

    @property
    def clean(self) -> bool:
        """AI 预判不影响、没有点名条目、正文也都看全了：这名武将可进跨武将的「全部判有效」。"""
        return (self.prejudge is not None and self.prejudge.verdict == PREJUDGE_NO_IMPACT
                and not self.prejudge.affected and not self.prejudge.truncated)


# ---------------------------------------------------------------
# 读取与推导
# ---------------------------------------------------------------


def _read_blocks(path: Path) -> list[dict]:
    """读语料块；缺失/损坏按空处理并告警（审计每次刷新都会走到这里，不能抛）。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError) as error:  # ValueError 覆盖 JSONDecodeError / UnicodeDecodeError
        logger.warning("语料读取失败，有效性判定按空处理 %s: %s", path, error)
        return []
    return [block for block in data if isinstance(block, dict)] if isinstance(data, list) else []


def _content_baseline(block: dict, kind: str) -> str:
    """内容基线：攻略块取版本基线 as_of；配对取视频发布日期，无视频来源取 CORPUS_BASE_DATE。"""
    if kind == KIND_GUIDE:
        return str(block.get("as_of") or CORPUS_BASE_DATE)
    return str(block.get("pub_date") or CORPUS_BASE_DATE)


def _assess(block: dict, heroes: list[str], kind: str,
            events_by_hero: dict[str, list[dict]]) -> tuple[str, str, list[dict], list[dict]]:
    """块状态与触发事件（与 hero_timeline.stamp_guide_block 同规），返回
    (状态, 内容基线, 触发事件, 措辞级调整)。

    判失效的块恒为失效；其余块以「内容基线与最近有效判定日期的较晚者」为基线，
    任一相关武将在基线之后有调整即待判定。只改标点 / 空白的措辞级调整不作依据
    （与 adjustments_after 的默认口径一致），单列出来供判定页留痕。
    """
    baseline = _content_baseline(block, kind)
    validity = block_validity(block)
    if validity:
        if validity["verdict"] == "invalid":
            return STATUS_INVALID, baseline, [], []
        baseline = max(baseline, str(validity.get("reviewed_at") or ""))
    after = [event for hero in heroes for event in events_by_hero.get(hero, ())
             if str(event.get("date") or "") > baseline]
    triggers, exempt = split_wording_only(after)
    return (STATUS_PENDING if triggers else STATUS_VALID), baseline, triggers, exempt


def _block_view(block: dict, kind: str, status: str, baseline: str,
                validity: dict | None) -> ValidityBlock:
    if kind == KIND_GUIDE:
        label = str(block.get("section") or "")
        text = str(block.get("text") or "")
    else:
        label = str(block.get("song") or block.get("source_md") or "配对亮点")
        parts = []
        if block.get("highlight"):
            parts.append(f"亮点：{block['highlight']}")
        if block.get("mechanism"):
            parts.append(str(block["mechanism"]))
        text = "\n".join(parts)
    return ValidityBlock(
        block_id=str(block.get("block_id") or ""), label=label, text=text,
        status=status, baseline=baseline,
        verdict=str(validity["verdict"]) if validity else "",
        reviewed_at=str(validity.get("reviewed_at") or "") if validity else "",
        note=str(validity.get("note") or "") if validity else "",
        staleness_reason=str(block.get("staleness_reason") or ""),
        staleness_hint=str(block.get("staleness_hint") or ""),
    )


def _change_view(event: dict) -> ValidityChange:
    """时间轴事件 → 判定证据。公告来源的技能条目带修改前/后全文；A 类快照只有文字说明。"""
    skills: list[dict] = []
    for entry in event.get("skills") or []:
        if isinstance(entry, dict):
            skill = {"skill": str(entry.get("skill") or "").strip(),
                     "before": str(entry.get("before") or ""),
                     "after": str(entry.get("after") or ""),
                     "note": str(entry.get("change") or "")}
        else:  # 新增类的登场技能名列表等纯字符串条目
            skill = {"skill": str(entry or "").strip(), "before": "", "after": "", "note": ""}
        if any(skill.values()):
            skills.append(skill)
    return ValidityChange(
        hero=str(event.get("hero") or ""), date=str(event.get("date") or ""),
        change_type=str(event.get("change_type") or ""),
        title=str(event.get("announcement_title") or ""), ref=str(event.get("ref") or ""),
        note=str(event.get("note") or ""), skills=tuple(skills))


def _unique_events(group: list[tuple], column: int) -> list[dict]:
    """合并组内各块的第 column 列事件，按日期升序。

    同一武将的多个块被同一事件触发只列一次。
    """
    seen: set[int] = set()
    events: list[dict] = []
    for row in group:
        for event in row[column]:
            if id(event) not in seen:
                seen.add(id(event))
                events.append(event)
    events.sort(key=lambda event: (str(event.get("date") or ""), str(event.get("hero") or "")))
    return events


def _build_unit(kind: str, label: str, heroes: list[str],
                group: list[tuple[dict, ValidityBlock, list[dict], list[dict]]]) -> ValidityUnit:
    views = [view for _, view, _, _ in group]
    statuses = {view.status for view in views}
    if statuses == {STATUS_INVALID}:
        status = STATUS_INVALID
    else:
        status = STATUS_PENDING if STATUS_PENDING in statuses else STATUS_VALID
    changes = _unique_events(group, 2)
    # 组内全部块绑定同一判定才算已判定：文本变化使部分块判定作废时不算
    judged = (views[0] if all(view.verdict for view in views)
              and len({(view.verdict, view.reviewed_at) for view in views}) == 1 else None)
    meta: dict = {}
    if kind == KIND_COMBO:
        base = group[0][0]
        meta = {"pub_date": str(base.get("pub_date") or ""), "bv": str(base.get("bv") or ""),
                "source_md": str(base.get("source_md") or "")}
    return ValidityUnit(
        kind=kind, label=label, heroes=tuple(heroes), blocks=tuple(views), status=status,
        baseline=min(view.baseline for view in views),
        last_change=str(changes[-1].get("date") or "") if changes else "",
        changes=tuple(_change_view(event) for event in changes),
        reviewed_at=judged.reviewed_at if judged else "",
        note=next((view.note for view in views if view.note), "") if judged else "",
        meta=meta,
        exempt_changes=tuple(_change_view(event) for event in _unique_events(group, 3)),
    )


def _group_units(blocks: list[dict], kind: str,
                 events_by_hero: dict[str, list[dict]]) -> list[ValidityUnit]:
    groups: dict[tuple[str, ...], list[tuple[dict, ValidityBlock, list[dict], list[dict]]]] = {}
    for block in blocks:
        if kind == KIND_GUIDE:
            heroes = [str(block.get("hero") or "")]
        else:
            heroes = sorted({str(block.get("hero_a") or ""), str(block.get("hero_b") or "")})
        if not all(heroes):
            continue  # 畸形块（缺武将名）无从判定
        status, baseline, triggers, exempt = _assess(block, heroes, kind, events_by_hero)
        validity = block_validity(block)
        groups.setdefault(tuple(heroes), []).append(
            (block, _block_view(block, kind, status, baseline, validity), triggers, exempt))
    label_of = {heroes: " + ".join(heroes) if kind == KIND_COMBO else heroes[0]
                for heroes in groups}
    return [_build_unit(kind, label_of[heroes], list(heroes), group)
            for heroes, group in groups.items()]


def load_validity(root: Path) -> list[ValidityUnit]:
    """两份语料的全部判定单元（攻略武将组在前、配队武将对在后，各按语料内块序）。"""
    root = Path(root)
    timeline = load_timeline(root / "data" / "mjs_adjustments.json")
    events = [event for event in timeline.get("events") or [] if isinstance(event, dict)]
    # 措辞级调整一并取回：_assess 按基线筛出后与实质调整分列，不留痕就说不清为何不触发
    events_by_hero = {str(event.get("hero") or ""):
                      adjustments_after(str(event.get("hero") or ""), "", timeline,
                                        keep_wording_only=True) for event in events}
    units: list[ValidityUnit] = []
    for kind, file_name in CORPUS_FILES.items():
        units.extend(_group_units(_read_blocks(root / "data" / "rag_corpus" / file_name),
                                  kind, events_by_hero))
    return units


def pending_counts(units: list[ValidityUnit]) -> dict[str, int]:
    """各语料的待判定数（攻略=武将组数，配队=武将对数）。"""
    return {kind: sum(1 for unit in units if unit.kind == kind and unit.status == STATUS_PENDING)
            for kind in CORPUS_FILES}


def pending_validity(root: Path) -> dict[str, int]:
    """审计横幅用：当前待判定数。"""
    return pending_counts(load_validity(root))


def sort_units(units: Iterable[ValidityUnit]) -> list[ValidityUnit]:
    """待判定在前（最近调整越新越靠前），其余按名称。"""
    units = list(units)  # 调用方常传生成器：下面分两趟遍历，不能让第二趟拿到耗尽的迭代器
    pending = sorted((unit for unit in units if unit.status == STATUS_PENDING),
                     key=lambda unit: unit.last_change, reverse=True)
    rest = sorted((unit for unit in units if unit.status != STATUS_PENDING),
                  key=lambda unit: unit.label)
    return [*pending, *rest]


def _change_key(change: ValidityChange) -> tuple:
    """调整证据的取值键（skills 含字典、不可哈希）：同一武将的调整跨条目去重用。"""
    return (change.hero, change.date, change.change_type, change.title, change.ref, change.note,
            tuple((skill["skill"], skill["before"], skill["after"], skill["note"])
                  for skill in change.skills))


def group_units_by_hero(units: Iterable[ValidityUnit]) -> list[HeroGroup]:
    """待判定单元按被调整武将归并（最近调整越新越靠前，同日按武将名）。

    配队可能同时被两名武将的调整触发：该配对在两名武将名下都出现，但都只算
    「需逐条确认」，不进任何一方的整将判定范围。
    """
    members: dict[str, list[ValidityUnit]] = {}
    for unit in units:
        if unit.status == STATUS_PENDING:
            for hero in dict.fromkeys(change.hero for change in unit.changes):
                members.setdefault(hero, []).append(unit)
    groups: list[HeroGroup] = []
    for hero, owned in members.items():
        unique = {_change_key(change): change for unit in owned
                  for change in unit.changes if change.hero == hero}
        groups.append(HeroGroup(
            hero=hero, units=tuple(owned),
            changes=tuple(sorted(unique.values(), key=lambda change: change.date))))
    groups.sort(key=lambda group: group.hero)
    groups.sort(key=lambda group: group.last_change, reverse=True)
    return groups


# ---------------------------------------------------------------
# 判定写回
# ---------------------------------------------------------------


def _block_digest(block: dict, kind: str) -> str:
    return guide_content_md5(block) if kind == KIND_GUIDE else combo_content_md5(block)


def _load_targets(root: Path, units: Sequence[ValidityUnit]) -> list[tuple[Path, str, list, list]]:
    """按语料文件读盘并定位各单元的全部块：(语料路径, 语料类型, 整份语料, 待写块)。

    全部文件读完且各单元的块都在才返回：批量判定时某一单元的块找不到（语料在
    判定页打开期间被重建）整体中止，不会写了一半。
    """
    wanted: dict[str, set[str]] = {}
    for unit in units:
        wanted.setdefault(unit.kind, set()).update(block.block_id for block in unit.blocks)
    plans = []
    for kind, ids in wanted.items():
        path = root / "data" / "rag_corpus" / CORPUS_FILES[kind]
        try:
            blocks = json.loads(path.read_text(encoding="utf-8-sig"))
        except (OSError, ValueError) as error:
            raise OSError(f"语料读取失败，未写入判定: {path}（{error}）") from error
        if not isinstance(blocks, list):
            raise OSError(f"语料结构异常，未写入判定: {path}")
        targets = [block for block in blocks if isinstance(block, dict) and block.get("block_id") in ids]
        missing = ids - {block["block_id"] for block in targets}
        if missing:
            # 语料在判定页打开期间被重建、条目的块已不在：拒绝写入而不是写丢
            raise ValueError(f"语料中已找不到该条目的块（语料可能已重建），请关闭判定页后重试: {sorted(missing)}")
        plans.append((path, kind, blocks, targets))
    return plans


def judge_units(root: Path, units: Sequence[ValidityUnit], verdict: str, note: str,
                today: str) -> int:
    """把同一人工判定写到多个判定单元的全部块并原子落盘，返回检索版本戳发生变化的块数。

    写前把涉及的每个语料文件快照到同目录 backups/（语料出 git 后的唯一本地回滚点，
    快照失败即本次判定失败）；失败原样上抛，不留半写状态。validity 字段本身不进检索，
    只有 is_current 变化（失效排除 / 翻案恢复）才影响注入：此时作废进程内 Retriever
    单例——按武将召回与关键词兜底读的是内存块索引，不作废则要到重启应用才反映
    （向量检索路径另需重建向量索引，由调用方据返回值决定是否提示）。
    """
    if verdict not in VERDICTS:
        raise ValueError(f"未知判定结论: {verdict!r}")
    expected = "false" if verdict == VERDICT_INVALID else "true"
    total = 0
    with _VALIDITY_LOCK:
        for path, kind, blocks, targets in _load_targets(Path(root), units):
            changed = 0
            for block in targets:
                changed += str(block.get("is_current") or "true") != expected
                if not block.get("content_md5"):
                    block["content_md5"] = _block_digest(block, kind)
                validity = {"verdict": verdict, "reviewed_at": today, "note": note.strip(),
                            "content_md5": block["content_md5"]}
                block["validity"] = validity
                stamp_validity(block, validity)
            snapshot_to_backups(path)
            atomic_write_json(path, blocks, indent=1)
            logger.info("语料有效性判定已写入 %s: %s=%s（%d 块，检索版本戳变化 %d 块）",
                        path.name, "、".join(unit.label for unit in units if unit.kind == kind),
                        verdict, len(targets), changed)
            total += changed
    if total:
        _reset_retriever_cache()
    return total


def judge_validity(root: Path, unit: ValidityUnit, verdict: str, note: str,
                   today: str) -> int:
    """把人工判定写到单个判定单元的全部块；写盘约定与返回值见 judge_units。"""
    return judge_units(root, [unit], verdict, note, today)


def _reset_retriever_cache() -> None:
    from src.scraper.ai import rag_prompt  # noqa: PLC0415 — scraper 依赖较重，仅写盘后按需引入

    rag_prompt.reset_retriever()
