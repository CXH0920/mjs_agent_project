# -*- coding: utf-8 -*-
"""知识库维护长任务状态（maintenance_task_state.py）。

维护页两路脚本执行（语料构建 / 元规则脚本）共用的进行中状态：已用时计时、
进度文本、取消意图，以及结局 → 界面措辞的映射。面板只持有一个实例并接线
（日志头部元信息、取消按钮、状态栏胶囊、执行历史标签）；本模块不持有控件。

进度不另约定机器可读格式，直接认各脚本现有的阶段行与计数行。
"""

from __future__ import annotations

import re
import time

from PySide6.QtCore import QObject, QTimer, Signal
from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE
from src.business.rag.retriever_lifecycle import is_index_rebuild

TICK_MS = 1000
CHIP_REFRESH_TICKS = 15  # 状态栏胶囊的计时每 15 秒刷新；日志头部逐秒
# 占用主窗口状态栏胶囊的长任务（数十秒以上）；秒级的检查/同步/合入只在本页显示进行中
CHIP_KINDS = frozenset({"corpus", "index", "triage", "prejudge"})

# 元规则脚本名 → 友好名（执行历史、日志头部、状态栏胶囊共用）
RULE_DOC_SCRIPT_LABELS = {
    "audit_rule_doc": "元规则文档检查",
    "sync_rule_stats": "元规则数据同步",
    "propose_rule_changes": "元规则分诊起草",
    "apply_rule_proposal": "合入元规则提案",
}
# 可取消的元规则脚本：结果只在最后一次性落盘，中途终止不留半成品。写母本的
# 脚本（合入 / 应用差异）不在此列——终止在写入途中会留下半写入状态
CANCELLABLE_SCRIPTS = frozenset({"propose_rule_changes"})

OUTCOME_MARKS = {"success": " ✔", "notice": " ⚠", "failure": " ✘", "cancelled": " ⊘"}
OUTCOME_WORDS = {"success": "成功", "notice": "完成，需留意", "failure": "失败",
                 "cancelled": "已取消"}
# AI 预判脚本的退出码：「无待判定」不用 1——那是脚本崩溃的默认退出码
PREJUDGE_EXIT_NOTHING_PENDING = 2
PREJUDGE_EXIT_LLM_UNAVAILABLE = 3


def friendly_label(module: str, args: list[str]) -> str:
    """路①命令 → 友好名（与操作栏/左栏 ↻ 的动作名对齐）。"""
    if module.endswith("indexer"):
        return "重建向量索引"
    if module.endswith("prejudge_validity"):
        return "AI 预判有效性"
    if "--build-index" in args:
        return "重建语料+索引"
    if "--only" in args:
        return f"重建{args[args.index('--only') + 1]}"
    if "--force" in args:
        return "重建全部语料"
    return "语料维护"


def rule_doc_script_label(text: str) -> str:
    """路②快照正文首行（"$ python -m src.scripts.<脚本> …"，模块形态、没有 .py）→ 友好名。"""
    match = re.search(r"src\.scripts\.(\w+)", text.splitlines()[0] if text else "")
    if match:
        return RULE_DOC_SCRIPT_LABELS.get(match.group(1), "元规则脚本")
    return "元规则脚本"


def script_label(module: str) -> str:
    """元规则脚本模块名 → 友好名（启动时即知，日志头部与胶囊不必等首行输出）。"""
    return RULE_DOC_SCRIPT_LABELS.get(module.rsplit(".", 1)[-1], "元规则脚本")


def format_elapsed(seconds: float) -> str:
    """「12 秒」「1 分 05 秒」。"""
    minutes, secs = divmod(int(seconds), 60)
    return f"{minutes} 分 {secs:02d} 秒" if minutes else f"{secs} 秒"


def clock_text(seconds: float) -> str:
    """状态栏胶囊用的紧凑计时「2:05」。"""
    return "%d:%02d" % divmod(int(seconds), 60)


