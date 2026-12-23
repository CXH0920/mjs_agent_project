# -*- coding: utf-8 -*-
"""元规则维护·提案工作台页签（propose，第二轮第 15 批审查拆分）。

从 RuleDocPanel 拆出：提案清单与逐条审阅收敛到本页签，审阅窗口
（ProposalItemConfirmDialog）与证据渲染在同包的 proposal_confirm_dialog /
proposal_evidence。提案的生成与合入脚本由宿主执行：「分诊并起草」先确认有可用的
API 档案再发 generate_requested，「合入已确认提案」校验选择并确认后发
apply_requested(path)；脚本完成由宿主回调本页签刷新，结局经 show_result 落成
页内结果条。

分诊生成的提案按变更粒度展示：顶部汇总条给出「N 条变更：X 条无需动母本，Y 条
建议处理」，需处理条目排前、无需动母本的沉底且不计入待确认；审阅窗口的
「变更原文」页签展示该条判定所依据的技能新旧全文。
"""

from __future__ import annotations

import logging
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from src.business.rag import rule_doc_service as rds
from src.business.rag import rule_doc_triage_service as triage
from src.config.profiles import has_available_api_profile
from src.ui.configuration.settings_dialog import SettingsDialog
from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog
from src.ui.maintenance.rule_doc.script_feedback import OPEN_API_CONFIG, generate_result
from src.ui.maintenance.script_result_bar import ScriptResultBar
from src.ui.shared.style import MUTED_TEXT, ROLE_SECONDARY, TONE_INFO, set_ui_role
from src.ui.shared.widgets import EmptyState, show_toast

logger = logging.getLogger(__name__)

# 提案条目状态 → 中文
_STATUS_LABELS = {"pending": "待确认", "approved": "已确认", "revised": "已修订", "rejected": "已驳回"}


def _readonly_item(text: str, muted: bool = False) -> QTableWidgetItem:
    """展示列 item：去掉 ItemIsEditable；muted 为「无需动母本」行的弱化显示。"""
    item = QTableWidgetItem(text)
    item.setFlags(item.flags() & ~Qt.ItemFlag.ItemIsEditable)
    if muted:
        item.setForeground(QBrush(QColor(MUTED_TEXT)))
    return item


def _type_label(item: dict) -> str:
    return rds.PROPOSAL_TYPE_LABELS.get(item.get("type", ""), item.get("type", ""))


