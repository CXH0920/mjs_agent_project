# -*- coding: utf-8 -*-
"""元规则维护页签测试：本地刷新（提案/疑难/章节解析）与面板渲染。

进程类动作（audit/sync/propose/apply）通过 QProcess 异步执行，测试只覆盖
纯本地刷新与 UI 构造，避免启动真实子进程。
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog
from src.ui.maintenance.rule_doc.script_feedback import (
    APPLY_FAILURE_NOTES,
    APPLY_JSON_FAILURE_NOTES,
    APPLY_JSON_NOTICE_NOTE,
    APPLY_NOTICE_CODE,
    APPLY_NOTICE_NOTES,
    CRASH_MARK,
    GENERATE_FAILURE_NOTES,
    GOTO_DIFF,
    REBUILD_RULE_CORPUS,
    REFRESH,
    SYNC_INDEX,
    VIEW_LOG,
    generate_result,
)
from src.ui.maintenance.rule_doc_panel import RuleDocPanel


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _make_root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    _write(root / "docs" / "元规则整理-完整版.md", "# 元规则")
    _write(root / "docs" / "archive" / "proposals" / "CP-2026-08-16-01.json",
           {"proposal_id": "CP-2026-08-16-01", "created_at": "2026-08-16",
            "items": [{"id": "P-01", "type": "faq_new", "target": "5.2",
                       "suggested_text": "新裁定", "status": "approved"}]})
    _write(root / "docs" / "rule_doc_pending.json",
           {"items": [{"id": 1, "date": "2026-08-16", "description": "组合盲点",
                       "involved": "张华", "source": "实战", "status": "open"}]})
    return root


def test_panel_renders_and_local_refresh(tmp_path):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    # 四个能力拆为子页签
    assert panel._tabs.count() == 4
    assert panel._tabs.objectName() == "sectionTabs"  # C4' 分区页签统一下划线样式
    assert [panel._tabs.tabText(i) for i in range(panel._tabs.count())] == [
        "文档状态", "数据段差异", "提案工作台", "疑难登记",
    ]
    assert panel._proposal_tab._combo.count() == 1
    # 提案详情已加载
    assert panel._proposal_tab._table.rowCount() == 1
    # 疑难登记已加载
    assert panel._pending_tab._table.rowCount() == 1
    assert panel._pending_tab._table.item(0, 2).text() == "组合盲点"


def test_add_pending_refreshes_table(tmp_path):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    # 直接调用服务后刷新
    from src.business.rag import rule_doc_service as rds
    rds.add_pending(root, "新疑难", "武将X", "测试")
    panel.refresh()
    assert panel._pending_tab._table.rowCount() == 2


def test_to_proposal_updates_combo(tmp_path):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    from src.business.rag import rule_doc_service as rds
    path = rds.pending_to_proposal(root, 1)
    assert path.exists()
    panel.refresh()
    assert panel._proposal_tab._combo.count() == 2


def test_to_proposal_again_warns_and_keeps_reviewed_proposal(tmp_path, monkeypatch):
    """已转提案的疑难再点「转为 FAQ 提案」：提示并保持原提案——同日再转会用同名文件
    覆盖掉已写回的审阅结论。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    from src.business.rag import rule_doc_service as rds
    path = rds.pending_to_proposal(root, 1)
    reviewed = json.loads(path.read_text(encoding="utf-8"))
    reviewed["items"][0]["status"] = "approved"
    path.write_text(json.dumps(reviewed, ensure_ascii=False), encoding="utf-8")
    panel._pending_tab._table.selectRow(0)
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.pending_tab.QMessageBox.warning",
                        lambda *a, **k: warned.append(a[2]))
    created = []
    panel._pending_tab.proposal_created.connect(lambda: created.append(1))

    panel._pending_tab._to_proposal()

    assert len(warned) == 1 and "已转提案" in warned[0] and created == []
    assert json.loads(path.read_text(encoding="utf-8"))["items"][0]["status"] == "approved"


def test_to_proposal_write_failure_is_reported(tmp_path, monkeypatch):
    """转提案写盘失败：弹「转换失败」而不是在槽内抛 traceback（同新增登记的写失败处理）。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    from src.business.rag import rule_doc_service as rds

    def _disk_full(*_args):
        raise OSError("disk full")

    monkeypatch.setattr(rds, "pending_to_proposal", _disk_full)
    panel._pending_tab._table.selectRow(0)
    shown = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.pending_tab.QMessageBox.critical",
                        lambda *a, **k: shown.append(a[2]))

    panel._pending_tab._to_proposal()

    assert len(shown) == 1 and "disk full" in shown[0]


def test_sync_sentinel_exit_code(tmp_path):
    """sync_rule_stats 退出码 1 = 检测到差异（哨兵），不显示执行失败；退出码不面向用户。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._clear_script_output()
    called = []
    panel._on_finished(1, None, lambda: called.append(True),
                       sentinel_codes={1}, sentinel_note="检测到差异，见差异表")
    text = panel._last_output()
    assert "⚠ 检测到差异，见差异表" in text  # 需留意 = ⚠ + 原因（5.1）
    assert "✘" not in text and "退出码" not in text
    assert called == [True]
    assert panel._last_outcome == "notice"
    # 未声明哨兵时，非零退出码仍按失败显示
    panel._clear_script_output()
    panel._on_finished(1, None, lambda: None)
    assert "✘ 执行失败" in panel._last_output()
    assert panel._last_outcome == "failure"


def test_initial_status_prompt(tmp_path):
    """A2 打开页面尚未检查时给出第一步指引；已检查后 refresh 不重置为未检查提示。"""
    _app()
    root = _make_root(tmp_path)
    from src.ui.shared.style import TONE_SUCCESS
    panel = RuleDocPanel(root)
    assert "尚未检查" in panel._action_bar.status_label.text()
    panel._checked = True
    panel._action_bar.set_status("其他状态", TONE_SUCCESS)
    panel.refresh()
    assert "尚未检查" not in panel._action_bar.status_label.text()


def test_audit_detail_renders(tmp_path):
    """B1 文档状态明细：ERROR/WARN 逐条 + 数据段一致性带「去同步」+ 页签角标。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._clear_script_output()
    panel._append_log(
        "  [WARN] 数据段一致性：8 处全自动差异（段：0.2、3.5、5.2）\n"
        "  [INFO] 数据段候选：17 处半自动候选差异（段：3.1、3.2）\n"
        "汇总：ERROR 0 / WARN 1 / INFO 2".encode("utf-8"))
    panel._on_audit_done()
    assert panel._audit_tab._table.item(1, 1).text() == "1"
    assert panel._audit_tab._detail_table.rowCount() == 1
    button = panel._audit_tab._detail_table.cellWidget(0, 2)
    assert button is not None and button.text() == "去同步"
    assert panel._tabs.tabText(0) == "文档状态（1）"
    assert panel._audit_tab._detail_empty.isHidden()
    # 无 ERROR/WARN 时明细表为空提示可见
    panel._clear_script_output()
    panel._append_log("汇总：ERROR 0 / WARN 0 / INFO 0".encode("utf-8"))
    panel._on_audit_done()
    assert panel._audit_tab._detail_table.rowCount() == 0
    assert not panel._audit_tab._detail_empty.isHidden()
    assert panel._tabs.tabText(0) == "文档状态"


def test_sync_status_suggests_next_step(tmp_path):
    """A3/A4 sync 后：类型中文语义、页签角标、状态驱动下一步建议。"""
    _app()
    root = _make_root(tmp_path)
    from src.business.rag import rule_doc_service as rds
    panel = RuleDocPanel(root)
    import json as _json
    report = rds.sync_json_path(root)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(_json.dumps([
        {"section": "0.2", "line_no": 29, "kind": "full", "old": "a", "new": "b",
         "message": "武将数不一致"},
        {"section": "3.1", "line_no": 158, "kind": "candidate", "old": "c", "new": "d",
         "message": "时机频次候选"},
    ], ensure_ascii=False), encoding="utf-8")
    panel._audit_tab._counts = {"ERROR": 0, "WARN": 1, "INFO": 2}
    panel._on_sync_done()
    assert panel._diff_tab._table.item(0, 3).text() == "全自动"
    assert panel._diff_tab._table.item(1, 3).text() == "候选"
    assert panel._tabs.tabText(1) == "数据段差异（2）"
    assert "全自动差异 1 处可一键应用" in panel._action_bar.status_label.text()
    assert panel._checked is True
    assert panel._diff_tab._empty_label.isHidden()


def test_compose_clean_status(tmp_path):
    """A3 全部干净时的状态文案。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    # _make_root 自带 1 条 open 疑难，先清零待办计数
    panel._proposal_tab._proposal_pending = 0
    panel._pending_tab._pending_open = 0
    status, tone = panel._compose_next_step([])
    assert "校验通过、数据一致、无待办" in status


def test_run_script_clears_output_buffer_between_runs(tmp_path, monkeypatch):
    """回归：脚本启动前清空输出缓冲，连续执行不会把上一轮输出累积进解析结果
    （否则 WARN 计数/明细/角标全部翻倍）。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)

    class _FakeRunner:
        def is_running(self):
            return False

        def run(self, *args, **kwargs):
            pass

    monkeypatch.setattr(panel, "_runner", _FakeRunner())

    panel._emit_output("WARN 旧一轮的输出")
    panel._run_script(["audit_rule_doc.py"], on_finished=lambda: None)

    assert "旧一轮的输出" not in panel._last_output()
    assert panel._last_output().startswith("$ python -m src.scripts.")


# ---------------------------------------------------------------------------
# B2：数据段差异确认工作台
# ---------------------------------------------------------------------------

def _write_sync_report(root: Path) -> None:
    import json as _json

    from src.business.rag import rule_doc_service as rds
    report = rds.sync_json_path(root)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text(_json.dumps([
        {"section": "0.2", "line_no": 29, "kind": "full", "old": "| 武将数 | 171 |",
         "new": "| 武将数 | 172 |", "message": "武将体系统计与 heroes.json 不一致"},
        {"section": "3.1", "line_no": 158, "kind": "candidate", "old": "| 出牌阶段 | 194 |",
         "new": "| 出牌阶段 | 130 |", "message": "时机频次为半自动候选值"},
        {"section": "3.5", "line_no": 213, "kind": "checkpoint", "old": "x", "new": None,
         "message": "每种牌限1次处数：文档 5 vs 数据 6"},
    ], ensure_ascii=False), encoding="utf-8")


def test_diff_table_renders_b2(tmp_path):
    """B2：7 列表格；full 默认勾选、candidate 未勾选、checkpoint 置灰不可勾。"""
    _app()
    root = _make_root(tmp_path)
    from PySide6.QtCore import Qt
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._audit_tab._counts = {"ERROR": 0, "WARN": 1, "INFO": 2}
    panel._on_sync_done()
    assert panel._diff_tab._table.columnCount() == 7
    assert panel._diff_tab._table.rowCount() == 3
    full_check = panel._diff_tab._table.cellWidget(0, 0)
    cand_check = panel._diff_tab._table.cellWidget(1, 0)
    ckpt_check = panel._diff_tab._table.cellWidget(2, 0)
    assert full_check.isChecked() and full_check.isEnabled()
    assert not cand_check.isChecked() and cand_check.isEnabled()
    assert not ckpt_check.isChecked() and not ckpt_check.isEnabled()
    # 确认值默认 = new；checkpoint 不可编辑
    assert panel._diff_tab._table.item(0, 5).text() == "| 武将数 | 172 |"
    assert not (panel._diff_tab._table.item(2, 5).flags() & Qt.ItemFlag.ItemIsEditable)
    # 统计与按钮
    assert "全自动 1 · 候选 1 · 校验点 1 ｜ 已勾选 1 项可应用" in panel._diff_tab._summary_label.text()
    assert panel._diff_tab._apply_button.text() == "应用已确认差异（1）"
    assert panel._diff_tab._apply_button.isEnabled()


def test_collect_confirmed_rows_payload(tmp_path):
    """B2：勾选收集 payload；空值与竖线被拦截。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    panel._diff_tab._table.cellWidget(1, 0).setChecked(True)  # 勾选候选行
    rows = panel._diff_tab._collect_confirmed_rows()
    assert len(rows) == 2
    payload = rows[1]
    assert payload["section"] == "3.1"
    assert payload["line_no"] == 158
    assert payload["old"] == "| 出牌阶段 | 194 |"
    assert payload["new"] == "| 出牌阶段 | 130 |"
    assert payload["message"]


