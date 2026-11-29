# -*- coding: utf-8 -*-
"""索引精化对话框 UI 测试：清单加载、LLM 建议、保存写回与跳过、已精化浏览/再编辑/取消精化。"""

from __future__ import annotations

import json
from datetime import date
from pathlib import Path

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QApplication
from src.business.rag import refinement_session as session_module
from src.business.rag import suggest_controller as sc_module
from src.business.rag.refinement_service import RefinementUpdate
from src.ui.maintenance import index_refinement_dialog as dialog_module
from src.ui.maintenance.index_refinement_dialog import IndexRefinementDialog


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")


def _corpus(tmp_path: Path) -> Path:
    root = tmp_path / "rag_corpus"
    _write(root / "卡牌RAG语料.json", [
        {"block_id": "card_1_测试牌", "card_type": "行动牌", "card_amount": "1",
         "timing": [], "trigger_condition": [], "keywords": [], "related": [],
         "effect": "效果", "effect_detail": "说明"},
        {"block_id": "card_2_半空牌", "card_type": "战法牌", "card_amount": "2",
         "timing": ["回合开始"], "trigger_condition": [], "keywords": [], "related": [],
         "effect": "效果2", "effect_detail": ""},
    ])
    return root


def _curated_corpus(tmp_path: Path) -> Path:
    """含待精化 / 已精化（curated）/ 普通块三类数据的语料目录。"""
    root = tmp_path / "rag_corpus"
    _write(root / "卡牌RAG语料.json", [
        {"block_id": "card_1_测试牌", "card_type": "行动牌", "card_amount": "1",
         "timing": [], "trigger_condition": [], "keywords": [], "related": [],
         "effect": "效果", "effect_detail": "说明"},
        {"block_id": "card_3_已精化", "card_type": "装备牌", "card_amount": "1",
         "timing": ["出牌阶段"], "trigger_condition": [], "keywords": [], "related": [],
         "effect": "效果3", "effect_detail": "",
         "curated": {"timing": ["出牌阶段"], "trigger_condition": [], "keywords": [], "related": [],
                     "method": "llm", "updated_at": "2026-08-14"}},
        {"block_id": "card_4_已生成", "card_type": "装备牌", "card_amount": "1",
         "timing": ["回合开始"], "trigger_condition": ["使用时"], "keywords": ["装备"],
         "related": ["元规则:装备规则"],
         "effect": "效果4", "effect_detail": ""},
    ])
    return root


def _click_scope(dialog: IndexRefinementDialog, label: str) -> None:
    """点击范围筛选按钮（待精化 / 已精化 / 全部）。"""
    for button in dialog._scope_group.buttons():
        if button.text() == label:
            button.click()
            return
    raise AssertionError(f"范围按钮不存在: {label}")


def _answer_yes(monkeypatch) -> None:
    monkeypatch.setattr(
        dialog_module.QMessageBox, "question",
        lambda *a, **k: dialog_module.QMessageBox.StandardButton.Yes)


def _fake_generator(monkeypatch) -> None:
    """注入假 generator，使 suggest 链路不依赖本机 API 档案。

    CI 无 config.env（已 gitignore），build_generator 返回 None 会触发
    _generator() 里的 QMessageBox.warning 模态弹窗，在无头测试中永久阻塞
    （曾致 xdist 4 个 worker 全部僵死）。测试只关心建议回填逻辑，
    generator 传占位对象即可（suggest_one 已 mock，不使用它）。
    """
    monkeypatch.setattr(dialog_module, "build_generator", lambda _name: object())


def _install_sync_suggest_worker(monkeypatch) -> None:
    """用同步替身替换建议线程类：测试环境无事件循环，QThread 跨线程信号不投递。

    替身 start() 内联产出全部结果并直接发信号（同线程直连即时送达），与生产
    共用 _on_suggest_result / _on_worker_finished 同一条状态链，替代此前与
    生产路径漂移的影子队列实现。不得在测试中启动真线程替身：其跨线程信号
    滞留应用队列，monkeypatch 拆除后线程才执行 suggest_one 时走真实实现、
    以 None 失败收场，滞留的 (block, None) 会被此后任意恰好泵事件的用例投递，
    触发 _on_suggest_result 的"建议失败"模态弹窗把 worker 阻塞至超时强杀，
    无辜用例被记为 node down（2026-10-09 Actions #178/#179 连续实证）。
    """

    class _SyncSuggestWorker(QObject):
        result_ready = Signal(object, object)
        finished = Signal()
        _single = False

        def __init__(self, blocks, generator) -> None:
            super().__init__()
            self._blocks = list(blocks)
            self._generator = generator

        def start(self) -> None:
            for block in self._blocks:
                self.result_ready.emit(block, sc_module.suggest_one(block, self._generator))
            self.finished.emit()

    monkeypatch.setattr(sc_module, "SuggestWorker", _SyncSuggestWorker)


def _suggest_all_sync(dialog: IndexRefinementDialog, monkeypatch) -> None:
    """同步执行批量建议（共用生产状态链，见 _install_sync_suggest_worker）。"""
    _install_sync_suggest_worker(monkeypatch)
    dialog._suggest_all()