class ProposalTab(QWidget):
    """「提案工作台」页签：分诊汇总 + 提案清单 + 逐条确认（B3）。"""

    generate_requested = Signal()  # 请求宿主执行 propose_rule_changes.py
    apply_requested = Signal(str)  # 请求宿主执行 apply_rule_proposal.py（提案路径）
    next_step_requested = Signal(str)  # 结果条「下一步」意图键（见 rule_doc/script_feedback）
    pending_count_changed = Signal(int)  # 待处理条数变化（宿主据此同步页签角标与下一步建议）

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self._root = root
        self._current_proposal_path = ""
        self._proposal_pending = 0
        self._mergeable = 0  # 当前批次可合入条数（见 _sync_apply_button）
        self._busy = False  # 有脚本在跑：脚本入口置灰（见 set_busy）
        # 当前展示的条目（已按"需处理在前、无需动母本沉底"排序）与其所属提案全文
        self._items: list[dict] = []
        self._proposal: dict = {}
        self._build_ui()

    @property
    def pending_count(self) -> int:
        """需人工处置的待确认条目数（不含无需动母本的判定记录；宿主下一步建议用）。"""
        return self._proposal_pending

    # ---------------------------------------------------------------
    # UI 构建
    # ---------------------------------------------------------------
    def _build_ui(self) -> None:
        card = QFrame()
        card.setObjectName("panelCardSurface")
        layout = QVBoxLayout(card)
        # 脚本结果条：分诊/合入结束后的一条结论 + 至多一个下一步，保留到下一次操作
        self._result_bar = ScriptResultBar(self)
        self._result_bar.action_requested.connect(self._on_result_action)
        layout.addWidget(self._result_bar)
        top = QHBoxLayout()
        top.addWidget(QLabel("提案工作台"))
        self._combo = QComboBox()
        self._combo.currentIndexChanged.connect(self.load_detail)
        top.addWidget(self._combo, 1)
        self._generate_button = QPushButton("分诊并起草")
        self._generate_button.setToolTip(
            "对比上次分诊以来的武将数据变更，调用大模型逐条判定是否需动母本，"
            "只对需处理的变更起草提案（使用当前启用的 API 档案）")
        self._generate_button.clicked.connect(self._generate)
        top.addWidget(self._generate_button)
        self._apply_button = QPushButton("合入已确认提案（0）")
        self._apply_button.setEnabled(False)  # 随可合入条数启停，见 _sync_apply_button
        self._apply_button.setToolTip(
            "只合入状态为「已确认/已修订」且会落到文档的条目；请先在「审阅」中通过至少一条草案")
        self._apply_button.clicked.connect(self._apply)
        top.addWidget(self._apply_button)
        layout.addLayout(top)
        self._triage_label = QLabel("")
        self._triage_label.setObjectName("metaText")
        self._triage_label.setWordWrap(True)
        self._triage_label.hide()
        layout.addWidget(self._triage_label)
        self._summary_label = QLabel("待确认 0 · 已确认 0 · 已驳回 0")
        self._summary_label.setObjectName("metaText")
        layout.addWidget(self._summary_label)
        self._table = QTableWidget(0, 6)
        self._table.setHorizontalHeaderLabels(["提案号", "类型", "目标", "建议文本", "状态", "操作"])
        self._table.horizontalHeader().setSectionResizeMode(3, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._table.setShowGrid(False)
        self._table.verticalHeader().setVisible(False)
        self._table.cellDoubleClicked.connect(lambda row, _column: self._open_confirm_dialog(row))
        layout.addWidget(self._table)
        self._empty_label = EmptyState("暂无提案", "可点击「分诊并起草」生成。")
        layout.addWidget(self._empty_label)

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

    # ---------------------------------------------------------------
    # 清单刷新与详情（脚本完成回调也走这里）
    # ---------------------------------------------------------------
    def refresh_proposals(self) -> None:
        proposals = rds.list_proposals(self._root)
        # 无需动母本的判定记录不是待办：计入会让平静周永远显示"提案 N 条待确认"
        # （待处理数由 list_proposals 按条目计数，标签与这里的合计同口径）
        self._proposal_pending = sum(p["pending"] for p in proposals)
        self.pending_count_changed.emit(self._proposal_pending)
        # 按路径恢复选中：标签里的「已确认 / 待处理」计数会随审阅变化，
        # 按整串标签 findText 必然落空（下拉会静默跳回第 0 项，与详情表错位）
        current = self._combo.currentData()
        self._combo.blockSignals(True)
        self._combo.clear()
        # 已合入的批次沉底（组内保持编号倒序）：待办的在上，处理完的不再占默认选中位
        for p in sorted(proposals, key=lambda p: p["merged"]):
            label = "%s（%d 条，已确认 %d）" % (p["proposal_id"], p["total"], p["approved"])
            if p["pending"]:
                label += " · 待处理 %d" % p["pending"]
            if p["merged"]:
                label += " · 已合入"
            self._combo.addItem(label, p["path"])
        if current:
            idx = self._combo.findData(current)
            if idx >= 0:
                self._combo.setCurrentIndex(idx)
        self._combo.blockSignals(False)

    def proposal_ids(self) -> set[str]:
        """当前清单全部提案号；宿主在分诊脚本启动前留存，用于完成后识别新生成的提案。"""
        return {self._combo.itemText(i).split("（")[0] for i in range(self._combo.count())}

    def on_generate_finished(self, before_ids: set[str]) -> None:
        """分诊脚本完成：选中新提案并提示汇总；没有新提案说明自上次分诊以来无新变更。"""
        self.refresh_proposals()
        new_index = next((i for i in range(self._combo.count())
                          if self._combo.itemText(i).split("（")[0] not in before_ids), None)
        if new_index is None:
            show_toast(self, "自上次分诊以来无武将数据变更", TONE_INFO)
            self.load_detail()
            return
        self._combo.blockSignals(True)
        self._combo.setCurrentIndex(new_index)
        self._combo.blockSignals(False)
        self.load_detail()
        show_toast(self, "分诊完成：%s" % triage.summarize_text(self._proposal))

    def load_detail(self) -> None:
        path = self._combo.currentData()
        if not path:
            self._show_empty()
            return
        try:
            proposal = rds.parse_proposal(path)
        except (OSError, ValueError):
            # ValueError 覆盖 JSONDecodeError 与 UnicodeDecodeError——手改
            # 坏的提案文件（含 GBK 等错编码保存）降级为空态而非崩溃
            self._show_empty()
            return
        self._current_proposal_path = path
        self._proposal = proposal
        items = proposal.get("items", [])
        # 展示顺序：需处理在前、无需动母本沉底；JSON 条目顺序不变（合入按原序）
        self._items = [items[i] for i in triage.display_order(items)]
        self._table.setRowCount(len(self._items))
        pending = confirmed = rejected = merged = 0
        for row, it in enumerate(self._items):
            status = it.get("status", "pending")
            muted = it.get("type") == rds.NONE_TYPE
            # 已合入（合入器回写的 merged_at）：内容已在母本里，不再参与合入，状态列如实显示
            done = bool(it.get("merged_at"))
            # 无需动母本且未经人工确认：只是判定记录、不是待办，状态列不显示"待确认"
            status_text = ("已合入" if done
                           else "已判定" if muted and status == "pending"
                           else _STATUS_LABELS.get(status, status))
            values = (it.get("id", ""), _type_label(it), it.get("target", ""),
                      str(it.get("suggested_text", ""))[:80], status_text)
            for col, v in enumerate(values):
                self._table.setItem(row, col, _readonly_item(str(v), muted))
            # 操作列：一个「审阅」入口（证据与决定在同一窗口）；双击整行等同
            review_button = QPushButton("审阅")
            set_ui_role(review_button, ROLE_SECONDARY)
            review_button.clicked.connect(lambda _=False, idx=row: self._open_confirm_dialog(idx))
            self._table.setCellWidget(row, 5, review_button)
            if muted:
                continue  # 判定记录只供复核，不进入待确认/已确认/已驳回统计
            if done:
                merged += 1
            elif status == "pending":
                pending += 1
            elif status in ("approved", "revised"):
                confirmed += 1
            elif status == "rejected":
                rejected += 1
        self._summary_label.setText(
            "待确认 %d · 已确认 %d · 已驳回 %d" % (pending, confirmed, rejected)
            + (" · 已合入 %d" % merged if merged else ""))
        self._sync_apply_button()
        summary = triage.summarize_text(proposal)
        self._triage_label.setText(summary)
        self._triage_label.setVisible(bool(summary))
        self._empty_label.setVisible(not items)

    def _show_empty(self) -> None:
        self._table.setRowCount(0)
        self._items, self._proposal = [], {}
        self._empty_label.setVisible(True)
        self._triage_label.hide()
        self._summary_label.setText("待确认 0 · 已确认 0 · 已驳回 0")
        self._current_proposal_path = ""
        self._sync_apply_button()

    def show_result(self, result) -> None:
        """渲染宿主给的结果条四元组（见 script_feedback）；None 隐藏。"""
        self._result_bar.show_result(result)

    def _on_result_action(self, key: str) -> None:
        """结果条「下一步」：打开 API 配置本页签就能做（与「分诊并起草」的引导同一入口），其余交宿主。"""
        if key == OPEN_API_CONFIG:
            SettingsDialog(parent=self.window()).exec()
        else:
            self.next_step_requested.emit(key)

    def set_busy(self, busy: bool, running: str = "") -> None:
        """宿主有脚本在跑：脚本入口置灰并写明在跑什么（running 为运行中的命令行）。

        按钮启用由页签按提案状态实时重算，外壳强禁会被覆盖——此前表现为
        「看着能点、点了才弹已有任务运行中」；页签记下忙碌态后重算会尊重它。
        """
        self._busy = busy
        self._generate_button.setEnabled(not busy)
        self._generate_button.setText(
            "分诊中…" if "propose_rule_changes" in running else "分诊并起草")
        self._sync_apply_button("apply_rule_proposal" in running)

    def _sync_apply_button(self, merging: bool = False) -> None:
        """合入按钮随可合入条数启停：没有已确认的可落盘条目时，点下去只会空跑一次脚本。"""
        # 与合入器同口径：status=approved/revised、不是只审阅不落文档的类型、且未合入过
        self._mergeable = sum(
            1 for it in self._items
            if it.get("status") in ("approved", "revised") and it.get("type") not in rds.NON_MERGE_TYPES
            and not it.get("merged_at"))
        self._apply_button.setText(
            "合入中…" if merging else "合入已确认提案（%d）" % self._mergeable)
        self._apply_button.setEnabled(self._mergeable > 0 and not self._busy)

    def _item_at(self, row: int) -> dict | None:
        """表格行 → 条目；行号越界返回 None。"""
        return self._items[row] if 0 <= row < len(self._items) else None

    def _open_confirm_dialog(self, row: int) -> None:
        """打开审阅窗口（左证据右决定），决定写回提案 JSON。

        连续审阅：从本行起，做完一条自动进入其后下一条待处理条目（无需动母本的
        判定记录不算待办），窗口不关；全部处理完或中途关闭即结束。
        """
        item = self._item_at(row)
        if item is None or not self._current_proposal_path:
            return
        changes = {c.get("cid"): c for c in self._proposal.get("changes", [])}
        queue = [row] + [r for r in range(row + 1, len(self._items))
                         if self._items[r].get("status", "pending") == "pending"
                         and self._items[r].get("type") != rds.NONE_TYPE]
        decided: list[str] = []
        current = row

        def _decide(status: str, edited_text: str | None, reclassified: tuple | None):
            """落盘当前条目的决定；返回下一条 (item, change, position)，没有下一条返回 None，
            写盘失败返回 False（窗口留在当前条目，可重试或关闭）。"""
            nonlocal current
            try:
                rds.update_proposal_item(
                    self._root, self._current_proposal_path, self._items[current]["id"],
                    status, edited_text, *(reclassified or (None, None)))
            except (OSError, ValueError) as exc:
                QMessageBox.critical(self, "保存失败", str(exc))
                return False
            decided.append(status)
            rest = queue[queue.index(current) + 1:]
            if not rest:
                return None
            current = rest[0]
            return (self._items[current], changes.get(self._items[current].get("change_id")),
                    (queue.index(current) + 1, len(queue)))

        dialog = ProposalItemConfirmDialog(
            item, self, self._root / "docs" / "元规则整理-完整版.md",
            change=changes.get(item.get("change_id")), on_decide=_decide,
            position=(1, len(queue)))
        dialog.exec()
        if not decided:
            return  # 未做任何决定（直接关闭）：不刷新、不提示
        self.load_detail()
        self.refresh_proposals()
        show_toast(self, "已审阅 %d 条：通过 %d · 驳回 %d" % (
            len(decided), sum(s != "rejected" for s in decided),
            sum(s == "rejected" for s in decided)))

    # ---------------------------------------------------------------
    # 生成 / 合入（脚本由宿主执行）
    # ---------------------------------------------------------------
    def _generate(self) -> None:
        """分诊并起草：没有可用 API 档案时分诊无从执行——不启动脚本，落结果条并给出
        「打开 API 配置」（与脚本以退出码 3 报告通道不可用时是同一条）。"""
        if not has_available_api_profile():
            self.show_result(generate_result(3, "failure"))
            return
        self.generate_requested.emit()

    def _apply(self) -> None:
        # 与确认文案同源：合入的始终是详情表所示的批次，不取下拉此刻停在哪
        path = self._current_proposal_path
        if not path:
            QMessageBox.information(self, "提示", "请先选择提案。")
            return
        message = ("将把「%s」中 %d 条已确认项合入元规则母本。\n"
                   "写入前后都会做文档校验，校验不通过会回滚、不改动文档。"
                   % (self._proposal.get("proposal_id", ""), self._mergeable))
        if Path(path + ".merged").is_file():
            # 部分合入后再合入是正常操作：已合入的条目不会再写一遍，本次只落新通过的条目
            message += "\n\n该批次此前已合入过：已合入的条目不会重复写入，本次只合入新通过的条目。"
        answer = QMessageBox.question(self, "合入提案", message)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.apply_requested.emit(path)