def test_collect_confirmed_rows_rejects_invalid(monkeypatch, tmp_path):
    """B2：确认值为空 / 含竖线 → 拦截（返回 None，弹提示）。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.diff_tab.QMessageBox.warning",
                        lambda *a, **k: warned.append(a))
    panel._diff_tab._table.item(0, 5).setText("")
    assert panel._diff_tab._collect_confirmed_rows() is None
    assert warned
    panel._diff_tab._table.item(0, 5).setText("| 武将数 | 172 | 多列")
    assert panel._diff_tab._collect_confirmed_rows() is None
    assert len(warned) == 2


def test_collect_confirmed_rows_reports_all_errors(tmp_path, monkeypatch):
    """多行确认值出错：一次报全并定位到第一条出错行（此前只报第一条，行号还是表格序号）。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    tab = panel._diff_tab
    tab._table.cellWidget(1, 0).setChecked(True)
    tab._table.item(0, 5).setText("")
    tab._table.item(1, 5).setText("出牌阶段 130")
    tab._kind_filter.setCurrentIndex(1)  # 仅全自动：出错的候选行此刻被藏着
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.diff_tab.QMessageBox.warning",
                        lambda *a, **k: warned.append(a))

    assert tab._collect_confirmed_rows() is None

    assert len(warned) == 1
    # 行号是文档行号（与表格「行号」列一致），不是表格序号
    assert "第 30 行：确认值为空" in warned[0][2]
    assert "第 159 行：确认值不是完整表格行" in warned[0][2]
    assert tab._kind_filter.currentIndex() == 0   # 出错行不再被筛掉
    assert not tab._table.isRowHidden(1)
    assert tab._table.selectionModel().selectedRows()[0].row() == 0   # 第一条出错行被选中


def test_diff_kind_filter_hides_rows_without_changing_checks(tmp_path):
    """类型筛选只藏行：勾选与「应用」仍按整表计；全选 / 全不选只动看得见、可勾选的行。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    tab = panel._diff_tab

    def states():
        return [tab._table.cellWidget(row, 0).isChecked() for row in range(3)]

    tab._kind_filter.setCurrentIndex(2)  # 仅候选
    assert [tab._table.isRowHidden(row) for row in range(3)] == [True, False, True]
    assert "已勾选 1 项可应用" in tab._summary_label.text()  # 被藏起来的全自动行仍计入
    tab._select_all_button.click()
    assert states() == [True, True, False]
    tab._deselect_all_button.click()
    assert states() == [True, False, False]   # 藏起来的行不动
    tab._kind_filter.setCurrentIndex(3)  # 仅校验点：看得见的行都不可勾选
    assert not tab._select_all_button.isEnabled() and not tab._deselect_all_button.isEnabled()
    tab._kind_filter.setCurrentIndex(0)
    tab._select_all_button.click()
    assert states() == [True, True, False]   # 校验点不参与
    assert tab._apply_button.text() == "应用已确认差异（2）"
    tab._deselect_all_button.click()
    assert states() == [False, False, False]
    assert not tab._apply_button.isEnabled()
    tab._kind_filter.setCurrentIndex(1)  # 仅全自动
    tab.apply_diff_result()              # 刷新整表重建后筛选仍在
    assert [tab._table.isRowHidden(row) for row in range(3)] == [False, True, True]


# ---------------------------------------------------------------------------
# B3：提案确认工作台
# ---------------------------------------------------------------------------

def test_proposal_table_renders_b3(tmp_path):
    """B3：6 列表格、状态中文、统计、每行「审阅」按钮。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    assert panel._proposal_tab._table.columnCount() == 6
    assert panel._proposal_tab._table.rowCount() == 1
    # _make_root 的提案项为 approved（P-01）
    assert panel._proposal_tab._table.item(0, 4).text() == "已确认"
    assert panel._proposal_tab._table.item(0, 1).text() == "新增FAQ"
    from PySide6.QtWidgets import QPushButton
    review = panel._proposal_tab._table.cellWidget(0, 5)
    assert isinstance(review, QPushButton) and review.text() == "审阅"
    assert "待确认 0 · 已确认 1 · 已驳回 0" in panel._proposal_tab._summary_label.text()


def test_proposal_actions_single_review_button(tmp_path, monkeypatch):
    """提案操作列只有「审阅」一个入口（证据与决定同窗，取代「查看」+「确认」两个弹窗）；双击整行等同。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    opened: list[int] = []
    monkeypatch.setattr(panel._proposal_tab, "_open_confirm_dialog", opened.append)
    panel._proposal_tab._table.cellWidget(0, 5).click()
    panel._proposal_tab._table.cellDoubleClicked.emit(0, 2)
    assert opened == [0, 0]


def test_review_dialog_shows_diff_and_highlighted_context(tmp_path):
    """审阅窗口左侧证据：faq_revise 显示 Git 风格 diff（红删 + 绿增），文档上下文高亮目标行。"""
    _app()
    root = _make_root(tmp_path)
    # 覆盖文档与提案：faq_revise，31 个技能 → 32 个技能
    doc = root / "docs" / "元规则整理-完整版.md"
    doc.write_text("### 5.2 武将类裁定（15 条）\n"
                   "| # | 裁定 | 来源 |\n|---|---|---|\n"
                   "| 61 | 限定技=本局限1次，描述以\"限定，\"开头（31个技能） | 数据统计 |\n"
                   "| 62 | 另一条裁定 | 数据统计 |\n",
                   encoding="utf-8")
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    item = {"id": "P-01", "type": "faq_revise", "target": "faq_61",
            "suggested_text": "限定技=本局限1次，描述以\"限定，\"开头（32个技能）",
            "source": "公告", "basis": "官方公告", "rationale": "统计修订", "status": "pending"}
    dialog = ProposalItemConfirmDialog(item, doc_path=doc)

    assert [dialog._tabs.tabText(i) for i in range(dialog._tabs.count())] == [
        "变更原文", "差异对比", "文档上下文"]
    diff_text = dialog._diff_browser.toPlainText()
    assert "-" in diff_text and "+" in diff_text  # 红删绿增标记
    assert "31" in diff_text and "32" in diff_text
    context = dialog._context_browser
    assert "| 61 |" in context.toPlainText() and "### 5.2" in context.toPlainText()
    # 只高亮目标行（FAQ 61），不连带相邻行：按文本块的底色逐块核对
    blocks, block = [], context.document().firstBlock()
    while block.isValid():
        blocks.append(block)
        block = block.next()
    marked = [b.text() for b in blocks
              if b.blockFormat().background().color().name().lower() == "#fff3cd"]
    assert marked == ["| 61 | 限定技=本局限1次，描述以\"限定，\"开头（31个技能） | 数据统计 |"]
    # 判定理由可能很长：换行显示，不再被单行截断
    assert dialog._rationale_label.wordWrap() and dialog._rationale_label.text() == "统计修订"
    assert dialog._meta_label.text() == "类型：修订FAQ · 目标：faq_61"
    dialog.close()

    # 目标是章节时，标题行显示章节号加标题
    draft = ProposalItemConfirmDialog(
        {"id": "P-02", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定"}, doc_path=doc)
    assert "目标：5.2 武将类裁定（15 条）" in draft._meta_label.text()
    draft.close()


def test_diff_table_readonly_columns(tmp_path):
    """改善点 1：差异表展示列只读，仅「确认值」列可编辑（checkpoint 除外）。"""
    _app()
    root = _make_root(tmp_path)
    from PySide6.QtCore import Qt
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    editable = Qt.ItemFlag.ItemIsEditable
    assert not (panel._diff_tab._table.item(0, 1).flags() & editable)  # 段
    assert not (panel._diff_tab._table.item(0, 2).flags() & editable)  # 行号
    assert not (panel._diff_tab._table.item(0, 3).flags() & editable)  # 类型
    assert not (panel._diff_tab._table.item(0, 4).flags() & editable)  # 摘要
    assert panel._diff_tab._table.item(0, 5).flags() & editable        # 确认值（full 行）
    assert not (panel._diff_tab._table.item(2, 5).flags() & editable)  # 确认值（checkpoint 行）


def test_diff_table_view_button(tmp_path):
    """差异表每行最右侧有 [查看] 按钮。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    for row in range(3):
        button = panel._diff_tab._table.cellWidget(row, 6)
        assert button is not None and button.text() == "查看"


def test_diff_detail_dialog_full(tmp_path):
    """full 行详情：Git 风格 diff（红删绿增）+ 文档上下文，无警示。"""
    _app()
    root = _make_root(tmp_path)
    doc = root / "docs" / "元规则整理-完整版.md"
    doc.write_text("| 武将数 | 171 |\n| 阵营 | 17 种 |\n| 定位 | 6 种 |\n", encoding="utf-8")
    from src.ui.maintenance.rule_doc.diff_tab import DiffDetailDialog
    diff = {"section": "0.2", "line_no": 0, "kind": "full", "old": "| 武将数 | 171 |",
            "new": "| 武将数 | 172 |", "message": "武将体系统计不一致"}
    dialog = DiffDetailDialog(root, diff, "| 武将数 | 172 |")
    text = dialog._diff_browser.toPlainText()
    assert "-" in text and "+" in text
    assert "171" in text and "172" in text
    assert "| 武将数 |" in dialog._context_browser.toPlainText()
    assert dialog._stale_warning.isHidden()
    dialog.close()


