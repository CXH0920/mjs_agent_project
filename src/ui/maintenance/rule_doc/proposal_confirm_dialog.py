# -*- coding: utf-8 -*-
"""元规则维护·提案项确认对话框（proposal_confirm_dialog.py）。

自 proposal_tab 拆出（文件行数棘轮）：逐条确认提案项——查看依据、编辑合入文本、
选择 通过 / 修改后通过 / 驳回。审阅类条目（无需动母本 / 修订指引 / 判定失败）可在此
改判类型与目标位置，是大模型漏判时不出界面即可补救的入口；校验口径与起草前置
校验、合入器一致（rds.validate_proposal_item）。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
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
    QVBoxLayout,
)
from src.business.rag import rule_doc_service as rds
from src.ui.shared.style import ROLE_PRIMARY, ROLE_SECONDARY, set_ui_role

# 改判可选的目标类型：审阅类条目改判为可合入草案，或草案退回为审阅类
_RECLASS_CHOICES = ((rds.NONE_TYPE, "无需动母本"), ("faq_new", "新增FAQ"),
                    ("term_new", "新增表格行"), ("section_new", "新增小节"),
                    (rds.GUIDE_TYPE, "需人工修订"))
_PLACEHOLDER_CHOICE = ("", "（请选择改判类型）")


class ProposalItemConfirmDialog(QDialog):
    """逐条确认提案项：查看上下文、修改合入文本、选状态（通过/修改后通过/驳回）。

    doc_path 为 None 时只做不依赖文档的文本检查（独立构造场景）。
    """

    def __init__(self, item: dict, parent=None, doc_path: Path | None = None):
        super().__init__(parent)
        self._item = item
        self._doc_path = doc_path
        self._status = ""
        self._edited_text: str | None = None
        self._type = str(item.get("type", ""))
        self._target = str(item.get("target", "-"))
        self.setWindowTitle("确认提案项 %s" % item.get("id", ""))
        self.setMinimumWidth(580)
        self._setup_ui()

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        meta = QLabel("类型：%s · 目标：%s" % (
            rds.PROPOSAL_TYPE_LABELS.get(self._type, self._type), self._target))
        meta.setObjectName("metaText")
        layout.addWidget(meta)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        form.addRow("来源:", QLabel(self._item.get("source") or "—"))
        form.addRow("依据:", QLabel(self._item.get("basis") or "—"))
        form.addRow("理由:", QLabel(self._item.get("rationale") or "—"))
        self._type_combo: QComboBox | None = None
        if self._type in rds.NON_MERGE_TYPES:
            # 改判区：类型决定校验与合入方式，目标位置随之可改
            self._type_combo = QComboBox()
            for value, label in (_PLACEHOLDER_CHOICE, *_RECLASS_CHOICES):
                self._type_combo.addItem(label, value)
            # 判定失败不在可选类型里：停在占位项，迫使人工明确选择，不得静默落到"无需动母本"
            self._type_combo.setCurrentIndex(max(0, self._type_combo.findData(self._type)))
            self._target_edit = QLineEdit(self._target)
            form.addRow("改判类型:", self._type_combo)
            form.addRow("目标位置:", self._target_edit)
        layout.addLayout(form)
        divider = QFrame()
        divider.setObjectName("contentDivider")
        divider.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(divider)
        layout.addWidget(QLabel("合入文本（可编辑，将作为文档落地的内容；无需动母本的条目无需填写）："))
        self._text_edit = QPlainTextEdit()
        self._text_edit.setPlainText(
            self._item.get("edited_text") or self._item.get("suggested_text") or "")
        self._text_edit.setMinimumHeight(120)
        layout.addWidget(self._text_edit)
        if self._item.get("validation_error"):
            warning = QLabel("草案未通过前置校验：%s（请修正后通过，或驳回）" % self._item["validation_error"])
            warning.setWordWrap(True)
            layout.addWidget(warning)
        footer = QHBoxLayout()
        footer.addStretch(1)
        # 审阅类条目的「通过」只是确认判定/记录处置，按钮文案如实表达
        primary_text = {rds.NONE_TYPE: "确认无需变更", rds.GUIDE_TYPE: "已按建议处理"}.get(self._type, "通过")
        self._revise_button = None
        self._primary_button = None
        for text, status, role in (
            ("驳回", "rejected", ROLE_SECONDARY),
            ("修改后通过", "revised", ROLE_SECONDARY),
            (primary_text, "approved", ROLE_PRIMARY),
        ):
            button = QPushButton(text)
            set_ui_role(button, role)
            button.clicked.connect(lambda _=False, s=status: self._choose(s))
            footer.addWidget(button)
            if status == "revised":
                self._revise_button = button
            elif status == "approved":
                self._primary_button = button
        if self._type_combo is not None:
            self._type_combo.currentIndexChanged.connect(lambda _i: self._sync_buttons())
            self._sync_buttons()
        cancel_button = QPushButton("取消")
        set_ui_role(cancel_button, ROLE_SECONDARY)
        cancel_button.clicked.connect(self.reject)
        footer.addWidget(cancel_button)
        layout.addLayout(footer)

    def _sync_buttons(self) -> None:
        """改判类型后同步按钮：保持「无需动母本」时没有"修改后通过"的语义，通过按钮文案随之变化。"""
        new_type = self._type_combo.currentData()
        self._primary_button.setText(
            {rds.NONE_TYPE: "确认无需变更", rds.GUIDE_TYPE: "已按建议处理"}.get(new_type, "通过"))
        self._revise_button.setVisible(new_type != rds.NONE_TYPE)

    def _choose(self, status: str) -> None:
        if self._type_combo is not None:
            self._type = self._type_combo.currentData()
            self._target = self._target_edit.text().strip()
        text = self._text_edit.toPlainText().strip()
        if status in ("approved", "revised"):
            problem = rds.validate_proposal_item(
                {"type": self._type, "target": self._target, "edited_text": text,
                 "source": self._item.get("source", "")}, self._doc_path)
            if problem:
                QMessageBox.warning(self, "校验失败", problem)
                return
        original = (self._item.get("edited_text") or self._item.get("suggested_text") or "").strip()
        self._status = status
        # 合入文本有改动才记 edited_text；「无需动母本」条目的文本框没有文档语义，不记
        self._edited_text = text if (
            status in ("approved", "revised") and text != original and self._type != rds.NONE_TYPE) else None
        self.accept()

    def choice(self) -> tuple[str, str | None]:
        """返回 (status, edited_text)；edited_text 为 None 表示未改动（脚本用 suggested_text）。"""
        return self._status, self._edited_text

    def reclassified(self) -> tuple[str, str] | None:
        """确认时的改判结果 (类型, 目标)；类型与目标都未改动返回 None。"""
        if (self._type == str(self._item.get("type", ""))
                and self._target == str(self._item.get("target", "-"))):
            return None
        return self._type, self._target
