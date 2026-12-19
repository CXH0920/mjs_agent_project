# -*- coding: utf-8 -*-
"""待办呈现换算（maintenance_todo_badges）：审计条目 → 左栏角标 / 精化按钮 / 状态摘要 / 本周待办六步。

数字只在这里算一遍，面板各处（左栏、操作栏、待办条）不再各自数各自的。
"""

from __future__ import annotations

from src.business.rag.audit_service import AuditIssue
from src.ui.maintenance.maintenance_todo_badges import (
    banner_order,
    blocked_by,
    nav_badges,
    refine_button_text,
    refinement_counts,
    status_summary,
    todo_headline,
    unassigned_issues,
    weekly_steps,
)
from src.ui.shared.style import TONE_SUCCESS, TONE_WARNING


def _row(name: str, status: str = "最新") -> dict:
    return {"name": name, "status": status}


def test_nav_badges_sum_counts_and_join_tooltips_per_item() -> None:
    """同一左栏项的多条待办数量相加、悬停逐条列出；数量优先取审计给出的 count，其次清单长度。"""
    badges = nav_badges([
        AuditIssue(kind="unclassified_hero", message="未归类武将：刘备、孙权",
                   target_tab="武将分类维护", target=["刘备", "孙权"]),
        AuditIssue(kind="orphan_category_key", message="分类表引用未知武将：贾诩",
                   target_tab="武将分类维护", target=[("爆发型", "贾诩")]),
        AuditIssue(kind="hero_corpus_stale", message="武将语料与 heroes.json 不一致 3 处",
                   target=[{"hero": "A"}, {"hero": "B"}, {"hero": "C"}]),
    ])
    assert badges == {
        "武将分类": (3, False, "待办：未归类武将：刘备、孙权\n待办：分类表引用未知武将：贾诩"),
        "武将语料": (3, False, "待办：武将语料与 heroes.json 不一致 3 处"),
    }


def test_nav_badges_mark_errors_and_carry_proposal_pending() -> None:
    """错误级条目让所在项角标标红（任一条错误即红）；提案待处理数并入「元规则母本」；
    没有左栏落点的全局条目与精化条目不占角标（前者只在横幅，后者在精化按钮）；
    「武将数据疑未同步」「时间轴缺失」处置不在任何左栏行上，同样只在横幅给动作。"""
    badges = nav_badges([
        AuditIssue(kind="card_points_structure", message="卡牌点数结构非法",
                   target_tab="卡牌点数维护", severity="error", count=1),
        AuditIssue(kind="bad_card_point", message="点数异常：闪", target_tab="卡牌点数维护",
                   target=["闪"]),
        AuditIssue(kind="audit_self_failed", message="审计自身失败", severity="error", count=1),
        AuditIssue(kind="timeline_missing", message="时间轴未初始化", count=1),
        AuditIssue(kind="heroes_unsynced", message="heroes.json 疑未同步 2 人", count=2),
        AuditIssue(kind="pending_refinement", message="索引字段待精化 5 块",
                   target_tab="索引精化", count=5),
        AuditIssue(kind="curated_stale", message="可能过时 2 处",
                   target_tab="索引精化", target=[{"hero": "A"}, {"hero": "B"}]),
    ], proposal_pending=4)
    assert badges == {
        "卡牌点数": (2, True, "错误：卡牌点数结构非法\n待办：点数异常：闪"),
        "元规则母本": (4, False, "待办：提案 4 条待处理（提案工作台）"),
    }


def test_refinement_counts_and_button_text() -> None:
    """待复核 = 三类时效条目的对象数之和；按钮文案随两数有无取舍，避免出现「0 ·」。"""
    issues = [
        AuditIssue(kind="pending_refinement", message="索引字段待精化 2 块", count=2),
        AuditIssue(kind="curated_stale", message="可能过时", target=[{"hero": "A"}, {"hero": "B"}]),
        AuditIssue(kind="card_curated_stale", message="卡牌过时", target=[{"card": "闪"}]),
        AuditIssue(kind="unclassified_hero", message="无关条目", target=["刘备", "孙权"]),
    ]
    assert refinement_counts(issues, 7) == (7, 3)
    assert refine_button_text(7, 3) == "索引精化（7 · 3 待复核）"
    assert refine_button_text(7, 0) == "索引精化（7）"
    assert refine_button_text(0, 3) == "索引精化（3 待复核）"
    assert refine_button_text(0, 0) == "索引精化 ✓"


def test_status_summary_counts_corpus_states_and_tone() -> None:
    """有落后/缺源/索引落后时逐项列出并告警；全部一致为成功语气；待办条数两种情况都带。"""
    rows = [_row("甲"), _row("乙"), _row("丙", "待重建"), _row("丁", "缺源"), _row("戊", "待重建")]
    index_ok = {"name": "向量索引", "status": "最新"}
    assert status_summary(rows, [], index_ok) == ("语料 2 最新 · 2 待重建 · 1 缺源", TONE_WARNING)
    assert status_summary(rows, [AuditIssue(kind="x", message="m")], index_ok) == (
        "语料 2 最新 · 2 待重建 · 1 缺源 · 提示 1", TONE_WARNING)
    assert status_summary([_row("甲")], [], {"name": "向量索引", "status": "待同步"}) == (
        "语料 1 最新 · 索引待同步", TONE_WARNING)
    assert status_summary([_row("甲")], [], index_ok) == ("所有语料与数据源一致", TONE_SUCCESS)
    assert status_summary([_row("甲")], [AuditIssue(kind="x", message="m")], index_ok) == (
        "所有语料与数据源一致 · 提示 1", TONE_SUCCESS)