def test_diff_detail_stale_warning(tmp_path):
    """文档当前行与检查时快照不一致 → 警示条可见。"""
    _app()
    root = _make_root(tmp_path)
    doc = root / "docs" / "元规则整理-完整版.md"
    doc.write_text("| 武将数 | 999 |\n", encoding="utf-8")  # 已被其他途径修改
    from src.ui.maintenance.rule_doc.diff_tab import DiffDetailDialog
    diff = {"section": "0.2", "line_no": 0, "kind": "full", "old": "| 武将数 | 171 |",
            "new": "| 武将数 | 172 |", "message": "m"}
    dialog = DiffDetailDialog(root, diff, "| 武将数 | 172 |")
    assert not dialog._stale_warning.isHidden()
    assert "不一致" in dialog._stale_warning.text()
    dialog.close()


def test_diff_detail_checkpoint(tmp_path):
    """checkpoint 行详情：无自动建议值说明。"""
    _app()
    root = _make_root(tmp_path)
    from src.ui.maintenance.rule_doc.diff_tab import DiffDetailDialog
    diff = {"section": "3.5", "line_no": 0, "kind": "checkpoint", "old": "x", "new": None,
            "message": "每种牌限1次处数：文档 5 vs 数据 6"}
    dialog = DiffDetailDialog(root, diff)
    assert "无自动建议值" in dialog._diff_browser.toPlainText()
    assert "打开文档" in dialog._diff_browser.toPlainText()
    dialog.close()


def test_diff_detail_open_doc_uses_system_default(tmp_path, monkeypatch):
    """详情弹窗「打开文档」：交给系统默认程序打开规则母本；文档不存在时按钮置灰。"""
    _app()
    root = _make_root(tmp_path)
    from src.ui.maintenance.rule_doc.diff_tab import DiffDetailDialog
    diff = {"section": "3.5", "line_no": 0, "kind": "checkpoint", "old": "x", "new": None,
            "message": "m"}
    dialog = DiffDetailDialog(root, diff)
    opened = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.diff_tab.QDesktopServices.openUrl",
                        lambda url: opened.append(url.toLocalFile()) or True)
    assert dialog._open_doc_button.isEnabled()
    dialog._open_doc_button.click()
    assert [Path(p) for p in opened] == [root / "docs" / "元规则整理-完整版.md"]
    dialog.close()

    missing = DiffDetailDialog(tmp_path / "nowhere", diff)
    assert not missing._open_doc_button.isEnabled()
    missing.close()


def test_diff_detail_open_doc_without_association_shows_path(tmp_path, monkeypatch):
    """系统没给 .md 关联程序：提示里给出文档路径，由用户自行用编辑器打开。"""
    _app()
    root = _make_root(tmp_path)
    from src.ui.maintenance.rule_doc.diff_tab import DiffDetailDialog
    diff = {"section": "3.5", "line_no": 0, "kind": "checkpoint", "old": "x", "new": None,
            "message": "m"}
    dialog = DiffDetailDialog(root, diff)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.diff_tab.QDesktopServices.openUrl",
                        lambda url: False)
    shown = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.diff_tab.QMessageBox.information",
                        lambda *a, **k: shown.append(a[2]))
    dialog._open_doc_button.click()
    assert len(shown) == 1 and str(root / "docs" / "元规则整理-完整版.md") in shown[0]
    dialog.close()


def test_confirm_proposal_updates_json(tmp_path):
    """B3：确认结果写回提案 JSON，表格刷新后状态列更新。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    path = panel._proposal_tab._combo.currentData()
    from src.business.rag import rule_doc_service as rds
    rds.update_proposal_item(root, path, "P-01", "rejected")
    panel._proposal_tab.load_detail()
    assert panel._proposal_tab._table.item(0, 4).text() == "已驳回"
    assert "待确认 0 · 已确认 0 · 已驳回 1" in panel._proposal_tab._summary_label.text()


# ---------------------------------------------------------------------------
# 日志模块
# ---------------------------------------------------------------------------

def test_append_marked_preserves_plain_text(tmp_path):
    """结论行写入输出缓冲（兼容 _last_output 解析）。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._clear_script_output()
    panel._append_marked("✔ 执行完成", "success")
    panel._append_marked("✘ 失败", "error")
    assert panel._last_output() == "✔ 执行完成\n✘ 失败"


def test_on_finished_writes_ops_log(tmp_path):
    """每次脚本执行落一条 rule_doc_ops.log 记录（命令 + 退出码 + 结论）。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._last_command = "audit_rule_doc.py"
    panel._on_finished(0, None, lambda: None)
    log_path = root / "logs" / "rule_doc_ops.log"
    assert log_path.exists()
    text = log_path.read_text(encoding="utf-8")
    assert "audit_rule_doc.py → exit=0 ✔ 执行完成" in text

def test_audit_crash_not_rendered_as_pass(tmp_path):
    """脚本崩溃/启动失败时 audit 不得把空输出渲染成「文档校验通过」（第 15 批 P2-1）。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE
    for code in (3, FAILED_TO_START_EXIT_CODE):
        panel._clear_script_output()
        panel._on_finished(code, None, panel._on_audit_done)
        banner = panel._audit_tab._banner.message_label.text()
        assert "未完成" in banner
        assert "通过" not in banner
    # 成功路径不受影响：正常解析汇总行并显示通过
    panel._clear_script_output()
    panel._append_log("汇总：ERROR 0 / WARN 0 / INFO 0".encode("utf-8"))
    panel._on_finished(0, None, panel._on_audit_done)
    assert "文档校验通过" in panel._audit_tab._banner.message_label.text()


def test_audit_tab_initial_state_is_neutral(tmp_path):
    """首次结果到达前只显示中性空态：不出现绿色横幅、空表头或「通过」字样。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._audit_tab
    assert not tab._empty_label.isHidden()
    assert "尚未检查" in tab._empty_label.title_label.text()
    assert tab._check_button.text() == "开始检查" and tab._check_button.isEnabled()
    for widget in (tab._banner, tab._table, tab._detail_table, tab._detail_empty):
        assert widget.isHidden()
    assert "通过" not in tab._detail_empty.title_label.text()


def test_audit_empty_state_check_button_runs_serial_check(tmp_path, monkeypatch):
    """空态「开始检查」与顶部「刷新状态」走同一条串行检查链；进行中禁用按钮，完成后恢复并出结果。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    started = []
    monkeypatch.setattr(panel, "_run_script", lambda *a, **k: started.append(a) or True)

    panel._audit_tab._check_button.click()

    assert len(started) == 1 and started[0][0] == ["audit_rule_doc.py"]
    assert panel._pending_sync is True
    assert not panel._audit_tab._check_button.isEnabled()
    assert "正在检查" in panel._audit_tab._empty_label.title_label.text()
    panel._clear_script_output()
    panel._append_log("汇总：ERROR 0 / WARN 0 / INFO 0".encode("utf-8"))
    panel._on_finished(0, None, panel._on_audit_done)
    assert panel._audit_tab._check_button.isEnabled()
    assert panel._audit_tab._empty_label.isHidden()
    for widget in (panel._audit_tab._banner, panel._audit_tab._table, panel._audit_tab._detail_empty):
        assert not widget.isHidden()
    assert "未发现错误或警告" in panel._audit_tab._detail_empty.description_label.text()
    assert "ERROR" not in panel._audit_tab._detail_empty.description_label.text()


def test_host_busy_keeps_check_button_disabled_until_host_is_free(tmp_path):
    """宿主有脚本在跑时「开始检查」置灰；本页签自己的检查结束回调不会把它提前恢复可用
    （串行检查的后半段——差异同步——还在跑）。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    check = panel._audit_tab._check_button
    assert check.isEnabled()

    panel._audit_tab.set_checking(True)
    panel.set_scripts_enabled(False)
    panel._audit_tab.set_checking(False)

    assert not check.isEnabled()
    panel.set_scripts_enabled(True)
    assert check.isEnabled()


def test_audit_tab_blocked_start_restores_check_state(tmp_path, monkeypatch):
    """入口被拦（已有任务在跑）时没有完成回调，检查态须就地撤回，否则按钮永久禁用。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path), external_busy_check=lambda: True)
    monkeypatch.setattr("src.ui.maintenance.rule_doc_panel.QMessageBox.information",
                        lambda *a, **k: None)

    panel.refresh_audit()

    assert panel._audit_tab._check_button.isEnabled()
    assert "尚未检查" in panel._audit_tab._empty_label.title_label.text()


def test_audit_crash_before_first_result_keeps_retry_entry(tmp_path):
    """首次结果前脚本崩溃：显示未完成横幅、空态改为「检查未完成」可重试，不出现「通过」。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._audit_tab
    panel._on_finished(3, None, panel._on_audit_done)
    assert not tab._banner.isHidden()
    assert "未完成" in tab._banner.message_label.text()
    assert tab._empty_label.title_label.text() == "检查未完成"
    assert tab._check_button.isEnabled()
    assert not tab._empty_label.isHidden()
    for widget in (tab._table, tab._detail_table, tab._detail_empty):
        assert widget.isHidden()
    assert "通过" not in tab._empty_label.description_label.text()


def test_sync_crash_keeps_previous_diff_state(tmp_path):
    """sync 崩溃（非哨兵码）时不解析上一轮旧 json、不误置已检查。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._diff_tab._table.setRowCount(2)  # 模拟上次差异表仍有内容
    panel._on_finished(2, None, panel._on_sync_done)
    assert panel._checked is False
    assert panel._diff_tab._table.rowCount() == 2
    # 哨兵码（检测到差异）仍正常走回调
    panel._on_finished(1, None, panel._on_sync_done,
                       sentinel_codes={1}, sentinel_note="检测到差异")
    assert panel._checked is True


def test_failure_codes_still_invoke_callback(tmp_path):
    """业务失败码（--apply-json 的 1/2）回调仍执行：失败后需刷新差异表真实状态。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    called = []
    panel._on_finished(1, None, lambda: called.append(True),
                       failure_codes={1: "应用失败"})
    assert called == [True]


def test_refresh_all_starts_without_discard_confirm(tmp_path, monkeypatch):
    """带着未应用的勾选/确认值直接刷新：不再弹「刷新后将被丢弃」的确认（编辑由差异表按行身份保留）。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    panel._diff_tab._table.item(0, 5).setText("| 武将数 | 200 |")
    asked = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc_panel.QMessageBox.question",
                        lambda *a, **k: asked.append(a))
    started = []
    monkeypatch.setattr(panel, "refresh_audit", lambda: started.append(True))
    panel.refresh_all()
    assert not asked
    assert started == [True]
    assert panel._pending_sync is True


