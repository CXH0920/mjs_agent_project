# -*- coding: utf-8 -*-
"""语料有效性判定对话框测试：类型切换、按武将 / 按条目分组、筛选、详情渲染、
整将与单条判定写回、措辞级豁免说明与待判定导航、AI 预判展示与全部判有效。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox
from src.business.rag import validity_prejudge_service as svc
from src.business.rag.corpus_validity_service import (
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    STATUS_PENDING,
    Prejudgment,
    group_units_by_hero,
    load_validity,
)
from src.ui.maintenance import corpus_validity_dialog as dialog_module
from src.ui.maintenance.corpus_validity_dialog import CorpusValidityDialog
from src.ui.maintenance.validity_hero_pane import NAMED_TOOLTIP
from src.ui.maintenance.validity_vocab import truncated_note
from src.ui.shared.style import TONE_NEUTRAL, TONE_PROPERTY, TONE_WARNING, WARNING

BASE = "2026-08-28"
GUIDE_FILE = "武将攻略RAG语料.json"
COMBO_FILE = "组合RAG语料.json"
TIMELINE = {"events": [
    {"date": "2026-03-26", "hero": "韩信", "change_type": "增强",
     "skills": [{"skill": "背水一战", "change": "移除销毁"}], "source": "init"},
    {"date": "2026-09-10", "hero": "如姬", "change_type": "增强",
     "skills": [{"skill": "窃符救赵", "before": "出牌阶段开始时", "after": "出牌阶段限1次"}],
     "source": "announcement", "ref": "https://x/226", "announcement_title": "停服更新预告"},
    {"date": "2026-09-10", "hero": "苏武", "change_type": "新增", "skills": ["汉使北牧"], "source": "init"},
    {"date": "2026-10-01", "hero": "法正", "change_type": "削弱",
     "skills": [{"skill": None, "change": "体力上限改为3"}], "source": "init"},
]}
# 基线之后的韩信调整：「如姬 + 韩信」同时被两名武将触发，「苏武 + 韩信」只被韩信触发
HANXIN_CHANGE_EVENT = {
    "date": "2026-11-01", "hero": "韩信", "change_type": "削弱",
    "skills": [{"skill": "背水一战", "before": "摸两张牌", "after": "摸一张牌"}],
    "source": "announcement", "ref": "https://x/228", "announcement_title": "平衡性调整"}
# 措辞级调整：只把逗号改成句号、删了一个空格
WORDING_ONLY_EVENT = {
    "date": "2026-09-20", "hero": "如姬", "change_type": "调整",
    "skills": [{"skill": "窃符救赵", "before": "出牌阶段开始时，你可将一张手牌 交给其他角色。",
                "after": "出牌阶段开始时。你可将一张手牌交给其他角色。"}],
    "source": "announcement", "ref": "https://x/227", "announcement_title": "文本修正"}


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _digest(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _bound(verdict: str, text: str, reviewed_at: str) -> dict:
    return {"verdict": verdict, "reviewed_at": reviewed_at, "note": "", "content_md5": _digest(text)}


def _guide(hero: str, index: int, text: str, **extra) -> dict:
    block = {"block_id": f"guide_{hero}_{index}", "hero": hero, "section": f"章节{index}",
             "text": text, "as_of": BASE, "is_current": "true", "content_md5": _digest(text)}
    block.update(extra)
    return block


def _combo(a: str, b: str, pub_date: str = "", suffix: str = "", **extra) -> dict:
    # 深解/按曲拆的块只有机制正文，没有视频亮点（与构建脚本产出一致）
    highlight = "" if ("mechanism" in extra or "song" in extra) else f"{a}+{b}亮点"
    block = {"block_id": f"combo_{a}_{b}{suffix}", "hero_a": a, "hero_b": b, "highlight": highlight,
             "bv": "", "pub_date": pub_date, "mechanism": "", "source_md": "", "song": ""}
    block.update(extra)
    return block


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _root(tmp_path: Path, extra_events: list[dict] | None = None) -> Path:
    root = tmp_path / "proj"
    _write(root / "data" / "mjs_adjustments.json",
           {"events": [*TIMELINE["events"], *(extra_events or [])]})
    _write(root / "data" / "rag_corpus" / GUIDE_FILE, [
        _guide("如姬", 1, "窃符救赵是如姬的核心技能"),
        _guide("如姬", 2, "如姬的运营思路"),
        _guide("韩信", 1, "背水一战是韩信的核心技能"),
        _guide("苏武", 1, "苏武的汉使北牧让他获得牌"),
        _guide("法正", 1, "法正攻略", validity=_bound("valid", "法正攻略", "2026-10-15")),
        _guide("法正", 2, "法正进阶", validity=_bound("valid", "法正进阶", "2026-09-01")),
        _guide("张郃", 1, "张郃攻略", validity=_bound("invalid", "张郃攻略", "2026-12-01")),
    ])
    _write(root / "data" / "rag_corpus" / COMBO_FILE, [
        _combo("主父偃", "陈到", "2026-08-18"),
        _combo("如姬", "韩信", "2026-09-01"),
        _combo("苏武", "韩信"),
        _combo("孟尝君", "黄月英", "2026-08-01"),
        _combo("孟尝君", "黄月英", suffix="_1", song="第一曲：定情", mechanism="曲解一"),
        _combo("孟尝君", "黄月英", suffix="_2", song="第二曲：离殇", mechanism="曲解二"),
    ])
    return root


def _labels(dialog: CorpusValidityDialog) -> list[str]:
    return [row.label for row in dialog._list_pane.visible_rows]


def _unit_mode(dialog: CorpusValidityDialog) -> None:
    """切到按条目：逐条清单与判定记录的浏览口径。"""
    dialog._list_pane.mode_buttons["unit"].click()


def _shown(dialog: CorpusValidityDialog) -> CorpusValidityDialog:
    dialog.show()
    QApplication.processEvents()
    return dialog


def _click_unit(pane, row: int) -> None:
    """点武将详情「名下条目」表的第 row 行（等同用户点击）。"""
    table = pane.unit_table
    QTest.mouseClick(table.viewport(), Qt.MouseButton.LeftButton,
                     Qt.KeyboardModifier.NoModifier, table.visualItemRect(table.item(row, 0)).center())


def _click_status(dialog: CorpusValidityDialog, text: str) -> None:
    next(button for button in dialog._list_pane.status_group.buttons() if button.text() == text).click()


def _select(dialog: CorpusValidityDialog, label: str) -> None:
    dialog._select_label(label)
    assert dialog._current is not None and dialog._current.label == label


def _blocks(root: Path, file_name: str = GUIDE_FILE) -> dict[str, dict]:
    data = json.loads((root / "data" / "rag_corpus" / file_name).read_text(encoding="utf-8"))
    return {block["block_id"]: block for block in data}


def _row_texts(table, row: int) -> list[str]:
    return [table.item(row, column).text() for column in range(table.columnCount())]


# AI 预判结论（攻略的条目名是武将名，配队是配对名；model / judged_at 留空，徽标说明只拼非空项）
NO_IMPACT = Prejudgment(PREJUDGE_NO_IMPACT, reason="只是数值调整")
IMPACT_GUIDE = Prejudgment(PREJUDGE_IMPACT, ("韩信",), "背水一战摸牌数变了")
IMPACT_COMBO = Prejudgment(PREJUDGE_IMPACT, ("苏武 + 韩信",), "背水一战摸牌数变了")


def _prejudge(root: Path, results: dict[str, Prejudgment]) -> None:
    """把各武将的 AI 预判写进本地缓存（条目经服务按当前依据生成：指纹对得上，判定页读得到）。"""
    units = [unit for unit in load_validity(root) if unit.status == STATUS_PENDING]
    cache = {}
    for kind in dict.fromkeys(unit.kind for unit in units):  # 与脚本一致：按语料类型各自归并
        for group in group_units_by_hero(unit for unit in units if unit.kind == kind):
            if group.hero in results:
                cache[svc.entry_key(group)] = svc.entry_of(group, results[group.hero])
    svc.save_cache(root, cache)


# ---------------------------------------------------------------
# 清单分组：按武将 / 按条目
# ---------------------------------------------------------------

def test_opens_in_hero_mode_with_one_row_per_adjusted_hero(tmp_path: Path) -> None:
    """有待判定时清单默认按武将：一名被调整武将一行，详情是武将详情（证据只展示一次、
    名下条目、整将判定）；行行都是待判定，状态筛选收起。"""
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    assert _labels(dialog) == ["如姬"]  # 只有「如姬 + 韩信」待判定，且只由如姬触发
    assert dialog._list_pane.hero_mode and dialog._list_pane.mode_buttons["hero"].isChecked()
    assert dialog._list_pane.status_row.isHidden()
    assert dialog._next_button.text() == "下一名待判定 ▸"
    assert dialog._detail_stack.currentWidget() is dialog._hero_pane
    pane = dialog._hero_pane
    assert (pane.title_label.text(), pane.count_badge.text(), pane.status_badge.text()) == ("如姬", "1 条", "⚠ 待判定")
    assert pane.banner.message_label.text() == "最近调整 2026-09-10 · 共 1 次调整 · 可整将判定有效 1 条"
    assert "窃符救赵" in pane.evidence_scroll.label.text() and not pane.evidence_scroll.isHidden()
    assert _row_texts(pane.unit_table, 0) == ["如姬 + 韩信", "基线 09-01 · 调整 09-10", "可整将判定"]
    assert pane.unit_table.item(0, 0).toolTip() == "combo_如姬_韩信"
    assert pane.judge_button.text() == "整将全部判定有效（1）" and pane.judge_button.isEnabled()
    dialog.close()

    dialog = CorpusValidityDialog(_root(tmp_path / "again"))  # 攻略：最近调整越新越靠前
    assert _labels(dialog) == ["法正", "如姬"]
    assert [dialog._list_pane.table.item(row, 2).text() for row in range(2)] == ["⚠ 待判定"] * 2
    dialog.close()


def test_mode_buttons_switch_rows_and_keep_explicit_choice(tmp_path: Path) -> None:
    """点「按条目」回到逐条清单（状态筛选回来）；点过之后不再跟随默认落点——
    没有待判定也停在用户选的分组里。"""
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    _unit_mode(dialog)
    assert not dialog._list_pane.hero_mode and dialog._list_pane.mode_buttons["unit"].isChecked()
    assert set(_labels(dialog)) == {"主父偃 + 陈到", "如姬 + 韩信", "苏武 + 韩信", "孟尝君 + 黄月英"}
    assert not dialog._list_pane.status_row.isHidden()
    assert dialog._detail_stack.currentWidget() is dialog._detail_pane
    assert dialog._next_button.text() == "下一条待判定 ▸"
    # 按条目下选了「已失效」再切回按武将：状态筛选收起并回到「全部」，不筛出空清单
    _click_status(dialog, "已失效")
    dialog._list_pane.mode_buttons["hero"].click()
    assert _labels(dialog) == ["如姬"] and dialog._list_pane.status_filter == "all"
    dialog.close()

    quiet = tmp_path / "quiet"
    _write(quiet / "data" / "rag_corpus" / GUIDE_FILE, [_guide("韩信", 1, "攻略")])
    dialog = CorpusValidityDialog(quiet)
    assert dialog._list_pane.mode_buttons["unit"].isChecked()  # 没有待判定：落到按条目
    dialog._list_pane.mode_buttons["hero"].click()
    assert _labels(dialog) == [] and not dialog._list_pane.empty_state.isHidden()
    assert dialog._current is None
    assert dialog._hero_pane.title_label.text() == "未选择武将"
    dialog.close()


def test_hero_mode_reentry_keeps_selected_hero_and_note(tmp_path: Path) -> None:
    """页内工作区每次进入都重读快照：按武将时保持选中的武将与输入到一半的备注。"""
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    _select(dialog, "如姬")
    dialog._hero_pane.note_edit.setText("机制没变，待确认")
    dialog.show_kind("combo")
    assert _labels(dialog) == ["如姬"] and dialog._current.label == "如姬"
    assert dialog._detail_stack.currentWidget() is dialog._hero_pane
    assert dialog._hero_pane.note_edit.text() == "机制没变，待确认"
    dialog.close()


# ---------------------------------------------------------------
# 按条目：筛选、详情渲染
# ---------------------------------------------------------------

def test_opens_on_requested_kind_with_pending_first(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    assert dialog._kind_buttons["combo"].isChecked()
    _unit_mode(dialog)
    assert len(dialog._units) == 4  # 按曲拆的 2 块并入「孟尝君 + 黄月英」一对
    assert _labels(dialog)[0] == "如姬 + 韩信"  # 待判定排在最前
    assert dialog._overview_label.text() == "待判定 3（攻略 2 个武将 · 配队 1 对）· 已判定 1"
    assert (dialog._progress.value(), dialog._progress.maximum()) == (1, 4)
    assert not dialog._next_button.isHidden()
    dialog.close()


def test_kind_switch_swaps_list_and_hero_options(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _unit_mode(dialog)
    assert dialog._kind_buttons["guide"].isChecked()
    assert len(dialog._units) == 5
    dialog._kind_buttons["combo"].click()
    assert dialog._kind_buttons["combo"].isChecked()
    assert not dialog._kind_buttons["guide"].isChecked()
    assert set(_labels(dialog)) == {"主父偃 + 陈到", "如姬 + 韩信", "苏武 + 韩信", "孟尝君 + 黄月英"}
    assert dialog._current.label == "如姬 + 韩信"  # 切换后选中首行
    combo = dialog._list_pane.hero_combo
    assert combo.itemText(0) == "全部武将"
    assert {combo.itemText(i) for i in range(1, combo.count())} == {
        "主父偃", "陈到", "如姬", "韩信", "苏武", "孟尝君", "黄月英"}
    dialog.close()


def test_status_filter_and_search(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _unit_mode(dialog)
    _click_status(dialog, "已失效")
    assert _labels(dialog) == ["张郃"]
    assert dialog._detail_pane.title_label.text() == "张郃"
    assert dialog._detail_pane.banner.title_label.text() == "已人工判定失效，不再注入 RAG"
    _click_status(dialog, "已确认有效")
    assert set(_labels(dialog)) == {"苏武", "韩信"}
    _click_status(dialog, "全部")
    dialog._list_pane.search_edit.setText("运营")
    dialog._list_pane.apply_filter()  # 测试直调以绕过防抖
    assert _labels(dialog) == ["如姬"]
    dialog.close()


def test_hero_filter_and_search_work_in_hero_mode(tmp_path: Path) -> None:
    """按武将的行沿用同一套筛选：武将下拉按被调整武将匹配，搜索连同名下条目的正文。"""
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path, [HANXIN_CHANGE_EVENT]), kind="combo")
    assert _labels(dialog) == ["韩信", "如姬"]
    dialog._list_pane.hero_combo.setCurrentText("如姬")
    assert _labels(dialog) == ["如姬"]
    dialog._list_pane.hero_combo.setCurrentText("全部武将")
    dialog._list_pane.search_edit.setText("亮点")
    dialog._list_pane.apply_filter()
    assert _labels(dialog) == ["韩信", "如姬"]  # 名下配对的正文都带亮点
    dialog._list_pane.search_edit.setText("孟尝君")
    dialog._list_pane.apply_filter()
    assert _labels(dialog) == []
    dialog.close()


def test_selection_renders_detail_with_evidence_and_content(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _unit_mode(dialog)
    _select(dialog, "如姬")
    pane = dialog._detail_pane
    assert pane.title_label.text() == "如姬"
    assert pane.status_badge.text() == "⚠ 待判定"
    assert pane.count_badge.text() == "2 块"
    assert pane.meta_label.text() == "guide_如姬_1 等 2 块"
    assert pane.back_button.isHidden()  # 按条目直接选中的条目没有可返回的武将
    assert pane.banner.title_label.text() == "基线之后有官方调整，请对照判断内容是否仍有效"
    assert pane.banner.message_label.text() == "基线 2026-08-28 · 最近调整 2026-09-10 · 共 1 次调整"
    html = pane.evidence_scroll.label.text()
    assert "09-10 · 增强" in html and "公告《停服更新预告》" in html and "窃符救赵" in html
    assert "开始时" in html and "限1次" in html  # 变动片段各在删除/新增行里
    assert "#fde8e8" in html and "#e4f5e8" in html  # 字符级差异的删除/新增底色
    assert not pane.evidence_scroll.isHidden()
    content = pane.content_view.toPlainText()
    assert "【章节1】\n窃符救赵是如姬的核心技能" in content
    assert "【章节2】\n如姬的运营思路" in content
    assert pane.valid_button.isEnabled() and pane.invalid_button.isEnabled()
    dialog.close()


def test_combo_detail_shows_pair_meta_and_hides_evidence_when_valid(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    _unit_mode(dialog)
    _select(dialog, "孟尝君 + 黄月英")
    pane = dialog._detail_pane
    assert pane.count_badge.text() == "3 块"
    assert pane.meta_label.text() == "combo_孟尝君_黄月英 等 3 块"
    assert pane.banner.title_label.text() == "基线之后无官方调整"
    assert pane.evidence_scroll.isHidden()
    content = pane.content_view.toPlainText()
    assert "发布：2026-08-01" in content
    assert "【配对亮点】\n亮点：孟尝君+黄月英亮点" in content
    assert "【第一曲：定情】\n曲解一" in content
    dialog.close()


def test_wording_only_adjustment_is_shown_as_exempt(tmp_path: Path) -> None:
    """措辞级调整不触发判定，详情里说明另有几次已自动豁免；基线后只有措辞级调整的条目
    不待判定。"""
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path, [WORDING_ONLY_EVENT]))
    _unit_mode(dialog)
    _select(dialog, "如姬")
    assert dialog._detail_pane.banner.message_label.text() == (
        "基线 2026-08-28 · 最近调整 2026-09-10 · 共 1 次调整 · 另有 1 次只改标点 / 空白的调整，不触发判定")
    dialog.close()

    quiet = tmp_path / "quiet"
    _write(quiet / "data" / "mjs_adjustments.json", {"events": [WORDING_ONLY_EVENT]})
    _write(quiet / "data" / "rag_corpus" / GUIDE_FILE, [_guide("如姬", 1, "窃符救赵是如姬的核心技能")])
    dialog = CorpusValidityDialog(quiet)
    assert dialog._list_pane.mode_buttons["unit"].isChecked()  # 没有待判定：落到按条目
    assert dialog._detail_pane.status_badge.text() == "✓ 有效"
    assert (dialog._detail_pane.banner.title_label.text(),
            dialog._detail_pane.banner.message_label.text()) == (
        "基线之后的调整只改了标点 / 空白，不触发判定", "基线 2026-08-28 · 共 1 次措辞级调整")
    dialog.close()


def test_evidence_area_fits_content_without_gap_or_overlap(tmp_path: Path) -> None:
    """证据区高度随内容收口，并与正文卡片首尾相接：改上限后布局若不同步重算，
    证据区会停在旧高度（内容被截出滚动条 / 留白），卡片则按旧高度定位而与证据区脱节。"""
    app = _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _unit_mode(dialog)
    dialog.resize(1280, 800)
    dialog.show()
    pane = dialog._detail_pane
    scroll, card = pane.evidence_scroll, pane.content_view.parentWidget()
    spacing = pane.layout().spacing()

    def assert_fits(step: str) -> None:
        app.processEvents()  # 送达推迟到布局完成后的高度收口
        assert scroll.verticalScrollBar().maximum() == 0, step  # 证据完整可见，不出滚动条
        # QRect.bottom() 是闭区间端点，+1 才是证据区的下边界
        assert scroll.geometry().bottom() + 1 + spacing == card.geometry().top(), step

    assert_fits("刚打开")
    for label in ("如姬", "法正"):  # 证据一高（差异行）一矮（单行说明），来回切换
        _select(dialog, label)
        assert_fits(label)
    dialog.resize(1000, 680)  # 宽度变化 → 折行高度变化
    assert_fits("改宽度后")
    dialog.close()


def test_hero_pane_evidence_area_fits_content_without_gap_or_overlap(tmp_path: Path) -> None:
    """武将详情的证据区与条目详情共用同一视图：同样贴合内容、与条目表首尾相接。"""
    app = _app()
    dialog = CorpusValidityDialog(_root(tmp_path, [HANXIN_CHANGE_EVENT]), kind="combo")
    dialog.resize(1280, 800)
    dialog.show()
    pane = dialog._hero_pane
    scroll, card = pane.evidence_scroll, pane.unit_table.parentWidget()
    spacing = pane.layout().spacing()

    def assert_fits(step: str) -> None:
        app.processEvents()
        assert scroll.verticalScrollBar().maximum() == 0, step
        assert scroll.geometry().bottom() + 1 + spacing == card.geometry().top(), step

    assert_fits("刚打开")
    for label in ("如姬", "韩信"):  # 两名武将的证据一矮一高，来回切换
        _select(dialog, label)
        assert_fits(label)
    dialog.resize(1000, 680)
    assert_fits("改宽度后")
    dialog.close()


# ---------------------------------------------------------------
# 按条目：单条判定
# ---------------------------------------------------------------

def test_judge_valid_writes_file_and_advances_to_next_pending(tmp_path: Path) -> None:
    _app()
    root = _root(tmp_path)
    dialog = CorpusValidityDialog(root)
    _unit_mode(dialog)
    _click_status(dialog, "待判定")
    assert _labels(dialog) == ["法正", "如姬"]  # 最近调整越新越靠前
    _select(dialog, "如姬")
    dialog._detail_pane.note_edit.setText("  数值调整，攻略仍适用  ")
    dialog._detail_pane.valid_button.click()

    # 两块本就在注入中：确认有效只记判定，不触发重建索引的询问
    assert dialog.index_outdated is False
    blocks = _blocks(root)
    for block_id in ("guide_如姬_1", "guide_如姬_2"):
        assert blocks[block_id]["validity"]["verdict"] == "valid"
        assert blocks[block_id]["validity"]["note"] == "数值调整，攻略仍适用"
        assert blocks[block_id]["is_current"] == "true"
    # 清单重载：如姬离开待判定，选中回绕到下一条待判定；备注随条目清空
    assert _labels(dialog) == ["法正"]
    assert dialog._current.label == "法正"
    assert dialog._detail_pane.note_edit.text() == ""
    assert dialog._overview_label.text() == "待判定 2（攻略 1 个武将 · 配队 1 对）· 已判定 2"
    dialog.close()


def test_judge_invalid_requires_confirmation(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _root(tmp_path)
    dialog = CorpusValidityDialog(root)
    _unit_mode(dialog)
    before = (root / "data" / "rag_corpus" / GUIDE_FILE).read_text(encoding="utf-8")
    _select(dialog, "如姬")
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    asked: list[str] = []
    monkeypatch.setattr(
        QMessageBox, "question",
        lambda _parent, _title, text, *_a, **_k: asked.append(text) or next(answers))

    dialog._detail_pane.invalid_button.click()  # 取消：不写盘、状态不变
    assert dialog.index_outdated is False
    assert (root / "data" / "rag_corpus" / GUIDE_FILE).read_text(encoding="utf-8") == before

    dialog._detail_pane.invalid_button.click()  # 确认：写盘并前进；块被排除，需重建向量索引
    assert dialog.index_outdated is True
    assert "标记为失效" in asked[0] and "2 块语料" in asked[0]
    blocks = _blocks(root)
    assert {blocks[b]["is_current"] for b in ("guide_如姬_1", "guide_如姬_2")} == {"false"}
    assert dialog._current.label == "法正"
    dialog.close()


def test_judge_write_failure_is_reported_without_state_change(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _root(tmp_path)

    def _boom(*_args, **_kwargs):
        raise OSError("磁盘已满")

    warnings: list[str] = []
    monkeypatch.setattr(dialog_module, "judge_validity", _boom)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *_a, **_k: warnings.append(text))
    dialog = CorpusValidityDialog(root)
    _unit_mode(dialog)
    _select(dialog, "如姬")
    dialog._detail_pane.valid_button.click()
    assert warnings == ["磁盘已满"]
    assert dialog.index_outdated is False
    assert _labels(dialog)[:2] == ["法正", "如姬"]
    dialog.close()


def test_next_pending_button_wraps_and_hides_when_none(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _unit_mode(dialog)
    assert not dialog._next_button.isHidden()
    _select(dialog, "法正")
    assert dialog._goto_next_pending() is True
    assert dialog._current.label == "如姬"
    assert dialog._goto_next_pending() is True
    assert dialog._current.label == "法正"  # 到尾回绕
    _click_status(dialog, "已确认有效")  # 该筛选下没有待判定：按钮隐藏、导航给出提示
    assert dialog._next_button.isHidden()
    _select(dialog, "韩信")
    assert dialog._goto_next_pending() is False
    assert dialog._current.label == "韩信"  # 选择不变
    dialog.close()


def test_progress_full_and_success_tone_when_nothing_pending(tmp_path: Path) -> None:
    _app()
    root = tmp_path / "quiet"
    _write(root / "data" / "rag_corpus" / GUIDE_FILE, [_guide("韩信", 1, "攻略")])
    dialog = CorpusValidityDialog(root)
    assert (dialog._progress.value(), dialog._progress.maximum()) == (1, 1)
    assert dialog._next_button.isHidden()
    assert dialog._overview_label.text() == "待判定 0（攻略 0 个武将 · 配队 0 对）· 已判定 0"
    dialog.close()


# ---------------------------------------------------------------
# 按武将：整将判定与单条进出
# ---------------------------------------------------------------

def test_whole_judge_writes_only_hero_triggered_units_and_stays(tmp_path: Path, monkeypatch) -> None:
    """整将判定有效：确认框列出范围；只写只由该武将触发的条目，需逐条确认的原样留着，
    该武将还有待判定就停在它那里。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    dialog = _shown(CorpusValidityDialog(root, kind="combo"))
    assert _labels(dialog) == ["韩信", "如姬"]
    _select(dialog, "韩信")
    pane = dialog._hero_pane
    assert pane.banner.message_label.text() == (
        "最近调整 2026-11-01 · 共 1 次调整 · 可整将判定有效 1 条 · 另有 1 条同时被其他武将的调整触发，需逐条确认")
    assert [_row_texts(pane.unit_table, row) for row in range(2)] == [
        ["如姬 + 韩信", "基线 09-01 · 调整 11-01", "需逐条确认"],
        ["苏武 + 韩信", "基线 08-28 · 调整 11-01", "可整将判定"]]
    assert pane.judge_button.text() == "整将全部判定有效（1）"
    asked: list[tuple[str, str]] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _p, title, text, *_a, **_k: asked.append((title, text)) or next(answers))
    toasts: list[str] = []
    monkeypatch.setattr(dialog_module, "show_toast", lambda _w, text: toasts.append(text))
    path = root / "data" / "rag_corpus" / COMBO_FILE
    before = path.read_text(encoding="utf-8")
    pane.note_edit.setText("  机制没变  ")
    pane.judge_button.click()

    assert len(asked) == 1 and asked[0][0] == "整将判定有效"  # 取消：不写盘、备注留着
    assert ("把「韩信」名下只由该武将的调整触发的 1 条语料全部标记为有效？" in asked[0][1]
            and "苏武 + 韩信" in asked[0][1] and "需逐条确认" in asked[0][1])
    assert path.read_text(encoding="utf-8") == before and pane.note_edit.text() == "  机制没变  "

    pane.judge_button.click()  # 确认：写盘
    assert dialog.index_outdated is False  # 配对块本就在注入中：只记判定，不需重建向量索引
    blocks = _blocks(root, COMBO_FILE)
    assert "validity" not in blocks["combo_如姬_韩信"]  # 需逐条确认的不在整将范围内
    assert blocks["combo_苏武_韩信"]["validity"] == {
        "verdict": "valid", "reviewed_at": dialog_module.date.today().isoformat(),
        "note": "机制没变", "content_md5": blocks["combo_苏武_韩信"]["content_md5"]}
    assert _labels(dialog) == ["韩信", "如姬"] and dialog._current.label == "韩信"  # 还有需逐条确认的
    assert dialog._detail_stack.currentWidget() is pane and pane.note_edit.text() == ""
    assert (pane.count_badge.text(), pane.judge_button.text()) == ("1 条", "整将全部判定有效（0）")
    assert not pane.judge_button.isEnabled() and "逐条确认" in pane.judge_button.toolTip()
    assert dialog._overview_label.text() == "待判定 4（攻略 3 个武将 · 配队 1 对）· 已判定 2"
    assert toasts == ["已整将判定有效：韩信（1 条）"]
    dialog.close()


