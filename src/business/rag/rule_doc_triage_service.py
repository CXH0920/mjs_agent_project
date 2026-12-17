# -*- coding: utf-8 -*-
"""元规则分诊服务（rule_doc_triage_service.py）。

为「每周分诊」提供纯本地（无 LLM）的数据面：分诊基线读写、武将变更的结构化对比
（含技能新旧全文证据）、未分诊欠账统计、提案分诊汇总。大模型判定与起草在
scripts/propose_rule_changes.py；本模块被该脚本、语料审计横幅与提案工作台共用，
因此不得 import src.scripts（业务层分层约束）。

分诊基线 = 上次分诊成功时的 heroes.json 副本（data/backups/triage_baseline/）。
不能拿"最新写前快照"当基线：应用一天内多次写 heroes.json 会留多份快照，只在最后一次
写入后分诊就看不到更早几批变更；跳过一周再更新，那一周的变更也会随快照前移消失。

第一版只覆盖 heroes.json：其余数据源在 data/backups 下没有任何快照，从未进入过
脚本生成的变更清单。
"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from src.business.rag.rule_doc_service import FAILED_TYPE, GUIDE_TYPE, NONE_TYPE
from src.business.rag.source_data_lexicon import FIELD_LABELS, MECH_KEYWORDS, is_mechanism_like
from src.config.atomic_write import atomic_write_bytes

logger = logging.getLogger(__name__)

HEROES_FILE = "heroes.json"
BASELINE_PATH = Path("data") / "backups" / "triage_baseline" / HEROES_FILE
BACKUP_DIR = Path("data") / "backups"
# 武将非技能字段：只影响属性与统计段，证据按「旧→新」合计一条。
# last_updated 不在其中：它随每次官方调整一起变，单独成条只会给分诊制造噪声，
# 作为证据里的调整日期线索保留即可。
HERO_SCALAR_FIELDS = ("max_hp", "max_hand", "faction", "position", "title", "gender")

# 清单「是否新机制」列文案（与 diff_source_data 的启发式标记同一套说法）
_MECH_NEW = "疑似新机制（新武将，机制待人工核对）"
_MECH_HIT = "疑似新机制（词表命中，需人工确认）"
_MECH_MISS = "未命中（建议人工核对）"
_MECH_NO = "否"

# 变更类型中文名（脚本进度行、提示词与界面详情共用）
KIND_LABELS = {
    "new_hero": "新增武将", "hero_removed": "武将下架", "hero_renamed": "武将改名",
    "skill_changed": "技能调整", "skill_added": "新增技能", "skill_removed": "技能删除",
    "scalars_changed": "属性调整",
}


def _key_of(hero: dict) -> int | str | None:
    v = hero.get("id")
    if v is None:
        return None
    try:
        return int(v)
    except (TypeError, ValueError):
        return str(v)


def _sort_key(k: int | str) -> tuple[int, object]:
    # id 以 int 为主，混入字符串 id 时不与 int 比较直接崩溃
    return (0, k) if isinstance(k, int) else (1, str(k))


def _load_heroes(path: Path) -> list[dict] | None:
    """读取武将列表；缺失、不可解析或根结构非数组返回 None。"""
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as error:
        logger.warning("武将数据不可读 %s: %s", path, error)
        return None
    return [h for h in data if isinstance(h, dict)] if isinstance(data, list) else None


def _skill_text(skill: dict) -> dict:
    return {"name": str(skill.get("name") or ""),
            "description": str(skill.get("description") or ""),
            "settlement": str(skill.get("settlement") or "")}


# ---------------------------------------------------------------------------
# 分诊基线
# ---------------------------------------------------------------------------

def load_current_heroes(root: Path) -> list[dict] | None:
    """当前 data/heroes.json 的武将列表；缺失或不可解析返回 None。"""
    return _load_heroes(Path(root) / "data" / HEROES_FILE)


def load_baseline(root: Path) -> dict:
    """读取分诊基线：{"heroes": 武将列表或 None, "source": 来源, "path": 基线文件或 None}。

    source 为 "triage_baseline"（分诊基线）或 "newest_backup"（分诊基线尚未建立，
    首次分诊回落到最新写前快照，与 diff_source_data 同一起点）。两者都没有时
    heroes 为 None——不构成"无变更"结论，调用方须显式处理。
    """
    root = Path(root)
    baseline = root / BASELINE_PATH
    if baseline.exists():
        heroes = _load_heroes(baseline)
        if heroes is not None:
            return {"heroes": heroes, "source": "triage_baseline", "path": baseline}
        logger.warning("分诊基线不可读，回落到最新写前快照：%s", baseline)
    backup_dir = root / BACKUP_DIR
    backups = sorted(backup_dir.glob(HEROES_FILE.rsplit(".", 1)[0] + "-*.json")) if backup_dir.is_dir() else []
    newest = backups[-1] if backups else None
    heroes = _load_heroes(newest) if newest else None
    return {"heroes": heroes, "source": "newest_backup" if heroes is not None else "", "path": newest}


def save_baseline(root: Path) -> Path:
    """把当前 heroes.json 逐字节落为分诊基线（原子写），使下次分诊从这里起算。"""
    root = Path(root)
    atomic_write_bytes(root / BASELINE_PATH, (root / "data" / HEROES_FILE).read_bytes())
    return root / BASELINE_PATH


# ---------------------------------------------------------------------------
# 结构化武将变更
# ---------------------------------------------------------------------------

def _change(cid: int, kind: str, hero: dict, skill: dict | None, summary: str,
            mechanism_label: str, evidence: dict) -> dict:
    return {"cid": "C-%02d" % cid, "kind": kind, "file": HEROES_FILE, "object": _key_of(hero),
            "name": str(hero.get("name") or ""), "skill": str((skill or {}).get("name") or ""),
            "summary": summary, "mechanism": mechanism_label, "evidence": evidence}


def _hero_profile(hero: dict) -> dict:
    return {"name": str(hero.get("name") or ""), "faction": str(hero.get("faction") or ""),
            "max_hp": hero.get("max_hp"), "max_hand": hero.get("max_hand"),
            "position": str(hero.get("position") or ""), "title": str(hero.get("title") or ""),
            "last_updated": str(hero.get("last_updated") or "")}


def collect_hero_changes(old: list[dict], new: list[dict]) -> list[dict]:
    """结构化武将变更（分诊判定单元），按武将 id 升序。

    粒度：新增/下架/改名武将各一条；每个新增/删除/内容变化的技能各一条（同武将
    多个技能变化分开判定，审阅时能看出是哪个技能引入了机制）；非技能字段变化按
    武将合计一条。evidence 携带判定所需的全文证据：变更技能的新旧 description /
    settlement、同武将其余技能的当前全文（识别跨技能联动）、属性字段旧值→新值。
    仅 last_updated 变化的武将不产生变更条（版本时间戳不触及母本语义）。
    """
    words = set(MECH_KEYWORDS)
    om = {_key_of(h): h for h in old if _key_of(h) is not None}
    nm = {_key_of(h): h for h in new if _key_of(h) is not None}
    changes: list[dict] = []

    def add(*args) -> None:
        changes.append(_change(len(changes) + 1, *args))

    for k in sorted(set(om) | set(nm), key=_sort_key):
        if k not in om:
            hero = nm[k]
            skills = [_skill_text(s) for s in hero.get("skills", []) if isinstance(s, dict)]
            add("new_hero", hero, None, "新增武将（%d 个技能）" % len(skills),
                _MECH_NEW if skills else _MECH_NO, {"hero": _hero_profile(hero), "skills": skills})
            continue
        if k not in nm:
            add("hero_removed", om[k], None, "从数据中消失", _MECH_NO,
                {"hero": _hero_profile(om[k])})
            continue
        o, n = om[k], nm[k]
        if o == n:
            continue
        if o.get("name") != n.get("name"):
            add("hero_renamed", n, None, "武将改名:%s→%s" % (o.get("name"), n.get("name")), _MECH_NO,
                {"hero": _hero_profile(n), "old_name": str(o.get("name") or "")})
        os_map = {s.get("name"): s for s in o.get("skills", []) if isinstance(s, dict)}
        ns_map = {s.get("name"): s for s in n.get("skills", []) if isinstance(s, dict)}
        for sn in sorted(set(os_map) | set(ns_map), key=str):
            if sn not in os_map:
                kind, before, after = "skill_added", None, ns_map[sn]
                summary = "新增技能:%s" % sn
            elif sn not in ns_map:
                kind, before, after = "skill_removed", os_map[sn], None
                summary = "删除技能:%s" % sn
            elif os_map[sn] != ns_map[sn]:
                kind, before, after = "skill_changed", os_map[sn], ns_map[sn]
                summary = "技能:%s 描述/结算变更" % sn
            else:
                continue
            hit = is_mechanism_like(str(after), words) if after else False
            add(kind, n, after or before, summary, _MECH_HIT if hit else _MECH_MISS, {
                "hero": _hero_profile(n),
                "old": _skill_text(before) if before else None,
                "new": _skill_text(after) if after else None,
                "siblings": [_skill_text(s) for name, s in ns_map.items() if name != sn],
            })
        scalars = [{"field": f, "label": FIELD_LABELS.get(f, f), "old": o.get(f), "new": n.get(f)}
                   for f in HERO_SCALAR_FIELDS if o.get(f) != n.get(f)]
        if scalars:
            add("scalars_changed", n, None,
                "；".join("%s:%s→%s" % (s["label"], s["old"], s["new"]) for s in scalars),
                _MECH_MISS, {"hero": _hero_profile(n), "scalars": scalars})
    return changes


def change_row(change: dict) -> dict:
    """清单行：与 diff_source_data 输出同形的六字段，供提案单 md 与条目依据使用。"""
    kind_labels = {"new_hero": "新增", "hero_removed": "下架", "hero_renamed": "改名"}
    return {"type": kind_labels.get(change["kind"], "修改"), "file": change["file"],
            "object": change["object"], "name": change["name"],
            "summary": change["summary"], "mechanism": change["mechanism"]}


def triage_backlog(root: Path) -> dict:
    """未分诊欠账：当前 heroes.json 相对分诊基线的变更条数与词表疑似数。

    返回 {"total", "mechanism", "baseline"}；当前数据或任何基线不可读时为 0 条
    （无从界定变更范围时不虚报，也不冒充"无变更"结论——由其他审计条目提示数据问题）。
    """
    root = Path(root)
    current = load_current_heroes(root)
    baseline = load_baseline(root) if current is not None else {"heroes": None, "source": ""}
    if current is None or baseline["heroes"] is None:
        return {"total": 0, "mechanism": 0, "baseline": ""}
    changes = collect_hero_changes(baseline["heroes"], current)
    return {"total": len(changes), "mechanism": sum(1 for c in changes if c["mechanism"] in (_MECH_NEW, _MECH_HIT)),
            "baseline": baseline["source"]}


# ---------------------------------------------------------------------------
# 提案分诊汇总
# ---------------------------------------------------------------------------

def summarize_proposal(proposal: dict) -> dict:
    """提案分诊汇总（汇总条与待确认口径的单一事实源）。

    每条变更按其条目归为三类之一：判定失败（有 triage_failed 条目，需人工）、
    建议处理（有草案或修订指引条目）、无需动母本（只有 none 条目）。
    changes 为 0 表示非分诊生成的提案（疑难转提案等），调用方据此不显示汇总条。
    """
    changes = proposal.get("changes") or []
    items = proposal.get("items") or []
    groups: dict[str, list[dict]] = {}
    for item in items:
        if isinstance(item, dict):
            groups.setdefault(str(item.get("change_id") or ""), []).append(item)
    summary = {"changes": len(changes), "none": 0, "actionable": 0, "failed": 0,
               "actionable_ids": [], "failed_ids": [], "invalid_ids": [
                   str(it.get("id")) for it in items
                   if isinstance(it, dict) and it.get("validation_error")]}
    for change in changes:
        group = groups.get(change.get("cid"), [])
        types = [it.get("type") for it in group]
        ids = [str(it.get("id")) for it in group]
        if FAILED_TYPE in types:
            summary["failed"] += 1
            summary["failed_ids"] += ids
        elif any(t != NONE_TYPE for t in types):
            summary["actionable"] += 1
            summary["actionable_ids"] += ids
        else:
            summary["none"] += 1
    return summary


def summarize_text(proposal: dict) -> str:
    """汇总条文案，如「9 条变更：8 条无需动母本，1 条建议处理（P-09）」；非分诊提案返回空串。"""
    summary = summarize_proposal(proposal)
    if not summary["changes"]:
        return ""
    parts = ["%d 条无需动母本" % summary["none"]]
    if summary["actionable"]:
        parts.append("%d 条建议处理（%s）" % (summary["actionable"], "、".join(summary["actionable_ids"])))
    if summary["failed"]:
        parts.append("%d 条判定失败（需人工，%s）" % (summary["failed"], "、".join(summary["failed_ids"])))
    if summary["invalid_ids"]:
        parts.append("%d 条草案待修正（%s）" % (len(summary["invalid_ids"]), "、".join(summary["invalid_ids"])))
    return "%d 条变更：%s" % (summary["changes"], "，".join(parts))


def display_order(items: list[dict]) -> list[int]:
    """表格展示行序（原列表下标）：判定失败 → 修订指引 → 草案 → 无需动母本沉底。

    只影响展示；提案 JSON 的条目顺序不变，合入仍按原序执行。
    """
    rank = {FAILED_TYPE: 0, GUIDE_TYPE: 1, NONE_TYPE: 3}
    return sorted(range(len(items)), key=lambda i: rank.get(items[i].get("type"), 2))
