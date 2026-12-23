# -*- coding: utf-8 -*-
"""主窗口对话框开启器集合（审计 G1 切片 4.2a）。

从 MainWindow 拆出：10 个对话框入口、3 个采集入口与对话框后处理回调。
仅持有窗口引用，沿窗口既有属性访问共享服务与工作区面板（与组合根解包
约定一致，见 main_window.__init__），不引入新的抽象层；确认框与 toast
以窗口为父级，呈现与拆分前一致。
"""

from __future__ import annotations

import logging

from PySide6.QtWidgets import QDialog, QMessageBox
from src.config.version import app_version
from src.ui.configuration.faction_color_dialog import FactionColorDialog
from src.ui.configuration.settings_dialog import SettingsDialog
from src.ui.data_admin.baike_ignore_manager_dialog import BaikeIgnoreManagerDialog
from src.ui.data_admin.card_sync_dialog import CardSyncDialog
from src.ui.data_admin.data_management_dialog import DataManagementDialog
from src.ui.data_admin.official_data_import_dialog import OfficialDataImportDialog
from src.ui.library.fetch_dialog import HeroFetchDialog
from src.ui.shared.widgets import show_toast

logger = logging.getLogger(__name__)


class DialogCoordinator:
    """MainWindow 的对话框/采集入口编排；菜单回调与面板信号统一落到这里。"""

    def __init__(self, window) -> None:
        self._window = window
        self._data_error: str | None = None
        # 窗口未显示（启动画面仍置顶）时挂起的加载失败告警，由主窗显示后补弹
        self._load_failed_warning_pending = False
        # 同场景挂起的失效关联确认（数据加载侧的问题提示统一收本类，主窗字段不膨胀）
        self._pending_missing_references: list | None = None
        # 历次向导实例都登记（向导关闭不销毁对象，修复任务后台跑完是既有语义）；
        # 应用退出时逐个终止其修复子进程，防孤儿进程继续写 data/
        self._onboarding_dialogs: list = []

    # ────────────────────────────────────────────────
    # 对话框
    # ────────────────────────────────────────────────

    def open_settings(self) -> None:
        """打开 API 配置对话框"""
        SettingsDialog(parent=self._window).exec()

    def open_emulator_config(self) -> None:
        """打开模拟器配置对话框"""
        from src.business.emulator.emulator_config_coordinator import persist_emulator_env_config
        from src.config.env import get_emulator_config
        from src.ui.configuration.emulator_config_dialog import EmulatorConfigDialog

        w = self._window
        config = get_emulator_config()
        dialog = EmulatorConfigDialog(
            config,
            capture_service=w._capture_service,
            ocr_service=w._ocr_service,
            parent=w,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        new_config = dialog.get_config()

        # 保存到 config.env（键集与序列化细节在协调器模块）
        persist_emulator_env_config(new_config)

        # 更新服务配置
        w._capture_service.update_config(new_config)
        w._ocr_service.update_config(new_config)

        # 只有 ADB 已连接且配置启用轮询时才启动
        w._poll_coordinator.sync_with_connection()

        w._reporter.show_message("模拟器配置已更新")

    def open_faction_colors(self) -> None:
        """打开势力配色配置页。"""
        w = self._window
        dialog = FactionColorDialog(parent=w)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        from src.ui.shared.faction_colors import reload_faction_colors

        reload_faction_colors()
        w._recommendation.refresh_faction_colors()
        w._match_guide.refresh_faction_colors()
        w._reporter.show_message("势力配色已更新")

    def open_whitelist_config(self) -> None:
        """打开白名单配置页（错法观察 + 用户层确定性纠错对维护）。"""
        from src.ui.configuration.whitelist_config_dialog import WhitelistConfigDialog

        w = self._window
        hero_names = [hero.name for hero in w._data.heroes.list_heroes()]
        dialog = WhitelistConfigDialog(
            hero_names,
            reset_ocr_cache=w._capture_service.reset_ocr_recognizer_cache,
            parent=w,
        )
        dialog.exec()

    def open_data_management(self) -> None:
        """打开攻略与相性数据的批量清空入口。"""
        w = self._window
        dialog = DataManagementDialog(
            w._data.guides,
            w._data.synergies,
            lambda: w._guide_service.is_busy or w._synergy_service.is_busy,
            w,
        )
        dialog.data_cleared.connect(self._on_data_cleared)
        dialog.exec()

    def open_backup_restore(self) -> None:
        """打开备份恢复入口（此前 data/backups/ 只有产生方、无任何消费界面）。"""
        w = self._window
        from src.ui.data_admin.backup_restore_dialog import BackupRestoreDialog

        dialog = BackupRestoreDialog(
            lambda: w._guide_service.is_busy or w._synergy_service.is_busy,
            w,
        )
        dialog.restored.connect(self._on_backup_restored)
        dialog.exec()

    def _on_backup_restored(self, target_key: str) -> None:
        """恢复落盘后按数据类型走与导入/清空一致的刷新链。"""
        w = self._window
        if target_key == "combos":
            w._combo_manager.load()
            w._hero_browser.refresh_synergies()
        else:
            # heroes/guides/synergies：全量重载会顺带重新校验失效关联
            w._reload_data()
            w._update_status()
        w._reporter.show_message("已从备份恢复数据")

    def _on_data_cleared(self, guides_cleared: bool, synergies_cleared: bool) -> None:
        """刷新清空数据后受影响的页面与统计。"""
        w = self._window
        if guides_cleared:
            w._hero_browser.reload_data()
        if synergies_cleared:
            w._hero_browser.refresh_synergies()
            w._recommendation.refresh_synergies()
        w._update_status()
        w._reporter.show_message("数据已清空并完成备份")

    def open_card_sync(self) -> None:
        """打开卡牌百科更新对话框并自动触发一次官网检查。"""
        w = self._window
        points = w._services.card_points_repository
        points.load()
        dialog = CardSyncDialog(
            w._card_sync_service,
            w._card_repository,
            points.list_card_names(),
            parent=w,
        )
        dialog.exec()
        applied = dialog.applied_count
        dialog.deleteLater()
        if applied:
            w._reporter.show_event_message(
                f"卡牌官网同步已应用 {applied} 张，建议在知识库维护重建卡牌语料。"
            )

    def open_baike_ignore_manager(self) -> None:
        """打开百科忽略名单管理（全局兜底入口，不依赖 diff 对话框可达）。"""
        w = self._window
        BaikeIgnoreManagerDialog(
            w,
            announcement_service=w._services.announcement_service,
            card_sync_service=w._card_sync_service,
        ).exec()

    def open_combos_import(self) -> None:
        """打开实战配队导入对话框"""
        from src.ui.data_admin.combos_import_dialog import CombosImportDialog

        # 按武将页签的选择器数据源：复用应用级共享武将管理器
        dialog = CombosImportDialog(self._window._data.heroes, parent=self._window)
        dialog.combos_imported.connect(self._on_combos_imported)
        dialog.exec()

    def _on_combos_imported(self, count: int) -> None:
        """导入完成后刷新共享 combos 数据与相性视图。"""
        w = self._window
        w._combo_manager.load()
        w._hero_browser.refresh_synergies()
        show_toast(w, f"实战配队已导入 {count} 条，相性板块与选将推荐已更新。", duration=4000)

    def open_official_data_import(self) -> None:
        """打开官方 2v2、巅峰赛与武将放逐榜单导入窗口（图片识别 / 官网接口）。"""
        w = self._window
        dialog = OfficialDataImportDialog(
            w._capture_service, w._services.official_api_import_service, w,
        )
        dialog.recommendation_indexes_stale.connect(
            w._recommendation.mark_recommendation_indexes_stale
        )
        poll_was_active = w._ocr_service.poll_state not in {"stopped", "paused"}
        if poll_was_active:
            w._ocr_service.stop_poll()
        try:
            dialog.exec()
        finally:
            if poll_was_active:
                w._poll_coordinator.sync_with_connection()

    def show_about(self) -> None:
        """显示关于对话框"""
        QMessageBox.about(
            self._window, "关于 名将杀 Agent",
            f"名将杀 Agent v{app_version()}\n\n"
            "名将杀桌面辅助工具\n"
            "面向名将杀手游的轻度玩家\n\n"
            "技术栈: PySide6 + Pydantic + httpx\n"
            "数据来源: 游戏官网 + 多供应商 LLM（API 档案可配置）"
        )

    def open_onboarding(self) -> None:
        """打开首启向导；关闭后按连接状态恢复轮询（同 open_emulator_config 收尾）。

        外层保护（spec_onboarding R1）：向导自身异常不得演变为应用启动失败
        （主入口 try 会直接退出）或菜单回调崩溃——记日志 + 告警后照常收尾。
        """
        from src.ui.app.onboarding_dialog import OnboardingDialog

        try:
            dialog = OnboardingDialog(self._window)
            self._onboarding_dialogs.append(dialog)
            dialog.exec()
        except Exception:
            logger.exception("首启向导异常，已跳过引导")
            QMessageBox.warning(
                self._window, "首启引导",
                "首启引导出现问题，已跳过。可稍后从 帮助 → 重看首启引导 重新打开。")
        self._window._poll_coordinator.sync_with_connection()

    def shutdown_onboarding_fixes(self) -> None:
        """应用退出收尾：终止首启向导仍在运行的一键修复子进程。

        修复子进程由向导私有的 ScriptRunner 持有，不在 shutdown_fetch_services
        协议内；不终止会在应用退出后孤儿化并继续写 data/（P2-2）。
        """
        for dialog in self._onboarding_dialogs:
            dialog.shutdown_fix_task()

    def note_load_failed(self, message: str) -> None:
        """数据加载失败：留 _data_error 标记并按需弹告警（自 MainWindow._load_data 外移，
        弹窗与标记同源；首启向导段 1 读该标记作数据行"加载失败"态）。

        窗口未显示（置顶启动画面未撤）时只标记不弹——模态框会被盖住表现为
        启动假死（第一轮 P2-3），由主窗显示后经 show_pending_load_failed 补弹；
        标记始终立即写入，向导段 1 三态判定不受挂起影响。
        """
        self._data_error = message
        self._load_failed_warning_pending = not self._window.isVisible()
        if not self._load_failed_warning_pending:
            self._show_load_failed_warning(message)

    def _show_load_failed_warning(self, message: str) -> None:
        QMessageBox.warning(
            self._window, "数据加载失败",
            f"无法加载数据文件:\n{message}"
            "\n\n请确保 data/ 目录下存在 heroes.json 文件。"
        )

    def show_pending_load_failed(self) -> None:
        """主窗显示后补弹挂起的加载失败告警；无挂起则无操作（幂等可重入）。"""
        if self._load_failed_warning_pending:
            self._load_failed_warning_pending = False
            self._show_load_failed_warning(self._data_error or "")

    def note_missing_references_pending(self, missing: list) -> None:
        """记录窗口显示前发现的失效关联，等主窗显示后补弹确认。"""
        self._pending_missing_references = missing

    def take_missing_references_pending(self) -> list | None:
        """取走挂起的失效关联（取后清空，供幂等补弹）。"""
        pending, self._pending_missing_references = self._pending_missing_references, None
        return pending

    def clear_data_error(self) -> None:
        """数据重新加载前清除旧失败标记与挂起的告警。"""
        self._data_error = None
        self._load_failed_warning_pending = False

    # ────────────────────────────────────────────────
    # 采集入口（委托给 HeroFetchService）
    # ────────────────────────────────────────────────

    def request_fetch_all(self) -> None:
        """请求全量采集"""
        reply = QMessageBox.question(
            self._window,
            "确认操作",
            "是否全量获取武将数据？\n此操作将从官网重新采集所有武将信息。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._window._fetch_service.fetch_all()

    def request_fetch_incremental(self) -> None:
        """请求增量采集"""
        reply = QMessageBox.question(
            self._window,
            "确认操作",
            "是否增量获取武将数据？\n仅爬取本地还未拥有的武将并追加写入。",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            self._window._fetch_service.fetch_incremental()

    def request_fetch_specific(self) -> None:
        """请求指定采集：弹出选择对话框，选中后委托给 service"""
        dialog = HeroFetchDialog(self._window._data.heroes, parent=self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return

        if dialog.selected_ids:
            self._window._fetch_service.fetch_specific(dialog.selected_ids)
