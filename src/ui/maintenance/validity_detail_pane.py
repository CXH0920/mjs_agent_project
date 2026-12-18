# -*- coding: utf-8 -*-
"""语料有效性判定页·详情区 pane。

条目头 / 基线横幅 / 判定证据 / 语料正文 / 判定操作行的构建与纯渲染收敛到本 pane；
确认弹窗与写盘留在 CorpusValidityDialog（`judge_requested` 只上报结论）。
objectName 复用 indexRefine* 样式钩子（同款外观，零新增 QSS）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPlainTextEdit,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)
from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    STATUS_INVALID,
    VERDICT_INVALID,
    VERDICT_VALID,
    ValidityUnit,
)
from src.ui.maintenance.validity_vocab import STATUS_TEXT, STATUS_TONE, banner, evidence_html
from src.ui.shared.style import ROLE_DANGER, ROLE_PRIMARY, TONE_NEUTRAL, set_ui_role
from src.ui.shared.widgets import NoticeBanner, StatusBadge

# 证据区（官方调整前后对比）最大高度：超出滚动，不挤压下方语料正文
_EVIDENCE_MAX_HEIGHT = 280


def _block_ids_text(unit: ValidityUnit) -> str:
    ids = [block.block_id for block in unit.blocks]
    return ids[0] + (f" 等 {len(ids)} 块" if len(ids) > 1 else "")


def _content_text(unit: ValidityUnit) -> str:
    """语料正文（纯文本）：逐块「标签 + 正文」，附块级判定与自动过时提示。

    攻略块=章节 + 正文；配队块=来源/曲名 + 亮点/深解，块前另起一行配对元信息。
    自动过时提示只在块未经人工判定时显示——判定后以判定为准。
    """
    lines: list[str] = []
    if unit.kind == KIND_COMBO:
        meta = unit.meta
        lines.append(f"发布：{meta.get('pub_date') or '未知（按语料基线计）'}　"
                     f"视频：{meta.get('bv') or '—'}　来源：{meta.get('source_md') or '—'}")
        lines.append("")
    for block in unit.blocks:
        lines.append(f"【{block.label or block.block_id}】")
        if block.text:
            lines.append(block.text)
        if block.verdict:
            verdict = "失效" if block.status == STATUS_INVALID else "有效"
            lines.append(f"　人工判定：{verdict}（{block.reviewed_at}）")
        if block.staleness_reason:
            lines.append(f"　⚠ 自动过时判定（检索默认排除）：{block.staleness_reason}")
        if block.staleness_hint:
            lines.append(f"　提示：{block.staleness_hint}")
        lines.append("")
    return "\n".join(lines).rstrip()


class ValidityDetailPane(QFrame):
    """详情区 pane：条目头 → 基线横幅 → 判定证据 → 语料正文 → 判定操作行。"""

    judge_requested = Signal(str)  # 判定结论：valid / invalid

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("indexRefineWorkPane")
        self._build_ui()

    def _build_ui(self) -> None:
        pane_layout = QVBoxLayout(self)
        pane_layout.setContentsMargins(12, 12, 12, 12)
        pane_layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.title_label = QLabel("未选择条目")
        self.title_label.setObjectName("indexRefineItemTitle")
        head.addWidget(self.title_label)
        self.status_badge = StatusBadge("", TONE_NEUTRAL)
        self.status_badge.setVisible(False)
        head.addWidget(self.status_badge)
        self.count_badge = StatusBadge("", TONE_NEUTRAL)
        self.count_badge.setVisible(False)
        head.addWidget(self.count_badge)
        head.addStretch(1)
        self.meta_label = QLabel()
        self.meta_label.setObjectName("indexRefineItemMeta")
        head.addWidget(self.meta_label)
        pane_layout.addLayout(head)

        # 基线与触发信息横幅：让判定依据可见（基线日期 · 最近调整 / 判定日期与备注）
        self.banner = NoticeBanner("", "", TONE_NEUTRAL, self)
        self.banner.hide()
        pane_layout.addWidget(self.banner)

        # 判定证据：官方调整与前后文本对比。富文本标签高度随内容自适应；条目大时
        # 放进限高滚动区，不挤压下方正文
        self.evidence_scroll = QScrollArea()
        self.evidence_scroll.setWidgetResizable(True)
        self.evidence_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.evidence_scroll.setMaximumHeight(_EVIDENCE_MAX_HEIGHT)
        evidence_host = QWidget()
        evidence_layout = QVBoxLayout(evidence_host)
        evidence_layout.setContentsMargins(0, 0, 0, 0)
        self.evidence_label = QLabel()
        self.evidence_label.setObjectName("indexRefineReviewDiff")
        self.evidence_label.setWordWrap(True)
        self.evidence_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        evidence_layout.addWidget(self.evidence_label)
        evidence_layout.addStretch(1)
        self.evidence_scroll.setWidget(evidence_host)
        self.evidence_scroll.hide()
        pane_layout.addWidget(self.evidence_scroll)

        # 语料正文：只读长文本视图（惰性布局，适合整组攻略块）
        card = QFrame()
        card.setObjectName("indexRefineSourceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(6)
        source_title = QLabel("语料正文")
        source_title.setObjectName("indexRefineFieldName")
        card_layout.addWidget(source_title)
        self.content_view = QPlainTextEdit()
        self.content_view.setObjectName("indexRefineSource")
        self.content_view.setReadOnly(True)
        self.content_view.setPlaceholderText("选中条目后显示语料正文……")
        card_layout.addWidget(self.content_view, 1)
        pane_layout.addWidget(card, 1)

        # 判定操作行：备注随本次判定一并记录；判定有效是全对话框唯一 PRIMARY
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.note_edit = QLineEdit()
        self.note_edit.setObjectName("validityNoteEdit")
        self.note_edit.setPlaceholderText("备注（可选，随本次判定记录）")
        self.note_edit.setClearButtonEnabled(True)
        actions.addWidget(self.note_edit, 1)
        self.valid_button = QPushButton("判定有效")
        set_ui_role(self.valid_button, ROLE_PRIMARY)
        self.valid_button.clicked.connect(lambda: self.judge_requested.emit(VERDICT_VALID))
        actions.addWidget(self.valid_button)
        self.invalid_button = QPushButton("判定失效")
        set_ui_role(self.invalid_button, ROLE_DANGER)
        self.invalid_button.clicked.connect(lambda: self.judge_requested.emit(VERDICT_INVALID))
        actions.addWidget(self.invalid_button)
        pane_layout.addLayout(actions)

        self.show_unit(None)

    # ---------------------------------------------------------------
    # 纯渲染
    # ---------------------------------------------------------------
    def show_unit(self, unit: ValidityUnit | None) -> None:
        """渲染当前条目；unit 为 None 时回到未选择态。"""
        if unit is None:
            self.title_label.setText("未选择条目")
            self.status_badge.hide()
            self.count_badge.hide()
            self.meta_label.clear()
            self.banner.hide()
            self.evidence_scroll.hide()
            self.content_view.clear()
            self.valid_button.setEnabled(False)
            self.invalid_button.setEnabled(False)
            return
        self.title_label.setText(unit.label)
        self.status_badge.setText(STATUS_TEXT[unit.status])
        self.status_badge.set_tone(STATUS_TONE[unit.status])
        self.status_badge.show()
        self.count_badge.setText(f"{len(unit.blocks)} 块")
        self.count_badge.show()
        self.meta_label.setText(_block_ids_text(unit))
        self.meta_label.setToolTip("\n".join(block.block_id for block in unit.blocks))
        title, message, tone = banner(unit)
        self.banner.title_label.setText(title)
        self.banner.set_message(message)
        self.banner.set_tone(tone)
        self.banner.show()
        self.evidence_label.setText(evidence_html(unit))
        self.evidence_scroll.setVisible(bool(unit.changes))
        self.content_view.setPlainText(_content_text(unit))
        self.valid_button.setEnabled(True)
        self.invalid_button.setEnabled(True)
        # 布局完成后按内容收口证据区高度（此时视口宽度才确定）
        QTimer.singleShot(0, self._fit_evidence_height)

    def _fit_evidence_height(self) -> None:
        """证据区高度贴合内容（上限 _EVIDENCE_MAX_HEIGHT，超出才出滚动条）。

        QScrollArea 的 sizeHint 偏大，内容只有一两行时也会占满高度，在证据与正文
        之间留出大片空白；按折行后的实际高度设上限。但改上限后本窗格的布局不会
        同步重算，仍按旧高度给证据区留位：证据区被截短而下方正文停在原位（留白），
        或证据区变高后压住正文。所以改完上限立即让本窗格布局失效重算。
        """
        width = self.evidence_scroll.viewport().width()
        height = self.evidence_label.heightForWidth(width) if width else 0
        if height:
            self.evidence_scroll.setMaximumHeight(min(_EVIDENCE_MAX_HEIGHT, height + 4))
            self.layout().invalidate()
            self.layout().activate()

    def resizeEvent(self, event) -> None:
        # 宽度变化会改变证据的折行高度；此刻子控件尚未按新尺寸布局，读到的是旧视口宽度，
        # 推迟到布局完成后再收口
        super().resizeEvent(event)
        if not self.evidence_scroll.isHidden():
            QTimer.singleShot(0, self._fit_evidence_height)

    def note(self) -> str:
        return self.note_edit.text().strip()

    def clear_note(self) -> None:
        self.note_edit.clear()
