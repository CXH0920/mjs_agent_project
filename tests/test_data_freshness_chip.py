# -*- coding: utf-8 -*-
"""数据新鲜度芯片（src/ui/app/data_freshness_chip.py）offscreen UI 测试。

fake 服务仿 test_auto_check._FakeService 的 Signal 假对象模式；compute 用
monkeypatch 替身隔离真实数据盘；QMenu 只测 _build_menu 结构（exec 为模态）。
"""

from __future__ import annotations

import logging
import types

from PySide6.QtCore import QEvent, QObject, Qt, Signal
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from src.business.freshness import (
    GREEN,
    RED,
    SUGGEST_INCREMENTAL,
    SUGGEST_SPECIFIC,
    YELLOW,
    FreshnessItem,
    FreshnessReport,
)
from src.ui.app import data_freshness_chip
from src.ui.app.data_freshness_chip import DataFreshnessChip


class _HeroFetchFake(QObject):
    fetch_completed = Signal(bool)

    def __init__(self):
        super().__init__()
        self.busy = False

    @property
    def is_busy(self) -> bool:
        return self.busy


class _DetailFetchFake(QObject):
    fetch_completed = Signal(bool, str)
    is_busy = False


class _WorkflowFake(QObject):
    guides_changed = Signal()
    synergies_changed = Signal()


class _AnnouncementFake(QObject):
    check_finished = Signal(object)


class _Fakes:
    def __init__(self):
        self.hero = _HeroFetchFake()
        self.guide = _DetailFetchFake()
        self.synergy = _DetailFetchFake()
        self.workflow = _WorkflowFake()
        self.announcement = _AnnouncementFake()


def _report(
    state: str = GREEN,
    headline: str = "数据：2天前",
    suggested: tuple[str, ...] = (),
    warning: str | None = None,
) -> FreshnessReport:
    items = (
        FreshnessItem("heroes", GREEN, "2天前", "武将：最新 2026-10-08（2天前）", 2),
        FreshnessItem("guides", GREEN, "2天前", "攻略：已对齐武将数据", 2),
        FreshnessItem("synergies", GREEN, "2天前", "相性：已对齐武将最新数据", 2),
        FreshnessItem("rankings", GREEN, "榜单5天前", "榜单：最旧 2v2胜率排行.csv（5天前）", 5),
    )
    return FreshnessReport(items, state, headline, warning, suggested)


def _make_chip(monkeypatch, tmp_path, report: FreshnessReport | None, counts: dict):
    """构造接好 fake 服务的芯片；compute 替身返回 report 并计数。"""
    monkeypatch.setattr(
        data_freshness_chip, "compute_freshness_report",
        lambda: (counts.__setitem__("n", counts["n"] + 1), report or _report())[1],
    )
    monkeypatch.setattr(data_freshness_chip, "watch_dir", lambda: tmp_path)
    fakes = _Fakes()
    chip = DataFreshnessChip(
        hero_fetch_service=fakes.hero,
        guide_fetch_service=fakes.guide,
        synergy_fetch_service=fakes.synergy,
        ai_workflow=fakes.workflow,
        announcement_service=fakes.announcement,
    )
    return chip, fakes


def _menu_texts(menu) -> list[str]:
    return [action.text() for action in menu.actions()]


# ============================================================
# 渲染
# ============================================================


def test_initial_render_green(qapp, monkeypatch, tmp_path) -> None:
    counts = {"n": 0}
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), counts)
    assert counts["n"] == 1
    assert chip.text() == "数据：2天前"
    assert "#176b36" in chip.styleSheet()
    assert "#e4f5e8" in chip.styleSheet()
    assert "border-radius: 8px" in chip.styleSheet()


def test_render_red_uses_red_palette(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(RED, "数据：落后2次官方更新"), {"n": 0})
    assert "#a12622" in chip.styleSheet()
    assert "#fde8e8" in chip.styleSheet()