class TaskProgress:
    """从脚本输出里认进度行；kind 决定认哪一种（corpus / index / triage）。"""

    _PLAN = re.compile(r"计划执行 (\d+) 个任务")
    _RUN = re.compile(r"^\[执行\] (.+?)  <-  ")
    _INDEX = "[索引] 语料已更新"
    _PASS = "  ✅ 生成与校验通过"
    _FAILS = ("  ❌ 执行失败：", "  ⚠️ 块数校验未通过")
    _STEP = re.compile(r"^\[(\d+)/(\d+)\] (.+?) → .+?（[\d.]+s）$")  # 分诊：[i/total] 变更 → 判定（耗时）
    _STAGE = re.compile(r"^\[(\d)/4\] ([^\s：…]+)")              # 索引器：[n/4] 阶段

    def __init__(self, kind: str) -> None:
        self._kind = kind
        self.text = ""
        self._total = 0
        self._done = 0
        self._tail = ""  # 跨输出块的不完整行
        self._indexing = False  # 语料任务：已进入随后的索引重建
        self._current = ""  # 语料任务：正在执行的任务名
        self._passed: list[str] = []  # 已通过生成与校验的任务名
        self._failed: list[str] = []  # 执行失败或块数校验未通过的任务名

    def feed(self, chunk: str) -> str | None:
        """喂一段输出；本段含进度行时返回最新进度，否则 None。"""
        lines = (self._tail + chunk).split("\n")
        self._tail = lines.pop()
        found = None
        for raw in lines:
            line = raw.rstrip()
            if self._kind == "corpus":
                found = self._feed_corpus(line) or found
            elif self._kind == "index":
                if match := self._STAGE.match(line):
                    found = f"{match.group(1)}/4 {match.group(2)}"
            elif match := self._STEP.match(line):
                found = f"{match.group(1)}/{match.group(2)} {match.group(3)}"
        if found:
            self.text = found
        return found

    def _feed_corpus(self, line: str) -> str | None:
        if match := self._PLAN.search(line):
            self._total = int(match.group(1))
            return None
        if match := self._RUN.match(line):
            self._done += 1
            self._current = match.group(1)
            prefix = f"{self._done}/{self._total} " if self._total else ""
            return prefix + self._current
        # 判定行（调度脚本自己打印，子进程输出带「|」前缀不会撞上）：不计进度，只记账
        if self._current and line.startswith(self._FAILS):
            self._failed.append(self._current)
        elif self._current and line.startswith(self._PASS):
            self._passed.append(self._current)
        if self._INDEX in line:
            self._indexing = True
            return "重建向量索引"
        if self._indexing and (match := self._STAGE.match(line)):
            return f"重建向量索引 {match.group(1)}/4 {match.group(2)}"
        return None

    @property
    def indexing(self) -> bool:
        """已开始重建向量索引（「重建语料+索引」在语料全部完成之后才进入）。"""
        return self._kind == "index" or self._indexing

    @property
    def writing_index(self) -> bool:
        """已进入索引写入阶段：此阶段中断会留下不完整索引。"""
        return self.text.startswith("4/4" if self._kind == "index" else "重建向量索引 4/4")

    def count_text(self) -> str:
        """语料任务的完成情况；没有计划行（非语料任务）时为空串。"""
        if self._kind != "corpus" or not self._total:
            return ""
        rest = self._total - self._done
        return f"完成 {self._done} 项，剩余 {rest} 项待重建" if rest else f"完成 {self._done} 项"

    def failure_text(self) -> str:
        """语料任务失败的点名：完成、失败（列出名字）、未执行各几项；没有计划行时为空串。"""
        if self._kind != "corpus" or not self._total:
            return ""
        # 调度脚本自身中途崩溃时，正在跑的那项没有判定行：记为没完成
        failed = self._failed + ([self._current]
                                 if self._done > len(self._passed) + len(self._failed) else [])
        text = f"完成 {len(self._passed)} 项，失败 {len(failed)} 项"
        if failed:
            text += f"（{'、'.join(failed)}）"
        rest = self._total - self._done
        return text + (f"，其余 {rest} 项未执行" if rest > 0 else "")


