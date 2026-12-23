"""
名将杀 Agent - 实战配队导入对话框

选择外部工具导出的 JSON（含 combos 字段），按 heroes.json 映射武将 ID
并解析 note 座次，写入 data/combos.json；报告未匹配/重复/校验失败等明细。
两个页签共用同一源文件：「全量导入」合并整份文件；「按武将导入」只让任一端
命中所选武将的配队参与合并，且只增改不删除。
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import TYPE_CHECKING

from PySide6.QtCore import QSettings, Qt, QThread, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QTabWidget,
    QTextBrowser,
    QVBoxLayout,
    QWidget,
)
from src.business.maintenance.combo_import_service import (
    DEFAULT_HEROES,
    DEFAULT_OUTPUT,
    run_import,
)
from src.config.env import PROJECT_ROOT
from src.ui.shared.hero_select_dialog import BaseHeroSelectDialog, SelectionMode
from src.ui.shared.style import ROLE_SECONDARY, set_ui_role
from src.ui.shared.widgets import DialogFooter, FlowLayout, PageHeader, clear_layout

if TYPE_CHECKING:
    from src.data.hero_manager import HeroManager

logger = logging.getLogger(__name__)

_NOTE_PREVIEW_LIMIT = 50
# 页签索引：打开对话框默认停在「全量导入」
_TAB_FULL, _TAB_HERO = 0, 1

# 持有运行中的 worker，防止对话框销毁后 QThread 运行中被 GC 析构（同分类面板 #61）；
# 引用在 __init__ 即登记（同 suggest_controller 的修正），start~run 空窗不可裸奔
_LIVE_WORKERS: set = set()


class _ImportWorker(QThread):
    """后台执行组合导入：数据量大时避免主线程冻结。

    __init__ 即进 _LIVE_WORKERS、finished 后经 _retire 销号：创建后必须
    start，未启动的 worker 不会触发 finished、将一直留在集合中。
    """

    finished_ok = Signal(dict)
    failed = Signal(str)

    def __init__(
        self,
        source: Path,
        heroes_path: Path,
        output_path: Path,
        hero_ids: list[int] | None = None,
        parent=None,
    ):
        super().__init__(parent)
        self._source = source
        self._heroes_path = heroes_path
        self._output_path = output_path
        # None 为全量导入；按武将页签传入已选武将 ID
        self._hero_ids = hero_ids
        _LIVE_WORKERS.add(self)
        self.finished.connect(self._retire)

    def run(self) -> None:
        try:
            report = run_import(
                self._source, self._heroes_path, self._output_path, hero_ids=self._hero_ids
            )
        except Exception as error:
            logger.exception("实战配队导入失败")
            self.failed.emit(str(error))
        else:
            self.finished_ok.emit(report)

    def _retire(self) -> None:
        """线程已结束（finished 语义），此时回收引用与 C++ 对象才安全。"""
        _LIVE_WORKERS.discard(self)
        self.deleteLater()


def _settings() -> QSettings:
    return QSettings("MingJiangSha", "MJSAgent")


def _default_source_dir() -> Path:
    """文件选择起点：记忆上次使用目录，首次使用兜底项目 data/。"""
    last = str(_settings().value("combos_import/last_dir", "") or "")
    if last and Path(last).is_dir():
        return Path(last)
    return PROJECT_ROOT / "data"


class CombosImportDialog(QDialog):
    """实战配队导入对话框

    「全量导入」页签（默认）整份合并；「按武将导入」页签只让所选武将相关的
    配队参与合并、只增改不删除；两页签共用源文件、报告区与备份策略。
    确认后执行名称→ID 映射与座次解析的幂等导入；
    导入成功后发出 combos_imported(导入条数) 信号。
    """

    combos_imported = Signal(int)

    def __init__(
        self,
        hero_manager: HeroManager,
        heroes_path: Path = DEFAULT_HEROES,
        output_path: Path = DEFAULT_OUTPUT,
        parent=None,
    ):
        super().__init__(parent)
        self.setWindowTitle("导入实战配队")
        self.setMinimumSize(640, 480)
        # 武将选择器的数据源，由组合根注入（UI 层不构造数据层 Manager）
        self._hero_manager = hero_manager
        self._heroes_path = Path(heroes_path)
        self._output_path = Path(output_path)
        self._worker: _ImportWorker | None = None
        # 按武将页签的已选武将 ID → 名；只随对话框存活，重开从空开始
        self._selected_heroes: dict[int, str] = {}
        self._setup_ui()

    # ---------------------------------------------------------------
    # UI 构建
    # ---------------------------------------------------------------

    def _setup_ui(self) -> None:
        layout = QVBoxLayout(self)
        layout.addWidget(PageHeader(
            "导入实战配队",
            "选择外部工具导出的 JSON（含 combos 字段），自动映射武将并解析座次",
        ))

        source_layout = QHBoxLayout()
        source_layout.addWidget(QLabel("导出文件:"))
        self._source_edit = QLineEdit()
        self._source_edit.setPlaceholderText(str(_default_source_dir() / "data.json"))
        source_layout.addWidget(self._source_edit, 1)
        self._browse_btn = QPushButton("浏览…")
        set_ui_role(self._browse_btn, ROLE_SECONDARY)
        self._browse_btn.clicked.connect(self._on_browse)
        source_layout.addWidget(self._browse_btn)
        layout.addLayout(source_layout)

        # 源文件行留在页签之外：两个页签共用同一份文件，切换页签不重置
        self._mode_tabs = QTabWidget()
        self._mode_tabs.addTab(self._build_full_page(), "全量导入")
        self._mode_tabs.addTab(self._build_hero_page(), "按武将导入")
        self._mode_tabs.currentChanged.connect(self._sync_accept_enabled)
        layout.addWidget(self._mode_tabs)

        self._report_browser = QTextBrowser()
        self._report_browser.setObjectName("combosImportReport")
        self._report_browser.setPlaceholderText("执行导入后此处显示报告……")
        layout.addWidget(self._report_browser, 1)

        self._footer = DialogFooter(accept_text="执行导入", cancel_text="关闭")
        self._footer.accepted.connect(self._on_accept)
        self._footer.rejected.connect(self.reject)
        layout.addWidget(self._footer)
        self._refresh_hero_selection()

    def _build_full_page(self) -> QWidget:
        """「全量导入」页：整份文件合并入库；删除同步只在本页签发生。"""
        page = QWidget()
        page_layout = QVBoxLayout(page)
        note = QLabel("导入源文件中的全部配队；本地有、源文件中没有的配队会被移除。")
        note.setWordWrap(True)
        page_layout.addWidget(note)
        target_label = QLabel(
            f"输出: {self._output_path}\n武将映射: {self._heroes_path}"
        )
        target_label.setStyleSheet("color: gray; font-size: 12px;")
        page_layout.addWidget(target_label)
        return page

    def _build_hero_page(self) -> QWidget:
        """「按武将导入」页：选武将 → 已选标签可单独移除；任一端命中才参与合并。"""
        page = QWidget()
        page_layout = QVBoxLayout(page)
        hint = QLabel("仅导入所选武将相关的配队，不会删除任何已有配队。")
        hint.setWordWrap(True)
        page_layout.addWidget(hint)

        row = QHBoxLayout()
        self._pick_heroes_btn = QPushButton("选择武将…")
        set_ui_role(self._pick_heroes_btn, ROLE_SECONDARY)
        self._pick_heroes_btn.clicked.connect(self._on_pick_heroes)
        row.addWidget(self._pick_heroes_btn)
        self._hero_status_label = QLabel()
        row.addWidget(self._hero_status_label, 1)
        page_layout.addLayout(row)

        # 已选标签区与 BaseHeroSelectDialog 的标签同款：可换行、超出滚动
        self._hero_tags_scroll = QScrollArea()
        self._hero_tags_scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        self._hero_tags_scroll.setWidgetResizable(True)
        self._hero_tags_scroll.setFixedHeight(62)
        self._hero_tags_widget = QWidget()
        self._hero_tags_layout = FlowLayout(self._hero_tags_widget, spacing=4)
        self._hero_tags_scroll.setWidget(self._hero_tags_widget)
        page_layout.addWidget(self._hero_tags_scroll)
        return page

    # ---------------------------------------------------------------
    # 按武将导入：选择与状态
    # ---------------------------------------------------------------

    def _on_pick_heroes(self) -> None:
        """弹出武将选择器：取消不动已选；确认后以选择器结果覆盖已选集合。"""
        picker = BaseHeroSelectDialog(
            self._hero_manager,
            title="选择武将",
            tip_text="勾选武将中任意一端命中的配队将被导入；再次打开可在原有基础上增删",
            selection_mode=SelectionMode.MULTI,
            initial_selected_ids=sorted(self._selected_heroes),
            parent=self,
        )
        if picker.exec() != QDialog.DialogCode.Accepted:
            return
        self._selected_heroes = {hero["id"]: hero["name"] for hero in picker.selected_heroes}
        self._refresh_hero_selection()

    def _remove_hero(self, hero_id: int) -> None:
        self._selected_heroes.pop(hero_id, None)
        self._refresh_hero_selection()

    def _refresh_hero_selection(self) -> None:
        """按已选集合重绘标签与状态文案；按钮可用性随之联动。"""
        clear_layout(self._hero_tags_layout)
        for hero_id, name in self._selected_heroes.items():
            tag = QPushButton(f"{name}  ×")
            tag.setFixedHeight(25)
            tag.setCursor(Qt.CursorShape.PointingHandCursor)
            tag.setStyleSheet(
                "QPushButton { background-color: #e8f1fb; color: #357abd; border: 1px solid #b0c4de; "
                "border-radius: 10px; padding: 2px 8px; font-size: 11px; font-weight: normal; }"
                "QPushButton:hover { background-color: #d7e8fa; }"
            )
            tag.clicked.connect(lambda checked=False, hero_id=hero_id: self._remove_hero(hero_id))
            self._hero_tags_layout.addWidget(tag)
        self._hero_tags_widget.updateGeometry()
        has_selection = bool(self._selected_heroes)
        self._hero_tags_scroll.setVisible(has_selection)
        self._hero_status_label.setText(
            f"已选 {len(self._selected_heroes)} 名武将" if has_selection else "请先选择至少一名武将"
        )
        self._sync_accept_enabled()

    def _sync_accept_enabled(self) -> None:
        """导入按钮随页签与已选武将联动：按武将页签未选武将时不可执行。"""
        on_hero_tab = self._mode_tabs.currentIndex() == _TAB_HERO
        self._footer.accept_button.setEnabled(not on_hero_tab or bool(self._selected_heroes))

    # ---------------------------------------------------------------
    # 交互
    # ---------------------------------------------------------------

    def _on_browse(self) -> None:
        start_dir = _default_source_dir()
        if start_dir.exists():
            start_dir = start_dir / "data.json"
        chosen, _ = QFileDialog.getOpenFileName(
            self, "选择外部工具导出 JSON", str(start_dir), "JSON 文件 (*.json)"
        )
        if chosen:
            self._source_edit.setText(chosen)
            # 记住上次目录：此前只有读取没有写入，记忆从未生效
            _settings().setValue("combos_import/last_dir", str(Path(chosen).parent))

    def _on_accept(self) -> None:
        source_text = self._source_edit.text().strip()
        if not source_text:
            QMessageBox.warning(self, "未选择文件", "请先选择外部工具导出的 JSON 文件。")
            return
        if self._worker is not None and self._worker.isRunning():
            return
        self._footer.set_busy(True, "导入中...")
        # 导入期间锁住页签：中途切换会让 set_busy 结束时恢复的按钮状态与页签错位
        self._mode_tabs.setEnabled(False)
        # 导入模式在启动时定下：全量页签不传名单，按武将页签把已选 ID 交给后端
        hero_ids = (
            list(self._selected_heroes) if self._mode_tabs.currentIndex() == _TAB_HERO else None
        )
        self._worker = _ImportWorker(
            Path(source_text), self._heroes_path, self._output_path, hero_ids
        )
        self._worker.finished_ok.connect(self._on_import_finished)
        self._worker.failed.connect(self._on_import_failed)
        self._worker.finished.connect(self._on_worker_finished)
        self._worker.start()

    def _on_import_finished(self, report: dict) -> None:
        self._mode_tabs.setEnabled(True)
        self._footer.set_busy(False)
        self._report_browser.setPlainText(self._format_report(report))
        if report["imported"]:
            self.combos_imported.emit(report["imported"])
        self._show_result_box(report)

    def _show_result_box(self, report: dict) -> None:
        """导入结束弹完成提示：正文为条数摘要，完整报告进可折叠明细（可选中复制）。

        无论写入条数是否为 0 都弹——静默完成会让用户误以为无反应。点确定
        accept 关闭对话框（报告已同步写入界面浏览器，重开可再看）；失败路径
        不走此处（_on_import_failed 弹 critical 且保持对话框打开以便换文件重试）。
        """
        box = QMessageBox(self)
        box.setWindowTitle("导入完成")
        box.setIcon(QMessageBox.Icon.Information)
        box.setText(self._build_summary(report))
        box.setDetailedText(self._format_report(report))
        box.setStandardButtons(QMessageBox.StandardButton.Ok)
        box.exec()
        self.accept()

    @staticmethod
    def _build_summary(report: dict) -> str:
        """弹窗正文摘要：主句 + 座次解析 + 非空明细块计数（空块不列）。"""
        seats = report["seat_stats"]
        lines = [
            CombosImportDialog._count_line(report),
            *CombosImportDialog._hero_lines(report),
            f"座次解析：成功 {seats['parsed']} + 无要求 {seats['none']}"
            f" + 部分 {seats['partial']} + 失败 {seats['unparsed']}",
        ]
        blocks = (
            ("未匹配", "unmatched"), ("重复", "duplicates"), ("校验失败", "invalid"),
            ("座次复核", "seat_review"), ("座次不一致", "position_mismatch"),
            ("手工保留", "manual_kept"), ("手工冲突", "manual_collisions"),
            ("跳过已删除", "deleted_skipped"), ("清理过期", "removed_stale"),
        )
        notable = [f"{label} {len(report[key])}" for label, key in blocks if report[key]]
        if notable:
            lines.append("明细：" + " · ".join(notable) + "（详见详细信息）")
        return "\n".join(lines)

    def _on_import_failed(self, error: str) -> None:
        self._mode_tabs.setEnabled(True)
        self._footer.set_busy(False)
        self._report_browser.setPlainText(f"导入失败：{error}")
        QMessageBox.critical(self, "导入失败", f"无法完成导入：\n{error}")

    def _on_worker_finished(self) -> None:
        """线程结束即摘引用：worker 经 finished→_retire 自回收（deleteLater），
        残留引用会让 reject/_on_accept 的 isRunning() 触已删 C++ 对象而抛错。"""
        self._worker = None

    def reject(self) -> None:
        # 导入线程无安全中止通路：运行中锁关并告知原因，完成显示报告后可正常关闭
        if self._worker is not None and self._worker.isRunning():
            QMessageBox.information(
                self, "导入进行中",
                "配队导入正在后台执行，暂时无法关闭窗口；完成后将在此显示导入报告。",
            )
            return
        super().reject()

    # ---------------------------------------------------------------
    # 报告
    # ---------------------------------------------------------------

    @staticmethod
    def _count_line(report: dict) -> str:
        """主句的条数部分：按武将导入多一段「命中」计数，全量保持原句。"""
        if report["hero_hits"]:
            return (
                f"源 {report['total']} 条 → 命中 {report['matched']} 条 → 写入 {report['imported']} 条"
            )
        return f"源 {report['total']} 条 → 写入 {report['imported']} 条"

    @staticmethod
    def _hero_lines(report: dict) -> list[str]:
        """按武将导入的模式说明：武将名单、每武将命中数（0 条明示）、未删除声明；全量为空。"""
        hits = report["hero_hits"]
        if not hits:
            return []
        return [
            f"按指定武将导入（{len(hits)} 名）：{'、'.join(hits)}",
            "每武将命中：" + " · ".join(f"{name} {count} 条" for name, count in hits.items()),
            "本次导入未删除任何已有配队。",
        ]

    @staticmethod
    def _format_report(report: dict) -> str:
        seats = report["seat_stats"]
        lines = [
            f"导入完成：{CombosImportDialog._count_line(report)}",
            *CombosImportDialog._hero_lines(report),
            f"座次解析：成功 {seats['parsed']} + 无要求 {seats['none']}"
            f" + 部分 {seats['partial']} + 失败 {seats['unparsed']}",
        ]

        def append_block(title: str, items: list, render) -> None:
            if not items:
                return
            lines.append("")
            lines.append(f"⚠ {title} {len(items)} 条：")
            for item in items[:_NOTE_PREVIEW_LIMIT]:
                lines.append(f"  {render(item)}")
            if len(items) > _NOTE_PREVIEW_LIMIT:
                lines.append(f"  ……其余 {len(items) - _NOTE_PREVIEW_LIMIT} 条略")

        append_block(
            "手工记录保留（不在本次导出中）", report["manual_kept"],
            lambda i: f"{i['hero1']} + {i['hero2']} | {i['note'][:40]}",
        )
        append_block(
            "与手工记录冲突（已保留手工版本）", report["manual_collisions"],
            lambda i: f"源 #{i['index']} {i['hero1']} + {i['hero2']}",
        )
        append_block(
            "撞已删除记录（跳过导入，可在管理中恢复）", report["deleted_skipped"],
            lambda i: f"源 #{i['index']} {i['hero1']} + {i['hero2']}",
        )
        append_block(
            "源中已不存在而移除", report["removed_stale"],
            lambda i: f"{i['hero1']} + {i['hero2']}",
        )
        append_block(
            "未匹配武将", report["unmatched"],
            lambda i: f"#{i['index']} {i['hero1']} + {i['hero2']}",
        )
        append_block(
            "重复配对（保留首条）", report["duplicates"],
            lambda i: f"#{i['index']} {i['hero1']} + {i['hero2']}",
        )
        append_block(
            "字段校验失败", report["invalid"],
            lambda i: f"#{i['index']} {i['hero1']} + {i['hero2']}: {i['error']}",
        )
        append_block(
            "座次需人工复核（按无座次导入）", report["seat_review"],
            lambda i: f"#{i['index']} {i['hero1']} + {i['hero2']} | {i['note'][:40]}",
        )
        append_block(
            "座次与 position 不一致（以 note 为准）", report["position_mismatch"],
            lambda i: f"#{i['index']} {i['hero1']} + {i['hero2']} | position={i['position']}",
        )
        return "\n".join(lines)
