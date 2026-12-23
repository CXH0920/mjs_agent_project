# -*- coding: utf-8 -*-
"""知识库维护工作台测试：审计摘要与面板渲染。

task_states / index_state 纯函数用例已随判定下沉迁往
tests/test_corpus_freshness.py（P0-2）；此处保留面板 UI 用例。
"""

from __future__ import annotations

import json
import os
import time
from pathlib import Path
from types import SimpleNamespace

from PySide6.QtCore import QPoint, Qt
from PySide6.QtWidgets import QApplication, QLabel, QMessageBox, QPushButton
from src.business.maintenance.maintenance_repositories import build
from src.business.rag.audit_service import AuditIssue, audit_summary
from src.ui.maintenance import rag_maintenance_panel as rag_panel
from src.ui.maintenance.maintenance_todo_badges import unassigned_issues, weekly_steps
from src.ui.maintenance.rag_maintenance_panel import (
    INDEX_TASK_NAME,
    RagMaintenancePanel,
    index_state,
)
from src.ui.maintenance.rule_doc.script_feedback import APPLY_NOTICE_CODE, APPLY_NOTICE_NOTE
from src.ui.maintenance.weekly_todo_banner import issue_button_text
from src.ui.shared.style import TONE_DANGER, TONE_PROPERTY, TONE_WARNING


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _panel(root: Path) -> RagMaintenancePanel:
    """构造带注入仓储的面板（组合根 build 的测试等价物）。"""
    return RagMaintenancePanel(root, repositories=build(root))


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _utime(path: Path, mtime: float) -> None:
    os.utime(path, (mtime, mtime))


def _issue_texts(issues: list[AuditIssue]) -> str:
    """AuditIssue 列表 → 纯文本（断言便捷转换）。"""
    return "\n".join(issue.message for issue in issues)


def _make_root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    now = time.time()
    # 数据源
    _write(root / "data" / "heroes.json", [{"id": 1, "name": "乐广"}, {"id": 2, "name": "张华"}])
    _write(root / "data" / "cards.json", [{"id": "8", "name": "杀"}])
    _write(root / "data" / "card_annotations.json", {"annotations": []})
    _write(root / "data" / "special_cards.json", [{"category": "专属牌", "name": "龙泉剑", "hero": "赵云"}])
    _write(root / "data" / "hero_classification.json", {"hero_categories": {"乐广": ["爆发型"]}})
    _write(root / "data" / "card_points.json", {"cards": [], "judge_rules": []})
    _write(root / "data" / "equip_attrs.json", [])
    # 武将变更时间轴（武将语料/武将攻略语料任务的数据源）
    _write(root / "data" / "mjs_adjustments.json", {"events": []})
    _write(root / "docs" / "元规则整理-完整版.md", "# 元规则")
    # 组合语料源（build_combo_corpus 依赖的社区 combo 材料）
    _write(root / "data" / "raw_guides" / "jinxia" / "combos" / "bilibili_videos_weijiang.csv", "url\n")
    _write(root / "data" / "raw_guides" / "jinxia" / "combos" / "强力组合.md", "# combo")
    _write(root / "data" / "raw_guides" / "jinxia" / "combos" / "巴清搭配.md", "# combo")
    _write(root / "data" / "raw_guides" / "jinxia" / "combos" / "平阳公主强势组合盘点.md", "# combo")
    _write(root / "data" / "raw_guides" / "jinxia" / "combos" / "孟尝君 + 黄月英.md", "# combo")
    # 武将攻略语料源（目录源，建目录+占位即可）
    _write(root / "data" / "raw_guides" / "jinxia" / "guides" / "曹操.md", "# guide")
    # 语料输出（全部已生成；.md 伴文件与 json 同批写，供内容查看器用例断言）
    for name in ("武将RAG语料.json", "卡牌RAG语料.json", "卡牌点数花色语料.json",
                 "装备属性语料.json", "加强削弱语料.json", "元规则RAG语料-章节块.json",
                 "术语表.json", "FAQ裁定块.json", "特殊机制语料.json", "武将分类语料.json",
                 "组合RAG语料.json", "武将攻略RAG语料.json"):
        _write(root / "data" / "rag_corpus" / name, [{"block_id": "x"}])
        (root / "data" / "rag_corpus" / name).with_suffix(".md").write_text(
            f"# {name} 正文", encoding="utf-8")
    # 向量索引段文件（index_state 判定源；与语料同 mtime → 状态「最新」）
    seg = root / "data" / "rag_index" / "chroma" / "seg-uuid" / "data_level0.bin"
    seg.parent.mkdir(parents=True, exist_ok=True)
    seg.write_text("x", encoding="utf-8")
    for path in root.rglob("*"):
        _utime(path, now - 100)
    return root


