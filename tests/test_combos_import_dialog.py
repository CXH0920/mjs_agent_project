"""实战配队导入对话框测试。"""

from __future__ import annotations

import json
import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from pathlib import Path
from types import SimpleNamespace

from PySide6.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox
from src.data.models import Hero
from src.ui.data_admin.combos_import_dialog import CombosImportDialog, _default_source_dir


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


HEROES = [
    {"id": 1, "name": "刘备"},
    {"id": 2, "name": "孙权"},
]

SOURCE_COMBOS = [
    {"hero1": "刘备", "hero2": "孙权", "rating": 9, "position": "14",
     "note": "孙权4+刘备1：留牌发动技能", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "刘备", "hero2": "未知武将", "rating": 5, "position": "both",
     "note": "1 2", "video_url": "", "updated": "2026-08-19"},
]

# 按武将导入用例的源文件：孙权参与两条，另有一条与孙权无关
HERO_SOURCE_COMBOS = SOURCE_COMBOS + [
    {"hero1": "孙权", "hero2": "吕布", "rating": 7, "position": "both",
     "note": "", "video_url": "", "updated": "2026-08-19"},
]


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


class _HeroManagerStub:
    """BaseHeroSelectDialog 只消费 list_heroes / list_factions 两个读取口。"""

    def __init__(self, heroes: list[Hero]) -> None:
        self._heroes = heroes

    def list_heroes(self) -> list[Hero]:
        return list(self._heroes)

    def list_factions(self) -> list[str]:
        return sorted({hero.faction for hero in self._heroes})


def _hero_manager() -> _HeroManagerStub:
    return _HeroManagerStub([
        Hero(id=1, name="刘备", faction="蜀"),
        Hero(id=2, name="孙权", faction="吴"),
        Hero(id=3, name="吕布", faction="群"),
    ])


def _install_fake_picker(
    monkeypatch, heroes: list[dict], result: int = QDialog.DialogCode.Accepted
) -> list[dict]:
    """桩掉武将选择器：exec 返回 result，selected_heroes 返回 heroes；返回构造入参记录。"""
    created: list[dict] = []

    class _FakePicker:
        def __init__(self, hero_manager, **kwargs) -> None:
            created.append(kwargs)
            self.selected_heroes = heroes

        def exec(self) -> int:
            return result

    monkeypatch.setattr("src.ui.data_admin.combos_import_dialog.BaseHeroSelectDialog", _FakePicker)
    return created


def test_import_dialog_runs_and_reports(tmp_path: Path, monkeypatch) -> None:
    _app()
    source = tmp_path / "data.json"
    heroes = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(source, {"version": 1, "combos": SOURCE_COMBOS})
    _write_json(heroes, HEROES)

    dialog = CombosImportDialog(_hero_manager(), heroes_path=heroes, output_path=output)
    dialog._source_edit.setText(str(source))
    emitted: list[int] = []
    dialog.combos_imported.connect(emitted.append)
    # 完成弹窗为模态：桩掉避免无人点 Ok 卡死，仅记录是否被调用
    result_boxes: list[dict] = []
    monkeypatch.setattr(dialog, "_show_result_box", lambda report: result_boxes.append(report))

    dialog._on_accept()

    # 导入已异步化：等 worker 线程跑完，再泵事件让完成信号派发到 GUI 线程
    assert dialog._worker is not None
    dialog._worker.wait()
    _app().processEvents()

    assert emitted == [1]
    assert len(result_boxes) == 1, "导入结束应触发完成弹窗"
    report_text = dialog._report_browser.toPlainText()
    assert "导入完成：源 2 条 → 写入 1 条" in report_text
    assert "⚠ 未匹配武将 1 条" in report_text
    assert "未知武将" in report_text
    assert output.exists()
    assert dialog._footer.accept_button.isEnabled()
    # finished 已派发：引用须摘除，否则后续 isRunning() 触已删 C++ 对象
    assert dialog._worker is None


def test_import_dialog_blocks_empty_source(monkeypatch) -> None:
    _app()
    dialog = CombosImportDialog(_hero_manager())
    emitted: list[int] = []
    dialog.combos_imported.connect(emitted.append)
    warned: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda *args, **kwargs: warned.append(args)
    )

    dialog._on_accept()

    assert emitted == []
    assert warned, "空源文件应弹出警告"
    assert not dialog._report_browser.toPlainText()
    assert dialog._worker is None


