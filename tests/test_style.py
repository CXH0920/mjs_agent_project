"""GLOBAL_STYLE 页签 QSS 等价守护。

资料库二级页签（librarySectionTabs）与页面内分区页签（sectionTabs）的
4 条 QSS 规则在 GLOBAL_STYLE 内逐字符重复（仅 objectName 不同，视觉一致
是有意设计）。style.py 改动频繁——本文件锁死：

- 两个 objectName 的规则集逐字符一致（只改一处会导致等价性断裂）
- 下划线选中态的关键属性在位（padding/选中底色/下划线）
- 可勾选 ghost 按钮的选中态、各角色按钮的禁用态在位且排在状态规则之后
- 分区页签的禁用态在位（随所在面板禁用时置灰）

除实心角色按钮的禁用态另有一条离屏渲染用例外，不做像素级断言：样式只挂在
临时容器上，不动共享 QApplication 的样式表。
"""

from __future__ import annotations

import re

from src.ui.shared.style import (
    BORDER_STRONG,
    GLOBAL_STYLE,
    MUTED_TEXT,
    PRIMARY,
    PRIMARY_SOFT,
    ROLE_DANGER,
    ROLE_PRIMARY,
    ROLE_SECONDARY,
    set_ui_role,
)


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


def test_section_tabs_grey_out_when_disabled() -> None:
    """页签随所在面板禁用时置灰（维护任务期间的武将分类面板）：同面板的按钮已置灰、
    页签看着仍可点就对不上。选中页签保留下划线以示所在页，但文字、下划线色与加粗一并让位。"""
    for name in ("librarySectionTabs", "sectionTabs"):
        base = GLOBAL_STYLE.index(f"QTabWidget#{name} QTabBar::tab:disabled {{")
        selected = GLOBAL_STYLE.index(f"QTabWidget#{name} QTabBar::tab:selected:disabled {{")
        assert f"color: {BORDER_STRONG};" in GLOBAL_STYLE[base:selected]
        block = GLOBAL_STYLE[selected:GLOBAL_STYLE.index("}", selected)]
        assert f"color: {BORDER_STRONG};" in block
        assert f"border-bottom-color: {BORDER_STRONG};" in block
        assert "font-weight: normal" in block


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


def _role_rules(qss: str, role: str) -> list[tuple[str, str]]:
    """某个 uiRole 的 QPushButton 一侧的全部规则：(选择器, 声明块)，按出现顺序。"""
    pattern = re.compile(
        r'QPushButton\[uiRole="' + re.escape(role) + r'"\]([^{]*)\{(.*?)\}', re.DOTALL)
    return [(selector.strip(), block) for selector, block in pattern.findall(qss)]


def _declared(block: str, prop: str) -> str:
    # 按行首匹配：`color:` 是 `background-color:` 的子串，不能直接搜
    match = re.search(r"(?m)^\s*" + re.escape(prop) + r":\s*([^;]+);", block)
    assert match, f"声明块缺 {prop}: {block}"
    return match.group(1)


def test_role_buttons_have_disabled_state() -> None:
    """四个角色的按钮都有禁用态规则，排在各自的状态规则之后，且配色与可用态不同。

    基础规则的 :disabled 写在角色规则之前、优先级更低，带 uiRole 的按钮置灰后仍按
    角色配色渲染，与可用态无从区分（维护页任务期间整页禁用却看着都能点）。
    """
    for role in ("primary", "secondary", "ghost", "danger"):
        rules = _role_rules(GLOBAL_STYLE, role)
        base = next(block for selector, block in rules if ":" not in selector)
        disabled = [index for index, (selector, _block) in enumerate(rules)
                    if selector.endswith(":disabled")]
        assert len(disabled) == 1, f"{role} 应恰有一条禁用态规则"
        position = disabled[0]
        stateful = [index for index, (selector, _block) in enumerate(rules)
                    if ":hover" in selector or ":pressed" in selector or ":checked" in selector]
        assert all(index < position for index in stateful), f"{role} 的禁用态规则须排在状态规则之后"
        block = rules[position][1]
        assert _declared(block, "color") != _declared(base, "color")
        if role != "ghost":  # 文字按钮禁用只淡化文字，保持透明底与无边框
            assert _declared(block, "background-color") != _declared(base, "background-color")


def test_disabled_solid_role_buttons_render_differently() -> None:
    """实心角色按钮置灰后的渲染必须与可用态不同。

    文字按钮（ghost）禁用只改文字颜色，无字体的无头环境下渲染不出差异，由规则用例守护。
    """
    from PySide6.QtWidgets import QApplication, QHBoxLayout, QPushButton, QWidget

    app = QApplication.instance() or QApplication([])
    holder = QWidget()
    holder.setStyleSheet(GLOBAL_STYLE)
    layout = QHBoxLayout(holder)
    for role in (ROLE_PRIMARY, ROLE_SECONDARY, ROLE_DANGER):
        button = QPushButton("保存当前")
        set_ui_role(button, role)
        layout.addWidget(button)
    holder.show()
    app.processEvents()
    try:
        for button in holder.findChildren(QPushButton):
            enabled = button.grab().toImage()
            button.setEnabled(False)
            app.processEvents()
            assert enabled != button.grab().toImage(), button.property("uiRole")
    finally:
        holder.close()


def test_nav_item_name_is_greyed_when_disabled() -> None:
    """左栏行名的禁用配色须排在选中行配色之后（优先级相同、后写的生效）。"""
    selected = GLOBAL_STYLE.index(
        'QFrame#maintenanceNavItem[selected="true"] QLabel#maintenanceItemName')
    disabled = GLOBAL_STYLE.index("QFrame#maintenanceNavItem QLabel#maintenanceItemName:disabled")
    assert selected < disabled
    block = GLOBAL_STYLE[disabled:GLOBAL_STYLE.index("}", disabled)]
    assert f"color: {MUTED_TEXT};" in block
    assert "font-weight: normal" in block
