"""武将数据更新确认对话框（本地 vs 官网字段级差异）。"""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QAbstractItemView,
    QDialog,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
)
from src.ui.data_admin.baike_ignore_manager_dialog import BaikeIgnoreManagerDialog
from src.ui.data_admin.ignoreable_diff_list import IgnoreableDiffListMixin
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html
from src.ui.shared.style import TONE_WARNING
from src.ui.shared.widgets import DialogFooter, NoticeBanner, PageHeader

CHANGE_LABELS = {
    "增强": "增强",
    "削弱": "削弱",
    "调整": "调整",
    "新增": "新增",
}

# 确认候选的中文变更词 → 忽略名单的 diff 状态键
_CHANGE_TO_STATE = {"新增": "added"}


class HeroDiffDetailDialog(QDialog):
    """本地全文 vs 官网全文：Git 风格 diff（默认）+ 本地/官网原文。"""

    def __init__(self, title: str, local_text: str, official_text: str, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setMinimumSize(860, 560)
        layout = QVBoxLayout(self)
        layout.addWidget(PageHeader(
            title,
            "差异对比：`-` 删除（红） / `+` 新增（绿），修改内容为红删 + 绿增",
        ))

        self._tabs = QTabWidget()
        tabs = self._tabs
        self._diff_browser = QTextBrowser()
        self._diff_browser.setHtml(rows_to_html(build_diff_rows(local_text, official_text)))
        self._local_browser = QTextBrowser()
        self._local_browser.setPlainText(local_text or "（无本地内容）")
        self._official_browser = QTextBrowser()
        self._official_browser.setPlainText(official_text or "（无官网内容）")
        tabs.addTab(self._diff_browser, "差异对比")
        tabs.addTab(self._local_browser, "本地原文")
        tabs.addTab(self._official_browser, "官网原文")
        layout.addWidget(tabs, 1)

        footer = DialogFooter(accept_text="关闭", cancel_text="", show_cancel=False)
        footer.accepted.connect(self.accept)
        layout.addWidget(footer)


class HeroUpdateConfirmDialog(IgnoreableDiffListMixin, QDialog):
    """列出待更新武将，用户勾选要覆盖的；未勾选的保留本地内容，下次检查仍会提示。"""

    # 未注入 AnnouncementService（如独立复用对话框）时隐藏忽略入口
    ignore_ui_optional = True

    def __init__(
        self,
        candidates: list[dict],
        parent=None,
        ignore_service=None,
        official_ok: bool = True,
    ) -> None:
        """ignore_service：AnnouncementService（提供 ignore_hero/ignored_hero_count），None 时隐藏忽略入口。

        official_ok：本批候选是否基于成功的官网拉取；False 时顶部展示
        降级原因提示条（无差异摘要、忽略禁用、无 id 候选禁勾的统一解释）。
        """
        super().__init__(parent)
        self._candidates = list(candidates)
        self._ignore_service = ignore_service
        self._official_ok = official_ok
        self.selected_ids: list[int] = []
        self.selected_candidates: list[dict] = []
        self.setWindowTitle("更新武将数据确认")
        self.setMinimumSize(720, 520)
        self._build_ui()
        self._refresh_list()
        if self._list.count():
            self._list.setCurrentRow(0)

    # ---------------------------------------------------------------
    # UI 构建
    # ---------------------------------------------------------------

    def _build_ui(self) -> None:
        layout = QVBoxLayout(self)
        # 忽略指引只在入口存在且可用时给出：未注入忽略服务时入口隐藏，降级模式下禁用
        subtitle = "勾选要覆盖的武将；未勾选的保留本地内容，下次检查仍会提示。"
        if self._ignore_service is not None and self._official_ok:
            subtitle += "不再需要提示请使用「忽略此条差异」。"
        layout.addWidget(PageHeader("更新武将数据确认", subtitle))
        if not self._official_ok:
            layout.addWidget(NoticeBanner(
                "官网数据获取失败",
                "以下候选基于上次检查结果，差异摘要、全文对比与忽略功能暂不可用，建议稍后重试。",
                tone=TONE_WARNING,
            ))

        self._count_label = QLabel()
        layout.addWidget(self._count_label)

        actions = QHBoxLayout()
        select_all_button = QPushButton("全选")
        select_all_button.clicked.connect(self._select_all)
        actions.addWidget(select_all_button)
        clear_button = QPushButton("清空选择")
        clear_button.clicked.connect(self._clear_selection)
        actions.addWidget(clear_button)
        self._append_ignore_actions(actions)
        actions.addStretch()
        self._append_detail_button(actions)
        self._detail_button.setEnabled(False)  # 选中首个候选前没有可比对象
        layout.addLayout(actions)

        self._list = QListWidget()
        self._list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self._list.itemChanged.connect(self._on_item_changed)
        self._list.currentItemChanged.connect(self._on_selection_changed)
        self._list.itemDoubleClicked.connect(lambda _item: self._show_detail())
        layout.addWidget(self._list, 1)

        self._summary_browser = QTextBrowser()
        self._summary_browser.setMinimumHeight(120)
        layout.addWidget(self._summary_browser)

        tip = QLabel("提示：官网百科可能存在错别字、重复描述或疏漏，覆盖前请核对差异。")
        tip.setWordWrap(True)
        layout.addWidget(tip)

        footer = DialogFooter(accept_text="更新勾选武将", cancel_text="取消")
        footer.accepted.connect(self._accept_selection)
        footer.rejected.connect(self.reject)
        layout.addWidget(footer)

    # ---------------------------------------------------------------
    # 列表刷新
    # ---------------------------------------------------------------

    def _refresh_list(self) -> None:
        self._list.blockSignals(True)
        self._list.clear()
        for candidate in self._candidates:
            label = f"{candidate['name']}（{CHANGE_LABELS.get(candidate['change'], candidate['change'])}）"
            if not candidate.get("known"):
                label += "·未收录"
            label += f" — {candidate.get('source', '')}"
            item = QListWidgetItem(label)
            item.setData(Qt.ItemDataRole.UserRole, candidate)
            summary = candidate.get("summary") or []
            if candidate.get("hero_id") is None:
                # 无采集目标（官网不可用且本地未收录）：灰显禁勾，
                # 避免勾选后被静默跳过——所见即所得，不能采的选不了
                item.setFlags(
                    item.flags()
                    & ~Qt.ItemFlag.ItemIsUserCheckable
                    & ~Qt.ItemFlag.ItemIsEnabled
                )
                item.setToolTip("\n".join(["官网数据不可用，无法采集", *summary]))
                self._list.addItem(item)
                continue
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            # 与官网内容一致的候选默认不勾（无差异可覆盖，需要时可手动勾选）
            item.setCheckState(
                Qt.CheckState.Unchecked
                if summary == ["本地与官网内容一致"]
                else Qt.CheckState.Checked
            )
            if summary:
                item.setToolTip("\n".join(summary))
            self._list.addItem(item)
        self._list.blockSignals(False)
        self._update_count_label()

    def _selected_candidates(self) -> list[dict]:
        selected = []
        for index in range(self._list.count()):
            item = self._list.item(index)
            if item.checkState() == Qt.CheckState.Checked:
                selected.append(item.data(Qt.ItemDataRole.UserRole))
        return selected

    def _update_count_label(self) -> None:
        selected = len(self._selected_candidates())
        self._count_label.setText(
            f"共 {len(self._candidates)} 个待更新武将，已选择 {selected} 个"
        )

    def _select_all(self) -> None:
        self._list.blockSignals(True)
        for index in range(self._list.count()):
            item = self._list.item(index)
            # 禁勾项（无采集目标）不可程序性置选，否则会被计入已选但采不到
            if item.flags() & Qt.ItemFlag.ItemIsUserCheckable:
                item.setCheckState(Qt.CheckState.Checked)
        self._list.blockSignals(False)
        self._update_count_label()

    def _clear_selection(self) -> None:
        self._list.blockSignals(True)
        for index in range(self._list.count()):
            self._list.item(index).setCheckState(Qt.CheckState.Unchecked)
        self._list.blockSignals(False)
        self._update_count_label()

    # ---------------------------------------------------------------
    # 事件与确认
    # ---------------------------------------------------------------

    def _on_item_changed(self, _item: QListWidgetItem) -> None:
        self._update_count_label()

    def _on_selection_changed(self, current: QListWidgetItem | None, _previous=None) -> None:
        super()._on_selection_changed(current, _previous)
        # 没有官网全文（降级模式，或官网查无此武将）时全文对比只剩本地一侧，差异页
        # 会把本地内容整篇显示成「被删除」——禁用入口，避免被误读为官网删光了内容
        candidate = current.data(Qt.ItemDataRole.UserRole) if current is not None else None
        self._detail_button.setEnabled(bool(candidate and candidate.get("official_full")))

    # ---------------------------------------------------------------
    # 忽略/摘要钩子（骨架见 IgnoreableDiffListMixin）
    # ---------------------------------------------------------------

    def _update_ignore_button_state(self, candidate: dict | None) -> None:
        # 降级模式下不提供忽略（提示条已声明忽略功能暂不可用）；无官网哈希的候选
        # 忽略后无法匹配压制，同样不提供
        if self._ignore_service is not None:
            self._ignore_button.setEnabled(
                self._official_ok and bool(candidate and candidate.get("content_hash")))

    def _summary_text_for(self, candidate: dict) -> str:
        summary = candidate.get("summary") or []
        if summary:
            return "\n".join(summary)
        if not candidate.get("known") and candidate.get("change") == "新增":
            return "（官网数据暂不可用，请以官网公告为准）"
        if not candidate.get("official_full"):
            return "（官网数据暂不可用，无法比对差异）"
        return "（差异摘要暂不可用，可点击“查看全文对比”核对）"

    def _ignore_candidate(self, candidate: dict) -> None:
        hero_id = candidate.get("hero_id")
        entry_id = str(hero_id) if hero_id is not None else candidate["name"]
        self._ignore_service.ignore_hero(
            entry_id,
            candidate["name"],
            _CHANGE_TO_STATE.get(candidate["change"], "modified"),
            content_hash=candidate.get("content_hash", ""),
        )

    def _after_ignore_removed(self, candidate: dict) -> None:
        self._candidates = [
            item for item in self._candidates if item is not candidate
        ]
        self._update_count_label()
        self._refresh_ignore_label()

    def _exec_ignore_manager(self) -> None:
        BaikeIgnoreManagerDialog(self, announcement_service=self._ignore_service).exec()

    def _ignored_count(self) -> int:
        return self._ignore_service.ignored_hero_count()

    def _detail_dialog_class(self):
        return HeroDiffDetailDialog

    def _accept_selection(self) -> None:
        selected = self._selected_candidates()
        # 新增武将的 hero_id 为官网 id（候选构建时已补齐），与本地 id 同空间，
        # 统一走指定采集；无 id 候选已在列表层禁勾，不会出现在已选中
        self.selected_candidates = list(selected)
        self.selected_ids = [
            int(candidate["hero_id"])
            for candidate in selected
            if candidate.get("hero_id") is not None
        ]
        self.accept()