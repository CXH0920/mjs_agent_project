# -*- coding: utf-8 -*-
"""元规则维护·文档状态页签（audit，第二轮第 15 批审查拆分）。

从 RuleDocPanel 拆出：audit_rule_doc.py 输出的汇总计数与 ERROR/WARN 问题
明细渲染收敛到本页签。脚本由宿主执行，结果经 apply_audit_result(ok, summary)
注入（ok=False 表示脚本崩溃/启动失败，无业务产物）；明细中的「数据段一致性」
问题提供「去同步」按钮，经 sync_requested 信号由宿主切到数据段差异页签。
首次结果到达前只显示中性空态（含「开始检查」入口，经 check_requested 交宿主
走与「刷新状态」相同的串行检查），结果区一律隐藏。
"""

from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QFrame,
    QHeaderView,
    QPushButton,
    QTableWidget,
    QTableWidgetItem,
    QVBoxLayout,
    QWidget,
)
from src.business.rag import rule_doc_service as rds
from src.ui.shared.style import ROLE_SECONDARY, TONE_INFO, TONE_SUCCESS, TONE_WARNING, set_ui_role
from src.ui.shared.widgets import EmptyState, NoticeBanner


class AuditTab(QWidget):
    """「文档状态」页签：audit 汇总计数 + 问题明细（B1）。"""

    sync_requested = Signal()
    check_requested = Signal()  # 空态「开始检查」：宿主走与「刷新状态」相同的串行检查

    def __init__(self, root: Path, parent=None):
        super().__init__(parent)
        self._root = root
        self._counts = {"ERROR": 0, "WARN": 0, "INFO": 0}
        self._has_result = False  # 是否渲染过至少一次 audit 结果（空态文案据此切换）
        self._checking = False    # 本页签发起的检查进行中
        self._busy = False        # 宿主有脚本在跑（见 set_busy）
        self._build_ui()

    @property
    def counts(self) -> dict[str, int]:
        """最近一次 audit 的 ERROR/WARN/INFO 计数（宿主下一步建议与角标用）。"""
        return self._counts

    # ---------------------------------------------------------------
    # UI 构建
    # ---------------------------------------------------------------
    def _build_ui(self) -> None:
        card = QFrame()
        card.setObjectName("panelCardSurface")
        layout = QVBoxLayout(card)
        self._banner = NoticeBanner("文档校验", "", TONE_INFO, self)
        self._table = QTableWidget(0, 3)
        self._table.setHorizontalHeaderLabels(["级别", "数量", "说明"])
        self._table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.Stretch)
        self._table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        layout.addWidget(self._banner)
        layout.addWidget(self._table)
        self._empty_label = EmptyState("尚未检查文档", "检查文档校验与数据段一致性，只出报告，不改动母本。")
        self._check_button = QPushButton("开始检查")
        self._check_button.clicked.connect(self.check_requested.emit)
        self._empty_label.add_action(self._check_button)
        layout.addWidget(self._empty_label)
        self._detail_table = QTableWidget(0, 3)
        self._detail_table.setHorizontalHeaderLabels(["级别", "问题", "建议动作"])
        self._detail_table.horizontalHeader().setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        self._detail_table.horizontalHeader().setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        self._detail_table.horizontalHeader().setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self._detail_table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self._detail_table.setSelectionBehavior(QTableWidget.SelectionBehavior.SelectRows)
        self._detail_table.setShowGrid(False)
        self._detail_table.verticalHeader().setVisible(False)
        layout.addWidget(self._detail_table)
        self._detail_empty = EmptyState("无问题明细", "未发现错误或警告。")
        layout.addWidget(self._detail_empty)
        # 首次结果到达前结果区一律隐藏：绿色横幅 + 空表头 + 「通过」空态会拼出
        # 一张「已检查且通过」的假象
        for widget in (self._banner, self._table, self._detail_table, self._detail_empty):
            widget.hide()

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.addWidget(card)

    def set_checking(self, checking: bool) -> None:
        """检查进行中的空态反馈：禁用按钮防重复点击（再点只会弹「已有任务运行中」）。"""
        self._checking = checking
        self._sync_check_button()
        if not self._has_result:
            self._empty_label.title_label.setText("正在检查文档…" if checking else "尚未检查文档")

    def set_busy(self, busy: bool) -> None:
        """宿主有脚本在跑：「开始检查」置灰（任务期间它只会弹「已有任务运行中」）。

        忙碌态记下来重算，而不是就地置灰：检查结束的回调会把按钮恢复可用，就地置灰
        会在串行检查的后半段（差异同步还在跑）被盖回去（同 ProposalTab.set_busy）。
        """
        self._busy = busy
        self._sync_check_button()

    def _sync_check_button(self) -> None:
        self._check_button.setEnabled(not self._checking and not self._busy)

    # ---------------------------------------------------------------
    # 结果渲染（脚本由宿主执行）
    # ---------------------------------------------------------------
    def apply_audit_result(self, ok: bool, summary: str) -> None:
        """渲染一次 audit 结果；ok=False（崩溃/启动失败）时标注未完成，表格保持上次结果。"""
        self.set_checking(False)
        if not ok:
            # 脚本崩溃/启动失败时无汇总行可解析，空清单会被渲染成
            # 「文档校验通过」+ 角标清零；显式标注未完成
            self._banner.set_tone(TONE_WARNING)
            self._banner.message_label.setText("文档校验未完成（脚本异常退出，见日志）")
            self._banner.message_label.setVisible(True)
            self._banner.setVisible(True)
            if not self._has_result:
                # 从未拿到过结果：空态仍写「尚未检查」会与未完成横幅自相矛盾
                self._empty_label.title_label.setText("检查未完成")
            return
        issues = rds.parse_audit_output(summary)
        counts = rds.audit_issue_counts(issues)
        self._counts = counts
        self._has_result = True
        self._table.setRowCount(3)
        for i, level in enumerate(("ERROR", "WARN", "INFO")):
            self._table.setItem(i, 0, QTableWidgetItem(level))
            self._table.setItem(i, 1, QTableWidgetItem(str(counts[level])))
            self._table.setItem(i, 2, QTableWidgetItem(""))
        self._empty_label.setVisible(False)
        self._table.setVisible(True)
        self._detail_table.setVisible(True)
        # B1 问题明细：ERROR/WARN 逐条 + 建议动作
        detail_rows = [it for it in issues if it["level"] in ("ERROR", "WARN")]
        self._detail_table.setRowCount(len(detail_rows))
        for row, it in enumerate(detail_rows):
            self._detail_table.setItem(row, 0, QTableWidgetItem(it["level"]))
            self._detail_table.setItem(row, 1, QTableWidgetItem(it["message"]))
            if "数据段一致性" in it["message"]:
                button = QPushButton("去同步")
                set_ui_role(button, ROLE_SECONDARY)
                button.clicked.connect(self.sync_requested.emit)
                self._detail_table.setCellWidget(row, 2, button)
        self._detail_empty.setVisible(not detail_rows)
        if counts["ERROR"] or counts["WARN"]:
            self._banner.set_tone(TONE_WARNING)
            self._banner.message_label.setText(
                f"存在 {counts['ERROR'] + counts['WARN']} 个 ERROR/WARN，见下方明细")
        else:
            self._banner.set_tone(TONE_SUCCESS)
            self._banner.message_label.setText("文档校验通过")
        self._banner.setVisible(True)
        self._banner.message_label.setVisible(True)
