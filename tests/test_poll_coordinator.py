"""轮询协调器的行为测试。"""

from __future__ import annotations

import threading
import time
from types import SimpleNamespace

from src.ui.app.poll_coordinator import PollCoordinator, PollOutcome, PollResult, PollTaskResult


class _Signal:
    def __init__(self) -> None:
        self._handlers = []

    def connect(self, handler) -> None:
        self._handlers.append(handler)

    def emit(self, *args) -> None:
        for handler in self._handlers:
            handler(*args)


class _OcrService:
    def __init__(self) -> None:
        self.poll_tick = _Signal()
        self.poll_state_changed = _Signal()
        self.config = {"mumu_ocr_poll_mode": True, "mumu_ocr_poll_interval": 3}
        self.poll_generation = 4
        self.started: list[int] = []
        self.completed: list[tuple] = []
        self.stop_count = 0
        self.probe_tasks: list[str] = []

    def start_poll(self, interval: int) -> None:
        self.started.append(interval)

    def stop_poll(self) -> None:
        self.stop_count += 1

    def complete_poll(self, *args) -> None:
        self.completed.append(args)

    def due_probe_tasks(self) -> list[str]:
        return list(self.probe_tasks)


class _CaptureService:
    def __init__(self, capture) -> None:
        self.capture = capture
        self.connection_failures: list[tuple[object, str]] = []

    def sync_poll_connection_state(self, capture, detail: str) -> None:
        self.connection_failures.append((capture, detail))


def test_sync_with_connection_only_starts_poll_for_connected_capture() -> None:
    capture = SimpleNamespace(connected=True)
    ocr_service = _OcrService()
    coordinator = PollCoordinator(_CaptureService(capture), ocr_service, lambda: [])

    coordinator.sync_with_connection()
    capture.connected = False
    coordinator.sync_with_connection()

    assert ocr_service.started == [3000]
    assert ocr_service.stop_count == 1


def test_consume_result_discards_stale_result_and_notifies_after_completion() -> None:
    capture = object()
    capture_service = _CaptureService(capture)
    ocr_service = _OcrService()
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])
    received: list[PollResult] = []
    coordinator.poll_result_ready.connect(received.append)

    coordinator._consume_poll_result(PollResult(
        4,
        PollOutcome.RETRYABLE_CONNECTION,
        "设备离线",
        capture,
    ))
    coordinator._consume_poll_result(PollResult(
        3,
        PollOutcome.MATCHED,
        capture=capture,
    ))

    assert ocr_service.completed == [(4, "retryable_connection", "设备离线")]
    assert capture_service.connection_failures == [(capture, "设备离线")]
    assert received == [PollResult(4, PollOutcome.RETRYABLE_CONNECTION, "设备离线", capture)]


def test_match_guide_requires_three_confirmed_names_before_navigation() -> None:
    insufficient = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[
            {"name": "曹操", "resolution": "exact"},
            {"name": "张辽", "resolution": "unique_similarity"},
            {"name": "", "raw_name": "夏侯", "resolution": "unresolved"},
        ],
    ))
    sufficient = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[
            {"name": "曹操", "resolution": "exact"},
            {"name": "张辽", "resolution": "unique_similarity"},
            {"name": "郭嘉", "resolution": "slot_unique"},
        ],
    ))

    assert insufficient.outcome is PollOutcome.HEALTHY_NO_MATCH
    assert "已确认角色不足: 2/3" in insufficient.detail
    assert sufficient.outcome is PollOutcome.MATCHED


def test_match_guide_confirmed_count_remains_compatible_with_legacy_results() -> None:
    result = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[{"name": "曹操"}, {"name": "张辽"}, {"name": "郭嘉"}],
    ))

    assert result.outcome is PollOutcome.MATCHED