def test_diff_rerender_keeps_user_edits(tmp_path):
    """刷新后差异表整表重建：勾选与改过的确认值按行身份还原（此前点「刷新状态」即全丢）。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    tab = panel._diff_tab
    tab._table.cellWidget(0, 0).setChecked(False)           # 取消全自动行
    tab._table.cellWidget(1, 0).setChecked(True)            # 勾选候选行
    tab._table.item(0, 5).setText("| 武将数 | 200 |")    # 改确认值

    tab.apply_diff_result()

    assert not tab._table.cellWidget(0, 0).isChecked()
    assert tab._table.item(0, 5).text() == "| 武将数 | 200 |"
    assert tab._table.cellWidget(1, 0).isChecked()


def test_diff_rerender_follows_new_suggestion_for_untouched_value(tmp_path):
    """没改过的确认值不算用户输入：建议值变了就跟新建议走；文档行快照变了的差异按新行给默认值。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    tab = panel._diff_tab
    tab._table.cellWidget(0, 0).setChecked(False)   # 全自动行：稍后让它的文档快照（old）变化
    tab._table.cellWidget(1, 0).setChecked(True)    # 候选行：勾选但没改确认值
    from src.business.rag import rule_doc_service as rds
    report = rds.sync_json_path(root)
    data = json.loads(report.read_text(encoding="utf-8"))
    data[0]["old"] = "| 武将数 | 170 |"   # 文档那一行已被改写
    data[1]["new"] = "| 出牌阶段 | 131 |"  # 数据源更新，建议值变了
    report.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    tab.apply_diff_result()

    assert tab._table.cellWidget(0, 0).isChecked()   # 对不上的旧编辑不还原，回默认
    assert tab._table.cellWidget(1, 0).isChecked()
    assert tab._table.item(1, 5).text() == "| 出牌阶段 | 131 |"   # 跟新建议，而不是旧建议


def test_confirm_dialog_rejects_empty_approved_text(monkeypatch):
    """清空合入文本后「通过」与「修改后通过」同样被拦截；非空则通过。"""
    from src.ui.maintenance.rule_doc.proposal_tab import ProposalItemConfirmDialog

    _app()
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.warning",
                        lambda *a, **k: warned.append(a))
    dialog = ProposalItemConfirmDialog(
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定"})
    dialog._text_edit.setPlainText("   ")
    dialog._choose("approved")
    assert warned and dialog._status == ""
    dialog._choose("revised")
    assert len(warned) == 2
    dialog._text_edit.setPlainText("有效合入文本")
    dialog._choose("approved")
    assert dialog._status == "approved"


def _fake_pending_add(monkeypatch, accepted: bool, values: tuple[str, str] = ("", "")) -> None:
    """替换 PendingAddDialog 为同步替身：exec 返回预设结果，values 给预设输入。"""

    class _Fake:
        def __init__(self, parent=None) -> None:
            pass

        def exec(self) -> int:
            return QDialog.DialogCode.Accepted if accepted else QDialog.DialogCode.Rejected

        def values(self) -> tuple[str, str]:
            return values

    monkeypatch.setattr("src.ui.maintenance.rule_doc.pending_tab.PendingAddDialog", _Fake)


def test_add_pending_cancel_creates_nothing(tmp_path, monkeypatch):
    """新增登记弹窗取消（Esc/关闭/取消）：整体取消，不写盘、表格不变。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    _fake_pending_add(monkeypatch, accepted=False)

    panel._pending_tab._add_pending()

    assert panel._pending_tab._table.rowCount() == 1
    from src.business.rag import rule_doc_service as rds
    assert len(rds.load_pending(root)) == 1


def test_add_pending_dialog_submits_description_and_involved(tmp_path, monkeypatch):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    _fake_pending_add(monkeypatch, accepted=True, values=("新疑难描述", "武将X"))

    panel._pending_tab._add_pending()

    assert panel._pending_tab._table.rowCount() == 2
    assert panel._pending_tab._table.item(1, 2).text() == "新疑难描述"
    assert panel._pending_tab._table.item(1, 3).text() == "武将X"


def test_pending_add_dialog_requires_description():
    """「登记」随描述有无启用/禁用；values 去首尾空白。"""
    _app()
    from src.ui.maintenance.rule_doc.pending_add_dialog import PendingAddDialog
    dialog = PendingAddDialog()
    assert not dialog._accept_button.isEnabled()
    dialog._desc_edit.setPlainText("   ")
    assert not dialog._accept_button.isEnabled()
    dialog._desc_edit.setPlainText("疑难描述")
    dialog._involved_edit.setText(" 武将X ")
    assert dialog._accept_button.isEnabled()
    assert dialog.values() == ("疑难描述", "武将X")


def test_add_pending_write_failure_shows_error(tmp_path, monkeypatch):
    """疑难登记写盘失败弹失败提示，不崩溃、表格保持原状。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    _fake_pending_add(monkeypatch, accepted=True, values=("新疑难描述", ""))

    def _raise(*args, **kwargs):
        raise OSError("文件被占用")

    monkeypatch.setattr("src.business.rag.rule_doc_service.add_pending", _raise)
    errors = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.pending_tab.QMessageBox.critical",
                        lambda *a, **k: errors.append(a))
    panel._pending_tab._add_pending()
    assert errors and "文件被占用" in errors[0][2]
    assert panel._pending_tab._table.rowCount() == 1  # 原有一条不变，未误刷新


def test_diff_tab_corrupt_report_degrades_to_empty_table(tmp_path):
    """差异报告损坏（半截 JSON）：空表呈现而非页面崩溃（第 9 批审查 P3-4）。"""
    _app()
    root = _make_root(tmp_path)
    from src.business.rag import rule_doc_service as rds
    panel = RuleDocPanel(root)
    report = rds.sync_json_path(root)
    report.parent.mkdir(parents=True, exist_ok=True)
    report.write_text('{"section": "0.2",  ', encoding="utf-8")  # 手改半截的坏 JSON

    panel._on_sync_done()  # 内部经 diff_tab.apply_diff_result 解析

    assert panel._diff_tab._diffs == []
    assert panel._diff_tab._table.rowCount() == 0


# ---------------------------------------------------------------------------
# 分诊：汇总条与沉底、API 引导、脚本接线、完成回调、改判确认、变更原文
# ---------------------------------------------------------------------------

_EVIDENCE = {
    "hero": {"name": "王戎", "faction": "", "max_hp": 4, "max_hand": 5, "position": "",
             "title": "", "last_updated": "2026-12-13"},
    "old": {"name": "道旁苦李", "description": "旧描述文本", "settlement": ""},
    "new": {"name": "道旁苦李", "description": "新描述文本", "settlement": ""},
    "siblings": [],
}
_TRIAGE_SUMMARY = "3 条变更：1 条无需动母本，2 条建议处理（P-02、P-03）"


def _triage_proposal(root: Path) -> Path:
    path = root / "docs" / "archive" / "proposals" / "CP-2026-12-16-01.json"
    _write(path, {
        "proposal_id": "CP-2026-12-16-01", "created_at": "2026-12-16",
        "changes": [
            {"cid": "C-01", "kind": "skill_changed", "name": "华佗", "skill": "刮骨疗毒",
             "summary": "技能:刮骨疗毒 描述/结算变更"},
            {"cid": "C-02", "kind": "skill_changed", "name": "王戎", "skill": "道旁苦李",
             "summary": "技能:道旁苦李 描述/结算变更", "evidence": _EVIDENCE},
            {"cid": "C-03", "kind": "new_hero", "name": "王弘", "skill": "",
             "summary": "新增武将（3 个技能）"},
        ],
        "items": [
            {"id": "P-01", "type": "none", "target": "-", "suggested_text": "", "status": "pending",
             "change_id": "C-01", "rationale": "限次口径调整"},
            {"id": "P-02", "type": "revise_manual", "target": "faq_075", "suggested_text": "建议新文本",
             "status": "pending", "change_id": "C-02", "rationale": "既有 FAQ 过时"},
            {"id": "P-03", "type": "faq_new", "target": "5.2", "suggested_text": "士族牌堆为全场共用区域",
             "source": "武将 王弘", "status": "pending", "change_id": "C-03", "rationale": "新区域"},
        ]})
    return path


def _write_faq_doc(root: Path) -> Path:
    doc = root / "docs" / "元规则整理-完整版.md"
    _write(doc, "### 1.3 状态定义\n| 状态 | 定义/要点 | 来源 |\n|---|---|---|\n| 流血 | 定义 | 朱亥 |\n\n"
                "### 5.2 武将类裁定（15 条）\n| # | 裁定 | 来源 |\n|---|---|---|\n| 17 | 既有裁定 | 来源 |\n")
    return doc


def test_triage_summary_bar_and_none_sinks_to_bottom(tmp_path):
    """分诊提案：汇总条可见、需处理在前、无需动母本沉底且不计入待确认。"""
    _app()
    root = _make_root(tmp_path)
    _triage_proposal(root)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    assert tab._triage_label.text() == _TRIAGE_SUMMARY and not tab._triage_label.isHidden()
    assert [tab._table.item(r, 0).text() for r in range(tab._table.rowCount())] == ["P-02", "P-03", "P-01"]
    assert tab._table.item(0, 1).text() == "需人工修订"
    assert tab._table.item(2, 1).text() == "无需动母本"
    assert tab._table.item(2, 4).text() == "已判定"  # 不是待办，状态列不显示"待确认"
    assert tab._table.item(0, 4).text() == "待确认"
    assert "待确认 2 · 已确认 0 · 已驳回 0" in tab._summary_label.text()
    assert tab.pending_count == 2  # 另一份旧提案的 1 条已确认不计
    # JSON 条目顺序不变（合入按原序），只有展示顺序调整
    data = json.loads(Path(tab._combo.currentData()).read_text(encoding="utf-8"))
    assert [it["id"] for it in data["items"]] == ["P-01", "P-02", "P-03"]