class MaintenanceTaskState(QObject):
    """一次长任务的进行中状态（面板持有一个实例，两路执行共用）。"""

    tick = Signal(str)                # 每秒：日志头部元信息文案
    state_changed = Signal(str, str)  # (running/failed/idle, 状态栏胶囊文案)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._timer = QTimer(self)
        self._timer.setInterval(TICK_MS)
        self._timer.timeout.connect(self._on_tick)
        self.label = ""
        self.module = ""
        self.cancellable = False
        self.cancel_requested = False
        self._args: list[str] = []
        self._kind = ""
        self._started = 0.0
        self._ticks = 0
        self._progress = TaskProgress("")

    def begin(self, label: str, module: str, args: list[str], *, kind: str,
              cancellable: bool = False) -> None:
        self.label, self.module, self._args, self._kind = label, module, list(args), kind
        self.cancellable = cancellable
        self.cancel_requested = False
        self._started = time.monotonic()
        self._ticks = 0
        self._progress = TaskProgress(kind)
        self._timer.start()
        if kind in CHIP_KINDS:
            self.state_changed.emit("running", self._chip_text())
        else:
            # 上一次失败的红色胶囊保留到「下一次任务开始」：秒级任务一开始就收起
            self.state_changed.emit("idle", "")

    def note_output(self, text: str) -> None:
        if self._progress.feed(text):
            self.tick.emit(self.header_text())

    def request_cancel(self) -> None:
        self.cancel_requested = True

    @property
    def kind(self) -> str:
        """本次任务的通道类型（corpus / index / triage / rule_doc / prejudge）。"""
        return self._kind

    @property
    def rebuilds_index(self) -> bool:
        """本次任务会重建向量索引（启动前检索让路、收尾恢复；取消文案也按它分支）。"""
        return is_index_rebuild(self.module, self._args)

    def elapsed(self) -> float:
        return time.monotonic() - self._started if self._started else 0.0

    def header_text(self) -> str:
        """日志头部元信息：任务名 · 进度 · 已用时。"""
        parts = [self.label]
        if self._progress.text:
            parts.append(self._progress.text)
        parts.append(f"已用 {format_elapsed(self.elapsed())}")
        return " · ".join(parts)

    def writing_index(self) -> bool:
        """是否已进入索引写入阶段（此阶段中断会留下不完整索引）。"""
        return self._progress.writing_index

    def cancel_note(self) -> str:
        """取消后的状态说明（如实：完成了什么、什么没动、什么不完整）。"""
        if self._progress.writing_index:
            return "索引不完整，需要重新重建向量索引"
        count = self._progress.count_text()
        if self._kind == "prejudge":
            return "已完成武将的预判结果已保留，下次只补未判的"
        if self.rebuilds_index:
            # 取消时索引尚未改写（或根本没轮到）：旧索引原样可用
            return f"{count}；向量索引未改动" if count else "向量索引未改动"
        return count

    @property
    def conclusion_logged_elsewhere(self) -> bool:
        """元规则脚本自己已把结论行写进工作台日志（RuleDocPanel._on_finished），
        宿主收尾时不重复追加；语料构建与索引重建的结论行由宿主写。"""
        return self._kind in ("triage", "rule_doc")

    def cancel_warning(self) -> str:
        """取消确认文案：按任务与所处阶段说明后果。"""
        if self._kind == "prejudge":
            return ("将停止 AI 预判。已完成武将的预判结果会保留，下次只补未判的；"
                    "已产生的大模型调用费用无法收回。")
        if self._kind == "triage":
            return ("将停止分诊。已完成的判定不会保留，也不会生成提案，下次分诊从头开始；"
                    "已产生的大模型调用费用无法收回。")
        if self.rebuilds_index:
            if self.writing_index():
                return "索引正在写入，此时停止会留下不完整的索引，需要重新重建（约 2 到 3 分钟）。"
            if self._kind == "index":
                return "将停止重建，向量索引保持原样（仍是待同步，旧索引可照常使用）。"
            if self._progress.indexing:
                return "将停止重建。语料已重建完成；索引尚未改写，保持原样。"
            return "将停止重建。已完成的语料保留，未执行的保持待重建；向量索引未改动。"
        return f"将停止「{self.label}」。已完成的语料保留，未执行的保持待重建。"

    def outcome_for(self, code: int) -> tuple[str, str]:
        """自然结束的 (结局, 提醒文案)。已成功收尾的任务不因取消点击晚到而记成取消；
        语料已更新、只是向量索引没建成的按提醒不按失败（语料本身是好的）。"""
        if code == 0:
            return "success", ""
        if self.cancel_requested:
            return "cancelled", ""
        if self.module.endswith("maintain_rag") and code == 2:
            return "notice", "语料已更新，但向量索引重建失败，可在左栏「向量索引」单独重建"
        if self._kind == "prejudge" and code == PREJUDGE_EXIT_LLM_UNAVAILABLE:
            # 通道不可用按提醒不按失败：什么都没改，配好 API 再跑一次就行
            return "notice", "大模型通道不可用，预判未执行"
        if self._kind == "prejudge" and code == PREJUDGE_EXIT_NOTHING_PENDING:
            return "success", "没有待判定的武将，无需预判"
        return "failure", ""

    def conclusion_text(self, code: int, outcome: str, note: str = "") -> str:
        """写进日志末尾的结论行（退出码留在执行记录日志里，不面向用户）。"""
        if outcome == "cancelled":
            note = self.cancel_note()
            return "⊘ 已取消" + (f"：{note}" if note else "")
        if outcome == "notice":
            return "⚠ " + (note or "执行完成，需留意")
        if code == FAILED_TO_START_EXIT_CODE:
            return "✘ 任务启动失败，请查看日志"
        if self.module.endswith("indexer"):
            return "✔ 索引重建完成" if code == 0 else "✘ 索引重建失败，详见上方输出"
        if self.module.endswith("maintain_rag") and code:
            return "✘ 有语料任务失败：" + (self._progress.failure_text() or "详见上方输出")
        # 按结局而不按退出码：「无待判定」的预判以退出码 2 收尾，结局仍是成功
        return ("✔ " + (note or "执行完成")) if outcome == "success" else "✘ 执行失败，详见上方输出"

    def result_text(self, outcome: str) -> str:
        """日志头部与主窗口提示共用的收尾文案：任务名 · 结局 · 完成情况 · 耗时。"""
        parts = [self.label, OUTCOME_WORDS[outcome]]
        if outcome == "cancelled":
            parts.append(self.cancel_note())
        elif outcome == "success":
            parts.append(self._progress.count_text())
        parts.append(format_elapsed(self.elapsed()))
        return " · ".join(part for part in parts if part)

    def finish(self, outcome: str) -> None:
        """停表并更新胶囊：失败保留红色直到下次任务或用户点击，其余即时消失。"""
        self._timer.stop()
        self._started = 0.0
        if outcome == "failure":
            self.state_changed.emit("failed", f"知识库：{self.label}失败")
        else:
            self.state_changed.emit("idle", "")

    def _chip_text(self) -> str:
        return f"知识库：{self.label} · {clock_text(self.elapsed())}"

    def _on_tick(self) -> None:
        self._ticks += 1
        self.tick.emit(self.header_text())
        if self._ticks % CHIP_REFRESH_TICKS == 0 and self._kind in CHIP_KINDS:
            self.state_changed.emit("running", self._chip_text())
