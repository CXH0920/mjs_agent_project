# -*- coding: utf-8 -*-
"""元规则维护·提案项审阅窗口（proposal_confirm_dialog.py）。

自 proposal_tab 拆出（文件行数棘轮）。一个窗口、左证据右决定：
- 左：变更原文 / 差异对比 / 文档上下文三个页签（渲染在 proposal_evidence）。
  默认页签按条目类型选（修订指引导文档上下文，其余看变更原文），用户手动
  切过之后下一条沿用；
- 右：判定结论与理由、合入文本、改判类型与目标位置、决定按钮。
审阅类条目（无需动母本 / 修订指引 / 判定失败）可改判类型与目标位置，是
大模型漏判时不出界面即可补救的入口；校验口径与起草前置校验、合入器一致
（rds.validate_proposal_item）。

连续审阅：传入 on_decide 回调时，每次决定先由回调落盘，回调返回下一条
(item, change, position) 则原地切换、返回 None 则关闭、返回 False（落盘失败）
则留在当前条目。不传回调时保持「一次一条、exec 后由调用方取
choice()/reclassified()」的用法。
doc_path 为 None 时只做不依赖文档的文本检查（独立构造场景）。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QSplitter,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from src.business.rag import rule_doc_service as rds
from src.ui.maintenance.rule_doc.proposal_evidence import (
    build_context_html,
    build_diff_html,
    build_evidence_html,
)
from src.ui.shared.style import ROLE_PRIMARY, ROLE_SECONDARY, set_ui_role

# 改判可选的目标类型：审阅类条目改判为可合入草案，或草案退回为审阅类
_RECLASS_CHOICES = ((rds.NONE_TYPE, "无需动母本"), ("faq_new", "新增FAQ"),
                    ("term_new", "新增表格行"), ("section_new", "新增小节"),
                    (rds.GUIDE_TYPE, "需人工修订"))
_PLACEHOLDER_CHOICE = ("", "（请选择改判类型）")
# 审阅类条目的「通过」只是确认判定/记录处置，按钮文案如实表达
_PRIMARY_TEXTS = {rds.NONE_TYPE: "确认无需变更", rds.GUIDE_TYPE: "已按建议处理"}
_TAB_CONTEXT = 2  # 证据页签序：变更原文 0 / 差异对比 1 / 文档上下文 2
_RATIONALE_MAX_HEIGHT = 140  # 理由区上限：超出才出滚动条，不挤压下方的合入文本


class ProposalItemConfirmDialog(QDialog):
    """提案项审阅窗口：看证据、修改合入文本、做决定（通过 / 修改后通过 / 驳回）。"""

    def __init__(self, item: dict, parent=None, doc_path: Path | None = None, *,
                 change: dict | None = None, on_decide=None, position: tuple[int, int] | None = None):
        super().__init__(parent)
        self._doc_path = doc_path
        self._on_decide = on_decide
        self._status = ""
        self._edited_text: str | None = None
        self._type = str(item.get("type", ""))
        self._target = str(item.get("target", "-"))
        self._tab_follows_type = True  # 用户手动切过证据页签后，下一条不再按类型重选
        self._has_next = False
        self.setMinimumSize(980, 600)
        self._setup_ui()
        self.load_item(item, change, position)

    # ---------------------------------------------------------------
    # 界面
    # ---------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        head = QHBoxLayout()
        self._meta_label = QLabel()
        self._meta_label.setObjectName("metaText")
        head.addWidget(self._meta_label, 1)
        self._position_label = QLabel()  # 连续审阅进度：第 i / n 条
        self._position_label.setObjectName("metaText")
        head.addWidget(self._position_label)
        layout.addLayout(head)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        # 左：证据（变更原文 / 差异对比 / 文档上下文）
        self._tabs = QTabWidget()
        self._evidence_browser = QTextBrowser()
        self._diff_browser = QTextBrowser()
        self._context_browser = QTextBrowser()
        self._tabs.addTab(self._evidence_browser, "变更原文")
        self._tabs.addTab(self._diff_browser, "差异对比")
        self._tabs.addTab(self._context_browser, "文档上下文")
        self._tabs.currentChanged.connect(self._on_tab_changed)
        splitter.addWidget(self._tabs)
        # 右：决定
        decision = QWidget()
        right = QVBoxLayout(decision)
        right.setContentsMargins(0, 0, 0, 0)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        # 判定结论可能很长：换行显示，不再被单行截断
        self._source_label, self._basis_label, self._rationale_label = (QLabel() for _ in range(3))
        for label in (self._source_label, self._basis_label, self._rationale_label):
            label.setWordWrap(True)
        form.addRow("来源:", self._source_label)
        form.addRow("依据:", self._basis_label)
        # 理由放进限高滚动区（与语料有效性判定页的证据区同款）：过长时可滚动
        self._rationale_scroll = QScrollArea()
        self._rationale_scroll.setWidgetResizable(True)
        self._rationale_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._rationale_scroll.setMaximumHeight(_RATIONALE_MAX_HEIGHT)  # 首次收口前的上限
        self._rationale_scroll.setWidget(self._rationale_label)
        form.addRow("理由:", self._rationale_scroll)
        right.addLayout(form)
        # 改判区（仅审阅类条目显示）：类型决定校验与合入方式，目标位置随之可改
        self._reclassify_box = QWidget()
        reclassify = QFormLayout(self._reclassify_box)
        reclassify.setContentsMargins(0, 0, 0, 0)
        self._type_combo = QComboBox()
        for value, label in (_PLACEHOLDER_CHOICE, *_RECLASS_CHOICES):
            self._type_combo.addItem(label, value)
        self._target_edit = QLineEdit()
        reclassify.addRow("改判类型:", self._type_combo)
        reclassify.addRow("目标位置:", self._target_edit)
        right.addWidget(self._reclassify_box)
        divider = QFrame()
        divider.setObjectName("contentDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        right.addWidget(divider)
        right.addWidget(QLabel("合入文本（可编辑，将作为文档落地的内容；无需动母本的条目无需填写）："))
        self._text_edit = QPlainTextEdit()
        self._text_edit.setMinimumHeight(100)
        right.addWidget(self._text_edit, 1)
        self._validation_label = QLabel()
        self._validation_label.setWordWrap(True)
        self._validation_label.hide()
        right.addWidget(self._validation_label)
        footer = QHBoxLayout()
        footer.addStretch(1)
        self._reject_button = None
        self._revise_button = None
        self._primary_button = None
        for text, status, role in (
            ("驳回", "rejected", ROLE_SECONDARY),
            ("修改后通过", "revised", ROLE_SECONDARY),
            ("通过", "approved", ROLE_PRIMARY),
        ):
            button = QPushButton(text)
            set_ui_role(button, role)
            button.clicked.connect(lambda _=False, s=status: self._choose(s))
            footer.addWidget(button)
            if status == "rejected":
                self._reject_button = button
            elif status == "revised":
                self._revise_button = button
            else:
                self._primary_button = button
        self._type_combo.currentIndexChanged.connect(lambda _i: self._sync_buttons())
        close_button = QPushButton("关闭")
        set_ui_role(close_button, ROLE_SECONDARY)
        close_button.clicked.connect(self.reject)
        footer.addWidget(close_button)
        right.addLayout(footer)
        splitter.addWidget(decision)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 1)
        layout.addWidget(splitter, 1)
        # 键盘：Ctrl+Enter 触发主按钮（Esc 关闭由 QDialog 默认提供）
        shortcut = QShortcut(QKeySequence("Ctrl+Return"), self)
        shortcut.activated.connect(self._primary_button.click)

    def _on_tab_changed(self, _index: int) -> None:
        self._tab_follows_type = False

    def load_item(self, item: dict, change: dict | None = None,
                  position: tuple[int, int] | None = None) -> None:
        """载入一条提案项（首次与连续审阅的下一条共用）：证据、决定控件、按钮文案整体刷新。"""
        self._item = item
        self._type = str(item.get("type", ""))
        self._target = str(item.get("target", "-"))
        self._status, self._edited_text = "", None
        self._has_next = bool(position and position[0] < position[1])
        self.setWindowTitle("审阅提案项 %s" % item.get("id", ""))
        self._meta_label.setText(self._meta_text())
        self._position_label.setText("第 %d / %d 条" % position if position else "")
        self._source_label.setText(item.get("source") or "—")
        self._basis_label.setText(item.get("basis") or "—")
        self._rationale_label.setText(item.get("rationale") or "—")
        review = self._type in rds.NON_MERGE_TYPES
        self._reclassify_box.setVisible(review)
        if review:
            # 判定失败不在可选类型里：停在占位项，迫使人工明确选择，不得静默落到"无需动母本"
            self._type_combo.blockSignals(True)
            self._type_combo.setCurrentIndex(max(0, self._type_combo.findData(self._type)))
            self._type_combo.blockSignals(False)
            self._target_edit.setText(self._target)
        self._text_edit.setPlainText(
            item.get("edited_text") or item.get("suggested_text") or "")
        problem = item.get("validation_error")
        self._validation_label.setText("草案未通过前置校验：%s（请修正后通过，或驳回）" % problem if problem else "")
        self._validation_label.setVisible(bool(problem))
        self._evidence_browser.setHtml(
            build_evidence_html(change) if change
            else "<p>（无变更原文：该提案不是由分诊生成）</p>")
        self._diff_browser.setHtml(build_diff_html(self._doc_path, item))
        self._context_browser.setHtml(build_context_html(self._doc_path, item))
        self._sync_buttons()
        if self._tab_follows_type:
            self._tabs.blockSignals(True)
            self._tabs.setCurrentIndex(_TAB_CONTEXT if self._type == rds.GUIDE_TYPE else 0)
            self._tabs.blockSignals(False)
        # 布局完成后按内容收口理由区高度（此时视口宽度才确定）
        QTimer.singleShot(0, self._fit_rationale_height)

    def _fit_rationale_height(self) -> None:
        """理由区高度贴合内容（上限 _RATIONALE_MAX_HEIGHT，超出才出滚动条）。

        QScrollArea 的 sizeHint 偏小，只设上限时长理由停在约三行高、读起来局促；按折行后的
        实际高度定高，长内容撑到上限再滚动。改高度后本窗口的布局不会同步重算，立即失效重算
        （做法同 validity_evidence_view.ValidityEvidenceView._fit_height）。
        """
        width = self._rationale_scroll.viewport().width()
        height = self._rationale_label.heightForWidth(width) if width else 0
        if height:
            self._rationale_scroll.setFixedHeight(min(_RATIONALE_MAX_HEIGHT, height + 4))
            self.layout().invalidate()
            self.layout().activate()

    def resizeEvent(self, event) -> None:
        # 宽度变化会改变理由的折行高度；此刻子控件尚未按新尺寸布局，读到的是旧视口宽度，
        # 推迟到布局完成后再收口
        super().resizeEvent(event)
        QTimer.singleShot(0, self._fit_rationale_height)

    def _meta_text(self) -> str:
        """类型 + 目标位置（章节号带标题，落位一目了然）。"""
        target = self._target
        title = rds.doc_target_catalog(self._doc_path).get(target, {}).get("title") if self._doc_path else None
        return "类型：%s · 目标：%s" % (
            rds.PROPOSAL_TYPE_LABELS.get(self._type, self._type), title or target)

    def _current_type(self) -> str:
        """决定所依据的类型：审阅类取改判控件的选择，其余即条目自身类型。

        按显隐状态（isHidden）而非 isVisible 判断：窗口尚未显示时后者的子控件一律不可见。
        """
        return self._type_combo.currentData() if not self._reclassify_box.isHidden() else self._type

    def _sync_buttons(self) -> None:
        """改判类型后同步按钮：保持「无需动母本」时没有"修改后通过"的语义，通过按钮文案随之变化。"""
        new_type = self._current_type()
        suffix = "并下一条" if self._has_next else ""
        self._primary_button.setText(_PRIMARY_TEXTS.get(new_type, "通过") + suffix)
        self._reject_button.setText("驳回" + suffix)
        self._revise_button.setText("修改后通过" + suffix)
        self._revise_button.setVisible(new_type != rds.NONE_TYPE)

    # ---------------------------------------------------------------
    # 决定
    # ---------------------------------------------------------------
    def _choose(self, status: str) -> None:
        reclassified = None
        if not self._reclassify_box.isHidden():
            self._type = self._type_combo.currentData()
            self._target = self._target_edit.text().strip()
            reclassified = (self._type, self._target)
        text = self._text_edit.toPlainText().strip()
        if status in ("approved", "revised"):
            problem = rds.validate_proposal_item(
                {"type": self._type, "target": self._target, "edited_text": text,
                 "source": self._item.get("source", "")}, self._doc_path)
            if problem:
                QMessageBox.warning(self, "校验失败", problem)
                return
        if reclassified and not reclassified[0]:
            # 判定失败条目停在占位项上直接驳回（通过已被上面的校验拦下）：占位项不是类型，按条目
            # 原类型写回——否则 ("", 目标) 被当作改判结果落盘，条目类型清成空串
            self._type = str(self._item.get("type", ""))
            reclassified = (self._type, self._target)
        original = (self._item.get("edited_text") or self._item.get("suggested_text") or "").strip()
        # 合入文本有改动才记 edited_text；「无需动母本」条目的文本框没有文档语义，不记
        edited = text if (
            status in ("approved", "revised") and text != original and self._type != rds.NONE_TYPE) else None
        if self._on_decide is None:
            self._status, self._edited_text = status, edited
            self.accept()
            return
        nxt = self._on_decide(status, edited, reclassified)
        if nxt is None:
            self.accept()
        elif nxt is not False:
            self.load_item(*nxt)

    def choice(self) -> tuple[str, str | None]:
        """返回 (status, edited_text)；edited_text 为 None 表示未改动（脚本用 suggested_text）。

        仅适用于未传 on_decide 的一次一条用法；连续审阅时每次决定已由回调落盘。
        """
        return self._status, self._edited_text

    def reclassified(self) -> tuple[str, str] | None:
        """确认时的改判结果 (类型, 目标)；类型与目标都未改动返回 None。"""
        if (self._type == str(self._item.get("type", ""))
                and self._target == str(self._item.get("target", "-"))):
            return None
        return self._type, self._target
