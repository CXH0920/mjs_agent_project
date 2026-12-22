# -*- coding: utf-8 -*-
"""知识库维护审计服务（audit_service.py）

为「知识库维护 → 语料状态」提供人工维护提示的结构化审计：
- audit_summary(): 汇总审计条目（AuditIssue 列表，供 UI 渲染与跳转）；
- collect_*(): 共享校验收集函数，scripts/rag_audit.py 与 audit_summary 共用，
  避免脚本侧与 UI 侧各维护一份校验逻辑。

校验规则（花色/点数/总张数/装备件数/细分类型/距离修正）以 src/data 各
repository 常量为单一事实源，不再在 UI/脚本层重复定义。
"""

from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass
from pathlib import Path

from src.business.rag.corpus_freshness import collect_stale_hero_corpus
from src.business.rag.corpus_validity_service import pending_validity
from src.business.rag.refinement_service import list_pending
from src.business.rag.rule_doc_triage_service import triage_backlog

logger = logging.getLogger(__name__)
from src.data.card_points_repository import (
    EXPECTED_TOTAL_CARDS,
    VALID_POINTS,
    VALID_SUITS,
)
from src.data.equip_attrs_repository import (
    EXPECTED_EQUIP_COUNT,
    VALID_DISTANCE_MODS,
    VALID_SUBTYPES,
)

CORPUS_DIR = "data/rag_corpus"

# 泛指/占位武将名（专属牌 hero 字段中不代表具体武将，校验与 UI 共用）
GENERIC_HERO_NAMES = frozenset({"通用", "—", "众多武将"})
# 时间轴缺失的风险文案；_audit_summary 据此把时间轴风险分流为两种条目（处置不同）
TIMELINE_MISSING_MESSAGE = "时间轴未初始化（缺少 data/mjs_adjustments.json）"


@dataclass(frozen=True)
class AuditIssue:
    """人工维护提示条目（结构化，供 UI 渲染跳转按钮）。

    - kind: 问题类型标识（unclassified_hero / unknown_hero / missing_settlement
      / bad_card_suit / bad_card_point / bad_equip_attrs 等）；
    - target_tab: 跳转目标一级页签名（空表示没有落点页签；动作由 UI 按 kind 给出）；
    - target: 定位数据，按 kind 解释（未归类武将名列表 / 专属牌 (category, name)
      / 牌名列表）。
    - severity: "warning"=一般待办；"error"=数据文件缺失/无法解析/结构非法或审计
      自身失败（角标标红，排在待办前）。
    - count: 待处理对象数（左栏角标用）；target 是结构化清单时取其长度，否则在
      产生条目处直接给出，界面不解析文案取数。
    """

    kind: str
    message: str
    severity: str = "warning"
    target_tab: str = ""
    target: object = None
    count: int | None = None


def _data_error(kind: str, message: str, target_tab: str) -> AuditIssue:
    """数据文件缺失 / 无法解析 / 结构非法：错误级（红），比一般待办更该先处理。"""
    return AuditIssue(kind=kind, message=message, target_tab=target_tab,
                      severity="error", count=1)


# ---------------------------------------------------------------------------
# 共享校验收集（audit_summary 与 scripts/rag_audit.py 共用）
# ---------------------------------------------------------------------------


