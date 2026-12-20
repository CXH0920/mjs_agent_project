"""应用主框架导航与兼容入口的离屏回归测试。"""

from __future__ import annotations

import os
import time

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QMenu
from src.business.recognition.peak_select_watcher import BOARD_EXIT_TICKS
from src.data.guide_manager import GuideManager
from src.data.hero_manager import HeroManager
from src.data.models import Hero
from src.data.synergy_manager import SynergyManager
from src.ui.app.main_window import MainWindow
from src.ui.app.poll_coordinator import PollOutcome, PollResult, PollTaskResult
from src.ui.app.shell_widgets import NavigationRail


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _hero_manager() -> HeroManager:
    manager = HeroManager()
    manager._items = {1: Hero(id=1, name="测试武将", faction="魏")}
    return manager


def _leaf_actions(menu: QMenu) -> list:
    actions = []
    for action in menu.actions():
        submenu = action.menu()
        if submenu is not None:
            actions.extend(_leaf_actions(submenu))
        elif not action.isSeparator():
            actions.append(action)
    return actions


@pytest.fixture(scope="module")
def shared_window():
    app = _app()
    window = MainWindow(_hero_manager(), SynergyManager(), GuideManager())
    window.show()
    app.processEvents()
    yield window
    window.close()
    app.processEvents()


def test_close_cancels_fetch_services(qapp, monkeypatch) -> None:
    """回归（VUL-B2-002）：窗口关闭必须委托组合根中止抓取子进程。

    QProcess 随父对象析构不会杀子进程树：browser 模式下 Playwright 的
    Edge/node 会孤儿化并锁住 data/edge_profile，下次浏览器模式启动报 locked。

    自建独立窗口而非复用 shared_window：close() 会让 module 级 fixture 的
    窗口失效，后续依赖它的用例（导航宽度等）会静默失真。必须先 show()，
    否则 close() 不会触发 closeEvent，用例会空过。
    """
    window = MainWindow(_hero_manager(), SynergyManager(), GuideManager())
    window.show()
    qapp.processEvents()
    called: list[int] = []
    monkeypatch.setattr(
        window._services, "shutdown_fetch_services",
        lambda *a, **kw: called.append(1), raising=False,
    )

    window.close()
    qapp.processEvents()

    assert called == [1]
    window.deleteLater()


def test_close_waits_while_maintenance_page_objects(qapp, monkeypatch) -> None:
    """知识库维护页不同意关闭（任务进行中 / 未保存的精化修改，用户选择留在窗口）时窗口不关、
    退出收尾不做；同意后照常关闭。自建独立窗口（理由同上一条用例）。"""
    window = MainWindow(_hero_manager(), SynergyManager(), GuideManager())
    window.show()
    qapp.processEvents()
    allowed = [False, True]
    monkeypatch.setattr(window._rag_maintenance, "confirm_close", lambda: allowed.pop(0))
    shutdowns: list[int] = []
    monkeypatch.setattr(window._poll_coordinator, "shutdown", lambda: shutdowns.append(1))

    assert window.close() is False

    assert window.isVisible() and shutdowns == []
    assert window.close() is True
    assert not window.isVisible() and shutdowns == [1]
    window.deleteLater()


def test_shutdown_fetch_services_waits_then_gives_up(qapp) -> None:
    """退出等待：进程一直不结束时必须按超时返回，不得阻塞退出。

    只有"发终止请求后短暂等待"才既能让 Playwright 树退出，又不会让窗口
    关不掉；超时后仅告警，不无限等待。
    """
    from src.ui.app.app_services import AppServices

    services = AppServices.__new__(AppServices)  # 免构造依赖，只测该方法
    cancelled: list[str] = []

    class _Stuck:
        def __init__(self, name): self._name = name
        @property
        def is_busy(self): return True  # 永不结束
        def cancel(self): cancelled.append(self._name)

    services.hero_fetch = _Stuck("hero")
    services.guide_fetch = _Stuck("guide")
    services.synergy_fetch = _Stuck("synergy")

    started = time.monotonic()
    services.shutdown_fetch_services(timeout_ms=100)
    elapsed = time.monotonic() - started

    assert cancelled == ["hero", "guide", "synergy"]
    assert elapsed < 1.0  # 100ms 超时后立即返回，未无限等待


