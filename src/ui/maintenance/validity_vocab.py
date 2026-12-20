# -*- coding: utf-8 -*-
"""语料有效性判定页的渲染词汇表：状态文案与颜色、类型标签、总览与说明文案、判定证据 HTML。

对话框与 ValidityListPane / ValidityDetailPane 共用，避免 pane 反向 import 对话框模块。
"""

from __future__ import annotations

from collections.abc import Iterable
from html import escape

from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    KIND_GUIDE,
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    STATUS_INVALID,
    STATUS_PENDING,
    STATUS_VALID,
    HeroGroup,
    Prejudgment,
    ValidityChange,
    ValidityUnit,
    pending_counts,
)
from src.business.rag.validity_prejudge_service import MAX_BLOCK_CHARS
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html
from src.ui.shared.style import (
    DANGER,
    MUTED_TEXT,
    SUCCESS,
    TONE_DANGER,
    TONE_NEUTRAL,
    TONE_SUCCESS,
    TONE_WARNING,
    WARNING,
)

# 语料类型：(kind, 展示名)；顺序即类型切换按钮顺序
KIND_LABELS = ((KIND_GUIDE, "武将攻略"), (KIND_COMBO, "组合语料"))
UNIT_NOUN = {KIND_GUIDE: "个武将", KIND_COMBO: "对"}

# 清单分组：按武将（待判定按被调整武将归并，一名武将一行）/ 按条目（逐条与判定记录）
MODE_HERO, MODE_UNIT = "hero", "unit"
MODE_LABELS = ((MODE_HERO, "按武将"), (MODE_UNIT, "按条目"))

# 状态筛选：全部 / 待判定 / 已确认有效 / 已失效（all 为筛选专用值，不是块状态）
STATUS_FILTERS = (("all", "全部"), (STATUS_PENDING, "待判定"),
                  (STATUS_VALID, "已确认有效"), (STATUS_INVALID, "已失效"))

# 「已确认有效」= 非待判定且非失效：含基线后无调整、未经人工确认的条目
STATUS_TEXT = {STATUS_PENDING: "⚠ 待判定", STATUS_VALID: "✓ 有效", STATUS_INVALID: "✕ 已失效"}
STATUS_COLOR = {STATUS_PENDING: WARNING, STATUS_VALID: SUCCESS, STATUS_INVALID: DANGER}
STATUS_TONE = {STATUS_PENDING: TONE_WARNING, STATUS_VALID: TONE_SUCCESS, STATUS_INVALID: TONE_DANGER}

# 武将详情「名下条目」的整将判定范围：只由该武将的调整触发 → 可整将；另有其他武将 → 需逐条
WHOLE_TEXT, MIXED_TEXT = "可整将判定", "需逐条确认"

# AI 预判：武将详情徽标（全文）与清单「说明」列（压进固定列宽的短句）；预判失败用中性色，
# 它只说明这次没判出来，不代表语料有问题
PREJUDGE_TEXT = {PREJUDGE_NO_IMPACT: "AI 预判不影响", PREJUDGE_IMPACT: "AI 预判可能影响",
                 PREJUDGE_FAILED: "AI 预判失败"}
PREJUDGE_TONE = {PREJUDGE_NO_IMPACT: TONE_SUCCESS, PREJUDGE_IMPACT: TONE_WARNING,
                 PREJUDGE_FAILED: TONE_NEUTRAL}
PREJUDGE_SHORT = {PREJUDGE_NO_IMPACT: "AI 预判不影响", PREJUDGE_IMPACT: "AI 预判有影响",
                  PREJUDGE_FAILED: "AI 预判失败"}
# 预判只看了部分正文（有语料块超长、只取了开头）：说明列的短句、徽标的后缀与悬停说明
TRUNCATED_TEXT = "长文只看了开头"


def truncated_note(count: int) -> str:
    """悬停说明：截断了几块、上限多少、为什么不进批量。"""
    return (f"有 {count} 块语料超过 {MAX_BLOCK_CHARS} 字，AI 预判只依据每块开头的 {MAX_BLOCK_CHARS} 字，"
            "结论仅供参考；不进「全部判有效」，请看完证据再决定是否整将判定。")


def ai_badge(prejudgment: Prejudgment) -> tuple[str, str, str]:
    """武将详情的 AI 预判徽标：(文案, 色调, 悬停说明)。只看了开头的长文用提醒色并写明。"""
    text = PREJUDGE_TEXT[prejudgment.verdict]
    if prejudgment.affected:
        text += f" · 点名 {len(prejudgment.affected)} 条"
    tone = PREJUDGE_TONE[prejudgment.verdict]
    notes = [prejudgment.reason]
    if prejudgment.truncated:
        text += f" · {TRUNCATED_TEXT}"
        tone = TONE_WARNING
        notes.append(truncated_note(prejudgment.truncated))
    meta = " · ".join(part for part in (prejudgment.model, prejudgment.judged_at) if part)
    return text, tone, "　".join(part for part in (*notes, meta) if part)


def short_date(date: str) -> str:
    """YYYY-MM-DD → MM-DD（省略年份，压进固定列宽）；其他长度原样返回。"""
    return date[5:] if len(date) == 10 else date