def _suggest_current_sync(dialog: IndexRefinementDialog, monkeypatch) -> None:
    """同步执行单块建议，链路内联完成（result_ready→回填→finished 恢复按钮）。"""
    _install_sync_suggest_worker(monkeypatch)
    dialog._suggest_current()


def test_dialog_lists_pending(tmp_path: Path) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    assert dialog._table.rowCount() == 2
    assert dialog._pending[0].block_id == "card_1_测试牌"
    dialog.close()


def test_suggest_current_fills_editors(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    assert dialog._current is not None
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"],
        trigger_condition=["打出时"],
        method="llm",
    ))
    # 单块建议同样走同步替身：真线程版本曾以"手动 .run() 驱动 + 真线程自行
    # 补发未投递信号"跨测试泄露失败结果，在别的用例里触发模态弹窗（见助手 docstring）
    _suggest_current_sync(dialog, monkeypatch)
    assert dialog._field_editors["timing"].toPlainText().strip() == "出牌阶段"
    assert dialog._field_editors["trigger_condition"].toPlainText().strip() == "打出时"
    assert dialog._current.block_id in dialog._llm_baseline
    dialog.close()


def test_save_current_writes_curated(tmp_path: Path) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    assert dialog._current is not None
    dialog._field_editors["timing"].setPlainText("出牌阶段")
    dialog._field_editors["trigger_condition"].setPlainText("打出时")
    dialog._save_current()
    assert dialog._table.rowCount() == 1
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    block = next(b for b in data if b["block_id"] == "card_1_测试牌")
    assert block["timing"] == ["出牌阶段"]
    assert block["curated"]["method"] == "manual"
    dialog.close()


def test_skip_current_removes_row(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    assert dialog._current is not None
    _answer_yes(monkeypatch)
    dialog._skip_current()
    assert dialog._table.rowCount() == 1
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    assert "curated" not in data[0]
    dialog.close()


def test_save_all_writes_every_pending(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"],
        trigger_condition=["打出时"],
        method="llm",
    ))
    _suggest_all_sync(dialog, monkeypatch)
    _answer_yes(monkeypatch)
    dialog._save_all()
    assert dialog._table.rowCount() == 0
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    assert all("curated" in block for block in data)
    assert all(block["curated"]["method"] == "llm" for block in data)
    dialog.close()


