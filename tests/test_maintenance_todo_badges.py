# -*- coding: utf-8 -*-
"""待办呈现换算（maintenance_todo_badges）：审计条目 → 左栏角标 / 精化按钮 / 状态摘要 / 横幅摘要。

数字只在这里算一遍，面板各处（左栏、操作栏、横幅）不再各自数各自的。
"""

from __future__ import annotations

from src.business.rag.audit_service import AuditIssue
from src.ui.maintenance.maintenance_todo_badges import (
    banner_order,
    banner_summary,
    nav_badges,
    refine_button_text,
    refinement_counts,
    status_summary,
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


def test_banner_summary_and_order_put_errors_first() -> None:
    """收起时一行总数（错误单列）；展开时错误在前，同级保持审计给出的轻重次序。"""
    first = AuditIssue(kind="unclassified_hero", message="未归类")
    error = AuditIssue(kind="equip_attrs_unreadable", message="装备属性源缺失", severity="error")
    second = AuditIssue(kind="missing_settlement", message="结算缺失")
    assert banner_summary([first, error, second]) == "共 3 条待办，其中错误 1 条（各对象数量见左栏角标）"
    assert banner_summary([first, second]) == "共 2 条待办（各对象数量见左栏角标）"
    assert banner_order([first, error, second]) == [error, first, second]
