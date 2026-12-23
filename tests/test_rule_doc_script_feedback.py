# -*- coding: utf-8 -*-
"""元规则维护·脚本结局反馈（src/ui/maintenance/rule_doc/script_feedback.py）测试。

文案与退出码协议同源：脚本侧改了退出码含义而这里没跟上时，对应断言会红。
"""

from __future__ import annotations

from src.ui.maintenance.rule_doc.script_feedback import (
    APPLY_FAILURE_NOTES,
    APPLY_JSON_FAILURE_NOTES,
    APPLY_JSON_NOTICE_CODE,
    APPLY_JSON_NOTICE_NOTE,
    APPLY_NOTICE_CODE,
    APPLY_NOTICE_NOTE,
    APPLY_NOTICE_NOTES,
    CRASH_MARK,
    GENERATE_FAILURE_NOTES,
    GOTO_DIFF,
    OPEN_API_CONFIG,
    REBUILD_RULE_CORPUS,
    REFRESH,
    VIEW_LOG,
    apply_json_result,
    apply_proposal_result,
    generate_result,
    next_step_status,
)
from src.ui.shared.style import TONE_DANGER, TONE_INFO, TONE_SUCCESS, TONE_WARNING


def test_generate_result_by_exit_code() -> None:
    assert generate_result(0, "success") is None  # 成功不出条：汇总与提示已在页签内
    tone, title, message, action = generate_result(3, "failure")
    assert (tone, action) == (TONE_DANGER, ("打开 API 配置", OPEN_API_CONFIG))
    assert "大模型通道不可用" in title and "未生成分诊提案" in message
    tone, title, _message, action = generate_result(1, "failure")
    assert (tone, action) == (TONE_DANGER, None) and "基线" in title
    # 5.2 的说明面向用户说「武将数据写前快照」，不出现文件名
    assert _message == "缺少分诊基线与武将数据写前快照，无法界定变更范围；请先更新一次武将数据。"
    assert "武将数据写前快照" in GENERATE_FAILURE_NOTES[1] and "heroes.json" not in GENERATE_FAILURE_NOTES[1]
    tone, title, _message, action = generate_result(2, "failure")  # 崩溃等未约定码
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG))
    tone, title, _message, action = generate_result(1, "cancelled")
    assert (tone, action) == (TONE_INFO, None) and title == "分诊已取消"
    # 日志结论行覆盖全部业务失败码，与结果条同一口径
    assert set(GENERATE_FAILURE_NOTES) == {1, 3}


def test_apply_proposal_result_covers_every_merge_outcome() -> None:
    tone, title, message, action = apply_proposal_result(0, "已合入 3 项：P-01、P-02、P-03")
    assert (tone, title, action) == (TONE_SUCCESS, "合入完成", None)
    assert "3 项已写入母本" in message and "向量索引待同步" in message
    assert "已确认的条目已写入母本" in apply_proposal_result(0, "")[2]  # 输出里没有条数也不报错

    # 没合入就是失败（语气跟随结局词表），正文写明文档未被改动
    tone, title, message, action = apply_proposal_result(1, "")
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG))
    assert "未合入" in title and "已回滚" in message
    tone, title, _message, action = apply_proposal_result(2, "")
    assert (tone, action) == (TONE_DANGER, ("去数据段差异", GOTO_DIFF))
    tone, title, message, action = apply_proposal_result(3, "")
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG))
    assert "回滚失败" in title and "人工核对" in message
    tone, title, _message, action = apply_proposal_result(APPLY_NOTICE_CODE, "")
    assert (tone, action) == (TONE_WARNING, ("重建元规则语料", REBUILD_RULE_CORPUS))
    assert "已合入" in title and "无需重新合入" in _message
    # 5.1：日志末行「⚠ + 原因」、主窗口提示「任务名：原因」与结果条结论是同一句
    assert APPLY_NOTICE_NOTE == title == "已合入，但元规则语料重建失败"
    # 5 = 母本已合入但 changelog / 「已合入」标记没写成功：同样是提醒，且明说不可再合入
    tone, title, message, action = apply_proposal_result(5, "")
    assert (tone, action) == (TONE_WARNING, ("查看日志", VIEW_LOG))
    assert title == APPLY_NOTICE_NOTES[5] and "收尾未完成" in title
    assert "无需重新合入" in message and "请勿再次合入" in message
    tone, title, _message, action = apply_proposal_result(9, "")
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG)) and title == "合入失败"
    # 日志结论行覆盖全部业务失败码；「已合入但后续没做完」的两码单列为哨兵而非失败
    assert set(APPLY_FAILURE_NOTES) == {1, 2, 3}
    assert APPLY_NOTICE_CODE == 4 and "语料重建失败" in APPLY_NOTICE_NOTE
    assert set(APPLY_NOTICE_NOTES) == {4, 5}