def test_audit_reports_unclassified_and_unknown_hero(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    texts = _issue_texts(audit_summary(root))
    assert "未归类武将" in texts
    assert "专属牌引用未知武将" in texts


def test_audit_reports_orphan_category_keys(tmp_path: Path) -> None:
    """#10 回归：分类表引用 heroes.json 中不存在的武将应报出。"""
    root = _make_root(tmp_path)
    _write(root / "data" / "hero_classification.json", {
        "hero_categories": {"乐广": ["爆发型"], "张华": ["爆发型"], "贾诩(限定)": ["爆发型"]},
    })
    issues = audit_summary(root)
    orphan = next(i for i in issues if i.kind == "orphan_category_key")
    assert "贾诩(限定)" in orphan.message
    assert orphan.target_tab == "武将分类维护"


def test_panel_renders(tmp_path: Path) -> None:
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    # 布局重排：左栏 11 项（5 维护对象 + 5 只读语料 + 向量索引），右侧复用 5 个现有面板
    nav = panel._workspace.nav
    assert nav.item_keys()[:5] == ["武将分类", "专属牌", "卡牌点数", "装备属性", "元规则母本"]
    assert nav.item_keys()[5:] == ["武将语料", "卡牌语料", "加强削弱", "组合语料", "武将攻略",
                                   "向量索引"]
    assert panel._workspace.stack.count() == 5
    assert nav.current_key() == "武将分类"  # 默认选中首个维护对象
    assert "所有语料与数据源一致" in panel._status_label.text()
    assert "本周待办" in panel._weekly_banner.title_label.text()
    assert hasattr(panel, "_special_cards")
    assert hasattr(panel, "_classification")
    assert hasattr(panel, "_card_points")
    assert hasattr(panel, "_equip_attrs")
    panel.close()


def test_audit_splits_hero_field_and_skips_generic(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    special = root / "data" / "special_cards.json"
    special.write_text(json.dumps([
        {"category": "概念", "name": "击杀", "hero": "白蹄乌、李信、杜预"},
        {"category": "概念", "name": "限定技", "hero": "众多武将"},
    ], ensure_ascii=False), encoding="utf-8")
    issues = audit_summary(root)
    texts = _issue_texts(issues)
    assert "白蹄乌" in texts
    assert "众多武将" not in texts


def test_audit_reports_bad_card_points(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    _write(root / "data" / "card_points.json", {
        "cards": [{"name": "火杀", "suit": "星", "point": "9"}, {"name": "杀", "suit": "♦", "point": "2"}],
        "judge_rules": [],
    })
    texts = _issue_texts(audit_summary(root))
    assert "卡牌点数张数 2 != 期望 162" in texts
    assert "异常花色" in texts
    assert "异常点数" in texts


def test_audit_reports_missing_settlement_but_skips_exempt(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    special = root / "data" / "special_cards.json"
    special.write_text(json.dumps([
        {"category": "专属牌", "name": "死士", "card_type": "标记（非实体牌）"},
        {"category": "专属战法牌", "name": "新战法", "effect": "x"},
    ], ensure_ascii=False), encoding="utf-8")
    texts = _issue_texts(audit_summary(root))
    assert "缺结算详情 1 个" in texts
    assert "新战法" in texts
    assert "死士" not in texts


def test_audit_reports_bad_equip_attrs(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    _write(root / "data" / "equip_attrs.json", [
        {"name": "赤兔", "subtype": "飞船", "attack_range": None, "distance_mod": 99},
    ])
    texts = _issue_texts(audit_summary(root))
    assert "装备属性件数 1 != 期望 26" in texts
    assert "细分类型异常" in texts
    assert "距离修正异常" in texts


def test_audit_issues_structured(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    special = root / "data" / "special_cards.json"
    special.write_text(json.dumps([
        {"category": "专属牌", "name": "龙泉剑", "hero": "白蹄乌"},
        {"category": "专属牌", "name": "青釭剑", "hero": "乐广"},
    ], ensure_ascii=False), encoding="utf-8")
    issues = audit_summary(root)
    by_kind = {issue.kind: issue for issue in issues}
    unknown = by_kind["unknown_hero"]
    assert unknown.target_tab == "专属牌维护"
    assert unknown.target == ("专属牌", "龙泉剑")
    missing = by_kind["missing_settlement"]
    assert missing.target == ("专属牌", "龙泉剑")
    unclassified = by_kind["unclassified_hero"]
    assert unclassified.target_tab == "武将分类维护"
    assert "张华" in unclassified.target


def test_jump_to_unclassified(tmp_path: Path) -> None:
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    issue = next(i for i in audit_summary(root) if i.kind == "unclassified_hero")
    panel._jump_to_issue(issue)
    assert panel._workspace.current_source_key() == "武将分类"
    assert panel._classification._tabs.currentIndex() == 2  # 武将归类子页签
    current = panel._classification._hero_tab.hero_list.currentItem()
    assert current is not None
    assert current.data(Qt.ItemDataRole.UserRole) in issue.target
    panel.close()


def test_jump_to_missing_settlement(tmp_path: Path) -> None:
    _app()
    root = _make_root(tmp_path)
    special = root / "data" / "special_cards.json"
    special.write_text(json.dumps([
        {"category": "专属牌", "name": "龙泉剑", "hero": "乐广"},
    ], ensure_ascii=False), encoding="utf-8")
    panel = _panel(root)
    issue = next(i for i in audit_summary(root) if i.kind == "missing_settlement")
    panel._jump_to_issue(issue)
    assert panel._workspace.current_source_key() == "专属牌"
    assert panel._special_cards._current is not None
    assert panel._special_cards._current.name == "龙泉剑"
    panel.close()


def test_jump_to_bad_card_points(tmp_path: Path) -> None:
    _app()
    root = _make_root(tmp_path)
    _write(root / "data" / "card_points.json", {
        "cards": [{"name": "火杀", "suit": "星", "point": "9"}],
        "judge_rules": [],
    })
    panel = _panel(root)
    issue = next(i for i in audit_summary(root) if i.kind in ("bad_card_suit", "bad_card_point"))
    panel._jump_to_issue(issue)
    # 非法行已被 repository 过滤（仅记日志），跳转只定位到对应维护对象
    assert panel._workspace.current_source_key() == "卡牌点数"
    panel.close()


def test_jump_to_stale_kinds_pass_matching_review_level(tmp_path: Path, monkeypatch) -> None:
    """三类时效条目的「去复核」同入索引精化「待复核」范围，按条目类别定位到该类第一条。

    回归背景：card_curated_stale 曾不在 _jump_to_issue 直连名单内，落入
    target_tab fallback 而左栏无「索引精化」维护对象，按钮点击静默无效。
    """
    _app()
    panel = _panel(_make_root(tmp_path))
    calls: list = []
    monkeypatch.setattr(panel, "_open_refinement", lambda review_level="": calls.append(review_level))

    for kind in ("curated_stale", "curated_stale_possible", "card_curated_stale"):
        panel._jump_to_issue(AuditIssue(kind=kind, message="x", target_tab="索引精化"))

    assert calls == ["skill", "hero", "card"]
    panel.close()


def test_open_refinement_passes_stale_hits_of_last_audit(tmp_path: Path, monkeypatch) -> None:
    """精化页的复核清单取最近一次审计的三类时效命中（与待办条目同源），进入时不重算；其他条目的 target 不混入。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    skill_hit = {"level": "skill", "block_id": "hero_1_skill_观星"}
    hero_hit = {"level": "hero", "block_id": "hero_1_skill_突袭"}
    card_hit = {"level": "card", "block_id": "card_3_多多益善"}
    panel._audit_issues = [
        AuditIssue(kind="pending_refinement", message="x", target=["不该混入"]),
        AuditIssue(kind="curated_stale", message="x", target=[skill_hit]),
        AuditIssue(kind="curated_stale_possible", message="x", target=[hero_hit]),
        AuditIssue(kind="card_curated_stale", message="x", target=[card_hit]),
        AuditIssue(kind="unclassified_hero", message="x", target_tab="武将分类维护", target=["乐广"]),
    ]
    captured: list[tuple] = []
    monkeypatch.setattr(panel._workbench, "open_refinement",
                        lambda hits, review_focus="": captured.append((hits, review_focus)))

    panel._open_refinement("hero")

    assert captured == [([skill_hit, hero_hit, card_hit], "hero")]
    panel.close()


def test_audit_reports_pending_refinement(tmp_path: Path) -> None:
    root = _make_root(tmp_path)
    issues = audit_summary(root)
    refinement = next(i for i in issues if i.kind == "pending_refinement")
    assert "1 块" in refinement.message
    assert issues[0].kind == "pending_refinement"  # 精化待办排在审计清单第一条
    # 全部补全 curated 后不再提示
    _write(root / "data" / "rag_corpus" / "卡牌RAG语料.json", [
        {"block_id": "x", "curated": {"method": "manual"}},
    ])
    assert not any(i.kind == "pending_refinement" for i in audit_summary(root))


def test_refine_button_shows_pending_count(tmp_path: Path) -> None:
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    assert "索引精化（1）" in panel._refine_button.text()
    assert panel._refine_button.isEnabled()
    # 全部补全 curated 后按钮禁用并显示完成态
    _write(root / "data" / "rag_corpus" / "卡牌RAG语料.json", [
        {"block_id": "x", "timing": ["回合开始"], "trigger_condition": [],
         "keywords": [], "related": [], "curated": {"method": "manual"}},
    ])
    panel.refresh()
    assert panel._refine_button.text() == "索引精化 ✓"
    assert panel._refine_button.isEnabled()  # 无待办仍可进入浏览/管理已精化块
    panel.close()


def test_refine_button_shows_review_count(tmp_path: Path) -> None:
    """已精化块在官方调整后可能过时：按钮并列报「N 待复核」，入口是同一对话框的「待复核」范围。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    before = panel._refine_button.text()
    _write(root / "data" / "heroes.json", [{"name": "诸葛亮"}])
    _write(root / "data" / "mjs_adjustments.json", {
        "events": [{"date": "2026-11-05", "hero": "诸葛亮", "change_type": "调整",
                    "skills": [{"skill": "观星"}]}]})
    _write(root / "data" / "rag_corpus" / "武将RAG语料.json", [
        {"block_id": "hero_1_观星", "hero": "诸葛亮", "skill": "观星",
         "curated": {"updated_at": "2026-10-01", "method": "manual"}},
    ])
    panel.refresh()
    assert panel._refine_button.text() == before[:-1] + " · 1 待复核）"
    panel.close()


def test_nav_rule_doc_badge_counts_pending_proposals(tmp_path: Path) -> None:
    """「元规则母本」角标含提案待处理数：不必进页签也知道还有提案没审。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    badge = panel._workspace.nav._items["元规则母本"].badge_label
    assert not badge.isVisibleTo(panel)
    panel._rule_doc._proposal_tab._proposal_pending = 2
    panel.refresh()
    assert badge.text() == "2" and badge.isVisibleTo(panel)
    assert "提案 2 条待处理（提案工作台）" in badge.toolTip()
    panel.close()


# ---------------------------------------------------------------
# 布局重排（maintenance_workspace）新增用例
# ---------------------------------------------------------------

def test_source_save_marks_nav_item_stale(tmp_path: Path) -> None:
    """数据源变更后：对应左栏项状态变「待重建」且 ↻ 按钮可见（保存→重建闭环）。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    nav = panel._workspace.nav
    assert nav.status_text("专属牌") == "最新"
    assert not nav.rebuild_button("专属牌").isVisibleTo(panel)
    _utime(root / "data" / "special_cards.json", time.time() + 60)
    panel.refresh()
    assert nav.status_text("专属牌") == "待重建"
    assert nav.rebuild_button("专属牌").isVisibleTo(panel)
    assert nav.status_text("武将分类") == "最新"  # 其他项不受影响
    panel.close()


def test_rebuild_button_runs_only_matching_task(tmp_path: Path) -> None:
    """点左栏 ↻ 触发 --only <该语料>，参数正确（维护对象与只读语料均可重建）。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    calls: list[list[str]] = []
    panel._run = lambda args: calls.append(args)  # 拦截，不启动真实子进程
    panel._workspace.nav.rebuild_button("专属牌").click()
    assert calls == [["--force", "--only", "特殊机制语料"]]
    panel._workspace.nav.rebuild_button("武将攻略").click()
    assert calls[-1] == ["--force", "--only", "武将攻略语料"]
    panel.close()


# ---------------------------------------------------------------
# 向量索引 ↻ 分派（index_state 纯函数用例见 test_corpus_freshness）
# ---------------------------------------------------------------

def test_index_rebuild_button_runs_indexer(tmp_path: Path, monkeypatch) -> None:
    """索引落后：左栏「向量索引」待同步、↻ 可见且分派到 _run_index（indexer）。"""
    _app()
    root = _make_root(tmp_path)
    seg = next((root / "data" / "rag_index" / "chroma").glob("*/*"))
    _utime(seg, time.time() - 10000)  # 索引远旧于语料（语料为 now-100）
    assert index_state(root)["status"] == "待同步"
    panel = _panel(root)
    assert panel._workspace.nav.status_text(INDEX_TASK_NAME) == "待同步"
    assert panel._workspace.nav.rebuild_button(INDEX_TASK_NAME).isVisibleTo(panel)
    assert "索引待同步" in panel._status_label.text()
    calls: list[str] = []
    monkeypatch.setattr(panel, "_run_index", lambda: calls.append(1))
    panel._workspace.nav.rebuild_button(INDEX_TASK_NAME).click()
    assert calls == [1]
    panel.close()


def _row_label(row) -> QLabel:
    """待办条一行的说明文字标签（步骤行是标题样式，明细行是消息样式）。"""
    label = row.findChild(QLabel, "noticeBannerTitle") or row.findChild(QLabel, "noticeBannerMessage")
    assert label is not None, "待办条这一行没有说明文字"
    return label


def _row_text(row) -> str:
    return _row_label(row).text()


def _row_button(row, text: str) -> QPushButton:
    """待办条一行上指定文案的动作按钮（「展开全部 / 收起」在标题行，不在这些行里）。"""
    return next(button for button in row.findChildren(QPushButton) if button.text() == text)


def _todo_rows(panel: RagMaintenancePanel) -> list[tuple[str, str, list[str]]]:
    """待办条各行 → (步骤列, 说明, 按钮文案列表)；收起态那一行没有步骤列，说明以「· 」起头。"""
    rows = []
    for row in panel._weekly_banner.rows:
        labels = row.findChildren(QLabel)
        named = labels[0].objectName() == "noticeBannerTitle"
        rows.append((labels[0].text() if named else "", labels[-1].text(),
                     [button.text() for button in row.findChildren(QPushButton)]))
    return rows


def test_todo_banner_toggle_sits_in_header_in_both_states(tmp_path: Path) -> None:
    """「展开全部」与「收起」是标题行右端的同一个按钮：展开、收起前后位置不变，文案随状态切换，
    内容行上只剩下一步动作。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel.show()
    QApplication.processEvents()
    banner, button = panel._weekly_banner, panel._weekly_banner.toggle_button
    assert button.text() == "展开全部" and not button.isHidden()
    assert all(button not in row.findChildren(QPushButton) for row in banner.rows)
    at = button.mapTo(banner, QPoint(0, 0))

    button.click()
    QApplication.processEvents()
    assert banner.expanded is True and button.text() == "收起"
    assert button.mapTo(banner, QPoint(0, 0)) == at

    button.click()
    QApplication.processEvents()
    assert banner.expanded is False and button.text() == "展开全部"
    assert button.mapTo(banner, QPoint(0, 0)) == at
    panel.close()


def test_todo_banner_collapsed_to_next_step_by_default(tmp_path: Path) -> None:
    """待办条默认只留一行：下一步是哪一步、做什么、还剩几步、有无步骤外提示；按钮即下一步动作。
    数据源问题排在最前：后序步骤即使有待办也先修数据源。"""
    _app()
    root = _make_root(tmp_path)
    _write(root / "data" / "special_cards.json", [
        {"category": "专属牌", "name": "龙泉剑", "hero": "白蹄乌", "settlement": ""},
        {"category": "专属牌", "name": "青釭剑", "hero": "乐广", "settlement": ""},
    ])
    panel = _panel(root)
    issues = audit_summary(root)
    rows = [row for name, row in panel._task_rows.items() if name != INDEX_TASK_NAME]
    steps = weekly_steps(issues, rows, panel._rule_doc._proposal_tab.pending_count,
                         panel._task_rows[INDEX_TASK_NAME])
    todo = [step for step in steps if step.count]
    assert len(todo) > 1 and todo[0].order == 1
    others = unassigned_issues(issues)
    expected = f"· 下一步「① 数据源维护」：{todo[0].summary}" + f"；另有 {len(todo) - 1} 步待处理"
    if others:
        expected += f"；{len(others)} 条提示需留意"
    assert _todo_rows(panel) == [("", expected, ["去处理"])]  # 「展开全部」在标题行
    assert panel._weekly_banner.title_label.text() == f"本周待办 · 已完成 {6 - len(todo)}/6"
    # 全部完成且没有步骤外提示：整条隐藏（语料与索引都最新）
    panel._task_rows = {"武将语料": {"name": "武将语料", "status": "最新"},
                        INDEX_TASK_NAME: {"name": INDEX_TASK_NAME, "status": "最新"}}
    panel._refresh_todo_banner([])
    assert not panel._weekly_banner.isVisibleTo(panel)
    panel.close()


def test_todo_banner_expand_lists_steps_then_issues(tmp_path: Path, monkeypatch) -> None:
    """展开：一步一行——步骤列、说明列、动作列对齐；有条目的步骤第一条与步骤名同行（不再复述
    一遍），没有条目的步骤动作用步骤摘要；步骤之外的提示单列；「先完成前序」只在标题行提示一次；
    只有下一步那一行的动作带边框，其余是无边框的文字按钮。展开态跨刷新保留；按钮路由到各工作台。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._task_rows = {
        "武将语料": {"name": "武将语料", "status": "待重建"},
        INDEX_TASK_NAME: {"name": INDEX_TASK_NAME, "status": "待同步"},
    }
    issues = [
        AuditIssue(kind="unclassified_hero", message="未归类武将 1 人", target_tab="武将分类维护",
                   target=["张华"]),
        AuditIssue(kind="guide_validity_pending", message="攻略语料待判定 2 个武将",
                   target_tab="武将攻略", count=2),
        AuditIssue(kind="rule_doc_triage_backlog", message="3 条武将数据变更未分诊",
                   target_tab="元规则母本维护", count=3),
        AuditIssue(kind="audit_self_failed", message="语料审计自身失败", severity="error", count=1),
    ]
    panel._refresh_todo_banner(issues)
    assert _todo_rows(panel) == [
        ("", "· 下一步「① 数据源维护」：1 项待处理；另有 4 步待处理；1 条提示需留意", ["去处理"]),
    ]
    panel._weekly_banner.toggle_button.click()
    assert panel._weekly_banner.expanded is True
    assert panel._weekly_banner.hint_label.text() == "按次序处理，先完成 ① 数据源维护"
    assert _todo_rows(panel) == [
        ("① 数据源维护", "未归类武将 1 人", ["去归类"]),
        ("② 重建语料", "1 项待重建", ["去重建"]),
        ("③ 有效性判定", "攻略语料待判定 2 个武将", ["去判定"]),
        ("⑤ 元规则母本", "3 条武将数据变更未分诊", ["去分诊"]),
        ("⑥ 同步向量索引", "向量索引待同步", ["立即同步"]),
        ("提示", "语料审计自身失败", []),  # 审计自身失败没有可做的动作
    ]
    assert panel._weekly_banner.title_label.text() == "本周待办 · 已完成 1/6"
    roles = [button.property("uiRole") for row in panel._weekly_banner.rows
             for button in row.findChildren(QPushButton)]
    assert roles == ["secondary", "ghost", "ghost", "ghost", "ghost"]
    # 展开态跨刷新保留（切页/保存触发的 refresh 不把处理中的清单折叠回去）
    panel._refresh_todo_banner(issues)
    assert panel._weekly_banner.expanded is True and len(panel._weekly_banner.rows) == 6

    ran: list = []
    monkeypatch.setattr(panel, "_jump_to_issue", lambda issue: ran.append(issue.kind))
    monkeypatch.setattr(panel, "_run", lambda args: ran.append(args))
    monkeypatch.setattr(panel, "_run_index", lambda: ran.append("index"))
    monkeypatch.setattr(panel, "_open_refinement", lambda review_level="": ran.append("refine"))
    monkeypatch.setattr(panel._rule_doc, "focus_proposal", lambda: ran.append("proposal"))
    for row in panel._weekly_banner.rows:  # 自上而下逐个按钮点过去
        for button in row.findChildren(QPushButton):
            button.click()
    assert ran == ["unclassified_hero", ["--force"], "guide_validity_pending", "rule_doc_triage_backlog", "index"]

    # 只剩提案待处理时第 ⑤ 步没有审计条目：动作落在步骤上（「去处理」→ 提案工作台）
    monkeypatch.setattr(type(panel._rule_doc._proposal_tab), "pending_count", property(lambda _self: 2))
    panel._refresh_todo_banner([])
    assert panel._weekly_banner.hint_label.text() == "按次序处理，先完成 ② 重建语料"
    assert _todo_rows(panel)[1:] == [
        ("⑤ 元规则母本", "2 条提案待处理", ["去处理"]),
        ("⑥ 同步向量索引", "向量索引待同步", ["立即同步"]),
    ]
    assert panel._workspace.nav.current_key() == "武将分类"  # 此前停在别的维护对象上
    _row_button(panel._weekly_banner.rows[1], "去处理").click()
    assert ran[-1] == "proposal"
    # 与点左栏「元规则母本」到同一个面板：左栏选中、右侧显示元规则母本（再切到提案工作台）
    assert panel._workspace.nav.current_key() == "元规则母本"
    assert panel._workspace.stack.currentWidget() is panel._rule_doc

    panel._weekly_banner.toggle_button.click()
    assert panel._weekly_banner.expanded is False and panel._weekly_banner.toggle_button.text() == "展开全部"
    assert len(panel._weekly_banner.rows) == 1
    panel.close()


def test_todo_step_without_jump_target_opens_refinement(tmp_path: Path, monkeypatch) -> None:
    """索引精化步的条目落点是操作栏入口、不是左栏行：步骤按钮直接进精化页（普通范围，非待复核）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    opened: list[str] = []
    monkeypatch.setattr(panel, "_open_refinement", lambda review_level="": opened.append(review_level))
    panel._refresh_todo_banner([AuditIssue(kind="pending_refinement", message="待精化", count=2)])
    assert _todo_rows(panel) == [("", "· 下一步「④ 索引精化」：2 块待精化", ["去精化"])]
    _row_button(panel._weekly_banner.rows[0], "去精化").click()
    assert opened == [""]
    panel.close()


def test_nav_badges_group_audit_issues_by_target(tmp_path: Path) -> None:
    """左栏角标：条目按落点归到对应项、数量相加、错误级标红、悬停拼明细；无待办的项不出角标。"""
    _app()
    root = _make_root(tmp_path)
    _write(root / "data" / "hero_classification.json",
           {"hero_categories": {"乐广": ["爆发型"]}})  # 仅「张华」未归类
    (root / "data" / "equip_attrs.json").unlink()      # 数据源缺失 = 错误级
    panel = _panel(root)
    nav = panel._workspace.nav
    # 索引精化条目落在操作栏入口，不归任何左栏项
    assert not nav._items["武将语料"].badge_label.isVisibleTo(panel)
    classification = nav._items["武将分类"].badge_label
    assert classification.text() == "1" and classification.isVisibleTo(panel)
    assert "未归类武将" in classification.toolTip()
    equip = nav._items["装备属性"].badge_label
    assert equip.text() == "1" and equip.isVisibleTo(panel)
    assert "错误：" in equip.toolTip() and "待办：" in classification.toolTip()
    assert equip.property(TONE_PROPERTY) == TONE_DANGER
    assert classification.property(TONE_PROPERTY) == TONE_WARNING
    panel.close()


def test_nav_items_fit_without_scrollbar(tmp_path: Path) -> None:
    """左栏 10 项常驻不滚动：默认态与构建态（日志展开 180px）均无纵向滚动。

    按文档高度预算用 760px 窗口测；审计横幅高度随提示条目与字体浮动，
    与「左栏内容适配」无关，先隐藏以保证断言稳定。
    """
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    panel.resize(900, 760)
    panel._weekly_banner.hide()
    panel.show()
    QApplication.processEvents()
    bar = panel._workspace.nav._scroll.verticalScrollBar()
    assert bar.maximum() == 0
    panel._workspace.expand_log()
    QApplication.processEvents()
    assert bar.maximum() == 0
    panel.close()


def test_log_collapsed_by_default_and_expands_on_run(tmp_path: Path) -> None:
    """日志默认折叠 32px；展开到 180px 可手动收起；折叠态累计未读输出条数。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    ws = panel._workspace
    assert not ws.is_log_expanded()
    assert ws._log_surface.height() == 32
    ws.expand_log()
    assert ws.is_log_expanded()
    assert ws._log_surface.height() == 180
    ws.collapse_log()
    assert ws._log_surface.height() == 32
    # 折叠期间产生输出：角标显示未读行数，展开后清零
    ws.on_log_output("line1\nline2")
    assert ws.log_unread_badge.isVisibleTo(panel)
    assert ws.log_unread_badge.text() == "2 行新输出"
    ws.expand_log()
    assert not ws.log_unread_badge.isVisibleTo(panel)
    panel.close()


def test_panels_reused_across_source_switch(tmp_path: Path) -> None:
    """左侧切换数据源：右侧面板实例复用不重建（保留选中项与滚动位置）。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    ws = panel._workspace
    ws.select_source("武将分类")
    classification = ws.stack.currentWidget()
    assert classification is panel._classification
    ws.select_source("专属牌")
    assert ws.stack.currentWidget() is panel._special_cards
    ws.select_source("武将分类")
    assert ws.stack.currentWidget() is classification
    panel.close()


def test_rule_doc_output_forwards_to_workspace_log(tmp_path: Path) -> None:
    """C5' 方案 A：元规则脚本输出转发到工作台底部日志（模块单一日志出口）。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    panel._rule_doc._clear_script_output()
    panel._rule_doc._append_log("$ python -m src.scripts.audit_rule_doc.py\n✔ 完成".encode("utf-8"))
    log_text = panel._workspace.log.toPlainText()
    assert "$ python -m src.scripts.audit_rule_doc" in log_text
    assert "✔ 完成" in log_text
    panel.close()


def test_rule_doc_script_start_clears_previous_run_from_workbench_log(
        tmp_path: Path, monkeypatch) -> None:
    """元规则脚本启动即清空工作台日志（与语料路径一致）：日志只显示当前执行——
    上一次任务的输出与结论行不留在上方，经历史下拉回看。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._workspace.log.appendPlainText("$ python -m src.scripts.maintain_rag --force")
    panel._workspace.log.appendPlainText("✔ 执行完成")
    monkeypatch.setattr(panel._rule_doc, "_runner", _StubRunner())

    assert panel._rule_doc._run_script(["audit_rule_doc.py"], on_finished=lambda: None)

    assert [line.strip() for line in panel._workspace.log.toPlainText().splitlines()] == [
        "$ python -m src.scripts.audit_rule_doc"]
    panel.close()



def test_nav_task_names_cover_all_tasks() -> None:
    """左栏导航任务名与 task_defs 全集一致：任务改名或新增未同步 UI 即红。

    set_task_states 按任务名查状态，失配时静默降级为「—」（单项重建按钮
    也不出现），无此守护则改名静默失配且测试全绿。向量索引为额外只读项
    （非 maintain_rag 任务，↻ 走 indexer 命令）。
    """
    from src.business.rag.task_defs import TASKS
    from src.ui.maintenance.rag_maintenance_panel import (
        EDITABLE_SOURCE_ITEMS,
        READONLY_CORPUS_ITEMS,
    )

    ui_names = {task for _, task in EDITABLE_SOURCE_ITEMS + READONLY_CORPUS_ITEMS}
    assert ui_names == {task["name"] for task in TASKS}


# ---------------------------------------------------------------
# 执行历史快照与历史下拉（P1-4）
# ---------------------------------------------------------------

def test_log_run_snapshot_captures_two_runs(tmp_path: Path) -> None:
    """两路执行各留一条快照：正文齐全、label 带结论与耗时、元规则占位名被首行解析。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    # 路①：语料单项重建（直调快照原语模拟一次完整执行）
    panel._begin_log_run(panel._friendly_label(
        "src.scripts.maintain_rag", ["--force", "--only", "武将语料"]))
    panel._active_run["text"] = "$ python -m src.scripts.maintain_rag --force --only 武将语料"
    panel._append_log_run_text("\n[执行] 武将语料\n✅ 生成与校验通过")
    panel._finish_log_run(0, 12.3)
    # 路②：元规则脚本（开始时拿不到命令，封口时从正文首行解析替换占位名）
    panel._begin_log_run("元规则脚本")
    panel._append_log_run_text("$ python -m src.scripts.audit_rule_doc.py\n✔ 执行完成")
    panel._finish_log_run(0, None)
    assert len(panel._log_runs) == 2
    first, second = panel._log_runs
    assert first["label"] == "重建武将语料 ✔ 12.3s"
    assert "生成与校验通过" in first["text"]
    assert second["label"] == "元规则文档检查 ✔"
    panel.close()


def test_log_history_combo_lists_runs_newest_first(tmp_path: Path) -> None:
    """历史下拉倒序（最新在上）、userData 指向快照索引；无历史时隐藏。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    combo = panel._workspace.log_history_combo
    assert not combo.isVisibleTo(panel)
    panel._begin_log_run("重建特殊机制语料")
    panel._finish_log_run(0, 1.0)
    panel._begin_log_run("元规则文档检查")
    panel._finish_log_run(1, None)
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert labels == ["元规则文档检查 ✘", "重建特殊机制语料 ✔ 1.0s"]
    assert [combo.itemData(i) for i in range(combo.count())] == [1, 0]
    assert combo.isVisibleTo(panel)
    panel.close()


def test_log_history_names_rule_doc_script_from_forwarded_first_line(tmp_path: Path, monkeypatch) -> None:
    """执行历史按脚本区分：元规则脚本的首行是「$ python -m src.scripts.<脚本>」（没有 .py），
    封口时从快照正文首行解析友好名——此前正则只认 .py，条目一律叫「元规则脚本」。"""

    class _LaunchOnlyRunner:
        """已启动、不发 finished（完成由用例直接调 _on_finished）。"""

        def is_running(self) -> bool:
            return False

        def run(self, *_args) -> bool:
            return True

    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    rule_doc = panel._rule_doc
    monkeypatch.setattr(rule_doc, "_runner", _LaunchOnlyRunner())

    rule_doc._run_script(["audit_rule_doc.py"], lambda: None)
    rule_doc._on_runner_finished(0)  # 运行器的完成入口：收尾并经 script_finished 通知宿主

    assert panel._log_runs[-1]["label"].startswith("元规则文档检查")
    panel.close()


def test_history_selected_opens_viewer_with_full_text(tmp_path: Path, monkeypatch) -> None:
    """历史下拉点选：弹只读查看器显示该次完整输出（含失败明细与结局）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._begin_log_run("重建武将语料")
    panel._active_run["text"] = "$ python -m src.scripts.maintain_rag --force --only 武将语料"
    panel._append_log_run_text("\n❌ 执行失败：build_rag_corpus.py")
    panel._finish_log_run(1, 8.2)
    opened: list = []
    monkeypatch.setattr(
        "src.ui.maintenance.readonly_viewer_dialog.ReadonlyViewerDialog.exec",
        lambda self: opened.append(self))
    panel._show_log_run(0)
    assert opened
    assert "执行失败：build_rag_corpus.py" in opened[0].body.toPlainText()
    # 结局用词而非退出码：退出码留在执行记录日志里排障
    assert "失败" in opened[0].meta_label.text() and "退出码" not in opened[0].meta_label.text()
    # 越界索引静默忽略（下拉重建期间的迟到信号）
    panel._show_log_run(99)
    assert len(opened) == 1
    panel.close()


# ---------------------------------------------------------------
# 双运行器互斥（语料构建 × 元规则脚本共享日志出口与快照）
# ---------------------------------------------------------------

class _BusyRunner:
    """恒忙的运行器桩：模拟另一路脚本正在执行（仅 is_running 被查询）。"""

    def is_running(self) -> bool:
        return True


def test_rule_doc_script_running_blocks_panel_rebuild(
        tmp_path: Path, monkeypatch) -> None:
    """元规则脚本执行中：语料构建被入口拦截，不进忙态、不污染快照。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    monkeypatch.setattr(panel._rule_doc, "_runner", _BusyRunner())
    messages: list[str] = []
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.information",
        lambda *args, **kwargs: messages.append(args[-1]))
    panel._run_module("src.scripts.maintain_rag", ["--force"])
    assert messages == ["已有维护任务运行中，请等待完成。"]
    assert panel._index_button.isEnabled()  # 未误进忙态
    assert panel._log_runs == []  # 快照未被污染
    panel.close()


def test_panel_rebuild_running_blocks_rule_doc_script(
        tmp_path: Path, monkeypatch) -> None:
    """语料构建执行中：元规则脚本被入口拦截，script_started 不发射。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    monkeypatch.setattr(panel, "_runner", _BusyRunner())
    messages: list[str] = []
    monkeypatch.setattr(
        "src.ui.maintenance.rule_doc_panel.QMessageBox.information",
        lambda *args, **kwargs: messages.append(args[-1]))
    started: list[bool] = []
    panel._rule_doc.script_started.connect(lambda: started.append(True))
    panel._rule_doc._run_script(["audit_rule_doc.py"], on_finished=lambda: None)
    assert started == []
    assert messages == ["已有任务运行中，请等待完成。"]
    panel.close()


def test_rule_doc_script_lifecycle_locks_panel_and_rule_doc_refresh(
        tmp_path: Path) -> None:
    """元规则脚本启动即锁页面执行入口（含规则面板刷新按钮），结束全部恢复。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._on_rule_doc_script_started()
    assert not panel._corpus_button.isEnabled()
    assert not panel._index_button.isEnabled()
    assert not panel._workspace.nav.isEnabled()
    assert not panel._rule_doc._refresh_button.isEnabled()
    panel._on_rule_doc_script_finished(0)
    assert panel._corpus_button.isEnabled()
    assert panel._index_button.isEnabled()
    assert panel._workspace.nav.isEnabled()
    assert panel._rule_doc._refresh_button.isEnabled()
    panel.close()


# ---------------------------------------------------------------
# 只读语料内容查看器与向量索引行（P1-5）
# ---------------------------------------------------------------

def _capture_viewer(monkeypatch) -> list:
    """拦截查看器 exec，返回捕获的对话框列表（防真实模态）。"""
    opened: list = []
    monkeypatch.setattr(
        "src.ui.maintenance.readonly_viewer_dialog.ReadonlyViewerDialog.exec",
        lambda self: opened.append(self))
    return opened


def test_corpus_meta_opens_content_viewer(tmp_path: Path, monkeypatch) -> None:
    """点只读语料行：弹内容查看器，正文为 .md 伴文件、头部含块数元信息。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    opened = _capture_viewer(monkeypatch)
    panel._show_corpus_meta("武将语料")
    assert len(opened) == 1
    dialog = opened[0]
    assert "输出块数" in dialog.meta_label.text()
    assert "武将RAG语料.md" in dialog.meta_label.text()
    assert dialog.body.toPlainText() == "# 武将RAG语料.json 正文"
    assert not hasattr(dialog, "note_label")  # 查看器不再带警示行
    panel.close()


def test_corpus_meta_falls_back_without_md(tmp_path: Path, monkeypatch) -> None:
    """.md 伴文件缺失：降级为 json 前 50 块摘要，不显示空白。"""
    _app()
    root = _make_root(tmp_path)
    (root / "data" / "rag_corpus" / "武将RAG语料.md").unlink()
    panel = _panel(root)
    opened = _capture_viewer(monkeypatch)
    panel._show_corpus_meta("武将语料")
    assert len(opened) == 1
    assert "x" in opened[0].body.toPlainText()  # fixture json 的 block_id
    assert "json 前 50 块摘要" in opened[0].meta_label.text()
    panel.close()


def test_index_meta_opens_viewer(tmp_path: Path, monkeypatch) -> None:
    """向量索引行点击不再静默：弹索引元信息（状态/构建时间/段文件清单）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    opened = _capture_viewer(monkeypatch)
    panel._show_corpus_meta("向量索引")
    assert len(opened) == 1
    assert "状态：最新" in opened[0].meta_label.text()
    assert "data_level0.bin" in opened[0].body.toPlainText()
    panel.close()


def _record_validity(panel: RagMaintenancePanel, monkeypatch) -> list[str]:
    """拦截进入语料有效性判定：记录入口给出的语料类型（承载本身见 test_maintenance_workbench_host）。"""
    opened: list[str] = []
    monkeypatch.setattr(panel._workbench, "open_validity", lambda kind: opened.append(kind))
    return opened


def test_validity_corpus_rows_enter_validity_workbench(tmp_path: Path, monkeypatch) -> None:
    """左栏「武将攻略」「组合语料」进判定页内工作区（入口只决定语料类型），不再弹只读查看器。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    viewers = _capture_viewer(monkeypatch)
    opened = _record_validity(panel, monkeypatch)
    panel._show_corpus_meta("武将攻略")
    panel._show_corpus_meta("组合语料")
    assert opened == ["guide", "combo"]
    assert viewers == []  # 其余只读语料仍走查看器（见 test_corpus_meta_opens_content_viewer）
    panel.close()


def test_validity_issue_jumps_to_workbench_with_matching_kind(tmp_path: Path, monkeypatch) -> None:
    """待办条两类待判定条目「去判定」：按条目语料类型进入判定页。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    opened = _record_validity(panel, monkeypatch)
    for kind, tab in (("guide", "武将攻略"), ("combo", "组合语料")):
        issue = AuditIssue(kind=f"{kind}_validity_pending", message="x", target_tab=tab)
        assert issue_button_text(issue) == "去判定"
        panel._jump_to_issue(issue)
    assert opened == ["guide", "combo"]
    panel.close()


def test_triage_backlog_issue_leads_banner_and_jumps_to_proposal_tab(tmp_path: Path) -> None:
    """分诊欠账进审计横幅并排首位；「去分诊」切到元规则母本的提案工作台。"""
    _app()
    root = _make_root(tmp_path)
    baseline = [{"id": 1, "name": "乐广"}, {"id": 2, "name": "张华"}]
    _write(root / "data" / "backups" / "heroes-20261213-225359-153445.json", baseline)
    _write(root / "data" / "heroes.json", [
        {"id": 1, "name": "乐广"},
        {"id": 2, "name": "张华", "skills": [
            {"name": "约言析理", "description": "回合结束时，你可以摸牌", "settlement": ""}]},
        {"id": 3, "name": "王弘", "skills": [
            {"name": "琅琊王氏", "description": "每轮开始时获得牌", "settlement": ""}]},
    ])

    issues = audit_summary(root)
    backlog = issues[0]
    assert backlog.kind == "rule_doc_triage_backlog"
    assert "2 条武将数据变更未分诊（2 条疑似机制）" in backlog.message
    assert backlog.target_tab == "元规则母本维护"

    panel = _panel(root)
    assert issue_button_text(backlog) == "去分诊"
    panel._jump_to_issue(backlog)
    assert panel._workspace.current_source_key() == "元规则母本"
    assert panel._rule_doc._tabs.currentWidget() is panel._rule_doc._proposal_tab
    panel.close()


def test_triage_backlog_absent_without_changes_or_baseline(tmp_path: Path) -> None:
    """无数据变化、或没有任何基线时不出欠账提示（无从界定范围不冒充"无变更"结论）。"""
    root = _make_root(tmp_path)
    assert not any(i.kind == "rule_doc_triage_backlog" for i in audit_summary(root))
    _write(root / "data" / "backups" / "heroes-20261213-225359-153445.json",
           [{"id": 1, "name": "乐广"}, {"id": 2, "name": "张华"}])
    assert not any(i.kind == "rule_doc_triage_backlog" for i in audit_summary(root))


def test_pending_refinement_and_stale_corpus_rows_get_actions(tmp_path: Path, monkeypatch) -> None:
    """此前无按钮的两类条目补上动作：待精化→「去精化」；武将语料落后→「重建武将语料」直接执行。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._refresh_todo_banner([
        AuditIssue(kind="pending_refinement", message="索引字段待精化 2 块"),
        AuditIssue(kind="hero_corpus_stale", message="武将语料与 heroes.json 不一致 1 处", target=[]),
    ])
    panel._weekly_banner.toggle()  # 待办条默认收成一行，逐条动作按钮展开后才有
    assert _todo_rows(panel) == [
        ("② 重建语料", "武将语料与 heroes.json 不一致 1 处", ["重建武将语料"]),
        ("④ 索引精化", "索引字段待精化 2 块", ["去精化"]),
    ]
    opened: list[str] = []
    ran: list[list[str]] = []
    monkeypatch.setattr(panel, "_open_refinement", lambda review_level="": opened.append(review_level))
    monkeypatch.setattr(panel, "_run", lambda args: ran.append(args))

    _row_button(panel._weekly_banner.rows[0], "重建武将语料").click()
    _row_button(panel._weekly_banner.rows[1], "去精化").click()

    assert opened == [""]  # 待精化：普通打开索引精化（非「待复核」范围）
    assert ran == [["--force", "--only", "武将语料"]]
    panel.close()


def test_todo_banner_shows_first_clause_and_full_text_on_hover(tmp_path: Path) -> None:
    """说明列只留条目的第一分句（「：」「（」「，」之前），完整说明放悬停；没有分隔符的短句原样显示。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    long_text = "6 个技能块的精化早于该技能最近调整：项羽/破釜沉舟（精化 2026-09-10） 等 6 个，建议复核"
    panel._refresh_todo_banner([
        AuditIssue(kind="curated_stale", message=long_text, target=[]),
        AuditIssue(kind="pending_refinement", message="索引字段待精化 28 块"),
    ])
    panel._weekly_banner.toggle()
    assert _todo_rows(panel) == [
        ("④ 索引精化", "6 个技能块的精化早于该技能最近调整", ["去复核"]),
        ("", "索引字段待精化 28 块", ["去精化"]),  # 同一步骤的第二条在说明列续行
    ]
    detail_labels = [row.findChildren(QLabel)[-1] for row in panel._weekly_banner.rows]
    assert detail_labels[0].toolTip() == long_text  # 被截短的那一条：完整说明放悬停
    assert detail_labels[1].toolTip() == ""  # 没被截短的不设悬停
    panel.close()


def test_sync_risk_rows_route_to_distinct_actions(tmp_path: Path, monkeypatch) -> None:
    """疑未同步→「去更新武将数据」经信号交主窗口打开公告更新；时间轴缺失→「查看说明」弹补齐说明。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    panel._refresh_todo_banner([
        AuditIssue(kind="heroes_unsynced", message="heroes.json 疑未同步 1 人：乐广"),
        AuditIssue(kind="timeline_missing", message="时间轴未初始化（缺少 data/mjs_adjustments.json）"),
    ])
    panel._weekly_banner.toggle()
    assert _todo_rows(panel) == [
        ("① 数据源维护", "heroes.json 疑未同步 1 人", ["去更新武将数据"]),
        ("", "时间轴未初始化", ["查看说明"]),
    ]
    requested: list[int] = []
    panel.hero_update_requested.connect(lambda: requested.append(1))
    viewers = _capture_viewer(monkeypatch)

    _row_button(panel._weekly_banner.rows[0], "去更新武将数据").click()
    assert requested == [1] and viewers == []  # 更新入口在主窗口的公告更新对话框，本面板只发信号

    _row_button(panel._weekly_banner.rows[1], "查看说明").click()
    assert len(viewers) == 1
    body = viewers[0].body.toPlainText()
    assert "pull_data pull" in body and "import_hero_adjustments" in body
    panel.close()


def test_source_panel_rebuild_button_follows_corpus_state(tmp_path: Path, monkeypatch) -> None:
    """维护对象面板操作行注入「重建语料」：仅对应语料待重建时出现，点击只重建该项，执行期间禁用。"""
    _app()
    root = _make_root(tmp_path)  # 全部语料「最新」
    panel = _panel(root)
    buttons = panel._rebuild_buttons
    assert set(buttons) == {"武将分类", "专属牌", "卡牌点数", "装备属性", "元规则母本"}
    assert all(button.isHidden() for button in buttons.values())
    # 按钮在操作行最左：右侧已有按钮不挪位
    assert panel._card_points._action_bar.actions_layout.itemAt(0).widget() is buttons["卡牌点数"]
    assert buttons["卡牌点数"].text() == "重建语料"

    _utime(root / "data" / "card_points.json", time.time())  # 源数据比语料新
    panel.refresh()

    assert {key for key, button in buttons.items() if not button.isHidden()} == {"卡牌点数"}
    ran: list[list[str]] = []
    monkeypatch.setattr(panel, "_run", lambda args: ran.append(args))
    buttons["卡牌点数"].click()
    assert ran == [["--force", "--only", "点数花色语料"]]

    panel._set_busy(True)
    assert not buttons["卡牌点数"].isEnabled()
    panel._set_busy(False)
    assert buttons["卡牌点数"].isEnabled()
    panel.close()


def test_busy_state_resets_nav_row_cursor(tmp_path: Path) -> None:
    """任务期间左栏整体禁用：行名已由样式置灰，行上的手形光标须换回箭头，任务结束恢复。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    item = panel._workspace.nav._items["武将分类"]
    assert item.cursor().shape() == Qt.CursorShape.PointingHandCursor
    panel._set_busy(True)
    assert not item.isEnabled()
    assert item.cursor().shape() == Qt.CursorShape.ArrowCursor
    panel._set_busy(False)
    assert item.cursor().shape() == Qt.CursorShape.PointingHandCursor
    panel.close()


def test_busy_state_disables_data_source_panels(tmp_path: Path) -> None:
    """任务期间四个数据对象面板整体禁用：保存源数据可能落进该语料任务「已读源、未写出」的窗口，
    语料会显示「最新」却不含这次保存。元规则母本面板保留（审阅、登记疑难不写语料来源），
    只置灰脚本入口与「开始检查」；任务结束全部恢复。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    data_panels = (panel._classification, panel._special_cards, panel._card_points, panel._equip_attrs)
    rule_doc = panel._rule_doc

    panel._set_busy(True)

    assert not any(p.isEnabled() for p in data_panels)
    assert not panel._classification._save_button.isEnabled()
    assert rule_doc.isEnabled()
    assert not rule_doc._audit_tab._check_button.isEnabled()

    panel._set_busy(False)

    assert all(p.isEnabled() for p in data_panels)
    assert rule_doc._audit_tab._check_button.isEnabled()
    panel.close()


# ---------------------------------------------------------------
# 长任务反馈：进度 / 取消 / 结局（maintenance_task_state 接线）
# ---------------------------------------------------------------

class _StubRunner:
    """记录 run / cancel 调用的运行器桩：run 返回 True 表示已启动（不发 finished）。"""

    def __init__(self) -> None:
        self.run_calls: list[list[str]] = []
        self.cancelled = 0
        self.running = False

    def is_running(self) -> bool:
        return self.running

    def run(self, python, script, args, working_dir) -> bool:
        self.run_calls.append(list(args))
        self.running = True
        return True

    def cancel(self) -> None:
        self.cancelled += 1
        self.running = False


def _no_toasts(panel, monkeypatch) -> list[str]:
    """拦截主窗口提示，返回捕获的文案列表（防在无窗口环境下创建覆盖层）。"""
    toasts: list[str] = []
    monkeypatch.setattr(rag_panel, "show_toast",
                        lambda parent, message, tone=None, duration=0: toasts.append(message))
    return toasts


def test_index_rebuild_reports_progress_and_success_without_exit_codes(
        tmp_path: Path, monkeypatch) -> None:
    """重建向量索引：子进程加 -u，日志头部显示进度与已用时，「取消」可见，结局不带退出码。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    toasts = _no_toasts(panel, monkeypatch)
    states: list[tuple[str, str]] = []
    panel.task_state_changed.connect(lambda state, text: states.append((state, text)))

    panel._run_index()

    ws = panel._workspace
    assert runner.run_calls == [["-u", "-m", "src.rag.indexer"]]
    assert ws.cancel_button.isVisibleTo(panel)
    assert ws.log_meta_label.text() == "重建向量索引 · 已用 0 秒"
    assert states == [("running", "知识库：重建向量索引 · 0:00")]
    assert not panel._diagnose_button.isEnabled()  # 执行期间诊断入口一并禁用
    panel._append_log("[3/4] 向量化 1310 块（batch=32）...\n".encode("utf-8"))
    assert ws.log_meta_label.text() == "重建向量索引 · 3/4 向量化 · 已用 0 秒"

    panel._on_finished(0)

    assert ws.cancel_button.isHidden()
    assert ws.log_meta_label.text() == "重建向量索引 · 成功 · 0 秒"
    assert "✔ 索引重建完成" in ws.log.toPlainText()
    assert "退出码" not in ws.log.toPlainText() and "退出码" not in ws.log_meta_label.text()
    assert panel._diagnose_button.isEnabled() and panel._index_button.isEnabled()
    assert states[-1] == ("idle", "")
    assert toasts and "成功" in toasts[-1]
    assert panel._log_runs[-1]["label"] == "重建向量索引 ✔ 0.0s"
    panel.close()


def test_cancel_asks_then_records_cancelled_with_stage_consequence(
        tmp_path: Path, monkeypatch) -> None:
    """取消先确认；写入阶段的后果写进确认框；收尾按「已取消」记，不看退出码。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    toasts = _no_toasts(panel, monkeypatch)
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    asked: list[str] = []
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), next(answers))[1])
    panel._run_index()
    ws = panel._workspace

    panel._cancel_run()  # 向量化阶段点取消后选否：进程不动
    assert runner.cancelled == 0 and "保持原样" in asked[0]
    panel._append_log("[4/4] 写入向量库 → x\n".encode("utf-8"))
    panel._cancel_run()
    assert runner.cancelled == 1 and "不完整的索引" in asked[1]
    panel._on_finished(1)

    # 日志头写明停在哪（5.1：任务名 · 已取消 · 停在哪 · 耗时），与日志末行同一句说明
    assert ws.log_meta_label.text() == "重建向量索引 · 已取消 · 索引不完整，需要重新重建向量索引 · 0 秒"
    assert "⊘ 已取消：索引不完整" in ws.log.toPlainText()
    assert toasts[-1].startswith("已取消")
    assert panel._log_runs[-1]["label"] == "重建向量索引 ⊘ 0.0s"
    panel.close()


def test_start_failure_resets_busy_and_marks_history(tmp_path: Path, monkeypatch) -> None:
    """启动失败不走 finished：忙状态就地复位，结局按失败记入日志头与执行历史。"""
    _app()
    panel = _panel(_make_root(tmp_path))

    class _FailRunner(_StubRunner):
        def run(self, python, script, args, working_dir) -> bool:
            return False

    monkeypatch.setattr(panel, "_runner", _FailRunner())
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, text: states.append(state))

    panel._run_index()

    assert panel._index_button.isEnabled() and panel._workspace.cancel_button.isHidden()
    assert panel._workspace.log_meta_label.text() == "重建向量索引 · 失败 · 0 秒"
    assert "任务启动失败" in panel._workspace.log.toPlainText()
    assert states == ["running", "failed"]
    assert panel._log_runs[-1]["label"] == "重建向量索引 ✘ 0.0s"
    assert toasts and "失败" in toasts[-1]
    panel.close()


def test_start_failure_reason_reaches_workbench_log(tmp_path: Path, monkeypatch) -> None:
    """启动失败时界面日志里直接看得到原因：结论行说「请查看日志」，此前屏幕日志只有命令行和一句
    「任务启动失败」，原因只写进了文件日志。用真实执行器加一个不存在的解释器路径触发。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    monkeypatch.setattr(rag_panel, "PYTHON", str(tmp_path / "no_such_python.exe"))

    panel._run_index()
    for _ in range(500):  # Linux 上启动失败由事件循环异步回报：泵事件等收尾（Windows 同步失败，直接跳过）
        if panel._runner._proc is None:
            break
        QApplication.processEvents()
        time.sleep(0.01)

    lines = [line.strip() for line in panel._workspace.log.toPlainText().splitlines() if line.strip()]
    assert lines[0] == "$ python -m src.rag.indexer"
    assert "启动失败" in lines[1] and "no_such_python.exe" in lines[1]
    assert lines[-1] == "✘ 任务启动失败，请查看日志"
    panel.close()


def test_prejudge_config_entry_survives_refresh_until_prejudge_runs(tmp_path: Path, monkeypatch) -> None:
    """「预判未执行 [打开 API 配置]」不随刷新消失：切回本页签、保存维护对象、点「刷新状态」都走 refresh()，
    此前它只要结果条可见就按向量索引状态重设，索引最新即收起——配置入口消失，得重新点「AI 预判」。
    入口留到预判跑成才撤下；索引同步类的结果条照旧随索引状态收起。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    monkeypatch.setattr(rag_panel, "has_available_api_profile", lambda: False)

    panel._run_prejudge("combo")
    panel.refresh()
    bar = panel._result_bar
    assert not bar.isHidden()
    assert (bar.title_label.text(), bar._action_button.text()) == ("预判未执行", "打开 API 配置")

    monkeypatch.setattr(rag_panel, "has_available_api_profile", lambda: True)  # 配好了 API 再跑一次
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    monkeypatch.setattr(panel._workbench, "refresh_validity", lambda: None)
    _no_toasts(panel, monkeypatch)
    panel._run_prejudge("combo")
    runner.running = False  # 桩不发 finished：收尾后手动视为进程已退出
    panel._on_finished(0)
    assert bar.isHidden()
    panel.close()


def test_index_rebuild_suspends_retrieval_before_launch_and_resumes_on_every_end(
        tmp_path: Path, monkeypatch) -> None:
    """重建向量索引（单独重建 / 语料重建后联动）启动前先让本进程松开索引连接——否则
    检索过一次之后，子进程整目录删除必然失败；任务收尾无论成败都恢复。只重建语料的任务不碰检索。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    calls: list[str] = []
    monkeypatch.setattr(rag_panel, "suspend_retrieval_for_rebuild",
                        lambda: calls.append("suspend"))
    monkeypatch.setattr(rag_panel, "resume_retrieval_after_rebuild",
                        lambda: calls.append("resume"))
    run = runner.run
    monkeypatch.setattr(runner, "run", lambda *args: calls.append("run") or run(*args))

    panel._run_index()
    assert calls == ["suspend", "run"]  # 先松开连接，子进程才启动
    runner.running = False
    panel._on_finished(1)  # 失败也要恢复
    assert calls == ["suspend", "run", "resume"]

    calls.clear()
    panel._run(["--force", "--build-index"])
    runner.running = False
    panel._on_finished(0)
    assert calls == ["suspend", "run", "resume"]

    calls.clear()
    panel._run(["--force"])  # 只重建语料：索引不动，检索不受影响
    runner.running = False
    panel._on_finished(0)
    assert calls == ["run"]
    panel.close()


def test_index_rebuild_start_failure_resumes_retrieval(tmp_path: Path, monkeypatch) -> None:
    """子进程没启动起来（不走 finished）：让路就地撤回，检索不致停到下次重建。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    calls: list[str] = []
    monkeypatch.setattr(rag_panel, "suspend_retrieval_for_rebuild",
                        lambda: calls.append("suspend"))
    monkeypatch.setattr(rag_panel, "resume_retrieval_after_rebuild",
                        lambda: calls.append("resume"))

    class _FailRunner(_StubRunner):
        def run(self, python, script, args, working_dir) -> bool:
            return False

    monkeypatch.setattr(panel, "_runner", _FailRunner())
    _no_toasts(panel, monkeypatch)
    panel._run_index()

    assert calls == ["suspend", "resume"]
    panel.close()


def test_rule_doc_task_cancel_only_for_triage_and_failure_keeps_chip(
        tmp_path: Path, monkeypatch) -> None:
    """元规则脚本：只有分诊可取消（写母本的脚本不提供取消）；失败时胶囊保留为红。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    states: list[tuple[str, str]] = []
    panel.task_state_changed.connect(lambda state, text: states.append((state, text)))
    ws = panel._workspace

    panel._rule_doc._last_command = "propose_rule_changes.py"
    panel._on_rule_doc_script_started()
    assert ws.cancel_button.isVisibleTo(panel)
    panel._on_rule_doc_output("[8/23] 司马懿·忍 → 无需动母本（12.3s）\n".encode("utf-8"))
    assert ws.log_meta_label.text() == "元规则分诊起草 · 8/23 司马懿·忍 · 已用 0 秒"
    panel._rule_doc._on_finished(3, None, lambda: None, failure_codes={3: "通道不可用"})
    panel._on_rule_doc_script_finished(3)
    assert ws.log_meta_label.text() == "元规则分诊起草 · 失败 · 0 秒"
    assert ws.cancel_button.isHidden()
    assert states[-1] == ("failed", "知识库：元规则分诊起草失败")

    panel._rule_doc._last_command = "apply_rule_proposal.py"  # 合入：写母本，不可取消
    panel._on_rule_doc_script_started()
    assert ws.cancel_button.isHidden()
    # 秒级任务不占状态栏胶囊：上一次的红色胶囊随新任务开始收起
    assert states[-1] == ("idle", "")
    panel._on_rule_doc_script_finished(4)
    panel.close()


def test_cancel_routes_to_rule_doc_runner(tmp_path: Path, monkeypatch) -> None:
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    runner.running = True
    monkeypatch.setattr(panel._rule_doc, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    asked: list[str] = []
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), QMessageBox.StandardButton.Yes)[1])
    panel._rule_doc._last_command = "propose_rule_changes.py"
    panel._on_rule_doc_script_started()

    panel._cancel_run()

    assert runner.cancelled == 1 and panel._rule_doc._cancelled is True
    assert "费用无法收回" in asked[0]
    panel.close()


def test_close_asks_before_aborting_running_task(tmp_path: Path, monkeypatch) -> None:
    """主窗口关闭：可取消的任务进行中先说明后果（与「取消」同一份文案）——选否留在窗口、进程不动；
    选是才中止任务。没有任务、没有未保存内容时不弹框。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    asked: list[str] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), next(answers))[1])
    assert panel.confirm_close() and asked == []  # 空闲：直接关

    panel._run_index()

    assert not panel.confirm_close()
    assert runner.cancelled == 0 and not panel._task.cancel_requested
    assert "「重建向量索引」仍在进行，关闭窗口会中止它" in asked[0] and "保持原样" in asked[0]
    assert panel.confirm_close()
    assert runner.cancelled == 1 and panel._task.cancel_requested
    panel.close()


def test_close_waits_for_aborted_task_to_end(tmp_path: Path, monkeypatch) -> None:
    """确认关闭并中止任务后，等进程真的退出再放行；进程迟迟不退出时到时限也放行，不让窗口关不掉。"""
    class _SlowRunner(_StubRunner):
        def __init__(self) -> None:
            super().__init__()
            self.checks = 0

        def cancel(self) -> None:
            self.cancelled += 1  # 进程树被杀后要过一会儿才退出

        def is_running(self) -> bool:
            self.checks += 1
            if self.cancelled and self.checks > 4:
                self.running = False
            return self.running

    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _SlowRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    monkeypatch.setattr("src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    panel._run_index()

    assert panel.confirm_close() and runner.running is False  # 问过几次之后进程才退出

    monkeypatch.setattr(rag_panel, "_CLOSE_WAIT_SECONDS", 0.05)
    runner.cancelled = 0
    runner.running = True
    monkeypatch.setattr(runner, "is_running", lambda: True)  # 杀不掉：到时限也得放行
    started = time.monotonic()
    assert panel.confirm_close() and time.monotonic() - started >= 0.05
    panel.close()


def test_close_refused_while_uncancellable_task_runs(tmp_path: Path, monkeypatch) -> None:
    """写母本的合入中途终止会留下半写入状态：任务不能中断时关闭被拒绝并说明原因，不问「是否继续」。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    monkeypatch.setattr(panel._rule_doc, "is_script_running", lambda: True)
    shown: list[tuple[str, str]] = []
    monkeypatch.setattr(QMessageBox, "information",
                        lambda _p, title, text, *_a: shown.append((title, text)))
    monkeypatch.setattr(QMessageBox, "question", lambda *_a, **_k: shown.append(("question", "")))
    panel._rule_doc._last_command = "apply_rule_proposal.py"
    panel._on_rule_doc_script_started()

    assert not panel.confirm_close()

    assert shown == [("任务不能中断", "「合入元规则提案」正在执行且不能中断，请等它结束后再关闭窗口。")]
    panel.close()


def test_close_asks_before_discarding_unsaved_refinement_work(tmp_path: Path, monkeypatch) -> None:
    """索引精化页有未保存的修改 / 进行中的 LLM 建议：关闭前先问；选否不动它，选是随窗口丢弃并中止建议。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    monkeypatch.setattr(panel._workbench, "task_block_reason",
                        lambda: "索引精化页有未保存的修改，请先保存或放弃，再执行重建任务。")
    released: list[int] = []
    monkeypatch.setattr(panel._workbench, "shutdown", lambda: released.append(1))
    asked: list[str] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), next(answers))[1])

    assert not panel.confirm_close() and released == []

    assert panel.confirm_close() and released == [1]
    assert "索引精化页有未保存的修改或进行中的 LLM 建议，关闭后将丢失" in asked[0]
    panel.close()


def test_close_asks_before_discarding_unsaved_classification_work(tmp_path: Path, monkeypatch) -> None:
    """武将分类维护页有未保存的修改：关闭前先问；选否留在窗口，选是随窗口丢弃。没有修改时不问。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    asked: list[str] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), next(answers))[1])

    assert panel.confirm_close() and asked == []

    panel._classification._dirty = True
    assert not panel.confirm_close()
    assert panel.confirm_close() and "武将分类维护页有未保存的修改，关闭后将丢失" in asked[0]
    panel.close()


