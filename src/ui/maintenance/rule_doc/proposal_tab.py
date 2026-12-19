# -*- coding: utf-8 -*-
"""元规则维护·提案工作台页签（propose，第二轮第 15 批审查拆分）。

从 RuleDocPanel 拆出：提案清单/详情/逐条确认收敛到本页签，ProposalDetailDialog
随迁，ProposalItemConfirmDialog 与变更原文渲染在同包的 proposal_confirm_dialog /
proposal_evidence。提案的生成与合入脚本由宿主执行：「分诊并起草」先确认有可用的
API 档案再发 generate_requested，「合入已确认提案」校验选择并确认后发
apply_requested(path)；脚本完成由宿主回调本页签刷新。

分诊生成的提案按变更粒度展示：顶部汇总条给出「N 条变更：X 条无需动母本，Y 条
建议处理」，需处理条目排前、无需动母本的沉底且不计入待确认；详情对话框的
「变更原文」页签展示该条判定所依据的技能新旧全文。
"""

from __future__ import annotations

import logging
import re
from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QMessageBox,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from src.business.rag import rule_doc_service as rds
from src.business.rag import rule_doc_triage_service as triage
from src.config.profiles import has_available_api_profile
from src.ui.configuration.settings_dialog import SettingsDialog
from src.ui.maintenance.rule_doc.proposal_confirm_dialog import ProposalItemConfirmDialog
from src.ui.maintenance.rule_doc.proposal_evidence import build_evidence_html
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html
from src.ui.shared.style import MUTED_TEXT, ROLE_SECONDARY, TONE_INFO, set_ui_role
from src.ui.shared.widgets import DialogFooter, EmptyState, show_toast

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


class ProposalDetailDialog(QDialog):
    """提案项详情（只读）：变更原文对照 + Git 风格差异对比（复用 rich_diff）+ 文档上下文。"""

    def __init__(self, root: Path, item: dict, parent=None, change: dict | None = None):
        super().__init__(parent)
        self._root = root
        self._item = item
        self._change = change
        self.setWindowTitle("提案项详情 %s" % item.get("id", ""))
        self.setMinimumSize(860, 560)
        self._setup_ui()

    def _doc_path(self) -> Path:
        return self._root / "docs" / "元规则整理-完整版.md"

    def _setup_ui(self) -> None:
        item = self._item
        layout = QVBoxLayout(self)
        meta = QLabel("类型：%s · 目标：%s · 状态：%s" % (
            _type_label(item), item.get("target", "-"),
            _STATUS_LABELS.get(item.get("status", "pending"), item.get("status", "pending"))))
        meta.setObjectName("metaText")
        layout.addWidget(meta)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("来源:", QLabel(item.get("source") or "—"))
        form.addRow("依据:", QLabel(item.get("basis") or "—"))
        form.addRow("理由:", QLabel(item.get("rationale") or "—"))
        layout.addLayout(form)

        self._tabs = QTabWidget()
        # 变更原文：大模型判定所依据的技能新旧全文（旧版提案没有分诊信息时给出占位说明）
        self._evidence_browser = QTextBrowser()
        self._evidence_browser.setHtml(
            build_evidence_html(self._change) if self._change
            else "<p>（无变更原文：该提案不是由分诊生成）</p>")
        self._diff_browser = QTextBrowser()
        self._diff_browser.setHtml(self._build_diff_html())
        self._context_browser = QTextBrowser()
        context = rds.doc_section_context(self._doc_path(), item.get("target", ""))
        self._context_browser.setPlainText(context or "（未找到目标位置上下文）")
        self._tabs.addTab(self._evidence_browser, "变更原文")
        self._tabs.addTab(self._diff_browser, "差异对比")
        self._tabs.addTab(self._context_browser, "文档上下文")
        layout.addWidget(self._tabs, 1)

        footer = DialogFooter(accept_text="关闭", cancel_text="", show_cancel=False)
        footer.accepted.connect(self.accept)
        layout.addWidget(footer)

    def _build_diff_html(self) -> str:
        """按类型构造 diff：修订类用文档当前行 vs 建议文本；新增类整行绿增。"""
        item = self._item
        ptype = item.get("type", "")
        if ptype == rds.NONE_TYPE:
            return "<p>分诊判定：该变更不涉及 T0 语义，无需动母本。</p>"
        if ptype == rds.FAILED_TYPE:
            return "<p>该变更未能完成大模型判定：请在「确认」中改判类型，或驳回。</p>"
        official = (item.get("edited_text") or item.get("suggested_text") or "").strip()
        target_is_faq = bool(re.match(r"faq_\d+", str(item.get("target", ""))))
        if ptype == "faq_revise" or (ptype == rds.GUIDE_TYPE and target_is_faq):
            local = rds.doc_target_line(self._doc_path(), item)
            if local is None:
                local = "（未找到目标行：文档可能已变化）"
            elif ptype == "faq_revise" and local.startswith("|"):
                # 与脚本实合入共用同一替换规则（#A7）
                official = rds.build_faq_revise_row(local, official)
            return rows_to_html(build_diff_rows(local, official))
        if ptype == rds.GUIDE_TYPE:
            # 修订指引不自动合入：给出定位说明与建议内容，由人工按修订流程落地
            return ("<p>需人工修订小节 %s 内的既有条目（不会自动合入）。请对照「文档上下文」定位，"
                    "建议改为：</p>%s" % (item.get("target", "?"), rows_to_html(
                        build_diff_rows("（请在文档上下文中找到需修订的原行）", official))))
        if ptype == "row_revise":
            local = rds.doc_target_line(self._doc_path(), item)
            if local is None:
                local = "（未找到目标行：old_text 不匹配，文档可能已变化）"
            return rows_to_html(build_diff_rows(local, official))
        # 新增类（faq_new / term_new / section_new）
        if ptype == "section_new":
            hint = "（新增小节，将追加到第 %s 章末尾）" % item.get("target", "?")
        else:
            hint = "（新增内容，当前文档无对应行）"
        return rows_to_html(build_diff_rows(hint, official))