def test_import_dialog_reports_failure(tmp_path: Path, monkeypatch) -> None:
    _app()
    source = tmp_path / "broken.json"
    source.write_text("{invalid", encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(heroes, HEROES)

    dialog = CombosImportDialog(_hero_manager(), heroes_path=heroes, output_path=output)
    dialog._source_edit.setText(str(source))
    emitted: list[int] = []
    dialog.combos_imported.connect(emitted.append)
    criticals: list[tuple] = []
    monkeypatch.setattr(
        QMessageBox, "critical", lambda *args, **kwargs: criticals.append(args)
    )

    dialog._on_accept()

    # 导入已异步化：失败也经 worker 信号回 GUI 线程
    assert dialog._worker is not None
    dialog._worker.wait()
    _app().processEvents()

    assert emitted == []
    assert criticals, "导入失败应弹出错误提示"
    assert dialog._report_browser.toPlainText().startswith("导入失败")
    # 失败路径同样经 finished 销号：引用摘除对成功/失败两路都必须成立
    assert dialog._worker is None


def test_reject_blocked_with_notice_while_import_running(monkeypatch) -> None:
    """导入运行中 Esc/X 被拦截并明确提示，无任务或已结束后放行关闭。"""
    _app()
    dialog = CombosImportDialog(_hero_manager())
    dialog._worker = SimpleNamespace(isRunning=lambda: True)
    notices: list = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: notices.append(args)
    )
    rejected: list[bool] = []
    dialog.rejected.connect(lambda: rejected.append(True))

    dialog.reject()

    assert notices, "导入运行中关闭应给出明确提示而非静默关窗丢报告"
    assert rejected == [], "导入未完成时不得关闭"

    dialog._worker = None
    dialog.reject()
    assert rejected == [True], "无任务时正常放行关闭"


def test_reject_and_restart_after_real_import(tmp_path: Path, monkeypatch) -> None:
    """真实 worker 走完 finished→deleteLater 全链路后，关窗与二次导入
    不再触悬空 C++ 对象（区别于 SimpleNamespace 桩，桩绕开了该链路）。"""
    _app()
    source = tmp_path / "data.json"
    heroes = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(source, {"version": 1, "combos": SOURCE_COMBOS[:1]})
    _write_json(heroes, HEROES)

    dialog = CombosImportDialog(_hero_manager(), heroes_path=heroes, output_path=output)
    dialog._source_edit.setText(str(source))
    notices: list = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda *args, **kwargs: notices.append(args)
    )
    monkeypatch.setattr(dialog, "_show_result_box", lambda report: None)
    rejected: list[bool] = []
    dialog.rejected.connect(lambda: rejected.append(True))

    dialog._on_accept()
    assert dialog._worker is not None
    dialog._worker.wait()
    _app().processEvents()  # 派发结果信号与 finished→_retire（排队 deleteLater）
    _app().processEvents()  # DeferredDelete 生效，C++ 对象销毁
    assert dialog._worker is None, "线程结束后应摘引用，否则 isRunning 抛 RuntimeError"

    dialog.reject()  # 修复前此处抛错，super().reject() 执行不到、对话框关不掉
    assert rejected == [True], "导入完成后应放行关闭"

    dialog._on_accept()  # 修复前此处同样触悬空引用
    assert dialog._worker is not None, "二次导入应能启动新 worker"
    dialog._worker.wait()
    _app().processEvents()


def _sample_report(imported: int) -> dict:
    """最小完整报告结构（键与 run_import 的初始 dict 对齐）。"""
    return {
        "total": 2,
        "matched": 2,
        "hero_hits": {},
        "imported": imported,
        "unmatched": [{"index": 1, "hero1": "未知武将", "hero2": "刘备"}],
        "duplicates": [],
        "invalid": [],
        "seat_stats": {"parsed": 1, "none": 0, "partial": 0, "unparsed": 1},
        "seat_review": [],
        "position_mismatch": [],
        "manual_kept": [],
        "manual_collisions": [],
        "deleted_skipped": [],
        "removed_stale": [],
    }


def test_import_result_box_summary_counts() -> None:
    """摘要正文：主句 + 座次解析 + 非空明细块计数，空块不列。"""
    summary = CombosImportDialog._build_summary(_sample_report(imported=1))
    assert "源 2 条 → 写入 1 条" in summary
    assert "成功 1 + 无要求 0 + 部分 0 + 失败 1" in summary
    assert "未匹配 1" in summary
    assert "重复" not in summary, "空明细块不应出现在摘要"


