"""pytest 配置：将项目根目录加入 sys.path，统一使用 `from src.xxx` 导入模式"""

import atexit
import faulthandler
import logging
import os
import sys
import time
from pathlib import Path

import pytest
import pytest_timeout

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

# Qt 离屏渲染统一在 conftest 收口（conftest 先于所有测试模块导入），
# 各测试文件无需再各自 setdefault
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.business.recognition import ocr_worker as _ocr_worker_module
from src.ocr import character_feature_repository
from src.rag import retriever as _rag_retriever_module
from src.scraper.ai import rag_prompt

# 注销生产环境的退役 worker 进程退出钩子。该钩子在 xdist worker 子进程退出时会
# 因 QThread 未及时结束而调用 os._exit(1) 杀掉整个进程，导致 xdist 报
# "node down: Not properly terminated" 并把该进程上正在运行的测试记为失败。
# 测试进程无需该兜底，提前注销即可。
atexit.unregister(_ocr_worker_module._drain_retired_workers)

# pytest-timeout 的 thread 方法把超时线程栈写到 pytest 终端，而 xdist worker 被
# 强杀（node down）时该输出随缓冲丢失，CI 上只能看到用例名看不到卡在哪一行。
# 把栈同时写入每个 worker 独立的日志文件（.tmp_test/timeout_dumps/pytest-timeout-<pid>.log），
# CI 末尾统一 cat 出来即可定位卡死点。dump 与 pytest 临时文件同收 .tmp_test，不再污染 logs/。
_PROJECT_ROOT = Path(__file__).resolve().parent.parent
# pyproject 的 --basetemp=.tmp_test/pytest-tmp：pathlib.mkdir 默认不建父级，CI 全新
# checkout 时 .tmp_test 不在仓库里，xdist sessionstart 会直接 INTERNALERROR（2026-10-04
# Actions 实证）。conftest 先于 sessionstart 导入，在此兜底建父目录；xdist 各 worker
# 重复执行幂等无害。
(_PROJECT_ROOT / ".tmp_test").mkdir(parents=True, exist_ok=True)
_TIMEOUT_DUMP_DIR = Path(
    os.environ.get("MJS_TIMEOUT_DUMP_DIR") or (_PROJECT_ROOT / ".tmp_test" / "timeout_dumps")
)
_TIMEOUT_DUMP_HANDLE = None
_orig_dump_stacks = pytest_timeout.dump_stacks


def _prune_stale_timeout_dumps(keep_days: int = 7) -> None:
    """清理超期转储；转储是诊断辅助，清理失败静默（不构成失败）。"""
    cutoff = time.time() - keep_days * 86400
    try:
        for path in _TIMEOUT_DUMP_DIR.glob("pytest-timeout-*.log"):
            try:
                if path.stat().st_mtime < cutoff:
                    path.unlink()
            except OSError:
                pass
    except OSError:
        pass


# xdist 下每个 worker 导入 conftest 时各清一次，幂等无害
_prune_stale_timeout_dumps()


def _dump_stacks_to_file(terminal) -> None:
    global _TIMEOUT_DUMP_HANDLE
    try:
        if _TIMEOUT_DUMP_HANDLE is None:
            _TIMEOUT_DUMP_DIR.mkdir(parents=True, exist_ok=True)
            _TIMEOUT_DUMP_HANDLE = open(
                _TIMEOUT_DUMP_DIR / f"pytest-timeout-{os.getpid()}.log",
                "a", encoding="utf-8",
            )
        faulthandler.dump_traceback(file=_TIMEOUT_DUMP_HANDLE)
    except OSError:
        pass
    _orig_dump_stacks(terminal)


pytest_timeout.dump_stacks = _dump_stacks_to_file


@pytest.fixture(autouse=True)
def _disable_user_character_cache(monkeypatch) -> None:
    """测试默认禁用汉字特征用户层缓存，避免动态构建写入仓库 data/ 目录。"""
    monkeypatch.setattr(character_feature_repository, "USER_CHARACTER_FEATURE_CACHE", None)


@pytest.fixture(autouse=True)
def _isolate_api_profiles_file(tmp_path, monkeypatch) -> None:
    """测试默认把 api_profiles.json 默认路径指向 tmp，保证任何 patch 失效也
    不会写真实用户配置（2026-09-30 事故：profiles 域拆分期间 patch 目标与
    值副本绑定脱节，无参 save_api_profiles 覆盖了真实档案）。需要写默认路径
    的测试显式传 path 或自行 patch；本 fixture 是兜底而非替代。"""
    from src.config import profiles as config_profiles

    monkeypatch.setattr(
        config_profiles, "DEFAULT_PROFILES_FILE", tmp_path / "api_profiles.json"
    )


@pytest.fixture(autouse=True)
def _isolate_task_ledger(tmp_path, monkeypatch) -> None:
    """测试默认把任务台账指向 tmp：fetch 系用例触发 _on_finished 时会写台账，
    不隔离则测试运行持续污染真实 logs/task_results.jsonl（2026-10-04 实证）。"""
    from src.config import task_ledger

    monkeypatch.setattr(task_ledger, "LEDGER_PATH", tmp_path / "task_results.jsonl")