def detail_text(row: ValidityUnit | HeroGroup) -> str:
    """清单「说明」列：待判定条目显示基线与最近调整，已判定显示判定日期；
    武将行显示名下待判定条数与其中可整将判定的条数，有 AI 预判时改报预判结论。"""
    if isinstance(row, HeroGroup):
        count = f"{len(row.units)} 条"
        if row.prejudge is None:
            whole = len(row.whole)
            return count if whole == len(row.units) else f"{count} · 可整将 {whole}"
        if row.prejudge.affected:
            # 说明列只有 170px：点名了几条比「可能影响」四个字更有用
            return f"{count} · AI 点名 {len(row.prejudge.affected)} 条"
        if row.prejudge.verdict == PREJUDGE_NO_IMPACT and row.prejudge.truncated:
            return f"{count} · {TRUNCATED_TEXT}"  # 同理：「不影响」没看全正文，不如直说
        return f"{count} · {PREJUDGE_SHORT[row.prejudge.verdict]}"
    if row.status == STATUS_PENDING:
        return f"基线 {short_date(row.baseline)} · 调整 {short_date(row.last_change)}"
    if row.reviewed_at:
        label = "确认" if row.status == STATUS_VALID else "失效"
        return f"{label} {short_date(row.reviewed_at)}"
    return "基线内无调整" if row.status == STATUS_VALID else "—"


def detail_tooltip(row: ValidityUnit | HeroGroup) -> str:
    """清单「说明」列的悬停说明：目前只有「长文只看了开头」需要在短句之外讲清楚。"""
    if isinstance(row, HeroGroup) and row.prejudge is not None and row.prejudge.truncated:
        return truncated_note(row.prejudge.truncated)
    return ""


def overview_text(units: Iterable[ValidityUnit]) -> str:
    """总览文案：待判定 N（攻略 x 个武将 · 配队 y 对）· 已判定 Z。"""
    units = list(units)
    pending = pending_counts(units)
    judged = sum(1 for unit in units if unit.reviewed_at)
    return (f"待判定 {sum(pending.values())}"
            f"（攻略 {pending[KIND_GUIDE]} 个武将 · 配队 {pending[KIND_COMBO]} 对）· 已判定 {judged}")


def banner(unit: ValidityUnit) -> tuple[str, str, str]:
    """条目详情基线横幅：(标题, 说明, 色调)——让判定依据一眼可见。"""
    note = f"：{unit.note}" if unit.note else ""
    exempt = len(unit.exempt_changes)
    if unit.status == STATUS_PENDING:
        return ("基线之后有官方调整，请对照判断内容是否仍有效",
                f"基线 {unit.baseline} · 最近调整 {unit.last_change} · 共 {len(unit.changes)} 次调整"
                + (f" · 另有 {exempt} 次只改标点 / 空白的调整，不触发判定" if exempt else ""),
                TONE_WARNING)
    if unit.status == STATUS_INVALID:
        return "已人工判定失效，不再注入 RAG", f"判定于 {unit.reviewed_at}{note}", TONE_DANGER
    if unit.reviewed_at:
        return "已人工确认有效", f"确认于 {unit.reviewed_at}，之后无新调整{note}", TONE_SUCCESS
    if exempt:
        return ("基线之后的调整只改了标点 / 空白，不触发判定",
                f"基线 {unit.baseline} · 共 {exempt} 次措辞级调整", TONE_NEUTRAL)
    return "基线之后无官方调整", f"基线 {unit.baseline}", TONE_NEUTRAL


def hero_banner(group: HeroGroup) -> tuple[str, str, str]:
    """武将详情横幅：名下多少条可整将判定、多少条需逐条确认。"""
    whole, mixed = len(group.whole), len(group.mixed)
    message = (f"最近调整 {group.last_change} · 共 {len(group.changes)} 次调整"
               f" · 可整将判定有效 {whole} 条")
    if mixed:
        message += f" · 另有 {mixed} 条同时被其他武将的调整触发，需逐条确认"
    # 标题长度与条目详情的横幅标题相当：横幅标题不折行，它的宽度决定详情区的最小宽度
    return "武将调整后语料待判定，请对照判断是否仍有效", message, TONE_WARNING


def evidence_html(changes: Iterable[ValidityChange], *, show_hero: bool = False) -> str:
    """判定证据 HTML：逐次官方调整（日期·类型·公告标题）+ 各技能修改前后的字符级对比。

    公告来源的技能条目有修改前/后全文，出字符级差异（同索引精化待复核）；A 类快照
    只有文字说明时出说明行。配队的调整按武将名标注（两武将任一的调整都会触发），
    武将详情里的证据都是该武将自己的调整，不重复标注。
    """
    parts: list[str] = []
    for change in changes:
        head = f"<b>{escape(short_date(change.date))} · {escape(change.change_type)}</b>"
        extras = []
        if show_hero and change.hero:
            extras.append(escape(change.hero))
        if change.title:
            extras.append(f"公告《{escape(change.title)}》")
        if extras:
            head += f' <span style="color: {MUTED_TEXT};">{"　".join(extras)}</span>'
        parts.append(f'<div style="margin-top: 8px;">{head}</div>')
        if change.note and not change.skills:
            parts.append(f'<div style="color: {MUTED_TEXT};">{escape(change.note)}</div>')
        for skill in change.skills:
            name = escape(skill["skill"]) or "（公告未注明技能）"
            if skill["before"] and skill["after"]:
                parts.append(f'<div style="margin-top: 4px;">{name}</div>')
                parts.append(rows_to_html(build_diff_rows(skill["before"], skill["after"])))
            else:
                parts.append(f'<div style="margin-top: 4px;">{name}：{escape(skill["note"])}</div>')
    return "".join(parts)