def test_save_all_skips_unedited(tmp_path: Path, monkeypatch) -> None:
    """无 LLM 建议且非当前编辑的块不应被保存（防止把当前内容复制到所有块）。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _answer_yes(monkeypatch)
    dialog._save_all()
    assert dialog._table.rowCount() == 2
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    assert all("curated" not in block for block in data)
    dialog.close()


def test_filter_filters_rows(tmp_path: Path) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    assert dialog._table.rowCount() == 2
    dialog._search_edit.setText("半空")
    dialog._apply_filter()  # 搜索带防抖（250ms），测试环境无事件循环需手动触发
    assert dialog._table.rowCount() == 1
    # 卡牌块无名称字段时从 block_id 取卡名段（card_2_半空牌 → 半空牌）
    assert dialog._table.item(0, 1).text() == "半空牌"
    dialog._search_edit.setText("")
    dialog._apply_filter()
    assert dialog._table.rowCount() == 2
    dialog.close()


def test_kind_filter_filters_rows(tmp_path: Path) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    for button in dialog._kind_group.buttons():
        if button.text() == "武将":
            button.click()
            break
    assert dialog._table.rowCount() == 0
    assert dialog._current is None
    for button in dialog._kind_group.buttons():
        if button.text() == "卡牌":
            button.click()
            break
    assert dialog._table.rowCount() == 2
    assert dialog._current is not None
    dialog.close()


def test_field_state_tracks_manual_edit(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"], trigger_condition=[], method="llm"))
    _suggest_current_sync(dialog, monkeypatch)
    assert dialog._field_cards["timing"].property("fieldState") == "llm"
    assert dialog._field_badges["timing"].text() == "LLM 建议"
    dialog._field_editors["timing"].setPlainText("出牌阶段、弃牌阶段")
    assert dialog._field_cards["timing"].property("fieldState") == "manual"
    assert dialog._field_badges["timing"].text() == "已修改"
    assert dialog._table.item(0, 3).text() == "✎ 已修改"
    dialog._field_editors["timing"].setPlainText("出牌阶段")
    assert dialog._field_cards["timing"].property("fieldState") == "llm"
    dialog.close()


def test_dirty_guard_on_switch(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    dialog._field_editors["timing"].setPlainText("人工填写")
    assert dialog._dirty
    answers = iter([dialog_module.QMessageBox.StandardButton.No])
    monkeypatch.setattr(dialog_module.QMessageBox, "question", lambda *a, **k: next(answers))
    dialog._table.selectRow(1)
    assert dialog._current.block_id == "card_1_测试牌"  # 拒绝放弃，保持原条目
    answers = iter([dialog_module.QMessageBox.StandardButton.Yes])
    dialog._table.selectRow(1)
    assert dialog._current.block_id == "card_2_半空牌"
    dialog.close()


def test_filter_excludes_current_dirty_block_keeps_editor_when_refused(
        tmp_path: Path, monkeypatch) -> None:
    # 筛选把正在编辑（dirty）的块挤出可见列表且拒绝放弃时：清空高亮而非
    # 落到新行，编辑器内容与 _current 保持原块（修复前高亮指向别的块、
    # 且点击该行属同一格永不触发加载）
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    dialog._field_editors["timing"].setPlainText("人工填写")
    assert dialog._dirty
    monkeypatch.setattr(
        dialog_module.QMessageBox, "question",
        lambda *a, **k: dialog_module.QMessageBox.StandardButton.No)
    dialog._search_edit.setText("半空")
    dialog._apply_filter()  # card_1 被挤出，可见列表只剩 card_2
    assert dialog._current.block_id == "card_1_测试牌"
    assert dialog._field_editors["timing"].toPlainText() == "人工填写"
    assert dialog._table.currentRow() == -1  # 高亮不得指向 card_2 所在行
    dialog.close()


def test_filter_excludes_current_dirty_block_loads_match_when_confirmed(
        tmp_path: Path, monkeypatch) -> None:
    # 同场景选择放弃修改：加载第一个匹配块（用户搜索即为了找它）
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    dialog._field_editors["timing"].setPlainText("人工填写")
    _answer_yes(monkeypatch)
    dialog._search_edit.setText("半空")
    dialog._apply_filter()
    assert dialog._current.block_id == "card_2_半空牌"
    assert dialog._field_editors["timing"].toPlainText() == "回合开始"  # card_2 磁盘基线
    dialog.close()


def test_filter_row_shift_preserves_same_block_edits(tmp_path: Path) -> None:
    # 筛选后当前块仍可见但行号变化：同块重选不得重新 _load_current，
    # 否则未保存编辑被静默重置回基线
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "全部")  # 行序：card_1(pending) card_3(curated) card_4(normal)
    dialog._table.selectRow(1)
    dialog._field_editors["timing"].setPlainText("人工补充时机")
    assert dialog._dirty
    dialog._search_edit.setText("已精化")
    dialog._apply_filter()  # card_3 仍可见，行号 1 → 0
    assert dialog._current.block_id == "card_3_已精化"
    assert dialog._field_editors["timing"].toPlainText() == "人工补充时机"
    dialog.close()


def test_suggest_all_finishes_and_empty_state(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"], trigger_condition=["打出时"], method="llm"))
    _suggest_all_sync(dialog, monkeypatch)
    assert all(dialog._row_states[block.block_id] == "suggested" for block in dialog._pending)
    # 批量结束后按钮必须恢复可用（曾因 controller 提前复位 _running 使收尾槽
    # 被守卫拦下、按钮永久禁用——真实线程手工测试发现）
    assert dialog._save_button.isEnabled()
    assert dialog._suggest_one_button.isEnabled()
    assert not dialog._controller.is_running
    assert dialog._empty_state.isHidden()  # 仍有待精化时不显示空状态
    _answer_yes(monkeypatch)
    dialog._save_all()
    assert dialog._table.rowCount() == 0
    assert not dialog._empty_state.isHidden()  # 全部完成后显示空状态
    dialog.close()


def test_scope_filter_switches_lists(tmp_path: Path) -> None:
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    assert dialog._table.rowCount() == 1  # 默认待精化范围
    _click_scope(dialog, "已精化")
    assert dialog._table.rowCount() == 1
    assert dialog._table.item(0, 1).text() == "已精化"  # 名称取 block_id 卡名段
    assert dialog._table.item(0, 2).text() == "LLM · 2026-08-14"
    _click_scope(dialog, "全部")
    assert dialog._table.rowCount() == 3
    dialog.close()


def test_curated_block_loads_saved_state(tmp_path: Path) -> None:
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "已精化")
    assert dialog._current is not None and dialog._current.block_id == "card_3_已精化"
    # 字段以 curated 内容回填，状态徽标为已精化（saved）
    assert dialog._field_editors["timing"].toPlainText().strip() == "出牌阶段"
    assert dialog._field_badges["timing"].text() == "已精化"
    assert dialog._field_cards["timing"].property("fieldState") == "saved"
    assert dialog._table.item(0, 3).text() == "✓ 已精化"
    assert dialog._method_badge.text().startswith("LLM精化")
    dialog.close()


def test_save_curated_without_change_noop(tmp_path: Path) -> None:
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "已精化")
    dialog._save_current()  # 未修改
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    block = next(b for b in data if b["block_id"] == "card_3_已精化")
    assert block["curated"]["method"] == "llm"  # 未被改写为 manual
    assert block["curated"]["updated_at"] == "2026-08-14"
    assert any(b.block_id == "card_3_已精化" for b in dialog._curated)
    dialog.close()


def test_save_curated_modified_flips_manual(tmp_path: Path) -> None:
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "已精化")
    dialog._field_editors["timing"].setPlainText("回合开始时")
    dialog._save_current()
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    block = next(b for b in data if b["block_id"] == "card_3_已精化")
    assert block["timing"] == ["回合开始时"]
    assert block["curated"]["method"] == "manual"
    assert block["curated"]["updated_at"] == date.today().isoformat()
    assert any(b.block_id == "card_3_已精化" for b in dialog._curated)
    dialog.close()


def test_clear_curated_moves_back_to_pending(tmp_path: Path, monkeypatch) -> None:
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "已精化")
    _answer_yes(monkeypatch)
    dialog._clear_curated()
    data = json.loads((root / "卡牌RAG语料.json").read_text(encoding="utf-8"))
    block = next(b for b in data if b["block_id"] == "card_3_已精化")
    assert "curated" not in block
    assert not any(b.block_id == "card_3_已精化" for b in dialog._curated)
    # 字段有空缺（trigger/keywords/related 空）→ 退回待精化池
    assert any(b.block_id == "card_3_已精化" for b in dialog._pending)
    _click_scope(dialog, "待精化")
    assert dialog._table.rowCount() == 2
    dialog.close()


def test_item_actions_visibility_by_scope(tmp_path: Path) -> None:
    """按钮按模式显隐：批量行/跳过仅待精化；取消精化仅已精化/全部；保存/LLM 当前全模式可用。"""
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    # 待精化模式（默认）：批量行与跳过可见，取消精化隐藏；默认选中首行，保存可用
    assert not dialog._batch_bar.isHidden()
    assert not dialog._skip_button.isHidden()
    assert dialog._clear_button.isHidden()
    assert dialog._current is not None
    assert dialog._save_button.isEnabled()
    assert dialog._suggest_one_button.isEnabled()
    # 已精化模式：批量行与跳过隐藏，取消精化可见且可用（curated 块）
    _click_scope(dialog, "已精化")
    assert dialog._batch_bar.isHidden()
    assert dialog._skip_button.isHidden()
    assert not dialog._clear_button.isHidden()
    assert dialog._clear_button.isEnabled()
    # 全部模式：取消精化仍可见
    _click_scope(dialog, "全部")
    assert not dialog._clear_button.isHidden()
    dialog.close()


# ---------------------------------------------------------------
# 批次5步骤0：拆分行为锚——锁定将在 F2 拆分中搬迁的行为细节
# ---------------------------------------------------------------

def _dual_file_corpus(tmp_path: Path) -> Path:
    """卡牌+武将两个语料文件各含一个待精化块（save_all 按文件分组写回的锚点）。"""
    root = tmp_path / "rag_corpus"
    _write(root / "卡牌RAG语料.json", [
        {"block_id": "card_1_测试牌", "card_type": "行动牌", "card_amount": "1",
         "timing": [], "trigger_condition": [], "keywords": [], "related": [],
         "effect": "效果", "effect_detail": "说明"},
    ])
    _write(root / "武将RAG语料.json", [
        {"block_id": "hero_1_甲", "hero": "甲", "faction": "魏",
         "skill": "突袭", "description": "描述", "settlement": "结算",
         "timing": [], "trigger_condition": [], "keywords": [], "related": []},
    ])
    return root


def test_save_all_groups_writes_by_corpus_file(tmp_path: Path, monkeypatch) -> None:
    """save_all 按语料文件分组批量写回：每文件一次 apply_curated，全部块完成池间迁移。"""
    _app()
    root = _dual_file_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"], trigger_condition=[], method="llm"))
    _suggest_all_sync(dialog, monkeypatch)
    assert len(dialog._llm_baseline) == 2

    writes: list[tuple[Path, dict, str]] = []
    monkeypatch.setattr(
        session_module, "apply_curated",
        lambda corpus_dir, updates, fname: writes.append((corpus_dir, dict(updates), fname)) or len(updates),
    )
    _answer_yes(monkeypatch)
    dialog._save_all()

    assert [w[2] for w in writes] == ["卡牌RAG语料.json", "武将RAG语料.json"]
    assert set(writes[0][1]) == {"card_1_测试牌"}
    assert set(writes[1][1]) == {"hero_1_甲"}
    assert dialog._pending == []
    assert len(dialog._curated) == 2
    assert all(state == "refined" for state in dialog._row_states.values())
    dialog.close()


def test_suggest_result_dropped_for_skipped_block(tmp_path: Path, monkeypatch) -> None:
    """批量建议运行中跳过的块，其迟到结果必须被丢弃，不得回写行状态"复活"（B5 锚）。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(1)
    skipped = dialog._current
    # 模拟批量建议进行中（生产 _suggest_all 已置位的控制器状态）
    controller = dialog._controller
    controller._running = True
    controller._single = False
    controller._total = 2
    controller._done = 0

    _answer_yes(monkeypatch)
    dialog._skip_current()
    assert skipped.block_id not in dialog._row_states

    late_update = RefinementUpdate(
        timing=["x"], trigger_condition=[], method="llm")
    controller._on_result_ready(skipped, late_update)

    assert skipped.block_id not in dialog._llm_baseline
    assert skipped.block_id not in dialog._row_states
    assert controller.done == 1  # 进度计数照常前进，仅结果被丢弃

    # 迟到的失败结果同样计数，但汇总按"仍在待精化池"过滤——已跳过块不得
    # 以"失败"名义出现在汇总弹窗（跳过是用户主动放弃）
    controller._on_result_ready(skipped, None)
    assert any(b.block_id == skipped.block_id for b in controller.failed)
    warnings_shown: list = []
    monkeypatch.setattr(dialog_module.QMessageBox, "warning",
                        lambda *a, **k: warnings_shown.append(k))
    dialog._finish_suggest_all()
    assert warnings_shown == []

    controller._running = False
    dialog.close()


