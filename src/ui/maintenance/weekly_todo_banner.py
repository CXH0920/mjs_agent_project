# -*- coding: utf-8 -*-
"""知识库维护·「本周待办」条（weekly_todo_banner.py）。

审计提示条升级为一条按处理次序排列的待办：六个步骤（数据源维护 → 重建语料 →
有效性判定 → 索引精化 → 元规则母本 → 同步向量索引）把五个工作台串起来。默认收成
一行——只说下一步做什么，数字与左栏角标同源（maintenance_todo_badges）；展开后逐步
列出，每步下面保留原有逐条明细与动作，后面步骤在前序未完成时提示先做前序。
步骤与数字的换算在 maintenance_todo_badges（纯函数），本模块只管排版与按钮；
展开态留在本控件内，刷新不折叠回去。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget
from src.business.rag.audit_service import AuditIssue
from src.ui.maintenance.maintenance_todo_badges import (
    TodoStep,
    banner_order,
    blocked_by,
    todo_headline,
)
from src.ui.shared.style import ROLE_SECONDARY, SPACE_MD, SPACE_SM, TONE_WARNING, set_tone, set_ui_role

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


def issue_button_text(issue: AuditIssue) -> str:
    """条目在待办条里的动作按钮文案；空串表示只提示、没有可做的动作。"""
    if issue.kind in ISSUE_BUTTON_TEXT:
        return ISSUE_BUTTON_TEXT[issue.kind]
    return "去检查" if issue.target_tab else ""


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
        text_layout.setSpacing(2)
        self.title_label = QLabel("本周待办")
        self.title_label.setObjectName("noticeBannerTitle")
        text_layout.addWidget(self.title_label)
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
        if self.expanded:
            for step in todo:
                text = f"{step.order} {step.title}：{step.summary}"
                blocked = blocked_by(steps, step.order)
                if blocked:
                    text += f"（建议先完成第 {blocked} 步）"
                self._add_row(text, [_Action(step.action_text,
                                             lambda s=step: self.step_requested.emit(s))], heading=True)
                for issue in banner_order(list(step.issues)):
                    self._add_issue_row(issue)
            for issue in banner_order(list(others)):
                self._add_issue_row(issue)
            self._add_row("", [_Action("收起", self.toggle)])
        else:
            # 默认只留一行：只说下一步（它的按钮即下一步动作），其余按需展开
            actions = [_Action(todo[0].action_text,
                               lambda s=todo[0]: self.step_requested.emit(s))] if todo else []
            self._add_row(todo_headline(steps, others),
                          [*actions, _Action("展开全部", self.toggle)])
        self.show()

    def _add_issue_row(self, issue: AuditIssue) -> None:
        text = issue_button_text(issue)
        self._add_row(issue.message,
                      [_Action(text, lambda i=issue: self.issue_requested.emit(i))] if text else [])

    def _add_row(self, text: str, actions: list[_Action], *, heading: bool = False) -> None:
        """一行 = 说明文字 + 右侧若干按钮；无文字的行（「收起」）不出空的项目符号。"""
        row = QWidget()
        layout = QHBoxLayout(row)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        if text:
            label = QLabel(text if heading else "· " + text)
            # 步骤行用标题样式（加粗）做小标题，明细行用消息样式，零新增 QSS
            label.setObjectName("noticeBannerTitle" if heading else "noticeBannerMessage")
            label.setWordWrap(True)
            layout.addWidget(label, 1)
        else:
            layout.addStretch(1)
        for action in actions:
            button = QPushButton(action.text)
            set_ui_role(button, ROLE_SECONDARY)
            button.clicked.connect(lambda _=False, run=action.run: run())
            layout.addWidget(button)
        self._rows_layout.addWidget(row)
        self.rows.append(row)