def test_match_guide_fallback_clean_reads_still_navigate() -> None:
    """模板未命中但 ROI 与页面对齐（如对局页模板过期）时，兜底读数完整精确，
    达到质量门槛仍应触发对局攻略导入——2026-09-24 对局页实测形态。"""
    result = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[
            {"name": "刘协", "resolution": "exact", "length_mode": "complete", "confidence": 0.9993},
            {"name": "孟姚", "resolution": "exact", "length_mode": "complete", "confidence": 0.9998},
            {"name": "", "raw_name": "", "resolution": "unknown", "length_mode": "unknown"},
            {"name": "宋玉", "resolution": "exact", "length_mode": "complete", "confidence": 0.9978},
            {"name": "卢莫愁", "resolution": "exact", "length_mode": "complete", "confidence": 0.9994},
        ],
        template_matched=False,
    ))

    assert result.outcome is PollOutcome.MATCHED


def test_match_guide_fallback_degraded_reads_blocked() -> None:
    """模板未命中且读数靠碎片/低置信拼凑（错位 ROI 形态，2026-09-22 巅峰页
    实测）时，确认数再多也不得触发对局攻略自动跳转。"""
    result = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[
            # 相似度纠错读数（'庞媛'→庞煖），置信度低于门槛
            {"name": "庞煖", "resolution": "multi_similarity", "length_mode": "complete", "confidence": 0.89},
            # 碎片拼接槽位，未确认
            {"name": "", "raw_name": "西汉陈", "candidates": ["西汉陈"], "resolution": "unresolved"},
            # 完整但置信度不足的直读
            {"name": "张辽", "resolution": "exact", "length_mode": "complete", "confidence": 0.81},
            # 缺 length_mode 的旧形态读数
            {"name": "郭嘉", "resolution": "exact", "confidence": 0.99},
        ],
        template_matched=False,
    ))

    assert result.outcome is PollOutcome.HEALTHY_NO_MATCH
    assert "兜底读数质量不足: 0/3" in result.detail


def test_match_guide_template_hit_keeps_confirmed_count_rule() -> None:
    """模板真实命中时维持原确认数规则，不叠加读取质量门槛。"""
    result = PollCoordinator._validate_match_guide_result(PollTaskResult(
        PollOutcome.MATCHED,
        ocr_results=[
            {"name": "曹操", "resolution": "multi_similarity", "confidence": 0.7},
            {"name": "张辽", "resolution": "exact"},
            {"name": "郭嘉", "resolution": "slot_unique"},
        ],
        template_matched=True,
    ))

    assert result.outcome is PollOutcome.MATCHED


def test_fall_back_result_from_raw_defaults_to_template_matched() -> None:
    """旧载荷无 template_matched 字段时默认 True，兼容既有生产方与测试桩。"""
    result = PollTaskResult.from_raw({"outcome": "matched", "ocr_results": []})
    fallback = PollTaskResult.from_raw({
        "outcome": "matched", "ocr_results": [], "template_matched": False,
    })

    assert result.template_matched is True
    assert fallback.template_matched is False


class _TaskOcrService(_OcrService):
    """带任务状态 API 的桩：记录路由层对任务激活/失活/冷却的全部写点。"""

    def __init__(self) -> None:
        super().__init__()
        self.config.update({
            "mumu_ocr_auto_switch_tab": False,
            "mumu_hero_selection_cooldown": 180,
        })
        self.transitions: list[tuple] = []

    def set_task_cooldown(self, task_name: str, seconds: int | None = None) -> None:
        self.transitions.append(("cooldown", task_name, seconds))

    def clear_task_cooldown(self, task_name: str) -> None:
        self.transitions.append(("clear", task_name))

    def activate_task(self, task_name: str) -> None:
        self.transitions.append(("activate", task_name))

    def deactivate_task(self, task_name: str) -> None:
        self.transitions.append(("deactivate", task_name))


def _make_router() -> tuple:
    """只含路由状态的最小协调器；返回 (router, ocr, switched, loaded, guide_matched)。"""
    ocr = _TaskOcrService()
    router = PollCoordinator(_CaptureService(None), ocr, lambda: [])
    switched: list[str] = []
    loaded: list[list[dict]] = []
    guide_matched: list[object] = []
    router.page_switch_requested.connect(switched.append)
    router.hero_selection_matched.connect(loaded.append)
    router.match_guide_matched.connect(guide_matched.append)
    return router, ocr, switched, loaded, guide_matched


