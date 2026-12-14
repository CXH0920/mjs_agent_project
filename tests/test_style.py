"""GLOBAL_STYLE 页签 QSS 等价守护。

资料库二级页签（librarySectionTabs）与页面内分区页签（sectionTabs）的
4 条 QSS 规则在 GLOBAL_STYLE 内逐字符重复（仅 objectName 不同，视觉一致
是有意设计）。style.py 无渲染测试且改动频繁——本文件锁死：

- 两个 objectName 的规则集逐字符一致（只改一处会导致等价性断裂）
- 下划线选中态的关键属性在位（padding/选中底色/下划线）
"""

from __future__ import annotations

import re

from src.ui.shared.style import GLOBAL_STYLE, PRIMARY, PRIMARY_SOFT


def _extract_tab_rules(qss: str, object_name: str) -> str:
    """抽出该 objectName 的 4 条页签规则，selector 归一化后拼接返回。"""
    pattern = (
        r"QTabWidget#" + object_name
        + r"(?:::pane| QTabBar::tab(?::hover:!selected|:selected)?) \{.*?\}"
    )
    blocks = re.findall(pattern, qss, re.DOTALL)
    assert len(blocks) == 4, f"{object_name} 应有完整 4 条页签规则，实际 {len(blocks)}"
    return "\n".join(blocks).replace(f"#{object_name}", "#TABS")


def test_section_tabs_rules_are_identical() -> None:
    assert _extract_tab_rules(GLOBAL_STYLE, "librarySectionTabs") == _extract_tab_rules(
        GLOBAL_STYLE, "sectionTabs"
    )


def test_section_tabs_underline_selected_properties() -> None:
    rules = _extract_tab_rules(GLOBAL_STYLE, "sectionTabs")
    assert "padding: 7px 14px" in rules
    assert f"background-color: {PRIMARY_SOFT};" in rules
    assert f"border-bottom: 2px solid {PRIMARY};" in rules


def test_ghost_button_has_visible_checked_state() -> None:
    """可勾选的 ghost 按钮（索引精化的范围/类型切换）必须有选中态规则。

    只有基础规则时勾选前后渲染完全一致，看不出当前所在范围。规则须排在 :hover
    之后：两者优先级相同、后写的生效，否则悬停选中项会被盖回未选中外观。
    """
    ghost = GLOBAL_STYLE[GLOBAL_STYLE.index('QPushButton[uiRole="ghost"]'):
                         GLOBAL_STYLE.index('QPushButton[uiRole="danger"]')]
    checked_at = ghost.index(":checked")
    assert ghost.index(":hover") < checked_at
    checked = ghost[checked_at:ghost.index("}", checked_at)]
    assert f"background-color: {PRIMARY_SOFT};" in checked
    assert f"color: {PRIMARY};" in checked
