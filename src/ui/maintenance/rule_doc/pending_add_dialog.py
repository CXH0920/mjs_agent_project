# -*- coding: utf-8 -*-
"""元规则维护·新增疑难登记对话框（pending_add_dialog.py）。

疑难描述（必填，多行）与涉及技能/卡牌（可空）合并在一个表单里。此前是两步
QInputDialog 串联：第二步点「取消」只取消了「涉及」一项，描述照样落盘，
且落盘后无法回头补描述。这里 Esc、关闭、「取消」都是整体取消；描述为空时
「登记」不可用。写盘不在本对话框（见 PendingTab._add_pending）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFormLayout,
    QLineEdit,
    QPlainTextEdit,
    QVBoxLayout,
)
from src.ui.shared.widgets import DialogFooter


class PendingAddDialog(QDialog):
    """新增疑难登记表单：接受后经 values() 取 (疑难描述, 涉及)。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("新增疑难登记")
        self.setMinimumWidth(480)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignmentFlag.AlignRight)
        self._desc_edit = QPlainTextEdit()
        self._desc_edit.setPlaceholderText("遇到的疑难情形（必填）")
        self._desc_edit.setMinimumHeight(120)
        form.addRow("疑难描述:", self._desc_edit)
        self._involved_edit = QLineEdit()
        self._involved_edit.setPlaceholderText("可空")
        form.addRow("涉及技能/卡牌:", self._involved_edit)
        layout.addLayout(form)
        footer = DialogFooter(accept_text="登记", cancel_text="取消")
        footer.accepted.connect(self._accept_if_valid)
        footer.rejected.connect(self.reject)
        layout.addWidget(footer)
        # 登记按钮随描述有无启用：空描述没有可落盘的内容
        self._accept_button = footer.accept_button
        self._desc_edit.textChanged.connect(self._sync_accept)
        self._sync_accept()

    def _sync_accept(self) -> None:
        self._accept_button.setEnabled(bool(self._desc_edit.toPlainText().strip()))

    def _accept_if_valid(self) -> None:
        if self._desc_edit.toPlainText().strip():
            self.accept()

    def values(self) -> tuple[str, str]:
        """返回 (疑难描述, 涉及技能/卡牌)，均去首尾空白。"""
        return self._desc_edit.toPlainText().strip(), self._involved_edit.text().strip()
