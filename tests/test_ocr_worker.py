"""OCR 单 worker 串行调度测试。"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
import types

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication
from src.business.emulator.capture_service import CaptureService
from src.business.recognition import ocr_worker as ocr_worker_module
from src.business.recognition import pending_stats
from src.business.recognition.ocr_worker import OcrTask, OcrWorker, OfficialImportTask
from src.ocr.roi_config import OcrRoiLayout, OcrRoiSlot


def test_ocr_worker_serializes_tasks_and_reuses_matching_recognizer(monkeypatch) -> None:
    calls: list[str] = []
    recognizer_inits: list[tuple] = []

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"
        reference_size = (2560, 1440)

        def __init__(self, *, template_name: str) -> None:
            self.template_name = template_name

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        def __init__(self, hero_names, page_type, layout) -> None:
            recognizer_inits.append((hero_names, page_type, layout))

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            calls.append(image)
            return [{"index": 1, "name": image, "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    worker = OcrWorker()
    first = OcrTask(
        image="first",
        hero_names=("曹操",),
        rois=((1, 2, 3, 4),),
        template_name="hero_selection",
        threshold=0.8,
    )
    second = OcrTask(
        image="second",
        hero_names=("曹操",),
        rois=((1, 2, 3, 4),),
        template_name="hero_selection",
        threshold=0.8,
    )

    worker.start()
    try:
        worker.submit(first)
        worker.submit(second)

        assert first.completed.wait(1)
        assert second.completed.wait(1)
    finally:
        worker.shutdown()

    assert calls == ["first", "second"]
    assert len(recognizer_inits) == 1
    assert first.result == {
        "outcome": "matched",
        "confidence": 0.8,
        "template_matched": True,
        "ocr_results": [{"index": 1, "name": "first", "confidence": 1.0}],
    }


def test_official_import_shares_worker_queue_and_ocr_engine(monkeypatch, tmp_path) -> None:
    app = QApplication.instance() or QApplication([])
    engine = object()
    rare_engine = object()
    events: list[str] = []
    injected_engines: list[object] = []
    progress: list[tuple[str, int, int]] = []

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout=None) -> None:
            self._ocr = None

        def ensure_engine(self):
            return getattr(self, '_ocr', None)

        def warmup(self) -> None:
            events.append("warmup")
            self._ocr = engine

        def warmup_inference(self) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            assert self._ocr is engine
            events.append(str(image))
            return []

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            pass

    class FakeOfficialDataImportService:
        def __init__(self, hero_names=None, ocr_engine=None, rare_char_ocr_engine=None) -> None:
            injected_engines.append(ocr_engine)
            self._ocr = ocr_engine
            self._rare_char_ocr = rare_char_ocr_engine

        @property
        def ocr_engine(self):
            return self._ocr

        @property
        def rare_char_ocr_engine(self):
            return self._rare_char_ocr

        def import_pages(self, key, paths, progress_callback, status_callback):
            events.append("official")
            status_callback("正在分析图片")
            progress_callback(1, 1)
            self._rare_char_ocr = rare_engine
            return {"name": key, "records": 1, "reviews": 0, "pages": len(paths)}

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)
    monkeypatch.setattr(
        "src.business.recognition.official_data_import_service.OfficialDataImportService",
        FakeOfficialDataImportService,
    )
    monkeypatch.setattr("src.business.recognition.ocr_worker.DEFAULT_SCREENSHOT_DATA_DIR", tmp_path)

    worker = OcrWorker()
    official = OfficialImportTask({"exile": ("page1.png", "page2.png")})
    regular = OcrTask(
        image="regular", hero_names=("曹操",), rois=None,
        template_name="hero_selection", threshold=0.8,
    )
    worker.official_progress.connect(
        lambda task_id, status, current, total: progress.append((status, current, total))
    )

    worker.start()
    try:
        assert worker.warmup_model(["曹操"])
        worker.submit(official)
        worker.submit(regular)
        assert official.completed.wait(1)
        assert regular.completed.wait(1)
        app.processEvents()
    finally:
        worker.shutdown()

    assert events == ["warmup", "official", "regular"]
    assert injected_engines == [engine]
    assert worker._rare_char_ocr_engine is rare_engine
    assert official.result == {
        "outcome": "official_imported",
        "summaries": [{"name": "exile", "records": 1, "reviews": 0, "pages": 2}],
    }
    assert progress[-1] == ("正在导入武将放逐数据（1/1）", 1, 1)


def test_ocr_worker_keeps_default_roi_reference_independent_of_template(monkeypatch) -> None:
    recognizer_inits: list[tuple[int, int]] = []

    class FakeTemplateManager:
        is_loaded = True
        reference_size = (1920, 1080)

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        def __init__(self, hero_names, page_type, layout) -> None:
            recognizer_inits.append((layout.reference_size, page_type))

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            return []

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    result = OcrWorker()._execute(OcrTask(
        image="image", hero_names=(), rois=None, template_name="match_guide", threshold=0.8,
    ))

    assert result["outcome"] == "matched"
    assert recognizer_inits == [((2560, 1440), "match_guide")]


def test_match_guide_template_miss_can_fall_back_to_ocr(monkeypatch) -> None:
    recognized: list[object] = []

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return False, 0.35

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            recognized.append(image)
            return [{"index": 1, "name": "曹操", "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    result = OcrWorker()._execute(OcrTask(
        image="image", hero_names=("曹操",), rois=None,
        template_name="match_guide", threshold=0.8, fallback_on_template_miss=True,
    ))

    assert result["outcome"] == "matched"
    assert result["template_matched"] is False
    assert result["ocr_results"][0]["name"] == "曹操"
    assert recognized == ["image"]


def test_ocr_worker_warmup_reuses_model_for_later_recognition(monkeypatch) -> None:
    engine = object()
    recognized_engines: list[object] = []
    inference_warmups: list[object] = []

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        def __init__(self, hero_names, page_type, layout=None) -> None:
            self._ocr = None
            self.timing_ms = {}

        def ensure_engine(self):
            return getattr(self, '_ocr', None)

        def warmup(self) -> None:
            self._ocr = engine

        def warmup_inference(self) -> None:
            inference_warmups.append(self._ocr)

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            recognized_engines.append(self._ocr)
            return []

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    worker = OcrWorker()
    warmup = OcrTask(
        image=None, hero_names=(), rois=None, template_name="hero_selection",
        threshold=0.0, match_template=False, warmup=True,
    )
    recognition = OcrTask(
        image="image", hero_names=("曹操",), rois=None, template_name="match_guide",
        threshold=0.8,
    )

    assert worker._execute(warmup) == {"outcome": "warmed"}
    assert worker._execute(recognition)["outcome"] == "matched"
    assert inference_warmups == [engine]
    assert recognized_engines == [engine]


def test_ocr_worker_warmup_cancellable_between_steps(monkeypatch) -> None:
    """回归：预热在步骤间可取消——特征预热后收到停止请求则跳过推理预热并保留引擎。"""
    events: list[str] = []
    engine = object()

    class FakeRecognizer:
        def __init__(self, hero_names, page_type, layout=None) -> None:
            self._ocr = None

        def ensure_engine(self):
            events.append("ensure_engine")
            return None

        def warmup(self) -> None:
            events.append("warmup")
            self._ocr = engine
            # 模拟用户在特征预热期间关闭应用
            worker._cancel_event.set()

        def warmup_inference(self) -> None:
            events.append("warmup_inference")

        def adopt_engine(self, adopted) -> None:
            pass

        def shared_engine(self):
            return self._ocr

    monkeypatch.setattr(
        "src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer
    )

    worker = OcrWorker()
    task = OcrTask(
        image=None, hero_names=(), rois=None, template_name="hero_selection",
        threshold=0.0, match_template=False, warmup=True,
    )

    assert worker._execute(task) == {"outcome": "cancelled"}
    assert events == ["ensure_engine", "warmup"]  # 推理预热被跳过
    assert worker._ocr_engine is engine  # 已加载的引擎保留复用


def test_ocr_worker_logs_stage_timings(monkeypatch, caplog) -> None:
    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        timing_ms = {
            "model_load": 12.0,
            "name_preprocess": 2.0,
            "name_ocr": 5.0,
            "name_correction": 1.0,
        }

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            return [{"index": 1, "name": "曹操", "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    with caplog.at_level(logging.INFO, logger="src.business.recognition.ocr_worker"):
        result = OcrWorker()._execute(OcrTask(
            image="image", hero_names=("曹操",), rois=None,
            template_name="hero_selection", threshold=0.8,
        ))

    assert result["outcome"] == "matched"
    assert "OCR阶段耗时[hero_selection/" in caplog.text
    assert "outcome=matched" in caplog.text
    assert "模板置信度=0.8000" in caplog.text
    assert "策略=base_local" in caplog.text
    assert "模型初始化=12.0ms" in caplog.text
    assert "名称OCR=5.0ms" in caplog.text


def test_capture_service_returns_worker_result_to_gui_thread(monkeypatch) -> None:
    app = QApplication.instance() or QApplication([])

    class FakeTemplateManager:
        is_loaded = True
        reference_size = (2560, 1440)

        def __init__(self, *, template_name: str) -> None:
            self.template_name = template_name

        def match(self, image, threshold: float):
            return True, threshold

    class FakeRecognizer:
        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None


        def recognize(self, image):
            return [{"index": 1, "name": "曹操", "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    service = CaptureService()
    completed: list[dict] = []
    service.capture_completed.connect(completed.append)
    service._queue_capture_ocr(
        image="image",
        save_path="image.png",
        hero_names=["曹操"],
        template_name="hero_selection",
    )

    deadline = time.monotonic() + 1
    while not completed and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    service.shutdown()

    assert completed == [{
        "image": "image",
        "save_path": "image.png",
        "ocr_results": [{"index": 1, "name": "曹操", "confidence": 1.0}],
        "ocr_matched": True,
    }]


def test_retire_requests_stop_and_appends_retired(monkeypatch) -> None:
    """retire 只置停止标志并把线程交退役列表收尾，不再强杀线程（预热已分步可取消）。"""
    worker = OcrWorker()
    stop_requested: list[bool] = []
    monkeypatch.setattr(worker, "request_stop", lambda: stop_requested.append(True))
    monkeypatch.setattr(ocr_worker_module, "_RETIRED_WORKERS", [])

    worker.retire()
    worker.retire()

    assert stop_requested == [True, True]
    assert ocr_worker_module._RETIRED_WORKERS == [worker]  # 重复退役不重复入列


def test_drain_retired_workers_force_exits_on_timeout(monkeypatch) -> None:
    """退役 worker 15 秒仍未退出时兜底强杀进程，避免挂起；慢退出非故障，退出码 0。"""
    class FakeWorker:
        def isRunning(self) -> bool:
            return True

        def wait(self, _timeout_ms: int) -> bool:
            return False

    def fake_exit(code: int) -> None:
        raise RuntimeError(f"os._exit({code})")

    fake_os = types.SimpleNamespace(_exit=fake_exit)
    monkeypatch.setattr(ocr_worker_module, "os", fake_os)
    monkeypatch.setattr(ocr_worker_module, "_RETIRED_WORKERS", [FakeWorker()])

    with pytest.raises(RuntimeError, match=r"os\._exit\(0\)"):
        ocr_worker_module._drain_retired_workers()


def _make_reuse_fakes(recognized: list):
    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return True, 0.9

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None

        def recognize(self, image):
            recognized.append(image)
            return [{"index": 0, "name": "曹操", "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    return FakeTemplateManager, FakeRecognizer


def _reuse_layout() -> OcrRoiLayout:
    return OcrRoiLayout(
        reference_size=(2560, 1440),
        slots=tuple(OcrRoiSlot(name_roi=(100, 200, 300, 60)) for _ in range(8)),
    )


def test_result_reuse_skips_ocr_on_unchanged_page(monkeypatch) -> None:
    """页面指纹未变化时复用上次 OCR 结果，不再重复识别。"""
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task(image) -> OcrTask:
        return OcrTask(
            image=image, hero_names=(), rois=None, template_name="hero_selection",
            threshold=0.8, roi_layout=_reuse_layout(), allow_result_reuse=True,
        )

    worker = OcrWorker()
    image = Image.new("L", (2560, 1440), 200)
    first = worker._execute(make_task(image))
    second = worker._execute(make_task(image))

    assert len(recognized) == 1  # 第二拍未跑 OCR
    assert first["outcome"] == "matched"
    assert "skipped_ocr" not in first
    assert second["outcome"] == "matched"
    assert second["skipped_ocr"] is True
    assert second["ocr_results"] == first["ocr_results"]


def test_result_reuse_carries_template_miss_marker(monkeypatch) -> None:
    """模板未命中走兜底 OCR 时，后续复用结果同样带 template_matched=False，
    防止垃圾读数经指纹复用回流后仍被当成模板命中。"""
    from PIL import Image

    recognized: list = []
    _, FakeRecognizer = _make_reuse_fakes(recognized)

    class MissTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return False, 0.35

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", MissTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task(image) -> OcrTask:
        return OcrTask(
            image=image, hero_names=(), rois=None, template_name="match_guide",
            threshold=0.8, roi_layout=_reuse_layout(),
            fallback_on_template_miss=True, allow_result_reuse=True,
        )

    worker = OcrWorker()
    image = Image.new("L", (2560, 1440), 200)
    first = worker._execute(make_task(image))
    second = worker._execute(make_task(image))

    assert len(recognized) == 1
    assert first["template_matched"] is False
    assert second["skipped_ocr"] is True
    assert second["template_matched"] is False


def _install_pending_fakes(monkeypatch, *, template_hits: bool) -> None:
    """模板命中/未命中两档 fakes：识别结果带一个未决错法读数（西汉陈）。"""

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return (True, threshold) if template_hits else (False, 0.35)

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def adopt_engine(self, engine) -> None:
            self._ocr = engine

        def shared_engine(self):
            return self._ocr if hasattr(self, '_ocr') else None

        def recognize(self, image):
            return [{
                "index": 1, "raw_name": "西汉陈", "candidates": ["西汉陈"],
                "name": "", "resolution": "unresolved", "confidence": 0.5,
            }]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)


def _pending_entries(stats_path):
    if not stats_path.exists():
        return {}
    document = json.loads(stats_path.read_text(encoding="utf-8"))
    return document.get("entries", {})


def test_fallback_result_skips_pending_name_recording(tmp_path, monkeypatch) -> None:
    """模板未命中的兜底读数是错位 ROI 的跨页噪声，不进白名单治理数据。"""
    stats_path = tmp_path / "ocr_name_pending_stats.json"
    monkeypatch.setattr(pending_stats, "STATS_PATH", stats_path)
    _install_pending_fakes(monkeypatch, template_hits=False)

    result = OcrWorker()._execute(OcrTask(
        image="image", hero_names=("曹操",), rois=None,
        template_name="match_guide", threshold=0.8, fallback_on_template_miss=True,
    ))

    assert result["template_matched"] is False
    assert _pending_entries(stats_path) == {}


def test_template_hit_result_records_pending_names(tmp_path, monkeypatch) -> None:
    """模板真实命中时未决读数照常记录（对照：跳过由 template_matched 驱动）。"""
    stats_path = tmp_path / "ocr_name_pending_stats.json"
    monkeypatch.setattr(pending_stats, "STATS_PATH", stats_path)
    _install_pending_fakes(monkeypatch, template_hits=True)

    OcrWorker()._execute(OcrTask(
        image="image", hero_names=("曹操",), rois=None,
        template_name="match_guide", threshold=0.8, fallback_on_template_miss=True,
    ))

    entries = _pending_entries(stats_path)
    assert list(entries.keys()) == ["西汉陈"]
    assert entries["西汉陈"]["scenes"] == ["match_guide"]


def test_cancelled_task_short_circuits_worker(monkeypatch) -> None:
    """回归（VUL-B3-002）：等待方超时置位的任务出队后直接作废，不执行 _execute。

    超时放弃的任务原本滞留无界队列并持有整帧图像，排空时还会执行过期
    OCR、写 latest.json 与错法频次；置位 cancelled 后随出队短路释放。
    """
    executed: list[OcrTask] = []
    worker = OcrWorker()

    def fake_execute(task: OcrTask) -> dict:
        executed.append(task)
        return {"outcome": "matched"}

    monkeypatch.setattr(worker, "_execute", fake_execute)
    cancelled_task = OcrTask(
        image="stale-frame", hero_names=(), rois=None,
        template_name="peak_board", threshold=0.0,
    )
    cancelled_task.abandon()
    assert cancelled_task.image is None  # 弃单即释放整帧引用（不等 worker 取出）
    fresh_task = OcrTask(
        image="fresh-frame", hero_names=(), rois=None,
        template_name="peak_board", threshold=0.0,
    )
    worker._tasks.put(cancelled_task)
    worker._tasks.put(fresh_task)
    worker._tasks.put(None)  # 哨兵：run() 取到即排空退出

    worker.run()

    assert cancelled_task.result == {"outcome": "cancelled"}
    assert cancelled_task.completed.is_set()
    assert executed == [fresh_task]
    assert fresh_task.result == {"outcome": "matched"}


def test_abandoned_warmup_releases_queue_flag(monkeypatch) -> None:
    """回归（VUL-B4-002）：弃单的预热任务出队后必须放下 _warmup_queued。

    wait_warmup 超时弃单走 cancelled 短路分支，到不了 warmup_failed
    复位点；标志悬挂会让 warmup_model 恒返回 None，重新预热永久无效。
    """
    worker = OcrWorker()
    worker._warmup_queued = True  # 模拟 warmup_model 已入队
    task = OcrTask(
        image=None, hero_names=(), rois=None,
        template_name="hero_selection", threshold=0.0,
        match_template=False, warmup=True,
    )
    task.abandon()
    worker._tasks.put(task)
    worker._tasks.put(None)  # 哨兵：run() 取到即排空退出

    worker.run()

    assert task.result == {"outcome": "cancelled"}
    assert worker._warmup_queued is False
    # 标志已放下：预热可重新入队（悬挂时恒返回 None，重试永久无效）
    assert worker.warmup_model(["曹操"]) is not None


def test_abandon_during_execution_keeps_local_image_reference(tmp_path, monkeypatch) -> None:
    """回归（VUL-B3-002 审查缺口 1）：弃单与执行并发的确定性交错。

    等待方超时即置 task.image = None 释放整帧引用；恰已开始的 _execute
    依赖开头局部快照持引用跑完，不得因引用被清而中途 AttributeError。
    """
    stats_path = tmp_path / "ocr_name_pending_stats.json"
    monkeypatch.setattr(pending_stats, "STATS_PATH", stats_path)
    original_image = object()
    task = OcrTask(
        image=original_image, hero_names=(), rois=None,
        template_name="match_guide", threshold=0.8, fallback_on_template_miss=True,
    )
    received: list[object] = []
    matching = threading.Event()
    release = threading.Event()

    class SlowMatchTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            received.append(image)
            matching.set()
            assert release.wait(1), "测试编排：等待主线程弃单后放行"
            return (True, threshold)

    _install_pending_fakes(monkeypatch, template_hits=True)
    monkeypatch.setattr(
        "src.business.recognition.ocr_worker.TemplateManager", SlowMatchTemplateManager
    )
    worker = OcrWorker()
    result_box: dict[str, dict] = {}
    execution = threading.Thread(
        target=lambda: result_box.__setitem__("result", worker._execute(task)), daemon=True
    )
    execution.start()
    assert matching.wait(1)

    task.abandon()  # 执行中途弃单：释放引用并置取消
    release.set()
    execution.join(2)

    assert task.image is None
    assert received == [original_image]  # 模板匹配拿到的是快照引用，未被弃单打断
    assert result_box["result"]["outcome"] == "matched"


def test_screenshot_dir_failure_preserves_ocr_results(tmp_path, monkeypatch) -> None:
    """回归（VUL-B4-001）：调试产物写盘失败只降级告警，不连坐识别结果。

    磁盘满/目录不可写原本把已完成的识别整体丢弃成 retryable_ocr，
    连续 5 次即触发轮询暂停；降级后识别可用性与磁盘解耦。
    """
    stats_path = tmp_path / "ocr_name_pending_stats.json"
    monkeypatch.setattr(pending_stats, "STATS_PATH", stats_path)
    _install_pending_fakes(monkeypatch, template_hits=True)
    # 目录占位成普通文件：mkdir(parents=True) 抛 FileExistsError（OSError 子类）
    blocked_dir = tmp_path / "blocked_screenshot_data"
    blocked_dir.write_text("occupied", encoding="utf-8")
    monkeypatch.setattr(
        "src.business.recognition.ocr_worker.DEFAULT_SCREENSHOT_DATA_DIR", blocked_dir
    )

    result = OcrWorker()._execute(OcrTask(
        image="image", hero_names=("曹操",), rois=None,
        template_name="match_guide", threshold=0.8, fallback_on_template_miss=True,
    ))

    assert result["outcome"] == "matched"
    assert result["template_matched"] is True
    assert [item["raw_name"] for item in result["ocr_results"]] == ["西汉陈"]
    assert not stats_path.exists()  # 落盘链路整体跳过，不再写入频次


def test_result_reuse_reruns_ocr_when_page_changes(monkeypatch) -> None:
    """名条内容变化超出容差即判定页面变化，重新执行 OCR。"""
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task(image) -> OcrTask:
        return OcrTask(
            image=image, hero_names=(), rois=None, template_name="hero_selection",
            threshold=0.8, roi_layout=_reuse_layout(), allow_result_reuse=True,
        )

    worker = OcrWorker()
    worker._execute(make_task(Image.new("L", (2560, 1440), 200)))
    worker._execute(make_task(Image.new("L", (2560, 1440), 200)))
    third = worker._execute(make_task(Image.new("L", (2560, 1440), 30)))

    assert len(recognized) == 2
    assert "skipped_ocr" not in third


def test_result_reuse_opt_out_always_reruns_ocr(monkeypatch) -> None:
    """未开启 allow_result_reuse 的路径（巅峰赛/手动识别）不做结果复用。"""
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task(image) -> OcrTask:
        return OcrTask(
            image=image, hero_names=(), rois=None, template_name="hero_selection",
            threshold=0.8, roi_layout=_reuse_layout(),
        )

    worker = OcrWorker()
    image = Image.new("L", (2560, 1440), 200)
    worker._execute(make_task(image))
    worker._execute(make_task(image))

    assert len(recognized) == 2


def test_page_fingerprint_scales_roi_to_capture_resolution() -> None:
    """指纹 ROI 按参考尺寸比例缩放：不同分辨率同内容判等，未缩放位置的内容判异。"""
    import cv2
    import numpy as np

    layout = _reuse_layout()  # reference 2560×1440，ROI (100, 200, 300, 60)
    reference = np.zeros((1440, 2560), dtype=np.uint8)
    reference[200:260, 100:400] = 255

    scaled = cv2.resize(reference, (1920, 1080), interpolation=cv2.INTER_AREA)
    shifted = np.zeros((1080, 1920), dtype=np.uint8)
    shifted[200:260, 100:400] = 255  # 按参考坐标原样摆放的内容（未随分辨率缩放）

    fingerprint = OcrWorker._page_fingerprint(reference, layout)
    assert OcrWorker._fingerprints_equal(fingerprint, OcrWorker._page_fingerprint(scaled, layout))
    assert not OcrWorker._fingerprints_equal(fingerprint, OcrWorker._page_fingerprint(shifted, layout))


def test_result_reuse_at_non_reference_resolution(monkeypatch) -> None:
    """非参考分辨率截图（1920×1080）下指纹按比例缩放 ROI，正常复用而非越界崩溃。"""
    import cv2
    import numpy as np
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    # 右下名条 x=2175：不缩放直接裁 1080p 截图会越界（空裁剪 → resize 崩溃）
    layout = OcrRoiLayout(
        reference_size=(2560, 1440),
        slots=(
            OcrRoiSlot(name_roi=(100, 200, 300, 60)),
            OcrRoiSlot(name_roi=(2175, 1300, 300, 60)),
        ),
    )
    reference = np.zeros((1440, 2560), dtype=np.uint8)
    reference[200:260, 100:400] = 255
    reference[1300:1360, 2175:2475] = 255
    scaled_image = Image.fromarray(cv2.resize(reference, (1920, 1080), interpolation=cv2.INTER_AREA))

    def make_task(image) -> OcrTask:
        return OcrTask(
            image=image, hero_names=(), rois=None, template_name="hero_selection",
            threshold=0.8, roi_layout=layout, allow_result_reuse=True,
        )

    worker = OcrWorker()
    first = worker._execute(make_task(Image.fromarray(reference)))
    second = worker._execute(make_task(scaled_image))

    assert first["outcome"] == "matched"
    assert second["outcome"] == "matched"
    assert second["skipped_ocr"] is True
    assert len(recognized) == 1


def test_result_reuse_invalidated_by_hero_names_change(monkeypatch) -> None:
    """武将名单变更后即使页面未变也重新 OCR：缓存候选基于旧名单，不可复用。"""
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task(names) -> OcrTask:
        return OcrTask(
            image=Image.new("L", (2560, 1440), 200), hero_names=names, rois=None,
            template_name="hero_selection", threshold=0.8,
            roi_layout=_reuse_layout(), allow_result_reuse=True,
        )

    worker = OcrWorker()
    worker._execute(make_task(("曹操",)))
    worker._execute(make_task(("曹操",)))
    third = worker._execute(make_task(("曹操", "典韦")))

    assert len(recognized) == 2
    assert "skipped_ocr" not in third



def test_result_reuse_invalidated_by_recognizer_cache_reset(monkeypatch) -> None:
    """白名单变更（reset_recognizer_cache）后即使页面未变也重新 OCR：
    缓存结果是旧白名单下的纠错结论，同样不可复用。"""
    from PIL import Image

    recognized: list = []
    FakeTemplateManager, FakeRecognizer = _make_reuse_fakes(recognized)
    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def make_task() -> OcrTask:
        return OcrTask(
            image=Image.new("L", (2560, 1440), 200), hero_names=("曹操",), rois=None,
            template_name="hero_selection", threshold=0.8,
            roi_layout=_reuse_layout(), allow_result_reuse=True,
        )

    worker = OcrWorker()
    worker._execute(make_task())
    worker._execute(make_task())  # 同页面正常复用（对照组，证明复用路径本身未被破坏）
    worker.reset_recognizer_cache()
    third = worker._execute(make_task())

    assert len(recognized) == 2
    assert "skipped_ocr" not in third



def test_drain_retired_workers_forced_exit_uses_zero_code(monkeypatch) -> None:
    """退役 worker 15 秒未退出的兜底：慢退出非故障，退出码 0（原 1 把正常关闭伪装成失败）"""

    class _StuckWorker:
        def isRunning(self):
            return True

        def wait(self, _ms):
            return False

    exit_codes: list[int] = []
    monkeypatch.setattr(ocr_worker_module.os, "_exit", lambda code: exit_codes.append(code))
    monkeypatch.setattr(ocr_worker_module.logging, "shutdown", lambda: None)
    monkeypatch.setattr(ocr_worker_module, "_RETIRED_WORKERS", [_StuckWorker()])

    ocr_worker_module._drain_retired_workers()

    assert exit_codes == [0]


def test_official_partial_failure_detail_lists_completed_groups(monkeypatch, tmp_path) -> None:
    """整批导入部分组失败：detail 明示已生效组，不再把半生效状态报成单纯失败。"""
    from src.business.recognition.ocr_worker import OcrWorker, OfficialImportTask

    class FakeService:
        def __init__(self, ocr_engine=None, rare_char_ocr_engine=None) -> None:
            pass

        @property
        def ocr_engine(self):
            return None

        @property
        def rare_char_ocr_engine(self):
            return None

        def import_pages(self, key, paths, progress_callback, status_callback):
            if key == "peak":
                raise RuntimeError("版式校验失败")
            return {"name": key, "records": 1, "reviews": 0, "pages": len(paths)}

    monkeypatch.setattr(
        "src.business.recognition.official_data_import_service.OfficialDataImportService",
        FakeService,
    )
    worker = OcrWorker()
    task = OfficialImportTask({"2v2": ("a.png",), "peak": ("b.png",)})
    result = worker._execute_official_import(task)

    assert result["outcome"] == "official_import_failed"
    assert "版式校验失败" in result["detail"]
    assert "2v2数据 已导入生效" in result["detail"]
    assert "失败组可单独重试" in result["detail"]


def test_probe_task_results_carry_explicit_marker(monkeypatch) -> None:
    """recognize=False 的探测任务（D2 冷却期探测）：命中与拒识两个出口都带
    显式 probe 标记供轮询路由区分探测与真实命中；全程不执行 OCR。"""
    recognized: list[object] = []

    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"
        matched = True  # 类属性由用例切换，覆盖两个出口

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return self.matched, 0.9

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def recognize(self, image):
            recognized.append(image)
            return []

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def _probe() -> dict:
        return OcrWorker()._execute(OcrTask(
            image="image", hero_names=("曹操",), rois=None,
            template_name="hero_selection", threshold=0.8, recognize=False,
        ))

    FakeTemplateManager.matched = True
    hit = _probe()
    assert hit["outcome"] == "matched"
    assert hit["probe"] is True
    assert "ocr_results" not in hit  # 未走识别，无结果键

    FakeTemplateManager.matched = False
    rejected = _probe()
    assert rejected["outcome"] == "healthy_no_match"
    assert rejected["probe"] is True

    assert recognized == []  # 探测全程不触发 OCR


def test_regular_task_results_never_carry_probe_marker(monkeypatch) -> None:
    """反向守卫：recognize=True 的常规任务结果不得带 probe 标记。

    路由层（PollCoordinator._route_result）只凭 probe 标记区分「冷却期探测」与
    「真实命中」——常规命中若被误标为探测，选将命中的整套动作（进入冷却、激活
    对局任务、自动切页、灌推荐）会整体失效，而只验证探测出口的用例照样全绿。
    覆盖常规任务的全部三种出口：模板命中、模板未命中走兜底、模板未命中即拒识。
    """
    class FakeTemplateManager:
        is_loaded = True
        last_match_scale = 1.0
        last_match_strategy = "base_local"
        matched = True  # 类属性由用例切换

        def __init__(self, *, template_name: str) -> None:
            pass

        def match(self, image, threshold: float):
            return self.matched, 0.9

    class FakeRecognizer:
        timing_ms = {}

        def __init__(self, hero_names, page_type, layout) -> None:
            pass

        def shared_engine(self):
            return None

        def recognize(self, image):
            return [{"index": 1, "name": "曹操", "confidence": 1.0}]

        @staticmethod
        def save_results(results, path, page_type="wujiang_select") -> None:
            return None

    monkeypatch.setattr("src.business.recognition.ocr_worker.TemplateManager", FakeTemplateManager)
    monkeypatch.setattr("src.business.recognition.ocr_worker.GeneralRecognizer", FakeRecognizer)

    def _run(**overrides) -> dict:
        task_kwargs = dict(
            image="image", hero_names=("曹操",), rois=None,
            template_name="hero_selection", threshold=0.8, recognize=True,
        )
        task_kwargs.update(overrides)
        return OcrWorker()._execute(OcrTask(**task_kwargs))

    FakeTemplateManager.matched = True
    hit = _run()
    FakeTemplateManager.matched = False
    fallback = _run(fallback_on_template_miss=True)
    rejected = _run()

    assert [result["outcome"] for result in (hit, fallback, rejected)] == [
        "matched", "matched", "healthy_no_match"]
    assert all("probe" not in result for result in (hit, fallback, rejected))
    assert "ocr_results" in hit and "ocr_results" in fallback
    assert fallback["template_matched"] is False
