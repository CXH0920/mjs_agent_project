"""AI 生成 UI 工作流测试。"""

from __future__ import annotations

import os
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QObject, QTimer, Signal
from PySide6.QtWidgets import QApplication, QDialog
from src.data.combo_manager import ComboManager
from src.data.guide_manager import GuideManager
from src.data.hero_manager import HeroManager
from src.data.models import Hero, HeroGuide
from src.data.synergy_manager import SynergyManager
from src.ui.generation import ai_generation_workflow as workflow_module
from src.ui.generation.ai_generation_workflow import AiGenerationWorkflow
from src.ui.generation.guide_progress_dialog import GuideProgressDialog


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _emit_completed_later(signal, success: bool, message: str) -> None:
    """真实服务经 QProcess 异步发完成信号（子进程结束后才到达）；工作流依赖
    "fetch 返回时信号尚未到达"的时序，假对象用零延迟定时器对齐该契约。"""
    QTimer.singleShot(0, lambda: signal.emit(success, message))


class _GuideService(QObject):
    status_changed = Signal(str)
    fetch_completed = Signal(bool, str)
    error_occurred = Signal(str)
    progress_output = Signal(str)
    progress_value = Signal(int, int)
    cancelled = Signal()

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[str, list[dict], str]] = []
        self.cancel_calls = 0
        self.failed_items: list[str] = []
        self._busy = False

    @property
    def is_busy(self) -> bool:
        return self._busy

    def cancel(self) -> None:
        self.cancel_calls += 1

    def fetch_all(self, heroes: list[dict], backend: str, use_rag: bool = True) -> bool:
        self.calls.append(("all", heroes, backend, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True

    def fetch_incremental(self, heroes: list[dict], backend: str, use_rag: bool = True) -> bool:
        self.calls.append(("incremental", heroes, backend, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True

    def fetch_specific(self, heroes: list[dict], backend: str, use_rag: bool = True) -> bool:
        self.calls.append(("specific", heroes, backend, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True


class _SynergyService(QObject):
    status_changed = Signal(str)
    fetch_completed = Signal(bool, str)
    error_occurred = Signal(str)
    progress_output = Signal(str)
    progress_value = Signal(int, int)
    cancelled = Signal()
    reload_finished = Signal()
    reload_failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.calls: list[tuple[dict, list[dict], str]] = []
        self.pair_calls: list[tuple[list[dict], str, bool]] = []
        self.pair_list_calls: list[tuple[list[dict], str, bool]] = []
        self.cancel_calls = 0
        self.reload_requests = 0
        self.failed_items: list[str] = []
        self._busy = False

    @property
    def is_busy(self) -> bool:
        return self._busy

    def cancel(self) -> None:
        self.cancel_calls += 1

    def reload_from_disk(self) -> bool:
        self.reload_requests += 1
        return True

    def fetch_pair(self, heroes: list[dict], backend: str, overwrite: bool = False, use_rag: bool = True) -> bool:
        self.pair_calls.append((heroes, backend, overwrite, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True

    def fetch_pairs_list(self, pairs: list[dict], backend: str, overwrite: bool = False, use_rag: bool = True) -> bool:
        self.pair_list_calls.append((pairs, backend, overwrite, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True

    def fetch_single(self, hero: dict, all_heroes: list[dict], backend: str, use_rag: bool = True) -> bool:
        self.calls.append((hero, all_heroes, backend, use_rag))
        _emit_completed_later(self.fetch_completed, True, "完成")
        return True


class _BackendDialog:
    instances: list["_BackendDialog"] = []

    def __init__(self, **kwargs) -> None:
        self.estimation = kwargs.get("estimation")
        _BackendDialog.instances.append(self)

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted

    def get_selected_backend(self) -> str:
        return "browser"

    def get_selected_rag(self) -> bool:
        return True


class _ProgressDialog:
    instances: list["_ProgressDialog"] = []

    def __init__(self, item_count: int, title: str = "攻略生成进度", item_label: str = "攻略",
                 rag_stale_hint: str = "", parent=None) -> None:
        self.item_count = item_count
        self.title = title
        self.item_label = item_label
        self.rag_stale_hint = rag_stale_hint
        self.finished: list[tuple[bool, str]] = []
        self.cancel_requested = _CallbackSignal()
        _ProgressDialog.instances.append(self)

    def exec(self) -> QDialog.DialogCode:
        QApplication.processEvents()  # 送达 fetch 期间排队的零延迟完成信号（模拟真实模态事件循环）
        return QDialog.DialogCode.Accepted

    def on_process_finished(self, success: bool, message: str = "") -> None:
        self.finished.append((success, message))

    def update_status(self, _text: str) -> None:
        pass

    def update_progress(self, _current: int, _total: int) -> None:
        pass

    def on_process_cancelled(self) -> None:
        pass


class _CallbackSignal:
    def __init__(self) -> None:
        self._callbacks = []

    def connect(self, callback) -> None:
        self._callbacks.append(callback)

    def emit(self, *args) -> None:
        for callback in self._callbacks:
            callback(*args)


class _SingleHeroDialog:
    def __init__(self, _hero_manager, parent=None) -> None:
        self.selected_hero = {"id": 1, "name": "曹操"}

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


class _PairHeroDialog:
    def __init__(self, _hero_manager, _synergy_manager, parent=None) -> None:
        self.selected_pairs = [
            {"hero_a_id": 1, "hero_b_id": 2},
            {"hero_a_id": 1, "hero_b_id": 3},
        ]

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


class _RefreshDialog:
    def __init__(self, _hero_manager, _synergy_manager, parent=None) -> None:
        self.selected_pairs = [{"hero_a_id": 1, "hero_b_id": 2}]

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


class _GuideHeroDialog:
    guide_manager: GuideManager | None = None

    def __init__(self, _hero_manager, guide_manager, parent=None) -> None:
        _GuideHeroDialog.guide_manager = guide_manager
        self.selected_heroes = [{"id": 1, "name": "曹操"}]

    def exec(self) -> QDialog.DialogCode:
        return QDialog.DialogCode.Accepted


def _workflow(tmp_path: Path) -> tuple[AiGenerationWorkflow, _GuideService, _SynergyService]:
    _app()
    hero_manager = HeroManager(tmp_path / "heroes.json")
    guide_manager = GuideManager(tmp_path / "guides.json")
    synergy_manager = SynergyManager(tmp_path / "synergies.json")
    hero_manager.add_hero(Hero(id=1, name="曹操"))
    hero_manager.add_hero(Hero(id=2, name="刘备"))
    guide_manager.add_guide(HeroGuide(hero_id=1))
    guide_service = _GuideService()
    synergy_service = _SynergyService()
    workflow = AiGenerationWorkflow(
        hero_manager,
        guide_manager,
        synergy_manager,
        guide_service,
        synergy_service,
        combo_manager=ComboManager(tmp_path / "combos.json"),
    )
    return workflow, guide_service, synergy_service


def test_incremental_guide_workflow_uses_only_missing_heroes(tmp_path: Path, monkeypatch) -> None:
    workflow, guide_service, _ = _workflow(tmp_path)
    reloads: list[bool] = []
    changed: list[bool] = []
    monkeypatch.setattr(workflow._guide_manager, "load", lambda: reloads.append(True))
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )
    workflow.guides_changed.connect(lambda: changed.append(True))

    workflow.request_guide_incremental()

    assert guide_service.calls[0][0] == "incremental"
    assert [hero["id"] for hero in guide_service.calls[0][1]] == [2]
    assert guide_service.calls[0][2] == "browser"
    assert guide_service.calls[0][3] is True
    assert _ProgressDialog.instances[-1].item_count == 1
    assert _ProgressDialog.instances[-1].finished == [(True, "完成")]
    assert reloads == [True]
    assert changed == [True]


def test_specific_guide_workflow_passes_guide_manager(tmp_path: Path, monkeypatch) -> None:
    workflow, guide_service, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "GuideFetchDialog", _GuideHeroDialog)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )

    workflow.request_guide_specific()

    assert _GuideHeroDialog.guide_manager is workflow._guide_manager
    assert guide_service.calls[0] == ("specific", [{"id": 1, "name": "曹操"}], "browser", True)


def test_single_synergy_workflow_refreshes_after_completion(tmp_path: Path, monkeypatch) -> None:
    workflow, _, synergy_service = _workflow(tmp_path)
    reloads: list[bool] = []
    changed: list[bool] = []
    monkeypatch.setattr(workflow._synergy_manager, "load", lambda: reloads.append(True))
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(workflow_module, "SynergySingleDialog", _SingleHeroDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "model": "test-model"},
    )
    workflow.synergies_changed.connect(lambda: changed.append(True))

    workflow.request_synergy_single()

    assert synergy_service.calls[0][0] == {"id": 1, "name": "曹操"}
    assert [hero["id"] for hero in synergy_service.calls[0][1]] == [1, 2]
    assert synergy_service.calls[0][2] == "browser"
    assert synergy_service.calls[0][3] is True
    assert _ProgressDialog.instances[-1].item_count == 1
    assert _ProgressDialog.instances[-1].item_label == "相性评分"
    assert _BackendDialog.instances[-1].estimation == {
        "items": 1, "model": "test-model", "estimate_kind": "synergy",
    }
    assert reloads == [True]
    assert changed == [True]


def test_pair_synergy_workflow_submits_precise_pairs(tmp_path: Path, monkeypatch) -> None:
    """指定获取应把对话框组装的精确配对清单经 --synergy-list 通道提交并带覆盖开关。"""
    workflow, _, synergy_service = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(workflow_module, "SynergyPairDialog", _PairHeroDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "model": "test-model"},
    )

    workflow.request_synergy_pair()

    assert synergy_service.pair_list_calls == [
        ([{"hero_a_id": 1, "hero_b_id": 2}, {"hero_a_id": 1, "hero_b_id": 3}], "browser", True, True),
    ]
    assert _ProgressDialog.instances[-1].item_count == 2
    assert _BackendDialog.instances[-1].estimation == {
        "items": 2, "model": "test-model", "estimate_kind": "synergy",
    }


def test_refresh_synergy_workflow_submits_pairs_with_overwrite(tmp_path: Path, monkeypatch) -> None:
    """落后相性刷新应把勾选配对经 --synergy-list 通道提交并恒定带覆盖开关。"""
    workflow, _, synergy_service = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(workflow_module, "SynergyRefreshDialog", _RefreshDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "model": "test-model"},
    )

    workflow.request_synergy_refresh()

    assert synergy_service.pair_list_calls == [
        ([{"hero_a_id": 1, "hero_b_id": 2}], "browser", True, True),
    ]
    assert _ProgressDialog.instances[-1].item_count == 1
    assert _ProgressDialog.instances[-1].title == "落后相性刷新进度"
    assert _BackendDialog.instances[-1].estimation == {
        "items": 1, "model": "test-model", "estimate_kind": "synergy",
    }


def test_combos_synergy_workflow_passes_managers(tmp_path: Path, monkeypatch) -> None:
    workflow, _, _ = _workflow(tmp_path)
    captured: dict = {}

    class _CombosDialog:
        def __init__(self, hero_manager, synergy_manager, combo_manager=None, parent=None):
            captured.update(
                hero_manager=hero_manager,
                synergy_manager=synergy_manager,
                combo_manager=combo_manager,
            )

        def exec(self) -> QDialog.DialogCode:
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(workflow_module, "SynergyCombosDialog", _CombosDialog)

    workflow.request_synergy_combos()

    assert captured["hero_manager"] is workflow._hero_manager
    assert captured["synergy_manager"] is workflow._synergy_manager
    assert captured["combo_manager"] is workflow._combo_manager


def test_guide_workflow_skips_modal_when_service_busy(tmp_path: Path, monkeypatch) -> None:
    """回归：服务忙碌时不得进入模态 exec——busy 静默返回没有完成信号，进度框会永久卡死。"""
    workflow, guide_service, _ = _workflow(tmp_path)
    guide_service._busy = True
    warnings: list[str] = []
    instances_before = len(_ProgressDialog.instances)
    monkeypatch.setattr(
        workflow_module.QMessageBox, "warning",
        lambda _parent, title, _text: warnings.append(title),
    )

    workflow.request_guide_all()

    assert warnings == ["生成进行中"]
    assert guide_service.calls == []  # 未发起生成
    assert len(_ProgressDialog.instances) == instances_before  # 未弹出生成进度框


def test_progress_dialog_cancel_requests_guide_service(tmp_path: Path, monkeypatch) -> None:
    workflow, guide_service, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )

    workflow.request_guide_all()
    _ProgressDialog.instances[-1].cancel_requested.emit()

    assert guide_service.cancel_calls == 1


def test_synergy_cancel_reloads_data_in_background(tmp_path: Path) -> None:
    """取消生成后工作流只委托服务重载；服务广播完成后才刷新界面数据。"""
    workflow, _, synergy_service = _workflow(tmp_path)
    changed: list[bool] = []

    workflow.synergies_changed.connect(lambda: changed.append(True))

    workflow._on_synergy_cancelled()

    assert synergy_service.reload_requests == 1
    assert changed == []

    synergy_service.reload_finished.emit()

    assert changed == [True]


class _StubErrorBox:
    """替身：错误弹框不阻塞测试（QMessageBox.exec 会卡死无事件循环的用例）。"""

    class Icon:
        Critical = "critical"

    def __init__(self, parent=None) -> None:
        pass

    def setIcon(self, _icon) -> None:
        pass

    def setWindowTitle(self, _title) -> None:
        pass

    def setText(self, _text) -> None:
        pass

    def setDetailedText(self, _text) -> None:
        pass

    def exec(self):
        return 0


def test_synergy_error_reloads_committed_batches(tmp_path: Path, monkeypatch) -> None:
    """回归（抓取域 VUL-B4-001）：相性失败/看门狗超时后同样重载已落盘批次。

    超时树杀走 error 路径，此前仅取消路径重载，磁盘上已分批提交的
    相性不刷回内存，后续保存存在以旧盖新的窗口。
    """
    workflow, _, synergy_service = _workflow(tmp_path)
    changed: list[bool] = []
    monkeypatch.setattr(workflow_module, "QMessageBox", _StubErrorBox)
    monkeypatch.setattr(workflow_module, "install_details_button_translator", lambda _box: None)
    workflow.synergies_changed.connect(lambda: changed.append(True))

    workflow._on_synergy_error("进程退出码: 1")

    assert synergy_service.reload_requests == 1
    assert changed == []  # 后台重载完成后才广播（与取消路径一致）

    synergy_service.reload_finished.emit()

    assert changed == [True]


def test_guide_error_reloads_committed_batches(tmp_path: Path, monkeypatch) -> None:
    """回归（抓取域 VUL-B4-001）：攻略生成失败同样重载已提交批次。"""
    workflow, _, _ = _workflow(tmp_path)
    reloads: list[bool] = []
    changed: list[bool] = []
    monkeypatch.setattr(workflow._guide_manager, "load", lambda: reloads.append(True))
    monkeypatch.setattr(workflow_module, "QMessageBox", _StubErrorBox)
    monkeypatch.setattr(workflow_module, "install_details_button_translator", lambda _box: None)
    workflow.guides_changed.connect(lambda: changed.append(True))

    workflow._on_guide_error("进程退出码: 1")

    assert reloads == [True]
    assert changed == [True]


def test_synergy_progress_stays_at_zero_until_first_result() -> None:
    _app()
    dialog = GuideProgressDialog(3, item_label="相性评分")

    dialog.update_status("[1/3] 甲 <-> 乙 START")

    assert dialog._progress_bar.value() == 0
    assert dialog._progress_bar.format() == "0 / 3"
    assert dialog._status_label.text() == "正在生成 甲 <-> 乙 的相性评分..."
    dialog.update_status("[1/3] 甲 <-> 乙 OK - 评分: 8")
    dialog.update_status("2026-07-27 [INFO] src.scraper.ai.browser_generator: [休息] 随机休息 126 秒...")
    assert dialog._progress_bar.value() == 1
    assert dialog._status_label.text() == "冷却中（约 126 秒），已完成 1 / 3"
    dialog.on_process_finished(True)
    dialog.close()


def test_progress_dialog_shows_wait_seconds_during_silence() -> None:
    """长请求静默期在进度条显示已等待秒数，新进度行到来即复位。"""
    _app()
    dialog = GuideProgressDialog(3, item_label="相性评分")

    dialog.update_status("[1/3] 甲 <-> 乙 START")
    for _ in range(9):
        dialog._on_wait_tick()
    assert dialog._progress_bar.format() == "0 / 3"

    dialog._on_wait_tick()
    assert dialog._progress_bar.format() == "0 / 3 · 已等待 10 秒"

    dialog.update_status("[1/3] 甲 <-> 乙 OK - 评分: 8")
    assert dialog._progress_bar.format() == "1 / 3"

    dialog.on_process_finished(True)
    dialog.close()




# ---------------------------------------------------------------
# P0-2 生成前语料知情提示（_rag_stale_hint → GuideProgressDialog 常驻行）
# ---------------------------------------------------------------


def _stale_summary(stale: list[str], index_status: str = "最新") -> object:
    from src.business.rag.corpus_freshness import CorpusStaleSummary

    return CorpusStaleSummary(
        stale_tasks=stale, index_status=index_status, corpus_built_at="11-02 08:00")


def test_rag_stale_hint_shown_when_corpus_stale(tmp_path: Path, monkeypatch) -> None:
    """语料/索引落后：提示传入进度框，且不阻断生成（服务调用照常）。"""
    workflow, guide_service, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )
    monkeypatch.setattr(workflow_module, "rag_generation_enabled", lambda: True)
    monkeypatch.setattr(
        workflow_module, "stale_summary",
        lambda: _stale_summary(["武将语料", "卡牌语料"], index_status="待同步"))

    workflow.request_guide_incremental()

    hint = _ProgressDialog.instances[-1].rag_stale_hint
    assert "武将语料" in hint and "待重建" in hint
    assert "向量索引待同步" in hint
    assert "11-02 08:00" in hint
    assert guide_service.calls[0][0] == "incremental"  # 提示不阻断生成


def test_rag_stale_hint_empty_when_corpus_fresh(tmp_path: Path, monkeypatch) -> None:
    """语料与索引全最新：不提示（hint 为空串）。"""
    workflow, _, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )
    monkeypatch.setattr(workflow_module, "rag_generation_enabled", lambda: True)
    monkeypatch.setattr(workflow_module, "stale_summary", lambda: _stale_summary([]))

    workflow.request_guide_incremental()

    assert _ProgressDialog.instances[-1].rag_stale_hint == ""


@pytest.mark.parametrize("index_status, way_out", [
    ("未构建", "重建语料+索引"), ("未完成", "重新重建向量索引")])
def test_rag_stale_hint_for_unbuilt_or_unfinished_index(
    tmp_path: Path, monkeypatch, index_status: str, way_out: str) -> None:
    """回归：提示此前只认「待同步」，索引未构建/未完成（检索拒绝服务）时静默无提示。"""
    workflow, _, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _BackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )
    monkeypatch.setattr(workflow_module, "rag_generation_enabled", lambda: True)
    monkeypatch.setattr(workflow_module, "stale_summary",
                        lambda: _stale_summary([], index_status=index_status))

    workflow.request_guide_incremental()

    hint = _ProgressDialog.instances[-1].rag_stale_hint
    assert f"向量索引{index_status}" in hint and "不使用语料增强" in hint and way_out in hint


def test_rag_stale_hint_skipped_for_classic_mode(tmp_path: Path, monkeypatch) -> None:
    """经典模式（use_rag=False）：不消费语料，预检不调用、无提示。"""

    class _ClassicBackendDialog(_BackendDialog):
        def get_selected_rag(self) -> bool:
            return False

    workflow, _, _ = _workflow(tmp_path)
    monkeypatch.setattr(workflow_module, "BackendChooseDialog", _ClassicBackendDialog)
    monkeypatch.setattr(workflow_module, "GuideProgressDialog", _ProgressDialog)
    monkeypatch.setattr(
        workflow_module, "estimate_generation_cost",
        lambda count, kind, model=None, use_rag=None: {"items": count, "estimated_cost_cny": 0.0},
    )
    checks: list[int] = []
    monkeypatch.setattr(
        workflow_module, "stale_summary",
        lambda: checks.append(1) or _stale_summary([]))
    monkeypatch.setattr(workflow_module, "rag_generation_enabled", lambda: True)

    workflow.request_guide_incremental()

    assert checks == []  # 经典模式短路，不触发语料预检
    assert _ProgressDialog.instances[-1].rag_stale_hint == ""