def _maybe_int(value: object) -> int | None:
    """容错 int()：解析失败返回 None——审计对坏计数降级提示，不自身抛异常。"""
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def collect_card_points(payload: object) -> list[dict]:
    """卡牌点数源校验，返回 [{kind, message}]。

    kind: structure=缺 cards 数组 / total=总张数不符 / bad_suit=异常花色
    / bad_point=异常点数 / bad_row=记录非对象或计数非数值（跳过并提示）。
    """
    cards = payload.get("cards") if isinstance(payload, dict) else None
    if not isinstance(cards, list):
        return [{"kind": "structure", "message": "data/card_points.json 结构异常（缺少 cards 数组）"}]
    issues = []
    rows = [c for c in cards if isinstance(c, dict)]
    bad_row_count = len(cards) - len(rows)
    total = 0
    for c in rows:
        count = _maybe_int(c.get("count", 1) or 1)
        if count is None:
            count = 1
            bad_row_count += 1
        total += count
    bad_suits = sorted({c.get("name", "?") for c in rows if c.get("suit") not in VALID_SUITS})
    bad_points = sorted({c.get("name", "?") for c in rows if c.get("point") not in VALID_POINTS})
    if bad_row_count:
        issues.append({
            "kind": "bad_row",
            "message": f"卡牌点数 {bad_row_count} 条记录结构异常（非对象或计数非数值，已跳过）",
        })
    if total != EXPECTED_TOTAL_CARDS:
        issues.append({
            "kind": "total",
            "message": f"卡牌点数张数 {total} != 期望 {EXPECTED_TOTAL_CARDS}",
        })
    if bad_suits:
        issues.append({
            "kind": "bad_suit",
            "message": f"卡牌点数异常花色 {len(bad_suits)} 张：{'、'.join(bad_suits[:6])}",
        })
    if bad_points:
        issues.append({
            "kind": "bad_point",
            "message": f"卡牌点数异常点数 {len(bad_points)} 张：{'、'.join(bad_points[:6])}",
        })
    return issues


def collect_equip_attrs(equips: object) -> list[dict]:
    """装备属性源校验，返回 [{kind, message}]。

    kind: structure=非数组 / count=件数不符 / bad_subtype=细分类型异常
    / bad_distance=距离修正异常 / bad_row=记录非对象（跳过并提示）。
    """
    if not isinstance(equips, list):
        return [{"kind": "structure", "message": "data/equip_attrs.json 结构异常（应为数组）"}]
    issues = []
    if len(equips) != EXPECTED_EQUIP_COUNT:
        issues.append({
            "kind": "count",
            "message": f"装备属性件数 {len(equips)} != 期望 {EXPECTED_EQUIP_COUNT}",
        })
    bad_rows = [item for item in equips if not isinstance(item, dict)]
    if bad_rows:
        issues.append({
            "kind": "bad_row",
            "message": f"装备属性 {len(bad_rows)} 条记录结构异常（非对象，已跳过）",
        })
    for item in equips:
        if not isinstance(item, dict):
            continue
        if item.get("subtype") not in VALID_SUBTYPES:
            issues.append({
                "kind": "bad_subtype",
                "message": f"装备 {item.get('name', '?')} 细分类型异常：{item.get('subtype')!r}",
            })
        if item.get("distance_mod") not in VALID_DISTANCE_MODS:
            issues.append({
                "kind": "bad_distance",
                "message": f"装备 {item.get('name', '?')} 距离修正异常：{item.get('distance_mod')!r}",
            })
    return issues


def collect_missing_settlements(specials: list) -> list[dict]:
    """专属牌/战法牌缺结算详情的条目（死士为非实体牌标记，豁免）。"""
    return [
        item for item in specials
        if isinstance(item, dict)
        and item.get("category") in ("专属牌", "专属战法牌")
        and not item.get("settlement") and item.get("name") not in ("死士",)
    ]


def collect_unclassified(hero_names: set, classification: object) -> list[str]:
    """heroes.json 中未在 hero_categories 归类的武将名（升序）。

    无名条目（None，heroes.json 漏 name 字段）不参与排序与未归类判定——
    混入 sorted 会因 None 与 str 比较直接抛 TypeError。
    """
    classified = set(classification.get("hero_categories", {})) if isinstance(classification, dict) else set()
    return sorted(name for name in hero_names - classified if isinstance(name, str))


def collect_orphan_category_keys(hero_names: set, classification: object) -> list[str]:
    """分类表引用了 heroes.json 中不存在的武将（反向校验，#10），升序返回。

    实测脏数据示例：'贾诩(限定)'、'赵姬妾→刘弗陵'（hero_categories 174 键 vs 172 武将）。
    """
    if not isinstance(classification, dict):
        return []
    classified = set(classification.get("hero_categories", {}))
    return sorted(classified - hero_names)