def test_route_hero_template_missing_deactivates_task_only() -> None:
    """hero_selection 模板缺失即失活该任务，不触碰 match_guide、不发任何界面信号。"""
    router, ocr, switched, loaded, guide_matched = _make_router()

    router._route_result(PollResult(
        4,
        PollOutcome.TEMPLATE_MISSING,
        task_results={"hero_selection": PollTaskResult(PollOutcome.TEMPLATE_MISSING)},
    ))

    assert ocr.transitions == [("deactivate", "hero_selection")]
    assert switched == []
    assert loaded == []
    assert guide_matched == []


def test_route_guide_template_missing_deactivates_and_resets_activation() -> None:
    """match_guide 模板缺失即失活并清激活时间戳，闲置超时随之失去作用点。"""
    router, ocr, switched, loaded, guide_matched = _make_router()
    router._match_guide_activated_at = 123.0

    router._route_result(PollResult(
        4,
        PollOutcome.TEMPLATE_MISSING,
        task_results={"match_guide": PollTaskResult(PollOutcome.TEMPLATE_MISSING)},
    ))

    assert ocr.transitions == [("deactivate", "match_guide")]
    assert router._match_guide_activated_at is None
    assert switched == []
    assert loaded == []
    assert guide_matched == []


def test_poll_worker_exception_completes_poll_and_releases_gate() -> None:
    """后台轮询线程未预期异常时必须回写 complete_poll：否则 OcrService 的在途
    忙碌闸永久占用、begin_poll 永远被拒，轮询静默卡死且无任何状态变化。"""
    capture = SimpleNamespace(connected=True)

    class _PollOcrService(_OcrService):
        def __init__(self) -> None:
            super().__init__()
            self.poll_cancel_event = threading.Event()

        def begin_poll(self) -> int:
            return 7

        def due_poll_tasks(self) -> list[str]:
            return ["hero_selection"]

    class _RaisingCaptureService(_CaptureService):
        def start_ocr_worker(self) -> None:
            pass

        def capture_for_poll(self, capture):
            raise RuntimeError("模拟采集内部异常")

    ocr_service = _PollOcrService()
    coordinator = PollCoordinator(
        _RaisingCaptureService(capture), ocr_service, lambda: [],
    )
    coordinator._idle_unchanged_count = 3

    coordinator._on_poll_tick()

    deadline = time.monotonic() + 2.0
    while not ocr_service.completed and time.monotonic() < deadline:
        time.sleep(0.01)

    assert ocr_service.completed == [(7, "retryable_capture", "轮询内部异常，详见运行日志")]
    assert coordinator._idle_unchanged_count == 0  # 异常后闲置观察回到干净状态
    assert coordinator._poll_thread_lock.acquire(blocking=False)
    coordinator._poll_thread_lock.release()


class _ReusePollOcrService(_OcrService):
    """支持 do_poll_work 全流程的桩：可控到期/探测任务、记录 complete_poll。"""

    def __init__(self, tasks: list[str], probe_tasks: list[str] | None = None) -> None:
        super().__init__()
        self.poll_cancel_event = threading.Event()
        self.poll_generation = 8
        self.due_tasks = tasks
        self.probe_tasks = list(probe_tasks or [])
        self.cleared_cooldowns: list[str] = []

    def begin_poll(self) -> int:
        return 8

    def due_poll_tasks(self) -> list[str]:
        return list(self.due_tasks)

    def clear_task_cooldown(self, task_name: str) -> None:
        self.cleared_cooldowns.append(task_name)


class _StubOcrTask:
    """已完成的 OCR 任务桩：等待立即返回，outcome 与 probe 标记可定制。"""

    def __init__(self, outcome: str, probe: bool = False) -> None:
        self.completed = threading.Event()
        self.completed.set()
        self.result = {"outcome": outcome}
        if probe:
            self.result["probe"] = True


