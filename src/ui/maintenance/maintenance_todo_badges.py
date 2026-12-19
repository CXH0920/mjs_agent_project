# -*- coding: utf-8 -*-
"""知识库维护·待办呈现（maintenance_todo_badges.py）。

把审计条目与提案待处理数换算成界面数字与文案：左栏各项的角标（数量、是否错误级、
悬停明细）、操作栏「索引精化」按钮文案、页面状态摘要，以及「本周待办」六步各自的
待处理数、摘要与下一步（weekly_steps）和收起时的一行导语。
纯函数无 Qt 控件依赖；数量取审计条目给出的对象数（见 AuditIssue.count），
没有结构化清单的按 1，不解析文案。
"""

from __future__ import annotations

from dataclasses import dataclass

from src.business.rag.audit_service import AuditIssue
from src.ui.shared.style import TONE_SUCCESS, TONE_WARNING

# 没有落点页签（target_tab 为空）但归属某个左栏项的条目类型 → 左栏项 key。
# 「武将数据疑未同步」「时间轴缺失」不在此列：处置分别是更新武将数据与补齐说明，
# 都不在武将语料行上，只在待办条给动作（其余类型按 target_tab 去掉「维护」后缀得到 key，
# 如「武将分类维护」→「武将分类」）
_KIND_TO_KEY = {
    "hero_corpus_stale": "武将语料",
}
# 精化时效三类条目的入口是操作栏「索引精化」的「待复核」范围（不是左栏行）
_REVIEW_KINDS = frozenset({"curated_stale", "curated_stale_possible", "card_curated_stale"})

# 「本周待办」六步：编号即处理次序。先判定后精化——已失效的语料不必再花精化工夫；
# 索引同步收尾——向量检索要等判定与精化落定后重建才反映得出来
STEP_SOURCES, STEP_REBUILD, STEP_VALIDITY, STEP_REFINE, STEP_RULE_DOC, STEP_INDEX = range(1, 7)
_STEP_TITLES = ("数据源维护", "重建语料", "有效性判定", "索引精化", "元规则母本", "同步向量索引")
# 归「数据源维护」一步的落点页签，以及处置是更新武将数据 / 补齐时间轴的两类同步风险条目
_SOURCE_TABS = frozenset({"武将分类维护", "专属牌维护", "卡牌点数维护", "装备属性维护"})
_SYNC_RISK_KINDS = frozenset({"heroes_unsynced", "timeline_missing"})
_VALIDITY_KINDS = frozenset({"guide_validity_pending", "combo_validity_pending"})
# 向量索引落后于语料 / 尚未建成 / 上次重建中断：与页面级结果条留「立即同步」的口径一致
_INDEX_STALE = ("待同步", "未构建", "未完成")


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


@dataclass(frozen=True)
class TodoStep:
    """「本周待办」的一步；待处理数为 0 即该步已完成。"""

    order: int
    title: str
    count: int                       # 待处理对象数
    summary: str                     # 待处理内容；已完成时为空串
    action_text: str                 # 该步的下一步按钮文案
    issues: tuple[AuditIssue, ...]   # 归入本步的审计条目（展开时逐条给动作）


def issue_step(issue: AuditIssue) -> int | None:
    """审计条目归入的待办步骤；None 表示不属于任何步骤（如审计自身失败），在待办条里单列。"""
    if issue.kind in _SYNC_RISK_KINDS or issue.target_tab in _SOURCE_TABS:
        return STEP_SOURCES
    if issue.kind == "hero_corpus_stale":
        return STEP_REBUILD
    if issue.kind in _VALIDITY_KINDS:
        return STEP_VALIDITY
    if issue.kind == "pending_refinement" or issue.kind in _REVIEW_KINDS:
        return STEP_REFINE
    if issue.kind == "rule_doc_triage_backlog":
        return STEP_RULE_DOC
    return None


def _joined(parts: list[str]) -> str:
    return "、".join(part for part in parts if part)