def test_import_result_box_shown_and_accepts_on_ok(monkeypatch) -> None:
    """导入结束弹完成提示，点确定后 accept 关闭对话框（imported=0 同样弹）。"""
    _app()
    dialog = CombosImportDialog(_hero_manager())
    exec_calls: list = []
    accepted: list = []
    monkeypatch.setattr(QMessageBox, "exec", lambda self: exec_calls.append(1))
    monkeypatch.setattr(CombosImportDialog, "accept", lambda self: accepted.append(1))

    dialog._show_result_box(_sample_report(imported=0))

    assert exec_calls, "写入 0 条也应弹出完成提示"
    assert accepted, "点确定应关闭对话框"
    assert "写入 0 条" in CombosImportDialog._build_summary(_sample_report(imported=0))


# ---------------------------------------------------------------
# 按武将导入页签
# ---------------------------------------------------------------

def _tags(dialog: CombosImportDialog) -> list:
    layout = dialog._hero_tags_layout
    return [item.widget() for i in range(layout.count()) if (item := layout.itemAt(i)) is not None]


def test_dialog_defaults_to_full_tab_and_tab_switch_keeps_state(monkeypatch) -> None:
    """默认停在「全量导入」；切页签不重置已选文件与已选武将，也不触发导入。"""
    _app()
    dialog = CombosImportDialog(_hero_manager())
    tabs = dialog._mode_tabs
    assert tabs.currentIndex() == 0
    assert [tabs.tabText(i) for i in range(tabs.count())] == ["全量导入", "按武将导入"]
    dialog._source_edit.setText("keep.json")
    tabs.setCurrentIndex(1)
    _install_fake_picker(monkeypatch, [{"id": 1, "name": "刘备"}])
    dialog._on_pick_heroes()

    tabs.setCurrentIndex(0)
    tabs.setCurrentIndex(1)

    assert dialog._source_edit.text() == "keep.json"
    assert dialog._selected_heroes == {1: "刘备"}
    assert dialog._worker is None, "切换页签本身不得触发导入"


def test_hero_tab_requires_at_least_one_hero(monkeypatch) -> None:
    """按武将页签：未选武将时导入按钮置灰并说明；选后可用；移除至 0 个再置灰；全量页签恒可用。"""
    _app()
    dialog = CombosImportDialog(_hero_manager())
    accept = dialog._footer.accept_button
    dialog._mode_tabs.setCurrentIndex(1)
    assert not accept.isEnabled()
    assert dialog._hero_status_label.text() == "请先选择至少一名武将"
    assert dialog._hero_tags_scroll.isHidden()

    _install_fake_picker(monkeypatch, [{"id": 1, "name": "刘备"}, {"id": 2, "name": "孙权"}])
    dialog._on_pick_heroes()
    assert accept.isEnabled()
    assert dialog._hero_status_label.text() == "已选 2 名武将"
    assert not dialog._hero_tags_scroll.isHidden()
    assert [tag.text() for tag in _tags(dialog)] == ["刘备  ×", "孙权  ×"]

    _tags(dialog)[0].click()  # 已选标签可单独移除
    assert dialog._selected_heroes == {2: "孙权"}
    assert [tag.text() for tag in _tags(dialog)] == ["孙权  ×"]

    dialog._remove_hero(2)
    assert not accept.isEnabled(), "已选武将全部移除后不可执行导入"
    assert dialog._hero_status_label.text() == "请先选择至少一名武将"

    dialog._mode_tabs.setCurrentIndex(0)
    assert accept.isEnabled(), "全量页签不依赖武将选择"


def test_hero_picker_cancel_keeps_selection_and_echoes_current(monkeypatch) -> None:
    """选择器取消不动已选；再次打开带回当前已选（在原有基础上增删而非从零开始）。"""
    _app()
    dialog = CombosImportDialog(_hero_manager())
    _install_fake_picker(monkeypatch, [{"id": 1, "name": "刘备"}])
    dialog._on_pick_heroes()

    reopened = _install_fake_picker(
        monkeypatch, [{"id": 2, "name": "孙权"}], result=QDialog.DialogCode.Rejected
    )
    dialog._on_pick_heroes()

    assert dialog._selected_heroes == {1: "刘备"}
    assert reopened[0]["initial_selected_ids"] == [1]