def test_weekly_steps_fix_order_counts_and_next_actions() -> None:
    """六步固定次序，各步数字来源互不重叠：数据源（四面板条目 + 同步风险）、重建（语料状态行）、
    判定（攻略/配队条目）、精化（待精化 + 待复核）、母本（分诊欠账 + 提案待处理）、索引同步。"""
    issues = [
        AuditIssue(kind="unclassified_hero", message="未归类", target_tab="武将分类维护", target=["张华"]),
        AuditIssue(kind="heroes_unsynced", message="疑未同步", count=2),
        AuditIssue(kind="hero_corpus_stale", message="武将语料不一致", target=[{"hero": "甲"}]),
        AuditIssue(kind="guide_validity_pending", message="攻略待判定", count=3),
        AuditIssue(kind="combo_validity_pending", message="配队待判定", count=110),
        AuditIssue(kind="pending_refinement", message="待精化", count=7),
        AuditIssue(kind="curated_stale", message="待复核", target=[{"hero": "甲"}]),
        AuditIssue(kind="rule_doc_triage_backlog", message="未分诊", target_tab="元规则母本维护", count=4),
    ]
    rows = [_row("甲"), _row("乙", "待重建"), _row("丙", "待重建"), _row("丁", "缺源")]
    steps = weekly_steps(issues, rows, proposal_pending=5,
                         index_row={"name": "向量索引", "status": "待同步"})
    assert [(step.order, step.title) for step in steps] == [
        (1, "数据源维护"), (2, "重建语料"), (3, "有效性判定"),
        (4, "索引精化"), (5, "元规则母本"), (6, "同步向量索引"),
    ]
    assert [(step.count, step.summary, step.action_text) for step in steps] == [
        (3, "3 项待处理", "去处理"),
        (3, "2 项待重建、1 项缺源", "去重建"),            # 左栏已报「待重建」时不与条目重复计
        (113, "攻略 3 个武将、配队 110 对待判定", "去判定"),
        (8, "7 块待精化、1 块待复核", "去精化"),
        (9, "4 条变更未分诊、5 条提案待处理", "去分诊"),
        (1, "向量索引待同步", "立即同步"),
    ]
    assert [issue.kind for issue in steps[0].issues] == ["unclassified_hero", "heroes_unsynced"]
    assert steps[5].issues == ()  # 索引同步没有审计条目，动作是页面级的


def test_weekly_steps_blank_when_done_and_fallbacks() -> None:
    """已完成的步骤待处理数为 0、摘要为空；索引状态缺省按「最新」；左栏没报「待重建」而审计
    报武将语料内容落后时，重建步以条目为准；只剩提案待处理时按钮是「去处理」。"""
    steps = weekly_steps([], [_row("甲")])
    assert [(step.count, step.summary) for step in steps] == [(0, "")] * 6
    stale = weekly_steps([AuditIssue(kind="hero_corpus_stale", message="m", target=[{"hero": "甲"}])],
                         [_row("甲")])
    assert (stale[1].count, stale[1].summary) == (1, "武将语料内容过期")
    proposals = weekly_steps([], [], proposal_pending=2)
    assert [(step.count, step.summary, step.action_text) for step in proposals] == [
        (0, "", "去处理"), (0, "", "去重建"), (0, "", "去判定"),
        (0, "", "去精化"), (2, "2 条提案待处理", "去处理"), (0, "", "立即同步"),
    ]


def test_blocked_by_unassigned_and_headline() -> None:
    """前序未完成时给出应先完成的步骤号；不属于任何步骤的条目单列；收起时的一行只说下一步，
    并带其余待处理步数与步骤外提示数，全部完成时另起一句。"""
    issues = [
        AuditIssue(kind="combo_validity_pending", message="配队待判定", count=2),
        AuditIssue(kind="audit_self_failed", message="审计自身失败", severity="error"),
    ]
    steps = weekly_steps(issues, [_row("甲", "待重建")])
    assert blocked_by(steps, 3) == 2
    assert blocked_by(steps, 2) is None
    assert [issue.kind for issue in unassigned_issues(issues)] == ["audit_self_failed"]
    assert todo_headline(steps, unassigned_issues(issues)) == (
        "下一步「2 重建语料」：1 项待重建；另有 1 步待处理；1 条提示需留意")
    index_only = weekly_steps([], [], index_row={"name": "向量索引", "status": "未构建"})
    assert todo_headline(index_only, []) == "下一步「6 同步向量索引」：向量索引未构建"
    only_rebuild = steps[:2] + weekly_steps([], [_row("甲")])[2:]  # 只有第 2 步未完成
    assert todo_headline(only_rebuild, []) == "下一步「2 重建语料」：1 项待重建"
    done = weekly_steps([], [_row("甲")])
    assert todo_headline(done, []) == "本周待办已全部完成"
    assert todo_headline(done, issues[1:]) == "本周待办已全部完成；另有 1 条提示需留意"


def test_banner_order_puts_errors_first() -> None:
    """同一组内展开时错误在前，同级保持审计给出的轻重次序。"""
    first = AuditIssue(kind="unclassified_hero", message="未归类")
    error = AuditIssue(kind="equip_attrs_unreadable", message="装备属性源缺失", severity="error")
    second = AuditIssue(kind="missing_settlement", message="结算缺失")
    assert banner_order([first, error, second]) == [error, first, second]