class _StillCaptureService(_CaptureService):
    """固定画面截图桩：记录任务提交（含 recognize 标志），返回定制结果。"""

    def __init__(self, capture, image):
        super().__init__(capture)
        self._image = image
        self.submitted: list[str] = []
        self.submissions: list[tuple[str, bool]] = []
        self.outcomes: dict[str, str] = {}
        self.probe_rejects: set[str] = set()

    def start_ocr_worker(self) -> None:
        pass

    def capture_for_poll(self, capture):
        return True, self._image, ""

    def submit_ocr_task(self, image, **kwargs) -> _StubOcrTask:
        name = kwargs.get("template_name", "hero_selection")
        recognize = bool(kwargs.get("recognize", True))
        self.submitted.append(name)
        self.submissions.append((name, recognize))
        if not recognize:
            # 探测任务：默认命中（仍在目标页），拒识场景经 probe_rejects 定制
            outcome = "healthy_no_match" if name in self.probe_rejects else "matched"
            return _StubOcrTask(outcome, probe=True)
        return _StubOcrTask(self.outcomes.get(name, "healthy_no_match"))


def _wait_poll_settled(coordinator, capture_service, submitted_at_least: int) -> None:
    """等轮询线程跑完（锁空闲）且提交数达到预期；Qt 信号在无事件循环的测试
    环境不投递，完成信号只能以锁与提交数为同步点。"""
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if coordinator._poll_thread_lock.acquire(blocking=False):
            try:
                if len(capture_service.submitted) >= submitted_at_least:
                    return
            finally:
                coordinator._poll_thread_lock.release()
        time.sleep(0.01)
    raise AssertionError(
        f"poll 线程未在时限内结算: 期望提交数 >={submitted_at_least}，"
        f"实际 {capture_service.submitted}，工作线程"
        f"{'仍在运行' if coordinator._poll_thread_lock.locked() else '已结束'}")


def _skip_log_count(caplog) -> int:
    return sum("画面未变化" in record.getMessage() for record in caplog.records)


def _wait_skip_logged(caplog, count: int) -> None:
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if _skip_log_count(caplog) >= count:
            return
        time.sleep(0.01)
    raise AssertionError(
        f"跳过日志未在时限内出现: 期望 >={count} 条，实际 {_skip_log_count(caplog)} 条")