# ============================================================
# 菜单结构
# ============================================================


def test_menu_has_three_sections(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    texts = _menu_texts(chip._build_menu(chip._report))
    assert "内容年龄" in texts
    assert "数据源周期" in texts
    assert "武将：最新 2026-10-08（2天前）" in texts
    assert "榜单：最旧 2v2胜率排行.csv（5天前）" in texts
    for row in data_freshness_chip.SOURCE_CYCLE_ROWS:
        assert row in texts


def test_menu_shows_timeline_warning_row(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(
        monkeypatch, tmp_path,
        _report(warning="时间轴超过14天未更新，武将新鲜度按纯年龄估算"), {"n": 0},
    )
    texts = _menu_texts(chip._build_menu(chip._report))
    assert "⚠ 时间轴超过14天未更新，武将新鲜度按纯年龄估算" in texts


def test_menu_suggestion_action_incremental(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(
        monkeypatch, tmp_path, _report(suggested=(SUGGEST_INCREMENTAL,)), {"n": 0},
    )
    menu = chip._build_menu(chip._report)
    texts = _menu_texts(menu)
    assert "建议操作" in texts
    action = next(a for a in menu.actions() if a.text() == "增量获取武将数据（拉取新增武将）")
    assert action.isEnabled()


def test_menu_shows_both_actions_for_mixed_batch(qapp, monkeypatch, tmp_path) -> None:
    """混合批次（缺失新武将 + 过期旧武将）：增量与指定两个动作并给。"""
    chip, _ = _make_chip(
        monkeypatch, tmp_path,
        _report(suggested=(SUGGEST_INCREMENTAL, SUGGEST_SPECIFIC)), {"n": 0},
    )
    menu = chip._build_menu(chip._report)
    texts = _menu_texts(menu)
    assert "增量获取武将数据（拉取新增武将）" in texts
    action = next(a for a in menu.actions()
                  if a.text() == "指定获取武将数据（替换模式，刷新过期武将）…")
    assert action.isEnabled()


def test_menu_advice_rows_for_stale_non_hero_items(qapp, monkeypatch, tmp_path) -> None:
    items = (
        FreshnessItem("heroes", GREEN, "2天前", "武将：最新 2026-10-08（2天前）", 2),
        FreshnessItem("guides", YELLOW, "攻略落后1天", "攻略：落后武将数据1天", 1),
        FreshnessItem("synergies", GREEN, "2天前", "相性：已对齐", 2),
        FreshnessItem("rankings", RED, "榜单21天前", "榜单：最旧 x.csv（21天前）", 21),
    )
    report = FreshnessReport(items, RED, "数据：榜单21天前", None, ())
    chip, _ = _make_chip(monkeypatch, tmp_path, report, {"n": 0})
    texts = _menu_texts(chip._build_menu(chip._report))
    assert "攻略落后或未生成：建议在资料库重新生成攻略" in texts
    assert "榜单过期或缺失：建议通过「官方数据导入」更新最新榜单" in texts
    assert "相性落后或未生成：建议在资料库重新生成相性" not in texts


def test_menu_omits_suggestion_section_when_clean(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    assert "建议操作" not in _menu_texts(chip._build_menu(chip._report))


# ============================================================
# 建议动作与忙碌守卫
# ============================================================


def test_busy_guard_toasts_and_blocks_signal(qapp, monkeypatch, tmp_path) -> None:
    toasts: list[tuple] = []
    monkeypatch.setattr(
        data_freshness_chip, "show_toast",
        lambda parent, message, tone=None, duration=None: toasts.append((message, tone)),
    )
    chip, fakes = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    emitted: list[str] = []
    chip.fetch_incremental_requested.connect(lambda: emitted.append("inc"))
    chip.fetch_specific_requested.connect(lambda: emitted.append("spec"))

    fakes.hero.busy = True
    chip._request_incremental()
    chip._request_specific()
    assert emitted == []
    assert toasts == [("任务进行中", data_freshness_chip.TONE_WARNING)] * 2

    fakes.hero.busy = False
    chip._request_incremental()
    chip._request_specific()
    assert emitted == ["inc", "spec"]
    assert len(toasts) == 2


# ============================================================
# 信号驱动刷新
# ============================================================


def test_service_signals_trigger_refresh(qapp, monkeypatch, tmp_path) -> None:
    counts = {"n": 0}
    chip, fakes = _make_chip(monkeypatch, tmp_path, _report(), counts)
    assert counts["n"] == 1
    fakes.hero.fetch_completed.emit(True)
    fakes.guide.fetch_completed.emit(True, "done")
    fakes.synergy.fetch_completed.emit(False, "err")
    fakes.workflow.guides_changed.emit()
    fakes.workflow.synergies_changed.emit()
    fakes.announcement.check_finished.emit(object())
    assert counts["n"] == 7


# ============================================================
# 目录监听（mtime 快照过滤 + 去抖）
# ============================================================


def test_watched_file_change_refreshes_after_debounce(qapp, monkeypatch, tmp_path) -> None:
    # 断言锚在芯片自身 _report 换新而非模块级计数替身：qWait 泵事件期间，
    # 泄漏的历史芯片实例会经同一替身虚增全局计数（CI gw1 实证 3==2），与本
    # 芯片无关；去抖降到 100ms，给 CI 慢事件投递留足触发裕量。
    monkeypatch.setattr(data_freshness_chip, "_WATCH_DEBOUNCE_MS", 100)
    chip, _ = _make_chip(monkeypatch, tmp_path, None, {"n": 0})
    report_before = chip._report
    (tmp_path / "heroes.json").write_text("[]", encoding="utf-8")
    QTest.qWait(900)
    assert chip._report is not report_before


def test_unrelated_file_change_does_not_refresh(qapp, monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(data_freshness_chip, "_WATCH_DEBOUNCE_MS", 100)
    chip, _ = _make_chip(monkeypatch, tmp_path, None, {"n": 0})
    report_before = chip._report
    (tmp_path / "cards.json").write_text("[]", encoding="utf-8")
    QTest.qWait(900)
    assert chip._report is report_before


# ============================================================
# 键盘与鼠标入口
# ============================================================


def test_mouse_and_key_open_menu(qapp, monkeypatch, tmp_path) -> None:
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    opened: list[int] = []
    monkeypatch.setattr(chip, "_open_menu", lambda: opened.append(1))
    mouse_event = types.SimpleNamespace(accept=lambda: None)
    chip.mousePressEvent(mouse_event)
    event = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Space, Qt.KeyboardModifier.NoModifier,
    )
    chip.keyPressEvent(event)
    event_down = QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Down, Qt.KeyboardModifier.NoModifier,
    )
    chip.keyPressEvent(event_down)
    assert opened == [1, 1, 1]


# ---------------------------------------------------------------
# P0-2 语料欠账 section（_add_corpus_section）
# ---------------------------------------------------------------


def _stale_summary(stale: list[str]) -> object:
    from src.business.rag.corpus_freshness import CorpusStaleSummary

    return CorpusStaleSummary(
        stale_tasks=stale, index_status="最新", corpus_built_at="11-02 08:00")


def _full_build_chip(monkeypatch, tmp_path, stale: list[str]):
    """挂到带 _rag_maintenance 属性的顶层窗口上的芯片（完整版形态）。"""
    from PySide6.QtWidgets import QWidget

    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    window = QWidget()
    window._rag_maintenance = object()  # 完整版主窗口标记
    chip.setParent(window)
    monkeypatch.setattr(data_freshness_chip, "stale_summary", lambda: _stale_summary(stale))
    return chip, window  # 调用方须持有 window：父窗口被 GC 会级联销毁子芯片


def test_menu_corpus_section_lists_stale_tasks(qapp, monkeypatch, tmp_path) -> None:
    """有待重建任务且主窗口有维护页：出现可点行，点击发 rag_maintenance_requested。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, ["武将语料", "卡牌语料"])
    menu = chip._build_menu(chip._report)
    action = next(
        (a for a in menu.actions() if "语料 2 项待重建" in a.text()), None)
    assert action is not None and action.isEnabled()
    assert "武将语料" in action.text() and "卡牌语料" in action.text()
    emitted: list[bool] = []
    chip.rag_maintenance_requested.connect(lambda: emitted.append(True))
    action.trigger()
    assert emitted == [True]


def test_menu_corpus_section_hidden_when_fresh(qapp, monkeypatch, tmp_path) -> None:
    """语料全最新：不出现语料 section。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, [])
    menu = chip._build_menu(chip._report)
    assert not any("语料" in a.text() and "待重建" in a.text() for a in menu.actions())


def test_menu_corpus_section_hidden_in_lite_build(qapp, monkeypatch, tmp_path) -> None:
    """精简版（window 无 _rag_maintenance）：即便有欠账也不显示（无操作出口）。"""
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})  # 无父窗口 → 自身为 window
    monkeypatch.setattr(data_freshness_chip, "stale_summary", lambda: _stale_summary(["武将语料"]))
    menu = chip._build_menu(chip._report)
    assert not any("待重建" in a.text() for a in menu.actions())


