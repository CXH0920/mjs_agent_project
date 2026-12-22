# -*- coding: utf-8 -*-
"""元规则维护面板（知识库维护 → 元规则母本）装配壳。

维护对象：docs/元规则整理-完整版.md（规则知识库 T0 母本，只增不删、机器校验）。
四个子页签（文档状态 audit / 数据段差异 sync / 提案工作台 propose / 疑难登记
pending）收敛在 src/ui/maintenance/rule_doc/ 下（第二轮第 15 批审查拆分），
本壳只保留：页签装配、脚本执行底座（ScriptRunner 互斥/哨兵码/ops 日志/输出
缓冲）与跨页签编排（audit→sync 串行、页签角标、下一步建议）。页签经意图
信号请求脚本执行，自身不感知脚本存在。
脚本输出经 script_output 信号转发到知识库维护工作台底部日志（模块单一日志出口）。
"""

from __future__ import annotations

import logging
import sys
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QMessageBox, QPushButton, QTabWidget, QVBoxLayout, QWidget
from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE, ScriptRunner
from src.business.rag import rule_doc_service as rds
from src.ui.maintenance.maintenance_task_state import CANCELLABLE_SCRIPTS, script_label
from src.ui.maintenance.rule_doc.audit_tab import AuditTab
from src.ui.maintenance.rule_doc.diff_tab import DiffTab
from src.ui.maintenance.rule_doc.pending_tab import PendingTab
from src.ui.maintenance.rule_doc.proposal_tab import ProposalTab
from src.ui.maintenance.rule_doc.script_feedback import (
    APPLY_FAILURE_NOTES,
    APPLY_JSON_FAILURE_NOTES,
    APPLY_JSON_NOTICE_CODE,
    APPLY_JSON_NOTICE_NOTE,
    APPLY_NOTICE_NOTES,
    GENERATE_FAILURE_NOTES,
    GOTO_DIFF,
    REFRESH,
    apply_json_result,
    apply_proposal_result,
    generate_result,
    next_step_status,
    script_crashed,
)
from src.ui.maintenance.rule_doc_ops_log import ensure_ops_handler, log_operation
from src.ui.shared.style import ROLE_PRIMARY, TONE_INFO
from src.ui.shared.widgets import PageActionBar

PYTHON = sys.executable

logger = logging.getLogger(__name__)
# 执行记录日志（logs/rule_doc_ops.log）的注册与写入在 rule_doc_ops_log.py


