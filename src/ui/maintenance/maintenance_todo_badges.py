# -*- coding: utf-8 -*-
"""知识库维护·待办呈现（maintenance_todo_badges.py）。

把审计条目与提案待处理数换算成界面数字与文案：左栏各项的角标（数量、是否错误级、
悬停明细）、操作栏「索引精化」按钮文案、页面状态摘要、横幅收起时的一行摘要。
纯函数无 Qt 控件依赖；数量取审计条目给出的对象数（见 AuditIssue.count），
没有结构化清单的按 1，不解析文案。
"""

from __future__ import annotations

from src.business.rag.audit_service import AuditIssue
from src.ui.shared.style import TONE_SUCCESS, TONE_WARNING

# 没有落点页签（target_tab 为空）但归属某个左栏项的条目类型 → 左栏项 key。
# 「武将数据疑未同步」「时间轴缺失」不在此列：处置分别是更新武将数据与补齐说明，
# 都不在武将语料行上，只在横幅给动作（其余类型按 target_tab 去掉「维护」后缀得到 key，
# 如「武将分类维护」→「武将分类」）
_KIND_TO_KEY = {
    "hero_corpus_stale": "武将语料",
}
# 精化时效三类条目的入口是操作栏「索引精化」的「待复核」范围（不是左栏行）
_REVIEW_KINDS = frozenset({"curated_stale", "curated_stale_possible", "card_curated_stale"})


def issue_count(issue: AuditIssue) -> int:
    """待处理对象数：审计显式给出优先；带结构化清单的取清单长度；没有自然数量的按 1。"""
    if issue.count is not None:
        return issue.count
    return len(issue.target) if isinstance(issue.target, (list, tuple)) else 1


def _nav_key(issue: AuditIssue) -> str:
    """审计条目归属的左栏项；空串表示不占左栏角标（全局提示、审计自身失败，
    以及数量显示在操作栏「索引精化」按钮上的精化条目）。

    落点是操作栏入口的条目 target_tab 为「索引精化」，不是左栏项名。
    """
    if issue.kind in _REVIEW_KINDS or issue.kind == "pending_refinement":
        return ""
    if issue.kind in _KIND_TO_KEY:
        return _KIND_TO_KEY[issue.kind]
    return issue.target_tab.removesuffix("维护")


def nav_badges(issues: list[AuditIssue], proposal_pending: int = 0) -> dict[str, tuple[int, bool, str]]:
    """左栏项 key → (待处理对象数, 是否错误级, 悬停明细)。

    「元规则母本」另计提案待处理数：读完提案清单即知，不需要跑脚本。
    """
    rows: dict[str, list[tuple[int, bool, str]]] = {}
    for issue in issues:
        key = _nav_key(issue)
        if key:
            rows.setdefault(key, []).append(
                (issue_count(issue), issue.severity == "error", issue.message))
    if proposal_pending:
        rows.setdefault("元规则母本", []).append(
            (proposal_pending, False, f"提案 {proposal_pending} 条待处理（提案工作台）"))
    return {
        key: (sum(count for count, _danger, _message in items),
              any(danger for _count, danger, _message in items),
              "\n".join(("错误：" if danger else "待办：") + message
                        for _count, danger, message in items))
        for key, items in rows.items()
    }


def refinement_counts(issues: list[AuditIssue], pending: int) -> tuple[int, int]:
    """(待精化块数, 待复核块数)：待复核 = 三类时效条目的对象数之和。"""
    review = sum(issue_count(issue) for issue in issues if issue.kind in _REVIEW_KINDS)
    return pending, review


def refine_button_text(pending: int, review: int) -> str:
    """「索引精化（7 · 3 待复核）」，没有待精化块时只报待复核；两样都没有时带 ✓ 但仍可进入管理已精化块。"""
    if not pending and not review:
        return "索引精化 ✓"
    counts = [str(pending)] if pending else []
    if review:
        counts.append(f"{review} 待复核")
    return f"索引精化（{' · '.join(counts)}）"


def status_summary(rows: list[dict], issues: list[AuditIssue], index_row: dict) -> tuple[str, str]:
    """全局操作栏状态摘要（文案, 语气）：语料 N 最新 · N 待重建 · 提示 N · 索引状态。"""
    fresh = sum(row["status"] == "最新" for row in rows)
    stale = sum(row["status"] == "待重建" for row in rows)
    missing = sum(row["status"] == "缺源" for row in rows)
    index_stale = index_row["status"] != "最新"
    if stale or missing or index_stale:
        parts = [f"语料 {fresh} 最新"]
        if stale:
            parts.append(f"{stale} 待重建")
        if missing:
            parts.append(f"{missing} 缺源")
        if issues:
            parts.append(f"提示 {len(issues)}")
        if index_stale:
            parts.append(f"索引{index_row['status']}")
        return " · ".join(parts), TONE_WARNING
    summary = "所有语料与数据源一致"
    if issues:
        summary += f" · 提示 {len(issues)}"
    return summary, TONE_SUCCESS


def banner_summary(issues: list[AuditIssue]) -> str:
    """横幅收起时的一行摘要：共几条待办、其中几条错误；明细展开看，数量看左栏角标。"""
    errors = sum(issue.severity == "error" for issue in issues)
    text = f"共 {len(issues)} 条待办"
    if errors:
        text += f"，其中错误 {errors} 条"
    return text + "（各对象数量见左栏角标）"


def banner_order(issues: list[AuditIssue]) -> list[AuditIssue]:
    """横幅展开时的顺序：错误在前、待办在后；同级保持审计给出的问题轻重次序。"""
    return sorted(issues, key=lambda issue: issue.severity != "error")
