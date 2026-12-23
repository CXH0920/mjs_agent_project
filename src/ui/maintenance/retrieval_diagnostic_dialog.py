# -*- coding: utf-8 -*-
"""检索诊断抽屉：输入查询 → 后台检索 → 表格呈现每条候选的得分、去向与正文。

定位语料/索引变动前后的检索行为差异（G5）：同一条件（查询 / top_k / 武将过滤）的
上一次结果在程序运行期间留作基线，重建后再跑一次即出「对照」列——新增 / 丢失 /
保留与丢弃之间的转变。只读工具，不改任何数据。
"""
from __future__ import annotations

import re
import time

from PySide6.QtCore import Qt
from PySide6.QtGui import QBrush, QColor
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QHBoxLayout,
    QHeaderView,
    QLabel,
    QLineEdit,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
)
from src.business.rag.retrieval_diagnostic import DiagnosticWorker
from src.ui.shared.style import DANGER, MUTED_TEXT, ROLE_PRIMARY, SUCCESS, WARNING, set_ui_role

# trace.dropped 的枚举值 → 展示词（与 src/rag/retriever.py 的插桩点一一对应）
DROP_LABELS = {
    None: "保留",
    "below_threshold": "向量分低于阈值",
    "not_current": "非当前版本",
    "hero_filter": "武将过滤",
    "max_keyword_only": "纯关键词超限",
    "kind_quota": "类型配额",
}

_COLUMNS = ["block_id", "类型", "武将", "得分", "来源", "rrf",
            "当前版", "as_of", "剔除原因", "对照", "正文"]
_COL_COMPARE, _COL_TEXT = 9, 10

_TOP_K_CHOICES = [5, 8, 12, 20]

# 同一查询条件（查询文本, top_k, 武将过滤）的上一次结果：程序运行期间保留，对话框关了再开还在。
# 重建语料/索引要几分钟且期间诊断不可用，「重建前后各跑一次」必然跨一次对话框开关
_LAST_RUNS: dict[tuple, dict] = {}

_HERO_SPLIT_RE = re.compile(r"[、,，\s]+")


def parse_heroes(text: str) -> list[str]:
    """武将过滤框的文本 → 武将名列表（顿号 / 逗号 / 空白分隔，去重保序）；空串 = 不限。"""
    heroes: list[str] = []
    for name in _HERO_SPLIT_RE.split(text.strip()):
        if name and name not in heroes:
            heroes.append(name)
    return heroes


def _run_key(result: dict) -> tuple:
    return (result.get("query", ""), result.get("top_k"), tuple(result.get("heroes") or ()))


def _outcome_text(dropped) -> str:
    return DROP_LABELS.get(dropped, str(dropped))


def compare_runs(baseline: list[dict] | None, trace: list[dict]) -> tuple[dict[str, str], list[dict]]:
    """本次结果对照上一次：返回 (block_id → 对照说明, 上次有而本次没有的块)。

    对照说明只给有变化的块：新增 / 保留→某原因 / 某原因→保留 / 某原因→另一原因，
    去向没变的块不在其中。没有基线（首次查询）时两者皆空。
    """
    if not baseline:
        return {}, []
    previous = {entry.get("block_id"): entry for entry in baseline}
    changes: dict[str, str] = {}
    for entry in trace:
        before = previous.get(entry.get("block_id"))
        if before is None:
            changes[entry.get("block_id")] = "新增"
        elif before.get("dropped") != entry.get("dropped"):
            changes[entry.get("block_id")] = "%s→%s" % (
                _outcome_text(before.get("dropped")), _outcome_text(entry.get("dropped")))
    current = {entry.get("block_id") for entry in trace}
    return changes, [entry for entry in baseline if entry.get("block_id") not in current]