def test_tab_title_carries_pending_count(tmp_path):
    """页签角标：有待处理条目时「提案工作台（N）」，处理完恢复「提案工作台」。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    assert panel._tabs.tabText(2) == "提案工作台"  # 旧提案那条已确认，不计
    path = _triage_proposal(root)
    panel.refresh()
    assert panel._tabs.tabText(2) == "提案工作台（2）"
    from src.business.rag import rule_doc_service as rds
    rds.update_proposal_item(root, str(path), "P-02", "rejected")
    panel.refresh()
    assert panel._tabs.tabText(2) == "提案工作台（1）"


def test_tab_title_and_next_step_follow_pending_changes_without_manual_refresh(tmp_path, monkeypatch):
    """分诊完成、审阅落盘之后不点「刷新状态」：页签角标与下一步建议也跟着待处理数变——
    此前标题只在 refresh() 里写，与左栏角标、下一步建议互相矛盾，审完全部待办后仍带旧数字。"""
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    root = _make_root(tmp_path)
    _write_faq_doc(root)
    panel = RuleDocPanel(root)
    panel._checked = True  # 已检查过：操作栏显示的是下一步建议，而不是「尚未检查」的指引
    tab = panel._proposal_tab
    status = panel._action_bar.status_label
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: None)
    # 审阅窗口一打开就点「驳回」：只决定当前这一条，不接着审下一条
    monkeypatch.setattr(ProposalItemConfirmDialog, "exec", lambda self: (self._choose("rejected"), 1)[1])
    _triage_proposal(root)  # 模拟分诊脚本完成落盘：2 条待处理（P-02、P-03）

    def review_next_pending() -> None:
        """审阅清单里下一条「待确认」的条目（展示顺序由类型定，已驳回的不会沉底）。"""
        row = next(r for r in range(tab._table.rowCount()) if tab._table.item(r, 4).text() == "待确认")
        tab._open_confirm_dialog(row)

    panel._proposal_ids_before_generate = tab.proposal_ids()
    panel._on_finished(0, None, panel._on_generate_done)

    assert panel._tabs.tabText(2) == "提案工作台（2）"
    assert "提案 2 条待确认" in status.text()

    review_next_pending()
    assert panel._tabs.tabText(2) == "提案工作台（1）"
    review_next_pending()
    assert panel._tabs.tabText(2) == "提案工作台"
    assert "提案" not in status.text()
    QApplication.processEvents()  # 审阅窗口载入条目时挂的延时回调当场消化，不留给后面的用例


def test_legacy_proposal_hides_triage_summary(tmp_path):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    assert tab._triage_label.isHidden()
    assert "待确认 0 · 已确认 1 · 已驳回 0" in tab._summary_label.text()


def test_generate_without_api_profile_shows_result_bar_with_config_entry(tmp_path, monkeypatch):
    """无可用档案：不启动脚本、不弹询问框，页内落结果条「分诊未执行：大模型通道不可用」
    +「打开 API 配置」；配置可用才发分诊请求。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._proposal_tab
    runs, asked = [], []
    # 分诊请求会经宿主真起子进程：拦在宿主入口，只验证「发没发请求」
    monkeypatch.setattr(panel, "_run_script", lambda args, cb, **kw: runs.append(args))
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: (asked.append(a), QMessageBox.StandardButton.Yes)[1])
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.has_available_api_profile", lambda: False)

    tab._generate()

    bar = tab._result_bar
    assert runs == [] and asked == []
    assert not bar.isHidden() and bar.property("tone") == "danger"
    assert bar.title_label.text() == "分诊未执行：大模型通道不可用"
    assert bar._action_button.text() == "打开 API 配置"
    # 与脚本以退出码 3 报告通道不可用时是同一条结果条
    assert generate_result(3, "failure")[1] == bar.title_label.text()

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.has_available_api_profile", lambda: True)
    tab._generate()
    assert runs == [["propose_rule_changes.py"]]


def test_panel_runs_triage_with_llm_and_maps_exit_codes(tmp_path, monkeypatch):
    """「分诊并起草」不再硬编码 --no-llm；无基线(1)与通道不可用(3)有定制提示；
    合入的未写入(1) / 前置校验未过(2) / 回滚失败(3)各有定制提示。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.has_available_api_profile", lambda: True)
    runs = []
    monkeypatch.setattr(panel, "_run_script", lambda args, cb, **kw: runs.append((args, kw)))
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    panel._proposal_tab._generate()
    panel._proposal_tab._apply()
    assert runs[0][0] == ["propose_rule_changes.py"]
    assert set(runs[0][1]["failure_codes"]) == {1, 3} and "API 配置" in runs[0][1]["failure_codes"][3]
    assert runs[1][0][:2] == ["apply_rule_proposal.py", "--proposal"]
    assert set(runs[1][1]["failure_codes"]) == {1, 2, 3} and "数据段差异" in runs[1][1]["failure_codes"][2]
    assert "人工核对" in runs[1][1]["failure_codes"][3]  # 回滚失败：文档停在已合入状态
    # 「文档已合入但后续没做完」（语料重建失败 4 / 收尾没写成功 5）不是失败：按「完成但需留意」收尾
    assert runs[1][1]["sentinel_codes"] == {4, 5}
    assert runs[1][1]["sentinel_note"] == {4: "已合入，但元规则语料重建失败", 5: "已合入，但收尾未完成"}


def _write_proposal(root: Path, proposal_id: str, items: list[dict], *, merged: bool = False) -> None:
    path = root / "docs" / "archive" / "proposals" / f"{proposal_id}.json"
    _write(path, {"proposal_id": proposal_id, "created_at": proposal_id[3:13], "items": items})
    if merged:
        _write(Path(str(path) + ".merged"), {"proposal_id": proposal_id, "merged_at": "2026-09-16 10:00:00"})


def test_apply_button_follows_mergeable_items(tmp_path):
    """合入按钮随可合入条数启停并显示条数：0 条已确认时禁用；只审阅类即使通过也不计数。"""
    _app()
    root = _make_root(tmp_path)
    (root / "docs" / "archive" / "proposals" / "CP-2026-08-16-01.json").unlink()
    review_only = [
        {"id": "P-02", "type": "none", "target": "", "suggested_text": "", "status": "approved"},
        {"id": "P-03", "type": "revise_manual", "target": "3.1", "suggested_text": "改", "status": "approved"},
        {"id": "P-04", "type": "triage_failed", "target": "", "suggested_text": "", "status": "approved"},
    ]
    _write_proposal(root, "CP-2026-09-01-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定", "status": "pending"},
        *review_only])
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    assert tab._apply_button.text() == "合入已确认提案（0）"
    assert not tab._apply_button.isEnabled()

    _write_proposal(root, "CP-2026-09-01-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定", "status": "approved"},
        *review_only])
    tab.refresh_proposals()
    tab.load_detail()

    assert tab._apply_button.text() == "合入已确认提案（1）"
    assert tab._apply_button.isEnabled()
    tab._show_empty()
    assert not tab._apply_button.isEnabled()  # 清单为空/提案损坏降级为空态时同样禁用


def test_merged_items_are_labelled_and_excluded_from_apply(tmp_path):
    """合入完成的条目状态列显示「已合入」、不计入可合入条数：按钮回到（0）并禁用（此前仍显示 N 且可点）；
    之后新通过的条目照常计入。"""
    _app()
    root = _make_root(tmp_path)
    (root / "docs" / "archive" / "proposals" / "CP-2026-08-16-01.json").unlink()
    items = [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "裁定甲", "status": "approved",
         "merged_at": "2026-12-23 10:00:00"},
        {"id": "P-02", "type": "term_new", "target": "1.1", "suggested_text": "| 新牌型 | 定义 | 来源 |",
         "status": "revised", "merged_at": "2026-12-23 10:00:00"},
        {"id": "P-03", "type": "faq_new", "target": "5.2", "suggested_text": "裁定丙", "status": "pending"},
    ]
    _write_proposal(root, "CP-2026-12-01-01", items, merged=True)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab

    def status_of(item_id: str) -> str:
        row = next(r for r in range(tab._table.rowCount()) if tab._table.item(r, 0).text() == item_id)
        return tab._table.item(row, 4).text()

    assert (status_of("P-01"), status_of("P-02"), status_of("P-03")) == ("已合入", "已合入", "待确认")
    assert "已合入 2" in tab._summary_label.text()
    assert tab._apply_button.text() == "合入已确认提案（0）"
    assert not tab._apply_button.isEnabled()
    assert tab._combo.itemText(0) == "CP-2026-12-01-01（3 条，已确认 0） · 待处理 1 · 已合入"

    items[2]["status"] = "approved"  # 合入之后又通过一条：只有它计入
    _write_proposal(root, "CP-2026-12-01-01", items, merged=True)
    tab.refresh_proposals()
    tab.load_detail()

    assert status_of("P-03") == "已确认"
    assert tab._apply_button.text() == "合入已确认提案（1）"
    assert tab._apply_button.isEnabled()
    assert "已确认 1" in tab._combo.itemText(0)


def test_proposal_combo_marks_pending_and_sinks_merged_batches(tmp_path):
    """清单标签带「待处理 N」「已合入」；已合入批次沉底，默认选中第一个未合入批次。"""
    _app()
    root = _make_root(tmp_path)
    _write_proposal(root, "CP-2026-09-15-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "x", "status": "approved"}],
        merged=True)
    _write_proposal(root, "CP-2026-12-01-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "x", "status": "pending"},
        {"id": "P-02", "type": "none", "target": "", "suggested_text": "", "status": "pending"}])
    # 旧提案：唯一的条目是「无需动母本」且已驳回——旧公式会算出「待处理 -1」
    _write_proposal(root, "CP-2026-08-01-01", [
        {"id": "P-01", "type": "none", "target": "", "suggested_text": "", "status": "rejected"}])
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab

    texts = [tab._combo.itemText(i) for i in range(tab._combo.count())]

    assert texts == [
        "CP-2026-12-01-01（2 条，已确认 0） · 待处理 1",  # 无需动母本的判定记录不计入待处理
        "CP-2026-08-16-01（1 条，已确认 1）",
        "CP-2026-08-01-01（1 条，已确认 0）",
        "CP-2026-09-15-01（1 条，已确认 1） · 已合入",
    ]
    assert tab._combo.currentIndex() == 0
    assert tab.pending_count == 1  # 与标签同口径：下一步建议用的待确认数不被旧提案拉成负数


def test_apply_confirm_text_states_count_and_previous_merge(tmp_path, monkeypatch):
    """确认框写明合入几条、校验失败会回滚；所选批次此前合入过时再提醒一次。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._proposal_tab
    asked, emitted = [], []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: (asked.append(a), QMessageBox.StandardButton.Yes)[1])
    tab.apply_requested.connect(emitted.append)

    tab._apply()

    assert "1 条已确认项" in asked[0][2] and "CP-2026-08-16-01" in asked[0][2]
    assert "文档校验" in asked[0][2] and "回滚" in asked[0][2]
    assert "此前已合入" not in asked[0][2]

    _write(Path(str(tab._combo.currentData()) + ".merged"), {"merged_at": "2026-09-16 10:00:00"})
    tab._apply()

    assert "此前已合入过" in asked[1][2] and "不会重复写入" in asked[1][2]
    assert emitted == [tab._combo.currentData()] * 2