def test_apply_proposal_result_distinguishes_nothing_written() -> None:
    """条目内容早已在母本里（同文草案 / 标记机制上线前合入过的批次）：母本未动、语料未重建，
    不能报成「合入完成」；正常合入时顺带说明有几条未重复写入。"""
    tone, title, message, action = apply_proposal_result(0, "无需写入：5 条已在文档中，已标记为已合入。")
    assert (tone, title, action) == (TONE_INFO, "无需写入", None)
    assert "5 条" in message and "不会再重复写入" in message and "语料已重建" not in message

    message = apply_proposal_result(
        0, "已合入 2 项：P-01、P-02\n另有 3 条已在文档中，未重复写入：P-03、P-04、P-05")[2]
    assert "2 项已写入母本" in message and "另有 3 条已在文档中，未重复写入" in message


def test_apply_json_result_offers_rebuild_and_retry() -> None:
    tone, title, message, action = apply_json_result(0, "已应用 2 处确认差异（0.1、3.2）")
    assert (tone, title, action) == (TONE_SUCCESS, "已更新数据段", ("重建元规则语料", REBUILD_RULE_CORPUS))
    assert "2 处已写入母本" in message
    assert apply_json_result(1, "")[3] == ("刷新状态", REFRESH)
    assert apply_json_result(1, "")[0] == TONE_DANGER  # 未写入即失败，下一步是刷新后重试
    assert apply_json_result(2, "")[0] == TONE_DANGER and apply_json_result(2, "")[3] == ("查看日志", VIEW_LOG)
    assert apply_json_result(7, "")[1] == "应用失败"
    assert set(APPLY_JSON_FAILURE_NOTES) == {1, 2}
    # 3 = 数据段已写入但 changelog / 基线快照没写成功：提醒，下一步仍是重建语料（顺带刷新快照）
    tone, title, message, action = apply_json_result(APPLY_JSON_NOTICE_CODE, "")
    assert (tone, action) == (TONE_WARNING, ("重建元规则语料", REBUILD_RULE_CORPUS))
    assert title == APPLY_JSON_NOTICE_NOTE and "收尾未完成" in title
    assert "无需重新应用" in message and "基线快照" in message


def test_crash_marker_line_overrides_business_exit_codes() -> None:
    """脚本崩溃的退出码恒为 1，与「无基线」「未合入已回滚」「未写入」等业务码撞码：
    输出里有崩溃标记行就按崩溃收尾，不套业务码的文案（母本状态不明时尤其不能说「未被改动」）。"""
    crashed = "$ python -m src.scripts.propose_rule_changes\n" + CRASH_MARK + "propose_rule_changes.log"
    assert "❌ 执行失败" in CRASH_MARK  # 与 rag_script_io 崩溃钩子打出的那一行对账（见 test_rag_script_io）
    tone, title, _message, action = generate_result(1, "failure", crashed)
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG)) and "基线" not in title
    tone, title, _message, action = apply_proposal_result(1, "已合入 1 项\n" + crashed)
    assert (tone, action) == (TONE_DANGER, ("查看日志", VIEW_LOG))
    assert "未合入" not in title and "未被改动" not in _message and "执行日志" in _message
    assert apply_json_result(1, crashed)[1] == "应用失败"
    # 业务码自己不是 1 的结局不受影响（合入脚本会原样转印语料子进程的输出，其中可能夹带标记行）
    assert "语料重建失败" in apply_proposal_result(4, "❌ 执行失败，详见 logs/rag/build_rule_doc_corpus.log")[1]
    # 没有标记行时业务码照旧
    assert "基线" in generate_result(1, "failure", "")[1]


def test_next_step_status_priority() -> None:
    clean = {"ERROR": 0, "WARN": 0, "INFO": 0}
    assert next_step_status(clean, [], 0, 0) == ("校验通过、数据一致、无待办", TONE_SUCCESS)
    assert next_step_status({"ERROR": 1, "WARN": 9, "INFO": 0}, [], 0, 0)[0] == "文档校验有 ERROR，请查看「文档状态」"
    full = [{"kind": "full"}] * 2
    assert "全自动差异 2 处" in next_step_status(clean, full, 0, 0)[0]
    # 全自动差异排在告警之前：能一键应用的先应用
    assert "全自动差异" in next_step_status({"ERROR": 0, "WARN": 1, "INFO": 0}, full, 0, 0)[0]
    assert "文档校验有告警" in next_step_status({"ERROR": 0, "WARN": 1, "INFO": 0}, [], 0, 0)[0]
    candidate = [{"kind": "candidate"}, {"kind": "checkpoint"}]
    assert "候选差异 1 处" in next_step_status(clean, candidate, 0, 0)[0]
    assert "校验点 1 处" in next_step_status(clean, [{"kind": "checkpoint"}], 0, 0)[0]
    assert "提案 4 条待确认" in next_step_status(clean, [], 4, 0)[0]
    assert "疑难 2 条待消化" in next_step_status(clean, [], 0, 2)[0]
    assert next_step_status(clean, [], 4, 2)[1] == TONE_WARNING