def test_whole_judge_advances_to_next_hero_then_falls_back_to_items(tmp_path: Path, monkeypatch) -> None:
    """整将判完名下没有待判定了，这一行离开清单并落到下一名武将；全判完后按条目看记录。"""
    _app()
    root = _root(tmp_path)
    dialog = _shown(CorpusValidityDialog(root))
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    toasts: list[str] = []
    monkeypatch.setattr(dialog_module, "show_toast", lambda _w, text: toasts.append(text))
    assert _labels(dialog) == ["法正", "如姬"]
    _select(dialog, "如姬")
    dialog._hero_pane.judge_button.click()  # 没填备注：默认记「整将判定有效」
    assert _labels(dialog) == ["法正"] and dialog._current.label == "法正"  # 如姬这一行离开清单
    assert dialog._detail_stack.currentWidget() is dialog._hero_pane
    blocks = _blocks(root)
    assert {blocks[block_id]["validity"]["note"] for block_id in ("guide_如姬_1", "guide_如姬_2")} == {"整将判定有效"}
    assert toasts == ["已整将判定有效：如姬（1 条）"]

    dialog._hero_pane.judge_button.click()  # 法正：最后一名
    # 攻略再无待判定：没点过分组按钮的话落到按条目（状态筛选回来），从首行看判定记录
    assert not dialog._list_pane.hero_mode and dialog._list_pane.mode_buttons["unit"].isChecked()
    assert not dialog._list_pane.status_row.isHidden()
    assert dialog._detail_stack.currentWidget() is dialog._detail_pane
    assert dialog._current.label == _labels(dialog)[0] and "如姬" in _labels(dialog)
    assert dialog._overview_label.text() == "待判定 1（攻略 0 个武将 · 配队 1 对）· 已判定 3"
    assert toasts[1] == "已整将判定有效：法正（1 条），当前清单没有其他待判定条目"
    dialog.close()


