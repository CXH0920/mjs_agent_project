# -*- coding: utf-8 -*-
"""元规则维护·脚本结局反馈（script_feedback.py）。

把元规则脚本的结局（退出码 + 结局种类，见 rule_doc_panel._on_finished）映射成
页内结果条的四元组 (语气, 结论, 说明, 下一步)，以及操作栏的「下一步建议」文案。
纯函数无 Qt 控件依赖；RuleDocPanel 只做接线（面板行数预算）。

结局与退出码协议（脚本侧约定，文档见 docs/design/rag_rule_doc_confirm_workbench.md）：
- propose_rule_changes：0 成功；1 无可用基线；3 大模型通道不可用；
- apply_rule_proposal：0 成功；1 条目有误或合入后校验未过已回滚；2 前置校验未过；
  3 回滚写入失败（文档停在已合入状态）；4 文档已合入但元规则语料重建失败；
  5 文档已合入但 changelog / 「已合入」标记没写成功（收尾未完成）；
- sync_rule_stats --apply-json：0 成功；1 文档在检查后被改过，未写入；2 清单或文档不可读；
  3 文档已写入但 changelog / 基线快照没写成功（收尾未完成）。
脚本未捕获异常崩溃时退出码恒为 1（rag_script_io.install_crash_logger），与上面的业务码撞码：
界面按输出里的崩溃标记行（CRASH_MARK）识别，按失败收尾而不套业务码的文案。
"""

from __future__ import annotations

import re

from src.ui.shared.style import TONE_DANGER, TONE_INFO, TONE_SUCCESS, TONE_WARNING

# 下一步意图键（由 RuleDocPanel / 知识库维护面板执行）
SYNC_INDEX = "sync_index"                      # 重建向量索引
REBUILD_RULE_CORPUS = "rebuild_rule_corpus"    # 重建「元规则/术语/FAQ」语料
OPEN_API_CONFIG = "open_api_config"            # 打开「配置 → API 配置」
GOTO_DIFF = "goto_diff"                        # 切到「数据段差异」页签
VIEW_LOG = "view_log"                          # 展开底部执行日志
REFRESH = "refresh"                            # 重新走串行检查

# Result: (语气, 结论, 说明, (按钮文案, 意图键) 或 None)
Result = tuple | None
_VIEW_LOG = ("查看日志", VIEW_LOG)
_APPLIED_RE = re.compile(r"已合入 (\d+) 项")
_APPLIED_DIFFS_RE = re.compile(r"已应用 (\d+) 处确认差异")
# 合入器的两种附带结论：全部条目早已在母本里（只补标记）/ 部分条目早已在母本里（未重复写入）
_NOOP_RE = re.compile(r"无需写入：(\d+) 条已在文档中")
_SKIPPED_RE = re.compile(r"另有 (\d+) 条已在文档中")

# 日志结论行用的说明（退出码 → 文案）：与下方结果条是同一个结论，不另写一套口径。
# 宿主以 failure_codes / sentinel_codes 的形式交给 RuleDocPanel._run_script
GENERATE_FAILURE_NOTES = {
    1: "没有可用的分诊基线（缺少分诊基线快照与武将数据写前快照），未生成分诊提案；"
       "请先更新一次武将数据",
    3: "大模型通道不可用，未生成分诊提案：请确认「配置 → API 配置」中启用的档案可用；"
       "若为限流（HTTP 429）请稍后重试或更换档案",
}
APPLY_FAILURE_NOTES = {
    1: "条目有误，或合入后校验未过已回滚，文档未被改动",
    2: "合入前置校验未通过：母本存在与提案无关的既有问题（常见为数据段漂移），"
       "请先在「文档状态 / 数据段差异」处理后再合入",
    3: "合入后校验未过且回滚写入失败：文档当前为已合入状态，请立即人工核对母本",
}
# 文档已合入但后续没做完（语料重建 / changelog / 「已合入」标记）：属「完成但需留意」，按哨兵码收尾而不是失败
APPLY_NOTICE_NOTES = {
    4: "已合入，但元规则语料重建失败",
    5: "已合入，但收尾未完成",  # changelog 追加 / 提案「已合入」标记没写成功
}
APPLY_NOTICE_CODE = 4
APPLY_NOTICE_NOTE = APPLY_NOTICE_NOTES[APPLY_NOTICE_CODE]
APPLY_JSON_FAILURE_NOTES = {
    1: "应用失败：文档可能已被修改，未写入（见上方明细，可刷新后重试）",
    2: "前置失败：确认清单或文档不可读，未写入",
}
# 应用差异的 3 与合入的 4 / 5 同类：数据段已写入，changelog / 基线快照没写成功
APPLY_JSON_NOTICE_CODE = 3
APPLY_JSON_NOTICE_NOTE = "已更新数据段，但收尾未完成"