def test_reject_cancels_running_suggest_and_releases_generator(tmp_path: Path) -> None:
    """建议进行中关闭对话框：worker 置取消、generator cancel+close 释放、无僵线程残留。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)

    class _FakeGenerator:
        def __init__(self) -> None:
            self.cancelled = False
            self.closed = False

        def cancel(self) -> None:
            self.cancelled = True

        def close(self) -> None:
            self.closed = True

    generator = _FakeGenerator()
    worker = sc_module.SuggestWorker(dialog._pending, generator)
    controller = dialog._controller
    controller._worker = worker
    controller._generator = generator
    controller._running = True

    dialog.reject()

    assert worker._cancelled is True
    assert generator.cancelled and generator.closed
    assert controller.is_running is False
    assert controller._generator is None
    assert controller._zombies == []  # 线程未启动，wait 立即返回，无僵线程转入持有列表
    # VUL-B2-002 契约：构造即入 LIVE_WORKERS（消除 start→run 窗口内被 GC
    # 析构 running QThread 的可能），finished 后退场
    assert worker in sc_module.LIVE_WORKERS
    worker.finished.emit()
    assert worker not in sc_module.LIVE_WORKERS


def test_zombie_finish_does_not_clobber_new_round(tmp_path: Path) -> None:
    """VUL-B3-001 回归：取消后僵尸 worker 迟到 finished 不得污染新一轮建议。

    时序：取消（僵尸转入持有）→ 立即启动新一轮 → 僵尸此刻才结束。
    原实现 _on_worker_finished 不区分来者，会清空新 worker 引用、关闭新生成器
    并以 _cancelled=False 误发 finished（新一轮被"提前宣告完成"）。
    用可编程 isRunning 的 QObject 假 worker 复刻时序（本文件约定不启真线程）。
    """

    class _FakeGenerator:
        def __init__(self) -> None:
            self.cancelled = False
            self.closed = False

        def cancel(self) -> None:
            self.cancelled = True

        def close(self) -> None:
            self.closed = True

    class _FakeWorker(QObject):
        finished = Signal()

        def __init__(self, generator: _FakeGenerator) -> None:
            super().__init__()
            self._generator = generator
            self._cancelled = False
            self.running = True

        def isRunning(self) -> bool:
            return self.running

        def wait(self, msecs: int) -> bool:
            return not self.running

    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    controller = dialog._controller

    old_gen, new_gen = _FakeGenerator(), _FakeGenerator()
    zombie = _FakeWorker(old_gen)
    controller._worker = zombie
    controller._generator = old_gen
    controller._running = True
    zombie.finished.connect(controller._on_worker_finished)  # 复刻 start() 的接线

    controller.cancel_and_shutdown()

    assert zombie._cancelled is True
    assert old_gen.cancelled
    assert not old_gen.closed  # VUL-B2-001：线程未退出前不关闭生成器
    assert controller._zombies == [zombie]

    # 新一轮建议启动后，僵尸才真正结束
    new_worker = _FakeWorker(new_gen)
    controller._worker = new_worker
    controller._generator = new_gen
    controller._running = True
    controller._cancelled = False
    finished_signals: list[bool] = []
    controller.finished.connect(finished_signals.append)

    zombie.running = False
    zombie.finished.emit()

    assert old_gen.closed                     # 旧生成器此刻延迟释放
    assert not new_gen.closed                 # 新生成器不受牵连
    assert controller._worker is new_worker   # 新 worker 引用不被清空
    assert controller.is_running              # 运行状态不被复位
    assert controller._zombies == []
    assert finished_signals == []             # 不误发"提前完成"


def _cancelled_zombie(controller) -> QObject:
    """复刻「取消时线程仍卡在一次网络请求上」：接入可编程假 worker 后取消，返回转入持有的僵尸。"""
    class _FakeWorker(QObject):
        finished = Signal()
        result_ready = Signal(object, object)

        def __init__(self) -> None:
            super().__init__()
            self._generator = None
            self._cancelled = False
            self.running = True

        def isRunning(self) -> bool:
            return self.running

        def wait(self, msecs: int) -> bool:
            return not self.running

    zombie = _FakeWorker()
    controller._worker = zombie
    controller._running = True
    zombie.result_ready.connect(controller._on_result_ready)  # 复刻 start() 的接线
    controller.cancel_and_shutdown()
    assert controller._zombies == [zombie]
    return zombie


def test_zombie_late_result_does_not_pollute_new_single_round(tmp_path, monkeypatch) -> None:
    """回归：取消后僵尸 worker 的迟到结果不计入新一轮，也不以新一轮的 is_single 转发。

    时序：取消（僵尸转入持有）→ 立即对同一块启动单块建议 → 新一轮尚未产出时，
    僵尸的末块结果才到。原实现 _on_result_ready 不区分来者：新一轮进度瞬间变 2/1
    （实为 0）、旧块的失败被算进新一轮失败数；迟到的批量结果还以 is_single=True
    转发——成功的把编辑框填掉，失败的弹出一个并不属于单块建议的「建议失败」框。
    """
    _app()
    warnings_shown: list = []
    monkeypatch.setattr(dialog_module.QMessageBox, "warning",
                        lambda *a, **k: warnings_shown.append(a[2]))
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    controller = dialog._controller
    zombie = _cancelled_zombie(controller)

    # 新一轮：对当前块的单块建议，尚未产出任何结果
    controller._worker = QObject()
    controller._running = True
    controller._cancelled = False
    controller._single = True
    controller._total = 1
    controller._done = 0
    controller._failed = []
    forwarded: list = []
    controller.result_ready.connect(
        lambda block, update, is_single: forwarded.append((block, update, is_single)))
    strays: list = []
    controller.stray_result_ready.connect(lambda block, update: strays.append((block, update)))
    editor_before = dialog._field_editors["timing"].toPlainText()

    late_block = dialog._current
    late_update = RefinementUpdate(timing=["迟到建议"], trigger_condition=[], method="llm")
    zombie.result_ready.emit(late_block, late_update)
    zombie.result_ready.emit(late_block, None)

    assert controller.done == 0                        # 新一轮进度不被虚增
    assert controller.failed == []                     # 旧块的失败不进新一轮失败数
    assert forwarded == []                             # 不以新一轮的 is_single 转发
    assert dialog._field_editors["timing"].toPlainText() == editor_before  # 编辑框不被回填
    assert warnings_shown == []                        # 不弹出并不属于单块建议的失败框
    assert strays == [(late_block, late_update), (late_block, None)]  # 原样转交宿主
    dialog.close()


def test_zombie_late_result_applies_to_block_but_not_new_progress(tmp_path) -> None:
    """迟到结果照常落到块上（已完成建议不浪费），但不进新一轮的进度小窗。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    controller = dialog._controller
    zombie = _cancelled_zombie(controller)

    # 新一轮：2 块批量建议，进度小窗已打开，尚未产出任何结果
    controller._worker = QObject()
    controller._running = True
    controller._cancelled = False
    controller._single = False
    controller._total = 2
    controller._done = 0
    controller._failed = []
    progress = dialog_module.SuggestProgressDialog(2, dialog)
    dialog._suggest_progress_dialog = progress
    status_before = progress._status_label.text()

    late_block = dialog._pending[0]
    zombie.result_ready.emit(
        late_block, RefinementUpdate(timing=["迟到建议"], trigger_condition=[], method="llm"))

    assert late_block.block_id in dialog._llm_baseline   # 已完成的建议落到块上
    assert progress._progress.value() == 0               # 新一轮进度不动
    assert progress._status_label.text() == status_before  # 「最新完成」也不被旧块冒名

    controller._running = False
    dialog._close_suggest_progress()
    dialog.close()


