# -*- coding: utf-8 -*-
"""知识库维护工作台（主导航第 4 页）。

布局重排后由 MaintenanceWorkspace 承载结构：左栏 11 项（5 个可编辑维护对象 +
5 个只读语料 + 1 个向量索引，状态点对齐语料任务/索引状态）+ 右侧数据源工作区
（复用现有 5 个面板）+ 底部折叠执行日志。本面板只保留业务逻辑：语料与索引
状态计算、本周待办条（六个工作台的待办按处理次序串成一条）、本地一键执行
scripts/maintain_rag.py / src.rag.indexer（ScriptRunner，实时输出日志；面板只显示
当前执行，历史留内存快照经下拉弹窗回看）、长任务的进度/取消/结局反馈（进行中状态在
maintenance_task_state）、只读语料元信息查看（corpus_meta_viewer）、索引精化与
有效性判定两个页内工作区的入口（承载在 maintenance_workbench_host）。
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QApplication,
    QFrame,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
    QWidget,
)
from src.business.execution.script_runner import FAILED_TO_START_EXIT_CODE, ScriptRunner
from src.business.maintenance.maintenance_repositories import MaintenanceRepositories
from src.business.rag.audit_service import AuditIssue, audit_summary
from src.business.rag.corpus_freshness import (  # noqa: F401 — re-export，模块级名字保持兼容
    INDEX_DIR,
    INDEX_TASK_NAME,
    index_state,
    task_states,
)
from src.business.rag.corpus_validity_service import KIND_COMBO, KIND_GUIDE
from src.business.rag.hero_brief import load_hero_briefs
from src.business.rag.refinement_service import list_pending
from src.business.rag.retriever_lifecycle import resume_retrieval_after_rebuild, suspend_retrieval_for_rebuild
from src.config.env import PROJECT_ROOT
from src.config.profiles import has_available_api_profile
from src.ui.maintenance.card_points_panel import CardPointsPanel
from src.ui.maintenance.corpus_meta_viewer import (
    show_corpus_meta,
    show_index_meta,
    show_timeline_help,
)
from src.ui.maintenance.equip_attrs_panel import EquipAttrsPanel
from src.ui.maintenance.hero_classification_panel import HeroClassificationPanel
from src.ui.maintenance.maintenance_task_state import (
    OUTCOME_MARKS,
    OUTCOME_WORDS,
    MaintenanceTaskState,
    friendly_label,
    rule_doc_script_label,
)
from src.ui.maintenance.maintenance_todo_badges import (
    STEP_INDEX,
    STEP_REBUILD,
    STEP_REFINE,
    STEP_RULE_DOC,
    TodoStep,
    nav_badges,
    refine_button_text,
    refinement_counts,
    status_summary,
    unassigned_issues,
    weekly_steps,
)
from src.ui.maintenance.maintenance_workbench_host import MaintenanceWorkbenchHost
from src.ui.maintenance.maintenance_workspace import MaintenanceWorkspace
from src.ui.maintenance.readonly_viewer_dialog import ReadonlyViewerDialog
from src.ui.maintenance.rule_doc.script_feedback import (
    OPEN_API_CONFIG,
    REBUILD_RULE_CORPUS,
    SYNC_INDEX,
    VIEW_LOG,
)
from src.ui.maintenance.rule_doc_panel import RuleDocPanel
from src.ui.maintenance.script_result_bar import ScriptResultBar
from src.ui.maintenance.special_cards_panel import SpecialCardsPanel
from src.ui.maintenance.weekly_todo_banner import WeeklyTodoBanner
from src.ui.shared.style import (
    ROLE_PRIMARY,
    ROLE_SECONDARY,
    TONE_DANGER,
    TONE_INFO,
    TONE_SUCCESS,
    TONE_WARNING,
    set_ui_role,
)
from src.ui.shared.widgets import PageActionBar, show_toast

# 语料任务/索引新鲜度判定（TASK_DEFS、task_states、INDEX_*、index_state、块数缓存）
# 已下沉 src/business/rag/corpus_freshness.py（P0-2：采集完成提醒/芯片菜单/生成
# 预检多方共用的单一事实源），顶部 import 兼容 re-export 保持模块级名字不变。

# AI 预判没跑成（没有可用的大模型档案，或通道不可用）时的页面级结果条：不启动 / 不重试，给出配置入口
_PREJUDGE_BLOCKED = (TONE_WARNING, "预判未执行", "没有可用的大模型 API 档案，或通道不可用。", ("打开 API 配置", OPEN_API_CONFIG))

# 左栏上组「维护对象」：(key/显示名, 语料任务名)；key 与 AuditIssue.target_tab
# 去掉「维护」后缀同名（如「武将分类维护」→「武将分类」），audit_service 无需改动
EDITABLE_SOURCE_ITEMS: list[tuple[str, str]] = [
    ("武将分类", "武将分类语料"),
    ("专属牌", "特殊机制语料"),
    ("卡牌点数", "点数花色语料"),
    ("装备属性", "装备属性语料"),
    ("元规则母本", "元规则/术语/FAQ"),
]

# 左栏下组「只读语料」：(key/显示名, 语料任务名)；数据源不在本模块内，仅状态与重建
READONLY_CORPUS_ITEMS: list[tuple[str, str]] = [
    ("武将语料", "武将语料"),
    ("卡牌语料", "卡牌语料"),
    ("加强削弱", "加强削弱语料"),
    ("组合语料", "组合语料"),
    ("武将攻略", "武将攻略语料"),
]
READONLY_TASK_BY_KEY = dict(READONLY_CORPUS_ITEMS)
# 进有效性判定页（兼顾浏览）的只读语料：左栏项 key（= 审计条目 target_tab）→ 判定页初始语料类型
VALIDITY_KIND_BY_KEY = {"武将攻略": KIND_GUIDE, "组合语料": KIND_COMBO}

PYTHON = sys.executable

# 执行历史内存快照上限（条数丢最旧 / 单次正文字符截断防长会话膨胀）
_MAX_LOG_RUNS = 10
_MAX_RUN_TEXT_CHARS = 100_000
# 主窗口关闭、确认中止任务后等进程树退出的上限（与抓取服务的退出等待同一口径）：不等的话
# QProcess 随窗口析构时才被杀——只杀主进程不杀孙进程，退出处还报「仍在运行」；等太久又关不掉
_CLOSE_WAIT_SECONDS = 3.0


class RagMaintenancePanel(QWidget):
    """知识库维护工作台。"""

    # 预留信号：维护对象保存后发射。当前全仓无消费方——维护页 5 个数据文件
    # 在 UI 展示层零消费，状态视图已由 _on_child_changed 的 refresh() 兜底。
    # 未来消费者方向：状态栏「语料待重建」类跨页联动，接线时在组合根
    # （main_window）桥接，先例见 synergies_changed（main_window.py 顶部连接区）。
    data_changed = Signal()
    # 待办条「去更新武将数据」：更新入口（公告更新对话框）在主窗口，经组合根（main_window）桥接
    hero_update_requested = Signal()
    # 长任务状态 (running/failed/idle, 胶囊文案)：状态栏胶囊在主窗口，经组合根桥接
    task_state_changed = Signal(str, str)

    def __init__(self, root: Path = PROJECT_ROOT, hero_names: set[str] | None = None,
                 *, repositories: MaintenanceRepositories, parent=None):
        super().__init__(parent)
        self._root = root
        self._repositories = repositories
        self._runner = ScriptRunner(self)
        self._runner.output.connect(self._append_log)
        self._runner.finished.connect(self._on_finished)
        self._hero_names, self._hero_positions, self._hero_skills = self._load_heroes(self._root, hero_names)
        # 合并后的名单回填 classification 仓储（原直接以 self._hero_names 构造仓储的语义）
        self._repositories.classification.update_hero_names(self._hero_names)
        # 执行历史内存快照（会话内）：底部日志面板只显示当前执行，历史经下拉弹窗回看
        self._log_runs: list[dict] = []
        self._active_run: dict | None = None
        # 长任务进行中状态（计时/进度/取消意图），两路执行共用
        self._task = MaintenanceTaskState(self)
        self._task.state_changed.connect(self.task_state_changed.emit)
        self._setup_ui()
        self._task.tick.connect(self._workspace.set_log_meta)
        self.refresh()

    @staticmethod
    def _load_heroes(root: Path, fallback: set[str] | None) -> tuple[set[str], dict[str, str], dict[str, str]]:
        """武将概要视图经业务层读取（技能文本格式归位 hero_brief，#A4）。"""
        return load_hero_briefs(root, fallback)

    def _setup_ui(self) -> None:
        self.setObjectName("ragMaintenancePanel")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        self._action_bar = PageActionBar("正在检查……", self)
        self._status_label = self._action_bar.status_label
        # 查看类操作
        self._refresh_button = QPushButton("刷新状态")
        self._refresh_button.clicked.connect(self.refresh)
        self._action_bar.add_action(self._refresh_button, ROLE_SECONDARY)
        self._refine_button = QPushButton("索引精化")
        self._refine_button.clicked.connect(self._open_refinement)
        self._action_bar.add_action(self._refine_button, ROLE_SECONDARY)
        # 检索诊断：只读工具，定位语料/索引变动前后的召回差异（G5）
        self._diagnose_button = QPushButton("检索诊断")
        self._diagnose_button.clicked.connect(self._open_diagnostic)
        self._action_bar.add_action(self._diagnose_button, ROLE_SECONDARY)
        # 放大 / 还原页内工作区（索引精化、有效性判定）：仅工作区显示时出现（见 _sync_workbench_button）
        self._zoom_button = QPushButton("放大工作区")
        self._action_bar.add_action(self._zoom_button, ROLE_SECONDARY)
        self._zoom_button.hide()
        # 分隔线：查看类 | 执行类
        _divider = QFrame()
        _divider.setObjectName("actionBarDivider")
        _divider.setFrameShape(QFrame.Shape.VLine)
        _divider.setFixedHeight(18)
        self._action_bar.actions_layout.addWidget(_divider)
        # 执行类操作（单项重建入口收敛到左栏 ↻，此处保留全部粒度两种）
        self._corpus_button = QPushButton("重建全部语料")
        self._corpus_button.clicked.connect(lambda: self._run(["--force"]))
        self._action_bar.add_action(self._corpus_button, ROLE_SECONDARY)
        self._index_button = QPushButton("重建语料+索引")
        self._index_button.clicked.connect(lambda: self._run(["--force", "--build-index"]))
        self._action_bar.add_action(self._index_button, ROLE_PRIMARY)
        layout.addWidget(self._action_bar)

        # 页面级结果条（操作栏下方、本周待办条上方）：语料重建 / 合入成功后若向量索引落后，留一条「立即同步」
        self._result_bar = ScriptResultBar(self)
        self._result_bar.action_requested.connect(self._on_result_action)
        layout.addWidget(self._result_bar)

        # 本周待办条：六个工作台的待办按处理次序串成一条，有未完成步骤才出现
        # （默认收成「下一步」一行，可展开逐步明细；展开态留在控件内，刷新不折叠）
        self._audit_issues: list[AuditIssue] = []  # 最近一次清单（精化页复核命中取此处）
        self._weekly_banner = WeeklyTodoBanner(self)
        self._weekly_banner.step_requested.connect(self._on_todo_step)
        self._weekly_banner.issue_requested.connect(self._jump_to_issue)
        layout.addWidget(self._weekly_banner)

        # 工作台外壳：左栏导航 + 右侧面板（实例复用）+ 底部折叠日志
        self._workspace = MaintenanceWorkspace(self)
        self._log = self._workspace.log
        self._setup_sources()
        self._workspace.rebuild_requested.connect(self._on_rebuild_requested)
        self._workspace.meta_requested.connect(self._show_corpus_meta)
        self._workspace.history_selected.connect(self._show_log_run)
        self._workspace.cancel_requested.connect(self._cancel_run)
        layout.addWidget(self._workspace, 1)
        # 页内工作区：索引精化 / 有效性判定承载在右侧工作区（放不下时以独立窗口打开）
        self._workbench = MaintenanceWorkbenchHost(self._root, self._workspace, self)
        self._workbench.corpus_changed.connect(self._on_corpus_changed)
        self._workbench.page_changed.connect(self._sync_workbench_button)
        self._workbench.prejudge_requested.connect(self._run_prejudge)
        self._zoom_button.clicked.connect(self._workbench.toggle_zoom)

    def _setup_sources(self) -> None:
        """创建 5 个现有面板实例并装配左栏两组导航项。"""
        # 注入语料构建互斥检查：两路脚本共享底部日志与执行历史快照（单
        # _active_run），并发会让快照归属错乱，入口处双向拦截
        self._rule_doc = RuleDocPanel(
            self._root, external_busy_check=lambda: self._runner.is_running())
        self._rule_doc.data_changed.connect(self._on_child_changed)
        # 元规则脚本输出汇入工作台底部日志（模块单一日志出口）
        self._rule_doc.script_started.connect(self._on_rule_doc_script_started)
        self._rule_doc.script_output.connect(self._on_rule_doc_output)
        self._rule_doc.script_finished.connect(self._on_rule_doc_script_finished)
        self._rule_doc.host_action_requested.connect(self._on_rule_doc_host_action)
        self._special_cards = SpecialCardsPanel(
            self._repositories.special_cards, self._hero_names,
            root=self._root)
        self._special_cards.data_changed.connect(self._on_child_changed)
        self._card_points = CardPointsPanel(
            self._repositories.card_points, self._root)
        self._card_points.data_changed.connect(self._on_child_changed)
        self._equip_attrs = EquipAttrsPanel(
            self._repositories.equip_attrs)
        self._equip_attrs.data_changed.connect(self._on_child_changed)
        self._classification = HeroClassificationPanel(
            self._repositories.classification,
            self._hero_positions, self._hero_skills, root=self._root)
        self._classification.data_changed.connect(self._on_child_changed)

        panels = {
            "武将分类": self._classification,
            "专属牌": self._special_cards,
            "卡牌点数": self._card_points,
            "装备属性": self._equip_attrs,
            "元规则母本": self._rule_doc,
        }
        self._workspace.add_group("维护对象", len(EDITABLE_SOURCE_ITEMS))
        for key, task_name in EDITABLE_SOURCE_ITEMS:
            self._workspace.add_source(key, task_name, panels[key])
        # 面板内「重建语料」：保存后的提示指向它（「点「重建语料」后生效」）。插在操作行
        # 最左，右侧已有按钮不挪位；只在对应语料待重建时出现（显隐见 refresh）
        self._rebuild_buttons: dict[str, QPushButton] = {}
        for key, task_name in EDITABLE_SOURCE_ITEMS:
            button = QPushButton("重建语料")
            set_ui_role(button, ROLE_SECONDARY)
            button.setToolTip(f"源数据有改动，{task_name} 待重建；重建后语料才跟上（向量索引需另行同步）")
            button.clicked.connect(lambda _=False, task=task_name: self._on_rebuild_requested(task))
            button.setVisible(False)
            panels[key]._action_bar.actions_layout.insertWidget(0, button)
            self._rebuild_buttons[key] = button
        self._workspace.add_group("语料与索引", len(READONLY_CORPUS_ITEMS) + 1)
        for key, task_name in READONLY_CORPUS_ITEMS:
            self._workspace.add_source(key, task_name)
        # 向量索引非语料任务：只读行 + 待同步时 ↻ 走 indexer（见 _on_rebuild_requested）
        self._workspace.add_source(INDEX_TASK_NAME, INDEX_TASK_NAME)

    def _on_rebuild_requested(self, task: str) -> None:
        """左栏 ↻ 分派：语料任务走 maintain_rag --only，向量索引走 indexer。"""
        if task == INDEX_TASK_NAME:
            self._run_index()
        else:
            self._run(["--force", "--only", task])

    def _on_child_changed(self) -> None:
        """维护对象保存后：刷新语料状态（左栏状态点即时变化）并转发 data_changed。"""
        self.refresh()
        self.data_changed.emit()

    def _on_rule_doc_script_started(self) -> None:
        # 元规则脚本与语料构建互斥（共享日志出口与快照），启动即锁页面执行入口
        label, module, cancellable = self._rule_doc.running_task()
        self._task.begin(label, module, [], kind="triage" if module.endswith(
            "propose_rule_changes") else "rule_doc", cancellable=cancellable)
        self._set_busy(True)
        self._workspace.expand_log()
        self._workspace.set_log_meta(self._task.header_text())
        self._log.clear()  # 与语料路径一致：日志只显示当前执行，上一次的输出与结论行经历史下拉回看
        # 历史条目先用占位名，封口时从快照正文首行解析（见 _finish_log_run）
        self._begin_log_run("元规则脚本")

    def _on_rule_doc_output(self, data: bytes) -> None:
        text = bytes(data).decode("utf-8", errors="replace")
        self._task.note_output(text)
        self._workspace.on_log_output(text)
        self._workspace.log.appendPlainText(text.rstrip("\n"))
        self._append_log_run_text(text)

    def _on_rule_doc_script_finished(self, code: int) -> None:
        rule_doc = self._rule_doc
        # 合入会顺带重建元规则语料；分诊/检查/同步文档不触碰语料，不触发索引同步提示
        self._finish_task(code, rule_doc._last_outcome, rule_doc._last_note,
                          corpus_changed=rule_doc._last_command.startswith("apply_rule_proposal"))

    def reload_data(self) -> None:
        """重新加载语料状态与四个子维护面板。"""
        self._rule_doc.reload_data()  # 先于 refresh：左栏「元规则母本」角标取提案待处理数
        self.refresh()
        self._special_cards.reload_data()
        self._classification.reload_data()
        self._card_points.reload_data()
        self._equip_attrs.reload_data()

    def refresh(self) -> None:
        rows = task_states(self._root)
        pending = list_pending(self._root / "data" / "rag_corpus")
        self._task_rows = {row["name"]: row for row in rows}
        # 向量索引状态并入左栏（set_task_states 按任务名匹配，同 dict 机制）
        self._task_rows[INDEX_TASK_NAME] = index_state(self._root)
        self._workspace.set_task_states(self._task_rows)
        if not self._result_bar.isHidden() and self._result_bar.action_key == SYNC_INDEX:
            # 索引同步类的结果条：显示期间索引状态变了（如已另行同步）就随之收起；
            # 「预判未执行」的「打开 API 配置」入口不归索引状态管，留到用户处理
            self._result_bar.show_result(self._sync_result())
        for key, task_name in EDITABLE_SOURCE_ITEMS:
            self._rebuild_buttons[key].setVisible(self._task_rows[task_name]["status"] == "待重建")
        issues = audit_summary(self._root, pending)
        # 待办数字一次算清（maintenance_todo_badges）：左栏角标、精化按钮、操作栏摘要、
        # 本周待办条六步同源，不在各处各数一遍
        self._refine_button.setText(refine_button_text(*refinement_counts(issues, len(pending))))
        self._workspace.set_badges(nav_badges(issues, self._rule_doc._proposal_tab.pending_count))
        self._action_bar.set_status(*status_summary(rows, issues, self._task_rows[INDEX_TASK_NAME]))
        self._refresh_todo_banner(issues)

    # ---------------------------------------------------------------
    # 本周待办条（默认收成「下一步」一行；展开后逐步 + 逐条动作，错误在前）
    # ---------------------------------------------------------------
    # 时效类条目 → 索引精化「待复核」范围的起始定位级别（命中的 level）
    _STALE_REVIEW_LEVELS = {
        "curated_stale": "skill",
        "curated_stale_possible": "hero",
        "card_curated_stale": "card",
    }

    def _refresh_todo_banner(self, issues: list[AuditIssue]) -> None:
        """按六步现状重排待办条；步骤与数字的换算在 maintenance_todo_badges.weekly_steps。"""
        self._audit_issues = issues
        rows = [row for name, row in self._task_rows.items() if name != INDEX_TASK_NAME]
        self._weekly_banner.render(
            weekly_steps(issues, rows, self._rule_doc._proposal_tab.pending_count,
                         self._task_rows[INDEX_TASK_NAME]),
            unassigned_issues(issues))

    def _on_todo_step(self, step: TodoStep) -> None:
        """某一步的「下一步」动作。重建语料 / 索引精化 / 元规则母本 / 同步索引是页面级
        动作；数据源维护与有效性判定跳到该步第一条条目（落点与定位见 _jump_to_issue）。"""
        if step.order == STEP_REBUILD:
            self._run(["--force"])
        elif step.order == STEP_INDEX:
            self._run_index()
        elif step.order == STEP_REFINE:
            self._open_refinement()
        elif step.order == STEP_RULE_DOC:
            # 与点左栏「元规则母本」到同一个面板：只切页内页签的话，右侧正显示别的对象时看不到变化
            self._workspace.select_source("元规则母本")
            self._rule_doc.focus_proposal()
        else:
            self._jump_to_issue(step.issues[0])

    def _jump_to_issue(self, issue: AuditIssue) -> None:
        """按审计条目跳转到左栏对应维护对象并定位目标数据。

        AuditIssue.target_tab 仍是页签名（如「武将分类维护」），去掉「维护」
        后缀即左栏项 key；audit_service 侧无需改动。
        """
        review_level = self._STALE_REVIEW_LEVELS.get(issue.kind, "")
        if review_level or issue.kind == "pending_refinement":
            # 时效类条目同入索引精化「待复核」范围并定位到该类第一条；待精化条目普通打开
            self._open_refinement(review_level)
            return
        validity_kind = VALIDITY_KIND_BY_KEY.get(issue.target_tab)
        if validity_kind and issue.kind == f"{validity_kind}_validity_pending":
            self._open_validity(validity_kind)  # 待办条「去判定」：按条目语料类型进入判定工作区
            return
        # 以下三类没有落点页签，动作即处置
        if issue.kind == "hero_corpus_stale":
            self._run(["--force", "--only", READONLY_TASK_BY_KEY["武将语料"]])
            return
        if issue.kind == "heroes_unsynced":
            self.hero_update_requested.emit()
            return
        if issue.kind == "timeline_missing":
            show_timeline_help(self)
            return
        if not issue.target_tab:
            return
        key = issue.target_tab.removesuffix("维护")
        if self._workspace.has_source(key):
            self._workspace.select_source(key)
        kind = issue.kind
        if kind == "rule_doc_triage_backlog":
            # 分诊欠账直达提案工作台（待办条「去分诊」）
            self._rule_doc.focus_proposal()
        elif kind == "unclassified_hero":
            self._classification.focus_unclassified()
        elif kind in ("unknown_hero", "missing_settlement") and issue.target:
            self._special_cards.focus_item(*issue.target)

    def _show_corpus_meta(self, key: str) -> None:
        """只读语料项点击：弹出该语料的元信息与内容查看器（不切右侧）。"""
        if key == INDEX_TASK_NAME:
            show_index_meta(self._root, self._task_rows.get(INDEX_TASK_NAME), self)
            return
        if key in VALIDITY_KIND_BY_KEY:
            # 攻略/配队语料进有效性判定页（兼顾浏览），不再弹只读内容查看器
            self._open_validity(VALIDITY_KIND_BY_KEY[key])
            return
        row = self._task_rows.get(READONLY_TASK_BY_KEY.get(key, ""))
        if row is not None:
            show_corpus_meta(self._root, row, key, self)

    def _open_refinement(self, review_level: str = "") -> None:
        """进入索引精化（页内工作区）；review_level（skill/hero/card）非空时进「待复核」范围并定位到该类首条。

        复核清单取最近一次审计的三类时效命中（与待办条目同源：条目的 target 即命中本身），
        不在打开时重算；承载、实例复用与快照过期重建见 MaintenanceWorkbenchHost。
        """
        hits = [hit for issue in self._audit_issues if issue.kind in self._STALE_REVIEW_LEVELS
                for hit in (issue.target or [])]
        self._workbench.open_refinement(hits, review_level)

    def _open_validity(self, kind: str) -> None:
        """进入语料有效性判定（页内工作区）：左栏「武将攻略」「组合语料」与待办条「去判定」共用入口。"""
        self._workbench.open_validity(kind)

    def _on_corpus_changed(self, source: str) -> None:
        """页内工作区写盘后（MaintenanceWorkbenchHost 监听语料目录）：刷新状态；向量索引落后就
        留一条「立即同步」，取代原来关闭弹窗时的一次性询问。source 为空串表示外部改动，只刷新。"""
        self.refresh()
        leads = {"索引精化": "本次索引精化写入了语料", "有效性判定": "本次有效性判定改变了语料的注入状态"}
        if source and (result := self._sync_result(leads[source])):
            self._result_bar.show_result(result)

    def _sync_workbench_button(self) -> None:
        """「放大工作区 / 还原工作区」：仅能以页内形态显示的工作台（有效性判定）显示时出现；
        索引精化只开独立窗口，没有放大 / 还原可言。"""
        shown, zoomed = self._workbench.state()
        self._zoom_button.setVisible(bool(shown) and self._workbench.can_embed())
        self._zoom_button.setText("还原工作区" if zoomed else "放大工作区")

    def _open_diagnostic(self) -> None:
        from src.ui.maintenance.retrieval_diagnostic_dialog import (
            RetrievalDiagnosticDialog,
        )

        dialog = RetrievalDiagnosticDialog(self)
        dialog.exec()

    # ---------------------------------------------------------------
    # 本地执行（ScriptRunner 封装 QProcess）
    # ---------------------------------------------------------------
    def _run(self, args: list[str]) -> None:
        self._run_module("src.scripts.maintain_rag", args)

    def _run_index(self) -> None:
        """全量重建向量索引（分钟级，含编码器加载与全量重嵌入）。"""
        self._run_module("src.rag.indexer", [])

    def _run_module(self, module: str, extra_args: list[str]) -> None:
        if self._runner.is_running() or self._rule_doc.is_script_running():
            QMessageBox.information(self, "正在执行", "已有维护任务运行中，请等待完成。")
            return
        # 重建会改写精化页读着的语料：有未保存修改 / 建议进行中时先拦下，由用户回页内处理
        # （AI 预判只写本地缓存、不动语料，不在此列）
        prejudging = module.endswith("prejudge_validity")
        if not prejudging and (reason := self._workbench.task_block_reason()):
            QMessageBox.information(self, "请先处理索引精化页", reason)
            return
        # 子进程加 -u：脚本阶段行是普通 print，走管道时按块缓冲，进度会成批迟到
        kind = "index" if module.endswith("indexer") else "prejudge" if prejudging else "corpus"
        self._task.begin(friendly_label(module, extra_args), module, extra_args,
                         kind=kind, cancellable=True)
        if self._task.rebuilds_index:
            # 重建会整目录删除索引：先松开本进程占着的索引连接（否则子进程删不掉），收尾恢复
            suspend_retrieval_for_rebuild()
        self._set_busy(True)
        self._workspace.expand_log()
        self._workspace.set_log_meta(self._task.header_text())
        self._begin_log_run(self._task.label)
        command_line = "$ python -m " + module + " " + " ".join(extra_args)
        self._active_run["text"] = command_line  # 快照首行即命令行（路②经输出转发自然带入）
        self._log.clear()
        self._log.appendPlainText(command_line)
        if self._runner.run(PYTHON, None, ['-u', '-m', module] + extra_args, self._root) is False:
            # 启动失败不再走 finished（避免与 run() 返回值抢语义），
            # 忙状态必须在此复位，否则整页按钮永久禁用
            self._finish_task(FAILED_TO_START_EXIT_CODE, "failure")

    def _append_log(self, data: bytes) -> None:
        text = bytes(data).decode("utf-8", errors="replace")
        self._task.note_output(text)
        self._workspace.on_log_output(text)
        self._log.appendPlainText(text.rstrip("\n"))
        self._append_log_run_text(text)

    def _on_finished(self, code: int) -> None:
        # AI 预判只写本地缓存、不动语料：收尾不必再看向量索引是否落后
        outcome, note = self._task.outcome_for(code)
        self._finish_task(code, outcome, note, corpus_changed=self._task.kind != "prejudge")

    def _finish_task(self, code: int, outcome: str, note: str = "",
                     corpus_changed: bool = True) -> None:
        """两路执行共用的收尾：结局写日志头/日志末行/执行历史，主窗口提示，更新胶囊。"""
        task = self._task
        self._set_busy(False)
        if task.rebuilds_index:
            resume_retrieval_after_rebuild()  # 无论成败都恢复：下次检索重新打开（成功后即新索引）
        self._workspace.set_log_meta(task.result_text(outcome))
        if not task.conclusion_logged_elsewhere:
            self._log.appendPlainText("\n" + task.conclusion_text(code, outcome, note))
        self._toast_task_result(outcome, note)
        elapsed = task.elapsed()
        task.finish(outcome)
        self._finish_log_run(code, elapsed, outcome)
        # 语料重建改写了页内工作区读着的语料：作废其快照，下次进入重建
        if task.module.endswith("maintain_rag") and code != FAILED_TO_START_EXIT_CODE:
            self._workbench.invalidate()
        self.refresh()
        if task.kind == "prejudge":
            # 判定页重读快照即带上预判结论；没跑成（通道不可用）时留一条打开 API 配置的入口
            self._workbench.refresh_validity()
            if outcome == "notice":
                self._result_bar.show_result(_PREJUDGE_BLOCKED)
            elif self._result_bar.action_key == OPEN_API_CONFIG:
                self._result_bar.show_result(None)  # 这次跑成了（或被取消）：撤下上一次没跑成留下的入口
            return
        # 语料有变更的收尾（含索引没建成的提醒）都看一眼向量索引，落后就留同步入口
        if outcome in ("success", "notice") and corpus_changed:
            self._result_bar.show_result(self._sync_result(f"{task.label}完成"))

    def _run_prejudge(self, kind: str) -> None:
        """判定页「AI 预判」：脚本走任务通道（进度、取消、执行历史）；没有可用的大模型档案时不启动。"""
        if not has_available_api_profile():
            self._result_bar.show_result(_PREJUDGE_BLOCKED)
            return
        self._run_module("src.scripts.prejudge_validity", ["--kind", kind])

    def _on_result_action(self, key: str) -> None:
        """页面级结果条的「下一步」：同步向量索引，或打开 API 配置（AI 预判没跑成时）。"""
        if key == OPEN_API_CONFIG:
            from src.ui.configuration.settings_dialog import SettingsDialog

            SettingsDialog(parent=self.window()).exec()
        else:
            self._run_index()

    def _sync_result(self, lead: str = "") -> tuple | None:
        """向量索引落后或未完成时的页面级结果条；索引最新返回 None（结果条随之隐藏）。
        lead 为结论前的起因（「重建全部语料完成」「本次索引精化写入了语料」）。"""
        status = self._task_rows[INDEX_TASK_NAME]["status"]
        if status not in ("待同步", "未构建", "未完成"):
            return None
        lead = f"{lead}；" if lead else ""
        tail = ("重建完成前向量检索不可用。" if status == "未完成"
                else "同步前向量检索仍是旧内容。")
        return (TONE_WARNING, f"向量索引{status}", lead + tail, ("立即同步", SYNC_INDEX))

    def _toast_task_result(self, outcome: str, note: str = "") -> None:
        """提示弹在主窗口：长任务期间用户多半已切到别的页面。"""
        task = self._task
        if outcome == "failure":
            show_toast(self.window(), f"{task.label}失败，详见「知识库维护」执行日志",
                       TONE_DANGER, duration=4000)
            return
        if outcome == "notice":
            text = f"{task.label}：{note or OUTCOME_WORDS['notice']}"
        elif outcome == "cancelled":
            # 取消要说清停在哪：完成了多少、索引动没动（与日志结论行同一句说明）
            stop = task.cancel_note()
            text = f"已取消：{task.label}" + (f"，{stop}" if stop else "")
        else:
            text = task.result_text(outcome)
        tone = {"notice": TONE_WARNING, "cancelled": TONE_INFO}.get(outcome, TONE_SUCCESS)
        show_toast(self.window(), text, tone)

    def _on_rule_doc_host_action(self, key: str) -> None:
        """元规则页签结果条的「下一步」落到本页能力：同步索引 / 重建元规则语料 / 看日志。"""
        if key == VIEW_LOG:
            self._workspace.expand_log()
        elif key == REBUILD_RULE_CORPUS:
            self._run(["--force", "--only", "元规则"])
        elif key == SYNC_INDEX:
            self._run_index()

    def _cancel_run(self) -> None:
        """日志头部「取消」：确认后终止进程树，收尾按「已取消」记（结局不看退出码）。"""
        answer = QMessageBox.question(
            self, "取消任务", self._task.cancel_warning(),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._abort_run()

    def _abort_run(self) -> None:
        """终止运行中的任务（进程树）；收尾按「已取消」记。"""
        self._task.request_cancel()
        if self._rule_doc.is_script_running():
            self._rule_doc.cancel_script()
        else:
            self._runner.cancel()

    def confirm_close(self) -> bool:
        """主窗口关闭前的确认；用户留在窗口返回 False，同意关闭则把在途的事收掉。

        不问就关，子进程会在退出时被直接杀掉、没有善后：可取消的任务说明后果，确认后
        与「取消」走同一条终止路径；不可取消的（写母本的合入 / 应用差异）中途终止会留下
        半写入状态，只能等它结束。精化页、武将分类页有未保存的修改或在途的
        LLM 建议时同样先问。
        """
        running = self._runner.is_running() or self._rule_doc.is_script_running()
        if running and not self._task.cancellable:
            QMessageBox.information(
                self.window(), "任务不能中断",
                f"「{self._task.label}」正在执行且不能中断，请等它结束后再关闭窗口。")
            return False
        block_reason = self._workbench.task_block_reason()
        suggesting = self._classification.is_suggesting
        notes = []
        if running:
            notes.append(f"「{self._task.label}」仍在进行，关闭窗口会中止它。\n\n{self._task.cancel_warning()}")
        if block_reason:
            notes.append("索引精化页有未保存的修改或进行中的 LLM 建议，关闭后将丢失。")
        if self._classification._dirty:
            notes.append("武将分类维护页有未保存的修改，关闭后将丢失。")
        if suggesting:
            notes.append("武将分类页的 LLM 建议仍在进行，关闭窗口会中止它。")
        if notes:
            answer = QMessageBox.question(
                self.window(), "知识库维护尚未完成", "\n\n".join(notes) + "\n\n确定要关闭窗口吗？",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No)
            if answer != QMessageBox.StandardButton.Yes:
                return False
        if running:
            self._abort_run()
            deadline = time.monotonic() + _CLOSE_WAIT_SECONDS
            while ((self._runner.is_running() or self._rule_doc.is_script_running())
                   and time.monotonic() < deadline):
                QApplication.processEvents()  # 进程退出的 finished 经事件循环送达，收尾照常
                time.sleep(0.02)
        if block_reason:
            self._workbench.shutdown()  # 在途的建议线程不能随窗口销毁
        if suggesting:
            self._classification.release_suggestion()
        return True

    # ---------------------------------------------------------------
    # 执行历史快照（会话内）：面板只显示当前执行，历史经下拉弹窗回看
    # ---------------------------------------------------------------
    # 友好名计算在 maintenance_task_state（两路执行与胶囊共用）；保留面板级名字供既有调用
    _friendly_label = staticmethod(friendly_label)

    def _begin_log_run(self, label: str) -> None:
        run = {"label": label, "started": time.strftime("%m-%d %H:%M:%S"),
               "code": None, "elapsed": None, "text": ""}
        self._log_runs.append(run)
        del self._log_runs[:-_MAX_LOG_RUNS]  # 丢最旧
        self._active_run = run
        self._sync_history_combo()

    def _append_log_run_text(self, text: str) -> None:
        if self._active_run is None:
            return
        merged = self._active_run["text"] + text
        self._active_run["text"] = merged[:_MAX_RUN_TEXT_CHARS]

    def _finish_log_run(self, code: int, elapsed: float | None,
                        outcome: str | None = None) -> None:
        run, self._active_run = self._active_run, None
        if run is None:
            return
        outcome = outcome or ("success" if code == 0 else "failure")
        run["code"], run["elapsed"], run["outcome"] = code, elapsed, outcome
        if run["label"] == "元规则脚本":
            run["label"] = rule_doc_script_label(run["text"])
        mark = OUTCOME_MARKS[outcome]
        run["label"] += f"{mark} {elapsed:.1f}s" if elapsed is not None else mark
        self._sync_history_combo()

    def _sync_history_combo(self) -> None:
        """倒序喂给历史下拉（最新在上，userData 为快照索引）。"""
        self._workspace.set_log_history(
            [(run["label"], index) for index, run in reversed(list(enumerate(self._log_runs)))])

    def _show_log_run(self, index) -> None:
        """历史下拉选中：弹只读查看器显示该次执行的完整输出。"""
        if not isinstance(index, int) or not 0 <= index < len(self._log_runs):
            return
        run = self._log_runs[index]
        first_line = run["text"].splitlines()[0] if run["text"] else "（无输出）"
        # 结局用词而非退出码：退出码留在 rule_doc_ops / 台账里排障用
        code_text = "执行中…" if run["code"] is None else OUTCOME_WORDS[run["outcome"]]
        elapsed_text = "" if run["elapsed"] is None else f" · {run['elapsed']:.1f}s"
        dialog = ReadonlyViewerDialog(
            "执行历史", run["label"],
            f"{first_line}\n开始 {run['started']} · {code_text}{elapsed_text}",
            run["text"], parent=self)
        dialog.exec()

    def _set_busy(self, busy: bool) -> None:
        # 执行期间一并禁用「索引精化」「检索诊断」入口、左栏切换/单项重建、本周待办条、
        # 面板内「重建语料」与元规则脚本入口；可取消的长任务运行时露出「取消」
        for button in (self._refresh_button, self._corpus_button, self._index_button,
                       self._refine_button, self._diagnose_button, self._zoom_button,
                       *self._rebuild_buttons.values()):
            button.setEnabled(not busy)
        # 四个数据对象面板整体禁用：任务期间保存源数据，可能落在该语料任务「已读源、未写出」
        # 的窗口里——语料按修改时间判为「最新」却不含这次保存，指纹还会被记成已处理
        for panel in (self._classification, self._special_cards, self._card_points, self._equip_attrs):
            panel.setEnabled(not busy)
        self._workspace.set_interactive(not busy)
        self._weekly_banner.setEnabled(not busy)
        self._workbench.set_enabled(not busy)
        self._workspace.set_cancel_visible(busy and self._task.cancellable)
        self._rule_doc.set_scripts_enabled(not busy)
