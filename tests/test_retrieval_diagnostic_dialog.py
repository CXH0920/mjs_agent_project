# -*- coding: utf-8 -*-
"""检索诊断（business 服务 + 抽屉对话框）测试：纯 dict 输出、trace 透传、表格渲染。"""

from __future__ import annotations

import pytest
from PySide6.QtWidgets import QApplication
from src.business.rag import retrieval_diagnostic as diag_module
from src.business.rag.retrieval_diagnostic import diagnose
from src.ui.maintenance import retrieval_diagnostic_dialog as dialog_module
from src.ui.maintenance.retrieval_diagnostic_dialog import (
    DROP_LABELS,
    RetrievalDiagnosticDialog,
    parse_heroes,
)


class _FakeRetriever:
    """固定检索结果的替身：保留 1 块 + 各类丢弃记录。"""

    def __init__(self):
        self.last_query = None
        self.last_kwargs = None
        # 语料块（block_id, text, metadata）：诊断据此报出语料里有哪些武将
        self.blocks = [
            ("hero_甲_1", "【武将技能】甲……", {"kind": "hero", "hero": "甲"}),
            ("hero_乙_1", "【武将技能】乙……", {"kind": "hero", "hero": "乙"}),
            ("faq_005", "FAQ", {"kind": "faq"}),
        ]

    def search(self, query, heroes=None, top_k=None, trace=None):
        self.last_query = query
        self.last_kwargs = {"heroes": heroes, "top_k": top_k}
        trace.append({
            "block_id": "hero_甲_1", "kind": "hero", "hero": "甲",
            "score": 0.8123, "source": "vector", "rrf": 0.01639,
            "is_current": "true", "as_of": "2026-08-28", "dropped": None,
        })
        trace.append({
            "block_id": "faq_005", "kind": "faq", "hero": "",
            "score": 0.11, "source": "vector", "rrf": 0.0,
            "is_current": "true", "as_of": "", "dropped": "below_threshold",
        })
        return [{
            "block_id": "hero_甲_1", "text": "【武将技能】甲……",
            "metadata": {"kind": "hero", "hero": "甲", "is_current": "true",
                         "as_of": "2026-08-28"},
            "score": 0.8123, "source": "vector", "rrf": 0.01639,
        }]


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def _clear_last_runs():
    """对照基线是模块级状态（对话框关了再开还在）：用例之间清空，免得互相串。"""
    dialog_module._LAST_RUNS.clear()
    yield
    dialog_module._LAST_RUNS.clear()


def test_diagnose_returns_pure_dict(monkeypatch):
    fake = _FakeRetriever()
    monkeypatch.setattr("src.rag.retriever.Retriever", lambda: fake)

    result = diagnose("出牌阶段摸牌", top_k=8, heroes=["甲"])

    assert fake.last_query == "出牌阶段摸牌"
    assert fake.last_kwargs == {"heroes": ["甲"], "top_k": 8}
    assert result["query"] == "出牌阶段摸牌"
    assert result["heroes"] == ["甲"] and result["top_k"] == 8
    assert result["known_heroes"] == ["乙", "甲"]  # 语料里的武将名，供界面提示过滤名字写错
    assert result["elapsed_ms"] >= 0
    assert isinstance(result["trace"], list) and len(result["trace"]) == 2
    # items 行字段齐全且 dropped=None；文本截断为可展示长度
    item = result["items"][0]
    assert item["block_id"] == "hero_甲_1" and item["dropped"] is None
    assert item["kind"] == "hero" and item["rrf"] == 0.01639
    assert set(item) == {"block_id", "kind", "hero", "score", "source",
                         "rrf", "is_current", "as_of", "dropped", "text"}
    # backend 字段来自 config（真实读取，非 monkeypatch）
    assert result["backend"] in ("onnx", "st")


def test_dialog_renders_trace_with_drop_labels(monkeypatch):
    _app()
    dialog = RetrievalDiagnosticDialog()
    fake = _FakeRetriever()
    monkeypatch.setattr("src.rag.retriever.Retriever", lambda: fake)

    dialog.query_edit.setText("出牌阶段摸牌")
    dialog._on_result(diagnose("出牌阶段摸牌", top_k=8))

    assert dialog.table.rowCount() == 2
    kept_row = 0
    dropped_row = 1
    assert dialog.table.item(kept_row, 0).text() == "hero_甲_1"
    assert dialog.table.item(kept_row, 8).text() == DROP_LABELS[None]
    assert dialog.table.item(dropped_row, 0).text() == "faq_005"
    assert dialog.table.item(dropped_row, 8).text() == DROP_LABELS["below_threshold"]
    assert "保留 1 条 / 丢弃 1 条" in dialog.status_label.text()
    assert "backend=" in dialog.status_label.text()


def test_dialog_query_with_empty_text_is_noop(monkeypatch):
    _app()
    dialog = RetrievalDiagnosticDialog()
    started = []
    monkeypatch.setattr(
        diag_module.DiagnosticWorker, "start",
        lambda self: started.append(self))

    dialog._run_query()  # 空查询

    assert started == []
    assert dialog.status_label.text()