def test_release_generator_close_failure_logged(caplog) -> None:
    """TD-A5-003 回归：generator.close() 异常记录 warning，不再静默吞掉。"""
    import logging

    class _BoomGenerator:
        def close(self) -> None:
            raise RuntimeError("连接池已损坏")

    with caplog.at_level(logging.WARNING, logger="index_refinement"):
        sc_module.SuggestController._release_generator(_BoomGenerator())

    assert any("释放生成器失败" in r.message for r in caplog.records)


def test_collect_update_method_llm_manual_and_no_baseline(tmp_path: Path) -> None:
    """_collect_update 的 method 判定：与 LLM 建议一致→llm，被修改→manual，无建议→manual。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    block_id = dialog._current.block_id

    dialog._field_editors["timing"].setPlainText("出牌阶段")
    assert dialog._collect_update().method == "manual"  # 无 LLM 基线

    dialog._llm_baseline[block_id] = {"timing": "出牌阶段", "trigger_condition": ""}
    assert dialog._collect_update().method == "llm"  # 与建议逐字一致

    dialog._field_editors["trigger_condition"].setPlainText("偏离建议")
    assert dialog._collect_update().method == "manual"  # 偏离建议
    dialog.close()


def test_save_current_selects_next_row(tmp_path: Path) -> None:
    """保存后定位到原位置（下一条顺位补上），不跳回全局第一条（连续编辑流）。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)  # card_1_测试牌
    dialog._field_editors["timing"].setPlainText("出牌阶段")
    dialog._save_current()
    # card_1 保存后移出待精化清单，原位置由 card_2 补上并自动选中
    assert dialog._table.rowCount() == 1
    assert dialog._current is not None and dialog._current.block_id == "card_2_半空牌"
    assert dialog._table.currentRow() == 0
    dialog.close()