# ---------------------------------------------------------------
# 监测项开关（_add_monitor_section / _toggle_item）
# ---------------------------------------------------------------


def _patch_items(monkeypatch, disabled: frozenset) -> list[dict]:
    """patch 禁用集合现读与写回记录器（写回同步更新集合，模拟真实 env）；返回 save 记录。"""
    state = {"disabled": frozenset(disabled)}
    monkeypatch.setattr(
        data_freshness_chip, "load_disabled_items", lambda: state["disabled"])
    saved: list[dict] = []

    def _save(_path, data):
        saved.append(data)
        value = data["DATA_FRESHNESS_DISABLED_ITEMS"]
        state["disabled"] = frozenset(v for v in value.split(",") if v)

    monkeypatch.setattr(data_freshness_chip, "save_env_file", _save)
    return saved


def _capture_toasts(monkeypatch) -> list[str]:
    toasts: list[str] = []
    monkeypatch.setattr(
        data_freshness_chip, "show_toast",
        lambda parent, message, tone=None, duration=None: toasts.append(message))
    return toasts


def _switch_texts(menu) -> list[str]:
    """菜单中全部 checkable 开关行的文案（按显示序）。"""
    return [action.text() for action in menu.actions() if action.isCheckable()]


def test_toggle_writes_env_and_refreshes(qapp, monkeypatch, tmp_path) -> None:
    """toggle 成功：写回新集合（sorted 逗号串）+ 胶囊刷新。"""
    counts = {"n": 0}
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), counts)
    saved = _patch_items(monkeypatch, frozenset())
    chip._toggle_item("guides")
    assert saved == [{"DATA_FRESHNESS_DISABLED_ITEMS": "guides"}]
    assert counts["n"] == 2  # 初次渲染 1 次 + toggle 后 _refresh 1 次

    chip._toggle_item("guides")  # 再点勾回 → 写空串（= 全选，幂等）
    assert saved[-1] == {"DATA_FRESHNESS_DISABLED_ITEMS": ""}