def test_whole_judge_write_failure_is_reported_without_state_change(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / GUIDE_FILE
    before = path.read_text(encoding="utf-8")

    def _boom(*_args, **_kwargs):
        raise OSError("磁盘已满")

    warnings: list[str] = []
    monkeypatch.setattr(dialog_module, "judge_units", _boom)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "warning", lambda _p, _t, text, *_a, **_k: warnings.append(text))
    dialog = _shown(CorpusValidityDialog(root))
    dialog._hero_pane.note_edit.setText("机制没变")
    dialog._hero_pane.judge_button.click()
    assert warnings == ["磁盘已满"]
    assert dialog.index_outdated is False
    assert _labels(dialog) == ["法正", "如姬"] and dialog._current.label == "法正"
    assert dialog._hero_pane.note_edit.text() == "机制没变"  # 没写成功，备注留着
    assert path.read_text(encoding="utf-8") == before
    dialog.close()


def test_mixed_hero_opens_unit_detail_and_returns(tmp_path: Path, monkeypatch) -> None:
    """同时被两名武将触发的配对整将判不了：从武将详情点进条目逐条判定，可返回该武将。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    dialog = _shown(CorpusValidityDialog(root, kind="combo"))
    _select(dialog, "如姬")  # 名下唯一一条是需逐条确认的「如姬 + 韩信」
    hero, detail = dialog._hero_pane, dialog._detail_pane
    assert hero.judge_button.text() == "整将全部判定有效（0）" and not hero.judge_button.isEnabled()
    hero.note_edit.setText("留给武将页的备注")
    _click_unit(hero, 0)
    assert dialog._detail_stack.currentWidget() is detail
    assert detail.title_label.text() == "如姬 + 韩信" and not detail.back_button.isHidden()
    assert detail.note_edit.text() == ""  # 条目的备注从空开始
    assert detail.valid_button.isEnabled() and detail.invalid_button.isEnabled()

    detail.back_button.click()
    assert dialog._detail_stack.currentWidget() is hero and detail.back_button.isHidden()
    assert hero.note_edit.text() == "留给武将页的备注"  # 返回不丢备注

    # 失效只能逐条判：确认后该配对离开待判定，如姬这一行随之消失，落到下一名武将
    _click_unit(hero, 0)
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    detail.invalid_button.click()
    blocks = _blocks(root, COMBO_FILE)
    assert {blocks[block_id]["is_current"] for block_id in blocks if block_id.startswith("combo_如姬_韩信")} == {"false"}
    assert dialog.index_outdated is True  # 配对被排除出注入：需重建向量索引
    assert _labels(dialog) == ["韩信"] and dialog._current.label == "韩信"
    assert dialog._detail_stack.currentWidget() is hero and hero.note_edit.text() == ""
    dialog.close()


def test_single_valid_judge_from_hero_stays_while_items_left(tmp_path: Path) -> None:
    """从武将详情判了一条有效：该武将名下还有待判定就停在它那里，剩下的可整将。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    dialog = _shown(CorpusValidityDialog(root, kind="combo"))
    _select(dialog, "韩信")  # 名下「如姬 + 韩信」需逐条、「苏武 + 韩信」可整将
    hero = dialog._hero_pane
    _click_unit(hero, 0)
    dialog._detail_pane.valid_button.click()
    assert _labels(dialog) == ["韩信"] and dialog._current.label == "韩信"
    assert dialog._detail_stack.currentWidget() is hero
    assert (hero.count_badge.text(), hero.judge_button.text()) == ("1 条", "整将全部判定有效（1）")
    assert hero.unit_table.rowCount() == 1 and hero.unit_table.item(0, 0).text() == "苏武 + 韩信"
    assert "validity" not in _blocks(root, COMBO_FILE)["combo_苏武_韩信"]
    dialog.close()