def test_close_asks_before_aborting_classification_suggestion(tmp_path: Path, monkeypatch) -> None:
    """武将分类页的 LLM 建议仍在进行：关闭前先问；选否不动它，选是中止建议（线程不能随窗口销毁）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    _no_toasts(panel, monkeypatch)
    cancelled: list[int] = []
    panel._classification._hero_tab._suggest_worker = SimpleNamespace(cancel=lambda: cancelled.append(1))
    assert panel._classification.is_suggesting
    asked: list[str] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(
        "src.ui.maintenance.rag_maintenance_panel.QMessageBox.question",
        lambda parent, title, text, *args, **kwargs: (asked.append(text), next(answers))[1])

    assert not panel.confirm_close() and cancelled == []

    assert panel.confirm_close() and cancelled == [1]
    assert "武将分类页的 LLM 建议仍在进行，关闭窗口会中止它" in asked[0]
    panel.close()


def test_index_meta_notes_unfinished_rebuild(tmp_path: Path, monkeypatch) -> None:
    """上次重建未完成：索引元信息置顶说明索引不可用，需重新重建。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    opened = _capture_viewer(monkeypatch)
    panel._task_rows[INDEX_TASK_NAME] = dict(
        panel._task_rows[INDEX_TASK_NAME], status="未完成", building_since="2026-12-19 14:02:00")

    panel._show_corpus_meta("向量索引")

    meta = opened[0].meta_label.text()
    assert meta.startswith("⚠ 上次重建自 2026-12-19 14:02:00 起未完成，索引不可用")
    assert "状态：未完成" in meta and "data_level0.bin" in opened[0].body.toPlainText()