def test_toggle_last_enabled_item_is_blocked(qapp, monkeypatch, tmp_path) -> None:
    """最后一项守卫（完整版）：可见项仅剩一项启用时勾不掉 + toast，env 不动。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, [])
    saved = _patch_items(
        monkeypatch, frozenset({"guides", "synergies", "rankings", "corpus"}))
    toasts = _capture_toasts(monkeypatch)
    chip._toggle_item("heroes")
    assert saved == []
    assert toasts == ["至少保留一项监测"]


def test_toggle_last_enabled_item_blocked_in_lite(qapp, monkeypatch, tmp_path) -> None:
    """最后一项守卫（精简版）：可见仅 武将+榜单 两项，禁到剩 1 时同样阻止。"""
    monkeypatch.setattr(data_freshness_chip, "is_full_build", lambda: False)
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    saved = _patch_items(monkeypatch, frozenset({"rankings"}))
    toasts = _capture_toasts(monkeypatch)
    chip._toggle_item("heroes")
    assert saved == []
    assert toasts == ["至少保留一项监测"]


def test_toggle_cannot_disable_last_judgeable_item_while_corpus_enabled(
    qapp, monkeypatch, tmp_path,
) -> None:
    """守卫只数可判项：语料欠账提醒开着时，第四个真监测项同样勾不掉。

    回归：corpus 曾计入「至少一项」计数，四个真监测项可经菜单依次全部关闭，
    随后判定层 fail-safe 回全量，菜单显示（四项未勾选）与实际监测不一致。
    """
    chip, _window = _full_build_chip(monkeypatch, tmp_path, [])
    saved = _patch_items(monkeypatch, frozenset())
    toasts = _capture_toasts(monkeypatch)

    for key in ("heroes", "guides", "synergies"):
        chip._toggle_item(key)

    assert toasts == []  # 前三项放行
    chip._toggle_item("rankings")
    assert toasts == ["至少保留一项监测"]
    assert saved[-1] == {"DATA_FRESHNESS_DISABLED_ITEMS": "guides,heroes,synergies"}


def test_corpus_hint_switch_is_not_guarded(qapp, monkeypatch, tmp_path) -> None:
    """语料欠账提醒不参与守卫：真监测项仅剩一项时可关，自身是唯一启用项时也可关。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, [])
    toasts = _capture_toasts(monkeypatch)

    # 真监测项仅剩武将启用：关语料提醒不受「至少保留一项」拦截
    saved = _patch_items(monkeypatch, frozenset({"guides", "synergies", "rankings"}))
    chip._toggle_item("corpus")
    assert toasts == []
    assert saved == [{"DATA_FRESHNESS_DISABLED_ITEMS": "corpus,guides,rankings,synergies"}]

    # 老版本守卫写出的遗留状态（四个真监测项已全关）：同样允许关闭
    saved = _patch_items(monkeypatch, frozenset({"heroes", "guides", "synergies", "rankings"}))
    chip._toggle_item("corpus")
    assert toasts == []
    assert saved == [{"DATA_FRESHNESS_DISABLED_ITEMS": "corpus,guides,heroes,rankings,synergies"}]