# ---------------------------------------------------------------
# AI 预判：展示、上报、全部判有效
# ---------------------------------------------------------------

def test_prejudged_rows_show_ai_conclusion_and_batch_scope(tmp_path: Path) -> None:
    """清单带上 AI 预判：「说明」列报预判结论（点名了几条优先），没有预判的武将行照旧；
    「全部判有效」只数预判不影响、没有点名且名下有可整将条目的武将（如姬名下 1 条、2 块）。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    _prejudge(root, {"韩信": IMPACT_GUIDE, "法正": Prejudgment(PREJUDGE_FAILED), "如姬": NO_IMPACT})
    dialog = _shown(CorpusValidityDialog(root))
    assert _labels(dialog) == ["韩信", "法正", "如姬"]
    assert [dialog._table.item(row, 1).text() for row in range(3)] == [
        "1 条 · AI 点名 1 条", "1 条 · AI 预判失败", "1 条 · AI 预判不影响"]
    button = dialog._hero_pane.judge_all_button
    assert (button.text(), button.isEnabled()) == ("全部判有效（1 名武将 · 1 条）", True)
    assert [dialog._table.item(row, 2).text() for row in range(3)] == ["⚠ 待判定"] * 3  # 预判不改判定
    dialog.close()


def test_hero_pane_shows_ai_badge_and_marks_named_units(tmp_path: Path) -> None:
    """武将详情：AI 预判徽标带结论与点名条数（悬停看理由、模型、日期）；被点名的条目标色并提示
    逐条确认。预判失败用中性色（只说明这次没判出来）；没有预判的武将不出徽标。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    _prejudge(root, {"韩信": Prejudgment(PREJUDGE_IMPACT, IMPACT_COMBO.affected, "背水一战摸牌数变了",
                                         "glm-x", "2026-12-20"),
                     "如姬": Prejudgment(PREJUDGE_FAILED, reason="预判失败：输出不是合法 JSON")})
    dialog = _shown(CorpusValidityDialog(root, kind="combo"))
    _select(dialog, "韩信")
    pane, badge = dialog._hero_pane, dialog._hero_pane.ai_badge
    assert (badge.text(), badge.property(TONE_PROPERTY)) == ("AI 预判可能影响 · 点名 1 条", TONE_WARNING)
    assert badge.toolTip() == "背水一战摸牌数变了　glm-x · 2026-12-20"
    named = pane.unit_table.item(1, 0)  # 名下第二行「苏武 + 韩信」被点名
    assert named.toolTip() == NAMED_TOOLTIP and named.foreground().color().name() == WARNING
    assert pane.unit_table.item(0, 0).toolTip() == "combo_如姬_韩信"  # 没被点名的仍提示块 id
    assert pane.judge_button.text() == "整将全部判定有效（1）" and pane.judge_button.isEnabled()  # 人工仍可整将判

    _select(dialog, "如姬")
    assert (badge.text(), badge.property(TONE_PROPERTY)) == ("AI 预判失败", TONE_NEUTRAL)
    assert badge.toolTip() == "预判失败：输出不是合法 JSON"
    assert pane.unit_table.item(0, 0).toolTip() == "combo_如姬_韩信"
    dialog.close()