def _newer_batch_without_mergeable(root: Path) -> None:
    """再放一个排在首位的较新批次，它没有可合入的条目。"""
    _write_proposal(root, "CP-2026-12-01-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "x", "status": "rejected"}])


def test_review_keeps_selected_batch_so_apply_targets_it(tmp_path, monkeypatch):
    """审阅会改掉下拉标签里的「已确认 N」：刷新须按路径恢复选中——按整串标签 findText 必然落空、
    跳回第 0 项。此前确认框写的是刚审阅的批次，发给合入器的却是首个批次的文件。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    root = _make_root(tmp_path)
    _newer_batch_without_mergeable(root)
    _write_proposal(root, "CP-2026-08-16-01", [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定", "status": "pending"}])
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    tab._combo.setCurrentIndex(1)  # 用户选了第二个批次 CP-2026-08-16-01

    class _Approve:
        """审阅窗口替身：通过当前条目。"""

        def __init__(self, item, parent=None, doc_path=None, *, change=None, on_decide=None, position=None):
            on_decide("approved", None, None)

        def exec(self) -> int:
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _Approve)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast", lambda *a, **k: None)
    asked, emitted = [], []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    tab.apply_requested.connect(emitted.append)

    tab._open_confirm_dialog(0)  # 审阅通过 CP-2026-08-16-01 的 P-01
    tab._apply()

    assert tab._combo.currentIndex() == 1  # 标签变成「已确认 1」后仍停在刚审阅的批次
    assert "CP-2026-08-16-01" in asked[0] and Path(emitted[0]).name == "CP-2026-08-16-01.json"


def test_apply_targets_the_batch_named_in_confirmation(tmp_path, monkeypatch):
    """「合入」的确认文案与发出的文件取同一个来源（详情表所示的批次）：当前批次的文件被外部移除、
    下拉恢复不了选中而落到首批时，不能把首个批次发给合入器。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    root = _make_root(tmp_path)  # 自带 CP-2026-08-16-01（已确认 1 条）
    _newer_batch_without_mergeable(root)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    asked, emitted = [], []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: (asked.append(a[2]), QMessageBox.StandardButton.Yes)[1])
    tab.apply_requested.connect(emitted.append)
    tab._combo.setCurrentIndex(1)
    (root / "docs" / "archive" / "proposals" / "CP-2026-08-16-01.json").unlink()
    tab.refresh_proposals()

    assert tab._combo.currentIndex() == 0 and tab._proposal["proposal_id"] == "CP-2026-08-16-01"
    tab._apply()

    assert "CP-2026-08-16-01" in asked[0] and Path(emitted[0]).name == "CP-2026-08-16-01.json"


def test_generate_finished_selects_new_proposal_and_reports_summary(tmp_path, monkeypatch):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    before = tab.proposal_ids()
    toasts = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: toasts.append(message))
    tab.on_generate_finished(before)
    assert toasts == ["自上次分诊以来无武将数据变更"]  # 没有新提案

    _triage_proposal(root)  # 模拟脚本完成落盘
    tab.on_generate_finished(before)
    assert tab._combo.currentIndex() == 0 and tab._table.rowCount() == 3
    assert toasts[-1] == "分诊完成：" + _TRIAGE_SUMMARY


