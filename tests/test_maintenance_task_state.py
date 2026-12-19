# -*- coding: utf-8 -*-
"""知识库维护长任务状态（src/ui/maintenance/maintenance_task_state.py）测试。"""

from __future__ import annotations

import pytest
from src.ui.maintenance.maintenance_task_state import (
    MaintenanceTaskState,
    TaskProgress,
    clock_text,
    format_elapsed,
    friendly_label,
    rule_doc_script_label,
    script_label,
)


@pytest.fixture(autouse=True)
def _needs_app(qapp) -> None:
    """MaintenanceTaskState 持有 QTimer，用例须有 QApplication。"""


def test_friendly_label_matches_entry_names() -> None:
    assert friendly_label("src.rag.indexer", []) == "重建向量索引"
    assert friendly_label("src.scripts.maintain_rag", ["--force", "--build-index"]) == "重建语料+索引"
    assert friendly_label("src.scripts.maintain_rag", ["--force", "--only", "武将语料"]) == "重建武将语料"
    assert friendly_label("src.scripts.maintain_rag", []) == "语料维护"


def test_rule_doc_script_label_parses_first_line() -> None:
    text = "$ python -m src.scripts.audit_rule_doc.py\n✔ 执行完成"
    assert rule_doc_script_label(text) == "元规则文档检查"
    assert rule_doc_script_label("$ python -m src.scripts.unknown.py") == "元规则脚本"
    assert rule_doc_script_label("") == "元规则脚本"
    assert script_label("propose_rule_changes") == "元规则分诊起草"


def test_elapsed_formatting() -> None:
    assert format_elapsed(12.4) == "12 秒"
    assert format_elapsed(65) == "1 分 05 秒"
    assert clock_text(125) == "2:05"


class TestTaskProgress:
    def test_corpus_counts_executed_tasks_against_plan(self) -> None:
        progress = TaskProgress("corpus")
        assert progress.feed("RAG 语料维护调度\n计划执行 3 个任务：甲、乙、丙\n") is None
        assert progress.feed("-" * 64 + "\n[执行] 甲语料  <-  build_a.py\n") == "1/3 甲语料"
        assert progress.feed("[执行] 乙语料  <-  build_b.py\n") == "2/3 乙语料"

    def test_line_split_across_chunks_is_stitched(self) -> None:
        """输出按块到达，一行可能被切断：不能因此丢掉进度行。"""
        progress = TaskProgress("corpus")
        assert progress.feed("[执行] 卡牌语料  <-  build_c") is None
        assert progress.feed("ard.py\n") == "卡牌语料"  # 没见过计划行时只报任务名

    def test_corpus_with_index_step_reports_index_stage(self) -> None:
        progress = TaskProgress("corpus")
        assert progress.feed("\n[索引] 语料已更新，重建向量索引 ...\n") == "重建向量索引"

    def test_index_stages(self) -> None:
        progress = TaskProgress("index")
        assert progress.feed("[1/4] 加载语料 ...\n") == "1/4 加载语料"
        assert progress.feed("[2/4] 加载向量编码器：backend=onnx\n") == "2/4 加载向量编码器"
        assert progress.feed("[3/4] 向量化 1310 块（batch=32）...\n") == "3/4 向量化"
        assert progress.feed("[4/4] 写入向量库 → G:/x/chroma\n") == "4/4 写入向量库"
        assert progress.text == "4/4 写入向量库"

    def test_triage_step_line(self) -> None:
        progress = TaskProgress("triage")
        assert progress.feed("[8/23] 司马懿·忍 → 无需动母本（12.3s）\n") == "8/23 司马懿·忍"
        # 分诊只认自己的进度行（结尾带耗时）：同为 [n/4] 形态的索引阶段行不算
        assert progress.feed("[4/4] 写入向量库 → x\n") is None

    def test_noise_is_ignored(self) -> None:
        progress = TaskProgress("corpus")
        assert progress.feed("  ✅ 生成与校验通过\n  | 输出\n") is None
        assert progress.text == ""


