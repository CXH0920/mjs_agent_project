# -*- coding: utf-8 -*-
"""语料有效性判定对话框测试：类型切换、筛选、详情渲染、判定写回与待判定导航。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PySide6.QtWidgets import QApplication, QMessageBox
from src.ui.maintenance import corpus_validity_dialog as dialog_module
from src.ui.maintenance.corpus_validity_dialog import CorpusValidityDialog

BASE = "2026-08-28"
GUIDE_FILE = "武将攻略RAG语料.json"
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


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    _write(root / "data" / "mjs_adjustments.json", TIMELINE)
    _write(root / "data" / "rag_corpus" / GUIDE_FILE, [
        _guide("如姬", 1, "窃符救赵是如姬的核心技能"),
        _guide("如姬", 2, "如姬的运营思路"),
        _guide("韩信", 1, "背水一战是韩信的核心技能"),
        _guide("苏武", 1, "苏武的汉使北牧让他获得牌"),
        _guide("法正", 1, "法正攻略", validity=_bound("valid", "法正攻略", "2026-10-15")),
        _guide("法正", 2, "法正进阶", validity=_bound("valid", "法正进阶", "2026-09-01")),
        _guide("张郃", 1, "张郃攻略", validity=_bound("invalid", "张郃攻略", "2026-12-01")),
    ])
    _write(root / "data" / "rag_corpus" / "组合RAG语料.json", [
        _combo("主父偃", "陈到", "2026-08-18"),
        _combo("如姬", "韩信", "2026-09-01"),
        _combo("苏武", "韩信"),
        _combo("孟尝君", "黄月英", "2026-08-01"),
        _combo("孟尝君", "黄月英", suffix="_1", song="第一曲：定情", mechanism="曲解一"),
        _combo("孟尝君", "黄月英", suffix="_2", song="第二曲：离殇", mechanism="曲解二"),
    ])
    return root


def _labels(dialog: CorpusValidityDialog) -> list[str]:
    return [unit.label for unit in dialog._list_pane.visible_units]


def _click_status(dialog: CorpusValidityDialog, text: str) -> None:
    next(button for button in dialog._list_pane.status_group.buttons() if button.text() == text).click()


def _select(dialog: CorpusValidityDialog, label: str) -> None:
    dialog._select_label(label)
    assert dialog._current is not None and dialog._current.label == label


def _blocks(root: Path) -> dict[str, dict]:
    data = json.loads((root / "data" / "rag_corpus" / GUIDE_FILE).read_text(encoding="utf-8"))
    return {block["block_id"]: block for block in data}


def test_opens_on_requested_kind_with_pending_first(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    assert dialog._kind_buttons["combo"].isChecked()
    assert len(dialog._units) == 4  # 按曲拆的 2 块并入「孟尝君 + 黄月英」一对
    assert _labels(dialog)[0] == "如姬 + 韩信"  # 待判定排在最前
    assert dialog._overview_label.text() == "待判定 3（攻略 2 个武将 · 配队 1 对）· 已判定 1"
    assert (dialog._progress.value(), dialog._progress.maximum()) == (1, 4)
    assert not dialog._next_button.isHidden()
    dialog.close()


def test_kind_switch_swaps_list_and_hero_options(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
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


def test_hero_filter_matches_either_hero_of_pair(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path), kind="combo")
    dialog._list_pane.hero_combo.setCurrentText("韩信")
    assert set(_labels(dialog)) == {"如姬 + 韩信", "苏武 + 韩信"}
    dialog.close()


def test_selection_renders_detail_with_evidence_and_content(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
    _select(dialog, "如姬")
    pane = dialog._detail_pane
    assert pane.title_label.text() == "如姬"
    assert pane.status_badge.text() == "⚠ 待判定"
    assert pane.count_badge.text() == "2 块"
    assert pane.meta_label.text() == "guide_如姬_1 等 2 块"
    assert pane.banner.title_label.text() == "基线之后有官方调整，请对照判断内容是否仍有效"
    assert pane.banner.message_label.text() == "基线 2026-08-28 · 最近调整 2026-09-10 · 共 1 次调整"
    html = pane.evidence_label.text()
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


def test_evidence_area_fits_content_without_gap_or_overlap(tmp_path: Path) -> None:
    """证据区高度随内容收口，并与正文卡片首尾相接：改上限后布局若不同步重算，
    证据区会停在旧高度（内容被截出滚动条 / 留白），卡片则按旧高度定位而与证据区脱节。"""
    app = _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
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


def test_judge_valid_writes_file_and_advances_to_next_pending(tmp_path: Path) -> None:
    _app()
    root = _root(tmp_path)
    dialog = CorpusValidityDialog(root)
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
    _select(dialog, "如姬")
    dialog._detail_pane.valid_button.click()
    assert warnings == ["磁盘已满"]
    assert dialog.index_outdated is False
    assert _labels(dialog)[:2] == ["法正", "如姬"]
    dialog.close()


def test_next_pending_button_wraps_and_hides_when_none(tmp_path: Path) -> None:
    _app()
    dialog = CorpusValidityDialog(_root(tmp_path))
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
