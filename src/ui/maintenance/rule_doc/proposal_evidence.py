# -*- coding: utf-8 -*-
"""元规则维护·提案项证据渲染（proposal_evidence.py）。

把分诊条目关联的数据变更证据（rule_doc_triage_service 的 change.evidence）渲染为
新旧对照 HTML：变更技能的描述/结算走 Git 风格差异（复用 rich_diff），新增武将列全部
技能，属性变更列旧值→新值，同武将其他技能列当前全文。另含提案项的差异对比
（文档当前行 vs 建议文本）与文档上下文（目标行高亮）。供审阅窗口左侧的三个
证据页签使用——审阅者不离开界面就能看到大模型判定所依据的技能原文与落位。
"""

from __future__ import annotations

import html
import re

from src.business.rag import rule_doc_service as rds
from src.business.rag.rule_doc_triage_service import KIND_LABELS
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html

_TITLE_STYLE = "font-weight: bold; color: #1f2933; margin-top: 10px;"
_HIGHLIGHT_STYLE = "background-color: #fff3cd; font-weight: bold;"
_CONTEXT_RADIUS = 6


def _title(text: str) -> str:
    return '<p style="%s">%s</p>' % (_TITLE_STYLE, html.escape(text))


def _skill_html(skill: dict) -> str:
    return "<p>◆ %s</p><p>描述：%s</p><p>结算：%s</p>" % tuple(
        html.escape(skill.get(key) or "（无）") for key in ("name", "description", "settlement"))


def build_evidence_html(change: dict) -> str:
    """单条数据变更的证据 HTML；无证据字段时返回占位说明。"""
    evidence = change.get("evidence") or {}
    kind = change.get("kind", "")
    parts = [_title("%s｜%s｜%s" % (KIND_LABELS.get(kind, kind), change.get("name", ""),
                                    change.get("summary", "")))]
    old, new = evidence.get("old"), evidence.get("new")
    if kind == "new_hero":
        parts.append(_title("全部技能（均为新增）"))
        parts += [_skill_html(s) for s in evidence.get("skills", [])]
    elif old and new:
        parts += [_title("技能描述（修改前 → 修改后）"),
                  rows_to_html(build_diff_rows(old["description"], new["description"])),
                  _title("结算详情（修改前 → 修改后）"),
                  rows_to_html(build_diff_rows(old["settlement"], new["settlement"]))]
    elif new:
        parts += [_title("新增技能"), _skill_html(new)]
    elif old:
        parts += [_title("已删除技能（修改前文本）"), _skill_html(old)]
    if evidence.get("old_name"):
        parts.append("<p>改名前：%s</p>" % html.escape(evidence["old_name"]))
    if evidence.get("scalars"):
        parts.append(_title("属性变更"))
        parts += ["<p>%s：%s → %s</p>" % (html.escape(str(s["label"])), html.escape(str(s["old"])),
                                         html.escape(str(s["new"]))) for s in evidence["scalars"]]
    if evidence.get("siblings"):
        parts.append(_title("同武将其他技能（当前文本，仅供识别技能间联动）"))
        parts += [_skill_html(s) for s in evidence["siblings"]]
    return "".join(parts)


def build_diff_html(doc_path, item: dict) -> str:
    """提案项的差异对比：修订类用文档当前行 vs 建议文本；新增类整行绿增。

    doc_path 为 None（独立构造、未带母本）时，需要读文档的修订类给占位说明。
    """
    ptype = item.get("type", "")
    if ptype == rds.NONE_TYPE:
        return "<p>分诊判定：该变更不涉及 T0 语义，无需动母本。</p>"
    if ptype == rds.FAILED_TYPE:
        return "<p>该变更未能完成大模型判定：请改判类型，或驳回。</p>"
    official = (item.get("edited_text") or item.get("suggested_text") or "").strip()
    target_is_faq = bool(re.match(r"faq_\d+", str(item.get("target", ""))))
    local = rds.doc_target_line(doc_path, item) if doc_path else None
    if ptype == "faq_revise" or (ptype == rds.GUIDE_TYPE and target_is_faq):
        if local is None:
            local = "（未找到目标行：文档可能已变化）" if doc_path else "（未提供母本文档，无法与当前行对比）"
        elif ptype == "faq_revise" and local.startswith("|"):
            # 与脚本实合入共用同一替换规则（#A7）
            official = rds.build_faq_revise_row(local, official)
        return rows_to_html(build_diff_rows(local, official))
    if ptype == rds.GUIDE_TYPE:
        # 修订指引不自动合入：给出定位说明与建议内容，由人工按修订流程落地
        return ("<p>需人工修订小节 %s 内的既有条目（不会自动合入）。请对照「文档上下文」定位，"
                "建议改为：</p>%s" % (html.escape(str(item.get("target", "?"))), rows_to_html(
                    build_diff_rows("（请在文档上下文中找到需修订的原行）", official))))
    if ptype == "row_revise":
        if local is None:
            local = "（未找到目标行：old_text 不匹配，文档可能已变化）" if doc_path else "（未提供母本文档，无法与当前行对比）"
        return rows_to_html(build_diff_rows(local, official))
    # 新增类（faq_new / term_new / section_new）
    if ptype == "section_new":
        hint = "（新增小节，将追加到第 %s 章末尾）" % html.escape(str(item.get("target", "?")))
    else:
        hint = "（新增内容，当前文档无对应行）"
    return rows_to_html(build_diff_rows(hint, official))


def _anchor_index(lines: list[str], item: dict) -> int:
    """上下文里要高亮的行：FAQ 行 / 修订类的原行；找不到或新增类则高亮章节标题（首行）。"""
    match = re.match(r"faq_(\d+)", str(item.get("target", "")))
    if match:
        return next((i for i, line in enumerate(lines)
                     if re.match(r"^\|\s*%s\s*\|" % match.group(1), line)), 0)
    if item.get("type") == "row_revise":
        old = str(item.get("old_text") or "").strip()
        return next((i for i, line in enumerate(lines) if line.strip() == old), 0)
    return 0


def build_context_html(doc_path, item: dict) -> str:
    """目标位置附近的文档上下文，目标行高亮；未带文档或找不到位置时给出占位说明。"""
    context = rds.doc_section_context(doc_path, item.get("target", ""), _CONTEXT_RADIUS) if doc_path else None
    if not context:
        return "<p>（未找到目标位置上下文）</p>"
    lines = context.splitlines()
    anchor = _anchor_index(lines, item)
    return "".join(
        '<p style="%s">%s</p>' % (_HIGHLIGHT_STYLE if i == anchor else "",
                                  html.escape(line) or "&nbsp;")
        for i, line in enumerate(lines))
