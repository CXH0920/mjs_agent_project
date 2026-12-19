# -*- coding: utf-8 -*-
"""索引精化工作台·编辑区 pane（审计 G4 切片 4.3b）。

从 IndexRefinementDialog 拆出的构建与纯渲染：条目头（徽章）、原文卡片与
4 个字段状态卡片收敛到本 pane；`field_edited` 汇聚全部编辑器 textChanged
由对话框连接到 `_on_field_edited`。字段状态判定（empty/llm/saved/manual
与 session 基线比较）与保存编排留在对话框，经 property 读写 pane 控件。
时效复核的依据（顶部原因横幅 + 左栏前后文本差异，show_review）与
「确认仍有效」按钮也在此构建，何时显示由对话框判定。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPlainTextEdit,
    QPushButton,
    QSplitter,
    QVBoxLayout,
    QWidget,
)
from src.business.rag.refinement_service import HERO_FIELDS
from src.ui.maintenance.refinement_vocab import (
    FIELD_HINTS,
    FIELD_LABELS,
    FIELD_STATE_LABELS,
    NOT_APPLICABLE_HINT,
)
from src.ui.shared.rich_diff import build_diff_rows, rows_to_html
from src.ui.shared.style import (
    ROLE_GHOST,
    ROLE_PRIMARY,
    ROLE_SECONDARY,
    TONE_INFO,
    TONE_NEUTRAL,
    TONE_SUCCESS,
    TONE_WARNING,
    set_style_property,
    set_ui_role,
)
from src.ui.shared.widgets import NoticeBanner, StatusBadge

# 复核依据横幅标题，按命中级别：公告点名该技能 / 公告未注明技能（整将存疑）/ 官网同步
_REVIEW_TITLES = {"skill": "官方调整过此技能", "hero": "该武将近期有调整（存疑）", "card": "官网更新过此卡"}


def _review_reason(hit: dict) -> str:
    """复核原因文案：调整日期与类型（多次逐次列出）、公告标题、当前精化日期。

    卡牌命中只有官网同步日期；武将级命中公告未注明技能，提示对照原文判断。
    """
    if hit["level"] == "card":
        return f"官网手牌库于 {hit['changed_at']} 同步更新 · 当前精化写于 {hit['curated_at']}"
    changes = hit.get("changes") or []
    when = "、".join(f"{c['date']}「{c['change_type']}」" for c in changes) or hit["changed_at"]
    title = next((c["title"] for c in reversed(changes) if c.get("title")), "")
    reason = f"{when} · 当前精化写于 {hit['curated_at']}"
    if title:
        reason += f" · 公告《{title}》"
    if hit["level"] == "hero":
        reason += "。公告未注明技能，请对照原文逐项判断"
    return reason


class RefinementEditorPane(QFrame):
    """「工作区」pane：条目头 + 原文常驻左栏 + 字段编辑右栏 + 条目操作行。

    QFrame + objectName 对齐全局样式表 `QFrame#indexRefineWorkPane` 规则
    （白底/边框/圆角），与拆分前 _build_editor_pane 的容器形态一致。
    """

    field_edited = Signal()

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("indexRefineWorkPane")
        self._field_editors: dict[str, QPlainTextEdit] = {}
        self._field_cards: dict[str, QWidget] = {}
        self._field_badges: dict[str, StatusBadge] = {}
        self._confirm_primary = False  # 「确认仍有效」当前是否为主按钮（见 set_confirm_primary）
        self._build_ui()

    # ---------------------------------------------------------------
    # UI 构建（原对话框 _build_editor_pane / _build_source_pane /
    # _build_fields_pane / _build_field_card 主体）
    # ---------------------------------------------------------------
    def _build_ui(self) -> None:
        pane_layout = QVBoxLayout(self)
        pane_layout.setContentsMargins(12, 12, 12, 12)
        pane_layout.setSpacing(8)

        head = QHBoxLayout()
        head.setSpacing(8)
        self.editor_title = QLabel("未选择条目")
        self.editor_title.setObjectName("indexRefineItemTitle")
        head.addWidget(self.editor_title)
        self.kind_badge = StatusBadge("", TONE_INFO)
        head.addWidget(self.kind_badge)
        self.method_badge = StatusBadge("", TONE_SUCCESS)
        self.method_badge.setVisible(False)
        head.addWidget(self.method_badge)
        self.missing_badge = StatusBadge("", TONE_WARNING)
        self.missing_badge.setVisible(False)
        head.addWidget(self.missing_badge)
        head.addStretch(1)
        self.block_id_label = QLabel()
        self.block_id_label.setObjectName("indexRefineItemMeta")
        head.addWidget(self.block_id_label)
        pane_layout.addLayout(head)

        # 复核原因横幅：仅当前块待复核时显示（见 show_review），平时不占空间
        self.review_banner = NoticeBanner("", "", TONE_WARNING, self)
        self.review_banner.hide()
        pane_layout.addWidget(self.review_banner)

        # 原文常驻左栏（不可折叠），字段编辑在右栏：编辑任何字段时原文始终可见
        splitter = QSplitter(Qt.Orientation.Horizontal)
        splitter.setChildrenCollapsible(False)
        splitter.addWidget(self._build_source_pane())
        splitter.addWidget(self._build_fields_pane())
        splitter.setStretchFactor(0, 0)
        splitter.setStretchFactor(1, 1)
        splitter.setSizes([300, 400])
        pane_layout.addWidget(splitter, 1)

        # 条目操作行：对「当前条目」的单条操作，横跨左右分栏底部。最右位置留给当前块的
        # 下一步：平时是「保存当前」，待复核块无需改动时是「确认仍有效」（主次随之互换，
        # 见 set_confirm_primary），编辑完手指自然落在下一步上
        item_actions = QHBoxLayout()
        item_actions.setSpacing(8)
        self.suggest_one_button = QPushButton("LLM 建议（当前）")
        set_ui_role(self.suggest_one_button, ROLE_SECONDARY)
        item_actions.addWidget(self.suggest_one_button)
        item_actions.addStretch(1)
        self.skip_button = QPushButton("跳过当前")
        set_ui_role(self.skip_button, ROLE_SECONDARY)
        item_actions.addWidget(self.skip_button)
        # 取消精化有二次确认兜底，按文字按钮呈现：实心危险色会盖过同行的保存/确认
        self.clear_button = QPushButton("取消精化")
        set_ui_role(self.clear_button, ROLE_GHOST)
        item_actions.addWidget(self.clear_button)
        self.save_button = QPushButton("保存当前")
        set_ui_role(self.save_button, ROLE_PRIMARY)
        item_actions.addWidget(self.save_button)
        # 「确认仍有效」：待复核块的精化内容无需改动时，只刷新精化日期（显隐由对话框判定）
        self.confirm_valid_button = QPushButton("确认仍有效")
        set_ui_role(self.confirm_valid_button, ROLE_SECONDARY)
        self.confirm_valid_button.setToolTip("官方调整不影响索引字段时点这里：内容不变，只把精化日期记为今天")
        self.confirm_valid_button.setVisible(False)
        item_actions.addWidget(self.confirm_valid_button)
        pane_layout.addLayout(item_actions)

    def _build_source_pane(self) -> QWidget:
        """左栏：技能前后文本差异（仅待复核块显示）+ 原文卡片（只读、占满高度）。

        差异放左栏而非顶部横条：复核要对照的正是右栏字段，横条会把字段编辑框
        压矮到裁掉第三行；左栏与原文同属只读参考，挤占的只是原文的滚动空间。
        """
        column = QWidget()
        column_layout = QVBoxLayout(column)
        column_layout.setContentsMargins(0, 0, 0, 0)
        column_layout.setSpacing(8)
        self.review_diff = QLabel()
        self.review_diff.setObjectName("indexRefineReviewDiff")
        # 富文本标签而非 QTextBrowser：高度随折行后的内容自适应（QTextBrowser 的
        # sizeHint 不随内容变，短文本下会留出大片空白）
        self.review_diff.setWordWrap(True)
        self.review_diff.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.review_diff.hide()
        column_layout.addWidget(self.review_diff)

        card = QFrame()
        card.setObjectName("indexRefineSourceCard")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(6)
        source_title = QLabel("原文")
        source_title.setObjectName("indexRefineFieldName")
        card_layout.addWidget(source_title)
        self.source_view = QPlainTextEdit()
        self.source_view.setObjectName("indexRefineSource")
        self.source_view.setReadOnly(True)
        self.source_view.setPlaceholderText("选中条目后显示原文……")
        card_layout.addWidget(self.source_view, 1)
        column_layout.addWidget(card, 1)
        return column

    def _build_fields_pane(self) -> QWidget:
        """字段编辑区：4 个状态卡片纵向均分（全字段集，卡牌块不适用字段动态置灰）。"""
        pane = QWidget()
        pane_layout = QVBoxLayout(pane)
        pane_layout.setContentsMargins(0, 0, 0, 0)
        from src.ui.shared.style import SPACE_MD

        pane_layout.setSpacing(SPACE_MD)
        for field in HERO_FIELDS:
            pane_layout.addWidget(self._build_field_card(field), 1)
        return pane

    def _build_field_card(self, field: str) -> QFrame:
        """单个索引字段卡片：字段名 + 状态徽标 + 编辑器（提示词为 placeholder）。"""
        card = QFrame()
        card.setObjectName("indexRefineFieldCard")
        set_style_property(card, "fieldState", "empty")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(12, 8, 12, 8)
        card_layout.setSpacing(6)

        head = QHBoxLayout()
        head.setSpacing(8)
        name_label = QLabel(FIELD_LABELS[field])
        name_label.setObjectName("indexRefineFieldName")
        head.addWidget(name_label)
        badge = StatusBadge(FIELD_STATE_LABELS["empty"], TONE_NEUTRAL)
        head.addWidget(badge)
        head.addStretch(1)
        card_layout.addLayout(head)

        editor = QPlainTextEdit()
        editor.setObjectName("indexRefineFieldEditor")
        editor.setPlaceholderText(FIELD_HINTS[field])
        editor.setMaximumBlockCount(30)
        editor.textChanged.connect(self.field_edited.emit)
        card_layout.addWidget(editor)

        self._field_editors[field] = editor
        self._field_cards[field] = card
        self._field_badges[field] = badge
        return card

    # ---------------------------------------------------------------
    # 纯渲染
    # ---------------------------------------------------------------
    def apply_field_availability(self, block_fields: tuple[str, ...]) -> None:
        """卡牌块没有 target/special_rules 字段：对应编辑器置灰并提示（保存时也不收集）。"""
        for field in HERO_FIELDS:
            applicable = field in block_fields
            editor = self._field_editors[field]
            editor.setEnabled(applicable)
            editor.setPlaceholderText(FIELD_HINTS[field] if applicable else NOT_APPLICABLE_HINT)

    def set_confirm_primary(self, on: bool) -> None:
        """「确认仍有效」出现即当前块的下一步：与「保存当前」互换主次，主按钮始终只有一个。

        调用方每次按键后都会重跑按钮态，角色没变时直接返回，不重刷样式。
        """
        if on == self._confirm_primary:
            return
        self._confirm_primary = on
        set_ui_role(self.confirm_valid_button, ROLE_PRIMARY if on else ROLE_SECONDARY)
        set_ui_role(self.save_button, ROLE_SECONDARY if on else ROLE_PRIMARY)

    def show_review(self, hit: dict | None) -> None:
        """渲染当前块的复核依据；hit 为 None（无需复核）时横幅与差异一并隐藏。

        证据按命中携带的内容降级：有「修改前/后」文本出字符级差异（多次调整取最早的
        「修改前」到最晚的「修改后」，呈现累计变化）；只有文字说明（A 类快照）出说明行；
        武将级/卡牌命中无技能明细，仅原因横幅。
        """
        if hit is None:
            self.review_banner.hide()
            self.review_diff.hide()
            return
        changes = hit.get("changes") or []
        self.review_banner.title_label.setText(_REVIEW_TITLES.get(hit["level"], "精化待复核"))
        self.review_banner.set_message(_review_reason(hit))
        befores = [c["before"] for c in changes if c.get("before")]
        afters = [c["after"] for c in changes if c.get("after")]
        notes = [f"{c['date']}「{c['change_type']}」：{c['note']}" for c in changes if c.get("note")]
        if befores and afters:
            self.review_diff.setTextFormat(Qt.TextFormat.RichText)
            self.review_diff.setText(rows_to_html(build_diff_rows(befores[0], afters[-1])))
        else:
            self.review_diff.setTextFormat(Qt.TextFormat.PlainText)
            self.review_diff.setText("\n".join(notes))
        self.review_diff.setVisible(bool(befores and afters or notes))
        self.review_banner.show()

    # 控件只读出口（对话框 property 桥接与测试锚点共用）
    @property
    def field_editors(self) -> dict[str, QPlainTextEdit]:
        return self._field_editors

    @property
    def field_cards(self) -> dict[str, QWidget]:
        return self._field_cards

    @property
    def field_badges(self) -> dict[str, StatusBadge]:
        return self._field_badges
