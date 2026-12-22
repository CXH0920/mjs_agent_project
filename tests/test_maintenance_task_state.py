# -*- coding: utf-8 -*-
"""知识库维护长任务状态（src/ui/maintenance/maintenance_task_state.py）测试。"""

from __future__ import annotations

import pytest
from src.ui.maintenance.maintenance_task_state import (
    CHIP_KINDS,
    CHIP_REFRESH_TICKS,
    MaintenanceTaskState,
    TaskProgress,
    clock_text,
    format_elapsed,
    friendly_label,
    rule_doc_script_label,
    script_label,
)

# maintain_rag 的真实输出形态（计划行、执行行、判定行、收尾行）：进度与点名都从这些现有行里认
_FAILED_RUN = (
    "计划执行 10 个任务：武将语料、卡牌语料、加强削弱语料、元规则、装备属性语料、其余五项\n"
    + "".join(f"[执行] {name}  <-  build.py\n  ✅ 生成与校验通过\n" for name in (
        "武将语料", "卡牌语料", "加强削弱语料", "元规则"))
    + "[执行] 装备属性语料  <-  build_equip.py\n  ❌ 执行失败：build_equip.py\n"
    "终止后续任务（可加 --keep-going 继续）。\n================================================================\n"
    "完成，但有失败任务：装备属性语料\n")


@pytest.fixture(autouse=True)
def _needs_app(qapp) -> None:
    """MaintenanceTaskState 持有 QTimer，用例须有 QApplication。"""


def test_friendly_label_matches_entry_names() -> None:
    assert friendly_label("src.rag.indexer", []) == "重建向量索引"
    assert friendly_label("src.scripts.maintain_rag", ["--force", "--build-index"]) == "重建语料+索引"
    assert friendly_label("src.scripts.maintain_rag", ["--force", "--only", "武将语料"]) == "重建武将语料"
    assert friendly_label("src.scripts.maintain_rag", ["--force"]) == "重建全部语料"
    assert friendly_label("src.scripts.maintain_rag", []) == "语料维护"
    assert friendly_label("src.scripts.prejudge_validity", ["--kind", "combo"]) == "AI 预判有效性"


def test_rebuilds_index_covers_standalone_and_corpus_chained_rebuilds() -> None:
    """会重建向量索引的任务：单独重建，或语料重建后联动重建（启动前检索让路、收尾恢复）。"""
    task = MaintenanceTaskState()
    task.begin("重建向量索引", "src.rag.indexer", [], kind="index", cancellable=True)
    assert task.rebuilds_index
    task.begin("重建语料+索引", "src.scripts.maintain_rag", ["--force", "--build-index"], kind="corpus")
    assert task.rebuilds_index
    task.begin("重建全部语料", "src.scripts.maintain_rag", ["--force"], kind="corpus")
    assert not task.rebuilds_index
    task.begin("AI 预判有效性", "src.scripts.prejudge_validity", ["--kind", "combo"], kind="prejudge")
    assert not task.rebuilds_index