# 脚本未捕获异常时 rag_script_io.install_crash_logger 打在 stdout 的标记行；退出码仍是 1，
# 与「无可用基线」「检测到差异」等业务码撞码——界面见到它就按崩溃收尾（两处文案由 test_rag_script_io 对账）
CRASH_MARK = "❌ 执行失败，详见 logs/rag/"


def script_crashed(code: int, output: str) -> bool:
    """退出码 1 且输出里有崩溃标记行 = 脚本未捕获异常退出。只认 1：合入脚本会原样转印
    语料子进程的输出，其中可能夹带标记行，而那时合入脚本自己的退出码（4 / 5）另有含义。"""
    return code == 1 and CRASH_MARK in (output or "")


def _failure(title: str, message: str, action: tuple[str, str] | None = _VIEW_LOG) -> Result:
    return TONE_DANGER, title, message, action


def next_step_status(counts: dict[str, int], diffs: list[dict],
                     pending_count: int, open_count: int) -> tuple[str, str]:
    """按审计/差异/提案/疑难状态给出操作栏的下一步建议与语气（A3）。"""
    full = sum(1 for d in diffs if d["kind"] == "full")
    candidate = sum(1 for d in diffs if d["kind"] == "candidate")
    checkpoint = sum(1 for d in diffs if d["kind"] == "checkpoint")
    if counts["ERROR"]:
        return "文档校验有 ERROR，请查看「文档状态」", TONE_WARNING
    if full:
        return f"全自动差异 {full} 处可一键应用（数据段差异页）", TONE_WARNING
    if counts["WARN"]:
        return "文档校验有告警，查看「文档状态」", TONE_WARNING
    if candidate:
        return f"候选差异 {candidate} 处需人工确认（数据段差异页）", TONE_WARNING
    if checkpoint:
        return f"校验点 {checkpoint} 处需人工核对（数据段差异页）", TONE_WARNING
    if pending_count:
        return f"提案 {pending_count} 条待确认（提案工作台）", TONE_WARNING
    if open_count:
        return f"疑难 {open_count} 条待消化（疑难登记）", TONE_WARNING
    return "校验通过、数据一致、无待办", TONE_SUCCESS


def generate_result(code: int, outcome: str, output: str = "") -> Result:
    """分诊并起草的结果条；成功不出条（汇总条与提示已在页签内）。"""
    if outcome == "cancelled":
        return TONE_INFO, "分诊已取消", "已完成的判定未保留，下次分诊从头开始。", None
    if code == 0:
        return None
    if script_crashed(code, output):
        return _failure("分诊失败", "脚本异常中止，未生成分诊提案；详见执行日志。")
    if code == 3:
        return _failure(
            "分诊未执行：大模型通道不可用",
            "未生成分诊提案。请确认「配置 → API 配置」中启用的档案可用；"
            "若为限流（HTTP 429）请稍后重试或更换档案。",
            ("打开 API 配置", OPEN_API_CONFIG))
    if code == 1:
        return _failure("分诊未执行：没有可用的基线",
                        "缺少分诊基线与武将数据写前快照，无法界定变更范围；请先更新一次武将数据。", None)
    return _failure("分诊失败", "详见执行日志。")


