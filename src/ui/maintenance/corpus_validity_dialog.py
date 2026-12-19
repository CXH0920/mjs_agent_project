# -*- coding: utf-8 -*-
"""语料有效性判定对话框：确认武将攻略 / 配队语料在官方调整后是否仍然有效。

左栏「武将攻略」「组合语料」与审计横幅的「去判定」共用入口，初始语料类型由入口
决定。UI 结构：顶部总览条（进度 + 语料类型切换）→ 左清单区（搜索 / 武将筛选 /
状态筛选）→ 右详情区（基线横幅 + 官方调整前后对比 + 语料正文 + 判定操作）→
底部关闭。

待判定是运行时推导（corpus_validity_service），不落盘：判「有效」把基线滚到判定
当日并退出待判定，判「失效」写 is_current=false 排除注入，两者都可翻案。写盘由
业务层完成，对话框只做确认、重载快照与定位下一条待判定。
"""

from __future__ import annotations

import logging
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QButtonGroup,
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QProgressBar,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from src.business.rag.corpus_validity_service import (
    KIND_GUIDE,
    STATUS_PENDING,
    VERDICT_INVALID,
    VERDICT_VALID,
    ValidityUnit,
    judge_validity,
    load_validity,
    sort_units,
)
from src.ui.maintenance.validity_detail_pane import ValidityDetailPane
from src.ui.maintenance.validity_list_pane import ValidityListPane
from src.ui.maintenance.validity_vocab import KIND_LABELS, overview_text
from src.ui.shared.style import ROLE_GHOST, TONE_NEUTRAL, TONE_SUCCESS, set_tone, set_ui_role
from src.ui.shared.widgets import PageHeader, show_toast

logger = logging.getLogger("corpus_validity")

_VERDICT_LABEL = {VERDICT_VALID: "有效", VERDICT_INVALID: "失效"}


