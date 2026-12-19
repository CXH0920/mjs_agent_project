# -*- coding: utf-8 -*-
"""语料有效性判定页·武将详情区 pane。

按武将判定时的详情区：一名被调整武将的调整证据只展示一次，名下待判定条目逐条
列出，「整将全部判定有效」一次写回只由该武将的调整触发的条目。点某一条进现有
条目详情逐条判定（失效只能在那里判），可返回本页。确认弹窗与写盘留在
CorpusValidityDialog（judge_requested / unit_requested 只上报意图）。objectName
复用 indexRefine* 样式钩子（同款外观，零新增 QSS）。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from src.business.rag.corpus_validity_service import HeroGroup, ValidityUnit
from src.ui.maintenance.validity_evidence_view import ValidityEvidenceView
from src.ui.maintenance.validity_vocab import (
    MIXED_TEXT,
    STATUS_TEXT,
    STATUS_TONE,
    WHOLE_TEXT,
    detail_text,
    evidence_html,
    hero_banner,
)
from src.ui.shared.style import MUTED_TEXT, ROLE_PRIMARY, TONE_NEUTRAL, WARNING, set_ui_role
from src.ui.shared.widgets import NoticeBanner, StatusBadge


class ValidityHeroPane(QFrame):
    """武将详情区 pane：武将头 → 说明横幅 → 调整证据（只展示一次）→ 名下条目 → 整将判定操作行。"""

    unit_requested = Signal(object)  # 点了名下某一条（ValidityUnit）：进条目详情逐条判定
    judge_requested = Signal(object)  # 整将全部判定有效（带上正在展示的 HeroGroup）

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("indexRefineWorkPane")
        self._group: HeroGroup | None = None
        self._units: list[ValidityUnit] = []  # 与 unit_table 行序一致
        self._build_ui()

    def _build_ui(self) -> None:
        pane_layout = QVBoxLayout(self)
        pane_layout.setContentsMargins(12, 12, 12, 12)
        pane_layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.title_label = QLabel("未选择武将")
        self.title_label.setObjectName("indexRefineItemTitle")
        head.addWidget(self.title_label)
        self.status_badge = StatusBadge("", TONE_NEUTRAL)
        self.status_badge.setVisible(False)
        head.addWidget(self.status_badge)
        self.count_badge = StatusBadge("", TONE_NEUTRAL)
        self.count_badge.setVisible(False)
        head.addWidget(self.count_badge)
        head.addStretch(1)
        pane_layout.addLayout(head)

        self.banner = NoticeBanner("", "", TONE_NEUTRAL, self)
        self.banner.hide()
        pane_layout.addWidget(self.banner)

        # 名下各条共用同一批调整：证据只在这里展示一次，不必逐条重复看
        self.evidence_scroll = ValidityEvidenceView(self)
        self.evidence_scroll.hide()
        pane_layout.addWidget(self.evidence_scroll)

        # 名下条目表：列宽固定（同清单区，大表下 ResizeToContents 逐行算 sizeHint 会卡 UI）
        card = QFrame()
        card.setObjectName("indexRefineSourceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(6)
        card_title = QLabel("名下待判定条目（点一条可逐条判定）")
        card_title.setObjectName("indexRefineFieldName")
        card_layout.addWidget(card_title)
        self.unit_table = QTableWidget(0, 3)
        self.unit_table.setObjectName("indexRefineTable")
        self.unit_table.setHorizontalHeaderLabels(["条目", "基线 · 调整", "整将判定"])
        header = self.unit_table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 170), (2, 96)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.unit_table.setColumnWidth(column, width)
        self.unit_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.unit_table.setWordWrap(False)
        self.unit_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.unit_table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.unit_table.setShowGrid(False)
        self.unit_table.verticalHeader().setVisible(False)
        self.unit_table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        # cellClicked 而非 currentCellChanged：从条目详情返回后再点同一行也要能进去
        self.unit_table.cellClicked.connect(self._on_unit_clicked)
        card_layout.addWidget(self.unit_table, 1)
        pane_layout.addWidget(card, 1)

        # 整将判定操作行：只判有效——失效必须逐条看过语料正文后由人判定
        actions = QHBoxLayout()
        actions.setSpacing(8)
        self.note_edit = QLineEdit()
        self.note_edit.setObjectName("validityNoteEdit")
        self.note_edit.setPlaceholderText("备注（可选，随本次整将判定记录）")
        self.note_edit.setClearButtonEnabled(True)
        actions.addWidget(self.note_edit, 1)
        self.judge_button = QPushButton("整将全部判定有效")
        set_ui_role(self.judge_button, ROLE_PRIMARY)
        self.judge_button.clicked.connect(lambda: self.judge_requested.emit(self._group))
        actions.addWidget(self.judge_button)
        pane_layout.addLayout(actions)

        self.show_group(None)

    def _on_unit_clicked(self, row: int, _column: int = 0) -> None:
        if 0 <= row < len(self._units):
            self.unit_requested.emit(self._units[row])

    # ---------------------------------------------------------------
    # 纯渲染
    # ---------------------------------------------------------------
    def show_group(self, group: HeroGroup | None) -> None:
        """渲染当前武将；group 为 None 时回到未选择态。"""
        self._group = group
        if group is None:
            self.title_label.setText("未选择武将")
            self.status_badge.hide()
            self.count_badge.hide()
            self.banner.hide()
            self.evidence_scroll.hide()
            self._units = []
            self.unit_table.setRowCount(0)
            self.judge_button.setEnabled(False)
            return
        self._units = list(group.units)
        self.title_label.setText(group.hero)
        self.status_badge.setText(STATUS_TEXT[group.status])
        self.status_badge.set_tone(STATUS_TONE[group.status])
        self.status_badge.show()
        self.count_badge.setText(f"{len(self._units)} 条")
        self.count_badge.show()
        title, message, tone = hero_banner(group)
        self.banner.title_label.setText(title)
        self.banner.set_message(message)
        self.banner.set_tone(tone)
        self.banner.show()
        self.evidence_scroll.set_html(evidence_html(group.changes))
        self.evidence_scroll.setVisible(bool(group.changes))
        self.unit_table.setRowCount(len(self._units))
        whole = group.whole
        for row, unit in enumerate(self._units):
            in_whole = unit in whole
            name_item = QTableWidgetItem(unit.label)
            name_item.setToolTip("\n".join(block.block_id for block in unit.blocks))
            scope_item = QTableWidgetItem(WHOLE_TEXT if in_whole else MIXED_TEXT)
            scope_item.setForeground(QColor(MUTED_TEXT if in_whole else WARNING))
            self.unit_table.setItem(row, 0, name_item)
            self.unit_table.setItem(row, 1, QTableWidgetItem(detail_text(unit)))
            self.unit_table.setItem(row, 2, scope_item)
        self.judge_button.setText(f"整将全部判定有效（{len(whole)}）")
        self.judge_button.setEnabled(bool(whole))
        self.judge_button.setToolTip(
            "" if whole else "名下条目都同时被其他武将的调整触发，整将判定不覆盖，请点条目逐条确认")

    def note(self) -> str:
        return self.note_edit.text().strip()

    def clear_note(self) -> None:
        self.note_edit.clear()
