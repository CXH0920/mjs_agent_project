# -*- coding: utf-8 -*-
"""页内工作区承载（maintenance_workbench_host）：放得下进页内、放不下独立窗口、实例复用、
放大 / 还原、离开回到原面板、Esc、默认比例、语料写盘上报、任务互斥与快照作废。"""

from __future__ import annotations

import os
import shutil
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QPoint, Qt
from PySide6.QtGui import QKeyEvent
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox, QWidget
from src.config.atomic_write import atomic_write_text
from src.ui.maintenance import maintenance_workbench_host as host_module
from src.ui.maintenance.maintenance_workbench_host import LIST_WIDTH_CAP, MaintenanceWorkbenchHost
from src.ui.maintenance.maintenance_workspace import MaintenanceWorkspace

from tests.test_corpus_validity_dialog import NO_IMPACT, _app, _labels, _prejudge
from tests.test_corpus_validity_dialog import _root as _validity_root
from tests.test_index_refinement_dialog import _curated_corpus, _hit

CARD_FILE = "卡牌RAG语料.json"
GUIDE_FILE = "武将攻略RAG语料.json"
COMBO_FILE = "组合RAG语料.json"


def _root(tmp_path: Path) -> Path:
    """带判定语料与精化语料的临时项目：两类工作台都能建出来。"""
    root = _validity_root(tmp_path / "v")
    shutil.copy(_curated_corpus(tmp_path / "r") / CARD_FILE, root / "data" / "rag_corpus" / CARD_FILE)
    return root


def _host(tmp_path: Path, width: int = 1200) -> tuple[MaintenanceWorkbenchHost, MaintenanceWorkspace]:
    """右工作区 width 宽（左栏两个可编辑对象「甲」「乙」）+ 承载者。"""
    _app()
    workspace = MaintenanceWorkspace()
    workspace.add_group("维护对象", 2)
    for key in ("甲", "乙"):
        workspace.add_source(key, f"{key}语料", QWidget())
    host = MaintenanceWorkbenchHost(_root(tmp_path), workspace)
    workspace.resize(width, 800)
    workspace.show()
    QApplication.processEvents()
    return host, workspace


def _corpus(host: MaintenanceWorkbenchHost, name: str) -> Path:
    return host._corpus_dir / name


def _bump(path: Path, offset: int) -> None:
    """把文件修改时间拨到未来 offset 秒（每次拨不一样的值才算一次新的写盘）。"""
    moment = time.time() + offset
    os.utime(path, (moment, moment))


def _esc(widget: QWidget) -> None:
    """向控件投递一次 Esc 按键（等同用户在该控件上按 Esc）。"""
    QApplication.sendEvent(widget, QKeyEvent(
        QEvent.Type.KeyPress, Qt.Key.Key_Escape, Qt.KeyboardModifier.NoModifier))


def _close(host: MaintenanceWorkbenchHost, workspace: MaintenanceWorkspace) -> None:
    host.invalidate()  # 连带放大中的独立窗口一并销毁
    workspace.close()