def test_save_curated_stays_on_same_row(tmp_path: Path) -> None:
    """已精化范围保存后块仍在清单：定位回原块而非跳转。"""
    _app()
    root = _curated_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _click_scope(dialog, "已精化")
    dialog._field_editors["timing"].setPlainText("回合开始时")
    dialog._save_current()
    assert any(b.block_id == "card_3_已精化" for b in dialog._curated)
    assert dialog._current is not None and dialog._current.block_id == "card_3_已精化"
    dialog.close()


def test_card_block_disables_non_applicable_fields(tmp_path: Path) -> None:
    """卡牌块没有 target/special_rules 字段：编辑器置灰、提示"卡牌块无此字段"、徽标 —。

    武将技能块 4 张卡片全部可用（字段按块类型启用）。
    """
    _app()
    root = _dual_file_corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    assert dialog._current.kind == "card"
    assert not dialog._field_editors["target"].isEnabled()
    assert dialog._field_editors["target"].placeholderText() == dialog_module._NOT_APPLICABLE_HINT
    assert dialog._field_badges["target"].text() == "—"
    assert dialog._field_editors["special_rules"].placeholderText() == dialog_module._NOT_APPLICABLE_HINT
    # 切到武将技能块：target/special_rules 恢复可用与常规提示
    dialog._table.selectRow(1)
    assert dialog._current.kind == "skill"
    assert dialog._field_editors["target"].isEnabled()
    assert dialog._field_editors["special_rules"].isEnabled()
    assert dialog._field_editors["target"].placeholderText() != dialog_module._NOT_APPLICABLE_HINT
    dialog.close()


