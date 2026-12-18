# -*- coding: utf-8 -*-
"""语料有效性判定页·清单区 pane。

搜索 / 武将筛选 / 状态筛选与清单表格的构建和纯渲染收敛到本 pane；编排（类型切换、
选中加载、判定写盘）留在 CorpusValidityDialog——`table.currentCellChanged` 由对话框
在构造后连接，本 pane 不自连。objectName 复用 indexRefine* 样式钩子（同款外观，
零新增 QSS）。
"""

from __future__ import annotations

from collections.abc import Iterable

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import (
    QButtonGroup,
    QComboBox,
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
from src.business.rag.corpus_validity_service import ValidityUnit
from src.ui.maintenance.validity_vocab import STATUS_COLOR, STATUS_FILTERS, STATUS_TEXT, detail_text
from src.ui.shared.style import ROLE_GHOST, set_ui_role
from src.ui.shared.widgets import EmptyState

_ALL_HEROES = "全部武将"


class ValidityListPane(QFrame):
    """清单区 pane：搜索 + 武将筛选 + 状态筛选 + 清单表格 + 空态。"""

    filter_changed = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("indexRefineListPane")
        self._visible: list[ValidityUnit] = []
        self._status_filter = "all"
        self._search_text = ""
        self._build_ui()

    def _build_ui(self) -> None:
        pane_layout = QVBoxLayout(self)
        pane_layout.setContentsMargins(12, 12, 12, 12)
        pane_layout.setSpacing(8)

        # 行 1：搜索框 + 武将筛选（配队按武将名匹配配对中任一武将）
        search_row = QHBoxLayout()
        search_row.setSpacing(8)
        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("indexRefineSearch")
        self.search_edit.setPlaceholderText("搜索名称 / 正文关键词…")
        self.search_edit.setClearButtonEnabled(True)
        # 防抖：大清单下逐键全表重建会卡 UI，停顿 250ms 后才刷新
        self._search_debounce = QTimer(self)
        self._search_debounce.setSingleShot(True)
        self._search_debounce.setInterval(250)
        self._search_debounce.timeout.connect(self.apply_filter)
        self.search_edit.textChanged.connect(lambda *_: self._search_debounce.start())
        search_row.addWidget(self.search_edit, 1)
        hero_label = QLabel("武将:")
        hero_label.setObjectName("indexRefineFilterLabel")
        search_row.addWidget(hero_label)
        self.hero_combo = QComboBox()
        self.hero_combo.setObjectName("validityHeroFilter")
        self.hero_combo.addItem(_ALL_HEROES)
        self.hero_combo.currentIndexChanged.connect(lambda *_: self.filter_changed.emit())
        search_row.addWidget(self.hero_combo)
        pane_layout.addLayout(search_row)

        # 行 2：状态筛选（全部 / 待判定 / 已确认有效 / 已失效）
        status_row = QHBoxLayout()
        status_row.setSpacing(8)
        self.status_group = QButtonGroup(self)
        self.status_group.setExclusive(True)
        for index, (status, label) in enumerate(STATUS_FILTERS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(index == 0)
            set_ui_role(button, ROLE_GHOST)
            button.clicked.connect(lambda _=False, s=status: self._set_status_filter(s))
            self.status_group.addButton(button, index)
            status_row.addWidget(button)
        status_row.addStretch(1)
        pane_layout.addLayout(status_row)

        # 清单表：列宽固定（大清单下 ResizeToContents 逐行 sizeHint 计算会卡 UI）；
        # 固定列合计 266px，给名称列留足宽度——配对名「A + B」折行会把行高撑乱
        self.table = QTableWidget(0, 3)
        self.table.setObjectName("indexRefineTable")
        self.table.setHorizontalHeaderLabels(["名称", "说明", "状态"])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for column, width in ((1, 170), (2, 96)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Fixed)
            self.table.setColumnWidth(column, width)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setWordWrap(False)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QTableWidget.SelectionMode.SingleSelection)
        self.table.setShowGrid(False)
        self.table.verticalHeader().setVisible(False)
        self.table.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        pane_layout.addWidget(self.table, 1)

        self.empty_state = EmptyState("没有匹配的条目", "换个筛选条件，或该语料尚未构建。")
        self.empty_state.setVisible(False)
        pane_layout.addWidget(self.empty_state, 1)

    # ---------------------------------------------------------------
    # 筛选状态（对话框经 filter_changed 驱动刷新）
    # ---------------------------------------------------------------
    def apply_filter(self) -> None:
        """读取搜索框文本并要求刷新（测试直调以绕过防抖）。"""
        self._search_text = self.search_edit.text().strip().lower()
        self.filter_changed.emit()

    def _set_status_filter(self, status: str) -> None:
        self._status_filter = status
        self.filter_changed.emit()

    @property
    def status_filter(self) -> str:
        return self._status_filter

    def set_hero_options(self, heroes: Iterable[str], keep: str = _ALL_HEROES) -> None:
        """重建武将下拉（类型切换后武将集合不同）；keep 仍在选项中则保留，否则重置为「全部武将」。

        程序重建不触发刷新（判定后重载快照时不能把用户选中的武将筛选冲掉）。
        """
        self.hero_combo.blockSignals(True)
        self.hero_combo.clear()
        options = set(heroes)
        self.hero_combo.addItem(_ALL_HEROES)
        self.hero_combo.addItems(sorted(options))
        self.hero_combo.setCurrentText(keep if keep in options else _ALL_HEROES)
        self.hero_combo.blockSignals(False)

    def matches(self, unit: ValidityUnit) -> bool:
        if self._status_filter != "all" and unit.status != self._status_filter:
            return False
        hero = self.hero_combo.currentText()
        if hero != _ALL_HEROES and hero not in unit.heroes:
            return False
        if self._search_text:
            haystack = "\n".join([unit.label, *(block.text for block in unit.blocks)]).lower()
            if self._search_text not in haystack:
                return False
        return True

    @property
    def visible_units(self) -> list[ValidityUnit]:
        """当前筛选后的可见条目（与表格行序一致）。"""
        return self._visible

    # ---------------------------------------------------------------
    # 纯渲染
    # ---------------------------------------------------------------
    def render(self, units: list[ValidityUnit], selected_label: str | None = None) -> None:
        """按筛选结果重建表格行并尽量恢复选中（触发 currentCellChanged 由宿主处理）。"""
        self._visible = list(units)
        self.table.setRowCount(len(self._visible))
        for row, unit in enumerate(self._visible):
            name_item = QTableWidgetItem(unit.label)
            name_item.setToolTip("\n".join(block.block_id for block in unit.blocks))
            detail_item = QTableWidgetItem(detail_text(unit))
            state_item = QTableWidgetItem(STATUS_TEXT[unit.status])
            state_item.setForeground(QColor(STATUS_COLOR[unit.status]))
            self.table.setItem(row, 0, name_item)
            self.table.setItem(row, 1, detail_item)
            self.table.setItem(row, 2, state_item)
        self.table.setVisible(bool(self._visible))
        self.empty_state.setVisible(not self._visible)
        if not self._visible:
            return
        matched = next((row for row, unit in enumerate(self._visible)
                        if unit.label == selected_label), None)
        if matched is None:
            # 目标条目不在可见列表（初始加载 / 被筛选挤出）：先清空选择再选第 0 行，
            # 否则行索引恰好未变时 selectRow 不发 currentCellChanged，详情会停在旧条目上
            self.table.setCurrentCell(-1, -1)
            matched = 0
        self.table.selectRow(matched)