def test_toggle_save_failure_toasts_and_keeps_chip(qapp, monkeypatch, tmp_path) -> None:
    """写失败：OSError → toast、env 未变、胶囊不变（未 _refresh）、无异常外泄。"""
    counts = {"n": 0}
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), counts)
    monkeypatch.setattr(
        data_freshness_chip, "load_disabled_items", lambda: frozenset())

    def _raise(_path, _data):
        raise OSError("disk full")
    monkeypatch.setattr(data_freshness_chip, "save_env_file", _raise)
    toasts = _capture_toasts(monkeypatch)

    chip._toggle_item("guides")
    assert toasts == ["保存失败，改动将不保留"]
    assert counts["n"] == 1          # _refresh 未被调，仍只有初次渲染
    assert chip.text() == "数据：2天前"


def test_toggle_save_failure_on_non_utf8_env_guides_recoding(
    qapp, monkeypatch, tmp_path, caplog,
) -> None:
    """config.env 为 ANSI（GBK）编码：写侧读旧内容抛 UnicodeDecodeError，不得逃出 Qt 槽。

    回归：此前只捕 OSError，异常逃逸（仅全局 excepthook 记 ERROR），用户点开关
    没有任何提示。走真实 save_env_file：toast 指引另存为 UTF-8、原文件未被改动。
    """
    counts = {"n": 0}
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), counts)
    env_file = tmp_path / "config.env"
    original = "# 本地手写注释\nLOG_LEVEL=INFO\n".encode("gbk")
    env_file.write_bytes(original)
    monkeypatch.setattr(data_freshness_chip, "DEFAULT_ENV_FILE", env_file)
    monkeypatch.setattr(
        data_freshness_chip, "load_disabled_items", lambda: frozenset())
    toasts = _capture_toasts(monkeypatch)

    with caplog.at_level(logging.WARNING, logger="src.ui.app.data_freshness_chip"):
        chip._toggle_item("guides")  # 不替换 save_env_file：走真实写回

    assert len(toasts) == 1
    assert "UTF-8" in toasts[0]
    assert env_file.read_bytes() == original  # 读不出旧内容即中止保存，未覆盖
    assert counts["n"] == 1                    # 未 _refresh
    assert any("config.env" in record.getMessage() for record in caplog.records)