def test_reject_with_dirty_edit_during_single_suggest_prompts_discard(tmp_path: Path, monkeypatch) -> None:
    """单块建议运行中带未保存编辑关闭：先取消善后，仍须弹脏确认（审阅回归锚）。

    原实现 elif 结构在单块场景跳过确认、静默丢编辑——本用例锁定"取消与
    脏确认并行"的修复语义。
    """
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    dialog._field_editors["timing"].setPlainText("人工填写")
    assert dialog._dirty

    class _FakeGenerator:
        def __init__(self) -> None:
            self.cancelled = False
            self.closed = False

        def cancel(self) -> None:
            self.cancelled = True

        def close(self) -> None:
            self.closed = True

    generator = _FakeGenerator()
    controller = dialog._controller
    controller._worker = sc_module.SuggestWorker(dialog._pending, generator)
    controller._generator = generator
    controller._running = True

    answers = iter([dialog_module.QMessageBox.StandardButton.No])
    monkeypatch.setattr(dialog_module.QMessageBox, "question", lambda *a, **k: next(answers))
    closed: list[int] = []
    monkeypatch.setattr(dialog_module.QDialog, "reject", lambda self: closed.append(1))

    dialog.reject()

    assert generator.cancelled and generator.closed  # 善后照常执行
    assert closed == []  # 用户拒绝放弃 → 对话框保持打开
    assert dialog._dirty and dialog._current is not None

    # 改答"放弃"：再次关闭应通过确认并关闭
    answers = iter([dialog_module.QMessageBox.StandardButton.Yes])
    monkeypatch.setattr(dialog_module.QMessageBox, "question", lambda *a, **k: next(answers))
    dialog.reject()
    assert closed == [1]


def test_focus_query_switches_scope_and_selects_match(tmp_path: Path) -> None:
    """P1-1 时效跳转定位：切「全部」范围、预填搜索、自动选中目标并加载右侧。"""
    _app()
    dialog = IndexRefinementDialog(_curated_corpus(tmp_path), focus_queries=["已精化"])
    assert dialog._scope == "all"
    # 程序切范围后「全部」按钮高亮同步（按文本定位，不依赖枚举序）
    scope_buttons = {b.text(): b for b in dialog._scope_group.buttons()}
    assert scope_buttons["全部"].isChecked()
    assert dialog._search_edit.text() == "已精化"
    assert dialog._current is not None
    assert dialog._current.block_id == "card_3_已精化"
    assert dialog._editor_title.text() == "已精化"  # 右侧工作区已加载该块
    dialog.close()


def test_focus_query_without_match_keeps_query_and_empty_state(tmp_path: Path) -> None:
    """P1-1 定位目标不存在：保留搜索词显示空态，不静默清空（用户可见原因）。"""
    _app()
    dialog = IndexRefinementDialog(_corpus(tmp_path), focus_queries=["不存在的块"])
    assert dialog._search_edit.text() == "不存在的块"
    assert dialog._current is None
    assert dialog._list_pane.empty_state.isVisibleTo(dialog)
    dialog.close()


def test_focus_navigation_cycles_through_targets(tmp_path: Path) -> None:
    """P1-1 ii「下一条」导航：逐站循环定位、文案 i/N、手动改搜索后自动重置、环形回绕。"""
    _app()
    dialog = IndexRefinementDialog(
        _curated_corpus(tmp_path), focus_queries=["已精化", "测试牌"])
    # 初始站 1/2：定位第一个目标
    assert dialog._focus_nav_label.isVisibleTo(dialog)
    assert dialog._focus_nav_label.text() == "过期复核 1/2"
    assert dialog._current is not None and dialog._current.block_id == "card_3_已精化"
    # 下一站：搜索词切换、定位第二目标
    dialog._focus_next_button.click()
    assert dialog._search_edit.text() == "测试牌"
    assert dialog._current is not None and dialog._current.block_id == "card_1_测试牌"
    assert dialog._focus_nav_label.text() == "过期复核 2/2"
    # 手动改搜索词后点「下一条」：导航重置搜索并回到目标站（环形回绕到 1/2）
    dialog._search_edit.setText("随便看看")
    dialog._focus_next_button.click()
    assert dialog._search_edit.text() == "已精化"
    assert dialog._focus_nav_label.text() == "过期复核 1/2"
    assert dialog._current is not None and dialog._current.block_id == "card_3_已精化"
    dialog.close()