def test_generate_script_failure_not_reported_as_no_change(tmp_path, monkeypatch):
    """脚本失败（通道不可用等）没有新提案，不能被报成"无新变更"。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    toasts = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: toasts.append(message))
    monkeypatch.setattr(panel, "_run_script", lambda *a, **k: None)
    panel._generate_proposal()
    panel._on_finished(3, None, panel._on_generate_done, failure_codes={3: "通道不可用"})
    assert toasts == []
    panel._on_finished(0, None, panel._on_generate_done)
    assert toasts == ["自上次分诊以来无武将数据变更"]


def test_confirm_none_item_with_reclassification_writes_type_and_target(tmp_path, monkeypatch):
    """大模型判"无需动母本"而人工改判为草案：类型、目标、合入文本一并写回提案 JSON。"""
    _app()
    root = _make_root(tmp_path)
    path = _triage_proposal(root)
    _write_faq_doc(root)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab

    class _StubDialog:
        """审阅窗口替身：替用户做一次「改判为新增 FAQ 并写入裁定」的决定（走连续审阅回调）。"""

        def __init__(self, item, parent=None, doc_path=None, *,
                     change=None, on_decide=None, position=None):
            self.item, self.on_decide, self.position = item, on_decide, position

        def exec(self):
            self.on_decide("approved", "人工补写的裁定", ("faq_new", "5.2"))
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _StubDialog)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast", lambda *a, **k: None)
    tab._open_confirm_dialog(2)  # 沉底的 P-01（none）
    item = next(it for it in json.loads(path.read_text(encoding="utf-8"))["items"] if it["id"] == "P-01")
    assert (item["type"], item["target"], item["status"], item["edited_text"]) == (
        "faq_new", "5.2", "approved", "人工补写的裁定")
    assert tab._table.item(2, 1).text() == "新增FAQ"


def test_review_session_queues_following_pending_items(tmp_path, monkeypatch):
    """连续审阅：从本行起把其后的待处理条目排成队列（无需动母本的判定记录不算待办），
    每条决定即时落盘，结束后刷新清单并提示审阅了几条。"""
    _app()
    root = _make_root(tmp_path)
    path = _triage_proposal(root)
    _write_faq_doc(root)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab  # 展示顺序：P-02 修订指引、P-03 新增FAQ、P-01 无需动母本（沉底）
    sessions: list[list] = []

    class _AutoReview:
        """自动审阅：第一条通过、其余驳回，记录回调给出的 (条目, 位置)。"""

        def __init__(self, item, parent=None, doc_path=None, *,
                     change=None, on_decide=None, position=None):
            visited = [(item["id"], position, change.get("cid") if change else None)]
            nxt = on_decide("approved", None, None)
            while nxt:
                visited.append((nxt[0]["id"], nxt[2], nxt[1].get("cid") if nxt[1] else None))
                nxt = on_decide("rejected", None, None)
            sessions.append(visited)

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _AutoReview)
    toasts: list[str] = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: toasts.append(message))

    tab._open_confirm_dialog(0)  # 从 P-02 起：队列 = P-02、P-03

    assert sessions == [[("P-02", (1, 2), "C-02"), ("P-03", (2, 2), "C-03")]]
    statuses = {it["id"]: it["status"] for it in json.loads(path.read_text(encoding="utf-8"))["items"]}
    assert statuses == {"P-01": "pending", "P-02": "approved", "P-03": "rejected"}
    assert toasts == ["已审阅 2 条：通过 1 · 驳回 1"]
    assert tab._table.item(0, 4).text() == "已确认"  # 清单已刷新
    # 修订指引只审阅、不落文档：通过后也不计入可合入条数
    assert tab._apply_button.text() == "合入已确认提案（0）"

    tab._open_confirm_dialog(2)  # 从沉底的 P-01 起：其后没有待办，队列只有它自己

    assert sessions[1] == [("P-01", (1, 1), "C-01")]


def test_review_session_without_decision_leaves_everything_untouched(tmp_path, monkeypatch):
    """打开审阅窗口后直接关闭：不写盘、不刷新、不弹「已审阅」。"""
    _app()
    root = _make_root(tmp_path)
    path = _triage_proposal(root)
    panel = RuleDocPanel(root)

    class _Closed:
        def __init__(self, *args, **kwargs) -> None:
            pass

        def exec(self) -> int:
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _Closed)
    toasts: list[str] = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: toasts.append(message))

    panel._proposal_tab._open_confirm_dialog(0)

    assert toasts == []
    assert all(it["status"] == "pending" for it in json.loads(path.read_text(encoding="utf-8"))["items"])


def test_review_session_save_failure_stays_on_current_item(tmp_path, monkeypatch):
    """写盘失败：提示错误、窗口留在当前条目（不跳下一条），其余条目不受影响。"""
    _app()
    root = _make_root(tmp_path)
    path = _triage_proposal(root)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    errors: list[str] = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.critical",
                        lambda *a, **k: errors.append(a[2]))
    from src.business.rag import rule_doc_service as rds
    real_update = rds.update_proposal_item
    calls = {"n": 0}

    def _flaky(root_, proposal_path, item_id, *args, **kwargs):
        calls["n"] += 1
        if calls["n"] == 1:
            raise OSError("文件被占用")
        return real_update(root_, proposal_path, item_id, *args, **kwargs)

    monkeypatch.setattr("src.business.rag.rule_doc_service.update_proposal_item", _flaky)
    outcomes: list = []

    class _Review:
        def __init__(self, item, parent=None, doc_path=None, *,
                     change=None, on_decide=None, position=None):
            self.on_decide = on_decide

        def exec(self):
            outcomes.append(self.on_decide("approved", None, None))  # 第一次：写盘失败
            outcomes.append(self.on_decide("approved", None, None))  # 重试成功 → 下一条
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _Review)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast", lambda *a, **k: None)

    tab._open_confirm_dialog(0)

    assert errors == ["文件被占用"]
    assert outcomes[0] is False and outcomes[1][0]["id"] == "P-03"
    statuses = {it["id"]: it["status"] for it in json.loads(path.read_text(encoding="utf-8"))["items"]}
    assert statuses["P-02"] == "approved" and statuses["P-03"] == "pending"


def test_confirm_dialog_reclassify_from_none_requires_valid_target(tmp_path, monkeypatch):

    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    doc = _write_faq_doc(_make_root(tmp_path))
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_confirm_dialog.QMessageBox.warning",
                        lambda *a, **k: warned.append(a[2]))
    dialog = ProposalItemConfirmDialog(
        {"id": "P-01", "type": "none", "target": "-", "suggested_text": ""}, doc_path=doc)
    dialog._type_combo.setCurrentIndex(dialog._type_combo.findData("faq_new"))
    dialog._target_edit.setText("9.9")
    dialog._text_edit.setPlainText("人工补写的裁定")
    dialog._choose("approved")
    assert warned == ["目标位置 9.9 不是 FAQ 表（应为 5.1 或 5.2）"] and dialog._status == ""
    dialog._target_edit.setText("5.2")
    dialog._choose("approved")
    assert dialog.choice() == ("approved", "人工补写的裁定")
    assert dialog.reclassified() == ("faq_new", "5.2")


def test_confirm_dialog_none_approval_needs_no_text(tmp_path):
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    dialog = ProposalItemConfirmDialog({"id": "P-01", "type": "none", "target": "-", "suggested_text": ""})
    dialog._choose("approved")
    assert dialog.choice() == ("approved", None) and dialog.reclassified() is None
    assert not dialog._reclassify_box.isHidden()  # 审阅类条目才有改判区
    # 保持「无需动母本」时没有"修改后通过"；改判为草案后恢复，通过按钮文案随之变化
    assert dialog._revise_button.isHidden() and dialog._primary_button.text() == "确认无需变更"
    dialog._type_combo.setCurrentIndex(dialog._type_combo.findData("faq_new"))
    assert not dialog._revise_button.isHidden() and dialog._primary_button.text() == "通过"
    draft = ProposalItemConfirmDialog({"id": "P-02", "type": "faq_new", "target": "5.2", "suggested_text": "x"})
    assert draft._reclassify_box.isHidden() and not draft._revise_button.isHidden()


def test_confirm_dialog_term_new_accepts_full_row_with_matching_columns(tmp_path, monkeypatch):
    """term_new 的合入文本本就是整行表格：旧 UI 一律禁竖线，导致该类型永远无法通过确认。"""

    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    doc = _write_faq_doc(_make_root(tmp_path))
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_confirm_dialog.QMessageBox.warning",
                        lambda *a, **k: warned.append(a[2]))
    good = ProposalItemConfirmDialog(
        {"id": "P-01", "type": "term_new", "target": "1.3", "suggested_text": "| 士族 | 定义 | 武将 王弘 |"},
        doc_path=doc)
    good._choose("approved")
    assert good.choice() == ("approved", None) and warned == []
    bad = ProposalItemConfirmDialog(
        {"id": "P-02", "type": "term_new", "target": "1.3", "suggested_text": "| 士族 | 两列 |"}, doc_path=doc)
    bad._choose("approved")
    assert warned == ["列数 2 与目标表不一致（该表 3 列：状态 | 定义/要点 | 来源）"] and bad._status == ""


def test_confirm_dialog_failed_item_cannot_be_approved_as_is(tmp_path, monkeypatch):

    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    warned = []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_confirm_dialog.QMessageBox.warning",
                        lambda *a, **k: warned.append(a[2]))
    dialog = ProposalItemConfirmDialog({"id": "P-01", "type": "triage_failed", "target": "-", "suggested_text": ""})
    # 类型下拉停在占位项（不得默认落到"无需动母本"）：直接通过被拦截
    assert dialog._type_combo.currentData() == ""
    dialog._choose("approved")
    assert warned == ["请先选择改判类型"] and dialog._status == ""
    dialog._choose("rejected")
    assert dialog.choice() == ("rejected", None)


def test_rejecting_failed_item_at_placeholder_keeps_its_type(monkeypatch) -> None:
    """判定失败条目停在占位项上直接驳回：回调拿到的改判类型是条目原类型，不是占位项的空串——
    此前 ("", 目标) 被写回，条目类型清成空串、提案单的分诊结论失真。"""
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    decisions: list = []

    def on_decide(status, edited, reclassified):
        decisions.append((status, reclassified))
        return None

    dialog = ProposalItemConfirmDialog(
        {"id": "P-01", "type": "triage_failed", "target": "-", "suggested_text": ""}, on_decide=on_decide)
    assert dialog._type_combo.currentData() == ""  # 判定失败不在可选类型里：停在占位项

    dialog._choose("rejected")

    assert decisions == [("rejected", ("triage_failed", "-"))]
    assert dialog.reclassified() is None  # 类型和目标都没有变


def test_rejecting_failed_item_through_review_keeps_type_in_json(tmp_path, monkeypatch) -> None:
    """经提案工作台的审阅落盘：判定失败条目驳回后类型仍是判定失败，表格「类型」列不空白。"""
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    root = _make_root(tmp_path)
    path = root / "docs" / "archive" / "proposals" / "CP-2026-12-17-01.json"
    _write_proposal(root, "CP-2026-12-17-01", [
        {"id": "P-01", "type": "triage_failed", "target": "-", "suggested_text": "", "status": "pending"}])
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    assert tab._table.item(0, 1).text() == "判定失败"
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda parent, message, tone=None: None)
    monkeypatch.setattr(ProposalItemConfirmDialog, "exec", lambda self: (self._choose("rejected"), 1)[1])

    tab._open_confirm_dialog(0)

    item = json.loads(Path(path).read_text(encoding="utf-8"))["items"][0]
    assert (item["status"], item["type"]) == ("rejected", "triage_failed")
    assert tab._table.item(0, 1).text() == "判定失败"
    QApplication.processEvents()  # 审阅窗口载入条目时挂的延时回调当场消化，不留给后面的用例


def test_review_dialog_evidence_tab_and_default_page(tmp_path):
    """审阅窗口「变更原文」页签展示该条判定依据的技能新旧全文；旧版提案给出占位说明。

    默认页签按类型：修订指引导「文档上下文」，其余看「变更原文」；用户手动切过之后下一条沿用。
    """
    _app()
    root = _make_root(tmp_path)
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    change = {"cid": "C-02", "kind": "skill_changed", "name": "王戎", "skill": "道旁苦李",
              "summary": "技能:道旁苦李 描述/结算变更", "evidence": _EVIDENCE}
    dialog = ProposalItemConfirmDialog({"id": "P-02", "type": "revise_manual", "target": "1.3",
                                        "suggested_text": "建议新文本"},
                                       doc_path=root / "docs" / "元规则整理-完整版.md", change=change)
    assert dialog._tabs.count() == 3 and dialog._tabs.tabText(0) == "变更原文"
    evidence = dialog._evidence_browser.toPlainText()
    assert "旧描述文本" in evidence and "新描述文本" in evidence and "技能调整" in evidence
    assert "不会自动合入" in dialog._diff_browser.toPlainText()
    assert dialog._tabs.currentIndex() == 2  # 修订指引：先看落位的文档上下文

    legacy = ProposalItemConfirmDialog({"id": "P-01", "type": "none", "target": "-"})
    assert "不是由分诊生成" in legacy._evidence_browser.toPlainText()
    assert "无需动母本" in legacy._diff_browser.toPlainText()
    assert legacy._tabs.currentIndex() == 0

    # 用户切到「差异对比」后，下一条（类型不同）不再按类型重选页签
    dialog._tabs.setCurrentIndex(1)
    dialog.load_item({"id": "P-03", "type": "faq_new", "target": "5.2", "suggested_text": "新裁定"}, None, (2, 2))
    assert dialog._tabs.currentIndex() == 1
    fresh = ProposalItemConfirmDialog({"id": "P-01", "type": "none", "target": "-"})
    fresh.load_item({"id": "P-02", "type": "revise_manual", "target": "1.3",
                     "suggested_text": "x"}, None, (2, 2))
    assert fresh._tabs.currentIndex() == 2  # 没手动切过：仍按类型选


def test_review_dialog_rationale_scrolls_when_long_and_fits_when_short(tmp_path):
    """R9.5：理由自动换行；过长时撑到限高后滚动，不挤压下方的合入文本；短理由时高度贴合内容。
    不放进滚动区时长理由会把合入文本挤到最小高度；只设上限不收口时滚动区停在控件默认的
    约三行高（长理由读起来局促），短理由则留白。"""
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import (
        _RATIONALE_MAX_HEIGHT,
        ProposalItemConfirmDialog,
    )

    app = _app()
    long_item = {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "x",
                 "rationale": "判定理由很长。" * 200}
    dialog = ProposalItemConfirmDialog(long_item)
    dialog.resize(1100, 680)
    dialog.show()
    scroll, text_edit = dialog._rationale_scroll, dialog._text_edit

    def settled() -> None:
        for _ in range(3):
            app.processEvents()  # 送达推迟到布局完成后的高度收口

    settled()
    assert scroll.widget() is dialog._rationale_label and dialog._rationale_label.wordWrap()
    # 长理由：撑到上限高度再出滚动条（不停在控件默认的约三行高）
    assert scroll.height() == _RATIONALE_MAX_HEIGHT and scroll.verticalScrollBar().maximum() > 0
    assert text_edit.height() > text_edit.minimumHeight()  # 合入文本没被挤到最小高度

    dialog.load_item({**long_item, "id": "P-02", "rationale": "纯数值调整"})  # 连续审阅切到短理由
    settled()
    assert scroll.verticalScrollBar().maximum() == 0  # 完整可见，不出滚动条
    assert scroll.height() < _RATIONALE_MAX_HEIGHT

    dialog.resize(980, 600)  # 宽度变窄 → 折行变高：收口随新宽度重算
    dialog.load_item(long_item)
    settled()
    assert scroll.height() == _RATIONALE_MAX_HEIGHT and scroll.verticalScrollBar().maximum() > 0
    dialog.close()


def test_review_dialog_continuous_mode_advances_until_done():
    """连续审阅：每次决定交回调落盘；回调给下一条则原地切换、给 None 则关闭、给 False 则留在当前条目。"""
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog

    _app()
    items = [{"id": "P-01", "type": "none", "target": "-", "suggested_text": ""},
             {"id": "P-02", "type": "none", "target": "-", "suggested_text": ""}]
    log: list[tuple[str, str]] = []

    def _next(status, edited, reclassified):
        log.append((dialog.windowTitle(), status))
        return (items[1], None, (2, 2)) if len(log) == 1 else None

    dialog = ProposalItemConfirmDialog(items[0], on_decide=_next, position=(1, 2))
    accepted: list[int] = []
    dialog.accepted.connect(lambda: accepted.append(1))
    assert dialog._position_label.text() == "第 1 / 2 条"
    assert dialog._primary_button.text() == "确认无需变更并下一条"
    assert dialog._reject_button.text() == "驳回并下一条"

    dialog._choose("approved")

    assert dialog.windowTitle() == "审阅提案项 P-02" and accepted == []  # 原地切换，窗口不关
    assert dialog._position_label.text() == "第 2 / 2 条"
    assert dialog._primary_button.text() == "确认无需变更"  # 最后一条：不再带「并下一条」
    assert dialog._reject_button.text() == "驳回"
    dialog._choose("rejected")
    assert accepted == [1]
    assert log == [("审阅提案项 P-01", "approved"), ("审阅提案项 P-02", "rejected")]

    stuck = ProposalItemConfirmDialog(items[0], on_decide=lambda *a: False, position=(1, 2))
    stuck._choose("approved")
    assert stuck.windowTitle() == "审阅提案项 P-01" and stuck.result() != QDialog.DialogCode.Accepted


def test_review_dialog_ctrl_enter_triggers_primary():
    """键盘：Ctrl+Enter 触发主按钮（连续审阅时手不离键盘）。"""
    from PySide6.QtCore import Qt
    from PySide6.QtTest import QTest
    from src.ui.maintenance.rule_doc.proposal_confirm_dialog import (
        ProposalItemConfirmDialog,
    )

    app = _app()
    decided: list[str] = []
    dialog = ProposalItemConfirmDialog(
        {"id": "P-01", "type": "none", "target": "-", "suggested_text": ""},
        on_decide=lambda status, *_: decided.append(status))
    dialog.show()
    app.setActiveWindow(dialog)
    QApplication.processEvents()

    QTest.keyClick(dialog, Qt.Key.Key_Return, Qt.KeyboardModifier.ControlModifier)

    assert decided == ["approved"]


# ---------------------------------------------------------------------------
# 结果条与闭环：脚本结局 → 页内结果条 → 下一步（文案映射在 rule_doc/script_feedback）
# ---------------------------------------------------------------------------

class _IdleRunner:
    """空闲运行器桩：run 返回已启动但不发 finished（完成由用例直接调 _on_finished）。"""

    def is_running(self) -> bool:
        return False

    def run(self, python, script, args, working_dir) -> bool:
        return True


def test_generate_failure_shows_result_bar_with_way_out(tmp_path, monkeypatch):
    """分诊失败在发起处留一条结论与出路；成功不出条（汇总与提示已在页签内）。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    bar = panel._proposal_tab._result_bar
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast",
                        lambda *a, **k: None)
    assert bar.isHidden()

    panel._on_finished(3, None, panel._on_generate_done, failure_codes=GENERATE_FAILURE_NOTES)

    assert not bar.isHidden() and bar.property("tone") == "danger"
    assert bar.title_label.text() == "分诊未执行：大模型通道不可用"
    assert "API 配置" in bar._action_button.text()
    # 「打开 API 配置」是本页签自己的入口，不外发意图
    opened: list[int] = []
    host: list[str] = []
    panel.host_action_requested.connect(host.append)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.SettingsDialog",
                        lambda parent=None: type("_D", (), {"exec": lambda self: opened.append(1)})())
    bar._action_button.click()
    assert opened == [1] and host == []

    panel._on_finished(0, None, panel._on_generate_done)
    assert bar.isHidden()


