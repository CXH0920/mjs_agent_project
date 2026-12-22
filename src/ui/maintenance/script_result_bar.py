# -*- coding: utf-8 -*-
"""脚本结果条（script_result_bar.py）。

脚本类动作结束后留在发起处的一条结论：语气 + 一句话 + 至多一个下一步按钮，
保留到下一次操作。复用 NoticeBanner 外观；下一步以意图键发出，由宿主执行
（页签不感知脚本与索引，同元规则页签的意图信号约定）。
"""

from __future__ import annotations

from PySide6.QtCore import Signal
from PySide6.QtWidgets import QPushButton
from src.ui.shared.style import TONE_INFO
from src.ui.shared.widgets import NoticeBanner


class ScriptResultBar(NoticeBanner):
    """页内结果条：show_result(None) 隐藏。"""

    action_requested = Signal(str)  # 下一步意图键

    def __init__(self, parent=None) -> None:
        super().__init__("", "", TONE_INFO, parent)
        self._action_key = ""
        self._action_button = QPushButton("")
        self._action_button.clicked.connect(
            lambda: self.action_requested.emit(self._action_key))
        self.add_action(self._action_button)
        self._action_button.hide()
        self.hide()

    @property
    def action_key(self) -> str:
        """当前「下一步」的意图键，没有下一步为空串；宿主据此分辨结果条是哪一类。"""
        return self._action_key

    def show_result(self, result: tuple | None) -> None:
        """result: (语气, 结论, 说明, (按钮文案, 意图键) 或 None)；None 表示本次不出结果条。"""
        if not result:
            self.hide()
            return
        tone, title, message, action = result
        self.set_tone(tone)
        self.title_label.setText(title)
        self.set_message(message)
        self._action_key = action[1] if action else ""
        self._action_button.setText(action[0] if action else "")
        self._action_button.setVisible(bool(action))
        self.show()