def _expected_list_width(splitter) -> int:
    return min(LIST_WIDTH_CAP, max(splitter.widget(0).minimumSizeHint().width(), splitter.width() // 3))


def test_embeds_in_workspace_when_it_fits(tmp_path: Path) -> None:
    """右侧工作区放得下：进页内（入栈置顶、左栏不选中、工作台成为子控件），清单区按默认比例。"""
    host, workspace = _host(tmp_path)
    host.open_validity("combo")
    page = host._pages["validity"]
    assert workspace.stack.currentWidget() is page.scroll
    assert workspace.current_source_key() == ""  # 页内工作区不对应任何左栏项
    assert not page.widget.isWindow() and not page.widget.isHidden()
    assert host.state() == ("有效性判定", False)
    QApplication.processEvents()  # 默认比例要等布局完成（延后一拍）
    splitter = page.widget._splitter
    assert splitter.sizes() == [_expected_list_width(splitter),
                                splitter.width() - splitter.handleWidth() - _expected_list_width(splitter)]
    _close(host, workspace)


def test_shutdown_releases_running_suggestions(tmp_path: Path, monkeypatch) -> None:
    """主窗口关闭：精化页在途的 LLM 建议被中止并释放生成器——线程不能随窗口销毁；
    没建过精化页时是空操作。"""
    host, workspace = _host(tmp_path)
    host.shutdown()
    host.open_refinement([])
    released: list[int] = []
    monkeypatch.setattr(host._pages["refinement"].widget, "release_suggestions", lambda: released.append(1))

    host.shutdown()

    assert released == [1]
    _close(host, workspace)


def test_embedded_workbench_stays_at_page_origin(tmp_path: Path) -> None:
    """页内工作台钉在页容器原点：嵌入的 QDialog 每次显示都会把自己居中摆放，页容器没有布局，
    不钉就被挪走——右下被裁掉而滚动区又报无可滚动（判定页的「关闭」、精化页底部操作行看不到）。
    首次进入、关闭再进、放大后还原、进入时工作区还没显示（显示事件推迟到父级显示时）都在原点。"""
    host, workspace = _host(tmp_path)
    host.open_validity("combo")
    page = host._pages["validity"]
    assert page.widget.pos() == QPoint(0, 0) and page.widget.size() == page.host.size()

    page.widget.reject()
    host.open_validity("combo")
    assert page.widget.pos() == QPoint(0, 0)

    host.toggle_zoom()
    host.toggle_zoom()
    assert page.widget.pos() == QPoint(0, 0)

    host.open_validity("guide")  # 同一个实例换类型再进
    assert page.widget.pos() == QPoint(0, 0)

    host.invalidate()
    workspace.hide()
    host.open_validity("combo")
    widget = host._pages["validity"].widget
    assert not widget.isVisible()  # 父级未显示：工作台的显示事件还没到，到了也不能被挪走
    workspace.show()
    QApplication.processEvents()
    assert widget.isVisible() and widget.pos() == QPoint(0, 0)
    _close(host, workspace)


def test_refinement_always_opens_as_window(tmp_path: Path) -> None:
    """索引精化只以独立窗口打开（2026-12-20 起）：右侧再宽也不嵌进页内，位置与大小跟主窗口，
    不提供「放大 / 还原」；关闭窗口回到对象面板，再进仍是独立窗口。"""
    host, workspace = _host(tmp_path)  # 1200 宽：有效性判定放得下页内
    host.open_refinement([])
    page = host._pages["refinement"]
    assert page.zoomed and page.widget.isWindow() and host.state() == ("索引精化", True)
    assert not host.can_embed()
    assert page.widget.geometry().topLeft() == workspace.window().geometry().topLeft()
    assert workspace.stack.indexOf(page.scroll) < 0 and workspace.current_source_key() == "甲"

    page.widget.reject()
    assert workspace.current_source_key() == "甲" and host.state() == ("", False)
    host.open_refinement([])
    assert page.zoomed and page.widget.isWindow()
    _close(host, workspace)


def test_review_focus_locates_in_the_open_page_instead_of_rebuilding(tmp_path: Path) -> None:
    """「去复核」不为定位另起一个新页面：命中与语料都没变时复用已打开的页面，在里面切到「待复核」
    并定位到该级别第一条；有未保存内容时连定位也不做（不替用户切走正在编辑的范围）。"""
    host, workspace = _host(tmp_path)
    hits = [_hit("card_3_已精化", "skill", "2026-08-14", "2026-09-01")]
    host.open_refinement(hits)
    dialog = host._pages["refinement"].widget
    assert dialog._scope_buttons["pending"].isChecked()  # 普通打开停在「待精化」

    host.open_refinement(hits, "skill")

    assert host._pages["refinement"].widget is dialog and host.state() == ("索引精化", True)
    assert dialog._scope_buttons["review"].isChecked()
    assert dialog._current is not None and dialog._current.block_id == "card_3_已精化"

    dialog._scope_buttons["curated"].click()  # 用户自己切到了别的范围、改了内容没保存
    dialog._dirty = True
    host.open_refinement(hits, "skill")
    assert host._pages["refinement"].widget is dialog and dialog._scope_buttons["curated"].isChecked()
    _close(host, workspace)


def test_opens_as_window_matching_host_when_too_narrow(tmp_path: Path) -> None:
    """工作区太窄放不下：不入页内、不撑宽工作区，以工作区所在窗口为父的独立窗口打开——位置与
    大小跟该窗口一致（不铺满全屏）；此时点「还原」因仍放不下而收起窗口，回到进入前的对象面板。"""
    host, workspace = _host(tmp_path, width=700)
    width = workspace.width()
    host.open_validity("guide")
    page = host._pages["validity"]
    assert page.widget.isWindow() and page.widget.parent() is workspace.window()
    # 同位；大小跟主窗口，但不小于工作台自己的最小尺寸：主窗口比它窄时按最小尺寸，否则与主窗口同尺寸
    # （最小尺寸随字体度量走——Windows 上最小宽度比 700 宽的宿主还宽，Ubuntu 的 CI 上只有 619）
    assert page.widget.geometry().topLeft() == workspace.window().geometry().topLeft()
    assert page.widget.size() == workspace.window().size().expandedTo(page.widget.minimumSizeHint())
    assert not page.widget.isMaximized()
    assert not page.widget.isHidden()
    assert workspace.stack.indexOf(page.scroll) < 0
    assert workspace.width() == width
    assert workspace.current_source_key() == "甲"
    assert host.state() == ("有效性判定", True)

    host.toggle_zoom()
    assert not page.zoomed and not page.widget.isVisible()
    assert host.state() == ("", False)
    _close(host, workspace)


def test_zoomed_workbench_is_maximized_only_when_host_is(tmp_path: Path) -> None:
    """主窗口最大化时，独立窗口跟着最大化；主窗口恢复普通大小后再放大，就与主窗口同位同大小。"""
    host, workspace = _host(tmp_path, width=700)
    workspace.showMaximized()
    QApplication.processEvents()
    host.open_validity("guide")
    page = host._pages["validity"]
    assert page.widget.isWindow() and page.widget.isMaximized()

    workspace.showNormal()
    QApplication.processEvents()
    host.toggle_zoom()  # 还原：仍放不下，停在对象面板
    host.open_validity("guide")  # 再次进入：不再最大化，与主窗口同位
    assert page.widget.isWindow() and not page.widget.isMaximized()
    assert page.widget.geometry().topLeft() == workspace.window().geometry().topLeft()
    _close(host, workspace)


def test_reenter_reuses_instance_and_keeps_filters(tmp_path: Path) -> None:
    """再次进入复用实例：搜索、清单分组与选中保留；换一种语料类型进入是同一实例切类型。"""
    host, workspace = _host(tmp_path)
    host.open_validity("combo")
    dialog = host._pages["validity"].widget
    dialog._list_pane.mode_buttons["unit"].click()  # 按条目下按配对名搜索
    dialog._list_pane.search_edit.setText("韩信")
    dialog._list_pane.apply_filter()
    dialog.reject()  # 工作台自己的「关闭」
    assert workspace.current_source_key() == "甲"  # 回到进入前的对象面板
    assert host.state() == ("", False)

    host.open_validity("combo")
    assert host._pages["validity"].widget is dialog
    assert dialog._list_pane.search_edit.text() == "韩信"
    assert dialog._list_pane.mode_buttons["unit"].isChecked()  # 点过的分组不回落到默认
    assert _labels(dialog) and all("韩信" in label for label in _labels(dialog))
    assert workspace.stack.currentWidget() is host._pages["validity"].scroll

    host.open_validity("guide")
    assert host._pages["validity"].widget is dialog
    assert dialog._kind_buttons["guide"].isChecked()
    _close(host, workspace)


def test_escape_leaves_page_only_in_zoom_window(tmp_path: Path) -> None:
    """页内形态吞掉 Esc（在搜索框里误按不离开）；放大窗口里 Esc 关闭窗口，等同「还原」。"""
    host, workspace = _host(tmp_path)
    host.open_validity("guide")
    page = host._pages["validity"]
    _esc(page.widget._list_pane.search_edit)
    _esc(page.widget)
    assert workspace.stack.currentWidget() is page.scroll and host.state() == ("有效性判定", False)

    host.toggle_zoom()
    _esc(page.widget)
    assert host.state() == ("有效性判定", False)  # 放得下：回到页内
    assert workspace.stack.currentWidget() is page.scroll and not page.widget.isHidden()
    _close(host, workspace)


def test_zoom_toggle_moves_same_instance(tmp_path: Path) -> None:
    """放大 / 还原是同一个实例换地方显示：选中不丢；放大期间右侧回到对象面板，还原后回页内并恢复默认比例。"""
    host, workspace = _host(tmp_path)
    host.open_validity("combo")
    page = host._pages["validity"]
    page.widget._splitter.setSizes([480, 200])  # 用户拖过的比例
    page.widget._list_pane.mode_buttons["unit"].click()  # 按条目下选中配对
    page.widget._select_label("如姬 + 韩信")

    host.toggle_zoom()
    assert host.state() == ("有效性判定", True) and page.widget.isWindow()
    assert workspace.current_source_key() == "甲"
    host.toggle_zoom()
    assert host.state() == ("有效性判定", False) and not page.widget.isWindow()
    assert workspace.stack.currentWidget() is page.scroll
    assert page.widget._current.label == "如姬 + 韩信"
    QApplication.processEvents()
    splitter = page.widget._splitter
    assert splitter.sizes()[0] == _expected_list_width(splitter)
    _close(host, workspace)


def test_leaving_by_nav_hides_page_but_keeps_it(tmp_path: Path) -> None:
    """点左栏别的事项离开页内工作区：右侧切过去、状态清空（放大按钮随之隐藏），页留在栈里可回。"""
    host, workspace = _host(tmp_path)
    states: list[tuple[str, bool]] = []
    host.page_changed.connect(lambda: states.append(host.state()))
    host.open_validity("guide")
    page = host._pages["validity"]

    workspace.nav.select("乙")

    assert workspace.current_source_key() == "乙" and states[-1] == ("", False)
    assert workspace.stack.indexOf(page.scroll) >= 0
    host.open_validity("guide")
    assert workspace.stack.currentWidget() is page.scroll
    page.widget.reject()
    assert workspace.current_source_key() == "乙"  # 回到离开页内工作区前（进入时）所在的那一项
    _close(host, workspace)


def test_opening_another_workbench_collects_zoomed_one(tmp_path: Path) -> None:
    """都放不下时各自放大：打开第二个工作台会把第一个的放大窗口收回（状态不丢）；
    放大窗口还开着时再次进入同一工作台不另开窗口，也不重置用户拖出来的窗口位置。"""
    host, workspace = _host(tmp_path, width=700)
    host.open_refinement([])
    refinement = host._pages["refinement"]
    assert refinement.zoomed

    host.open_validity("guide")
    assert not refinement.zoomed and not refinement.widget.isVisible()
    assert host.state() == ("有效性判定", True)

    validity = host._pages["validity"].widget
    validity.move(40, 40)  # 用户把放大窗口拖到了别处
    moved = validity.pos()
    host.open_validity("combo")
    assert host.state() == ("有效性判定", True) and validity.isWindow()
    assert validity.pos() == moved  # 再次进入只提到前面，窗口位置不丢
    _close(host, workspace)


def test_corpus_watch_names_the_workbench_that_wrote(tmp_path: Path) -> None:
    """写盘上报：只有一组语料变了、且写它的那个工作台开着，才归到它名下；判定没改变注入状态、
    两组都变（外部同步）不归名；没有文件变化不上报；禁用态（任务期间）的写盘不上报。"""
    host, workspace = _host(tmp_path)
    host.open_refinement([])
    host.open_validity("guide")
    reported: list[str] = []
    host.corpus_changed.connect(reported.append)

    _bump(_corpus(host, CARD_FILE), 60)
    host._report_corpus_change()
    assert reported == ["索引精化"]
    host._report_corpus_change()
    assert reported == ["索引精化"]  # 没有新的写盘不重复上报

    _bump(_corpus(host, GUIDE_FILE), 61)
    host._report_corpus_change()
    assert reported == ["索引精化", ""]  # 判定只补记录、没改变注入状态：不提示重建向量索引
    host._pages["validity"].widget.index_outdated = True
    _bump(_corpus(host, COMBO_FILE), 62)
    host._report_corpus_change()
    assert reported == ["索引精化", "", "有效性判定"]

    _bump(_corpus(host, CARD_FILE), 63)
    _bump(_corpus(host, COMBO_FILE), 64)
    host._report_corpus_change()
    assert reported[-1] == ""  # 两组都变：无从认定是哪个工作台写的

    host.set_enabled(False)
    _bump(_corpus(host, CARD_FILE), 65)
    host._report_corpus_change()
    assert len(reported) == 4
    host.set_enabled(True)
    host._report_corpus_change()
    assert len(reported) == 4  # 恢复启用以当下为准，任务期间的写盘不再补报
    _close(host, workspace)


def test_corpus_watch_names_workbench_only_when_it_is_open(tmp_path: Path) -> None:
    """没有工作台时语料被外部改写：只上报「有变化」让宿主刷新，不归到任何工作台名下。"""
    host, workspace = _host(tmp_path)
    reported: list[str] = []
    host.corpus_changed.connect(reported.append)
    _bump(_corpus(host, CARD_FILE), 60)
    host._report_corpus_change()
    assert reported == [""]
    _close(host, workspace)


def test_watched_corpus_write_reports_after_debounce(tmp_path: Path, monkeypatch) -> None:
    """真实目录监听：精化页开着时精化语料落盘，去抖后上报一次「索引精化」。"""
    monkeypatch.setattr(host_module, "WATCH_DEBOUNCE_MS", 100)
    host, workspace = _host(tmp_path)
    host.open_refinement([])
    reported: list[str] = []
    host.corpus_changed.connect(reported.append)
    path = _corpus(host, CARD_FILE)
    # 按产品的写法落盘（同目录临时文件 + 原子替换，与 atomic_write_json 同骨架）：Linux 的
    # inotify 对目录监听只报增删改名，不报既有文件的原地改写——原地 write_text 在 CI（Ubuntu）
    # 上不会触发 directoryChanged；Windows 后端两种写法都上报，本机发现不了
    atomic_write_text(path, path.read_text(encoding="utf-8"))

    QTest.qWait(900)

    assert reported == ["索引精化"]
    _close(host, workspace)


def test_refinement_snapshot_refreshes_unless_dirty(tmp_path: Path) -> None:
    """精化页快照过期（语料被改写、时效命中变了、要从头定位待复核）且没有未保存内容时重建实例；
    有未保存修改时不动它——语料、命中、定位怎么变都保留用户正在编辑的那一页。"""
    host, workspace = _host(tmp_path)
    host.open_refinement([])
    dialog = host._pages["refinement"].widget
    assert host.task_block_reason() == ""

    _bump(_corpus(host, CARD_FILE), 60)
    host.open_refinement([], "skill")
    assert host._pages["refinement"].widget is not dialog  # 语料变了 + 要定位：重建
    dialog = host._pages["refinement"].widget

    host.open_refinement([])
    assert host._pages["refinement"].widget is dialog  # 都没变：复用
    host.open_refinement([{"level": "skill", "block_id": "card_1_测试牌"}])
    assert host._pages["refinement"].widget is not dialog  # 命中变了：重建
    dialog = host._pages["refinement"].widget

    dialog._table.selectRow(0)
    dialog._dirty = True
    assert "未保存" in host.task_block_reason()
    _bump(_corpus(host, CARD_FILE), 61)
    host.open_refinement([{"level": "skill", "block_id": "card_2_半空牌"}], "skill")
    assert host._pages["refinement"].widget is dialog
    _close(host, workspace)


def test_refinement_reuses_instance_after_its_own_write(tmp_path: Path) -> None:
    """精化页自己写盘不算语料在别处被改写：关闭后再进复用原实例——会话里其它块的 LLM 建议、
    筛选与选中只存在于这个实例里，不能被重建冲掉。"""
    host, workspace = _host(tmp_path)
    host.open_refinement([])
    dialog = host._pages["refinement"].widget
    dialog._table.selectRow(0)  # 待精化池首行 card_1_测试牌
    dialog._field_editors["timing"].setPlainText("出牌阶段")
    dialog._session.record_llm_baseline("card_4_已生成", {"timing": "回合开始"})  # 批量建议留在会话里

    dialog._save_current()
    dialog.reject()
    host.open_refinement([])

    assert host._pages["refinement"].widget is dialog
    assert dialog._session.llm_baseline == {"card_4_已生成": {"timing": "回合开始"}}
    _close(host, workspace)


def test_reviewed_hit_leaving_audit_keeps_page_but_new_hit_rebuilds(tmp_path: Path) -> None:
    """页面里复核掉的命中会从审计里退场，再进不算命中变了：复用实例；
    新出现或内容变了的命中（页面不知道的官方调整）照常重建。"""
    host, workspace = _host(tmp_path)
    host.open_refinement([_hit("card_3_已精化", "skill", "2026-08-14", "2026-09-01")], "skill")
    dialog = host._pages["refinement"].widget
    assert dialog._current.block_id == "card_3_已精化"

    dialog._confirm_still_valid()
    host.open_refinement([])  # 重新审计：这条已不在命中里
    assert host._pages["refinement"].widget is dialog

    host.open_refinement([_hit("card_3_已精化", "skill", "2026-08-14", "2026-12-30")])
    assert host._pages["refinement"].widget is not dialog
    _close(host, workspace)


def test_refinement_close_confirms_discard(tmp_path: Path, monkeypatch) -> None:
    """精化窗口「关闭」沿用未保存确认：选否窗口留着，选是关闭并回到进入前的对象面板。"""
    host, workspace = _host(tmp_path)
    host.open_refinement([])
    page = host._pages["refinement"]
    page.widget._table.selectRow(0)
    page.widget._dirty = True
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question", lambda *_args, **_kwargs: next(answers))

    page.widget.reject()
    assert page.zoomed and not page.widget.isHidden() and host.state() == ("索引精化", True)
    page.widget.reject()
    assert workspace.current_source_key() == "甲" and host.state() == ("", False)
    _close(host, workspace)


def test_invalidate_drops_pages_and_restores_source(tmp_path: Path) -> None:
    """语料任务收尾作废快照：页移出栈、右侧回到进入前的对象面板，下次进入是重新读语料的新实例。"""
    host, workspace = _host(tmp_path)
    host.open_validity("guide")
    page = host._pages["validity"]

    host.invalidate()

    assert host._pages == {} and workspace.stack.indexOf(page.scroll) < 0
    assert workspace.current_source_key() == "甲" and host.state() == ("", False)
    host.open_validity("guide")
    assert host._pages["validity"].widget is not page.widget
    _close(host, workspace)


def test_disabling_covers_both_forms(tmp_path: Path) -> None:
    """任务期间禁用页内工作台：放大窗口与页内形态一并禁用，恢复启用后一并可用。"""
    host, workspace = _host(tmp_path, width=700)
    host.open_validity("guide")
    widget = host._pages["validity"].widget
    assert widget.isWindow()
    host.set_enabled(False)
    assert not widget.isEnabled()
    host.set_enabled(True)
    assert widget.isEnabled()

    workspace.resize(1200, 800)
    QApplication.processEvents()
    host.toggle_zoom()  # 还原：现在放得下，回页内
    assert not widget.isWindow()
    host.set_enabled(False)
    assert not widget.isEnabled()
    host.set_enabled(True)
    assert widget.isEnabled()
    _close(host, workspace)


def test_prejudge_request_is_forwarded_and_refresh_reloads_validity(tmp_path: Path) -> None:
    """判定页的「AI 预判」只上报意图：宿主转发语料类型（脚本由面板执行）；预判结束后宿主让判定页
    重读快照——选中不丢，预判结论挂到武将行上。还没有打开判定页时刷新是空操作。"""
    host, workspace = _host(tmp_path)
    requested: list[str] = []
    host.prejudge_requested.connect(requested.append)
    host.refresh_validity()
    host.open_validity("combo")
    dialog = host._pages["validity"].widget
    dialog._hero_pane.prejudge_button.click()
    assert requested == ["combo"]
    assert dialog._table.item(0, 1).text() == "1 条" and dialog._hero_pane.ai_badge.isHidden()

    _prejudge(host._root, {"如姬": NO_IMPACT})
    host.refresh_validity()
    assert _labels(dialog) == ["如姬"] and dialog._current.label == "如姬"
    assert workspace.stack.currentWidget() is host._pages["validity"].scroll  # 仍是页内那一页
    assert dialog._table.item(0, 1).text() == "1 条 · AI 预判不影响"
    assert (dialog._hero_pane.ai_badge.text(), dialog._hero_pane.judge_all_button.text()) == (
        "AI 预判不影响", "全部判有效（1 名武将 · 1 条）")
    _close(host, workspace)