class ProposalTab(QWidget):
    """「提案工作台」页签：分诊汇总 + 提案清单 + 逐条确认（B3）。"""

    generate_requested = Signal()  # 请求宿主执行 propose_rule_changes.py
    apply_requested = Signal(str)  # 请求宿主执行 apply_rule_proposal.py（提案路径）

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self._root = root
        self._current_proposal_path = ""
        self._proposal_pending = 0
        self._mergeable = 0  # 当前批次可合入条数（见 _sync_apply_button）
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
            "只合入状态为「已确认/已修订」且会落到文档的条目；请先在「确认」中通过至少一条草案")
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
        current = self._combo.currentText()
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
            idx = self._combo.findText(current)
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
        pending = confirmed = rejected = 0
        for row, it in enumerate(self._items):
            status = it.get("status", "pending")
            muted = it.get("type") == rds.NONE_TYPE
            # 无需动母本且未经人工确认：只是判定记录、不是待办，状态列不显示"待确认"
            status_text = "已判定" if muted and status == "pending" else _STATUS_LABELS.get(status, status)
            values = (it.get("id", ""), _type_label(it), it.get("target", ""),
                      str(it.get("suggested_text", ""))[:80], status_text)
            for col, v in enumerate(values):
                self._table.setItem(row, col, _readonly_item(str(v), muted))
            # 操作列：[查看]（详情 diff）+ [确认]（确认对话框）
            actions = QWidget()
            actions_layout = QHBoxLayout(actions)
            actions_layout.setContentsMargins(0, 0, 0, 0)
            actions_layout.setSpacing(4)
            view_button = QPushButton("查看")
            set_ui_role(view_button, ROLE_SECONDARY)
            view_button.clicked.connect(lambda _=False, idx=row: self._open_detail_dialog(idx))
            actions_layout.addWidget(view_button)
            confirm_button = QPushButton("确认")
            set_ui_role(confirm_button, ROLE_SECONDARY)
            confirm_button.clicked.connect(lambda _=False, idx=row: self._open_confirm_dialog(idx))
            actions_layout.addWidget(confirm_button)
            self._table.setCellWidget(row, 5, actions)
            if muted:
                continue  # 判定记录只供复核，不进入待确认/已确认/已驳回统计
            if status == "pending":
                pending += 1
            elif status in ("approved", "revised"):
                confirmed += 1
            elif status == "rejected":
                rejected += 1
        self._summary_label.setText(
            "待确认 %d · 已确认 %d · 已驳回 %d" % (pending, confirmed, rejected))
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

    def _sync_apply_button(self) -> None:
        """合入按钮随可合入条数启停：没有已确认的可落盘条目时，点下去只会空跑一次脚本。"""
        # 与合入器同口径：status=approved/revised，且不是只审阅、不落文档的类型
        self._mergeable = sum(
            1 for it in self._items
            if it.get("status") in ("approved", "revised") and it.get("type") not in rds.NON_MERGE_TYPES)
        self._apply_button.setText("合入已确认提案（%d）" % self._mergeable)
        self._apply_button.setEnabled(self._mergeable > 0)

    def _item_at(self, row: int) -> dict | None:
        """表格行 → 条目；行号越界返回 None。"""
        return self._items[row] if 0 <= row < len(self._items) else None

    def _open_detail_dialog(self, row: int) -> None:
        """打开提案项详情（变更原文 + 差异对比 + 文档上下文，只读）。"""
        item = self._item_at(row)
        if item is None:
            return
        change = next((c for c in self._proposal.get("changes", [])
                       if c.get("cid") == item.get("change_id")), None)
        dialog = ProposalDetailDialog(self._root, item, self, change)
        dialog.exec()

    def _open_confirm_dialog(self, row: int) -> None:
        """B3：打开逐条确认对话框，确认结果写回提案 JSON。"""
        item = self._item_at(row)
        if item is None or not self._current_proposal_path:
            return
        dialog = ProposalItemConfirmDialog(
            item, self, self._root / "docs" / "元规则整理-完整版.md")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        status, edited_text = dialog.choice()
        new_type, new_target = dialog.reclassified() or (None, None)
        try:
            rds.update_proposal_item(
                self._root, self._current_proposal_path, item["id"], status, edited_text,
                new_type, new_target)
        except (OSError, ValueError) as exc:
            QMessageBox.critical(self, "保存失败", str(exc))
            return
        self.load_detail()
        self.refresh_proposals()
        show_toast(self, "已确认：%s" % _STATUS_LABELS.get(status, status))

    # ---------------------------------------------------------------
    # 生成 / 合入（脚本由宿主执行）
    # ---------------------------------------------------------------
    def _generate(self) -> None:
        """分诊并起草：没有可用 API 档案时引导去配置，不静默降级成占位单。"""
        if not has_available_api_profile():
            answer = QMessageBox.question(
                self, "未配置 API",
                "元规则分诊需要调用大模型，当前没有可用的 API 档案。\n是否现在打开「配置 → API 配置」？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes)
            if answer == QMessageBox.StandardButton.Yes:
                SettingsDialog(parent=self.window()).exec()
            return
        self.generate_requested.emit()

    def _apply(self) -> None:
        path = self._combo.currentData()
        if not path:
            QMessageBox.information(self, "提示", "请先选择提案。")
            return
        message = ("将把「%s」中 %d 条已确认项合入元规则母本。\n"
                   "写入前后都会做文档校验，校验不通过会回滚、不改动文档。"
                   % (self._proposal.get("proposal_id", ""), self._mergeable))
        if Path(path + ".merged").is_file():
            # 部分合入后再合入是正常操作；整批都已合入时再点只会白跑一次，确认前点明
            message += "\n\n该批次此前已合入过：请确认本次有新通过的条目。"
        answer = QMessageBox.question(self, "合入提案", message)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.apply_requested.emit(path)
