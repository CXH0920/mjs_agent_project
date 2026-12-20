# -*- coding: utf-8 -*-
"""语料有效性判定页·清单区 pane。

清单有两种分组：按武将（待判定条目按被调整武将归并，一名武将一行）与按条目
（逐条列出，含判定记录）。搜索 / 武将筛选 / 状态筛选与清单表格的构建和纯渲染
收敛到本 pane；编排（类型切换、选中加载、判定写盘）留在 CorpusValidityDialog——
`table.currentCellChanged` 由对话框在构造后连接，本 pane 不自连。objectName 复用
indexRefine* 样式钩子（同款外观，零新增 QSS）。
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
    QWidget,
)
from src.business.rag.corpus_validity_service import HeroGroup, ValidityUnit
from src.ui.maintenance.validity_vocab import (
    MODE_HERO,
    MODE_LABELS,
    MODE_UNIT,
    STATUS_COLOR,
    STATUS_FILTERS,
    STATUS_TEXT,
    detail_text,
    detail_tooltip,
)
from src.ui.shared.style import ROLE_GHOST, set_ui_role
from src.ui.shared.widgets import EmptyState

_ALL_HEROES = "全部武将"

# 清单一行：按条目 = 判定单元；按武将 = 被调整武将（读取接口与判定单元对齐）
ValidityRow = ValidityUnit | HeroGroup


class ValidityListPane(QFrame):
    """清单区 pane：搜索 + 武将筛选 + 分组（按武将 / 按条目）+ 状态筛选 + 清单表格 + 空态。"""

    filter_changed = Signal()
    mode_changed = Signal(str)  # 用户点了分组按钮：hero / unit

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("indexRefineListPane")
        self._visible: list[ValidityRow] = []
        self._status_filter = "all"
        self._search_text = ""
        self._hero_mode = False
        self._build_ui()

    def _build_ui(self) -> None:
        pane_layout = QVBoxLayout(self)
        pane_layout.setContentsMargins(12, 12, 12, 12)
        pane_layout.setSpacing(8)

        # 行 1：搜索框 + 分组（按武将 = 待判定按被调整武将归并，一名武将一行；按条目 = 逐条与
        # 判定记录）+ 武将筛选（配队按武将名匹配配对中任一武将）。分组不放状态筛选那一排：
        # 清单区的最小宽度取决于最宽的一排，它又决定工作台能否进页内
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
        self.mode_group = QButtonGroup(self)
        self.mode_group.setExclusive(True)
        self.mode_buttons: dict[str, QPushButton] = {}
        for index, (mode, label) in enumerate(MODE_LABELS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(mode == MODE_UNIT)
            set_ui_role(button, ROLE_GHOST)
            button.clicked.connect(lambda _=False, m=mode: self._click_mode(m))
            self.mode_group.addButton(button, index)
            self.mode_buttons[mode] = button
            search_row.addWidget(button)
        hero_label = QLabel("武将:")
        hero_label.setObjectName("indexRefineFilterLabel")
        search_row.addWidget(hero_label)
        self.hero_combo = QComboBox()
        self.hero_combo.setObjectName("validityHeroFilter")
        self.hero_combo.addItem(_ALL_HEROES)
        self.hero_combo.currentIndexChanged.connect(lambda *_: self.filter_changed.emit())
        search_row.addWidget(self.hero_combo)
        pane_layout.addLayout(search_row)

        # 行 2：状态筛选（全部 / 待判定 / 已确认有效 / 已失效），整排放进容器。按武将时收起——
        # 武将行只有待判定一种状态，「已失效」之类的筛选留着只会筛出空清单；只藏按钮不行，
        # 这一排的宽度不会从清单区的最小宽度里让出来
        self.status_row = QWidget(self)
        status_layout = QHBoxLayout(self.status_row)
        status_layout.setContentsMargins(0, 0, 0, 0)
        status_layout.setSpacing(8)
        self.status_group = QButtonGroup(self)
        self.status_group.setExclusive(True)
        for index, (status, label) in enumerate(STATUS_FILTERS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(index == 0)
            set_ui_role(button, ROLE_GHOST)
            button.clicked.connect(lambda _=False, s=status: self._set_status_filter(s))
            self.status_group.addButton(button, index)
            status_layout.addWidget(button)
        status_layout.addStretch(1)
        pane_layout.addWidget(self.status_row)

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

    @property
    def hero_mode(self) -> bool:
        return self._hero_mode

    def set_mode(self, mode: str) -> None:
        """切到指定分组并回写按钮选中态。按武将时收起状态筛选、回到「全部」——
        武将行只有待判定一种状态，「已失效」之类的筛选留着只会筛出空清单。"""
        self._hero_mode = mode != MODE_UNIT
        self.mode_buttons[mode].setChecked(True)
        self._status_filter = "all"
        self.status_group.buttons()[0].setChecked(True)
        self.status_row.setVisible(not self._hero_mode)

    def _click_mode(self, mode: str) -> None:
        """点分组按钮：与当前分组相同不响应（独占组里再点已选中的按钮仍会发 clicked）。"""
        if (mode == MODE_HERO) == self._hero_mode:
            return
        self.set_mode(mode)
        self.mode_changed.emit(mode)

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

    def matches(self, row: ValidityRow) -> bool:
        if self._status_filter != "all" and row.status != self._status_filter:
            return False
        hero = self.hero_combo.currentText()
        if hero != _ALL_HEROES and hero not in row.heroes:
            return False
        if self._search_text:
            haystack = "\n".join([row.label, *(block.text for block in row.blocks)]).lower()
            if self._search_text not in haystack:
                return False
        return True

    @property
    def visible_rows(self) -> list[ValidityRow]:
        """当前筛选后的可见行（与表格行序一致）。"""
        return self._visible

    # ---------------------------------------------------------------
    # 纯渲染
    # ---------------------------------------------------------------
    def render(self, rows: list[ValidityRow], selected_label: str | None = None) -> None:
        """按筛选结果重建表格行并尽量恢复选中（触发 currentCellChanged 由宿主处理）。"""
        self._visible = list(rows)
        self.table.setRowCount(len(self._visible))
        for index, row in enumerate(self._visible):
            name_item = QTableWidgetItem(row.label)
            name_item.setToolTip("\n".join(block.block_id for block in row.blocks))
            detail_item = QTableWidgetItem(detail_text(row))
            detail_item.setToolTip(detail_tooltip(row))
            state_item = QTableWidgetItem(STATUS_TEXT[row.status])
            state_item.setForeground(QColor(STATUS_COLOR[row.status]))
            self.table.setItem(index, 0, name_item)
            self.table.setItem(index, 1, detail_item)
            self.table.setItem(index, 2, state_item)
        self.table.setVisible(bool(self._visible))
        self.empty_state.setVisible(not self._visible)
        if not self._visible:
            return
        matched = next((index for index, row in enumerate(self._visible)
                        if row.label == selected_label), None)
        if matched is None:
            # 目标条目不在可见列表（初始加载 / 被筛选挤出）：先清空选择再选第 0 行，
            # 否则行索引恰好未变时 selectRow 不发 currentCellChanged，详情会停在旧条目上
            self.table.setCurrentCell(-1, -1)
            matched = 0
        self.table.selectRow(matched)
