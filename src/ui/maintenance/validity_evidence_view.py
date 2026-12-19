# -*- coding: utf-8 -*-
"""语料有效性判定页·官方调整证据视图。

证据是折行的富文本（调整日期·类型·公告标题 + 各技能修改前后的字符级差异），
高度必须贴合内容：QScrollArea 的 sizeHint 偏大，内容只有一两行时也会占满高度，
在证据与下方内容之间留出大片空白。条目详情与武将详情共用本视图。

objectName 复用 indexRefine* 样式钩子（同款外观，零新增 QSS）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer
from PySide6.QtWidgets import QFrame, QLabel, QScrollArea, QVBoxLayout, QWidget

# 证据区最大高度：超出滚动，不挤压下方内容
EVIDENCE_MAX_HEIGHT = 280


class ValidityEvidenceView(QScrollArea):
    """官方调整证据区：高度贴合内容（上限 EVIDENCE_MAX_HEIGHT），超出才出滚动条。"""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWidgetResizable(True)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setMaximumHeight(EVIDENCE_MAX_HEIGHT)
        host = QWidget()
        host_layout = QVBoxLayout(host)
        host_layout.setContentsMargins(0, 0, 0, 0)
        self.label = QLabel()
        self.label.setObjectName("indexRefineReviewDiff")
        self.label.setWordWrap(True)
        self.label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        host_layout.addWidget(self.label)
        host_layout.addStretch(1)
        self.setWidget(host)

    def set_html(self, html: str) -> None:
        self.label.setText(html)
        # 布局完成后按内容收口（此时视口宽度才确定）
        QTimer.singleShot(0, self._fit_height)

    def _fit_height(self) -> None:
        """证据区高度贴合内容（上限 EVIDENCE_MAX_HEIGHT，超出才出滚动条）。

        改上限后父布局不会同步重算，仍按旧高度给证据区留位：证据区被截短而下方
        内容停在原位（留白），或证据区变高后压住内容。所以改完上限立即让父布局
        失效重算。
        """
        width = self.viewport().width()
        height = self.label.heightForWidth(width) if width else 0
        if not height:
            return
        self.setMaximumHeight(min(EVIDENCE_MAX_HEIGHT, height + 4))
        parent = self.parentWidget()
        if parent is not None and parent.layout() is not None:
            parent.layout().invalidate()
            parent.layout().activate()

    def resizeEvent(self, event) -> None:
        # 宽度变化会改变证据的折行高度；此刻子控件尚未按新尺寸布局，读到的是旧视口宽度，
        # 推迟到布局完成后再收口
        super().resizeEvent(event)
        if not self.isHidden():
            QTimer.singleShot(0, self._fit_height)