def test_nav_index_row_offers_rebuild_when_unbuilt_or_unfinished(tmp_path: Path) -> None:
    """索引未构建/未完成时行内也给 ↻（此前这两态只有红点、没有重建入口）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    button = panel._workspace.nav.rebuild_button(INDEX_TASK_NAME)
    assert button.isHidden()  # 最新
    for status in ("未构建", "未完成"):
        panel._workspace.set_task_states({INDEX_TASK_NAME: {"status": status}})
        assert not button.isHidden()
        assert panel._workspace.nav.status_text(INDEX_TASK_NAME) == status
    panel._workspace.set_task_states({INDEX_TASK_NAME: {"status": "最新"}})
    assert button.isHidden()
    panel.close()


# ---------------------------------------------------------------
# 结果条与闭环：页面级「立即同步」、元规则下一步、页内工作区写盘后的同步入口
# ---------------------------------------------------------------

def _stale_corpus(root: Path) -> None:
    """让语料新于索引：索引状态变「待同步」。"""
    _utime(root / "data" / "rag_corpus" / "武将RAG语料.json", time.time() + 60)


def test_page_result_bar_offers_index_sync_after_corpus_rebuild(tmp_path: Path, monkeypatch) -> None:
    """语料重建成功且索引落后：页面级结果条带「立即同步」；索引跟上后随之收起。"""
    _app()
    root = _make_root(tmp_path)
    _stale_corpus(root)
    panel = _panel(root)
    monkeypatch.setattr(panel, "_runner", _StubRunner())
    _no_toasts(panel, monkeypatch)
    bar = panel._result_bar
    assert bar.isHidden()  # 平时不出现：由「任务完成」触发，而不是常驻催促

    panel._run(["--force", "--only", "武将语料"])
    panel._on_finished(0)

    assert not bar.isHidden() and bar.title_label.text() == "向量索引待同步"
    assert "重建武将语料完成" in bar.message_label.text()
    ran: list[str] = []
    monkeypatch.setattr(panel, "_run_index", lambda: ran.append("index"))
    bar._action_button.click()
    assert ran == ["index"]
    # 索引已另行同步：刷新时结果条收起
    _utime(root / "data" / "rag_index" / "chroma" / "seg-uuid" / "data_level0.bin", time.time() + 120)
    panel.refresh()
    assert bar.isHidden()
    panel.close()


def test_page_result_bar_sits_between_action_bar_and_todo_banner(tmp_path: Path) -> None:
    """页面级结论的位置（R7.1）：操作栏下方、本周待办条上方——紧挨发起它的操作入口。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    layout = panel.layout()
    action_at = layout.indexOf(panel._action_bar)
    bar_at = layout.indexOf(panel._result_bar)
    banner_at = layout.indexOf(panel._weekly_banner)  # 待办条平时可能隐藏，但仍在布局里占位
    assert 0 <= action_at < bar_at < banner_at < layout.indexOf(panel._workspace)
    panel.close()