def test_hero_tab_imports_only_selected_heroes(tmp_path: Path, monkeypatch) -> None:
    """按武将导入端到端：仅所选武将相关的配队入库，报告标注模式/名单/命中数/未删除。"""
    _app()
    source = tmp_path / "data.json"
    heroes = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(source, {"version": 1, "combos": HERO_SOURCE_COMBOS})
    _write_json(heroes, HEROES + [{"id": 3, "name": "吕布"}])
    dialog = CombosImportDialog(_hero_manager(), heroes_path=heroes, output_path=output)
    dialog._source_edit.setText(str(source))
    emitted: list[int] = []
    dialog.combos_imported.connect(emitted.append)
    boxes: list[dict] = []
    monkeypatch.setattr(dialog, "_show_result_box", lambda report: boxes.append(report))
    _install_fake_picker(monkeypatch, [{"id": 2, "name": "孙权"}])
    dialog._mode_tabs.setCurrentIndex(1)
    dialog._on_pick_heroes()

    dialog._on_accept()
    assert not dialog._mode_tabs.isEnabled(), "导入进行中锁住页签"
    assert dialog._worker is not None
    dialog._worker.wait()
    _app().processEvents()

    assert dialog._mode_tabs.isEnabled()
    assert emitted == [2]
    report = boxes[0]
    assert report["matched"] == 2 and report["imported"] == 2
    assert report["hero_hits"] == {"孙权": 2}
    assert report["unmatched"] == []  # 刘备+未知武将 与孙权无关：不参与、不进报告
    pairs = {(c["hero1_id"], c["hero2_id"]) for c in json.loads(output.read_text(encoding="utf-8"))}
    assert pairs == {(1, 2), (2, 3)}
    report_text = dialog._report_browser.toPlainText()
    assert "导入完成：源 3 条 → 命中 2 条 → 写入 2 条" in report_text
    assert "按指定武将导入（1 名）：孙权" in report_text
    assert "每武将命中：孙权 2 条" in report_text
    assert "本次导入未删除任何已有配队。" in report_text
    summary = CombosImportDialog._build_summary(report)
    assert summary.startswith("源 3 条 → 命中 2 条 → 写入 2 条\n按指定武将导入（1 名）：孙权\n")


def test_hero_tab_failure_restores_tabs_and_selection(tmp_path: Path, monkeypatch) -> None:
    """按武将页签导入失败：页签恢复可用、已选武将保留，便于换文件重试。"""
    _app()
    source = tmp_path / "broken.json"
    source.write_text("{invalid", encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)
    output = tmp_path / "combos.json"
    dialog = CombosImportDialog(_hero_manager(), heroes_path=heroes, output_path=output)
    dialog._source_edit.setText(str(source))
    monkeypatch.setattr(QMessageBox, "critical", lambda *args, **kwargs: None)
    _install_fake_picker(monkeypatch, [{"id": 1, "name": "刘备"}])
    dialog._mode_tabs.setCurrentIndex(1)
    dialog._on_pick_heroes()

    dialog._on_accept()
    assert dialog._worker is not None
    dialog._worker.wait()
    _app().processEvents()

    assert dialog._mode_tabs.isEnabled()
    assert dialog._selected_heroes == {1: "刘备"}
    assert dialog._footer.accept_button.isEnabled()
    assert not output.exists()


def test_hero_report_lists_zero_hit_hero() -> None:
    """报告明示命中 0 条的武将；全量报告不出现任何按武将导入的文案。"""
    full = _sample_report(imported=1)
    assert CombosImportDialog._hero_lines(full) == []
    assert "按指定武将" not in CombosImportDialog._build_summary(full)

    hero = {**_sample_report(imported=1), "matched": 1, "hero_hits": {"刘备": 1, "孙权": 0}}
    summary = CombosImportDialog._build_summary(hero)
    assert summary.startswith("源 2 条 → 命中 1 条 → 写入 1 条\n按指定武将导入（2 名）：刘备、孙权\n")
    assert "每武将命中：刘备 1 条 · 孙权 0 条" in summary
    assert "本次导入未删除任何已有配队。" in summary
    assert CombosImportDialog._format_report(hero).startswith(
        "导入完成：源 2 条 → 命中 1 条 → 写入 1 条\n按指定武将导入（2 名）：刘备、孙权"
    )


def test_browse_remembers_last_source_dir(tmp_path: Path, monkeypatch) -> None:
    """选中文件后写入上次目录，文件对话框以此为起点（此前只读不写，记忆从未生效）。"""
    _app()
    store: dict = {}
    monkeypatch.setattr(
        "src.ui.data_admin.combos_import_dialog.QSettings",
        lambda org, app: SimpleNamespace(
            value=lambda key, default=None: store.get(key, default),
            setValue=lambda key, value: store.__setitem__(key, value),
        ),
    )
    chosen = tmp_path / "exports" / "data.json"
    chosen.parent.mkdir(parents=True)
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args, **kwargs: (str(chosen), ""))
    dialog = CombosImportDialog(_hero_manager())

    dialog._on_browse()

    assert dialog._source_edit.text() == str(chosen)
    assert store == {"combos_import/last_dir": str(chosen.parent)}
    assert _default_source_dir() == chosen.parent
