# -*- coding: utf-8 -*-
"""语料有效性判定对话框：确认武将攻略 / 配队语料在官方调整后是否仍然有效。

左栏「武将攻略」「组合语料」与审计横幅的「去判定」共用入口，初始语料类型由入口
决定。UI 结构：顶部总览条（进度 + 语料类型切换）→ 左清单区（搜索 / 武将筛选 /
按武将或按条目 / 状态筛选）→ 右详情区（按武将看武将详情；按条目或从武将详情点进
单条看条目详情）→ 底部关闭。

清单默认按武将：待判定条目按被调整武将归并，一名武将一行，看完调整证据可把只由
该武将触发的条目一次判有效；没有待判定时落到按条目，逐条处理与翻看判定记录。
待判定是运行时推导（corpus_validity_service），不落盘：判「有效」把基线滚到判定
当日并退出待判定，判「失效」写 is_current=false 排除注入，两者都可翻案。写盘由
业务层完成，对话框只做确认、重载快照与定位下一条待判定。

AI 预判只是减负的建议：预判脚本由宿主执行（prejudge_requested 上报语料类型），
结论从本地缓存挂到武将行上（validity_prejudge_service），这里只负责显示与把
「预判不影响且没有点名条目」的武将收进「全部判有效」——它判的仍只是各武将可整将
的条目，且要点确认框；失效永远不会被自动判定。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date
from pathlib import Path

from PySide6.QtCore import Qt, Signal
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
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)
from src.business.rag.corpus_validity_service import (
    KIND_GUIDE,
    STATUS_PENDING,
    VERDICT_INVALID,
    VERDICT_VALID,
    HeroGroup,
    ValidityUnit,
    judge_units,
    judge_validity,
    load_validity,
    sort_units,
)
from src.business.rag.validity_prejudge_service import prejudged_groups
from src.ui.maintenance.validity_detail_pane import ValidityDetailPane
from src.ui.maintenance.validity_hero_pane import ValidityHeroPane
from src.ui.maintenance.validity_list_pane import ValidityListPane, ValidityRow
from src.ui.maintenance.validity_vocab import KIND_LABELS, MODE_HERO, MODE_UNIT, overview_text
from src.ui.shared.style import ROLE_GHOST, TONE_NEUTRAL, TONE_SUCCESS, set_tone, set_ui_role
from src.ui.shared.widgets import PageHeader, show_toast

logger = logging.getLogger("corpus_validity")

_VERDICT_LABEL = {VERDICT_VALID: "有效", VERDICT_INVALID: "失效"}
# 整将判定有效而用户没填备注时的默认备注：判定记录里看得出是整将判的
_WHOLE_NOTE = "整将判定有效"
# 跨武将批量判有效的备注：看得出这批依据的是 AI 预判
_BATCH_NOTE = "AI 预判不影响，批量判定有效"


class CorpusValidityDialog(QDialog):
    """语料有效性判定工作台对话框。"""

    prejudge_requested = Signal(str)  # 请求宿主执行 AI 预判脚本（当前语料类型）

    def __init__(self, root: Path, parent=None, *, kind: str = KIND_GUIDE):
        """kind（guide / combo）：入口决定的初始语料类型。"""
        super().__init__(parent)
        self._root = Path(root)
        self._kind = kind
        self._all_units: list[ValidityUnit] = []  # 两份语料的全部条目（总览用）
        self._units: list[ValidityUnit] = []  # 当前语料类型的条目（待判定在前）
        self._current: ValidityRow | None = None  # 清单选中行：按条目是条目，按武将是武将
        self._opened_unit: ValidityUnit | None = None  # 从武将详情点进单条时，条目详情里的那条
        self._mode_choice: str | None = None  # 用户点过的清单分组；None = 跟随默认落点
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
        # 详情区两页：按武将看武将详情；点进单条或按条目时看条目详情
        self._detail_stack = QStackedWidget()
        self._hero_pane = ValidityHeroPane()
        self._detail_stack.addWidget(self._hero_pane)
        self._detail_pane = ValidityDetailPane()
        self._detail_stack.addWidget(self._detail_pane)
        splitter.addWidget(self._detail_stack)
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        # 清单区 520px：名称列要容下配对名「四字武将 + 四字武将」
        splitter.setSizes([520, 700])
        layout.addWidget(splitter, 1)

        self._list_pane.table.currentCellChanged.connect(lambda *_: self._on_table_selected())
        self._list_pane.filter_changed.connect(self._refresh_table)
        self._list_pane.mode_changed.connect(self._on_mode_changed)
        self._hero_pane.unit_requested.connect(self._open_unit)
        self._hero_pane.judge_requested.connect(self._on_judge_group)
        self._hero_pane.judge_all_requested.connect(self._on_judge_all)
        self._hero_pane.prejudge_requested.connect(lambda: self.prejudge_requested.emit(self._kind))
        self._detail_pane.judge_requested.connect(self._on_judge)
        self._detail_pane.back_requested.connect(self._back_to_hero)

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

    @property
    def _rows(self) -> list[ValidityRow]:
        """清单行的来源：按条目 = 当前语料的全部条目；按武将 = 待判定条目按被调整武将归并，
        并带上仍有效的 AI 预判（validity_prejudge_service）。"""
        if self._list_pane.hero_mode:
            return prejudged_groups(self._root, self._units)
        return self._units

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

    def reload(self) -> None:
        """宿主入口（AI 预判结束等外部变化）：保持当前选中重读快照，预判结论随之挂到武将行上。"""
        self._reload(self._current.label if self._current else None)

    def _refresh_table(self) -> None:
        """筛选变化：按筛选重建清单并尽量保持当前条目选中。"""
        self._render(self._current.label if self._current else None)
        self._update_overview()

    def show_kind(self, kind: str) -> None:
        """宿主入口（页内工作区每次进入）：切到指定语料类型并重读快照——语料与时间轴
        可能在别处被改过。类型不变时保持当前选中与输入到一半的备注；切换类型则从新清单首行开始。"""
        same = kind == self._kind
        label = self._current.label if same and self._current else None
        note_edit = self._detail_stack.currentWidget().note_edit  # 武将详情与条目详情各有备注框
        note = note_edit.text()
        self._set_kind(kind)
        self._reload(label)
        if same and self._current is not None and self._current.label == label:
            note_edit.setText(note)

    def _render(self, selected_label: str | None) -> None:
        self._sync_mode()
        self._list_pane.render(
            [row for row in self._rows if self._list_pane.matches(row)], selected_label)
        # render 内 selectRow 在行号恰好未变时不发 currentCellChanged，这里兜底同步详情
        self._on_table_selected()
        # 「全部判有效」只看当前清单：筛出谁就判谁，按钮上的数字与确认框里的名字都从这里来
        batchable = [row.whole for row in self._list_pane.visible_rows
                     if isinstance(row, HeroGroup) and row.clean and row.whole]
        self._hero_pane.set_batch_scope(len(batchable), sum(len(whole) for whole in batchable))

    def _sync_mode(self) -> None:
        """清单分组的落点：用户点过就按点的；没点过时有待判定按武将、没有落到按条目。"""
        if self._mode_choice is not None:
            return
        wanted = MODE_HERO if any(unit.status == STATUS_PENDING for unit in self._units) else MODE_UNIT
        if (wanted == MODE_HERO) != self._list_pane.hero_mode:
            self._list_pane.set_mode(wanted)

    def _on_mode_changed(self, mode: str) -> None:
        self._mode_choice = mode
        self._render(None)
        self._update_overview()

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
        visible = self._list_pane.visible_rows
        self._current = visible[row] if 0 <= row < len(visible) else None
        self._show_row()

    def _show_row(self) -> None:
        """按清单选中行切详情区：按武将看武将详情，按条目看条目详情。备注属于刚离开的行。"""
        self._opened_unit = None
        self._detail_pane.set_returnable(False)
        if self._list_pane.hero_mode:
            self._hero_pane.show_group(self._current)
            self._hero_pane.clear_note()
            self._detail_stack.setCurrentWidget(self._hero_pane)
            return
        self._detail_pane.show_unit(self._current)
        self._detail_pane.clear_note()
        self._detail_stack.setCurrentWidget(self._detail_pane)

    def _open_unit(self, unit: ValidityUnit) -> None:
        """武将详情里点了某一条：进条目详情逐条判定（失效只能在这里判），可返回该武将。"""
        self._opened_unit = unit
        self._detail_pane.show_unit(unit)
        self._detail_pane.clear_note()
        self._detail_pane.set_returnable(True)
        self._detail_stack.setCurrentWidget(self._detail_pane)

    def _back_to_hero(self) -> None:
        self._opened_unit = None
        self._detail_pane.set_returnable(False)
        self._detail_stack.setCurrentWidget(self._hero_pane)

    def _select_label(self, label: str) -> None:
        for row, item in enumerate(self._list_pane.visible_rows):
            if item.label == label:
                self._table.selectRow(row)
                return

    # ---------------------------------------------------------------
    # 待判定导航
    # ---------------------------------------------------------------
    def _pending_label_after(self, row: int) -> str | None:
        """可见清单里 row 之后的下一条待判定（到尾回绕，不回到 row 自己）。"""
        visible = self._list_pane.visible_rows
        rows = [index for index, item in enumerate(visible) if item.status == STATUS_PENDING]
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
        unit = self._opened_unit if self._opened_unit is not None else self._current
        if not isinstance(unit, ValidityUnit):
            return
        if verdict == VERDICT_INVALID and not self._confirm_invalid(unit):
            return
        changed = self._write_judgment(unit.label, lambda: judge_validity(
            self._root, unit, verdict, self._detail_pane.note(), date.today().isoformat()))
        if changed is None:
            return
        self.index_outdated = self.index_outdated or changed > 0
        # 按武将时同一名武将名下可能还有待判定：留在该武将，否则到下一条
        owner = self._current.label if self._list_pane.hero_mode and self._current else None
        next_label, stayed = self._reload_after_judge(owner)
        if next_label is None and not stayed:
            show_toast(self, "当前清单没有其他待判定条目")
        else:
            show_toast(self, f"已判定{_VERDICT_LABEL[verdict]}：{unit.label}")

    def _on_judge_group(self, group: HeroGroup | None) -> None:
        """整将全部判定有效：只写只由该武将的调整触发的条目，需逐条确认的原样留着。"""
        whole = group.whole if group else ()
        if not whole or not self._confirm_group_valid(group):
            return
        changed = self._write_judgment(group.hero, lambda: judge_units(
            self._root, whole, VERDICT_VALID, self._hero_pane.note() or _WHOLE_NOTE,
            date.today().isoformat()))
        if changed is None:
            return
        self.index_outdated = self.index_outdated or changed > 0
        next_label, stayed = self._reload_after_judge(group.hero)
        toast = f"已整将判定有效：{group.hero}（{len(whole)} 条）"
        if next_label is None and not stayed:
            toast += "，当前清单没有其他待判定条目"
        show_toast(self, toast)

    def _on_judge_all(self) -> None:
        """「全部判有效」：当前清单里 AI 预判不影响、没有点名条目、正文也都看全的武将，各自可整将的条目一次判有效。"""
        heroes = [row for row in self._list_pane.visible_rows
                  if isinstance(row, HeroGroup) and row.clean and row.whole]
        if not heroes or not self._confirm_judge_all(heroes):
            return
        targets = [unit for group in heroes for unit in group.whole]
        changed = self._write_judgment(f"批量（{len(heroes)} 名武将）", lambda: judge_units(
            self._root, targets, VERDICT_VALID, _BATCH_NOTE, date.today().isoformat()))
        if changed is None:
            return
        self.index_outdated = self.index_outdated or changed > 0
        self._reload_after_judge(None)
        show_toast(self, f"已批量判定有效：{len(heroes)} 名武将、{len(targets)} 条")

    def _confirm_judge_all(self, heroes: list[HeroGroup]) -> bool:
        """一次写回多名武将、想撤销得逐条翻：确认框逐名列出，并写明依据只是 AI 预判。"""
        answer = QMessageBox.question(
            self, "全部判有效",
            f"把以下 {len(heroes)} 名武将名下可整将判定的 "
            f"{sum(len(group.whole) for group in heroes)} 条语料全部标记为有效？\n"
            f"{'、'.join(group.hero for group in heroes)}\n"
            "依据是 AI 预判「不影响」且没有点名条目——预判只是建议，请确认已看过证据。\n"
            "需逐条确认的条目、被点名的条目与长文只看了开头的武将不在其中；语料正文原地保留，可随时在「按条目」里翻案。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def _write_judgment(self, label: str, write: Callable[[], int]) -> int | None:
        """执行判定写盘；失败弹告警并返回 None（清单与选中都不变）。"""
        try:
            return write()
        except (OSError, ValueError) as error:
            logger.error("语料有效性判定写入失败 %s: %s", label, error)
            QMessageBox.warning(self, "判定未写入", str(error))
            return None

    def _reload_after_judge(self, prefer_label: str | None) -> tuple[str | None, bool]:
        """判定后重读快照并定位，返回 (下一条待判定的名称或 None, 是否仍停在 prefer_label)。

        先记下环形次序里当前行之后的下一条待判定——当前行判完会离开待判定，重载后
        按行号就找不到它了。按武将且该武将名下还有待判定就留在它那里，否则到下一条。
        不能只看名称还在不在清单里：全部判完时清单落回按条目，刚判过的武将作为判定
        记录仍在清单里，但它已经没有待判定了。
        """
        next_label = self._pending_label_after(self._table.currentRow())
        self._reload()
        rows = {row.label: row for row in self._list_pane.visible_rows}
        stayed = (prefer_label is not None and self._list_pane.hero_mode
                  and prefer_label in rows and rows[prefer_label].status == STATUS_PENDING)
        if stayed:
            self._select_label(prefer_label)
        elif next_label in rows:
            self._select_label(next_label)
        return next_label if next_label in rows else None, stayed

    def _confirm_invalid(self, unit: ValidityUnit) -> bool:
        scope = "该武将的全部攻略块" if unit.kind == KIND_GUIDE else "该配对的全部块"
        answer = QMessageBox.question(
            self, "判定失效",
            f"将「{unit.label}」的 {len(unit.blocks)} 块语料（{scope}）标记为失效，"
            "并从 RAG 注入中排除？\n语料正文原地保留，可随时翻案。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        return answer == QMessageBox.StandardButton.Yes

    def _confirm_group_valid(self, group: HeroGroup) -> bool:
        """一次写回多条、想撤销就得逐条翻：确认框先列清范围。"""
        labels = [unit.label for unit in group.whole]
        shown = "、".join(labels) if len(labels) <= 5 else f"{'、'.join(labels[:3])} 等 {len(labels)} 条"
        answer = QMessageBox.question(
            self, "整将判定有效",
            f"把「{group.hero}」名下只由该武将的调整触发的 {len(labels)} 条语料全部标记为有效？\n"
            f"{shown}\n另有其他武将调整的条目不在其中，需逐条确认。语料正文原地保留，可随时翻案。",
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
        has_pending = any(unit.status == STATUS_PENDING for unit in self._list_pane.visible_rows)
        self._next_button.setText("下一名待判定 ▸" if self._list_pane.hero_mode else "下一条待判定 ▸")
        self._next_button.setVisible(has_pending)
