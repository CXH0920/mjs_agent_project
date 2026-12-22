# -*- coding: utf-8 -*-
"""SuggestController 的进程退出收口：建议线程在途时关闭 / 退出不崩溃。

控制器与对话框的交互用例在 tests/test_index_refinement_dialog.py（该文件约定不启真线程）；
这里需要真实线程验证进程的退出码。
"""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap
from types import SimpleNamespace

from src.business.rag import suggest_controller as sc_module
from src.config.env import PROJECT_ROOT


def test_drain_live_workers_force_exits_when_thread_outlives_timeout(monkeypatch) -> None:
    """进程退出前建议线程 15 秒仍未结束：兜底强杀进程避免挂起；慢退出非故障，退出码 0（同 OCR worker）。"""
    cancelled: list[int] = []

    class StuckWorker:
        def cancel(self) -> None:
            cancelled.append(1)

        def isRunning(self) -> bool:
            return True

        def wait(self, _timeout_ms: int) -> bool:
            return False

    exits: list[int] = []
    monkeypatch.setattr(sc_module, "LIVE_WORKERS", {StuckWorker()})
    monkeypatch.setattr(sc_module, "os", SimpleNamespace(_exit=exits.append))
    monkeypatch.setattr(sc_module.logging, "shutdown", lambda: None)  # 真关会摘掉后续用例的日志 handler

    sc_module._drain_live_workers()

    assert cancelled == [1] and exits == [0]


def test_process_exits_cleanly_after_close_with_suggestion_in_flight() -> None:
    """建议请求进行中关闭精化窗口、随后进程退出：等线程结束再退出——退出码 0，不出现
    「QThread: Destroyed while thread is still running」；取消后剩余的块不再发起请求。"""
    script = textwrap.dedent("""
        import atexit, sys, time
        from PySide6.QtWidgets import QApplication
        app = QApplication([])
        calls = []
        atexit.register(lambda: print("requests:", len(calls), flush=True))  # 先登记：晚于模块的收口执行
        from src.business.rag import suggest_controller as sc

        def slow_suggest(block, generator):
            calls.append(block)
            time.sleep(2)  # 模拟一次进行中的请求：取消不打断，等它返回
            return None

        sc.suggest_one = slow_suggest

        class Generator:
            def cancel(self):
                pass  # 同 AIBatchGenerator.cancel：只置标志

            def close(self):
                pass

        controller = sc.SuggestController()
        controller.start(["块一", "块二"], Generator())
        time.sleep(0.5)
        controller.cancel_and_shutdown()  # 精化窗口关闭路径：等 1 秒，仍在运行则转入持有列表
        assert len(controller._zombies) == 1
        sys.exit(0)
    """)
    proc = subprocess.run(
        [sys.executable, "-c", script], cwd=PROJECT_ROOT, timeout=60,
        env={**os.environ, "QT_QPA_PLATFORM": "offscreen"},
        capture_output=True, text=True, encoding="utf-8", errors="replace")

    assert proc.returncode == 0, proc.stderr
    assert "Destroyed while thread is still running" not in proc.stderr
    assert "requests: 1" in proc.stdout  # 关闭后第二块没有再发起