def test_static_frame_skips_ocr_after_all_rejected_poll(caplog) -> None:
    """画面静止且上一拍同任务集全部健康拒识时整拍跳过识别，不再提交任务。"""
    import logging

    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService(["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    with caplog.at_level(logging.DEBUG, logger="src.ui.app.poll_coordinator"):
        coordinator._on_poll_tick()  # 首拍：提交并拒识
        _wait_poll_settled(coordinator, capture_service, 1)
        assert capture_service.submitted == ["hero_selection"]

        coordinator._on_poll_tick()  # 同画面第二拍：跳过，不提交
        _wait_skip_logged(caplog, 1)
        coordinator._on_poll_tick()  # 第三拍：跳过状态延续
        _wait_skip_logged(caplog, 2)

    assert capture_service.submitted == ["hero_selection"]  # 后两拍零提交
    assert _skip_log_count(caplog) == 2


def test_static_frame_skip_not_triggered_when_task_set_changes() -> None:
    """任务集变化（如 match_guide 激活）后画面静止也不跳过：新任务从未执行过，
    上一拍的拒识结论不构成它的结果预判。"""
    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService(["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    coordinator._on_poll_tick()
    _wait_poll_settled(coordinator, capture_service, 1)

    ocr_service.due_tasks = ["hero_selection", "match_guide"]
    coordinator._on_poll_tick()
    _wait_poll_settled(coordinator, capture_service, 3)

    assert capture_service.submitted == ["hero_selection", "hero_selection", "match_guide"]


def test_changed_frame_still_submits() -> None:
    """画面变化后正常提交：指纹判定有变化即不满足跳过条件。"""
    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService(["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    coordinator._on_poll_tick()
    _wait_poll_settled(coordinator, capture_service, 1)

    capture_service._image = Image.new("RGB", (64, 36), (200, 10, 10))
    coordinator._on_poll_tick()
    _wait_poll_settled(coordinator, capture_service, 2)

    assert capture_service.submitted == ["hero_selection", "hero_selection"]


def test_static_frame_skip_works_with_idle_pause_disabled(caplog) -> None:
    """闲置暂停关闭时指纹仍计算，帧静止跳过照常生效。"""
    import logging

    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService(["hero_selection"])
    ocr_service.config["mumu_ocr_poll_idle_pause"] = False
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    with caplog.at_level(logging.DEBUG, logger="src.ui.app.poll_coordinator"):
        coordinator._on_poll_tick()
        _wait_poll_settled(coordinator, capture_service, 1)

        coordinator._on_poll_tick()
        _wait_skip_logged(caplog, 1)

    assert capture_service.submitted == ["hero_selection"]
    assert _skip_log_count(caplog) == 1


def test_skipped_poll_result_completes_poll_and_feeds_idle_watch() -> None:
    """跳过拍形态的结果走正常消费链路：complete_poll 释放忙碌闸，且与闲置
    暂停计数衔接（静止跳过拍持续累计，5 分钟阈值照常生效）。"""
    capture = SimpleNamespace(connected=True)
    ocr_service = _OcrService()
    ocr_service.poll_generation = 8
    coordinator = PollCoordinator(_CaptureService(capture), ocr_service, lambda: [])

    coordinator._consume_poll_result(PollResult(
        8,
        PollOutcome.HEALTHY_NO_MATCH,
        "画面未变化，跳过识别",
        capture,
        frame_unchanged=True,
    ))

    assert ocr_service.completed == [(8, "healthy_no_match", "画面未变化，跳过识别")]
    assert coordinator._idle_unchanged_count == 1


def _wait_poll_state(coordinator, task_names, all_rejected: bool) -> None:
    """等待 do_poll_work 写入跳过状态（emit 之前的最后写入之一）。"""
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline:
        if (coordinator._last_poll_task_names == task_names
                and coordinator._last_poll_all_rejected is all_rejected):
            return
        time.sleep(0.01)
    raise AssertionError(
        f"poll 跳过状态未在时限内写入: 期望 {(task_names, all_rejected)}，"
        f"实际 {(coordinator._last_poll_task_names, coordinator._last_poll_all_rejected)}")


def _probe_result(outcome: PollOutcome) -> PollResult:
    """hero_selection 的冷却期探测结果载荷。"""
    return PollResult(4, PollOutcome.HEALTHY_NO_MATCH, task_results={
        "hero_selection": PollTaskResult(outcome, probe=True),
    })


def test_route_probe_rejection_clears_cooldown_after_confirmation() -> None:
    """探测拒识=疑似已离开选将页：连续两拍拒识才提前解除冷却并撤销选将页激活态。

    首拍拒识可能只是弹窗/动画短暂遮住了模板区域——单拍即解除，下一拍重新命中
    会走完整命中路由（自动切页、重启对局攻略跳转轮次）。
    """
    router, ocr, switched, loaded, guide_matched = _make_router()
    router._selection_page_active = True

    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))

    assert ocr.transitions == []                 # 首拍：冷却与激活态都保持
    assert router._selection_page_active is True

    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))

    assert ocr.transitions == [("clear", "hero_selection")]
    assert router._selection_page_active is False
    assert switched == [] and loaded == [] and guide_matched == []


def test_route_probe_hit_resets_rejection_streak() -> None:
    """探测命中打断连续拒识：拒识—命中—拒识不解除冷却（用户仍在选将页）。"""
    router, ocr, switched, loaded, guide_matched = _make_router()
    router._selection_page_active = True

    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))
    router._route_result(_probe_result(PollOutcome.MATCHED))
    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))

    assert ocr.transitions == []
    assert router._selection_page_active is True

    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))
    assert ocr.transitions == [("clear", "hero_selection")]


def test_route_full_speed_result_resets_rejection_streak() -> None:
    """非探测结果（冷却已到期/被清后的全速识别）打断连续拒识：此后须重新数满两拍。"""
    router, ocr, switched, loaded, guide_matched = _make_router()

    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))
    router._route_result(PollResult(4, PollOutcome.HEALTHY_NO_MATCH, task_results={
        "hero_selection": PollTaskResult(PollOutcome.HEALTHY_NO_MATCH),
    }))
    router._route_result(_probe_result(PollOutcome.HEALTHY_NO_MATCH))

    assert ocr.transitions == []