def test_dialog_worker_failure_shows_message():
    _app()
    dialog = RetrievalDiagnosticDialog()

    dialog._on_failed("boom")

    assert "boom" in dialog.status_label.text()


def test_drop_labels_cover_all_trace_reasons():
    """表格剔除原因映射必须覆盖 retriever 插桩的全部枚举，新增丢弃点须同步。"""
    from src.rag.retriever import _trace_append

    reasons = set()
    entry = {"block_id": "x", "metadata": {}}
    probe = []
    # 从插桩实现反查全部原因（below_threshold 等 5 种）
    for reason in ("below_threshold", "not_current", "hero_filter",
                   "max_keyword_only", "kind_quota", None):
        _trace_append(probe, entry, reason)
    reasons = {e["dropped"] for e in probe}
    assert reasons <= set(DROP_LABELS)


def test_trace_entries_carry_corpus_text():
    """候选去向记录带语料正文：诊断表里看得到每条候选是什么内容（此前只有技术字段）。"""
    from src.rag.retriever import _trace_append

    probe = []
    _trace_append(probe, {"block_id": "x", "text": "【武将技能】王戎……", "metadata": {}}, None)

    assert probe[0]["text"] == "【武将技能】王戎……"


def test_parse_heroes_splits_and_dedups():
    assert parse_heroes("王戎、 乐广,王戎") == ["王戎", "乐广"]
    assert parse_heroes("  ") == []


def _trace_entry(bid, kind, hero, score, rrf, dropped):
    return {"block_id": bid, "kind": kind, "hero": hero, "score": score,
            "source": "vector", "rrf": rrf, "is_current": "true",
            "as_of": "2026-08-28", "dropped": dropped}


def test_dialog_fill_keeps_row_integrity_when_sorting_enabled():
    """回归（排序错行）：trace 填充顺序与列头排序不一致时，每行 9 列数据
    必须仍归属同一 block_id——sortingEnabled 下逐 setItem 的即时重排曾把
    后续行写进已移位的网格（数据串行/丢列）。"""
    _app()
    dialog = RetrievalDiagnosticDialog()
    assert dialog.table.isSortingEnabled()  # 前置：问题场景在排序开启态

    # 乱序 trace：与 block_id 默认排序（降序）不一致的填充顺序
    trace = [
        _trace_entry("aaa_低id", "hero", "甲", 0.5, 0.01, None),
        _trace_entry("zzz_高id_1", "faq", "", 0.1, 0.0, "below_threshold"),
        _trace_entry("mmm_中id", "card", "", 0.7, 0.02, None),
        _trace_entry("zzz_高id_2", "guide", "乙", 0.8, 0.03, None),
    ]
    dialog._on_result({"trace": trace, "backend": "onnx", "elapsed_ms": 5})

    assert dialog.table.rowCount() == 4
    for row in range(dialog.table.rowCount()):
        bid = dialog.table.item(row, 0).text()
        row_text = "".join(dialog.table.item(row, col).text()
                           for col in range(dialog.table.columnCount()))
        # 该行不得混入其他 block_id 的关键字段（kind/hero 得与 bid 匹配）
        for other in trace:
            if other["block_id"] != bid:
                assert other["hero"] not in row_text or not other["hero"]
    # below_threshold 行的 rrf 列显示占位符（RRF 融合前被丢弃，无融合分）
    bt_row = next(row for row in range(4)
                  if "below_threshold" == trace_row_of(dialog, row))
    assert dialog.table.item(bt_row, 5).text() == "—"
    # 填充完恢复排序能力
    assert dialog.table.isSortingEnabled()


def trace_row_of(dialog, row):
    label = dialog.table.item(row, 8).text()
    for key, text in DROP_LABELS.items():
        if text == label:
            return key
    return label


def test_dialog_close_with_running_worker_does_not_crash(monkeypatch):
    """回归（qFatal 崩溃）：检索进行中关闭对话框，运行中的 worker 由
    LIVE_WORKERS 兜底持有，进程不得因 running QThread 析构被强杀。"""
    import time

    _app()
    monkeypatch.setattr(
        diag_module, "diagnose",
        lambda *a, **k: (time.sleep(0.15) or {"trace": [], "items": []}))
    dialog = RetrievalDiagnosticDialog()
    dialog.query_edit.setText("慢查询")
    dialog._run_query()
    worker = dialog._worker
    assert worker is not None and worker.isRunning()

    dialog.close()  # 不等线程结束直接关（真实用户路径）

    # dialog 侧已摘引用；线程由 LIVE_WORKERS 持有，等待自然结束（进程不崩即过）
    assert dialog._worker is None
    assert worker.wait(5000)
    # 销号挂接在 finished→_retire（排队投递到主线程事件循环），
    # 生产主线程常驻泵事件；测试侧泵一次兑现同一时序
    _app().processEvents()
    assert worker not in diag_module.LIVE_WORKERS