def test_truncated_prejudgment_is_flagged_and_kept_out_of_batch(tmp_path: Path) -> None:
    """预判只看了开头的长文：清单「说明」列与武将详情徽标都写明「长文只看了开头」（悬停给出块数与
    上限），徽标用提醒色；这样的武将不进「全部判有效」，人工整将判定照旧可用。"""
    _app()
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / GUIDE_FILE
    blocks = json.loads(path.read_text(encoding="utf-8"))
    blocks[0]["text"] = "长" * (svc.MAX_BLOCK_CHARS + 1)  # guide_如姬_1：名下两块里只有它超长
    path.write_text(json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
    _prejudge(root, {"如姬": NO_IMPACT})
    dialog = _shown(CorpusValidityDialog(root))
    _select(dialog, "如姬")
    table, pane = dialog._table, dialog._hero_pane
    row = next(index for index in range(table.rowCount()) if table.item(index, 0).text() == "如姬")
    note = truncated_note(1)

    assert (table.item(row, 1).text(), table.item(row, 1).toolTip()) == ("1 条 · 长文只看了开头", note)
    assert note.startswith(f"有 1 块语料超过 {svc.MAX_BLOCK_CHARS} 字")
    assert (pane.ai_badge.text(), pane.ai_badge.property(TONE_PROPERTY)) == (
        "AI 预判不影响 · 长文只看了开头", TONE_WARNING)
    assert pane.ai_badge.toolTip() == f"只是数值调整　{note}"
    assert (pane.judge_all_button.text(), pane.judge_all_button.isEnabled()) == ("全部判有效", False)
    assert pane.judge_button.text() == "整将全部判定有效（1）" and pane.judge_button.isEnabled()
    dialog.close()


def test_judge_all_writes_clean_heroes_after_confirmation(tmp_path: Path, monkeypatch) -> None:
    """「全部判有效」：确认框逐名列出武将、写明依据只是 AI 预判；取消不写盘，确认后只写这些武将
    可整将的条目（备注看得出是批量判的），可能影响 / 没预判的原样留着。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    _prejudge(root, {"韩信": IMPACT_GUIDE, "如姬": NO_IMPACT})  # 法正没有预判
    dialog = _shown(CorpusValidityDialog(root))
    path = root / "data" / "rag_corpus" / GUIDE_FILE
    before = path.read_text(encoding="utf-8")
    asked: list[tuple[str, str]] = []
    answers = iter([QMessageBox.StandardButton.No, QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(QMessageBox, "question",
                        lambda _p, title, text, *_a, **_k: asked.append((title, text)) or next(answers))
    toasts: list[str] = []
    monkeypatch.setattr(dialog_module, "show_toast", lambda _w, text: toasts.append(text))
    dialog._hero_pane.judge_all_button.click()

    assert len(asked) == 1 and asked[0][0] == "全部判有效"
    assert ("把以下 1 名武将名下可整将判定的 1 条语料全部标记为有效？\n如姬\n" in asked[0][1]
            and "依据是 AI 预判「不影响」" in asked[0][1]
            and "长文只看了开头的武将不在其中" in asked[0][1])
    assert path.read_text(encoding="utf-8") == before

    dialog._hero_pane.judge_all_button.click()  # 确认：写盘
    assert dialog.index_outdated is False  # 判有效只记判定：注入状态没变，不需重建向量索引
    blocks = _blocks(root)
    for block_id in ("guide_如姬_1", "guide_如姬_2"):
        assert blocks[block_id]["validity"] == {
            "verdict": "valid", "reviewed_at": dialog_module.date.today().isoformat(),
            "note": "AI 预判不影响，批量判定有效", "content_md5": blocks[block_id]["content_md5"]}
    assert "validity" not in blocks["guide_韩信_1"]  # 可能影响且被点名：留给人工逐条
    assert blocks["guide_法正_2"]["validity"]["reviewed_at"] == "2026-09-01"  # 没有预判：不在批量里
    assert _labels(dialog) == ["韩信", "法正"] and dialog._current.label == "法正"  # 落到下一名待判定
    button = dialog._hero_pane.judge_all_button
    assert (button.text(), button.isEnabled()) == ("全部判有效", False)
    assert toasts == ["已批量判定有效：1 名武将、1 条"]
    dialog.close()


def test_judge_all_skips_items_needing_item_level_confirmation(tmp_path: Path, monkeypatch) -> None:
    """需逐条确认的条目不进批量：预判不影响且没有点名的韩信名下，「苏武 + 韩信」判有效，
    同时被如姬的调整触发的「如姬 + 韩信」留给逐条判定，两名武将都还在清单里。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    _prejudge(root, {"韩信": NO_IMPACT})
    dialog = _shown(CorpusValidityDialog(root, kind="combo"))
    monkeypatch.setattr(QMessageBox, "question",
                        lambda *_a, **_k: QMessageBox.StandardButton.Yes)
    toasts: list[str] = []
    monkeypatch.setattr(dialog_module, "show_toast", lambda _w, text: toasts.append(text))
    assert dialog._hero_pane.judge_all_button.text() == "全部判有效（1 名武将 · 1 条）"
    dialog._hero_pane.judge_all_button.click()

    blocks = _blocks(root, COMBO_FILE)
    assert blocks["combo_苏武_韩信"]["validity"]["note"] == "AI 预判不影响，批量判定有效"
    assert "validity" not in blocks["combo_如姬_韩信"]
    assert _labels(dialog) == ["韩信", "如姬"]
    assert toasts == ["已批量判定有效：1 名武将、1 条"]
    dialog.close()


def test_batch_scope_follows_visible_rows_and_mode(tmp_path: Path) -> None:
    """「全部判有效」只看当前清单：筛选 / 搜索把可批量的武将筛掉后按钮禁用，筛回来数字随之变化；
    切到按条目后禁用；预判不影响但名下全是需逐条条目的武将不算数（不出「0 条」的可点按钮）。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    _prejudge(root, {"如姬": NO_IMPACT})
    dialog = _shown(CorpusValidityDialog(root))
    button = dialog._hero_pane.judge_all_button
    assert (button.text(), button.isEnabled()) == ("全部判有效（1 名武将 · 1 条）", True)
    dialog._list_pane.hero_combo.setCurrentText("法正")
    assert _labels(dialog) == ["法正"] and (button.text(), button.isEnabled()) == ("全部判有效", False)
    dialog._list_pane.hero_combo.setCurrentText("全部武将")
    dialog._list_pane.search_edit.setText("背水一战")
    dialog._list_pane.apply_filter()  # 搜索连同名下条目的正文：只剩韩信
    assert _labels(dialog) == ["韩信"] and not button.isEnabled()
    dialog._list_pane.search_edit.clear()
    dialog._list_pane.apply_filter()
    _unit_mode(dialog)
    assert (button.text(), button.isEnabled()) == ("全部判有效", False)
    dialog._list_pane.mode_buttons["hero"].click()
    assert (button.text(), button.isEnabled()) == ("全部判有效（1 名武将 · 1 条）", True)
    dialog.close()

    combo_root = _root(tmp_path / "combo", [HANXIN_CHANGE_EVENT])
    _prejudge(combo_root, {"如姬": NO_IMPACT})  # 如姬名下唯一一条「如姬 + 韩信」需逐条：进不了批量
    dialog = _shown(CorpusValidityDialog(combo_root, kind="combo"))
    assert (dialog._hero_pane.judge_all_button.text(),
            dialog._hero_pane.judge_all_button.isEnabled()) == ("全部判有效", False)
    dialog.close()


def test_prejudge_button_reports_kind_and_reload_shows_results(tmp_path: Path) -> None:
    """「AI 预判」只上报当前语料类型（脚本由宿主执行）；预判结束后宿主调 reload()：保持选中的武将，
    预判结论挂到清单与详情上，待判定一行不少——预判只是建议，不写任何判定。"""
    _app()
    root = _root(tmp_path, [HANXIN_CHANGE_EVENT])
    dialog = _shown(CorpusValidityDialog(root))
    requested: list[str] = []
    dialog.prejudge_requested.connect(requested.append)
    _select(dialog, "法正")
    dialog._hero_pane.prejudge_button.click()
    assert requested == ["guide"]

    _prejudge(root, {"如姬": NO_IMPACT, "韩信": IMPACT_GUIDE})
    dialog.reload()
    assert _labels(dialog) == ["韩信", "法正", "如姬"] and dialog._current.label == "法正"
    assert dialog._detail_stack.currentWidget() is dialog._hero_pane
    assert dialog._hero_pane.ai_badge.isHidden()  # 法正没有预判：不出徽标
    assert dialog._table.item(2, 1).text() == "1 条 · AI 预判不影响"
    assert dialog._hero_pane.judge_all_button.text() == "全部判有效（1 名武将 · 1 条）"
    assert "validity" not in _blocks(root)["guide_如姬_1"]

    dialog._kind_buttons["combo"].click()
    dialog._hero_pane.prejudge_button.click()
    assert requested == ["guide", "combo"]
    dialog.close()
