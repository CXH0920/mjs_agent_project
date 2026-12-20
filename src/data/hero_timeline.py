# -*- coding: utf-8 -*-
"""武将变更时间轴（data/mjs_adjustments.json）。

唯一事实源 = A 类全量快照一次性初始化注入（import_hero_adjustments.py）
+ 公告捕获增量追加（AnnouncementService 检查时落地，按 ref/(date, hero) 幂等去重）。
build_* 脚本据此给语料块打 as_of/is_current 版本戳（检索层默认只召当前版本），
并显性化攻略"部分过时"状态。人工有效性判定（块上 validity 字段）优先于时间轴的
自动判定：确认过有效的块不再被旧调整自动打回，判失效的块保持排除直到翻案。

事件 schema（change_type ∈ {新增, 增强, 削弱, 调整, 重做}）：
  {"date": "2026-01-08", "hero": "法正", "change_type": "调整",
   "skills": [{"skill": "奇画策算", "change": "限制为出牌阶段触发"}], "source": "init"}
  公告来源事件额外带 ref（公告 URL）与 announcement_title；
  新增类 skills 为登场技能名列表；技能级解析失败时 skills 允许为空（hero 级事件）。
"""

from __future__ import annotations

import hashlib
import json
import logging
import unicodedata
from collections.abc import Iterable
from pathlib import Path

from src.data.json_repository import atomic_write_json, preserve_corrupt_file
from src.data.manager import DEFAULT_DATA_DIR

logger = logging.getLogger(__name__)

DEFAULT_TIMELINE_FILE = DEFAULT_DATA_DIR / "mjs_adjustments.json"

# 语料时间基线（初始化约定）：全部语料块 as_of 统一取值，人工推进
CORPUS_BASE_DATE = "2026-08-28"

VALID_CHANGE_TYPES = {"新增", "增强", "削弱", "调整", "重做"}
_CHANGE_TYPE_ALIASES = {"加强": "增强", "修改": "调整"}

# 人工有效性判定（块上 validity.verdict）的合法结论
VERDICTS = ("valid", "invalid")

# 组合块进检索文本的全部内容字段（indexer._norm_combo 拼接用到的字段）
_COMBO_CONTENT_FIELDS = ("hero_a", "hero_b", "highlight", "mechanism", "song")


def normalize_change_type(raw: object) -> str:
    """公告与 A 类快照的变更类型词汇归一到时间轴标准词汇。"""
    text = str(raw or "").strip()
    text = _CHANGE_TYPE_ALIASES.get(text, text)
    return text if text in VALID_CHANGE_TYPES else "调整"


def parse_skill_entry(raw: object) -> tuple[str | None, str]:
    """解析 A 类快照技能条目"技能名：变更描述"。

    无冒号或冒号前内容超长（如整段属性/重做描述）时视为 hero 级描述，
    返回 (None, 原文)，不丢内容。
    """
    text = str(raw or "").strip()
    for sep in ("：", ":"):
        if sep in text:
            name, change = text.split(sep, 1)
            name = name.strip()
            if 0 < len(name) <= 12:
                return name, change.strip()
    return None, text


# ============================================================
# 文件读写
# ============================================================


def load_timeline(path: str | Path | None = None) -> dict:
    """读取时间轴；缺失/损坏时返回空结构（查询退化为无时间轴，不中断构建）。"""
    file_path = Path(path) if path else DEFAULT_TIMELINE_FILE
    if not file_path.exists():
        return {"events": []}
    try:
        with open(file_path, encoding="utf-8-sig") as stream:
            data = json.load(stream)
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        logger.warning("时间轴文件解析失败，按空时间轴处理 %s: %s", file_path, exc)
        preserve_corrupt_file(file_path)
        return {"events": []}
    if not isinstance(data, dict) or not isinstance(data.get("events"), list):
        logger.warning("时间轴文件结构异常，按空时间轴处理: %s", file_path)
        preserve_corrupt_file(file_path)
        return {"events": []}
    return data


def save_timeline(data: dict, path: str | Path | None = None) -> None:
    """校验并按 (date, hero) 排序后原子写时间轴。"""
    events = data.get("events") or []
    for event in events:
        _validate_event(event)
    data["events"] = sorted(events, key=lambda e: (e["date"], e["hero"]))
    atomic_write_json(Path(path) if path else DEFAULT_TIMELINE_FILE, data, indent=1)


def append_announcement_events(events: list[dict], path: str | Path | None = None) -> int:
    """追加公告来源事件（幂等）：ref 或 (date, hero) 已存在则跳过。

    已知 ref 只取自盘内已有事件（同一公告的多条事件共享 ref，批内不做 ref 去重）；
    跨运行幂等由已保存事件携带的 ref 保证。返回实际新增条数；无新增不写盘。
    """
    data = load_timeline(path)
    known_refs = {e.get("ref") for e in data["events"] if e.get("ref")}
    known_keys = {(e["date"], e["hero"]) for e in data["events"]}
    added = 0
    for event in events:
        _validate_event(event)
        ref = event.get("ref")
        key = (event["date"], event["hero"])
        if ref and ref in known_refs:
            continue
        if key in known_keys:
            continue
        known_keys.add(key)
        data["events"].append(event)
        added += 1
    if added:
        save_timeline(data, path)
    return added