def summarize_comparison(changes: dict[str, str], trace: list[dict], lost: list[dict]) -> str:
    """对照汇总：保留块的增减与去向变化的块数（明细见「对照」列）；没有变化返回空串。"""
    if not changes and not lost:
        return ""
    kept_now = {entry.get("block_id") for entry in trace if entry.get("dropped") is None}
    gained = sum(1 for block_id in changes if block_id in kept_now)
    gone = sum(1 for entry in lost if entry.get("dropped") is None)
    gone += sum(1 for text in changes.values() if text.startswith("保留→"))
    parts = [f"保留块 +{gained} · −{gone}"]
    flipped = sum(1 for text in changes.values() if text != "新增")
    if flipped:
        parts.append(f"去向变化 {flipped} 处")
    return " · ".join(parts)


def _compare_tone(was_kept: bool, is_kept: bool) -> str:
    """对照说明的着色：变成保留为绿，不再保留为红，其余（丢弃原因之间变化）为黄。"""
    if is_kept and not was_kept:
        return SUCCESS
    if was_kept and not is_kept:
        return DANGER
    return WARNING


class RetrievalDiagnosticDialog(QDialog):
    """检索诊断：查询行（查询 / 武将过滤 / top_k）+ 候选去向表 + 状态栏（backend / 耗时 / 条数 / 对照）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("检索诊断")
        self.resize(1180, 640)
        self._worker: DiagnosticWorker | None = None

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        query_row = QHBoxLayout()
        self.query_edit = QLineEdit()
        self.query_edit.setPlaceholderText("输入查询文本，回车或点击「检索」")
        self.query_edit.returnPressed.connect(self._run_query)
        query_row.addWidget(self.query_edit, 1)
        self.hero_edit = QLineEdit()
        self.hero_edit.setPlaceholderText("武将过滤（多个用、分隔）")
        self.hero_edit.setMinimumWidth(210)
        self.hero_edit.returnPressed.connect(self._run_query)
        query_row.addWidget(self.hero_edit)
        self.top_k_box = QComboBox()
        for value in _TOP_K_CHOICES:
            self.top_k_box.addItem(str(value), value)
        self.top_k_box.setCurrentIndex(_TOP_K_CHOICES.index(12))
        query_row.addWidget(QLabel("top_k"))
        query_row.addWidget(self.top_k_box)
        self.run_button = QPushButton("检索")
        set_ui_role(self.run_button, ROLE_PRIMARY)
        self.run_button.clicked.connect(self._run_query)
        query_row.addWidget(self.run_button)
        layout.addLayout(query_row)

        self.table = QTableWidget(0, len(_COLUMNS))
        self.table.setHorizontalHeaderLabels(_COLUMNS)
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        # 正文列放整段语料（单行预览，放不下由视图省略）：不能按内容宽度，否则一行撑满
        header.setSectionResizeMode(_COL_TEXT, QHeaderView.ResizeMode.Stretch)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table, 1)

        self.status_label = QLabel("输入查询开始诊断（首次检索需加载编码器，稍候）")
        self.status_label.setObjectName("scriptLogMeta")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

    # ---------------------------------------------------------------
    # 检索执行（后台线程）与结果渲染
    # ---------------------------------------------------------------
    def _run_query(self) -> None:
        query = self.query_edit.text().strip()
        if not query or self._worker is not None:
            return
        self.run_button.setEnabled(False)
        self.status_label.setText("检索中……（首次运行需加载编码器与语料）")
        top_k = self.top_k_box.currentData()
        self._worker = DiagnosticWorker(query, top_k=top_k, heroes=parse_heroes(self.hero_edit.text()))
        self._worker.result_ready.connect(self._on_result)
        self._worker.failed.connect(self._on_failed)
        self._worker.finished.connect(self._on_worker_finished)
        # 自回收：dialog 先销毁（断开全部以其为 receiver 的连接）时，
        # finished→deleteLater 仍保证 worker 释放
        self._worker.finished.connect(self._worker.deleteLater)
        self._worker.start()

    def _on_result(self, result: dict) -> None:
        trace = list(result.get("trace") or [])
        key = _run_key(result)
        baseline = _LAST_RUNS.get(key)
        previous_trace = baseline["trace"] if baseline else None
        changes, lost = compare_runs(previous_trace, trace)
        kept_before = {entry.get("block_id"): entry.get("dropped") is None for entry in previous_trace or []}
        _LAST_RUNS[key] = {"at": time.strftime("%H:%M"), "trace": trace}
        # 上次保留、本次没有的块补在表尾：否则「保留块变少」在表里无从看到
        rows = trace + lost
        # sortingEnabled 下逐 setItem 会即时重排并错位后续按坐标写入
        # （Qt 文档明示须填充期间禁用排序），填完再恢复点击列头排序能力
        self.table.setSortingEnabled(False)
        self.table.setRowCount(len(rows))
        kept = 0
        for row_idx, entry in enumerate(rows):
            lost_row = row_idx >= len(trace)
            dropped = entry.get("dropped")
            kept += not lost_row and dropped is None
            # below_threshold 候选在 RRF 融合前就被丢弃，无融合分——
            # 显示占位符而不是误导性的 0.00000
            rrf_text = "—" if dropped == "below_threshold" \
                else f"{entry.get('rrf', 0.0):.5f}"
            compare = "丢失" if lost_row else changes.get(entry.get("block_id"), "")
            text = str(entry.get("text") or "")
            values = [
                str(entry.get("block_id", "")),
                str(entry.get("kind", "")),
                str(entry.get("hero", "")),
                f"{entry.get('score', 0.0):.3f}",
                str(entry.get("source", "")),
                rrf_text,
                "是" if entry.get("is_current", "true") != "false" else "否",
                str(entry.get("as_of", "")),
                _outcome_text(dropped),
                compare,
                " ".join(text.split()),
            ]
            for col_idx, value in enumerate(values):
                item = QTableWidgetItem(value)
                if col_idx == 3:
                    item.setData(Qt.ItemDataRole.EditRole, float(values[3]))
                elif col_idx == 5 and rrf_text != "—":
                    item.setData(Qt.ItemDataRole.EditRole, float(rrf_text))
                if lost_row:
                    item.setForeground(QBrush(QColor(MUTED_TEXT)))  # 不是本次结果，弱化显示
                elif col_idx == _COL_TEXT and text:
                    item.setToolTip(text)  # 单行预览看不全的，悬停看保留换行的全文
                elif col_idx == _COL_COMPARE and compare:
                    tone = _compare_tone(kept_before.get(entry.get("block_id"), False), dropped is None)
                    item.setForeground(QBrush(QColor(tone)))
                self.table.setItem(row_idx, col_idx, item)
        self.table.setSortingEnabled(True)
        status = (f"backend={result.get('backend', '?')}  "
                  f"耗时 {result.get('elapsed_ms', 0)}ms  "
                  f"保留 {kept} 条 / 丢弃 {len(trace) - kept} 条")
        known = set(result.get("known_heroes") or [])
        unknown = [name for name in result.get("heroes") or [] if name not in known]
        if known and unknown:
            status += f" ｜ 语料中没有武将「{'」「'.join(unknown)}」：按这些名字过滤不会命中任何块"
        if baseline is not None:
            summary = summarize_comparison(changes, trace, lost)
            status += f" ｜ 对照上次（{baseline['at']}）：" + (summary or "无变化")
        self.status_label.setText(status)

    def _on_failed(self, message: str) -> None:
        self.status_label.setText(f"检索失败：{message}")

    def _on_worker_finished(self) -> None:
        # 释放仅靠引用；回收统一走 finished→deleteLater（见 _run_query）
        self._worker = None
        self.run_button.setEnabled(True)

    def closeEvent(self, event) -> None:  # noqa: N802 — Qt 命名
        # 只摘引用、不 deleteLater：仍在运行的线程由 LIVE_WORKERS 兜底持有，
        # 结束后经 finished→deleteLater 自回收。此处若 wait 超时后强删，
        # running QThread 析构是 qFatal（Qt6 实证），dialog 先走会拉崩进程
        worker, self._worker = self._worker, None
        if worker is not None:
            worker.wait(2000)
        super().closeEvent(event)