def collect_unknown_heroes(specials: list, hero_names: set) -> list[str]:
    """专属牌 hero 字段拆分出的未知武将名（泛指/括号注释跳过），升序返回。"""
    unknown = set()
    for item in specials:
        if not isinstance(item, dict):
            continue
        hero = item.get("hero", "")
        if not hero:
            continue
        for _name in re.split(r"[\u3001,?]", hero):
            _name = re.split(r"[(\uff08]", _name, 1)[0].strip()
            if not _name or _name in GENERIC_HERO_NAMES or _name.endswith("等"):
                continue
            if _name not in hero_names:
                unknown.add(_name)
    return sorted(unknown)


# ---------------------------------------------------------------------------
# 汇总审计（UI 用）
# ---------------------------------------------------------------------------


def _change_detail(event: dict, skill: str) -> dict:
    """时间轴事件 → 复核用变更明细（日期/类型/公告标题与链接 + 该技能的变更内容）。

    公告来源的「修改前/修改后」落为 before/after；A 类快照与「技能名：变更描述」行
    只有文字说明（落 note）；武将级事件 skills 为空，三者皆空。
    """
    entry = next((e for e in event.get("skills") or []
                  if isinstance(e, dict) and e.get("skill") == skill), {})
    return {
        "date": str(event.get("date") or ""),
        "change_type": str(event.get("change_type") or ""),
        "title": str(event.get("announcement_title") or ""),
        "ref": str(event.get("ref") or ""),
        "before": str(entry.get("before") or ""),
        "after": str(entry.get("after") or ""),
        "note": str(entry.get("change") or ""),
    }


def _changes_after(events: list[dict], skill: str, curated_at: str) -> list[dict]:
    """晚于精化日期的变更事件 → 变更明细，按日期升序（同日保持时间轴原序）。"""
    return sorted(
        (_change_detail(event, skill) for event in events if str(event.get("date") or "") > curated_at),
        key=lambda change: change["date"])