def test_corpus_failure_conclusion_names_failed_corpus(tmp_path: Path, monkeypatch) -> None:
    """语料重建有任务失败：结局为失败，日志末行点名完成 / 失败（哪些）/ 未执行各几项（R11.5）。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    monkeypatch.setattr(panel, "_runner", _StubRunner())
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, text: states.append(state))

    panel._run(["--force"])
    panel._append_log(
        "计划执行 3 个任务：武将语料、卡牌语料、装备属性语料\n"
        "[执行] 武将语料  <-  build_hero.py\n  ✅ 生成与校验通过\n"
        "[执行] 卡牌语料  <-  build_card.py\n  ✅ 生成与校验通过\n"
        "[执行] 装备属性语料  <-  build_equip.py\n  ❌ 执行失败：build_equip.py\n"
        "完成，但有失败任务：装备属性语料\n".encode("utf-8"))
    panel._on_finished(1)

    assert "✘ 有语料任务失败：完成 2 项，失败 1 项（装备属性语料）" in panel._workspace.log.toPlainText()
    assert panel._workspace.log_meta_label.text() == "重建全部语料 · 失败 · 0 秒"
    assert toasts[-1] == "重建全部语料失败，详见「知识库维护」执行日志"
    assert states == ["running", "failed"]
    assert panel._log_runs[-1]["label"] == "重建全部语料 ✘ 0.0s"
    panel.close()


def test_page_result_bar_not_triggered_by_tasks_that_leave_corpus_alone(tmp_path: Path, monkeypatch) -> None:
    """分诊/检查不触碰语料：即使索引本就落后，也不把「待同步」算到它头上；合入会，故触发。"""
    _app()
    root = _make_root(tmp_path)
    _stale_corpus(root)
    panel = _panel(root)
    _no_toasts(panel, monkeypatch)
    rule_doc = panel._rule_doc
    rule_doc._last_outcome, rule_doc._last_note = "success", ""

    rule_doc._last_command = "propose_rule_changes.py"
    panel._on_rule_doc_script_started()
    panel._on_rule_doc_script_finished(0)
    assert panel._result_bar.isHidden()

    rule_doc._last_command = "apply_rule_proposal.py"  # 合入会顺带重建元规则语料
    panel._on_rule_doc_script_started()
    panel._on_rule_doc_script_finished(0)
    assert not panel._result_bar.isHidden()
    assert "合入元规则提案完成" in panel._result_bar.message_label.text()
    panel.close()


def test_corpus_done_index_failed_is_notice_with_rebuild_entry(tmp_path: Path, monkeypatch) -> None:
    """语料已更新、向量索引没建成（退出码 2）：按「完成，需留意」收尾——不弹失败、不留红胶囊，
    并留一条指向「未完成」索引的结果条。"""
    _app()
    root = _make_root(tmp_path)
    _stale_corpus(root)
    panel = _panel(root)
    monkeypatch.setattr(panel, "_runner", _StubRunner())
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, text: states.append(state))

    panel._run(["--force", "--build-index"])
    # 索引重建中断：索引目录旁留下构建标记（见 src/rag/index_build_marker.py）
    (root / "data" / "rag_index" / "chroma.building").write_text("2026-12-19 14:02:00", encoding="utf-8")
    panel._on_finished(2)

    assert "向量索引重建失败" in toasts[-1] and "失败，详见" not in toasts[-1]
    assert panel._workspace.log_meta_label.text() == "重建语料+索引 · 完成，需留意 · 0 秒"
    assert "⚠ 语料已更新，但向量索引重建失败" in panel._workspace.log.toPlainText()
    assert states[-1] == "idle"
    assert panel._result_bar.title_label.text() == "向量索引未完成"
    assert "向量检索不可用" in panel._result_bar.message_label.text()
    panel.close()


def test_notice_outcome_reports_the_note_not_failure(tmp_path: Path, monkeypatch) -> None:
    """「文档已合入但语料重建失败」按需留意收尾：提示带原因，不记成失败、不留红胶囊。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, text: states.append(state))
    rule_doc = panel._rule_doc
    rule_doc._last_command = "apply_rule_proposal.py"

    panel._on_rule_doc_script_started()
    rule_doc._on_finished(4, None, lambda: None,
                          sentinel_codes={APPLY_NOTICE_CODE}, sentinel_note=APPLY_NOTICE_NOTE)
    panel._on_rule_doc_script_finished(4)

    # 文案取自 script_feedback 的同一常量：提示「任务名：原因」，日志末行「⚠ 原因」（5.1）
    assert APPLY_NOTICE_NOTE == "已合入，但元规则语料重建失败"
    assert toasts[-1] == "合入元规则提案：已合入，但元规则语料重建失败"
    assert panel._workspace.log_meta_label.text() == "合入元规则提案 · 完成，需留意 · 0 秒"
    log = panel._workspace.log.toPlainText()
    # 结论行由元规则面板写一次，宿主收尾不重复追加
    assert log.count("⚠ 已合入，但元规则语料重建失败") == 1 and "✘" not in log
    assert states[-1] == "idle"
    assert panel._log_runs[-1]["outcome"] == "notice"
    panel.close()