class TestMaintenanceTaskState:
    @staticmethod
    def _record(task: MaintenanceTaskState) -> list[tuple[str, str]]:
        states: list[tuple[str, str]] = []
        task.state_changed.connect(lambda state, text: states.append((state, text)))
        return states

    def test_begin_emits_running_and_finish_stops(self) -> None:
        task = MaintenanceTaskState()
        states = self._record(task)
        assert not task._timer.isActive()

        task.begin("重建向量索引", "src.rag.indexer", [], kind="index", cancellable=True)

        assert task._timer.isActive()
        assert states[0][0] == "running" and states[0][1].startswith("知识库：重建向量索引 · ")
        task.finish("success")
        assert not task._timer.isActive()
        assert states[-1] == ("idle", "")

    def test_progress_updates_header(self) -> None:
        task = MaintenanceTaskState()
        headers: list[str] = []
        task.tick.connect(headers.append)
        task.begin("重建语料+索引", "src.scripts.maintain_rag", ["--force", "--build-index"],
                   kind="corpus")
        assert task.header_text() == "重建语料+索引 · 已用 0 秒"

        task.note_output("计划执行 2 个任务\n[执行] 武将语料  <-  build.py\n")
        task.note_output("  ✅ 生成与校验通过\n")  # 无进度信息不逐块刷新

        assert headers == ["重建语料+索引 · 1/2 武将语料 · 已用 0 秒"]

    def test_tick_refreshes_chip_every_fifteen_seconds(self) -> None:
        task = MaintenanceTaskState()
        states = self._record(task)
        task.begin("重建向量索引", "src.rag.indexer", [], kind="index")
        for _ in range(14):
            task._on_tick()
        assert [s for s, _t in states] == ["running"]  # 胶囊不逐秒刷
        task._on_tick()
        assert [s for s, _t in states] == ["running", "running"]

    def test_cancel_warning_by_task_and_stage(self) -> None:
        task = MaintenanceTaskState()
        task.begin("元规则分诊起草", "src.scripts.propose_rule_changes", [], kind="triage")
        assert "费用无法收回" in task.cancel_warning()

        task.begin("重建向量索引", "src.rag.indexer", [], kind="index")
        assert "保持原样" in task.cancel_warning()  # 向量化阶段：旧索引未动
        task.note_output("[4/4] 写入向量库 → x\n")
        assert "不完整的索引" in task.cancel_warning()
        assert task.writing_index()

        task.begin("重建语料+索引", "src.scripts.maintain_rag", ["--force", "--build-index"], kind="corpus")
        assert "已完成的语料保留" in task.cancel_warning()
        task.begin("重建武将语料", "src.scripts.maintain_rag", ["--force", "--only", "武将语料"],
                   kind="corpus")
        assert "保持待重建" in task.cancel_warning()

    def test_outcome_and_conclusion(self) -> None:
        task = MaintenanceTaskState()
        task.begin("重建武将语料", "src.scripts.maintain_rag", ["--force", "--only", "武将语料"],
                   kind="corpus")
        assert task.outcome_for(0) == ("success", "")
        task.request_cancel()
        assert task.outcome_for(0) == ("success", "")  # 已成功收尾不记成取消
        assert task.outcome_for(1) == ("cancelled", "")
        assert "⊘ 已取消" in task.conclusion_text(1, "cancelled")

        task.begin("重建语料+索引", "src.scripts.maintain_rag", ["--force", "--build-index"], kind="corpus")
        outcome, note = task.outcome_for(2)  # 语料已更新、只是索引没建成：提醒不按失败
        assert outcome == "notice" and "向量索引重建失败" in note
        assert task.conclusion_text(2, outcome, note) == "⚠ " + note
        assert task.outcome_for(1) == ("failure", "")
        assert "有语料任务失败" in task.conclusion_text(1, "failure")
        assert task.conclusion_text(0, "success") == "✔ 执行完成"

        task.begin("重建向量索引", "src.rag.indexer", [], kind="index")
        task.note_output("[4/4] 写入向量库 → x\n")
        assert "索引不完整" in task.conclusion_text(1, "cancelled")  # 写入阶段被取消
        assert "索引重建完成" in task.conclusion_text(0, "success")
        assert "索引重建失败" in task.conclusion_text(1, "failure")
        assert "退出码" not in task.conclusion_text(1, "failure")

    def test_result_text_and_failed_chip(self) -> None:
        task = MaintenanceTaskState()
        states = self._record(task)
        task.begin("合入元规则提案", "apply_rule_proposal", [], kind="rule_doc")
        assert task.result_text("failure").startswith("合入元规则提案 · 失败 · ")
        task.finish("failure")
        assert states[-1] == ("failed", "知识库：合入元规则提案失败")
        assert task.elapsed() == 0.0  # 收尾后停表


def test_conclusion_for_start_failure_does_not_show_exit_code() -> None:
    from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE

    task = MaintenanceTaskState()
    task.begin("重建向量索引", "src.rag.indexer", [], kind="index")
    text = task.conclusion_text(FAILED_TO_START_EXIT_CODE, "failure")
    assert "启动失败" in text and "退出码" not in text