@pytest.fixture(autouse=True)
def _clear_ocr_retired_workers() -> None:
    """每个测试后从退役列表移除已结束的 worker；仍在运行的必须保留。

    _RETIRED_WORKERS 是 shutdown 超时转退役、线程尚未退出的 QThread 唯一的
    保活引用，直接 clear() 会令对象在线程运行中被 GC 析构，原生层访问已释放
    内存直接杀死测试进程（xdist 报 node down: Not properly terminated，
    2026-09-16 CI 实证；最小复现为运行中 QThread 零引用后退出码 127）。
    仍在运行的保留下次 teardown 再清，届时线程早已退出，析构安全。
    """
    _ocr_worker_module._RETIRED_WORKERS[:] = [
        w for w in _ocr_worker_module._RETIRED_WORKERS if not w.isRunning()
    ]


@pytest.fixture(autouse=True)
def _reset_rag_degraded_reason() -> None:
    """每个测试前清空 rag_prompt.degraded_reason 模块全局。

    CI 精简环境缺 RAG 依赖，走真实现的用例（如 test_build_guide_prompt）会把
    ModuleNotFoundError 写入该全局且不消费；残留被同 xdist worker 后续生成循环
    用例的 _report_rag_degradation 消费后多打一行降级提示，击穿
    test_generation_loops 的 stdout 逐字符断言（时绿时红，取决于调度）。
    """
    rag_prompt.degraded_reason = None


@pytest.fixture(autouse=True)
def _reset_index_rebuild_state() -> None:
    """每个测试前复位「向量索引重建期间检索让路」的状态（src.rag.retriever 模块全局）。

    用例用桩运行器启动索引重建后不一定走收尾（任务「仍在进行」的用例即结束），
    残留的「重建中」会让同 xdist worker 后续用例的检索一律被拒（时绿时红，取决于调度）。
    """
    _rag_retriever_module._INDEX_CLIENTS.clear()
    _rag_retriever_module._INDEX_REBUILDING = False


@pytest.fixture(autouse=True)
def _cleanup_root_logging_handlers():
    """每个测试后移除测试期间新增的 root logger handler（只移除，不 close）。

    走真实现的用例（如 test_browser_mode_does_not_require_api_key 调
    ai_batch.main）会执行 setup_logging：往 root 挂绑定当时 sys.stdout 的
    队列化控制台 handler 并启动后台消费线程，且用后不恢复。handler 留存
    则后台线程持续消费后续用例日志、异步写已轮转的 stdout 流，撞坏
    pytest fd 级捕获层（GBK 字节 UnicodeDecodeError），此后同进程全部
    用例 setup/teardown 双 ERROR（2026-10-26 全量 4045 errors 事故；
    队列化控制台 handler 自 79fc4a0 引入，此前同步 handler 无后台线程
    故不显）。

    只 removeHandler 不调 handler.close()：close（含 listener.stop 的
    线程 join）在 2026-10-26 全量实证会令数十用例后的 UI 用例稳定
    access violation（test_shared_ui_components 2/2 崩溃；remove-only
    同日 2137 passed 全绿）。remove 后 handler 不再收到日志，队列线程
    转入空闲等待、无 stdout 写入，级联源即消除；每处 setup_logging
    泄漏一个空闲线程，测试进程内可忽略。快照对比而非按标记清理：
    不依赖 src 私有常量，也能兜住任何未来测试新增的 root handler。
    """
    root = logging.getLogger()
    saved = root.handlers[:]
    yield
    for handler in root.handlers[:]:
        if handler not in saved:
            root.removeHandler(handler)


@pytest.fixture(autouse=True)
def _fail_on_real_modal(monkeypatch) -> None:
    """测试中禁止真实模态弹窗：QMessageBox 静态便捷方法内部 exec() 在无头环境
    永久阻塞，xdist worker 被 pytest-timeout 强杀（node down）后失败记在任意
    恰好泵事件的无关用例头上（2026-10-09 Actions #178/#179 连续实证：泄露线程
    滞留的"建议失败"弹窗跨测试投递）。守卫把阻塞转为立即报错并指名调用点；
    需要弹窗行为的用例自行 monkeypatch 覆盖本守卫（撤销为 LIFO，互不干扰）。
    滞留队列的跨测试投递发生在 Qt 事件层，此处抛出的异常经 PySide6 事件循环
    打印而非令用例失败，但足以消解 60 秒僵死并留下根因线索。
    """
    from PySide6.QtWidgets import QMessageBox

    def _blocked(name: str):
        def _raise(*args, **kwargs):
            raise AssertionError(
                f"测试触发真实模态弹窗 QMessageBox.{name}（无头环境会永久阻塞），"
                "请在用例内 monkeypatch 替身")
        return _raise

    for name in ("warning", "critical", "information", "question", "about"):
        monkeypatch.setattr(QMessageBox, name, _blocked(name))


@pytest.fixture(scope="session")
def qapp():
    """session 级 QApplication：整个测试进程仅创建一次，新测试直接以参数注入。

    取代各文件自定义的 _app() 样板（存量测试不强制迁移，两者共享同一实例）。
    """
    from PySide6.QtWidgets import QApplication

    app = QApplication.instance() or QApplication([])
    yield app