def test_rule_doc_next_steps_reach_maintenance_capabilities(tmp_path: Path, monkeypatch) -> None:
    """元规则结果条的「下一步」落到本页能力：重建元规则语料、同步索引、展开日志。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    ran: list = []
    monkeypatch.setattr(panel, "_run", lambda args: ran.append(("run", args)))
    monkeypatch.setattr(panel, "_run_index", lambda: ran.append(("index",)))

    panel._rule_doc.host_action_requested.emit("rebuild_rule_corpus")
    panel._rule_doc.host_action_requested.emit("sync_index")
    panel._rule_doc.host_action_requested.emit("view_log")

    assert ran == [("run", ["--force", "--only", "元规则"]), ("index",)]
    assert panel._workspace.is_log_expanded()
    panel.close()


def test_workbench_write_leaves_sync_entry_instead_of_asking(tmp_path: Path, monkeypatch) -> None:
    """页内工作区写盘后不再弹询问：向量索引落后时留一条结果条「立即同步」（走现有重建流程）；
    没改变注入状态的判定 / 外部改动只刷新状态，结果条回到不带起因的常态。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    ran: list[str] = []
    monkeypatch.setattr(panel, "_run_index", lambda: ran.append("index"))
    bar = panel._result_bar
    panel._on_corpus_changed("有效性判定")  # 索引最新：无需同步
    assert bar.isHidden()

    _stale_corpus(root)  # 语料新于索引 → 索引待同步
    panel._on_corpus_changed("索引精化")
    assert not bar.isHidden() and bar.title_label.text() == "向量索引待同步"
    assert bar.message_label.text() == "本次索引精化写入了语料；同步前向量检索仍是旧内容。"
    assert bar._action_button.text() == "立即同步"
    bar._action_button.click()
    assert ran == ["index"]

    panel._on_corpus_changed("")
    assert bar.message_label.text() == "同步前向量检索仍是旧内容。"
    panel.close()


