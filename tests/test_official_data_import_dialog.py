"""官方数据导入对话框调度测试。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QObject, Qt, Signal
from PySide6.QtWidgets import QApplication, QDialog, QListWidgetItem, QMessageBox
from src.business.recognition.ocr_worker import OfficialImportTask
from src.ui.data_admin.official_data_import_dialog import OfficialDataImportDialog


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def test_dialog_submits_ordered_pages_to_capture_service(monkeypatch) -> None:
    _app()
    submitted: list[dict[str, list[str]]] = []
    failures: list[str] = []

    class FakeCaptureService(QObject):
        official_import_progress = Signal(str, int, int)
        official_import_completed = Signal(object)
        official_import_failed = Signal(str)

        def submit_official_import(self, paths):
            submitted.append(paths)
            return OfficialImportTask({
                key: tuple(selected) for key, selected in paths.items()
            })

    service = FakeCaptureService()
    dialog = OfficialDataImportDialog(service, _FakeApiImportService())
    for path in ("page1.jpg", "page2.jpg"):
        item = QListWidgetItem(path)
        item.setData(Qt.ItemDataRole.UserRole, path)
        dialog._paths["exile"].addItem(item)
    monkeypatch.setattr(
        QMessageBox,
        "warning",
        lambda _parent, _title, message: failures.append(message),
    )

    dialog._start_import()
    service.official_import_progress.emit("正在识别", 3, 10)
    dialog._task.completed.set()
    service.official_import_completed.emit([{
        "name": "武将放逐数据",
        "pages": 2,
        "records": 100,
        "reviews": 1,
    }])
    service.official_import_failed.emit("不应发送到已关闭的对话框")

    assert submitted == [{"exile": ["page1.jpg", "page2.jpg"]}]
    assert dialog._progress_label.text() == "正在识别"
    assert dialog.result() == QDialog.DialogCode.Accepted
    assert "2 张图片" in dialog._shared_toast_overlay.text()
    assert failures == []

class _FakeCaptureService(QObject):
    official_import_progress = Signal(str, int, int)
    official_import_completed = Signal(object)
    official_import_failed = Signal(str)

    def submit_official_import(self, paths):
        return OfficialImportTask({
            key: tuple(selected) for key, selected in paths.items()
        })


class _FakeApiImportService(QObject):
    progress = Signal(str)
    completed = Signal(object)
    failed = Signal(str)

    def __init__(self) -> None:
        super().__init__()
        self.busy = False
        self.started = 0

    @property
    def is_busy(self) -> bool:
        return self.busy

    def import_latest(self) -> bool:
        if self.busy:
            return False
        self.busy = True
        self.started += 1
        return True


def _make_dialog(api=None, capture=None) -> OfficialDataImportDialog:
    return OfficialDataImportDialog(capture or _FakeCaptureService(), api or _FakeApiImportService())


def test_failed_import_offers_review_when_pending_session_exists(monkeypatch) -> None:
    _app()
    from src.ui.data_admin import official_data_import_dialog as dialog_module

    opened: list[dict] = []
    pending = {"key": "2v2", "outputs": {}}
    monkeypatch.setattr(dialog_module, "load_pending_session", lambda: pending)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes,
    )
    monkeypatch.setattr(
        dialog_module.OfficialDataImportDialog,
        "_open_review_dialog",
        lambda self, session: opened.append(session),
    )

    dialog = _make_dialog()
    dialog._on_failed("导入失败")

    assert opened == [pending]


def test_failed_import_without_pending_does_not_ask_review(monkeypatch) -> None:
    _app()
    from src.ui.data_admin import official_data_import_dialog as dialog_module

    questions: list = []
    monkeypatch.setattr(dialog_module, "load_pending_session", lambda: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args, **_kwargs: None)
    monkeypatch.setattr(
        QMessageBox,
        "question",
        lambda *_args, **_kwargs: questions.append(1) or QMessageBox.StandardButton.No,
    )

    dialog = _make_dialog()
    dialog._on_failed("导入失败")

    assert questions == []


def test_completed_toast_distinguishes_peak_from_2v2_stale_hint() -> None:
    """巅峰赛导入完成的提示不带推荐指数待重建文案，2v2 导入保留。"""
    _app()

    peak_dialog = _make_dialog()
    peak_dialog._on_completed([{"name": "peak", "pages": 1, "records": 170, "reviews": 0}])
    peak_text = peak_dialog._shared_toast_overlay.text()
    assert "巅峰赛数据：1 张图片，已导入 170 条" in peak_text
    assert "推荐指数" not in peak_text

    v2_dialog = _make_dialog()
    v2_dialog._on_completed([{"name": "2v2", "pages": 2, "records": 340, "reviews": 4}])
    v2_text = v2_dialog._shared_toast_overlay.text()
    assert "2v2数据：2 张图片，已导入 340 条" in v2_text
    assert "推荐指数已标记为待重建" in v2_text


def test_reject_blocked_with_notice_while_task_running(monkeypatch) -> None:
    """任务运行中 Esc/X 被拦截并明确提示，任务完成后放行关闭。"""
    _app()
    dialog = _make_dialog()
    dialog._task = OfficialImportTask({"exile": ("a.png",)})
    notices: list = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: notices.append(args)
    )
    rejected: list[bool] = []
    dialog.rejected.connect(lambda: rejected.append(True))

    dialog.reject()

    assert notices, "任务运行中关闭应给出明确提示而非静默吞掉"
    assert rejected == [], "任务未完成时不得关闭"

    dialog._task.completed.set()
    dialog.reject()
    assert rejected == [True], "任务完成后正常放行关闭"


_API_SUMMARY = {
    "period_ranges": ["2026-11-19 ~ 2026-12-02"],
    "counts": {
        "2v2": {"胜率榜": 201, "出场榜": 201},
        "peak": {"胜率榜": 201, "出场榜": 201},
        "exile": {"武将放逐率": 201},
    },
}


def test_api_tab_import_runs_in_background_and_toasts_summary() -> None:
    """默认停在图片导入；官网页一键导入三板块，完成 Toast 带数据期并标记指数待重建。"""
    _app()
    api = _FakeApiImportService()
    dialog = _make_dialog(api)
    stale_signals: list[bool] = []
    dialog.recommendation_indexes_stale.connect(lambda: stale_signals.append(True))
    assert dialog._mode_tabs.currentIndex() == 0
    assert [dialog._mode_tabs.tabText(index) for index in range(dialog._mode_tabs.count())] == [
        "图片导入", "官网接口导入",
    ]
    dialog._mode_tabs.setCurrentIndex(dialog._API_TAB_INDEX)

    dialog._start_import()

    assert api.started == 1
    assert not dialog._mode_tabs.isEnabled()
    assert not dialog._footer.accept_button.isEnabled()
    assert dialog._footer.accept_button.text() == "正在从官网获取..."
    assert dialog._progress_label.text() == "正在从官网获取..."
    api.progress.emit("正在校验武将名称...")
    assert dialog._progress_label.text() == "正在校验武将名称..."

    api.busy = False
    api.completed.emit(_API_SUMMARY)

    assert stale_signals == [True]
    assert dialog._shared_toast_overlay.text().splitlines() == [
        "官网数据导入完成（数据期 2026-11-19 ~ 2026-12-02）",
        "2v2数据：胜率榜 201 条、出场榜 201 条",
        "巅峰赛数据：胜率榜 201 条、出场榜 201 条",
        "武将放逐数据：201 条",
        "推荐指数已标记为待重建，请在选将推荐页面确认后重建。",
    ]
    assert dialog.result() == QDialog.DialogCode.Accepted


def test_api_import_failure_restores_controls_and_keeps_dialog_open(monkeypatch) -> None:
    _app()
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda _parent, _title, message: warnings.append(message),
    )
    api = _FakeApiImportService()
    dialog = _make_dialog(api)
    finished: list[int] = []
    dialog.finished.connect(finished.append)
    dialog._mode_tabs.setCurrentIndex(dialog._API_TAB_INDEX)
    dialog._start_import()

    api.busy = False
    api.failed.emit("官网榜单名称校验失败：2v2胜率排行.csv 存在未确认武将：5:新武将")

    assert warnings == ["官网榜单名称校验失败：2v2胜率排行.csv 存在未确认武将：5:新武将"]
    assert dialog._mode_tabs.isEnabled()
    assert dialog._footer.accept_button.isEnabled()
    assert dialog._footer.accept_button.text() == "导入"
    assert dialog._progress_label.isHidden()
    assert dialog._progress_bar.isHidden()
    assert finished == []


def test_api_import_refused_while_busy_restores_controls(monkeypatch) -> None:
    """服务层忙碌（如上一轮线程未退出）拒绝启动时，同样恢复控件并提示。"""
    _app()
    warnings: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda _parent, _title, message: warnings.append(message),
    )
    api = _FakeApiImportService()
    api.busy = True
    dialog = _make_dialog(api)
    dialog._mode_tabs.setCurrentIndex(dialog._API_TAB_INDEX)

    dialog._start_import()

    assert api.started == 0
    assert warnings == ["已有官网榜单导入任务正在执行，请稍后再试"]
    assert dialog._mode_tabs.isEnabled()
    assert dialog._footer.accept_button.text() == "导入"


def test_image_import_disables_mode_switch_until_failure(monkeypatch) -> None:
    _app()
    from src.ui.data_admin import official_data_import_dialog as dialog_module

    monkeypatch.setattr(dialog_module, "load_pending_session", lambda: None)
    monkeypatch.setattr(QMessageBox, "warning", lambda *_args, **_kwargs: None)
    dialog = _make_dialog()
    item = QListWidgetItem("a.png")
    item.setData(Qt.ItemDataRole.UserRole, "a.png")
    dialog._paths["exile"].addItem(item)

    dialog._start_import()
    assert not dialog._mode_tabs.isEnabled()

    dialog._on_failed("导入失败")
    assert dialog._mode_tabs.isEnabled()


def test_reject_blocked_while_api_import_running(monkeypatch) -> None:
    _app()
    api = _FakeApiImportService()
    api.busy = True
    dialog = _make_dialog(api)
    notices: list = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: notices.append(args)
    )
    rejected: list[bool] = []
    dialog.rejected.connect(lambda: rejected.append(True))

    dialog.reject()
    assert notices, "官网导入进行中关闭应给出明确提示而非静默吞掉"
    assert rejected == []

    api.busy = False
    dialog.reject()
    assert rejected == [True]