def test_rag_banner_hero_update_request_opens_announcement_dialog(window, monkeypatch) -> None:
    """知识库维护横幅「去更新武将数据」经组合根桥接到公告更新对话框（面板自身无该入口）。"""
    opened: list[int] = []
    monkeypatch.setattr(
        window._announcement_coordinator, "open_announcement_dialog", lambda: opened.append(1))

    window._rag_maintenance.hero_update_requested.emit()

    assert opened == [1]


def test_maintenance_task_chip_follows_panel_and_click_returns(window) -> None:
    """知识库长任务状态经组合根桥接到状态栏胶囊（平时隐藏）；点击胶囊回维护页。"""
    chip = window._status_chips.maintenance_label
    assert chip.isHidden()

    window._rag_maintenance.task_state_changed.emit("running", "知识库：重建向量索引 · 2:05")
    assert not chip.isHidden() and chip.text() == "知识库：重建向量索引 · 2:05"
    # 失败保留为红，直到下次任务或用户点击
    window._rag_maintenance.task_state_changed.emit("failed", "知识库：重建向量索引失败")
    assert chip.text() == "知识库：重建向量索引失败" and "a12622" in chip.styleSheet()

    window._tabs.setCurrentIndex(0)
    chip.mousePressEvent(None)
    assert window._tabs.currentWidget() is window._rag_maintenance
    assert chip.isHidden()  # 失败提示点过即收起（执行历史里仍可回看）

    window._rag_maintenance.task_state_changed.emit("running", "知识库：重建向量索引 · 2:05")
    window._rag_maintenance.task_state_changed.emit("idle", "")
    assert chip.isHidden()


@pytest.fixture
def window(shared_window):
    shared_window._user_nav_collapsed = None
    shared_window.resize(1100, 760)
    shared_window._sync_navigation_width(1100)
    shared_window._tabs.setCurrentIndex(0)
    shared_window._library_tabs.setCurrentIndex(0)
    shared_window._poll_coordinator._selection_page_active = False
    shared_window._poll_coordinator._match_guide_page_active = False
    shared_window._poll_coordinator._match_guide_activated_at = None
    _app().processEvents()
    return shared_window


def test_shell_starts_in_library_with_hidden_workspace_tabs(window) -> None:
    assert window._tabs.currentWidget() is window._library
    assert window._tabs.tabBar().isHidden()
    assert window._navigation.current_index() == 0


def test_navigation_switches_pages_and_programmatic_change_syncs_context(window) -> None:
    window._navigation.navigation_button(1).click()

    assert window._tabs.currentWidget() is window._recommendation
    assert window._navigation.current_index() == 1
    assert not hasattr(window._recommendation, "_page_title_label")

    window._navigation.navigation_button(2).click()

    assert window._tabs.currentWidget() is window._peak_select
    assert window._navigation.current_index() == 2
    assert not hasattr(window._peak_select, "_page_title_label")

    window._tabs.setCurrentWidget(window._match_guide)

    assert window._navigation.current_index() == 3
    assert not hasattr(window._match_guide, "_page_title_label")


def test_ocr_auto_switch_syncs_navigation_and_context(window, monkeypatch) -> None:
    monkeypatch.setitem(window._ocr_service._config, "mumu_ocr_auto_switch_tab", True)
    monkeypatch.setattr(window._ocr_service, "set_task_cooldown", lambda *_args: None)
    monkeypatch.setattr(window._ocr_service, "clear_task_cooldown", lambda *_args: None)
    monkeypatch.setattr(window._ocr_service, "activate_task", lambda *_args: None)

    window._poll_coordinator._route_result(PollResult(
        1,
        PollOutcome.MATCHED,
        task_results={
            "hero_selection": PollTaskResult(PollOutcome.MATCHED),
        },
    ))

    assert window._tabs.currentWidget() is window._recommendation
    assert window._navigation.current_index() == 1


