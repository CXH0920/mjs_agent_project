# -*- coding: utf-8 -*-
"""页内结果条（src/ui/maintenance/script_result_bar.py）测试。"""

from __future__ import annotations

from PySide6.QtWidgets import QApplication
from src.ui.maintenance.script_result_bar import ScriptResultBar
from src.ui.shared.style import TONE_DANGER, TONE_WARNING


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_hidden_until_a_result_arrives_and_action_emits_intent_key() -> None:
    _app()
    bar = ScriptResultBar()
    keys: list[str] = []
    bar.action_requested.connect(keys.append)
    assert bar.isHidden() and bar.action_key == ""

    bar.show_result((TONE_DANGER, "合入后校验未过", "请人工核对母本。", ("查看日志", "view_log")))

    assert not bar.isHidden()
    assert bar.title_label.text() == "合入后校验未过"
    assert bar.message_label.text() == "请人工核对母本。" and not bar.message_label.isHidden()
    assert bar.property("tone") == TONE_DANGER
    assert not bar._action_button.isHidden() and bar._action_button.text() == "查看日志"
    assert bar.action_key == "view_log"  # 宿主按意图键分辨结果条是哪一类（见面板 refresh）
    bar._action_button.click()
    assert keys == ["view_log"]
    bar.close()


def test_result_without_action_hides_button_and_none_hides_bar() -> None:
    _app()
    bar = ScriptResultBar()
    bar.show_result((TONE_WARNING, "分诊已取消", "下次从头开始。", None))
    assert bar._action_button.isHidden() and not bar.isHidden() and bar.action_key == ""
    # 下一条结果没有说明文字时，说明行随之收起（不留上一条的旧文案）
    bar.show_result((TONE_WARNING, "只有结论", "", None))
    assert bar.message_label.isHidden()
    bar.show_result(None)
    assert bar.isHidden()