def apply_proposal_result(code: int, output: str) -> Result:
    """合入提案的结果条；成功后的索引同步由知识库维护页的结果条承接。

    语气跟随结局词表（maintenance_task_state.OUTCOME_WORDS）：没合入就是失败，
    正文写明「文档未被改动」；「已合入但后续没做完」（4 / 5）才是提醒。
    """
    if script_crashed(code, output):
        # 不套「已回滚、文档未被改动」：崩溃点若在母本写入之后，这句并不成立
        return _failure("合入失败", "脚本异常中止；请先按执行日志确认母本状态，再决定是否重试。")
    if code == 0:
        noop = _NOOP_RE.search(output or "")
        if noop:
            # 母本未动、语料也未重建：不能套「合入完成」
            return (TONE_INFO, "无需写入",
                    f"{noop.group(1)} 条已确认项的内容此前已在母本中，已标记为已合入，不会再重复写入。", None)
        count = _APPLIED_RE.search(output or "")
        what = f"{count.group(1)} 项" if count else "已确认的条目"
        skipped = _SKIPPED_RE.search(output or "")
        note = f"另有 {skipped.group(1)} 条已在文档中，未重复写入。" if skipped else ""
        return (TONE_SUCCESS, "合入完成",
                f"{what}已写入母本，{note}元规则语料已重建。向量索引待同步后向量检索才跟上"
                "（知识库维护页顶部可立即同步）。", None)
    if code == 1:
        return _failure("未合入：条目有误，或合入后校验未过",
                        "文档未被改动（已回滚）。请按执行日志修正对应条目后重试。")
    if code == 2:
        return _failure("未合入：前置校验未过",
                        "母本存在与提案无关的既有问题（常见为数据段漂移）。"
                        "请先在「数据段差异」处理后再合入。", ("去数据段差异", GOTO_DIFF))
    if code == 3:
        return _failure("合入后校验未过，且回滚失败",
                        "文档当前停留在已合入状态，请立即人工核对母本。")
    if code == 4:
        return (TONE_WARNING, APPLY_NOTICE_NOTES[4],
                "文档已合入，无需重新合入。请重建元规则语料，重建后同步向量索引。",
                ("重建元规则语料", REBUILD_RULE_CORPUS))
    if code == 5:
        return (TONE_WARNING, APPLY_NOTICE_NOTES[5],
                "文档已写入母本，无需重新合入。changelog、提案的「已合入」标记或语料重建没完成，"
                "明细见执行日志；本批次请勿再次合入。", _VIEW_LOG)
    return _failure("合入失败", "详见执行日志。")


def apply_json_result(code: int, output: str) -> Result:
    """应用数据段差异的结果条。"""
    if script_crashed(code, output):
        return _failure("应用失败", "脚本异常中止；请先按执行日志确认母本状态，再决定是否重试。")
    if code == 0:
        count = _APPLIED_DIFFS_RE.search(output or "")
        what = f"{count.group(1)} 处" if count else "已确认的差异"
        return (TONE_SUCCESS, "已更新数据段",
                f"{what}已写入母本。元规则语料需重建后才跟上母本，重建后同步向量索引。",
                ("重建元规则语料", REBUILD_RULE_CORPUS))
    if code == 1:
        return _failure("未写入：应用失败",
                        "文档未被改动（常见为文档在检查后又被修改）。请刷新状态后重新确认差异；"
                        "明细见执行日志。", ("刷新状态", REFRESH))
    if code == 2:
        return _failure("未写入：确认清单或文档不可读", "文档未被改动。")
    if code == APPLY_JSON_NOTICE_CODE:
        return (TONE_WARNING, APPLY_JSON_NOTICE_NOTE,
                "数据段已写入母本，无需重新应用。changelog 或基线快照没写成功，明细见执行日志；"
                "重建元规则语料时会一并刷新基线快照。", ("重建元规则语料", REBUILD_RULE_CORPUS))
    return _failure("应用失败", "详见执行日志。")