def _validate_event(event: dict) -> None:
    for key in ("date", "hero", "change_type", "source"):
        if not str(event.get(key) or "").strip():
            raise ValueError(f"时间轴事件缺少必填字段 {key}: {event}")


# ============================================================
# 查询（timeline=None 时按需加载；构建脚本应传入以避免重复读盘）
# ============================================================


def hero_last_change(hero: str, timeline: dict | None = None) -> str | None:
    """该武将最近一次变更日期（含新增）；无记录返回 None。"""
    dates = [e["date"] for e in _events(timeline)
             if e.get("hero") == hero and e.get("date")]
    return max(dates) if dates else None


def changes_after(hero: str, as_of: str, timeline: dict | None = None) -> list[dict]:
    """该武将 as_of（不含）之后的全部变更事件，按日期升序（攻略过时判定用）。"""
    found = [e for e in _events(timeline)
             if e.get("hero") == hero and e.get("date") and e["date"] > as_of]
    return sorted(found, key=lambda e: e["date"])


def adjustments_after(hero: str, since: str, timeline: dict | None = None,
                      *, keep_wording_only: bool = False) -> list[dict]:
    """该武将 since（不含）之后的调整事件（登场「新增」不算），按日期升序。

    攻略/配队内容必然产生于武将登场之后，登场事件不能作为过时或待判定依据；
    只改标点 / 空白的措辞级调整同样不作依据（is_wording_only）。攻略版本戳与
    语料有效性判定共用本口径：keep_wording_only 取回措辞级调整供判定页留痕说明。
    """
    return [e for e in changes_after(hero, since, timeline)
            if e.get("change_type") != "新增"
            and (keep_wording_only or not is_wording_only(e))]


def is_wording_only(event: dict) -> bool:
    """这次调整是否只动了措辞：每个技能都带修改前后文本，且各自去掉标点与空白后完全相同才算。

    有技能看不出改了什么（A 类快照只有文字说明、缺修改前或后文本、只有技能名）的一律
    不算——放行一次看不见的改动，代价高于多判一次。符号（+ − × → 等）与数字旁的
    数值符号不当标点，数值与方向的变化照常算调整。
    """

    def texts(entry) -> tuple[str, str]:
        if not isinstance(entry, dict):
            return "", ""  # 纯技能名条目：看不出改了什么
        return str(entry.get("before") or ""), str(entry.get("after") or "")

    pairs = [texts(entry) for entry in event.get("skills") or []]
    return bool(pairs) and all(before and after and _strip_wording(before) == _strip_wording(after)
                               for before, after in pairs)


def split_wording_only(events: Iterable[dict]) -> tuple[list[dict], list[dict]]:
    """调整事件分成（实质调整, 措辞级调整）两列，各保持原顺序。"""
    substantive, wording_only = [], []
    for event in events:
        (wording_only if is_wording_only(event) else substantive).append(event)
    return substantive, wording_only


# 数字旁的这些符号是数值的一部分（负号 / 范围 / 分数 / 百分比），不当标点去掉；
# 远离数字时才是标点（「北京-上海」的连接号、「判定/移动」的分隔号）
_NUMERIC_MARKS = frozenset("-−－/／%％")
# 小数点 / 千分位 / 比号：夹在两个数字之间才是数值，句末的点照常去掉
_NUMERIC_GLUE = frozenset(".,:")


def _strip_wording(text: str) -> str:
    """去掉空白与标点后的文本；紧贴数字的数值符号保留（「上限-1」不等于「上限1」）。"""
    compact = "".join(char for char in text if not char.isspace())
    return "".join(char for index, char in enumerate(compact) if not _dropped(compact, index))


def _dropped(compact: str, index: int) -> bool:
    char = compact[index]
    digit_before = index > 0 and compact[index - 1].isdigit()
    digit_after = index + 1 < len(compact) and compact[index + 1].isdigit()
    if char in _NUMERIC_MARKS:
        return not (digit_before or digit_after)
    if char in _NUMERIC_GLUE:
        return not (digit_before and digit_after)
    return unicodedata.category(char).startswith("P")


def _events(timeline: dict | None) -> list[dict]:
    if timeline is None:
        timeline = load_timeline()
    return timeline.get("events") or []


# ============================================================
# 语料块版本戳
# ============================================================


def stamp_hero_block(block: dict, hero: str, timeline: dict | None = None) -> dict:
    """武将语料块版本戳：块由当前 heroes.json 构建，恒为当前版本。

    last_change_date 供审计比对 heroes.json 同步状态，不入检索元数据。
    """
    block["as_of"] = CORPUS_BASE_DATE
    block["is_current"] = "true"
    block["last_change_date"] = hero_last_change(hero, timeline) or CORPUS_BASE_DATE
    return block