def test_lite_build_shows_only_two_switches(qapp, monkeypatch, tmp_path) -> None:
    """精简版裁剪：监测项 section 只出现 武将/榜单 两个开关。"""
    monkeypatch.setattr(data_freshness_chip, "is_full_build", lambda: False)
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    _patch_items(monkeypatch, frozenset())
    menu = chip._build_menu(chip._report)
    assert _switch_texts(menu) == ["武将", "官方榜单"]


def test_corpus_switch_always_visible_for_full_build(qapp, monkeypatch, tmp_path) -> None:
    """corpus 开关常驻（Q6）：完整版 + 维护页，无欠账也显示且默认勾选。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, [])
    menu = chip._build_menu(chip._report)
    assert _switch_texts(menu) == ["武将", "攻略", "相性", "官方榜单", "语料欠账提醒"]
    assert "语料状态" not in _menu_texts(menu)  # 无欠账 → section 不出现


def test_corpus_disabled_hides_section_but_keeps_switch(
    qapp, monkeypatch, tmp_path,
) -> None:
    """corpus disabled：有欠账也不出「语料状态」，开关行仍在且未勾选。"""
    chip, _window = _full_build_chip(monkeypatch, tmp_path, ["武将语料"])
    _patch_items(monkeypatch, frozenset({"corpus"}))
    menu = chip._build_menu(chip._report)
    assert "语料状态" not in _menu_texts(menu)
    assert not any("待重建" in action.text() for action in menu.actions())
    corpus_switch = next(
        action for action in menu.actions() if action.text() == "语料欠账提醒")
    assert corpus_switch.isCheckable() and not corpus_switch.isChecked()


def test_switch_checked_state_reads_env(qapp, monkeypatch, tmp_path) -> None:
    """勾选态每次打开菜单现读 env：disabled 含 guides → 「攻略」未勾选。

    chip 无父窗口（window 为自身）→ corpus 开关不可见，开关恰为 4 行。
    """
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    _patch_items(monkeypatch, frozenset({"guides"}))
    menu = chip._build_menu(chip._report)
    states = {action.text(): action.isChecked()
              for action in menu.actions() if action.isCheckable()}
    assert states == {"武将": True, "攻略": False, "相性": True, "官方榜单": True}


def test_lite_toggle_preserves_invisible_disabled_marks(
    qapp, monkeypatch, tmp_path,
) -> None:
    """精简版写回保留不可见项（Q3）：toggle rankings 不洗掉 guides 禁用标记。"""
    monkeypatch.setattr(data_freshness_chip, "is_full_build", lambda: False)
    chip, _ = _make_chip(monkeypatch, tmp_path, _report(), {"n": 0})
    saved = _patch_items(monkeypatch, frozenset({"guides"}))
    chip._toggle_item("rankings")
    assert saved == [{"DATA_FRESHNESS_DISABLED_ITEMS": "guides,rankings"}]