def test_peak_board_exited_activates_match_guide(window, monkeypatch) -> None:
    """巅峰赛自动退出：复位跳转标志并衔接激活对局攻略轮询。"""
    activated: list[str] = []
    monkeypatch.setattr(window._ocr_service, "activate_task", activated.append)
    window._ocr_service._poll_state = "running"
    window._poll_coordinator._match_guide_page_active = True

    window._peak_select.board_exited.emit()

    assert window._poll_coordinator._match_guide_page_active is False
    assert activated == ["match_guide"]
    assert window._poll_coordinator._match_guide_activated_at is not None


def test_peak_board_exit_chain_hands_off_to_coordinator(window) -> None:
    """牌面退出全链路：watcher 退出分支只发信号，match_guide 激活唯一来自 PollCoordinator 衔接。"""
    window._ocr_service._poll_state = "running"
    window._ocr_service.get_task_state("match_guide").active = False

    watcher = window._peak_select._watcher
    session = watcher._session_guard.current()
    for _ in range(BOARD_EXIT_TICKS):  # 达缺席阈值 → 退出
        watcher._handle_board_absent(session)

    assert window._ocr_service.get_task_state("match_guide").active is True
    assert window._poll_coordinator._match_guide_activated_at is not None


def test_peak_board_exited_skips_activation_when_polling_stopped(window, monkeypatch) -> None:
    """轮询未启用时巅峰赛退出只复位标志，不写入轮询任务状态。"""
    activated: list[str] = []
    monkeypatch.setattr(window._ocr_service, "activate_task", activated.append)
    window._ocr_service._poll_state = "stopped"

    window._peak_select.board_exited.emit()

    assert activated == []
    assert window._poll_coordinator._match_guide_page_active is False
    assert window._poll_coordinator._match_guide_activated_at is None


def test_match_guide_deactivates_after_idle_timeout(window, monkeypatch) -> None:
    """match_guide 激活超时仍无命中即自动失活，停止非对局页面的空转轮询。"""
    deactivated: list[str] = []
    monkeypatch.setattr(window._ocr_service, "deactivate_task", deactivated.append)
    window._poll_coordinator._match_guide_activated_at = time.monotonic() - 91

    window._poll_coordinator._route_result(PollResult(
        1,
        PollOutcome.HEALTHY_NO_MATCH,
        task_results={
            "match_guide": PollTaskResult(PollOutcome.HEALTHY_NO_MATCH),
        },
    ))

    assert deactivated == ["match_guide"]
    assert window._poll_coordinator._match_guide_activated_at is None


def test_match_guide_stays_active_within_idle_timeout(window, monkeypatch) -> None:
    """激活后未超时的无命中（如进局加载动画）不失活。"""
    deactivated: list[str] = []
    monkeypatch.setattr(window._ocr_service, "deactivate_task", deactivated.append)
    window._poll_coordinator._match_guide_activated_at = time.monotonic() - 10

    window._poll_coordinator._route_result(PollResult(
        1,
        PollOutcome.HEALTHY_NO_MATCH,
        task_results={
            "match_guide": PollTaskResult(PollOutcome.HEALTHY_NO_MATCH),
        },
    ))

    assert deactivated == []
    assert window._poll_coordinator._match_guide_activated_at is not None


def test_navigation_keeps_page_instances_and_library_section_state(window) -> None:
    original_pages = tuple(window._tabs.widget(index) for index in range(window._tabs.count()))
    window._library_tabs.setCurrentIndex(1)

    window._navigation.navigation_button(1).click()
    window._navigation.navigation_button(0).click()

    assert tuple(window._tabs.widget(index) for index in range(window._tabs.count())) == original_pages
    assert window._library_tabs.currentIndex() == 1
    assert window._library_tabs.currentWidget() is window._card_management