def collect_stale_curated(root: Path) -> list[dict]:
    """精化时效检查：curated 精化早于该技能最近官方调整的技能块。

    - 技能级（确证）：时间轴事件点名该技能且日期晚于 curated.updated_at；
    - 武将级（存疑兜底）：skills 为空的变更类事件（公告未注明技能）晚于
      curated.updated_at——此时武将级就是信息上限，提示整将复核；
    - "新增"事件为登场本身，curated 块必然产生于登场后，天然不触发；
    - 只覆盖武将技能块；卡牌 curated 的时效检查见 collect_stale_card_curated
      （卡牌无公告时间轴，依据为官网同步的应用记录）。
    返回 [{"level": "skill"|"hero", "hero", "skill", "curated_at", "changed_at", "block_id",
    "changes": [变更明细]}]；变更明细见 _change_detail，供索引精化「待复核」展示复核依据。
    """
    timeline_path = root / "data" / "mjs_adjustments.json"
    if not timeline_path.exists():
        return []
    from src.data.hero_timeline import event_skill_names, load_timeline  # noqa: PLC0415
    timeline = load_timeline(timeline_path)
    # (武将, 技能) / 武将 → 相关事件。保留全部而非只留最晚日期：命中时要挑出
    # 晚于「该块」精化日期的那些，逐次列出变更
    skill_events: dict[tuple[str, str], list[dict]] = {}
    hero_events: dict[str, list[dict]] = {}
    for event in timeline.get("events") or []:
        date = str(event.get("date") or "")
        hero = str(event.get("hero") or "")
        if not date or not hero:
            continue
        names = event_skill_names(event)
        if names:
            for name in names:
                skill_events.setdefault((hero, name), []).append(event)
        elif event.get("change_type") != "新增":
            hero_events.setdefault(hero, []).append(event)
    corpus_path = root / CORPUS_DIR / "武将RAG语料.json"
    if not corpus_path.exists():
        return []
    try:
        blocks = json.loads(corpus_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.warning("精化时效检查读取语料失败 %s: %s", corpus_path, error)
        return []
    if not isinstance(blocks, list):
        return []
    hits = []
    for block in blocks:
        if not isinstance(block, dict) or not block.get("skill"):
            continue  # overview 块不参与
        curated = block.get("curated")
        curated_at = str(curated.get("updated_at") or "") if isinstance(curated, dict) else ""
        if not curated_at:
            continue
        hero, skill = str(block.get("hero") or ""), str(block.get("skill") or "")
        changes = _changes_after(skill_events.get((hero, skill), []), skill, curated_at)
        level = "skill"
        if not changes:
            # 技能未被点名或调整不晚于精化：退回武将级存疑兜底
            changes = _changes_after(hero_events.get(hero, []), "", curated_at)
            level = "hero"
        if changes:
            hits.append({"level": level, "hero": hero, "skill": skill, "curated_at": curated_at,
                         "changed_at": changes[-1]["date"], "block_id": str(block.get("block_id") or ""),
                         "changes": changes})
    return hits


def collect_stale_card_curated(root: Path) -> list[dict]:
    """卡牌精化时效检查：curated 精化早于该卡最近官网同步应用的卡牌块。

    数据源为 data/card_changes.json（官网同步的应用记录；卡牌无公告时间轴），
    block_id 形如 card_{id}_{name}，按前缀反解卡牌 id。
    返回 [{"level": "card", "card", "curated_at", "changed_at", "block_id"}]。
    """
    changes_path = root / "data" / "card_changes.json"
    if not changes_path.exists():
        logger.warning("card_changes.json 不存在，卡牌精化时效检查未执行（缺官网同步应用记录）")
        return []
    from src.data.card_sync_store import load_card_changes  # noqa: PLC0415

    changed_at: dict[str, str] = {}
    for record in load_card_changes(changes_path):
        for card_id in (*record.applied_ids, *record.added_ids):
            card_id = str(card_id)
            changed_at[card_id] = max(record.date, changed_at.get(card_id, ""))
    if not changed_at:
        return []
    corpus_path = root / CORPUS_DIR / "卡牌RAG语料.json"
    if not corpus_path.exists():
        return []
    try:
        blocks = json.loads(corpus_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        logger.warning("卡牌精化时效检查读取语料失败 %s: %s", corpus_path, error)
        return []
    if not isinstance(blocks, list):
        return []
    hits = []
    for block in blocks:
        if not isinstance(block, dict):
            continue
        curated = block.get("curated")
        curated_at = str(curated.get("updated_at") or "") if isinstance(curated, dict) else ""
        if not curated_at:
            continue
        match = re.match(r"card_(\w+?)_", str(block.get("block_id") or ""))
        if not match:
            continue
        changed = changed_at.get(match.group(1))
        if changed and changed > curated_at:
            parts = str(block.get("block_id")).split("_", 2)
            hits.append({
                "level": "card",  # 与武将命中同一契约：复核界面按级别定位、渲染依据与总览计数
                "card": parts[2] if len(parts) > 2 else block.get("block_id"),
                "curated_at": curated_at,
                "changed_at": changed,
                "block_id": str(block.get("block_id") or ""),
            })
    return hits


def audit_summary(root: Path, pending_refinement: list | None = None) -> list[AuditIssue]:
    """返回人工维护提示清单（结构化条目；空列表表示无问题）。

    pending_refinement: 调用方已计算好的待精化清单；为 None 时内部读取语料
    （UI 工作台同一轮刷新已算过，传入可避免重复读文件）。

    审计自身异常（收集函数对畸形数据的未预见缺陷）降级为单条
    audit_self_failed 提示：审计功能最该发挥作用的时刻恰是数据变坏时，
    不能让坏数据把整个「知识库维护」页刷成崩溃。
    """
    try:
        return _audit_summary(root, pending_refinement)
    except Exception as error:  # noqa: BLE001
        logger.error("语料审计自身失败", exc_info=True)
        return [AuditIssue(
            kind="audit_self_failed",
            message=f"语料审计自身失败（{type(error).__name__}: {error}），请检查各数据文件结构",
            severity="error", count=1,
        )]


def _audit_summary(root: Path, pending_refinement: list | None = None) -> list[AuditIssue]:
    issues: list[AuditIssue] = []
    heroes_path = root / "data" / "heroes.json"
    classification_path = root / "data" / "hero_classification.json"
    special_path = root / "data" / "special_cards.json"
    heroes_load_failed = False
    try:
        heroes = json.loads(heroes_path.read_text(encoding="utf-8"))
        if not isinstance(heroes, list):
            raise ValueError(f"根结构异常（非数组）: {type(heroes).__name__}")
        hero_names = {item.get("name") for item in heroes if isinstance(item, dict)}
    except (OSError, json.JSONDecodeError, ValueError) as error:
        # 读失败 ≠ 没有武将：拿空集合继续会把全部已归类武将误报为 orphan
        hero_names = set()
        heroes_load_failed = True
        logger.warning("heroes.json 读取失败，跳过武将相关校验: %s", error)
    if heroes_load_failed:
        issues.append(_data_error(
            "heroes_source_unavailable",
            "data/heroes.json 缺失或无法解析，武将归类/引用校验已跳过", "武将分类维护"))
    try:
        classification = json.loads(classification_path.read_text(encoding="utf-8"))
        if not isinstance(classification, dict):
            raise ValueError(f"根结构异常（非对象）: {type(classification).__name__}")
        if not heroes_load_failed:
            unclassified = collect_unclassified(hero_names, classification)
            if unclassified:
                issues.append(AuditIssue(
                    kind="unclassified_hero",
                    message=f"未归类武将 {len(unclassified)} 人（请补充 data/hero_classification.json）",
                    target_tab="武将分类维护",
                    target=unclassified,
                ))
            orphan = collect_orphan_category_keys(hero_names, classification)
            if orphan:
                issues.append(AuditIssue(
                    kind="orphan_category_key",
                    message=f"分类表引用未知武将 {len(orphan)} 个（请清理 data/hero_classification.json）：{'、'.join(orphan[:8])}",
                    target_tab="武将分类维护",
                    target=orphan,
                ))
    except (OSError, json.JSONDecodeError, ValueError):
        issues.append(_data_error(
            "classification_unreadable", "data/hero_classification.json 缺失或无法解析",
            "武将分类维护"))
    try:
        specials = json.loads(special_path.read_text(encoding="utf-8"))
        if not isinstance(specials, list):
            raise ValueError(f"根结构异常（非数组）: {type(specials).__name__}")
        # 武将名单读失败时无从判断「未知」：空名单会把专属牌引用的武将全部误报
        unknown = collect_unknown_heroes(specials, hero_names) if not heroes_load_failed else []
        if unknown:
            target = next(
                ((str(it.get("category", "")), str(it.get("name", ""))) for it in specials
                 if isinstance(it, dict) and it.get("hero")
                 and any(n in it["hero"] for n in unknown)),
                None,
            )
            issues.append(AuditIssue(
                kind="unknown_hero",
                message=f"专属牌引用未知武将 {len(unknown)} 人：{'、'.join(unknown[:8])}",
                target_tab="专属牌维护",
                target=target,  # 只是首个命中（定位用），对象数另给
                count=len(unknown),
            ))
        missing_items = collect_missing_settlements(specials)
        if missing_items:
            names = [str(it.get("name", "")) for it in missing_items]
            first = missing_items[0]
            issues.append(AuditIssue(
                kind="missing_settlement",
                message=f"专属牌/战法牌缺结算详情 {len(missing_items)} 个：{'、'.join(names[:8])}",
                target_tab="专属牌维护",
                target=(str(first.get("category", "")), str(first.get("name", ""))),
                count=len(missing_items),
            ))
    except (OSError, json.JSONDecodeError, ValueError):
        issues.append(_data_error(
            "specials_unreadable", "data/special_cards.json 缺失或无法解析", "专属牌维护"))
    # 卡牌点数源校验（data/card_points.json，原 xlsx sheet1 + 判定规则）
    points_path = root / "data" / "card_points.json"
    try:
        payload = json.loads(points_path.read_text(encoding="utf-8"))
        for item in collect_card_points(payload):
            if item["kind"] == "structure":
                issues.append(_data_error("card_points_structure", item["message"], "卡牌点数维护"))
            elif item["kind"] == "total":
                issues.append(AuditIssue(
                    kind="card_points_total", message=item["message"],
                    target_tab="卡牌点数维护",
                ))
            elif item["kind"] == "bad_suit":
                issues.append(AuditIssue(
                    kind="bad_card_suit", message=item["message"],
                    target_tab="卡牌点数维护",
                ))
            elif item["kind"] == "bad_point":
                issues.append(AuditIssue(
                    kind="bad_card_point", message=item["message"],
                    target_tab="卡牌点数维护",
                ))
            elif item["kind"] == "bad_row":
                issues.append(AuditIssue(
                    kind="card_points_bad_row", message=item["message"],
                    target_tab="卡牌点数维护",
                ))
    except (OSError, json.JSONDecodeError):
        issues.append(_data_error(
            "card_points_unreadable", "data/card_points.json 缺失或无法解析", "卡牌点数维护"))
    # 装备属性源校验（data/equip_attrs.json，原 xlsx sheet2）
    equips_path = root / "data" / "equip_attrs.json"
    try:
        equips = json.loads(equips_path.read_text(encoding="utf-8"))
        for item in collect_equip_attrs(equips):
            if item["kind"] == "structure":
                issues.append(_data_error("equip_attrs_structure", item["message"], "装备属性维护"))
            elif item["kind"] == "count":
                issues.append(AuditIssue(
                    kind="equip_attrs_count", message=item["message"],
                    target_tab="装备属性维护",
                ))
            elif item["kind"] == "bad_row":
                issues.append(AuditIssue(
                    kind="equip_attrs_bad_row", message=item["message"],
                    target_tab="装备属性维护",
                ))
            else:
                issues.append(AuditIssue(
                    kind="bad_equip_attrs", message=item["message"],
                    target_tab="装备属性维护",
                ))
    except (OSError, json.JSONDecodeError):
        issues.append(_data_error(
            "equip_attrs_unreadable", "data/equip_attrs.json 缺失或无法解析", "装备属性维护"))
    # 索引精化待办：无 curated 且索引字段为空的语料块（语料未构建时清单为空，静默跳过）
    if pending_refinement is None:
        pending_refinement = list_pending(root / CORPUS_DIR)
    if pending_refinement:
        issues.insert(0, AuditIssue(
            kind="pending_refinement",
            message=f"索引字段待精化 {len(pending_refinement)} 块（卡牌/武将语料）",
            severity="warning",
            count=len(pending_refinement),
        ))
    # 精化时效：curated 精化早于该技能最近官方调整（复核提示，非确证过时，不自动改数据）
    stale_hits = collect_stale_curated(root)
    skill_hits = [h for h in stale_hits if h["level"] == "skill"]
    if skill_hits:
        examples = "、".join(
            f"{h['hero']}/{h['skill']}（精化 {h['curated_at']}，调整 {h['changed_at']}）"
            for h in skill_hits[:2])
        more = f" 等 {len(skill_hits)} 个" if len(skill_hits) > 2 else ""
        issues.append(AuditIssue(
            kind="curated_stale",
            message=f"{len(skill_hits)} 个技能块的精化早于该技能最近调整：{examples}{more}，建议在索引精化中复核",
            target_tab="索引精化",
            target=skill_hits,  # 结构化命中清单（hero/skill/日期），供跳转定位
        ))
    hero_hits = [h for h in stale_hits if h["level"] == "hero"]
    if hero_hits:
        by_hero: dict[str, int] = {}
        for h in hero_hits:
            by_hero[h["hero"]] = by_hero.get(h["hero"], 0) + 1
        detail = "、".join(f"{hero} {count} 块" for hero, count in list(by_hero.items())[:3])
        issues.append(AuditIssue(
            kind="curated_stale_possible",
            message=f"{detail} 的精化早于武将级调整记录（公告未注明技能，建议整将复核）",
            target_tab="索引精化",
            target=hero_hits,  # 武将级命中（hero/skill/日期），供「去复核」进待复核范围定位
        ))
    # 卡牌精化时效：curated 精化早于该卡最近官网同步（官网同步通道的应用记录）
    card_stale_hits = collect_stale_card_curated(root)
    if card_stale_hits:
        examples = "、".join(
            f"{h['card']}（精化 {h['curated_at']}，同步 {h['changed_at']}）"
            for h in card_stale_hits[:2])
        more = f" 等 {len(card_stale_hits)} 个" if len(card_stale_hits) > 2 else ""
        issues.append(AuditIssue(
            kind="card_curated_stale",
            message=f"{len(card_stale_hits)} 个卡牌块的精化早于该卡最近官网同步：{examples}{more}，建议在索引精化中复核",
            target_tab="索引精化",
            target=card_stale_hits,  # 卡牌命中（card/日期），供「去复核」进待复核范围定位
        ))
    # 语料有效性待判定：攻略/配队在基线后有官方调整、等人工确认是否仍有效（统计在
    # corpus_validity_service，此处只装配条目；语料未构建时为空、静默跳过）
    validity = pending_validity(root)
    if validity["guide"]:
        issues.append(AuditIssue(
            kind="guide_validity_pending",
            message=f"攻略语料待判定 {validity['guide']} 个武将（基线后有官方调整），请确认是否仍有效",
            target_tab="武将攻略",
            count=validity["guide"],
        ))
    if validity["combo"]:
        issues.append(AuditIssue(
            kind="combo_validity_pending",
            message=f"配队语料待判定 {validity['combo']} 对（基线后有官方调整），请确认是否仍有效",
            target_tab="组合语料",
            count=validity["combo"],
        ))
    # 武将语料内容落后于 heroes.json（文本过期/缺失/多余技能块）：处置是重建武将语料，无跳转页签。
    # 示例把文本过期的排前面——它是会盖住最新技能描述的那一类
    stale_corpus = collect_stale_hero_corpus(root)
    if stale_corpus:
        examples = "、".join(f"{h['hero']}/{h['skill']}" for h in
                             sorted(stale_corpus, key=lambda h: h["reason"] != "changed")[:6])
        issues.append(AuditIssue(
            kind="hero_corpus_stale",
            message=f"武将语料与 heroes.json 不一致 {len(stale_corpus)} 处"
                    f"（文本过期会盖住最新技能描述），请重建武将语料：{examples}",
            target=stale_corpus,  # 结构化命中清单（reason/hero/skill）
        ))
    # 武将数据同步风险拆两种条目：处置不同（疑未同步→去更新武将数据；时间轴缺失→按说明
    # 补齐），合成一条时横幅给不出对应的动作
    for message in collect_timeline_risk_messages(root):
        issues.append(AuditIssue(
            kind="timeline_missing" if message == TIMELINE_MISSING_MESSAGE else "heroes_unsynced",
            message=message,
            severity="warning",
        ))
    # 元规则分诊欠账：当前武将数据相对分诊基线存在未分诊变更，放在首位——它是每周
    # 必做且处置后即消失的待办；无基线时不提示（无从界定范围，不冒充"无变更"结论）
    backlog = triage_backlog(root)
    if backlog["total"]:
        issues.insert(0, AuditIssue(
            kind="rule_doc_triage_backlog",
            message=f"{backlog['total']} 条武将数据变更未分诊（{backlog['mechanism']} 条疑似机制），"
                    f"请在元规则母本「提案工作台」分诊并起草",
            target_tab="元规则母本维护",
            count=backlog["total"],
        ))
    return issues


def collect_timeline_risk_messages(root: Path) -> list[str]:
    """时间轴风险摘要（供 UI 横幅）。逐条详情见 scripts/rag_audit.audit_version_timeline。"""
    from src.data.hero_timeline import (  # noqa: PLC0415
        hero_last_change,
        load_timeline,
    )

    timeline_path = root / "data" / "mjs_adjustments.json"
    if not timeline_path.exists():
        return [TIMELINE_MISSING_MESSAGE]
    # 显式传 root 路径：无参 load_timeline() 固定读 PROJECT_ROOT 默认文件，
    # root != PROJECT_ROOT（测试 tmp_path）时会读到与存在性检查不同的文件
    timeline = load_timeline(timeline_path)
    try:
        heroes = json.loads((root / "data" / "heroes.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    if not isinstance(heroes, list):
        return []  # 根结构异常同「读失败」：告警由 audit_summary 的数据源条目给出
    unsynced = []
    for hero in heroes:
        if not isinstance(hero, dict):
            continue  # 非对象条目：在此抛出会让整份审计塌缩成单条「审计自身失败」
        name = str(hero.get("name", ""))
        last = hero_last_change(name, timeline)
        if last and str(hero.get("last_updated") or "") < last:
            unsynced.append(name)
    if not unsynced:
        return []
    return [f"heroes.json 疑未同步 {len(unsynced)} 人：{'、'.join(unsynced[:5])}"]