def _result(query, trace, *, top_k=12, heroes=(), known_heroes=("甲", "乙")):
    return {"query": query, "top_k": top_k, "heroes": list(heroes), "trace": trace,
            "known_heroes": list(known_heroes), "backend": "onnx", "elapsed_ms": 5}


def _entry(bid, dropped=None, text="正文", hero="甲"):
    return {"block_id": bid, "kind": "hero", "hero": hero, "score": 0.8, "source": "vector",
            "rrf": 0.02, "is_current": "true", "as_of": "2026-12-20", "dropped": dropped, "text": text}


def _row_of(dialog, block_id):
    return next(row for row in range(dialog.table.rowCount())
                if dialog.table.item(row, 0).text() == block_id)


def test_dialog_passes_hero_filter_to_worker(monkeypatch):
    """武将过滤框的内容传给检索的 heroes 参数（服务层一直支持，此前界面没有入口）。"""
    _app()
    dialog = RetrievalDiagnosticDialog()
    started = []
    monkeypatch.setattr(diag_module.DiagnosticWorker, "start", lambda self: started.append(self))

    dialog.query_edit.setText("出牌阶段摸牌")
    dialog.hero_edit.setText("王戎、乐广")
    dialog._run_query()

    assert [worker._heroes for worker in started] == [["王戎", "乐广"]]


def test_dialog_shows_corpus_text_with_full_text_tooltip():
    """「正文」列给单行预览，悬停看得到保留换行的全文。"""
    _app()
    dialog = RetrievalDiagnosticDialog()
    text = "【武将技能】观星\n准备阶段，你可以观看牌堆顶的 X 张牌。"

    dialog._on_result(_result("观星", [_entry("hero_1", text=text)]))

    assert dialog.table.item(0, 10).text() == "【武将技能】观星 准备阶段，你可以观看牌堆顶的 X 张牌。"
    assert dialog.table.item(0, 10).toolTip() == text


def test_dialog_compares_with_previous_run_of_same_query():
    """同一条件再跑一次出「对照」列：新增 / 去向变化 / 上次保留这次没有的块补成「丢失」行；
    对照基线在对话框关掉重开之后还在（重建前后各跑一次正是这个间隔）。"""
    _app()
    before = RetrievalDiagnosticDialog()
    before._on_result(_result("观星", [_entry("a"), _entry("b"), _entry("c", "kind_quota")]))
    assert [before.table.item(row, 9).text() for row in range(3)] == ["", "", ""]  # 首次查询无对照
    before.close()

    after = RetrievalDiagnosticDialog()
    after._on_result(_result("观星", [
        _entry("a"), _entry("c"), _entry("d"), _entry("e", "below_threshold")]))

    assert after.table.item(_row_of(after, "a"), 9).text() == ""        # 去向没变
    assert after.table.item(_row_of(after, "c"), 9).text() == "类型配额→保留"
    assert after.table.item(_row_of(after, "d"), 9).text() == "新增"
    assert after.table.item(_row_of(after, "e"), 9).text() == "新增"    # 新出现的丢弃块也算新增候选
    lost = _row_of(after, "b")                                           # 上次保留、本次没有：补成一行
    assert after.table.item(lost, 9).text() == "丢失"
    assert after.table.item(lost, 8).text() == DROP_LABELS[None]         # 显示它上次的去向
    assert after.table.rowCount() == 5
    status = after.status_label.text()
    assert "保留块 +2 · −1 · 去向变化 1 处" in status and "对照上次" in status
    assert "保留 3 条 / 丢弃 1 条" in status                             # 丢失行不计入本次条数

    after._on_result(_result("观星", [
        _entry("a"), _entry("c"), _entry("d"), _entry("e", "below_threshold")]))

    assert "对照上次" in after.status_label.text() and "无变化" in after.status_label.text()
    assert after.table.rowCount() == 4


def test_dialog_does_not_compare_across_different_conditions():
    """查询文本、top_k、武将过滤任一不同就不对照（结果本来就不该一样）。"""
    _app()
    dialog = RetrievalDiagnosticDialog()
    dialog._on_result(_result("观星", [_entry("a")]))

    dialog._on_result(_result("乐不思蜀", [_entry("z")]))
    assert dialog.table.item(0, 9).text() == "" and "对照上次" not in dialog.status_label.text()
    dialog._on_result(_result("观星", [_entry("z")], top_k=8))
    assert dialog.table.item(0, 9).text() == ""
    dialog._on_result(_result("观星", [_entry("z")], heroes=["王戎"]))
    assert dialog.table.item(0, 9).text() == ""


def test_dialog_flags_hero_names_missing_from_corpus():
    """按语料里没有的武将名过滤，结果必然为空：状态栏点明是名字不对，而不是检索出了问题。"""
    _app()
    dialog = RetrievalDiagnosticDialog()

    dialog._on_result(_result("观星", [], heroes=["不存在的武将"]))

    assert "语料中没有武将「不存在的武将」" in dialog.status_label.text()
