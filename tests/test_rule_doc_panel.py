# -*- coding: utf-8 -*-
"""元规则维护页签测试：本地刷新（提案/疑难/章节解析）与面板渲染。

进程类动作（audit/sync/propose/apply）通过 QProcess 异步执行，测试只覆盖
纯本地刷新与 UI 构造，避免启动真实子进程。
"""

from __future__ import annotations

import json
from pathlib import Path

from PySide6.QtWidgets import QApplication, QDialog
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


def test_sync_sentinel_exit_code(tmp_path):
    """sync_rule_stats 退出码 1 = 检测到差异（哨兵），不显示执行失败。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    panel._clear_script_output()
    called = []
    panel._on_finished(1, None, lambda: called.append(True),
                       sentinel_codes={1}, sentinel_note="检测到差异，见差异表")
    text = panel._last_output()
    assert "⚠ 执行完成（退出码 1：检测到差异，见差异表）" in text
    assert "✘" not in text
    assert called == [True]
    # 未声明哨兵时，非零退出码仍按失败显示
    panel._clear_script_output()
    panel._on_finished(1, None, lambda: None)
    assert "✘ 执行失败（退出码 1）" in panel._last_output()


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


# ---------------------------------------------------------------------------
# B3：提案确认工作台
# ---------------------------------------------------------------------------

def test_proposal_table_renders_b3(tmp_path):
    """B3：6 列表格、状态中文、统计、每行确认按钮。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    assert panel._proposal_tab._table.columnCount() == 6
    assert panel._proposal_tab._table.rowCount() == 1
    # _make_root 的提案项为 approved（P-01）
    assert panel._proposal_tab._table.item(0, 4).text() == "已确认"
    assert panel._proposal_tab._table.item(0, 1).text() == "新增FAQ"
    from PySide6.QtWidgets import QPushButton
    actions = panel._proposal_tab._table.cellWidget(0, 5)
    assert [b.text() for b in actions.findChildren(QPushButton)] == ["查看", "确认"]
    assert "待确认 0 · 已确认 1 · 已驳回 0" in panel._proposal_tab._summary_label.text()


def test_proposal_actions_two_buttons(tmp_path):
    """提案操作列：查看 + 确认 两个按钮并存。"""
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    from PySide6.QtWidgets import QPushButton
    actions = panel._proposal_tab._table.cellWidget(0, 5)
    buttons = [b.text() for b in actions.findChildren(QPushButton)]
    assert buttons == ["查看", "确认"]


def test_proposal_detail_dialog_diff(tmp_path):
    """查看详情：faq_revise 显示 Git 风格 diff（红删 + 绿增）+ 文档上下文。"""
    _app()
    root = _make_root(tmp_path)
    # 覆盖文档与提案：faq_revise，31 个技能 → 32 个技能
    doc = root / "docs" / "元规则整理-完整版.md"
    doc.write_text("### 5.2 武将类裁定（15 条）\n"
                   "| # | 裁定 | 来源 |\n|---|---|---|\n"
                   "| 61 | 限定技=本局限1次，描述以\"限定，\"开头（31个技能） | 数据统计 |\n",
                   encoding="utf-8")
    from src.ui.maintenance.rule_doc.proposal_tab import ProposalDetailDialog
    item = {"id": "P-01", "type": "faq_revise", "target": "faq_61",
            "suggested_text": "限定技=本局限1次，描述以\"限定，\"开头（32个技能）",
            "source": "公告", "basis": "官方公告", "rationale": "统计修订", "status": "pending"}
    dialog = ProposalDetailDialog(root, item)
    diff_text = dialog._diff_browser.toPlainText()
    assert "-" in diff_text and "+" in diff_text  # 红删绿增标记
    assert "31" in diff_text and "32" in diff_text
    context_text = dialog._context_browser.toPlainText()
    assert "| 61 |" in context_text
    assert "### 5.2" in context_text
    dialog.close()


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


def test_refresh_all_cancel_keeps_edits(tmp_path, monkeypatch):
    """刷新前检测未应用的勾选/确认值编辑；答「否」不启动刷新。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    # 宽检测两种偏离：手动勾选候选行（未改值）+ 修改确认值
    panel._diff_tab._table.cellWidget(1, 0).setChecked(True)
    panel._diff_tab._table.item(0, 5).setText("| 武将数 | 200 |")
    asked = []
    monkeypatch.setattr(
        "src.ui.maintenance.rule_doc_panel.QMessageBox.question",
        lambda *a, **k: (asked.append(a), QMessageBox.StandardButton.No)[1])
    started = []
    monkeypatch.setattr(panel, "refresh_audit", lambda: started.append(True))
    panel.refresh_all()
    assert asked and "2 处" in asked[0][2]
    assert not started
    assert panel._pending_sync is False  # 取消时串行链未启动


def test_refresh_all_confirm_proceeds(tmp_path, monkeypatch):
    """有未应用编辑但用户确认刷新：照常启动 audit。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    panel._diff_tab._table.item(0, 5).setText("| 武将数 | 200 |")
    monkeypatch.setattr(
        "src.ui.maintenance.rule_doc_panel.QMessageBox.question",
        lambda *a, **k: QMessageBox.StandardButton.Yes)
    started = []
    monkeypatch.setattr(panel, "refresh_audit", lambda: started.append(True))
    panel.refresh_all()
    assert started == [True]
    assert panel._pending_sync is True


