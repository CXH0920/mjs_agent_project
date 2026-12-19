# -*- coding: utf-8 -*-
"""状态栏服务状态 chips：模拟器 ADB 与 OCR 轮询的常驻状态胶囊（批次6步骤3，自 MainWindow 抽取）。

点击 chip 默认发出 emulator_config_requested，由主窗口连接到打开模拟器配置的动作；
唯一例外是轮询处于闲置暂停态时点击发出 poll_resume_requested（点击即恢复轮询）。
全局消息文本与业务进度条在 progress_reporter.ProgressReporter，与本部件互不覆盖。
第三枚是知识库长任务胶囊：平时隐藏，运行中/失败保留时出现，点击发出 maintenance_clicked。
"""

from __future__ import annotations

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget

_EMULATOR_STYLES = {
    "unconfigured": ("模拟器：未配置", "#777", "#ececec"),
    "disconnected": ("模拟器：ADB 未连接", "#777", "#ececec"),
    "connecting": ("模拟器：正在连接…", "#8a5a00", "#fff3cd"),
    "connected": ("模拟器：ADB 已连接", "#176b36", "#e4f5e8"),
    "offline": ("模拟器：设备离线", "#a12622", "#fde8e8"),
}
_POLL_STYLES = {
    "stopped": ("OCR轮询：未启用", "#777", "#ececec"),
    "running": ("OCR轮询：运行中", "#176b36", "#e4f5e8"),
    "backing_off": ("OCR轮询：恢复中", "#8a5a00", "#fff3cd"),
    "cooldown": ("OCR轮询：冷却中", "#165a9e", "#e7f1fd"),
    "paused": ("OCR轮询：已暂停", "#a12622", "#fde8e8"),
    # 闲置暂停是待机而非故障，用中性灰与故障暂停（红）区分
    "idle_paused": ("OCR轮询：闲置暂停", "#4a5568", "#e2e6ea"),
}
# 知识库长任务胶囊：文案由维护页给出（任务名 · 计时），这里只管配色
_MAINTENANCE_STYLES = {"running": ("#165a9e", "#e7f1fd"), "failed": ("#a12622", "#fde8e8")}


class StatusChips(QWidget):
    """模拟器 ADB / OCR 轮询两个常驻状态胶囊（点击请求打开模拟器配置），
    以及知识库长任务胶囊（运行中与失败保留时才出现，点击回知识库维护页）。"""

    emulator_config_requested = Signal()
    poll_resume_requested = Signal()
    maintenance_clicked = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self._poll_state = "stopped"
        self._emulator_label = QLabel()
        self._emulator_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._emulator_label.mousePressEvent = lambda _: self.emulator_config_requested.emit()
        self._poll_label = QLabel()
        self._poll_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._poll_label.mousePressEvent = lambda _: self._on_poll_clicked()
        # 知识库长任务：平时隐藏，不占状态栏位置
        self._maintenance_state = "idle"
        self._maintenance_label = QLabel()
        self._maintenance_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self._maintenance_label.mousePressEvent = lambda _: self._on_maintenance_clicked()
        self._maintenance_label.hide()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        layout.addWidget(self._emulator_label)
        layout.addWidget(self._poll_label)
        layout.addWidget(self._maintenance_label)

    def _on_poll_clicked(self) -> None:
        """闲置暂停态点击即恢复轮询，其余状态点击打开模拟器配置。"""
        if self._poll_state == "idle_paused":
            self.poll_resume_requested.emit()
        else:
            self.emulator_config_requested.emit()

    def _on_maintenance_clicked(self) -> None:
        """点击回到知识库维护页；失败提示随之收起（用户已知情，结果留在执行历史里）。"""
        self.maintenance_clicked.emit()
        if self._maintenance_state == "failed":
            self.set_maintenance_state("idle", "")

    @property
    def emulator_label(self) -> QLabel:
        return self._emulator_label

    @property
    def poll_label(self) -> QLabel:
        return self._poll_label

    @property
    def maintenance_label(self) -> QLabel:
        return self._maintenance_label

    def set_maintenance_state(self, state: str, text: str) -> None:
        """知识库长任务胶囊：running 蓝、failed 红（保留到下次任务或用户点击）、idle 隐藏。"""
        self._maintenance_state = state if state in _MAINTENANCE_STYLES else "idle"
        if state not in _MAINTENANCE_STYLES:
            self._maintenance_label.hide()
            return
        color, background = _MAINTENANCE_STYLES[state]
        self._apply_chip(self._maintenance_label, text, color, background,
                         "点击回到「知识库维护」查看进度或执行日志")
        self._maintenance_label.show()

    def set_emulator_state(self, state: str, detail: str = "") -> None:
        """渲染不受业务进度覆盖的常驻 ADB 状态。"""
        text, color, background = _EMULATOR_STYLES.get(state, _EMULATOR_STYLES["disconnected"])
        self._apply_chip(self._emulator_label, text, color, background, detail)

    def set_poll_state(self, state: str, detail: str = "") -> None:
        """渲染不受业务进度覆盖的常驻 OCR 轮询状态。"""
        self._poll_state = state
        text, color, background = _POLL_STYLES.get(state, _POLL_STYLES["stopped"])
        self._apply_chip(self._poll_label, text, color, background, detail)

    @staticmethod
    def _apply_chip(label: QLabel, text: str, color: str,
                    background: str, detail: str) -> None:
        """状态栏彩色胶囊 chip 的统一渲染（模拟器/轮询两组状态共用）。"""
        label.setText(text)
        label.setToolTip(detail or "点击打开模拟器配置")
        label.setStyleSheet(
            f"color: {color}; background-color: {background}; padding: 3px 8px; "
            "border-radius: 8px; font-weight: bold;"
        )