@pytest.mark.parametrize(
    ("width", "collapsed", "expected_navigation_width"),
    [
        (960, True, NavigationRail.COLLAPSED_WIDTH),
        (1100, False, NavigationRail.EXPANDED_WIDTH),
        (1440, False, NavigationRail.EXPANDED_WIDTH),
    ],
)
def test_navigation_uses_expected_width_for_window_size(
    window,
    width: int,
    collapsed: bool,
    expected_navigation_width: int,
) -> None:
    window.resize(width, 760)
    _app().processEvents()

    assert window._navigation.is_collapsed() is collapsed
    assert window._navigation.width() == expected_navigation_width
    assert window._navigation.collapse_button.isEnabled() is not collapsed
    if collapsed:
        assert window._navigation.collapse_button.accessibleName() == "展开导航"
        assert "窗口宽度不足" in window._navigation.collapse_button.accessibleDescription()


def test_wide_navigation_restores_user_collapsed_preference(window) -> None:
    window.resize(1100, 760)
    window._navigation.collapse_button.click()

    assert window._navigation.is_collapsed()
    assert window._user_nav_collapsed is True

    window.resize(960, 640)
    window.resize(1440, 900)
    _app().processEvents()

    assert window._navigation.is_collapsed()
    assert window._navigation.width() == NavigationRail.COLLAPSED_WIDTH
    assert window._navigation.collapse_button.isEnabled()


def test_collapse_button_does_not_change_workspace_page(window) -> None:
    window._navigation.navigation_button(1).click()
    current_widget = window._tabs.currentWidget()

    window._navigation.collapse_button.click()

    assert window._tabs.currentWidget() is current_widget
    assert window._tabs.currentWidget() is window._recommendation


def test_shell_exposes_all_compatible_actions_and_shortcuts(window) -> None:
    expected_keys = {
        "exit",
        "api_settings",
        "emulator_settings",
        "faction_colors",
        "whitelist_config",
        "data_management",
        "backup_restore",
        "reload",
        "official_import",
        "combos_import",
        "fetch_all",
        "fetch_incremental",
        "fetch_specific",
        "guide_all",
        "guide_incremental",
        "guide_specific",
        "synergy_single",
        "synergy_pair",
        "synergy_refresh",
        "synergy_combos",
        "announcement_check",
        "announcement_log",
        "card_sync_check",
        "baike_ignore_manager",
        "onboarding",
        "about",
    }

    assert set(window._actions) == expected_keys
    assert len(window._actions) == 26
    assert window._actions["reload"].shortcut().toString() == "F5"
    assert window._actions["exit"].shortcut().toString() == "Ctrl+Q"


def test_menubar_mounts_all_actions(window) -> None:
    """壳式入口移除后，菜单栏是唯一常驻入口，应挂载全部 26 个 QAction。"""
    all_action_ids = {id(action) for action in window._actions.values()}
    menubar_actions = []
    for menu_action in window.menuBar().actions():
        menu = menu_action.menu()
        if menu is not None:
            menubar_actions.extend(_leaf_actions(menu))

    assert len(menubar_actions) == 26
    assert {id(action) for action in menubar_actions} == all_action_ids


def test_menubar_top_level_titles(window) -> None:
    """菜单栏顶层结构锁定：文件/配置/数据/帮助。"""
    titles = [action.text() for action in window.menuBar().actions()]
    assert titles == ["文件", "配置", "数据", "帮助"]


def test_poll_route_signals_feed_panels(window, monkeypatch) -> None:
    """轮询路由的三条界面出口接线全链路锁定：信号 → 窗口处理器 → 真面板灌入。"""
    loaded: list[list[dict]] = []
    monkeypatch.setattr(
        window._recommendation, "load_from_ocr",
        lambda results: loaded.append(results),
    )
    updates: list[tuple[int, object]] = []
    monkeypatch.setattr(
        window._match_guide, "update_block",
        lambda index, data: updates.append((index, data)),
    )

    window._poll_coordinator.hero_selection_matched.emit([{"name": "曹操"}])
    task_result = PollTaskResult(PollOutcome.MATCHED)
    window._poll_coordinator.match_guide_matched.emit(task_result)
    window._poll_coordinator.page_switch_requested.emit("match_guide")

    assert loaded == [[{"name": "曹操"}]]
    assert updates == [(0, task_result)]
    assert window._tabs.currentWidget() is window._match_guide