def test_refresh_all_without_edits_skips_confirm(tmp_path, monkeypatch):
    """差异表全为默认状态时刷新不弹确认。"""
    _app()
    root = _make_root(tmp_path)
    _write_sync_report(root)
    panel = RuleDocPanel(root)
    panel._on_sync_done()
    asked = []
    monkeypatch.setattr(
        "src.ui.maintenance.rule_doc_panel.QMessageBox.question",
        lambda *a, **k: asked.append(a))
    started = []
    monkeypatch.setattr(panel, "refresh_audit", lambda: started.append(True))
    panel.refresh_all()
    assert not asked
    assert started == [True]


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


def test_legacy_proposal_hides_triage_summary(tmp_path):
    _app()
    root = _make_root(tmp_path)
    panel = RuleDocPanel(root)
    tab = panel._proposal_tab
    assert tab._triage_label.isHidden()
    assert "待确认 0 · 已确认 1 · 已驳回 0" in tab._summary_label.text()


def test_generate_without_api_profile_guides_to_settings(tmp_path, monkeypatch):
    """无可用档案：不启动脚本、引导打开「API 配置」；配置可用才发分诊请求。"""
    from PySide6.QtWidgets import QMessageBox

    _app()
    panel = RuleDocPanel(_make_root(tmp_path))
    tab = panel._proposal_tab
    emitted, asked, opened = [], [], []
    tab.generate_requested.connect(lambda: emitted.append(True))
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.has_available_api_profile", lambda: False)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: (asked.append(a), QMessageBox.StandardButton.No)[1])
    class _FakeSettings:
        def __init__(self, parent=None):
            opened.append(parent)

        def exec(self):
            return 0

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.SettingsDialog", _FakeSettings)
    tab._generate()
    assert emitted == [] and asked and "API 配置" in asked[0][2]
    assert opened == []  # 答否：不开配置窗
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.QMessageBox.question",
                        lambda *a, **k: QMessageBox.StandardButton.Yes)
    tab._generate()
    assert opened and emitted == []
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.has_available_api_profile", lambda: True)
    tab._generate()
    assert emitted == [True]


def test_panel_runs_triage_with_llm_and_maps_exit_codes(tmp_path, monkeypatch):
    """「分诊并起草」不再硬编码 --no-llm；通道不可用(3)与前置校验未过(2)有定制提示。"""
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
    assert set(runs[0][1]["failure_codes"]) == {3} and "API 配置" in runs[0][1]["failure_codes"][3]
    assert runs[1][0][:2] == ["apply_rule_proposal.py", "--proposal"]
    assert set(runs[1][1]["failure_codes"]) == {2} and "数据段差异" in runs[1][1]["failure_codes"][2]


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

    assert "此前已合入过" in asked[1][2]
    assert emitted == [tab._combo.currentData()] * 2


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
        def __init__(self, item, parent=None, doc_path=None):
            self.item = item

        def exec(self):
            return QDialog.DialogCode.Accepted

        def choice(self):
            return "approved", "人工补写的裁定"

        def reclassified(self):
            return "faq_new", "5.2"

    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.ProposalItemConfirmDialog", _StubDialog)
    monkeypatch.setattr("src.ui.maintenance.rule_doc.proposal_tab.show_toast", lambda *a, **k: None)
    tab._open_confirm_dialog(2)  # 沉底的 P-01（none）
    item = next(it for it in json.loads(path.read_text(encoding="utf-8"))["items"] if it["id"] == "P-01")
    assert (item["type"], item["target"], item["status"], item["edited_text"]) == (
        "faq_new", "5.2", "approved", "人工补写的裁定")
    assert tab._table.item(2, 1).text() == "新增FAQ"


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
    assert dialog._type_combo is not None
    # 保持「无需动母本」时没有"修改后通过"；改判为草案后恢复，通过按钮文案随之变化
    assert dialog._revise_button.isHidden() and dialog._primary_button.text() == "确认无需变更"
    dialog._type_combo.setCurrentIndex(dialog._type_combo.findData("faq_new"))
    assert not dialog._revise_button.isHidden() and dialog._primary_button.text() == "通过"
    draft = ProposalItemConfirmDialog({"id": "P-02", "type": "faq_new", "target": "5.2", "suggested_text": "x"})
    assert draft._type_combo is None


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


def test_detail_dialog_shows_change_evidence_tab(tmp_path):
    """详情对话框「变更原文」页签展示该条判定依据的技能新旧全文；旧版提案给出占位说明。"""
    _app()
    root = _make_root(tmp_path)
    from src.ui.maintenance.rule_doc.proposal_tab import ProposalDetailDialog

    change = {"cid": "C-02", "kind": "skill_changed", "name": "王戎", "skill": "道旁苦李",
              "summary": "技能:道旁苦李 描述/结算变更", "evidence": _EVIDENCE}
    dialog = ProposalDetailDialog(root, {"id": "P-02", "type": "revise_manual", "target": "1.3",
                                         "suggested_text": "建议新文本"}, change=change)
    assert dialog._tabs.count() == 3 and dialog._tabs.tabText(0) == "变更原文"
    evidence = dialog._evidence_browser.toPlainText()
    assert "旧描述文本" in evidence and "新描述文本" in evidence and "技能调整" in evidence
    assert "不会自动合入" in dialog._diff_browser.toPlainText()
    dialog.close()

    legacy = ProposalDetailDialog(root, {"id": "P-01", "type": "none", "target": "-"})
    assert "不是由分诊生成" in legacy._evidence_browser.toPlainText()
    assert "无需动母本" in legacy._diff_browser.toPlainText()
    legacy.close()
