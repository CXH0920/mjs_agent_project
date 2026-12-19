"""攻略和相性生成的 UI 工作流。"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QDialog, QMessageBox, QWidget
from src.business.ai_cost import estimate_generation_cost
from src.business.fetching.guide_fetch_service import GuideFetchService
from src.business.fetching.synergy_fetch_service import SynergyFetchService
from src.business.rag.corpus_freshness import rag_generation_enabled, stale_summary
from src.ui.generation.backend_choose_dialog import BackendChooseDialog
from src.ui.generation.guide_fetch_dialog import GuideFetchDialog
from src.ui.generation.guide_progress_dialog import GuideProgressDialog
from src.ui.generation.synergy_combos_dialog import SynergyCombosDialog
from src.ui.generation.synergy_pair_dialog import SynergyPairDialog
from src.ui.generation.synergy_refresh_dialog import SynergyRefreshDialog
from src.ui.generation.synergy_single_dialog import SynergySingleDialog
from src.ui.shared.chinese_translator import install_details_button_translator

if TYPE_CHECKING:
    from src.data.combo_manager import ComboManager
    from src.data.guide_manager import GuideManager
    from src.data.hero_manager import HeroManager
    from src.data.synergy_manager import SynergyManager


class AiGenerationWorkflow(QObject):
    """编排 AI 任务所需的选择、确认、进度展示和完成处理。"""

    status_changed = Signal(str)
    guides_changed = Signal()
    synergies_changed = Signal()

    def __init__(
        self,
        hero_manager: HeroManager,
        guide_manager: GuideManager,
        synergy_manager: SynergyManager,
        guide_service: GuideFetchService,
        synergy_service: SynergyFetchService,
        combo_manager: ComboManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self._hero_manager = hero_manager
        self._guide_manager = guide_manager
        self._synergy_manager = synergy_manager
        self._guide_service = guide_service
        self._synergy_service = synergy_service
        self._combo_manager = combo_manager
        self._window = parent
        self._guide_progress_dialog: GuideProgressDialog | None = None
        self._synergy_progress_dialog: GuideProgressDialog | None = None
        self._connect_services()

    def set_window(self, window) -> None:
        """更新弹窗/对话框归属的主窗口引用（组合根挂载阶段调用）。"""
        self._window = window

    def _connect_services(self) -> None:
        self._guide_service.status_changed.connect(self.status_changed)
        self._guide_service.fetch_completed.connect(self._on_guide_completed)
        self._guide_service.cancelled.connect(self._on_guide_cancelled)
        self._guide_service.error_occurred.connect(self._on_guide_error)
        self._guide_service.progress_output.connect(self._on_guide_progress)
        self._guide_service.progress_value.connect(self._on_guide_progress_value)

        self._synergy_service.status_changed.connect(self.status_changed)
        self._synergy_service.fetch_completed.connect(self._on_synergy_completed)
        self._synergy_service.cancelled.connect(self._on_synergy_cancelled)
        self._synergy_service.error_occurred.connect(self._on_synergy_error)
        self._synergy_service.progress_output.connect(self._on_synergy_progress)
        self._synergy_service.progress_value.connect(self._on_synergy_progress_value)
        self._synergy_service.reload_finished.connect(self._on_synergy_reload_finished)
        self._synergy_service.reload_failed.connect(self._on_synergy_reload_failed)

    def request_guide_all(self) -> None:
        heroes = self._require_heroes()
        if not heroes:
            return
        self._start_guide_generation(heroes, "all", "全量攻略生成", self._guide_service.fetch_all)

    def request_guide_incremental(self) -> None:
        heroes = self._require_heroes()
        if not heroes:
            return
        existing_ids = {guide.hero_id for guide in self._guide_manager.list_guides()}
        missing = [hero for hero in heroes if hero.get("id") not in existing_ids]
        if not missing:
            self.status_changed.emit("所有武将已有攻略，无需生成")
            return
        self._start_guide_generation(
            missing,
            "incremental",
            "增量攻略生成",
            self._guide_service.fetch_incremental,
        )

    def request_guide_specific(self) -> None:
        dialog = GuideFetchDialog(
            self._hero_manager,
            self._guide_manager,
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_heroes:
            return
        self._start_guide_generation(
            dialog.selected_heroes,
            "specific",
            "指定攻略生成",
            self._guide_service.fetch_specific,
        )

    def request_synergy_pair(self) -> None:
        if not self._require_heroes():
            return
        dialog = SynergyPairDialog(
            self._hero_manager,
            self._synergy_manager,
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_pairs:
            return

        pairs = dialog.selected_pairs
        estimation = estimate_generation_cost(len(pairs), "synergy")
        estimation["estimate_kind"] = "synergy"
        choice = self._choose_backend("相性配对生成", estimation)
        if choice is None:
            return
        backend, use_rag = choice
        self._start_synergy_generation(
            len(pairs),
            "相性配对生成进度",
            lambda: self._synergy_service.fetch_pairs_list(
                pairs,
                backend=backend,
                # 清单含已存在的落后对，必须 --update 才不会被跳过
                overwrite=True,
                use_rag=use_rag,
            ),
            use_rag=use_rag,
        )

    def request_synergy_refresh(self) -> None:
        """落后相性刷新：勾选已有但落后于武将资料的配对，批量重新生成。"""
        if not self._require_heroes():
            return
        dialog = SynergyRefreshDialog(
            self._hero_manager,
            self._synergy_manager,
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_pairs:
            return

        pairs = dialog.selected_pairs
        estimation = estimate_generation_cost(len(pairs), "synergy")
        estimation["estimate_kind"] = "synergy"
        choice = self._choose_backend("落后相性刷新", estimation)
        if choice is None:
            return
        backend, use_rag = choice
        self._start_synergy_generation(
            len(pairs),
            "落后相性刷新进度",
            lambda: self._synergy_service.fetch_pairs_list(
                pairs,
                backend=backend,
                # 刷新对象均为已存在记录，必须 --update 才会被重新生成
                overwrite=True,
                use_rag=use_rag,
            ),
            use_rag=use_rag,
        )

    def request_synergy_single(self) -> None:
        all_heroes = self._require_heroes()
        if not all_heroes:
            return
        dialog = SynergySingleDialog(self._hero_manager, parent=self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_hero:
            return

        pair_count = len(all_heroes) - 1
        estimation = estimate_generation_cost(pair_count, "synergy")
        estimation["estimate_kind"] = "synergy"
        choice = self._choose_backend("选定武将相性生成", estimation)
        if choice is None:
            return
        backend, use_rag = choice
        self._start_synergy_generation(
            pair_count,
            "选定武将相性生成进度",
            lambda: self._synergy_service.fetch_single(
                dialog.selected_hero,
                all_heroes,
                backend=backend,
                use_rag=use_rag,
            ),
            use_rag=use_rag,
        )

    def request_synergy_combos(self) -> None:
        """实战配队批量生成：按武将/评级/座次/生成状态筛选 combos 配对清单。"""
        if not self._require_heroes():
            return
        dialog = SynergyCombosDialog(
            self._hero_manager,
            self._synergy_manager,
            combo_manager=self._combo_manager,
            parent=self._window,
        )
        if dialog.exec() != QDialog.DialogCode.Accepted or not dialog.selected_pairs:
            return

        pairs = dialog.selected_pairs
        estimation = estimate_generation_cost(len(pairs), "synergy")
        estimation["estimate_kind"] = "synergy"
        choice = self._choose_backend("实战配队相性生成", estimation)
        if choice is None:
            return
        backend, use_rag = choice
        self._start_synergy_generation(
            len(pairs),
            "实战配队相性生成进度",
            lambda: self._synergy_service.fetch_pairs_list(
                pairs,
                backend=backend,
                overwrite=dialog.overwrite_existing,
                use_rag=use_rag,
            ),
            use_rag=use_rag,
        )

    def _require_heroes(self) -> list[dict]:
        heroes = self._get_heroes_as_dicts()
        if not heroes:
            QMessageBox.warning(self._window, "提示", "没有武将数据，请先采集武将")
        return heroes

    def _rag_stale_hint(self, use_rag: bool) -> str:
        """生成前语料知情提示（P0-2）：RAG 增强且语料/索引落后时返回警示文案。

        stale_summary 为 mtime-only 毫秒级，在模态 exec 之前调用不阻塞；经典
        模式（use_rag=False）或 RAG_ENABLED=false（子进程会自动降级经典模式）
        不提示——两者都不消费语料。
        """
        if not use_rag or not rag_generation_enabled():
            return ""
        summary = stale_summary()
        if summary.index_status in ("未构建", "未完成"):
            # 检索对这两种索引拒绝服务：本次生成整体不使用语料增强，
            # 不是「可能不含最新调整」——此前只认「待同步」，未构建时静默无提示
            how = ("在「知识库维护」点「重建语料+索引」" if summary.index_status == "未构建"
                   else "在「知识库维护」重新重建向量索引")
            return f"⚠ 向量索引{summary.index_status}，本次生成不使用语料增强；可{how}"
        if not summary.stale_tasks and summary.index_status != "待同步":
            return ""
        parts = []
        if summary.stale_tasks:
            names = "、".join(summary.stale_tasks[:3])
            if len(summary.stale_tasks) > 3:
                names += "等"
            parts.append(f"{names}待重建")
        if summary.index_status == "待同步":
            parts.append("向量索引待同步")
        return (f"⚠ 本次 RAG 增强基于 {summary.corpus_built_at} 的语料"
                f"（{'，'.join(parts)}），生成内容可能不含最新调整")

    def _start_guide_generation(
        self,
        heroes: list[dict],
        mode: str,
        title: str,
        fetch: Callable[[list[dict], str, bool], bool],
    ) -> None:
        if self._guide_service.is_busy:
            QMessageBox.warning(self._window, "生成进行中", "已有攻略生成任务在运行，请等待完成。")
            return
        estimation = estimate_generation_cost(len(heroes), "guide")
        estimation["mode"] = mode
        estimation["estimate_kind"] = "guide"
        choice = self._choose_backend(title, estimation)
        if choice is None:
            return
        backend, use_rag = choice
        rag_hint = self._rag_stale_hint(use_rag)

        # 未启动子进程（忙碌/无需生成）不会有完成信号，必须确认启动成功后再进
        # 模态 exec，否则进度框将永久卡死只能杀进程
        if not fetch(heroes, backend, use_rag):
            return
        self._guide_progress_dialog = GuideProgressDialog(
            len(heroes), rag_stale_hint=rag_hint, parent=self._window)
        self._guide_progress_dialog.cancel_requested.connect(self._guide_service.cancel)
        self._guide_progress_dialog.exec()
        self._guide_progress_dialog = None

    def _start_synergy_generation(
        self,
        item_count: int,
        title: str,
        start: Callable[[], bool],
        use_rag: bool = True,
    ) -> None:
        if self._synergy_service.is_busy:
            QMessageBox.warning(self._window, "生成进行中", "已有相性生成任务在运行，请等待完成。")
            return
        rag_hint = self._rag_stale_hint(use_rag)
        if not start():
            # 同攻略流程：未启动子进程不会有完成信号，不能进入模态 exec
            return
        self._synergy_progress_dialog = GuideProgressDialog(
            item_count,
            title=title,
            item_label="相性评分",
            rag_stale_hint=rag_hint,
            parent=self._window,
        )
        self._synergy_progress_dialog.cancel_requested.connect(self._synergy_service.cancel)
        self._synergy_progress_dialog.exec()
        self._synergy_progress_dialog = None

    def _choose_backend(self, title: str, estimation: dict | None = None) -> tuple[str, bool] | None:
        """返回 (backend, use_rag)；用户取消时返回 None。"""
        dialog = BackendChooseDialog(estimation=estimation, title=title, parent=self._window)
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return None
        return dialog.get_selected_backend(), dialog.get_selected_rag()

    def _on_guide_completed(self, success: bool, message: str = "") -> None:
        if self._guide_progress_dialog:
            self._guide_progress_dialog.on_process_finished(success, message)
        if success:
            self._guide_manager.load()
            self.guides_changed.emit()
        else:
            QMessageBox.warning(self._window, "生成失败", f"攻略生成失败\n{message}")

    def _on_guide_error(self, error_message: str) -> None:
        if self._guide_progress_dialog:
            self._guide_progress_dialog.on_process_finished(False, error_message)
        # 与取消路径对齐：失败或看门狗超时前可能已有分批提交的攻略落盘，
        # 重载内存避免界面停留在旧数据、后续保存以旧盖新（VUL-B4-001）
        self._guide_manager.load()
        self.guides_changed.emit()
        failed = self._guide_service.failed_items
        detail = (
            f"失败武将（{len(failed)}）：\n" + "\n".join(failed)
            if failed else error_message
        )
        message = QMessageBox(self._window)
        message.setIcon(QMessageBox.Icon.Critical)
        message.setWindowTitle("攻略生成失败")
        message.setText("攻略生成出错")
        message.setDetailedText(detail)
        install_details_button_translator(message)
        message.exec()

    def _on_guide_cancelled(self) -> None:
        if self._guide_progress_dialog:
            self._guide_progress_dialog.on_process_cancelled()
        self._guide_manager.load()
        self.guides_changed.emit()

    def _on_guide_progress(self, text: str) -> None:
        if self._guide_progress_dialog:
            self._guide_progress_dialog.update_status(text)

    def _on_guide_progress_value(self, current: int, total: int) -> None:
        if self._guide_progress_dialog:
            self._guide_progress_dialog.update_progress(current, total)

    def _on_synergy_completed(self, success: bool, message: str = "") -> None:
        if self._synergy_progress_dialog:
            self._synergy_progress_dialog.on_process_finished(success, message)
        if success:
            self._synergy_manager.load()
            self.synergies_changed.emit()
        else:
            QMessageBox.warning(self._window, "生成失败", f"相性评分生成失败\n{message}")

    def _on_synergy_error(self, error_message: str) -> None:
        if self._synergy_progress_dialog:
            self._synergy_progress_dialog.on_process_finished(False, error_message)
        # 与取消路径对齐：失败或看门狗超时前可能已有分批提交的相性落盘，
        # 后台重载保持内存与磁盘一致（VUL-B4-001）
        self._synergy_service.reload_from_disk()
        failed = self._synergy_service.failed_items
        detail = (
            f"失败项（{len(failed)}）：\n" + "\n".join(failed)
            if failed else error_message
        )
        message = QMessageBox(self._window)
        message.setIcon(QMessageBox.Icon.Critical)
        message.setWindowTitle("相性生成失败")
        message.setText("相性评分生成出错")
        message.setDetailedText(detail)
        install_details_button_translator(message)
        message.exec()

    def _on_synergy_cancelled(self) -> None:
        if self._synergy_progress_dialog:
            self._synergy_progress_dialog.on_process_cancelled()
        # 取消后后台重载已分批提交的相性数据，保持主界面可响应（worker 与写回都在服务内）
        self._synergy_service.reload_from_disk()

    def _on_synergy_reload_finished(self) -> None:
        self.synergies_changed.emit()

    def _on_synergy_reload_failed(self, message: str) -> None:
        self.status_changed.emit(f"相性数据重载失败: {message}")

    def _on_synergy_progress(self, text: str) -> None:
        if self._synergy_progress_dialog:
            self._synergy_progress_dialog.update_status(text)

    def _on_synergy_progress_value(self, current: int, total: int) -> None:
        if self._synergy_progress_dialog:
            self._synergy_progress_dialog.update_progress(current, total)

    def _get_heroes_as_dicts(self) -> list[dict]:
        return [
            {
                "id": hero.id,
                "name": hero.name,
                "faction": hero.faction,
                "max_hp": hero.max_hp,
                "max_hand": hero.max_hand,
                "position": hero.position,
                "gender": hero.gender,
                "difficulty": hero.difficulty,
                "title": hero.title,
                "skills": [
                    {"name": skill.name, "description": skill.description,
                     "settlement": skill.settlement}
                    for skill in (hero.skills or [])
                ],
            }
            for hero in self._hero_manager.list_heroes()
        ]