def test_workbench_corpus_watch_reaches_result_bar(tmp_path: Path) -> None:
    """精化页写盘由语料目录监听报告给面板（不再靠关闭弹窗比对修改时间）：
    索引落后就出「立即同步」，全程无询问（conftest 拦真实模态，弹了即报错）。"""
    _app()
    root = _make_root(tmp_path)
    panel = _panel(root)
    bar = panel._result_bar
    panel._workbench.open_refinement([])
    _stale_corpus(root)
    panel._workbench._report_corpus_change()  # 去抖到点（监听本身见 test_maintenance_workbench_host）
    assert not bar.isHidden() and "本次索引精化写入了语料" in bar.message_label.text()
    panel._workbench.invalidate()
    panel.close()


def test_workbench_button_follows_host_state(tmp_path: Path, monkeypatch) -> None:
    """操作栏「放大工作区 / 还原工作区」：能以页内形态显示的工作台（有效性判定）显示时出现，
    文案随放大状态，点击交给承载者；索引精化只开独立窗口，显示中也不出这个按钮。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    button = panel._zoom_button
    assert button.isHidden() and button.text() == "放大工作区"
    states = iter([("有效性判定", False), ("有效性判定", True), ("", False)])
    monkeypatch.setattr(panel._workbench, "state", lambda: next(states))
    monkeypatch.setattr(panel._workbench, "can_embed", lambda: True)
    panel._sync_workbench_button()
    assert not button.isHidden() and button.text() == "放大工作区"
    panel._sync_workbench_button()
    assert not button.isHidden() and button.text() == "还原工作区"
    panel._sync_workbench_button()
    assert button.isHidden()
    monkeypatch.setattr(panel._workbench, "state", lambda: ("索引精化", True))
    monkeypatch.setattr(panel._workbench, "can_embed", lambda: False)
    panel._sync_workbench_button()
    assert button.isHidden()

    monkeypatch.setattr(panel._workbench, "state", lambda: ("有效性判定", False))
    monkeypatch.setattr(panel._workbench, "can_embed", lambda: True)
    panel._sync_workbench_button()
    toggles: list[int] = []
    monkeypatch.setattr(panel._workbench, "toggle_zoom", lambda: toggles.append(1))
    button.click()
    assert toggles == [1]
    panel.close()


def test_rebuild_task_blocked_while_refinement_has_unsaved_work(tmp_path: Path, monkeypatch) -> None:
    """精化页有未保存修改 / 建议进行中时拦下重建任务并说明原因：任务不启动、页面不进忙状态。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    monkeypatch.setattr(panel._workbench, "task_block_reason",
                        lambda: "索引精化页有未保存的修改，请先保存或放弃，再执行重建任务。")
    infos: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda _p, title, text, *_a: infos.append((title, text)))
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, _text: states.append(state))

    panel._run(["--force"])

    assert infos == [("请先处理索引精化页", "索引精化页有未保存的修改，请先保存或放弃，再执行重建任务。")]
    assert runner.run_calls == [] and states == []
    assert panel._index_button.isEnabled()
    panel.close()