def test_route_probe_hit_keeps_cooldown_and_skips_match_routing() -> None:
    """探测命中=用户仍在选将页：只维持冷却，不重设冷却、不激活对局任务、
    不跳页、不灌推荐（探测每拍命中，走命中路由等于冷却失效）。"""
    router, ocr, switched, loaded, guide_matched = _make_router()
    router._selection_page_active = True

    router._route_result(_probe_result(PollOutcome.MATCHED))

    assert ocr.transitions == []
    assert switched == [] and loaded == [] and guide_matched == []
    assert router._selection_page_active is True


def test_probe_poll_submits_without_recognition() -> None:
    """冷却期探测任务以 recognize=False 提交；命中结果不计入全部拒识状态
    （A1 因此不会跳过探测拍，冷却期探测每拍照跑）。"""
    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService([], probe_tasks=["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    coordinator._on_poll_tick()
    _wait_poll_state(coordinator, ("hero_selection",), all_rejected=False)

    # 唯一一次提交是探测（仅模板匹配），全速任务零提交
    assert capture_service.submissions == [("hero_selection", False)]


def test_probe_poll_rejection_is_rechecked_on_next_unchanged_frame() -> None:
    """探测拒识的下一拍不参与帧静止跳过：画面未变也须复核探测。

    回归：探测拒识同样计入「全部拒识」，下一拍画面静止时 A1 整拍跳过、不再提交
    探测——去抖所需的第二次确认永远等不来，离开选将页后停在静止画面（如静态大厅）
    时冷却只能等自然到期。
    """
    from PIL import Image
    from PySide6.QtCore import Qt

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService([], probe_tasks=["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    capture_service.probe_rejects = {"hero_selection"}
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    # 无事件循环下跨线程 Qt 信号不投递；DirectConnection 让 poll 线程直调收集器，
    # 两拍结果皆可观测（路由未执行，冷却不会被解除，探测任务持续在队）
    received: list[PollResult] = []
    coordinator._poll_result_received.connect(received.append, Qt.DirectConnection)

    coordinator._on_poll_tick()
    _wait_poll_state(coordinator, ("hero_selection",), all_rejected=True)
    coordinator._on_poll_tick()
    deadline = time.monotonic() + 2.0
    while time.monotonic() < deadline and len(received) < 2:
        time.sleep(0.01)

    assert len(received) == 2
    assert received[1].frame_unchanged is True                 # 画面确实没变
    assert "hero_selection" in received[1].task_results       # 但本拍被完整执行而非跳过
    assert capture_service.submissions == [("hero_selection", False)] * 2


def test_probe_hit_poll_keeps_idle_watch_counting() -> None:
    """探测命中拍 PollResult.outcome 保持 HEALTHY_NO_MATCH：闲置暂停计数
    不被冷却期常态命中清零（否则停留选将页期间闲置暂停永不触发）。"""
    capture = SimpleNamespace(connected=True)
    ocr_service = _OcrService()
    ocr_service.poll_generation = 4
    coordinator = PollCoordinator(_CaptureService(capture), ocr_service, lambda: [])

    coordinator._consume_poll_result(PollResult(
        4,
        PollOutcome.HEALTHY_NO_MATCH,
        capture=capture,
        task_results={"hero_selection": PollTaskResult(PollOutcome.MATCHED, probe=True)},
        frame_unchanged=True,
    ))

    assert ocr_service.completed == [(4, "healthy_no_match", "")]
    assert coordinator._idle_unchanged_count == 1


def _drain(coordinator: PollCoordinator, qapp, timeout_seconds: float = 5.0) -> None:
    """等在途 poll 线程结束并泵事件，把后台线程队列化的结果投递回消费端
    （无事件循环时跨线程 Qt 信号不投递，仿 test_poll_idle_pause 的同名模式）。"""
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        qapp.processEvents()
        if not coordinator._poll_thread_lock.locked():
            qapp.processEvents()
            return
        time.sleep(0.01)
    raise AssertionError("poll 工作线程未在时限内完成")


def test_probe_hit_poll_outcome_stays_healthy_no_match(qapp) -> None:
    """探测命中拍走完整生产路径：do_poll_work 产出的 outcome 保持
    HEALTHY_NO_MATCH（探测结果不计入 has_match，闲置暂停计数不被冷却期
    常态命中清零）。手工构造 PollResult 的姊妹用例守不住这条生产逻辑——
    若回归把 probe 命中误计入 has_match，此处 complete_poll 将收到
    "matched" 而失败。"""
    from PIL import Image

    capture = SimpleNamespace(connected=True)
    ocr_service = _ReusePollOcrService([], probe_tasks=["hero_selection"])
    capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
    coordinator = PollCoordinator(capture_service, ocr_service, lambda: [])

    coordinator._on_poll_tick()
    _wait_poll_state(coordinator, ("hero_selection",), all_rejected=False)
    _drain(coordinator, qapp)

    # 桩默认探测命中（matched + probe=True），顶层 outcome 不得因此变 MATCHED
    assert capture_service.submissions == [("hero_selection", False)]
    assert ocr_service.completed == [(8, "healthy_no_match", "")]


def test_probe_debounce_across_poll_thread_and_routing(qapp) -> None:
    """跨线程全链路：轮询线程的「这一拍跳不跳」与路由线程的「连续数了几拍」串起来。

    ① 真正离开选将页、之后的画面静止：首拍探测拒识（待确认）→ 第二拍画面未变仍须
       复核 → 连续两拍拒识，冷却解除 → 第三拍选将识别回到全速队。
    ② 只是瞬时遮挡：拒识后下一拍命中 → 冷却保持，探测继续；再次单拍拒识也不解除。
    """
    from PIL import Image

    class _CooldownAwareOcrService(_ReusePollOcrService):
        """冷却解除后探测任务出队、回到全速队（镜像 OcrService 的任务集变化）。"""

        def clear_task_cooldown(self, task_name: str) -> None:
            super().clear_task_cooldown(task_name)
            self.probe_tasks.remove(task_name)
            self.due_tasks.append(task_name)

    def _tick(coordinator: PollCoordinator) -> None:
        coordinator._on_poll_tick()
        _drain(coordinator, qapp)  # 等轮询线程跑完并泵事件，让排队结果回到路由线程

    def _make(probe_rejects: bool):
        capture = SimpleNamespace(connected=True)
        ocr_service = _CooldownAwareOcrService([], probe_tasks=["hero_selection"])
        capture_service = _StillCaptureService(capture, Image.new("RGB", (64, 36), (30, 30, 30)))
        capture_service.probe_rejects = {"hero_selection"} if probe_rejects else set()
        return PollCoordinator(capture_service, ocr_service, lambda: []), capture_service, ocr_service

    # ① 真正离开选将页，之后的画面静止
    coordinator, capture_service, ocr_service = _make(probe_rejects=True)
    _tick(coordinator)
    assert capture_service.submissions == [("hero_selection", False)]  # 首拍：待确认
    assert ocr_service.cleared_cooldowns == []
    _tick(coordinator)
    assert capture_service.submissions == [("hero_selection", False)] * 2  # 同帧仍复核
    assert ocr_service.cleared_cooldowns == ["hero_selection"]
    _tick(coordinator)
    assert capture_service.submissions[-1] == ("hero_selection", True)   # 回到全速识别

    # ② 只是瞬时遮挡
    coordinator, capture_service, ocr_service = _make(probe_rejects=True)
    _tick(coordinator)
    capture_service.probe_rejects = set()  # 遮挡消失，下一拍探测命中
    _tick(coordinator)
    assert ocr_service.cleared_cooldowns == []                            # 冷却保持
    capture_service.probe_rejects = {"hero_selection"}  # 再次单拍拒识：仍不解除
    _tick(coordinator)
    assert ocr_service.cleared_cooldowns == []
    assert capture_service.submissions == [("hero_selection", False)] * 3  # 全程都是探测