class RuleDocPanel(QWidget):
    """元规则母本维护装配壳：四页签 + 脚本执行底座 + 跨页签编排。"""

    data_changed = Signal()
    # 脚本执行转发：输出汇入知识库维护工作台底部日志（模块单一日志出口）
    script_started = Signal()
    script_output = Signal(bytes)
    script_finished = Signal(int)
    # 结果条「下一步」里本面板没有的能力（同步索引 / 重建元规则语料 / 看日志）：
    # 请求知识库维护面板执行（意图键见 rule_doc/script_feedback）
    host_action_requested = Signal(str)
    _last_exit_code = 0  # 最近一次脚本退出码（完成回调区分成功与业务失败码）

    def __init__(self, root: Path, parent=None, *,
                 external_busy_check: Callable[[], bool] | None = None):
        super().__init__(parent)
        self._root = root
        # 宿主注入的跨面板互斥检查（如知识库维护面板的语料构建是否在执行）；
        # None 时本面板独立复用，仅自身 runner 互斥
        self._external_busy_check = external_busy_check
        self._runner = ScriptRunner(self)
        self._runner.output.connect(self._append_log)
        self._runner.finished.connect(self._on_runner_finished)
        self._pending_finished: tuple = ()  # (on_finished, sentinel_codes, sentinel_note, failure_codes)
        # 最近一次脚本运行是否有业务产物可解析（0/哨兵码/业务失败码为 True）；
        # 崩溃/启动失败时回调不得把空输出解析成结论（见 _on_audit_done）
        self._last_run_ok = True
        # 最近一次脚本的结局（success/notice/failure/cancelled）：宿主据此写日志头、
        # 执行历史与状态栏胶囊；notice 的说明文案（如「已合入，但元规则语料重建失败」）
        # 供宿主写主窗口提示
        self._last_outcome = "success"
        self._last_note = ""
        self._cancelled = False  # 用户主动取消在途：收尾按「已取消」记，不看退出码
        self._pending_sync = False
        # 尚未完成 audit+sync 检查（A2 未检查引导）
        self._checked = False
        # 脚本输出缓冲：替代原内嵌日志控件，供 _last_output() 解析与测试注入
        self._output_text = ""
        self._last_command = ""
        ensure_ops_handler(root)
        self._setup_ui()
        self.refresh()

    # ---------------------------------------------------------------
    # UI 装配（页签本体在 rule_doc/ 子包）
    # ---------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(8, 8, 8, 8)
        layout.setSpacing(8)

        self._action_bar = PageActionBar()
        self._refresh_button = QPushButton("刷新状态")
        self._refresh_button.setToolTip(
            "维护规则母本 docs/元规则整理-完整版.md（只增不删、机器校验）；"
            "依次完成：检查 → 应用差异 → 提案 → 登记疑难")
        self._refresh_button.clicked.connect(self.refresh_all)
        self._action_bar.add_action(self._refresh_button, ROLE_PRIMARY)
        layout.addWidget(self._action_bar)

        # 四个工作流各为一个子页签，页签经意图信号请求脚本执行/跨页联动
        self._tabs = QTabWidget()
        self._tabs.setObjectName("sectionTabs")
        self._audit_tab = AuditTab(self._root, self)
        self._audit_tab.sync_requested.connect(self._jump_to_diff)
        self._audit_tab.check_requested.connect(self.refresh_all)
        self._tabs.addTab(self._audit_tab, "文档状态")
        self._diff_tab = DiffTab(self._root, self)
        self._diff_tab.apply_requested.connect(self._run_apply_json)
        self._diff_tab.next_step_requested.connect(self._on_next_step)
        self._tabs.addTab(self._diff_tab, "数据段差异")
        self._proposal_tab = ProposalTab(self._root, self)
        self._proposal_tab.generate_requested.connect(self._generate_proposal)
        self._proposal_tab.apply_requested.connect(self._apply_proposal)
        self._proposal_tab.next_step_requested.connect(self._on_next_step)
        self._proposal_tab.pending_count_changed.connect(self._on_pending_changed)
        self._tabs.addTab(self._proposal_tab, "提案工作台")
        self._pending_tab = PendingTab(self._root, self)
        self._pending_tab.proposal_created.connect(self._proposal_tab.refresh_proposals)  # 疑难转提案后刷新清单
        self._tabs.addTab(self._pending_tab, "疑难登记")
        layout.addWidget(self._tabs, 1)

    # ---------------------------------------------------------------
    # 刷新编排（本地只读解析，不发进程）
    # ---------------------------------------------------------------
    def refresh(self) -> None:
        """本地只读刷新（提案/疑难/差异表格），不启动进程。"""
        self._proposal_tab.refresh_proposals()
        self._pending_tab.refresh()
        self._proposal_tab.load_detail()
        if not self._checked:
            # A2：打开页面尚未检查时给出明确的第一步指引
            self._action_bar.set_status("尚未检查，点击「刷新状态」开始检查文档", TONE_INFO)

    def refresh_all(self) -> None:
        """串行刷新：先 audit，完成后 sync（避免并发 QProcess 冲突）。"""
        pending = self._diff_tab.unsaved_edit_count()
        if pending:
            # 勾选与「确认值」都是用户输入，audit+sync 完成后差异表整表重建会
            # 丢弃；刷新前必须确认（与编辑器类控件的脏确认同等保护）
            answer = QMessageBox.question(
                self, "未应用的差异编辑",
                "检测到 %d 处未应用的勾选/确认值修改，刷新后将被丢弃。仍要刷新？" % pending,
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No,
            )
            if answer != QMessageBox.StandardButton.Yes:
                return
        self._pending_sync = True
        self.refresh_audit()

    def reload_data(self) -> None:
        self.refresh()

    def refresh_audit(self) -> None:
        self._audit_tab.set_checking(True)
        if not self._run_script(["audit_rule_doc.py"], self._on_audit_done):
            # 入口被拦（已有任务在跑）时不会有完成回调，检查态须就地撤回
            self._audit_tab.set_checking(False)

    def refresh_diffs(self) -> None:
        json_path = rds.sync_json_path(self._root)
        # 退出码 1 = 检测到差异（脚本哨兵语义，非失败）
        self._run_script(["sync_rule_stats.py", "--json", str(json_path)], self._on_sync_done,
                         sentinel_codes={1}, sentinel_note="检测到差异，见差异表")

    # ---------------------------------------------------------------
    # 各命令完成回调（结果渲染委托页签，壳负责角标/串接/下一步）
    # ---------------------------------------------------------------
    def _on_audit_done(self) -> None:
        self._audit_tab.apply_audit_result(self._last_run_ok, self._last_output())
        if not self._last_run_ok:
            # 脚本崩溃/启动失败：不设角标、不串行 sync（保持上次结果）
            return
        # A4 页签角标：文档状态（ERROR+WARN 数）
        counts = self._audit_tab.counts
        badge = counts["ERROR"] + counts["WARN"]
        self._tabs.setTabText(0, "文档状态" if not badge else f"文档状态（{badge}）")
        if self._pending_sync:
            self._pending_sync = False
            self.refresh_diffs()

    def _on_sync_done(self) -> None:
        if not self._last_run_ok:
            # sync 崩溃时磁盘上的 json 是上一轮旧产物，解析会展示过期差异
            return
        self._checked = True
        self._diff_tab.apply_diff_result()
        # A4 页签角标：数据段差异（条数）
        n = len(self._diff_tab.diffs)
        self._tabs.setTabText(1, "数据段差异" if not n else f"数据段差异（{n}）")
        # A3 状态驱动"下一步建议"
        status, tone = self._compose_next_step(self._diff_tab.diffs)
        self._action_bar.set_status(status, tone)

    def _on_apply_json_done(self) -> None:
        """应用完成后重跑 --json 刷新差异表（成功行消失，失败行保留）。"""
        # 结果条先落：随后的 refresh_diffs 会清空输出缓冲，条数要从本次输出取
        self._diff_tab.show_result(apply_json_result(self._last_exit_code, self._last_output()))
        self.refresh_diffs()

    def _on_pending_changed(self, pending: int) -> None:
        # 待处理数一变就同步页签角标与下一步建议（分诊 / 合入 / 审阅都经 refresh_proposals 到这里）：
        # 此前标题只在 refresh() 里写，不点「刷新状态」就一直是旧数字；没检查过时保留「尚未检查」的指引
        self._tabs.setTabText(2, f"提案工作台（{pending}）" if pending else "提案工作台")
        if self._checked:
            self._action_bar.set_status(*self._compose_next_step(self._diff_tab.diffs))

    def _on_generate_done(self) -> None:
        self._proposal_tab.show_result(
            generate_result(self._last_exit_code, self._last_outcome, self._last_output()))
        if self._last_exit_code != 0:
            # 脚本失败（通道不可用/无基线）时没有新提案，不能报成"无新变更"
            self._proposal_tab.refresh_proposals()
            return
        self._proposal_tab.on_generate_finished(self._proposal_ids_before_generate)

    def _on_apply_proposal_done(self) -> None:
        self._proposal_tab.refresh_proposals()
        self._proposal_tab.show_result(
            apply_proposal_result(self._last_exit_code, self._last_output()))

    def _jump_to_diff(self) -> None:
        """audit 明细「去同步」：切到数据段差异页签。"""
        self._tabs.setCurrentIndex(self._tabs.indexOf(self._diff_tab))

    def _on_next_step(self, key: str) -> None:
        """结果条「下一步」：切页签 / 重新检查就地做，其余交知识库维护面板。"""
        if key == GOTO_DIFF:
            self._jump_to_diff()
        elif key == REFRESH:
            self.refresh_all()
        else:
            self.host_action_requested.emit(key)

    def _compose_next_step(self, diffs: list[dict]) -> tuple[str, str]:
        """按审计/差异/提案/疑难状态给出下一步建议（A3；文案在 rule_doc/script_feedback）。"""
        return next_step_status(self._audit_tab.counts, diffs,
                                self._proposal_tab.pending_count, self._pending_tab.open_count)

    # ---------------------------------------------------------------
    # 脚本执行（ScriptRunner 封装 QProcess；页签的意图信号在此启动）
    # ---------------------------------------------------------------
    def is_script_running(self) -> bool:
        """本面板脚本运行器是否在执行（供宿主做跨面板互斥检查）。"""
        return self._runner.is_running()

    def running_task(self) -> tuple[str, str, bool]:
        """运行中脚本的 (友好名, 脚本名, 是否可取消)；空闲或未知时为占位名、不可取消。"""
        name = self._last_command.split()[0].removesuffix(".py") if self._last_command else ""
        return script_label(name), name, name in CANCELLABLE_SCRIPTS

    def cancel_script(self) -> None:
        """终止运行中的脚本（宿主日志头部「取消」的落点）；收尾按「已取消」记。"""
        self._cancelled = True
        self._runner.cancel()

    def set_scripts_enabled(self, enabled: bool) -> None:
        """宿主构建执行期间禁用本面板脚本入口（壳上按钮与子页签脚本按钮一并置灰）。"""
        self._refresh_button.setEnabled(enabled)
        for tab in (self._proposal_tab, self._diff_tab):
            tab.set_busy(not enabled)

    def focus_proposal(self) -> None:
        """切到提案工作台（知识库维护横幅「去分诊」的落点）。"""
        self._tabs.setCurrentWidget(self._proposal_tab)
        self._proposal_tab.load_detail()

    def _generate_proposal(self) -> None:
        # 退出码 3 = 大模型通道不可用（未配置档案或开头判定全部失败），脚本已给出指引
        self._proposal_ids_before_generate = self._proposal_tab.proposal_ids()
        self._run_script(["propose_rule_changes.py"], self._on_generate_done,
                         failure_codes=GENERATE_FAILURE_NOTES)

    def _apply_proposal(self, path: str) -> None:
        # 退出码含义与文案见 rule_doc/script_feedback：2 前置校验未过、3 回滚写入失败、
        # 4 文档已合入但语料重建失败、5 已合入但 changelog / 「已合入」标记没写成功（哨兵：完成但需留意）
        self._run_script(["apply_rule_proposal.py", "--proposal", str(path)],
                         self._on_apply_proposal_done,
                         sentinel_codes=set(APPLY_NOTICE_NOTES), sentinel_note=APPLY_NOTICE_NOTES,
                         failure_codes=APPLY_FAILURE_NOTES)

    def _run_apply_json(self, path) -> None:
        # 3 = 数据段已写入但 changelog / 基线快照没写成功：同样是哨兵
        self._run_script(
            ["sync_rule_stats.py", "--apply-json", str(path)], self._on_apply_json_done,
            sentinel_codes={APPLY_JSON_NOTICE_CODE}, sentinel_note=APPLY_JSON_NOTICE_NOTE,
            failure_codes=APPLY_JSON_FAILURE_NOTES)

    def _run_script(self, args: list[str], on_finished,
                    sentinel_codes: set[int] | None = None,
                    sentinel_note: str | dict[int, str] = "",
                    failure_codes: dict[int, str] | None = None) -> bool:
        """启动脚本，返回是否已启动（入口被拦时为 False）；
        sentinel_codes 为"业务性非零退出码"（如 sync 的 1=有差异），
        sentinel_note 为其说明（多个哨兵码时传 {退出码: 说明}），
        failure_codes 为"业务失败但需定制文案"的退出码映射。
        """
        if self._runner.is_running() or (
            self._external_busy_check is not None and self._external_busy_check()
        ):
            QMessageBox.information(self, "正在执行", "已有任务运行中，请等待完成。")
            return False
        # 清空上一轮输出缓冲，否则 _on_audit_done 解析到累积的多轮 WARN 行，
        # 计数/明细/角标全部翻倍
        self._clear_script_output()
        module = 'src.scripts.' + args[0].removesuffix('.py')
        self._last_command = " ".join(args)
        self._cancelled = False
        self.script_started.emit()
        for tab in (self._proposal_tab, self._diff_tab):
            tab.set_busy(True, self._last_command)  # 脚本入口置灰并写明在跑什么
        self._emit_output("$ python -m " + module + " " + " ".join(args[1:]))
        self._pending_finished = (on_finished, sentinel_codes, sentinel_note, failure_codes)
        # -u：分诊的逐条进度行靠 flush 输出，其余脚本的输出走管道时按块缓冲会成批迟到
        if self._runner.run(PYTHON, None, ['-u', '-m', module] + args[1:], self._root) is False:
            # 启动失败不再走 finished（避免与 run() 返回值抢语义），
            # 这里直接按失败收尾，否则面板永久停在"执行中"
            self._on_finished(
                FAILED_TO_START_EXIT_CODE, None,
                on_finished, sentinel_codes, sentinel_note, failure_codes,
            )
            self.script_finished.emit(FAILED_TO_START_EXIT_CODE)
        return True

    def _on_runner_finished(self, code: int) -> None:
        """ScriptRunner 完成回调：转发到原 _on_finished（保留签名供测试直接调用）。"""
        # 已成功收尾（退出码 0）的不因取消点击晚到而记成取消
        self._on_finished(code, None, *self._pending_finished,
                          cancelled=self._cancelled and code != 0)
        self.script_finished.emit(code)

    def _append_log(self, data: bytes) -> None:
        text = bytes(data).decode("utf-8", errors="replace")
        self._emit_output(text.rstrip("\n"))

    def _emit_output(self, text: str) -> None:
        """追加脚本输出：写入缓冲并转发到工作台底部日志。"""
        if self._output_text:
            self._output_text += "\n"
        self._output_text += text
        self.script_output.emit(text.encode("utf-8"))

    def _clear_script_output(self) -> None:
        """清空输出缓冲（语义等同原内嵌日志控件 clear）。"""
        self._output_text = ""

    def _append_marked(self, text: str, kind: str = "default") -> None:
        # 结论行经工作台日志展示：纯文本，✔/⚠/✘ 前缀承载语义
        self._emit_output(text)

    def _on_finished(self, code: int, _status, on_finished,
                     sentinel_codes: set[int] | None = None,
                     sentinel_note: str | dict[int, str] = "",
                     failure_codes: dict[int, str] | None = None,
                     cancelled: bool = False) -> None:
        crashed = script_crashed(code, self._output_text)  # 崩溃的退出码是 1，会撞上业务码：不套它们的文案
        note = sentinel_note.get(code, "") if isinstance(sentinel_note, dict) else sentinel_note
        # 结论行四种措辞（成功/提示/失败/已取消）；退出码只进执行记录，不面向用户
        if cancelled:
            conclusion, outcome = "⊘ 已取消", "cancelled"
        elif crashed:
            conclusion, outcome = "✘ 执行失败，详见上方输出", "failure"
        elif code == 0:
            conclusion, outcome = "✔ 执行完成", "success"
        elif sentinel_codes and code in sentinel_codes:
            conclusion, outcome = "⚠ " + (note or "执行完成，需留意"), "notice"
        elif failure_codes and code in failure_codes:
            conclusion, outcome = "✘ " + failure_codes[code], "failure"
        elif code == FAILED_TO_START_EXIT_CODE:
            conclusion, outcome = "✘ 任务启动失败，请查看日志", "failure"
        else:
            conclusion, outcome = "✘ 执行失败，详见上方输出", "failure"
        self._append_marked(conclusion, outcome)
        # 执行记录持久化（rule_doc_ops.log）：用户操作轨迹
        log_operation(self._last_command, code, conclusion)
        # 非 0 且非哨兵/业务失败码 = 崩溃、启动失败或已取消，输出无业务产物；
        # 业务失败码（如 --apply-json 的 1/2）有定制文案且回调仍需刷新状态
        self._last_run_ok = (not crashed and (outcome in ("success", "notice")
                                              or bool(failure_codes and code in failure_codes)))
        self._last_exit_code = code
        self._last_outcome = outcome
        self._last_note = note if outcome == "notice" else ""
        for tab in (self._proposal_tab, self._diff_tab):
            tab.set_busy(False)
        try:
            on_finished()
        except Exception as exc:
            logger.exception("脚本完成回调处理失败")
            self._emit_output("刷新失败：%s" % exc)
        self.data_changed.emit()

    def _last_output(self) -> str:
        return self._output_text