def test_focus_navigation_hidden_without_targets(tmp_path: Path) -> None:
    """普通打开（无导航目标）：导航行不出现。"""
    _app()
    dialog = IndexRefinementDialog(_curated_corpus(tmp_path))
    assert not dialog._focus_nav_label.isVisibleTo(dialog)
    assert not dialog._focus_next_button.isVisibleTo(dialog)
    dialog.close()


# ---------------------------------------------------------------------------
# P1-2 批量建议进度小窗：同步链路关闭、逐块喂进度、取消善后、单块按钮文字
# ---------------------------------------------------------------------------


def test_suggest_all_sync_closes_progress_dialog(tmp_path: Path, monkeypatch) -> None:
    """批量建议同步链路：小窗先建后启动，替身跑完全程即被关闭置空，不 show 不复活。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    _fake_generator(monkeypatch)
    monkeypatch.setattr(sc_module, "suggest_one", lambda block, gen: RefinementUpdate(
        timing=["出牌阶段"], trigger_condition=["打出时"], method="llm"))
    _suggest_all_sync(dialog, monkeypatch)
    # 同步替身在 start() 内跑完全程并经 _on_suggest_finished 关闭小窗；
    # 身份比对守卫防止 start 返回后对已关闭的窗 update/show 复活
    assert dialog._suggest_progress_dialog is None
    assert dialog._suggest_all_button.isEnabled()
    dialog.close()


def test_suggest_result_feeds_progress_dialog(tmp_path: Path) -> None:
    """逐块结果回调喂进度小窗：计数/失败数/最新完成随 controller 状态刷新。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._suggest_progress_dialog = dialog_module.SuggestProgressDialog(2, dialog)
    controller = dialog._controller
    controller._running = True
    controller._single = False
    controller._total = 2
    controller._done = 0

    block = dialog._pending[0]
    controller._on_result_ready(
        block, RefinementUpdate(timing=["x"], trigger_condition=[], method="llm"))
    progress = dialog._suggest_progress_dialog
    assert progress._progress.maximum() == 2
    assert progress._progress.value() == 1
    assert "最新完成：测试牌" in progress._status_label.text()

    # 失败块：计数前进、失败数 +1、不覆盖「最新完成」
    controller._on_result_ready(block, None)
    assert progress._progress.value() == 2
    assert "失败 1" in progress._status_label.text()
    assert "最新完成：测试牌" in progress._status_label.text()

    controller._running = False
    dialog._close_suggest_progress()
    assert dialog._suggest_progress_dialog is None
    dialog.close()


def test_cancel_suggest_restores_buttons_and_keeps_dialog_open(
        tmp_path: Path, monkeypatch) -> None:
    """进度小窗「取消」：中止建议、关小窗、按钮恢复，对话框保持可继续操作。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._suggest_progress_dialog = dialog_module.SuggestProgressDialog(2, dialog)
    controller = dialog._controller
    controller._running = True
    controller._single = False
    controller._total = 2
    controller._done = 1
    cancelled: list[bool] = []

    def _fake_cancel() -> None:
        controller._running = False  # 镜像生产语义：cancel_and_shutdown 复位运行态
        cancelled.append(True)

    monkeypatch.setattr(controller, "cancel_and_shutdown", _fake_cancel)
    toasts: list[tuple] = []
    monkeypatch.setattr(dialog_module, "show_toast", lambda *a, **k: toasts.append(a))

    dialog._cancel_suggest()

    assert cancelled == [True]
    assert dialog._suggest_progress_dialog is None
    assert dialog._suggest_all_button.isEnabled()
    assert dialog._save_button.isEnabled()
    assert toasts and "1/2" in toasts[0][1]


def test_single_suggest_button_text_feedback(tmp_path: Path) -> None:
    """单块建议运行中按钮文字「建议中…」，结束/取消恢复原文案；批量运行不改文字。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    dialog._table.selectRow(0)
    controller = dialog._controller

    controller._running = True
    controller._single = True
    dialog._update_overview()
    assert dialog._suggest_one_button.text() == "建议中…"

    # 批量建议运行中：单块按钮只禁用不改文字（进度由小窗承载）
    controller._single = False
    dialog._update_overview()
    assert dialog._suggest_one_button.text() == "LLM 建议（当前）"

    controller._running = False
    dialog._update_overview()
    assert dialog._suggest_one_button.text() == "LLM 建议（当前）"
    dialog.close()


def test_reject_closes_progress_dialog_first(tmp_path: Path, monkeypatch) -> None:
    """建议进行中整窗关闭：进度小窗先行关闭，任务中止善后仍由 cancel_and_shutdown 承担。"""
    _app()
    root = _corpus(tmp_path)
    dialog = IndexRefinementDialog(root)
    progress = dialog_module.SuggestProgressDialog(2, dialog)
    dialog._suggest_progress_dialog = progress
    controller = dialog._controller
    controller._running = True
    controller._single = False
    controller._total = 2
    controller._done = 0
    monkeypatch.setattr(controller, "cancel_and_shutdown", lambda: None)

    dialog.reject()

    assert dialog._suggest_progress_dialog is None
    assert not progress.isVisible()