def weekly_steps(issues: list[AuditIssue], rows: list[dict], proposal_pending: int = 0,
                 index_row: dict | None = None) -> list[TodoStep]:
    """「本周待办」六步各自的待处理数、摘要与下一步；数字与左栏角标、精化按钮同源。

    rows 为语料任务状态行（task_states）；index_row 为向量索引状态行（缺省按「最新」）。
    """
    grouped: dict[int, list[AuditIssue]] = {order: [] for order in range(STEP_SOURCES, STEP_INDEX + 1)}
    for issue in issues:
        if (order := issue_step(issue)) is not None:
            grouped[order].append(issue)

    def counted(order: int) -> int:
        return sum(issue_count(issue) for issue in grouped[order])

    def step(order: int, count: int, summary: str, action: str) -> TodoStep:
        return TodoStep(order, _STEP_TITLES[order - 1], count, summary if count else "",
                        action, tuple(grouped[order]))

    stale = sum(row["status"] == "待重建" for row in rows)
    missing = sum(row["status"] == "缺源" for row in rows)
    # 武将语料内容落后多数时候左栏已显示「待重建」；两者都没报时以审计条目为准
    rebuild = stale + missing or len(grouped[STEP_REBUILD])
    guide = next((issue_count(i) for i in grouped[STEP_VALIDITY]
                  if i.kind == "guide_validity_pending"), 0)
    combo = next((issue_count(i) for i in grouped[STEP_VALIDITY]
                  if i.kind == "combo_validity_pending"), 0)
    pending = next((issue_count(i) for i in grouped[STEP_REFINE] if i.kind == "pending_refinement"), 0)
    review = sum(issue_count(i) for i in grouped[STEP_REFINE] if i.kind in _REVIEW_KINDS)
    backlog = counted(STEP_RULE_DOC)
    index_status = index_row["status"] if index_row else "最新"
    return [
        step(STEP_SOURCES, counted(STEP_SOURCES), f"{counted(STEP_SOURCES)} 项待处理", "去处理"),
        step(STEP_REBUILD, rebuild,
             _joined([f"{stale} 项待重建" if stale else "",
                      f"{missing} 项缺源" if missing else ""]) or "武将语料内容过期",
             "去重建"),
        step(STEP_VALIDITY, guide + combo,
             _joined([f"攻略 {guide} 个武将" if guide else "",
                      f"配队 {combo} 对" if combo else ""]) + "待判定",
             "去判定"),
        step(STEP_REFINE, pending + review,
             _joined([f"{pending} 块待精化" if pending else "",
                      f"{review} 块待复核" if review else ""]), "去精化"),
        step(STEP_RULE_DOC, backlog + proposal_pending,
             _joined([f"{backlog} 条变更未分诊" if backlog else "",
                      f"{proposal_pending} 条提案待处理" if proposal_pending else ""]),
             "去分诊" if backlog else "去处理"),
        TodoStep(STEP_INDEX, _STEP_TITLES[STEP_INDEX - 1], int(index_status in _INDEX_STALE),
                 f"向量索引{index_status}" if index_status in _INDEX_STALE else "", "立即同步", ()),
    ]


def blocked_by(steps: list[TodoStep], order: int) -> int | None:
    """该步之前还有未完成的步骤时，返回其中最早的一步（即当前的「下一步」）；没有则 None。"""
    return next((step.order for step in steps if step.order < order and step.count), None)


def unassigned_issues(issues: list[AuditIssue]) -> list[AuditIssue]:
    """不属于任何待办步骤的条目（如审计自身失败）：在待办条里单列，不并入步骤。"""
    return [issue for issue in issues if issue_step(issue) is None]


def todo_headline(steps: list[TodoStep], others: list[AuditIssue]) -> str:
    """待办条收起时的一行：下一步做什么、还剩几步、有无步骤之外的提示。"""
    todo = [step for step in steps if step.count]
    if not todo:
        return "本周待办已全部完成" + (f"；另有 {len(others)} 条提示需留意" if others else "")
    text = f"下一步「{todo[0].order} {todo[0].title}」：{todo[0].summary}"
    if len(todo) > 1:
        text += f"；另有 {len(todo) - 1} 步待处理"
    if others:
        text += f"；{len(others)} 条提示需留意"
    return text


def banner_order(issues: list[AuditIssue]) -> list[AuditIssue]:
    """待办条展开时同一组内的顺序：错误在前、待办在后；同级保持审计给出的问题轻重次序。"""
    return sorted(issues, key=lambda issue: issue.severity != "error")