def test_rule_doc_script_label_parses_first_line() -> None:
    # 实际首行是模块形态、没有 .py（RuleDocPanel._run_script 回显的命令行）
    assert rule_doc_script_label("$ python -m src.scripts.audit_rule_doc\n✔ 执行完成") == "元规则文档检查"
    assert rule_doc_script_label("$ python -m src.scripts.apply_rule_proposal --proposal x.json") == "合入元规则提案"
    assert rule_doc_script_label("$ python -m src.scripts.unknown_script") == "元规则脚本"
    assert rule_doc_script_label("$ python -m src.scripts.sync_rule_stats.py") == "元规则数据同步"  # 带 .py 的写法照认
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

    def test_prejudge_step_line(self) -> None:
        progress = TaskProgress("prejudge")
        assert progress.feed("预判范围：组合语料；待判定武将 35 名，其中需要预判 35 名（其余已有预判）\n") is None
        assert progress.feed("[3/35] 项羽 → 可能影响，点名 2 条（4.5s）\n") == "3/35 项羽"
        assert progress.feed("[4/35] 韩信 → 不影响（6.0s）\n") == "4/35 韩信"

    def test_noise_is_ignored(self) -> None:
        progress = TaskProgress("corpus")
        assert progress.feed("  ✅ 生成与校验通过\n  | 输出\n") is None
        assert progress.text == ""

    def test_corpus_verdict_lines_are_counted_not_shown(self) -> None:
        """调度脚本的判定行只记账、不进进度：通过 / 失败的任务名是失败点名的依据。"""
        progress = TaskProgress("corpus")
        progress.feed("计划执行 3 个任务：甲、乙、丙\n")
        progress.feed("[执行] 甲语料  <-  build_a.py\n  ✅ 生成与校验通过\n")
        progress.feed("[执行] 乙语料  <-  build_b.py\n  ❌ 执行失败：build_b.py\n")
        assert progress.text == "2/3 乙语料"  # 判定行不覆盖进度行
        assert progress.failure_text() == "完成 1 项，失败 1 项（乙语料），其余 1 项未执行"

    def test_block_count_failure_and_scheduler_crash_count_as_failed(self) -> None:
        """块数校验未通过同样记失败；子进程输出里同形的「通过」行（带「|」前缀）不算数；
        调度脚本自己中途崩溃时，正在跑的那项没有判定行，记为没完成。"""
        progress = TaskProgress("corpus")
        progress.feed("计划执行 2 个任务：甲、乙\n[执行] 甲语料  <-  a.py\n"
                      "  |   ✅ 生成与校验通过\n  | ...（共 20 行输出，已截断）\n"
                      "  ⚠️ 块数校验未通过\n")
        assert progress.failure_text() == "完成 0 项，失败 1 项（甲语料），其余 1 项未执行"
        progress = TaskProgress("corpus")
        progress.feed("计划执行 2 个任务：甲、乙\n[执行] 甲语料  <-  a.py\n")
        assert progress.failure_text() == "完成 0 项，失败 1 项（甲语料），其余 1 项未执行"

    def test_failure_text_needs_plan_line(self) -> None:
        """没有计划行（崩溃在计划之前，或本就不是语料任务）时无从点名，交回通用文案。"""
        assert TaskProgress("corpus").failure_text() == ""
        assert TaskProgress("index").failure_text() == ""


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

    def test_corpus_failure_conclusion_names_failed_tasks(self) -> None:
        """R11.5：结论点名失败与数量——完成几项、失败几项（哪些）、其余几项未执行。"""
        task = MaintenanceTaskState()
        task.begin("重建全部语料", "src.scripts.maintain_rag", ["--force"], kind="corpus")
        task.note_output(_FAILED_RUN)
        assert task.conclusion_text(1, "failure") == (
            "✘ 有语料任务失败：完成 4 项，失败 1 项（装备属性语料），其余 5 项未执行")
        # 点名只进日志末行；日志头与主窗口提示仍是「任务名 · 失败 · 耗时」（5.1）
        assert task.result_text("failure").startswith("重建全部语料 · 失败 · ")

    def test_result_text_and_failed_chip(self) -> None:
        task = MaintenanceTaskState()
        states = self._record(task)
        task.begin("合入元规则提案", "apply_rule_proposal", [], kind="rule_doc")
        for _ in range(CHIP_REFRESH_TICKS):
            task._on_tick()
        # 秒级任务不占状态栏胶囊：开始即收起上一次的红色胶囊，计时到点也不弹进行中
        assert states == [("idle", "")]
        assert task.result_text("failure").startswith("合入元规则提案 · 失败 · ")
        task.finish("failure")
        assert states[-1] == ("failed", "知识库：合入元规则提案失败")
        assert task.elapsed() == 0.0  # 收尾后停表

    def test_prejudge_task_chip_cancel_and_outcomes(self) -> None:
        """AI 预判走同一通道：几十名武将各一次调用，占状态栏胶囊；取消说明已完成的预判保留、
        费用收不回。结局按退出码分派：通道不可用（3）是提醒，「无待判定」（2）是成功——
        结论行跟着结局走，不能因为退出码非 0 写成「执行失败」。"""
        task = MaintenanceTaskState()
        states = self._record(task)
        headers: list[str] = []
        task.tick.connect(headers.append)
        task.begin("AI 预判有效性", "src.scripts.prejudge_validity", ["--kind", "combo"], kind="prejudge")
        assert "prejudge" in CHIP_KINDS
        assert states == [("running", "知识库：AI 预判有效性 · 0:00")]
        assert "预判结果会保留" in task.cancel_warning() and "费用无法收回" in task.cancel_warning()
        task.note_output("[12/35] 项羽 → 不影响（3.2s）\n")
        assert headers == ["AI 预判有效性 · 12/35 项羽 · 已用 0 秒"]

        task.request_cancel()
        assert task.outcome_for(1) == ("cancelled", "")
        assert task.conclusion_text(1, "cancelled") == "⊘ 已取消：已完成武将的预判结果已保留，下次只补未判的"
        assert task.result_text("cancelled") == (
            "AI 预判有效性 · 已取消 · 已完成武将的预判结果已保留，下次只补未判的 · 0 秒")
        task.cancel_requested = False

        assert task.outcome_for(3) == ("notice", "大模型通道不可用，预判未执行")
        assert task.conclusion_text(3, "notice", "大模型通道不可用，预判未执行") == "⚠ 大模型通道不可用，预判未执行"
        assert task.outcome_for(2) == ("success", "没有待判定的武将，无需预判")
        assert task.conclusion_text(2, "success", "没有待判定的武将，无需预判") == "✔ 没有待判定的武将，无需预判"
        assert task.outcome_for(0) == ("success", "")
        assert task.conclusion_text(0, "success") == "✔ 执行完成"
        assert task.outcome_for(1) == ("failure", "")
        assert task.conclusion_text(1, "failure") == "✘ 执行失败，详见上方输出"


def test_conclusion_for_start_failure_does_not_show_exit_code() -> None:
    from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE

    task = MaintenanceTaskState()
    task.begin("重建向量索引", "src.rag.indexer", [], kind="index")
    text = task.conclusion_text(FAILED_TO_START_EXIT_CODE, "failure")
    assert "启动失败" in text and "退出码" not in text
