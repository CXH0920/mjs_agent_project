# -*- coding: utf-8 -*-
"""元规则维护·提案变更原文渲染（proposal_evidence.py）。

把分诊条目关联的数据变更证据（rule_doc_triage_service 的 change.evidence）渲染为
新旧对照 HTML：变更技能的描述/结算走 Git 风格差异（复用 rich_diff），新增武将列全部
技能，属性变更列旧值→新值，同武将其他技能列当前全文。供提案详情对话框的
「变更原文」页签使用——审阅者不离开界面就能看到大模型判定所依据的技能原文。
"""

from __future__ import annotations

import html

from src.business.rag.rule_doc_triage_service import KIND_LABELS
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html

_TITLE_STYLE = "font-weight: bold; color: #1f2933; margin-top: 10px;"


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
