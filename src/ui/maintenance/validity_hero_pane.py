# -*- coding: utf-8 -*-
"""语料有效性判定页·武将详情区 pane。

按武将判定时的详情区：一名被调整武将的调整证据只展示一次，名下待判定条目逐条
列出，「整将全部判定有效」一次写回只由该武将的调整触发的条目。点某一条进现有
条目详情逐条判定（失效只能在那里判），可返回本页。AI 预判的结论以徽标显示，被
点名的条目标色；顶部一行的「AI 预判」「全部判有效」面向整份清单。确认弹窗、脚本
执行与写盘留在 CorpusValidityDialog 与宿主（各信号只上报意图）。objectName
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
    ai_badge,
    detail_text,
    evidence_html,
    hero_banner,
)
from src.ui.shared.style import MUTED_TEXT, ROLE_PRIMARY, ROLE_SECONDARY, TONE_NEUTRAL, WARNING, set_ui_role
from src.ui.shared.widgets import NoticeBanner, StatusBadge

# 被大模型点名的条目：悬停说明（不进批量，也不进整将判定）
NAMED_TOOLTIP = "AI 预判点名：可能受这次调整影响，请逐条确认"


class ValidityHeroPane(QFrame):
    """武将详情区 pane：AI 预判与批量操作行 → 武将头 → 说明横幅 → 调整证据（只展示一次）→ 名下条目 → 整将判定操作行。"""

    unit_requested = Signal(object)  # 点了名下某一条（ValidityUnit）：进条目详情逐条判定
    judge_requested = Signal(object)  # 整将全部判定有效（带上正在展示的 HeroGroup）
    prejudge_requested = Signal()  # 「AI 预判」：对当前语料的待判定武将跑预判脚本（宿主执行）
    judge_all_requested = Signal()  # 「全部判有效」：预判不影响且没有点名条目的武将一次判有效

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

        # 面向整份清单的两个操作（下面各行都是针对当前武将的）：预判只是建议，判不判仍由人点
        batch = QHBoxLayout()
        batch.setSpacing(8)
        self.prejudge_button = QPushButton("AI 预判")
        set_ui_role(self.prejudge_button, ROLE_SECONDARY)
        self.prejudge_button.setToolTip(
            "调用大模型，按被调整武将预判官方调整是否影响名下待判定语料。\n"
            "预判只是建议：不改判定，失效仍需逐条人工确认。")
        self.prejudge_button.clicked.connect(self.prejudge_requested)
        batch.addWidget(self.prejudge_button)
        self.judge_all_button = QPushButton("全部判有效")
        set_ui_role(self.judge_all_button, ROLE_SECONDARY)
        self.judge_all_button.setToolTip(
            "把清单里 AI 预判「不影响」且没有点名条目的武将，各自可整将判定的条目一次判有效。\n"
            "只看当前清单（筛选后的范围）；被判的武将逐名列在确认框里。\n"
            "长文只看了开头的武将不在其中：预判没有看全正文，是否整将判定由你看过证据后决定。")
        self.judge_all_button.clicked.connect(self.judge_all_requested)
        batch.addWidget(self.judge_all_button)
        batch.addStretch(1)
        pane_layout.addLayout(batch)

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
        self.ai_badge = StatusBadge("", TONE_NEUTRAL)
        self.ai_badge.setVisible(False)
        head.addWidget(self.ai_badge)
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
        self.ai_badge.hide()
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
        if group.prejudge is not None:
            text, tone, tip = ai_badge(group.prejudge)
            self.ai_badge.setText(text)
            self.ai_badge.set_tone(tone)
            self.ai_badge.setToolTip(tip)
            self.ai_badge.show()
        title, message, tone = hero_banner(group)
        self.banner.title_label.setText(title)
        self.banner.set_message(message)
        self.banner.set_tone(tone)
        self.banner.show()
        self.evidence_scroll.set_html(evidence_html(group.changes))
        self.evidence_scroll.setVisible(bool(group.changes))
        self.unit_table.setRowCount(len(self._units))
        whole = group.whole
        named = set(group.prejudge.affected) if group.prejudge else set()
        for row, unit in enumerate(self._units):
            in_whole = unit in whole
            name_item = QTableWidgetItem(unit.label)
            name_item.setToolTip(NAMED_TOOLTIP if unit.label in named
                                 else "\n".join(block.block_id for block in unit.blocks))
            if unit.label in named:
                name_item.setForeground(QColor(WARNING))
            scope_item = QTableWidgetItem(WHOLE_TEXT if in_whole else MIXED_TEXT)
            scope_item.setForeground(QColor(MUTED_TEXT if in_whole else WARNING))
            self.unit_table.setItem(row, 0, name_item)
            self.unit_table.setItem(row, 1, QTableWidgetItem(detail_text(unit)))
            self.unit_table.setItem(row, 2, scope_item)
        self.judge_button.setText(f"整将全部判定有效（{len(whole)}）")
        self.judge_button.setEnabled(bool(whole))
        self.judge_button.setToolTip(
            "" if whole else "名下条目都同时被其他武将的调整触发，整将判定不覆盖，请点条目逐条确认")

    def set_batch_scope(self, heroes: int, units: int) -> None:
        """「全部判有效」按钮随清单里可批量的武将数启停（0 时禁用）。"""
        self.judge_all_button.setText(f"全部判有效（{heroes} 名武将 · {units} 条）" if heroes else "全部判有效")
        self.judge_all_button.setEnabled(heroes > 0)

    def note(self) -> str:
        return self.note_edit.text().strip()

    def clear_note(self) -> None:
        self.note_edit.clear()