def guide_content_md5(block: dict) -> str:
    """攻略块正文指纹（章节正文 text）。"""
    return hashlib.md5(str(block.get("text", "")).encode("utf-8")).hexdigest()


def combo_content_md5(block: dict) -> str:
    """组合块正文指纹：覆盖进检索文本的全部内容字段，与字段书写顺序无关。"""
    payload = {key: str(block.get(key) or "") for key in _COMBO_CONTENT_FIELDS}
    return hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True)
                       .encode("utf-8")).hexdigest()


def bound_validity(validity: object, digest: str) -> dict | None:
    """仍绑定于正文指纹 digest 的人工判定；指纹不符（文本已改）或结构不合法即作废。"""
    if (isinstance(validity, dict) and validity.get("verdict") in VERDICTS
            and validity.get("content_md5") == digest):
        return validity
    return None


def block_validity(block: dict) -> dict | None:
    """语料块上仍绑定于当前正文的人工判定（块无指纹或指纹不符返回 None）。"""
    digest = str(block.get("content_md5") or "")
    return bound_validity(block.get("validity"), digest) if digest else None


def stamp_validity(block: dict, validity: dict) -> dict:
    """按人工判定写检索版本戳：失效→排除注入并注明原因；有效→恢复当前版本、清自动过时痕迹。"""
    if validity["verdict"] == "invalid":
        block["is_current"] = "false"
        reason = f"人工判定失效({validity.get('reviewed_at', '')})"
        note = str(validity.get("note") or "").strip()
        block["staleness_reason"] = f"{reason}：{note}" if note else reason
    else:
        block["is_current"] = "true"
        block.pop("staleness_reason", None)
    block.pop("staleness_hint", None)
    return block


def stamp_guide_block(block: dict, prev_as_of: str | None = None,
                      prev_md5: str | None = None, timeline: dict | None = None,
                      prev_validity: dict | None = None) -> dict:
    """攻略语料块版本戳：文本未变保留原 as_of，变了重置基线；再判过时。

    硬证据（is_current=false）：基线之后该武将有调整且块文本提及被改技能名，
    检索默认排除；软提示（staleness_hint）：仅武将级时间漂移，文本未涉及变更技能。

    prev_validity：旧语料同块的人工判定，正文指纹相同才沿用。沿用后比较基线取
    as_of 与判定日期的较晚者——确认过有效的块不会被旧调整再次自动打回过时；
    判失效的块保持排除，直到人工翻案。
    """
    text = str(block.get("text", ""))
    digest = guide_content_md5(block)
    block["content_md5"] = digest
    as_of = prev_as_of if (prev_as_of and prev_md5 == digest) else CORPUS_BASE_DATE
    block["as_of"] = as_of
    validity = bound_validity(prev_validity, digest)
    if validity:
        block["validity"] = validity
        if validity["verdict"] == "invalid":
            return stamp_validity(block, validity)
        as_of = max(as_of, str(validity.get("reviewed_at") or ""))
    hero = str(block.get("hero", ""))
    # 登场「新增」与措辞级调整不作过时依据，见 adjustments_after
    changes = adjustments_after(hero, as_of, timeline)
    if not changes:
        block["is_current"] = "true"
        return block
    dates = "、".join(e["date"] for e in changes)
    mentioned = []
    for event in changes:
        for name in event_skill_names(event):
            if name in text and name not in mentioned:
                mentioned.append(name)
    if mentioned:
        block["is_current"] = "false"
        block["staleness_reason"] = (
            f"武将{hero}于{dates}调整了技能{'、'.join(mentioned)}，内容可能基于旧版本")
    else:
        types = "、".join(sorted({e.get("change_type", "") for e in changes}))
        block["is_current"] = "true"
        block["staleness_hint"] = f"武将{hero}于{dates}有{types}记录，本块未涉及变更技能"
    return block


def stamp_combo_block(block: dict, prev_block: dict | None = None) -> dict:
    """组合语料块版本戳：记正文指纹，正文未变则沿用旧块的人工判定。

    组合语料不做时间轴自动过时判定（配对内容不属于单一武将），只有人工判定
    影响检索：沿用到的判定按 stamp_validity 写回版本戳。
    """
    block["content_md5"] = combo_content_md5(block)
    validity = bound_validity((prev_block or {}).get("validity"), block["content_md5"])
    if validity:
        block["validity"] = validity
        stamp_validity(block, validity)
    return block


def event_skill_names(event: dict) -> list[str]:
    """提取事件中所有非空有效技能名（忽略 skill 为 None 或空串的 hero 级条目）。"""
    names = []
    for entry in event.get("skills") or []:
        raw = entry.get("skill") if isinstance(entry, dict) else entry
        name = str(raw or "").strip()
        if name:
            names.append(name)
    return names