def test_corpus_task_disables_then_invalidates_workbench(tmp_path: Path, monkeypatch) -> None:
    """任务期间页内工作区随页面一起禁用；语料重建结束后作废其快照（下次进入重读语料）。
    只重建向量索引不改语料、任务没启动起来，都不作废。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    enabled: list[bool] = []
    invalidated: list[int] = []
    monkeypatch.setattr(panel._workbench, "set_enabled", enabled.append)
    monkeypatch.setattr(panel._workbench, "invalidate", lambda: invalidated.append(1))

    panel._run(["--force"])
    assert enabled == [False]
    runner.running = False  # 桩不发 finished：收尾后手动视为进程已退出
    panel._on_finished(0)
    assert enabled == [False, True] and invalidated == [1]

    panel._run_index()
    runner.running = False
    panel._on_finished(0)
    assert invalidated == [1]  # 索引重建不写语料

    monkeypatch.setattr(runner, "run", lambda *_args: False)  # 启动失败：进程未起，语料没动
    panel._run(["--force"])
    assert invalidated == [1] and enabled[-1]  # 不作废快照，页面恢复可用
    panel.close()


def test_todo_banner_actions_disabled_while_task_runs(tmp_path: Path, monkeypatch) -> None:
    """任务期间本周待办条随页面一起禁用：条目动作点不动，不会进入页内工作区或另起任务；任务结束后恢复。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    _no_toasts(panel, monkeypatch)
    opened = _record_validity(panel, monkeypatch)
    pending = AuditIssue(kind="guide_validity_pending", message="攻略语料待判定 2 个武将",
                         target_tab="武将攻略", count=2)
    panel._refresh_todo_banner([pending])
    button = _row_button(panel._weekly_banner.rows[0], "去判定")
    button.click()
    assert opened == ["guide"]

    panel._run(["--force"])
    assert not button.isEnabled()
    button.click()
    assert opened == ["guide"]

    runner.running = False  # 桩不发 finished：收尾后手动视为进程已退出
    panel._on_finished(0)
    assert panel._weekly_banner.isEnabled()
    panel._refresh_todo_banner([pending])
    _row_button(panel._weekly_banner.rows[0], "去判定").click()
    assert opened == ["guide", "guide"]
    panel.close()


def test_prejudge_without_api_profile_is_not_started(tmp_path: Path, monkeypatch) -> None:
    """没有可用的大模型档案：「AI 预判」不启动任务、页面不进忙状态，结果条说明原因并留「打开 API 配置」。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    monkeypatch.setattr(rag_panel, "has_available_api_profile", lambda: False)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, _text: states.append(state))

    panel._run_prejudge("combo")

    bar = panel._result_bar
    assert runner.run_calls == [] and states == [] and panel._index_button.isEnabled()
    assert (bar.title_label.text(), bar._action_button.text()) == ("预判未执行", "打开 API 配置")
    assert "没有可用的大模型 API 档案" in bar.message_label.text()
    panel.close()


def test_prejudge_runs_script_through_task_channel_without_corpus_guards(
        tmp_path: Path, monkeypatch) -> None:
    """有可用档案：预判脚本走任务通道（进度、可取消、执行历史）。它只写本地缓存、不动语料——
    不受精化页未保存的拦截，收尾不查向量索引、不作废工作台，只让判定页重读预判结论。"""
    _app()
    root = _make_root(tmp_path)
    _stale_corpus(root)  # 索引本就落后：与预判无关，不该把「待同步」算到它头上
    panel = _panel(root)
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    monkeypatch.setattr(rag_panel, "has_available_api_profile", lambda: True)
    monkeypatch.setattr(panel._workbench, "task_block_reason",
                        lambda: "索引精化页有未保存的修改，请先保存或放弃，再执行重建任务。")
    blocked: list[str] = []
    monkeypatch.setattr(QMessageBox, "information", lambda _p, _t, text, *_a: blocked.append(text))
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, _text: states.append(state))
    refreshed: list[int] = []
    monkeypatch.setattr(panel._workbench, "refresh_validity", lambda: refreshed.append(1))
    invalidated: list[int] = []
    monkeypatch.setattr(panel._workbench, "invalidate", lambda: invalidated.append(1))

    panel._run_prejudge("guide")

    assert runner.run_calls == [["-u", "-m", "src.scripts.prejudge_validity", "--kind", "guide"]]
    assert panel._workspace.log_meta_label.text() == "AI 预判有效性 · 已用 0 秒"
    assert states == ["running"] and panel._workspace.cancel_button.isVisibleTo(panel)
    panel._append_log("[12/35] 项羽 → 不影响（3.2s）\n".encode("utf-8"))
    assert panel._workspace.log_meta_label.text() == "AI 预判有效性 · 12/35 项羽 · 已用 0 秒"
    runner.running = False  # 桩不发 finished：收尾后手动视为进程已退出
    panel._on_finished(0)

    assert blocked == [] and invalidated == [] and refreshed == [1]
    assert states[-1] == "idle" and panel._result_bar.isHidden()
    assert toasts[-1] == "AI 预判有效性 · 成功 · 0 秒"
    assert panel._workspace.log_meta_label.text() == "AI 预判有效性 · 成功 · 0 秒"
    assert "✔ 执行完成" in panel._workspace.log.toPlainText()
    assert panel._log_runs[-1]["label"] == "AI 预判有效性 ✔ 0.0s"
    panel.close()


def test_prejudge_channel_unavailable_is_notice_with_config_entry(tmp_path: Path, monkeypatch) -> None:
    """脚本以退出码 3 结束（大模型通道不可用）：按提醒收尾——不记失败、不留红胶囊，结果条留
    「打开 API 配置」并打开设置对话框；没有待判定（退出码 2）是成功，结论行写原因。"""
    _app()
    panel = _panel(_make_root(tmp_path))
    runner = _StubRunner()
    monkeypatch.setattr(panel, "_runner", runner)
    monkeypatch.setattr(rag_panel, "has_available_api_profile", lambda: True)
    monkeypatch.setattr(panel._workbench, "refresh_validity", lambda: None)
    toasts = _no_toasts(panel, monkeypatch)
    states: list[str] = []
    panel.task_state_changed.connect(lambda state, _text: states.append(state))
    opened: list = []

    class _SettingsDialog:
        def __init__(self, parent) -> None:
            opened.append(parent)

        def exec(self) -> int:
            return 0

    monkeypatch.setattr("src.ui.configuration.settings_dialog.SettingsDialog", _SettingsDialog)
    panel._run_prejudge("combo")
    runner.running = False
    panel._on_finished(3)

    assert toasts[-1] == "AI 预判有效性：大模型通道不可用，预判未执行"
    assert panel._workspace.log_meta_label.text() == "AI 预判有效性 · 完成，需留意 · 0 秒"
    assert "⚠ 大模型通道不可用，预判未执行" in panel._workspace.log.toPlainText()
    assert states[-1] == "idle" and panel._log_runs[-1]["outcome"] == "notice"
    bar = panel._result_bar
    assert (bar.title_label.text(), bar._action_button.text()) == ("预判未执行", "打开 API 配置")
    bar._action_button.click()
    assert opened == [panel.window()]

    panel._run_prejudge("combo")  # 判定刚做完、没有待判定的武将
    runner.running = False
    panel._on_finished(2)
    assert states[-1] == "idle" and panel._log_runs[-1]["label"] == "AI 预判有效性 ✔ 0.0s"
    assert "✔ 没有待判定的武将，无需预判" in panel._workspace.log.toPlainText()
    panel.close()


