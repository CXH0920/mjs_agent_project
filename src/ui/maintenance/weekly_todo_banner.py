# -*- coding: utf-8 -*-
"""知识库维护·「本周待办」条（weekly_todo_banner.py）。

审计提示条升级为一条按处理次序排列的待办：六个步骤（数据源维护 → 重建语料 →
有效性判定 → 索引精化 → 元规则母本 → 同步向量索引）把五个工作台串起来。默认收成
一行——只说下一步做什么，数字与左栏角标同源（maintenance_todo_badges）；展开后是
一步一行的清单：步骤名、说明、动作各占一列对齐，条目多的步骤在说明列续行，
「先做前序」只在标题行提示一次。
步骤与数字的换算在 maintenance_todo_badges（纯函数），本模块只管排版与按钮；
展开态留在本控件内，刷新不折叠回去。
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from src.business.rag.audit_service import AuditIssue
from src.ui.maintenance.maintenance_todo_badges import (
    TodoStep,
    banner_order,
    step_mark,
    todo_headline,
)
from src.ui.shared.style import ROLE_GHOST, ROLE_SECONDARY, SPACE_MD, SPACE_SM, TONE_WARNING, set_tone, set_ui_role

# 条目动作按钮文案；其余有落点页签的类型统一用「去检查」。没有落点页签的类型
# （target_tab 为空）也在此登记：有没有动作按钮据此判定，动作见宿主 _jump_to_issue
ISSUE_BUTTON_TEXT = {
    "unclassified_hero": "去归类",
    "missing_settlement": "去补全",
    "curated_stale": "去复核",
    "curated_stale_possible": "去复核",
    "card_curated_stale": "去复核",
    "rule_doc_triage_backlog": "去分诊",
    "guide_validity_pending": "去判定",
    "combo_validity_pending": "去判定",
    "pending_refinement": "去精化",
    "hero_corpus_stale": "重建武将语料",
    "heroes_unsynced": "去更新武将数据",
    "timeline_missing": "查看说明",
}

# 说明列只留条目的第一分句（完整说明放悬停）：横幅占的是页面顶部的一整条，
# 展开后要在一屏里看得完
_CLAUSE_BREAK = re.compile(r"[：，；（(]")
# 步骤列固定宽度：六行的说明与动作对齐成列（容得下最长的「⑥ 同步向量索引」）
_STEP_COLUMN_WIDTH = 112
_OTHERS_TITLE = "提示"  # 不属于任何步骤的条目在步骤列上的名目


def issue_button_text(issue: AuditIssue) -> str:
    """条目在待办条里的动作按钮文案；空串表示只提示、没有可做的动作。"""
    if issue.kind in ISSUE_BUTTON_TEXT:
        return ISSUE_BUTTON_TEXT[issue.kind]
    return "去检查" if issue.target_tab else ""


def brief_text(message: str) -> str:
    """条目的短文案：第一分句；整句没有分隔符时原样显示。"""
    return _CLAUSE_BREAK.split(message, maxsplit=1)[0].strip() or message


@dataclass(frozen=True)
class _Action:
    text: str
    run: Callable[[], None]


class WeeklyTodoBanner(QFrame):
    """本周待办条：有未完成步骤或步骤之外的提示才出现。"""

    step_requested = Signal(object)    # TodoStep：某一步的下一步按钮
    issue_requested = Signal(object)   # AuditIssue：逐条明细的动作按钮

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("noticeBanner")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(SPACE_MD, SPACE_SM, SPACE_MD, SPACE_SM)
        layout.setSpacing(SPACE_MD)
        text_layout = QVBoxLayout()
        text_layout.setContentsMargins(0, 0, 0, 0)
        text_layout.setSpacing(SPACE_SM)
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        head.setSpacing(SPACE_MD)
        self.title_label = QLabel("本周待办")
        self.title_label.setObjectName("noticeBannerTitle")
        head.addWidget(self.title_label)
        self.hint_label = QLabel()  # 展开时：后面的步骤要先做前序，只在标题行说一次
        self.hint_label.setObjectName("metaText")
        head.addWidget(self.hint_label)
        head.addStretch(1)
        self.collapse_button = self._new_button("收起", self.toggle, lead=False)
        self.collapse_button.hide()
        head.addWidget(self.collapse_button)
        text_layout.addLayout(head)
        self._rows_host = QWidget()
        self._rows_layout = QVBoxLayout(self._rows_host)
        self._rows_layout.setContentsMargins(0, 0, 0, 0)
        self._rows_layout.setSpacing(4)
        text_layout.addWidget(self._rows_host)
        layout.addLayout(text_layout, 1)
        set_tone(self, TONE_WARNING)
        self.hide()
        self.rows: list[QWidget] = []
        self.expanded = False  # 展开/收起跨刷新保留（处理中不被折叠回去）
        self._steps: list[TodoStep] = []
        self._others: list[AuditIssue] = []

    def render(self, steps: list[TodoStep], others: list[AuditIssue]) -> None:
        """按最近一次刷新的六步现状重排；others 为不属于任何步骤的条目。"""
        self._steps, self._others = steps, others
        self._rebuild()

    def toggle(self) -> None:
        """展开 / 收起：只换呈现，不重算（数字与上一次刷新一致）。"""
        self.expanded = not self.expanded
        self._rebuild()

    def _rebuild(self) -> None:
        steps, others = self._steps, self._others
        todo = [step for step in steps if step.count]
        if not todo and not others:
            self.hide()
            return
        for row in self.rows:
            row.setParent(None)
            row.deleteLater()
        self.rows.clear()
        done = len(steps) - len(todo)
        self.title_label.setText("本周待办" + (f" · 已完成 {done}/{len(steps)}" if done else ""))
        self.collapse_button.setVisible(self.expanded)
        if self.expanded:
            self.hint_label.setText(
                f"按次序处理，先完成 {step_mark(todo[0].order)} {todo[0].title}" if len(todo) > 1 else "")
            for step in todo:
                issues = banner_order(list(step.issues))
                # 没有审计条目的步骤（重建语料 / 提案 / 同步索引）动作在步骤上；有条目的步骤
                # 第一条与步骤名同行，其余条目在说明列续行——步骤行不再复述一遍条目的内容
                if not issues:
                    self._add_step_row(step.order, step.title, step.summary, step.action_text,
                                       lambda _=False, s=step: self.step_requested.emit(s),
                                       lead=step is todo[0], first_of_step=True)
                for index, issue in enumerate(issues):
                    self._add_step_row(
                        step.order, step.title, brief_text(issue.message), issue_button_text(issue),
                        lambda _=False, i=issue: self.issue_requested.emit(i),
                        lead=step is todo[0], first_of_step=index == 0, tip=issue.message)
            for issue in banner_order(list(others)):
                self._add_step_row(
                    0, _OTHERS_TITLE, brief_text(issue.message), issue_button_text(issue),
                    lambda _=False, i=issue: self.issue_requested.emit(i),
                    lead=False, first_of_step=True, tip=issue.message)
        else:
            # 默认只留一行：只说下一步（它的按钮即下一步动作），其余按需展开
            self.hint_label.clear()
            actions = [_Action(todo[0].action_text,
                               lambda s=todo[0]: self.step_requested.emit(s))] if todo else []
            self._add_line(todo_headline(steps, others),
                           [*actions, _Action("展开全部", self.toggle)])
        self.show()

    def _new_button(self, text: str, run: Callable[[], None], *, lead: bool) -> QPushButton:
        """待办条的动作按钮：紧凑并等宽（在右侧对齐成列，见 weeklyTodoAction 样式）。
        只有「下一步」那一行带边框，其余是无边框的文字按钮——一列带边框的按钮叠在
        一起太挤，先后次序靠明暗区分即可。"""
        button = QPushButton(text)
        button.setObjectName("weeklyTodoAction")
        set_ui_role(button, ROLE_SECONDARY if lead else ROLE_GHOST)
        button.clicked.connect(lambda _=False: run())
        return button

    def _add_step_row(self, order: int, title: str, text: str, action: str, run: Callable[[], None], *,
                      lead: bool, first_of_step: bool, tip: str = "") -> None:
        """展开态的一行：步骤列 + 说明 + 右侧至多一个动作（order 为 0 表示步骤之外的提示）。

        同一步骤的续行步骤列留空，与上一行的说明对齐；每个步骤的第一行与上一步骤之间
        留一点间距，看得出步骤的分组。tip 为条目的完整说明（短文案放不下时悬停可看）。
        """
        row = QWidget()
        if first_of_step and self.rows:
            row.setContentsMargins(0, 4, 0, 0)
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_SM)
        name_text = ""
        if first_of_step:
            name_text = f"{step_mark(order)} {title}" if order else title
        name = QLabel(name_text)
        name.setObjectName("noticeBannerTitle")
        name.setFixedWidth(_STEP_COLUMN_WIDTH)
        layout.addWidget(name)
        label = QLabel(text)
        label.setWordWrap(True)
        if tip and tip != text:
            label.setToolTip(tip)
        layout.addWidget(label, 1)
        if action:
            layout.addWidget(self._new_button(action, run, lead=lead))
        self._rows_layout.addWidget(row)
        self.rows.append(row)

    def _add_line(self, text: str, actions: list[_Action]) -> None:
        """收起态的一行：说明文字 + 右侧若干按钮（下一步动作、「展开全部」）。"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(SPACE_SM)
        label = QLabel("· " + text)
        label.setObjectName("noticeBannerMessage")
        label.setWordWrap(True)
        layout.addWidget(label, 1)
        for action in actions:
            layout.addWidget(self._new_button(action.text, action.run, lead=action is actions[0]))
        self._rows_layout.addWidget(row)
        self.rows.append(row)