def test_merge_outcomes_each_get_their_own_result_bar(tmp_path):
    """合入的每种结局各有结论与下一步；「已合入但语料重建失败」按需留意收尾，不算失败。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    bar = panel._proposal_tab._result_bar
    host: list[str] = []
    panel.host_action_requested.connect(host.append)

    panel._emit_output("已合入 1 项：P-01")
    panel._on_finished(0, None, panel._on_apply_proposal_done)
    assert (bar.property("tone"), bar.title_label.text()) == ("success", "合入完成")
    assert "1 项已写入母本" in bar.message_label.text() and bar._action_button.isHidden()

    panel._on_finished(2, None, panel._on_apply_proposal_done, failure_codes=APPLY_FAILURE_NOTES)
    assert (bar.property("tone"), bar.title_label.text()) == ("danger", "未合入：前置校验未过")
    assert bar._action_button.text() == "去数据段差异" and not bar._action_button.isHidden()
    assert panel._last_outcome == "failure"  # 结果条语气与结局词表同口径：没合入就是失败

    panel._on_finished(3, None, panel._on_apply_proposal_done, failure_codes=APPLY_FAILURE_NOTES)
    assert bar.property("tone") == "danger" and "回滚失败" in bar.title_label.text()
    assert "人工核对" in bar.message_label.text()

    panel._on_finished(APPLY_NOTICE_CODE, None, panel._on_apply_proposal_done,
                       sentinel_codes=set(APPLY_NOTICE_NOTES), sentinel_note=APPLY_NOTICE_NOTES)
    assert (panel._last_outcome, panel._last_note) == ("notice", APPLY_NOTICE_NOTES[APPLY_NOTICE_CODE])
    assert "已合入" in bar.title_label.text() and "语料重建失败" in bar.title_label.text()
    assert bar._action_button.text() == "重建元规则语料"
    bar._action_button.click()
    assert host == [REBUILD_RULE_CORPUS]
    assert "✘" not in panel._last_output().rsplit("\n", 1)[-1]  # 需留意不是失败

    # 5 = 母本已合入但 changelog / 「已合入」标记没写成功：同一张说明表按码取句，同样按需留意收尾
    panel._on_finished(5, None, panel._on_apply_proposal_done,
                       sentinel_codes=set(APPLY_NOTICE_NOTES), sentinel_note=APPLY_NOTICE_NOTES)
    assert (panel._last_outcome, panel._last_note) == ("notice", "已合入，但收尾未完成")
    assert (bar.property("tone"), bar.title_label.text()) == ("warning", "已合入，但收尾未完成")
    assert "请勿再次合入" in bar.message_label.text()
    assert "⚠ 已合入，但收尾未完成" in panel._last_output().rsplit("\n", 1)[-1]


def test_result_bar_next_steps_route_local_or_host(tmp_path, monkeypatch):
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    host: list[str] = []
    panel.host_action_requested.connect(host.append)
    refreshed: list[int] = []
    monkeypatch.setattr(panel, "refresh_all", lambda: refreshed.append(1))

    panel._diff_tab.next_step_requested.emit(VIEW_LOG)
    panel._diff_tab.next_step_requested.emit(SYNC_INDEX)
    panel._diff_tab.next_step_requested.emit(GOTO_DIFF)
    assert panel._tabs.currentWidget() is panel._diff_tab
    panel._diff_tab.next_step_requested.emit(REFRESH)

    assert host == [VIEW_LOG, SYNC_INDEX] and refreshed == [1]


def test_apply_json_result_bar_offers_corpus_rebuild_then_retry(tmp_path, monkeypatch):
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    # 应用完成会紧接着重跑 --json 刷新差异表：那一跑清空输出缓冲，结果条须先落
    runs: list[list[str]] = []
    monkeypatch.setattr(panel, "_run_script", lambda args, cb, **kw: runs.append(args))
    bar = panel._diff_tab._result_bar

    panel._emit_output("已应用 3 处确认差异（0.1、0.2）")
    panel._on_finished(0, None, panel._on_apply_json_done)

    assert (bar.title_label.text(), bar._action_button.text()) == ("已更新数据段", "重建元规则语料")
    assert "3 处已写入母本" in bar.message_label.text()
    assert runs and runs[0][0] == "sync_rule_stats.py"  # 差异表照常刷新

    panel._on_finished(1, None, panel._on_apply_json_done, failure_codes=APPLY_JSON_FAILURE_NOTES)
    assert (bar.property("tone"), bar.title_label.text()) == ("danger", "未写入：应用失败")
    assert bar._action_button.text() == "刷新状态"

    # 3 = 数据段已写入但 changelog / 基线快照没写成功：按需留意收尾，差异表照常刷新
    panel._on_finished(3, None, panel._on_apply_json_done,
                       sentinel_codes={3}, sentinel_note=APPLY_JSON_NOTICE_NOTE)
    assert (panel._last_outcome, bar.property("tone")) == ("notice", "warning")
    assert (bar.title_label.text(), bar._action_button.text()) == (APPLY_JSON_NOTICE_NOTE, "重建元规则语料")
    assert runs[-1][0] == "sync_rule_stats.py"


def test_apply_json_entry_declares_its_notice_code(tmp_path, monkeypatch):
    """应用差异启动脚本时带上哨兵码 3：数据段已写入但收尾没做完才会按「已写入、需留意」收尾。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    starts: list[dict] = []
    monkeypatch.setattr(panel, "_run_script", lambda args, cb, **kwargs: starts.append(kwargs))

    panel._run_apply_json("confirmed.json")

    assert starts[0]["sentinel_codes"] == {3} and starts[0]["sentinel_note"] == APPLY_JSON_NOTICE_NOTE
    assert set(starts[0]["failure_codes"]) == {1, 2}


def test_crashed_script_is_not_dressed_up_as_its_business_exit_code(tmp_path):
    """崩溃的退出码是 1，撞上「无可用基线」「检测到差异」等业务码：按失败收尾——
    分诊不说没基线；同步不把崩溃当成「检测到差异」去解析上一轮的旧报告。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    bar = panel._proposal_tab._result_bar
    panel._emit_output(CRASH_MARK + "propose_rule_changes.log")
    panel._on_finished(1, None, panel._on_generate_done, failure_codes=GENERATE_FAILURE_NOTES)
    assert panel._last_outcome == "failure" and panel._last_run_ok is False
    assert "基线" not in bar.title_label.text() and bar.property("tone") == "danger"
    assert "✘ 执行失败" in panel._last_output().rsplit("\n", 1)[-1]

    panel._diff_tab._table.setRowCount(2)  # 模拟上次差异表仍有内容
    panel._emit_output(CRASH_MARK + "sync_rule_stats.log")
    panel._on_finished(1, None, panel._on_sync_done,
                       sentinel_codes={1}, sentinel_note="检测到差异，见差异表")
    assert panel._last_outcome == "failure" and panel._checked is False
    assert panel._diff_tab._table.rowCount() == 2
    assert "✘ 执行失败" in panel._last_output().rsplit("\n", 1)[-1]


def test_script_buttons_show_what_is_running(tmp_path, monkeypatch):
    """脚本在跑时入口置灰并写明在跑什么，取代「看着能点、点了才弹已有任务运行中」。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    monkeypatch.setattr(panel, "_runner", _IdleRunner())
    tab = panel._proposal_tab
    assert tab._apply_button.text() == "合入已确认提案（1）" and tab._apply_button.isEnabled()

    panel._generate_proposal()
    assert tab._generate_button.text() == "分诊中…" and not tab._generate_button.isEnabled()
    assert not tab._apply_button.isEnabled() and "合入中" not in tab._apply_button.text()
    panel._on_finished(0, None, panel._on_generate_done)
    assert tab._generate_button.text() == "分诊并起草" and tab._generate_button.isEnabled()
    assert tab._apply_button.isEnabled()

    panel._apply_proposal("x.json")
    assert tab._apply_button.text() == "合入中…" and not tab._apply_button.isEnabled()
    panel._on_finished(0, None, panel._on_apply_proposal_done)
    assert tab._apply_button.text() == "合入已确认提案（1）" and tab._apply_button.isEnabled()

    # 宿主的语料构建在跑：两个页签的脚本入口一并置灰，结束后恢复
    diff_apply = panel._diff_tab._apply_button
    panel.set_scripts_enabled(False)
    assert not tab._generate_button.isEnabled() and not tab._apply_button.isEnabled()
    assert not diff_apply.isEnabled()
    panel.set_scripts_enabled(True)
    assert tab._generate_button.isEnabled() and tab._apply_button.isEnabled()


def test_tab_busy_survives_enable_recalculation(tmp_path):
    """页签自己记忙碌态：勾选/确认触发的启用重算不会把按钮重新点亮。"""
    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._diff_tab
    tab.apply_diff_result()  # 空表
    tab.set_busy(True, "sync_rule_stats.py --apply-json x.json")
    tab._refresh_summary()
    assert not tab._apply_button.isEnabled()
    assert tab._apply_button.text() == "应用中…"
    tab.set_busy(False)
    assert tab._apply_button.text() == "应用已确认差异"