class CorpusValidityDialog(QDialog):
    """语料有效性判定工作台对话框。"""

    def __init__(self, root: Path, parent=None, *, kind: str = KIND_GUIDE):
        """kind（guide / combo）：入口决定的初始语料类型。"""
        super().__init__(parent)
        self._root = Path(root)
        self._kind = kind
        self._all_units: list[ValidityUnit] = []  # 两份语料的全部条目（总览用）
        self._units: list[ValidityUnit] = []  # 当前语料类型的条目（待判定在前）
        self._current: ValidityUnit | None = None
        # 本次会话有判定改变了检索版本戳（失效排除 / 翻案恢复）：向量索引需重建后
        # 才对向量检索生效。宿主监听语料目录变化后刷新并在索引落后时留「立即同步」
        # （MaintenanceWorkbenchHost），本标志保留给调用方自行判断
        self.index_outdated = False
        self.setWindowTitle("语料有效性判定")
        # 样式钩子复用索引精化对话框的 indexRefine*（同款外观，零新增 QSS）
        self.setObjectName("indexRefineDialog")
        self.resize(1160, 720)
        self._setup_ui()
        self._reload()

    # ---------------------------------------------------------------
    # UI 构建
    # ---------------------------------------------------------------
    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)
        layout.addWidget(PageHeader(
            "语料有效性判定",
            "对照官方调整记录，确认武将攻略 / 配队语料是否仍然有效（判定写回语料，重建不覆盖）。",
        ))
        layout.addWidget(self._build_overview_bar())

        # 页内工作区由宿主经 _splitter 定清单/详情区的默认比例（MaintenanceWorkbenchHost）
        self._splitter = splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        self._list_pane = ValidityListPane()
        splitter.addWidget(self._list_pane)
        self._detail_pane = ValidityDetailPane()
        splitter.addWidget(self._detail_pane)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        # 清单区 520px：名称列要容下配对名「四字武将 + 四字武将」
        splitter.setSizes([520, 700])
        layout.addWidget(splitter, 1)

        self._list_pane.table.currentCellChanged.connect(lambda *_: self._on_table_selected())
        self._list_pane.filter_changed.connect(self._refresh_table)
        self._detail_pane.judge_requested.connect(self._on_judge)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_button = QPushButton("关闭")
        set_ui_role(close_button, ROLE_GHOST)
        close_button.clicked.connect(self.reject)
        footer.addWidget(close_button)
        layout.addLayout(footer)

    def _build_overview_bar(self) -> QWidget:
        """总览条：进度条 + 统计文字 + 下一条待判定 + 语料类型切换（右对齐）。"""
        bar = QFrame()
        bar.setObjectName("indexRefineOverview")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(12, 6, 12, 6)
        bar_layout.setSpacing(12)

        self._progress = QProgressBar()
        self._progress.setObjectName("indexRefineProgress")
        self._progress.setMaximumWidth(240)
        self._progress.setTextVisible(True)
        self._progress.setFormat("已判定 %v/%m")
        set_tone(self._progress, TONE_NEUTRAL)
        bar_layout.addWidget(self._progress)

        self._overview_label = QLabel()
        self._overview_label.setObjectName("indexRefineOverviewText")
        bar_layout.addWidget(self._overview_label, 1)

        self._next_button = QPushButton("下一条待判定 ▸")
        set_ui_role(self._next_button, ROLE_GHOST)
        self._next_button.clicked.connect(lambda _=False: self._goto_next_pending())
        bar_layout.addWidget(self._next_button)

        # 语料类型切换右对齐；状态筛选在清单区，两者物理隔离
        self._kind_group = QButtonGroup(self)
        self._kind_group.setExclusive(True)
        self._kind_buttons: dict[str, QPushButton] = {}
        for index, (candidate, label) in enumerate(KIND_LABELS):
            button = QPushButton(label)
            button.setCheckable(True)
            button.setChecked(candidate == self._kind)
            set_ui_role(button, ROLE_GHOST)
            button.clicked.connect(lambda _=False, k=candidate: self._set_kind(k))
            self._kind_group.addButton(button, index)
            self._kind_buttons[candidate] = button
            bar_layout.addWidget(button)
        return bar

    @property
    def _table(self):
        return self._list_pane.table

    # ---------------------------------------------------------------
    # 快照加载、筛选与选中
    # ---------------------------------------------------------------
    def _reload(self, select_label: str | None = None) -> None:
        """重读语料快照（打开时与每次判定后）：待判定由语料与时间轴现算，不在内存里改状态。"""
        self._all_units = load_validity(self._root)
        self._units = sort_units(unit for unit in self._all_units if unit.kind == self._kind)
        # 判定后重载不能冲掉用户选中的武将筛选
        self._list_pane.set_hero_options(
            (hero for unit in self._units for hero in unit.heroes),
            keep=self._list_pane.hero_combo.currentText())
        self._render(select_label)
        self._update_overview()

    def _refresh_table(self) -> None:
        """筛选变化：按筛选重建清单并尽量保持当前条目选中。"""
        self._render(self._current.label if self._current else None)
        self._update_overview()

    def show_kind(self, kind: str) -> None:
        """宿主入口（页内工作区每次进入）：切到指定语料类型并重读快照——语料与时间轴
        可能在别处被改过。类型不变时保持当前选中与输入到一半的备注；切换类型则从新清单首行开始。"""
        same = kind == self._kind
        label = self._current.label if same and self._current else None
        note = self._detail_pane.note_edit.text()
        self._set_kind(kind)
        self._reload(label)
        if same and self._current is not None and self._current.label == label:
            self._detail_pane.note_edit.setText(note)

    def _render(self, selected_label: str | None) -> None:
        self._list_pane.render(
            [unit for unit in self._units if self._list_pane.matches(unit)], selected_label)
        # render 内 selectRow 在行号恰好未变时不发 currentCellChanged，这里兜底同步详情
        self._on_table_selected()

    def _set_kind(self, kind: str) -> None:
        """切换语料类型（点击与程序切入共用，回写按钮选中态）。"""
        if kind == self._kind:
            return
        self._kind = kind
        self._kind_buttons[kind].setChecked(True)
        self._current = None
        self._units = sort_units(unit for unit in self._all_units if unit.kind == kind)
        self._list_pane.set_hero_options(hero for unit in self._units for hero in unit.heroes)
        self._render(None)
        self._update_overview()

    def _on_table_selected(self) -> None:
        row = self._table.currentRow()
        visible = self._list_pane.visible_units
        self._current = visible[row] if 0 <= row < len(visible) else None
        self._detail_pane.show_unit(self._current)
        self._detail_pane.clear_note()  # 备注属于刚离开的条目

    def _select_label(self, label: str) -> None:
        for row, unit in enumerate(self._list_pane.visible_units):
            if unit.label == label:
                self._table.selectRow(row)
                return

    # ---------------------------------------------------------------
    # 待判定导航
    # ---------------------------------------------------------------
    def _pending_label_after(self, row: int) -> str | None:
        """可见清单里 row 之后的下一条待判定（到尾回绕，不回到 row 自己）。"""
        visible = self._list_pane.visible_units
        rows = [index for index, unit in enumerate(visible) if unit.status == STATUS_PENDING]
        after = [index for index in rows if index > row] + [index for index in rows if index < row]
        return visible[after[0]].label if after else None

    def _goto_next_pending(self) -> bool:
        """「下一条待判定 ▸」：环形定位，找不到给出提示、不改变选择。"""
        label = self._pending_label_after(self._table.currentRow())
        if label is None:
            show_toast(self, "当前清单没有其他待判定条目")
            return False
        self._select_label(label)
        return True

    # ---------------------------------------------------------------
    # 判定
    # ---------------------------------------------------------------
    def _on_judge(self, verdict: str) -> None:
        unit = self._current
        if unit is None:
            return
        if verdict == VERDICT_INVALID and not self._confirm_invalid(unit):
            return
        # 判定后当前条目会离开待判定：先记下下一条，重载后定位过去
        next_label = self._pending_label_after(self._table.currentRow())
        try:
            changed = judge_validity(self._root, unit, verdict, self._detail_pane.note(),
                                     date.today().isoformat())
        except (OSError, ValueError) as error:
            logger.error("语料有效性判定写入失败 %s: %s", unit.label, error)
            QMessageBox.warning(self, "判定未写入", str(error))
            return
        # 只有检索版本戳真的变了（失效排除 / 翻案恢复）才需要重建向量索引
        self.index_outdated = self.index_outdated or changed > 0
        self._reload(next_label)
        show_toast(self, "当前清单没有其他待判定条目" if next_label is None
                   else f"已判定{_VERDICT_LABEL[verdict]}：{unit.label}")

    def _confirm_invalid(self, unit: ValidityUnit) -> bool:
        scope = "该武将的全部攻略块" if unit.kind == KIND_GUIDE else "该配对的全部块"
        answer = QMessageBox.question(
            self, "判定失效",
            f"将「{unit.label}」的 {len(unit.blocks)} 块语料（{scope}）标记为失效，"
            "并从 RAG 注入中排除？\n语料正文原地保留，可随时翻案。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    # ---------------------------------------------------------------
    # 总览
    # ---------------------------------------------------------------
    def _update_overview(self) -> None:
        pending = sum(1 for unit in self._all_units if unit.status == STATUS_PENDING)
        judged = sum(1 for unit in self._all_units if unit.reviewed_at)
        total = pending + judged
        # 待判定与判定记录都为空时显示满格，避免 0/0
        self._progress.setRange(0, total or 1)
        self._progress.setValue(judged if total else 1)
        set_tone(self._progress, TONE_SUCCESS if pending == 0 else TONE_NEUTRAL)
        self._overview_label.setText(overview_text(self._all_units))
        # 「下一条待判定」只服务当前可见清单：筛选后没有待判定就不显示
        self._next_button.setVisible(
            any(unit.status == STATUS_PENDING for unit in self._list_pane.visible_units))
