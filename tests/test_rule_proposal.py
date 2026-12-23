# -*- coding: utf-8 -*-
"""提案工作流测试：合入器（apply_rule_proposal）+ 起草器（propose_rule_changes）。

覆盖：FAQ 新增编号接续、FAQ 修订、术语追加、行替换、新小节、驳回跳过、
LLM 输出解析与占位降级、提案编号递增；main 自动链的 -m 子进程形态与
母本原子写（scripts→src/scripts 整合后路径式子进程调用已失效）。
"""
import json
from types import SimpleNamespace

import pytest
from src.business.rag import rule_doc_service as rds  # noqa: E402
from src.scripts import apply_rule_proposal as arp  # noqa: E402
from src.scripts import propose_rule_changes as prc  # noqa: E402

DOC = """# 元规则整理（完整版）

## 1. 术语表

### 1.1 牌的类型
| 类型 | 定义 | 具体牌/备注 |
|---|---|---|
| 行动牌 | 杀、闪避、蟠桃、怒气、易 | 已确认 |

### 1.2 动作定义
| 动作 | 定义/要点 | 来源 |
|---|---|---|
| 打出 | 主动从手牌使用 | 卡牌 8 |

## 4. 通用结算原则

### 4.1 打出杀 vs 使用杀（最重要区分）
1. 所有"打出杀"都是打出杀（主动/响应都算）（卡牌 8）

## 5. 常见裁定汇总（FAQ 语料）

### 5.2 武将类裁定（15 条）
| # | 裁定 | 来源 |
|---|---|---|
| 17 | 新获得的技能是全新技能 | 王元姬躬执纺绩 |
| 18 | 增益效果在下个出牌阶段开始时才生效 | 王元姬谦冲接下 |
""".rstrip("\n")


def test_faq_new_appends_with_next_number():
    proposal = {"items": [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "酒与怒气连用计数独立", "source": "人工确认"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-01"]
    assert errors == []
    assert "| 19 | 酒与怒气连用计数独立 | 人工确认 |" in new_text
    assert proposal["items"][0]["applied_faq_no"] == 19


def test_faq_revise_in_place():
    proposal = {"items": [
        {"id": "P-01", "type": "faq_revise", "target": "faq_017", "status": "revised",
         "suggested_text": "新获得的技能是全新技能（修订）", "source": "人工确认"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-01"]
    assert "| 17 | 新获得的技能是全新技能（修订） | 人工确认 |" in new_text
    assert "王元姬躬执纺绩" not in new_text


def test_term_new_appends_to_table_end():
    proposal = {"items": [
        {"id": "P-01", "type": "term_new", "target": "1.1", "status": "approved",
         "suggested_text": "| 新牌型 | 定义 | 人工确认 |"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-01"]
    assert "| 行动牌 | 杀、闪避、蟠桃、怒气、易 | 已确认 |\n| 新牌型 | 定义 | 人工确认 |" in new_text


def test_row_revise_replaces_exact_line():
    proposal = {"items": [
        {"id": "P-01", "type": "row_revise", "status": "approved",
         "old_text": "| 行动牌 | 杀、闪避、蟠桃、怒气、易 | 已确认 |",
         "suggested_text": "| 行动牌 | 杀、闪避、蟠桃、怒气、易、新 | 已确认 |"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-01"]
    assert "| 行动牌 | 杀、闪避、蟠桃、怒气、易、新 | 已确认 |" in new_text


def test_section_new_appended_to_chapter_end():
    proposal = {"items": [
        {"id": "P-01", "type": "section_new", "target": "4", "status": "approved",
         "suggested_text": "### 4.11 新机制 X\n\n- 新机制描述"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-01"]
    assert "### 4.11 新机制 X" in new_text
    # 插在 4.1 之后、## 5 之前
    assert new_text.index("### 4.11") < new_text.index("## 5.")


def test_rejected_and_pending_skipped():
    proposal = {"items": [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "rejected",
         "suggested_text": "不应合入"},
        {"id": "P-02", "type": "faq_new", "target": "5.2", "status": "pending",
         "suggested_text": "也不应合入"}
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == []
    assert new_text == DOC


def test_unknown_type_reports_error():
    proposal = {"items": [
        {"id": "P-01", "type": "bogus", "status": "approved", "suggested_text": "x"}
    ]}
    _, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == []
    assert any("未知类型" in e for e in errors)


def test_next_proposal_id_increments(tmp_path):
    from datetime import date
    today = date.today().isoformat()
    (tmp_path / f"CP-{today}-01.json").write_text("{}", encoding="utf-8")
    (tmp_path / f"CP-{today}-02.json").write_text("{}", encoding="utf-8")
    pid = prc.next_proposal_id(tmp_path)
    assert pid == f"CP-{today}-03"


# ---------------------------------------------------------------------------
# 分诊起草：提示词、LLM 输出解析、逐条降级、前置校验
# ---------------------------------------------------------------------------

def _change(**overrides):
    change = {"cid": "C-01", "kind": "skill_changed", "file": "heroes.json", "object": 1, "name": "X",
              "skill": "技能甲", "summary": "技能:技能甲 描述/结算变更", "mechanism": "疑似新机制",
              "evidence": {
                  "hero": {"name": "X", "faction": "", "max_hp": 4, "max_hand": 5, "position": "",
                           "title": "", "last_updated": "2026-12-13"},
                  "old": {"name": "技能甲", "description": "旧描述", "settlement": "旧结算"},
                  "new": {"name": "技能甲", "description": "新描述", "settlement": "新结算"},
                  "siblings": [{"name": "技能乙", "description": "联动描述", "settlement": "联动结算"}]}}
    change.update(overrides)
    return change


class FakeGenerator:
    """按顺序返回预设结果的生成器；元素为 dict（正常响应）或 Exception（调用抛出）。"""

    model = "fake-model"

    def __init__(self, results):
        self.results = list(results)
        self.calls = []

    def complete(self, messages, temperature=0.7, label="chat"):
        self.calls.append(messages)
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


def _response(payload) -> dict:
    return {"content": json.dumps(payload, ensure_ascii=False)}


_NONE = {"verdict": "none", "rationale": "纯数值调整", "drafts": []}


@pytest.fixture
def doc_path(tmp_path):
    path = tmp_path / "doc.md"
    path.write_text(DOC, encoding="utf-8")
    return path


def test_system_prompt_injects_full_doc_and_targets():
    """母本全文进提示词且不截断（旧行为截断 12000 字符，5.2/第 4 章被切掉）；
    数据统计段不作为可落位位置提供。"""
    catalog = {"1.1": {"title": "1.1 牌的类型", "columns": ["类型", "定义", "具体牌/备注"]},
               "3.5": {"title": "3.5 次数限制体系", "columns": ["限制", "含义", "示例"]},
               "5.2": {"title": "5.2 武将类裁定", "columns": ["#", "裁定", "来源"]},
               "4": {"title": "4. 通用结算原则", "columns": None}}
    prompt = prc.build_system_prompt(DOC * 300, catalog)
    assert prompt.count("| 17 | 新获得的技能是全新技能 | 王元姬躬执纺绩 |") == 300
    assert "1.1 牌的类型｜列：类型 | 定义 | 具体牌/备注" in prompt
    assert "5.2 常见裁定表｜列：# | 裁定 | 来源" in prompt
    assert "section_new 可追加小节的章：4" in prompt
    assert "3.5 次数限制" not in prompt


def test_change_prompt_carries_old_new_and_sibling_text():
    """判定输入必须含变更技能新旧全文与同武将其他技能全文，不能只有摘要。"""
    prompt = prc.build_change_prompt(_change())
    assert "【变更技能·修改前】" in prompt and "旧描述" in prompt and "旧结算" in prompt
    assert "【变更技能·修改后】" in prompt and "新描述" in prompt and "新结算" in prompt
    assert "技能乙" in prompt and "联动结算" in prompt
    new_hero = prc.build_change_prompt(_change(kind="new_hero", skill="", evidence={
        "hero": {"name": "X", "faction": "", "max_hp": 4, "max_hand": 5, "position": "", "title": "",
                 "last_updated": ""},
        "skills": [{"name": "琅琊王氏", "description": "士族。", "settlement": "牌堆独立。"}]}))
    assert "【全部技能（均为新增）】" in new_hero and "牌堆独立。" in new_hero


def test_draft_proposals_one_call_per_change(doc_path):
    """逐条独立调用；条目与变更按 change_id 绑定，不靠输出顺序对齐。"""
    generator = FakeGenerator([
        _response(_NONE),
        _response({"verdict": "mechanism", "rationale": "新区域", "drafts": [
            {"type": "term_new", "target": "1.1", "text": "| 士族牌堆 | 全场共用 | 武将 X |", "source": "武将 X"},
            {"type": "faq_new", "target": "5.2", "text": "士族牌堆为全场共用的特殊区域", "source": "武将 X"}]}),
    ])
    items, succeeded = prc.draft_proposals(
        generator, [_change(), _change(cid="C-02", name="Y")], "SYS", doc_path, {"X", "Y"})
    assert succeeded == 2
    assert [(it["type"], it["change_id"]) for it in items] == [
        ("none", "C-01"), ("term_new", "C-02"), ("faq_new", "C-02")]
    assert [it["id"] for it in items] == ["P-01", "P-02", "P-03"]
    assert all(it["status"] == "pending" for it in items)
    assert "validation_error" not in items[1] and "validation_error" not in items[2]
    assert len(generator.calls) == 2
    assert generator.calls[0][0] == {"role": "system", "content": "SYS"}
    assert "旧描述" in generator.calls[1][1]["content"]


def test_draft_proposals_flags_hallucinated_target_and_keeps_item(doc_path):
    """幻觉目标位置 / 未知来源武将：草案保留并标出校验错误，不静默丢弃也不放行。"""
    generator = FakeGenerator([_response({"verdict": "ruling", "rationale": "r", "drafts": [
        {"type": "faq_new", "target": "9.9", "text": "幻觉目标", "source": "武将 X"},
        {"type": "faq_new", "target": "5.2", "text": "来源虚构", "source": "武将 不存在"}]})])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, {"X"})
    assert succeeded == 1 and len(items) == 2
    assert "不是 FAQ 表" in items[0]["validation_error"]
    assert "来源引用未知武将/技能" in items[1]["validation_error"]


def test_draft_proposals_degrades_single_failure_to_manual_judgement(doc_path):
    """单条调用失败只降级本条，且记为「判定失败」而非「无需动母本」（未判定不能伪装成已判定）。"""
    generator = FakeGenerator([RuntimeError("boom"), RuntimeError("boom"), _response(_NONE)])
    items, succeeded = prc.draft_proposals(
        generator, [_change(), _change(cid="C-02", name="Y")], "SYS", doc_path, None)
    assert succeeded == 1
    assert items[0]["type"] == "triage_failed" and "需人工判定" in items[0]["rationale"]
    assert items[1]["type"] == "none"
    assert "validation_error" not in items[0]


def test_draft_proposals_retries_malformed_output_once(doc_path):
    generator = FakeGenerator([{"content": "不是 JSON"}, _response(_NONE)])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)
    assert succeeded == 1 and items[0]["type"] == "none"
    assert len(generator.calls) == 2


def test_draft_proposals_rejects_actionable_verdict_without_drafts(doc_path):
    """判定为需处理却没有草案：视为无效输出，降级为人工判定；模型的判断与理由要带进
    占位条目（回放实测弱模型会这样返回，丢掉理由等于让人工从零看起）。"""
    generator = FakeGenerator([_response({"verdict": "mechanism", "rationale": "引入新时机", "drafts": []})] * 2)
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)
    assert succeeded == 0 and items[0]["type"] == "triage_failed"
    assert "没有给出草案" in items[0]["rationale"]
    assert "新机制" in items[0]["rationale"] and "引入新时机" in items[0]["rationale"]


def test_invalid_output_logs_raw_response(doc_path, monkeypatch):
    """内容不合法时记录模型原始返回：否则无法区分解析缺口与模型违约。"""

    class _Recorder:
        lines = []

        def warning(self, fmt, *args):
            self.lines.append(fmt % args)

    recorder = _Recorder()
    monkeypatch.setattr(prc, "logger", recorder)
    generator = FakeGenerator([{"content": "不是 JSON，模型跑题了"}, _response(_NONE)])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)
    assert succeeded == 1
    assert any("不是 JSON，模型跑题了" in line for line in recorder.lines)


def test_draft_proposals_all_invalid_outputs_degrade_instead_of_aborting(doc_path):
    """全部是内容不合法（非通道故障）：逐条降级为判定失败，不中止整轮。"""
    generator = FakeGenerator([_response({"verdict": "mechanism", "rationale": "r", "drafts": []})] * 4)
    items, succeeded = prc.draft_proposals(
        generator, [_change(), _change(cid="C-02")], "SYS", doc_path, None)
    assert succeeded == 0
    assert [it["type"] for it in items] == ["triage_failed", "triage_failed"]

    # 提取不到 JSON（extract_json 抛原生 ValueError）同属内容问题：单条变更的一周也不中止
    generator = FakeGenerator([{"content": "抱歉，我无法处理该请求。"}] * 2)
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)
    assert succeeded == 0 and items[0]["type"] == "triage_failed"


def test_draft_proposals_single_change_channel_failure_aborts(doc_path):
    """一周只有一条变更且调用异常：等同全部失败，按通道不可用中止。"""
    generator = FakeGenerator([RuntimeError("401")] * 2)
    with pytest.raises(prc.LlmUnavailable):
        prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)


def test_draft_proposals_aborts_when_leading_changes_all_fail(doc_path):
    """开头连续两条都失败：判定通道不可用，整轮中止（不空耗后续调用）。"""
    generator = FakeGenerator([RuntimeError("401")] * 4)
    with pytest.raises(prc.LlmUnavailable):
        prc.draft_proposals(generator, [_change(), _change(cid="C-02"), _change(cid="C-03")],
                            "SYS", doc_path, None)


def test_draft_proposals_without_generator_marks_all_failed(doc_path):
    items, succeeded = prc.draft_proposals(None, [_change()], "SYS", doc_path, None)
    assert succeeded == 0
    assert items[0]["type"] == "triage_failed" and "--no-llm" in items[0]["rationale"]


@pytest.fixture(autouse=True)
def _no_llm_wait(monkeypatch):
    """限流冷却与放慢间隔在测试中归零（真实值 60 秒 / 30 秒）。"""
    monkeypatch.setattr(prc, "RATE_LIMIT_COOLDOWN_SECONDS", 0.0)
    monkeypatch.setattr(prc, "THROTTLED_CALL_INTERVAL_SECONDS", 0.0)


def test_as_table_row_completes_missing_outer_pipes():
    """模型常写出单元格分隔符却漏首尾竖线：机械补齐；没有分隔符的文本原样留给校验拦截。"""
    assert prc._as_table_row("士族 | 定义 | 武将 王弘") == "| 士族 | 定义 | 武将 王弘 |"
    assert prc._as_table_row("| 士族 | 定义 |") == "| 士族 | 定义 |"
    assert prc._as_table_row("没有分隔符的文本") == "没有分隔符的文本"
    assert prc._as_table_row("") == ""


def test_term_new_row_without_outer_pipes_is_repaired_then_validated(doc_path):
    generator = FakeGenerator([_response({"verdict": "term", "rationale": "新状态", "drafts": [
        {"type": "term_new", "target": "1.1", "text": "士族牌堆 | 全场共用 | 武将 X"}]})])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, {"X"})
    assert succeeded == 1
    assert items[0]["suggested_text"] == "| 士族牌堆 | 全场共用 | 武将 X |"
    assert "validation_error" not in items[0]  # 补齐后列数与 1.1 表一致，放行


def test_draft_into_synced_stats_section_is_flagged(tmp_path):
    """回放实测：LLM 把新的限次口径追加到 3.5（sync_rule_stats 维护的统计表）——
    可落位位置不提供统计段，模型仍选到时由前置校验标出。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC + "\n\n## 3. 时机系统\n\n### 3.5 次数限制体系\n"
                  "| 限制 | 含义 | 示例 |\n|---|---|---|\n| 每回合限1次 | 每个回合限1次 | 甲 |\n",
                  encoding="utf-8")
    prompt = prc.build_system_prompt("DOC", rds.doc_target_catalog(doc))
    assert "3.5 次数限制体系｜列" not in prompt and "5.2 常见裁定表" in prompt
    generator = FakeGenerator([_response({"verdict": "term", "rationale": "新限次口径", "drafts": [
        {"type": "term_new", "target": "3.5", "text": "| 每个字数限1次 | 按牌名字数记录 | 武将 X |"}]})])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc, {"X"})
    assert succeeded == 1
    assert "自动同步的数据统计段" in items[0]["validation_error"]


def test_no_response_cools_down_then_retries_same_change(doc_path, capsys):
    """生成器重试耗尽（多为 429 限流）：冷却后重试本条，成功则不算失败。"""
    generator = FakeGenerator([None, _response(_NONE)])
    items, succeeded = prc.draft_proposals(generator, [_change()], "SYS", doc_path, None)
    assert succeeded == 1 and items[0]["type"] == "none"
    assert len(generator.calls) == 2 and "冷却" in capsys.readouterr().out


def test_throttling_slows_down_following_calls(doc_path):
    """触发过限流后其余调用放慢；持续无响应仍按通道不可用中止。"""
    generator = FakeGenerator([None, _response(_NONE), _response(_NONE), _response(_NONE)])
    items, succeeded = prc.draft_proposals(
        generator, [_change(), _change(cid="C-02")], "SYS", doc_path, None)
    assert succeeded == 2
    with pytest.raises(prc.LlmUnavailable):
        prc.draft_proposals(FakeGenerator([None] * 4), [_change(), _change(cid="C-02")], "SYS", doc_path, None)


# ---------------------------------------------------------------------------
# main 自动链：子进程形态（P1-1）与母本原子写（P1-2）
# ---------------------------------------------------------------------------

def _approved_proposal(tmp_path):
    proposal = tmp_path / "CP-test.json"
    proposal.write_text(json.dumps({"proposal_id": "CP-test", "items": [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "自动链测试条目", "source": "人工确认"}
    ]}, ensure_ascii=False), encoding="utf-8")
    return proposal


def test_auto_chain_subprocess_uses_dash_m(monkeypatch, tmp_path):
    """自动链子进程必须为 `-m src.scripts.*` 模块形态。

    根级 scripts/ 已随 scripts→src/scripts 整合（1586377）移除，路径式调用
    会静默执行不存在的脚本（returncode=2）→ audit 永远"失败"→ 合入被回滚。
    """
    captured = {}

    def fake_run(cmd, **kwargs):
        captured["cmd"] = list(cmd)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(arp.subprocess, "run", fake_run)
    ok, _ = arp.run_audit_strict(str(tmp_path / "doc.md"))
    assert ok is True
    assert captured["cmd"][1:3] == ["-m", "src.scripts.audit_rule_doc"]

    ok, _ = arp.run_maintain_rules()
    assert ok is True
    assert captured["cmd"][1:3] == ["-m", "src.scripts.maintain_rag"]


def test_run_audit_strict_spawns_real_module(tmp_path):
    """audit 子进程端到端必须真实调起模块并跑到报告输出，而非执行不存在的脚本。

    负向断言只认 "can't open file"：No such file or directory 会出现在
    CI 无数据源时交叉引用降级的合法告警文本里（data/*.json 经私有仓同步，
    CI 不存在），不能作"脚本不存在"的判据。
    """
    doc = tmp_path / "mini.md"
    doc.write_text("# 最小文档\n\n## 1. 测试\n\n内容\n", encoding="utf-8")
    _ok, out = arp.run_audit_strict(str(doc))
    assert "can't open file" not in out
    assert "元规则文档校验" in out  # audit 报告固定标题：子进程真实跑到了报告输出


def _spy_atomic_write(monkeypatch):
    """包装 atomic_write_text 记录调用路径（修复前该函数不存在于 arp，落回 no-op
    使 spy 断言失败复现，同时不阻断裸写路径的行为断言）。"""
    calls = []
    real = getattr(arp, "atomic_write_text", None)

    def spy(path, content):
        if real is not None:
            real(path, content)
        calls.append(str(path))

    monkeypatch.setattr(arp, "atomic_write_text", spy, raising=False)
    return calls


def test_main_merge_writes_doc_via_atomic_write(monkeypatch, tmp_path):
    """main 写回母本必须走 atomic_write_text（母本写保护约束，见 sync_rule_stats）。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    monkeypatch.setattr(arp.subprocess, "run",
                        lambda *a, **k: SimpleNamespace(returncode=0, stdout="", stderr=""))
    monkeypatch.setattr(arp, "append_changelog", lambda *a, **k: True)
    monkeypatch.setattr(arp, "archive_proposal", lambda *a: None)
    calls = _spy_atomic_write(monkeypatch)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal",
                                     str(_approved_proposal(tmp_path)),
                                     "--doc", str(doc), "--skip-maintain"])
    arp.main()

    assert "| 19 | 自动链测试条目 | 人工确认 |" in doc.read_text(encoding="utf-8")
    assert str(doc) in calls


def test_main_rolls_back_doc_atomically_when_audit_fails(monkeypatch, tmp_path):
    """合入后 audit 失败必须回滚母本原文，且回滚同样走原子写（前置校验通过、合入后才失败）。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    audits = iter([(True, ""), (False, "模拟校验失败")])
    monkeypatch.setattr(arp, "run_audit_strict", lambda _p: next(audits))
    monkeypatch.setattr(arp, "append_changelog", lambda *a, **k: True)
    monkeypatch.setattr(arp, "archive_proposal", lambda *a: None)
    calls = _spy_atomic_write(monkeypatch)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal",
                                     str(_approved_proposal(tmp_path)),
                                     "--doc", str(doc), "--skip-maintain"])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 1
    assert doc.read_text(encoding="utf-8") == DOC
    assert str(doc) in calls


def test_main_preflight_failure_writes_nothing(monkeypatch, tmp_path):
    """合入前置校验未过（母本既有问题，如数据段漂移）：退出码 2、文档一字未动。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    monkeypatch.setattr(arp, "run_audit_strict",
                        lambda _p: (False, "[WARN] 数据段一致性：8 处全自动差异"))
    calls = _spy_atomic_write(monkeypatch)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal",
                                     str(_approved_proposal(tmp_path)),
                                     "--doc", str(doc), "--skip-maintain"])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 2
    assert calls == []
    assert doc.read_text(encoding="utf-8") == DOC


def test_main_rollback_write_failure_exits_3(monkeypatch, tmp_path):
    """回滚写入失败：文档停在已合入状态，结束信号 3 与「已回滚（1）」区分。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    audits = iter([(True, ""), (False, "模拟校验失败")])
    monkeypatch.setattr(arp, "run_audit_strict", lambda _p: next(audits))
    real_write = arp.atomic_write_text
    writes = []

    def fail_second_write(path, content):
        writes.append(str(path))
        if len(writes) == 2:
            raise OSError("文档被占用")
        real_write(path, content)

    monkeypatch.setattr(arp, "atomic_write_text", fail_second_write)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal",
                                     str(_approved_proposal(tmp_path)),
                                     "--doc", str(doc), "--skip-maintain"])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 3
    assert "| 19 | 自动链测试条目 | 人工确认 |" in doc.read_text(encoding="utf-8")  # 停在已合入状态


def test_main_corpus_rebuild_failure_exits_4_after_archiving(monkeypatch, tmp_path):
    """文档已合入但语料重建失败：结束信号 4，批次照常记 changelog 与「已合入」标记。

    标记缺失时同一批已确认条目可被再次合入（FAQ 追加类重复落行）。
    """
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _approved_proposal(tmp_path)
    monkeypatch.setattr(arp, "run_audit_strict", lambda _p: (True, ""))
    monkeypatch.setattr(arp, "run_maintain_rules", lambda: (False, "❌ 执行失败：build_rule_doc_corpus.py"))
    monkeypatch.setattr(arp, "append_changelog", lambda *a, **k: changelog.append(a))
    changelog = []
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal", str(proposal),
                                     "--doc", str(doc)])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 4
    assert changelog and (tmp_path / "CP-test.json.merged").is_file()
    assert "| 19 | 自动链测试条目 | 人工确认 |" in doc.read_text(encoding="utf-8")


@pytest.mark.parametrize("step, error", [
    ("append_changelog", OSError("changelog 被占用")),
    ("archive_proposal", OSError("提案文件被占用")),
    ("append_changelog", KeyError("proposal_id")),  # 母本写入之后才炸的非 IO 异常同样不能漏
])
def test_main_bookkeeping_failure_exits_5_and_still_rebuilds_corpus(monkeypatch, tmp_path, capsys, step, error):
    """母本已合入后 changelog / 「已合入」标记写失败：结束信号 5（文档已合入，收尾未完成），
    不再带着 traceback 以 1 崩掉（1 的口径是「已回滚」）；语料重建照跑。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _approved_proposal(tmp_path)
    monkeypatch.setattr(arp, "run_audit_strict", lambda _p: (True, ""))
    maintain: list[int] = []
    monkeypatch.setattr(arp, "run_maintain_rules", lambda: maintain.append(1) or (True, ""))

    def fail(*_args):
        raise error

    # 真实的 append_changelog 会写进项目 docs/ 下的变更记录：出错的那一步抛异常，另一步只留空操作
    other = "archive_proposal" if step == "append_changelog" else "append_changelog"
    monkeypatch.setattr(arp, step, fail)
    monkeypatch.setattr(arp, other, lambda *_args, **_kwargs: None)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal", str(proposal), "--doc", str(doc)])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 5 and maintain == [1]
    assert "| 19 | 自动链测试条目 | 人工确认 |" in doc.read_text(encoding="utf-8")  # 文档停在已合入状态
    out = capsys.readouterr().out
    assert "文档已合入 1 项" in out and "请勿再次合入" in out


def test_main_bookkeeping_and_corpus_failure_still_exits_5(monkeypatch, tmp_path, capsys):
    """收尾没写成功、语料重建也失败：仍以 5 收尾（「请勿再次合入」比「去重建语料」更不能漏），两处原因都写进输出。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _approved_proposal(tmp_path)
    monkeypatch.setattr(arp, "run_audit_strict", lambda _p: (True, ""))
    monkeypatch.setattr(arp, "run_maintain_rules", lambda: (False, "语料构建失败明细"))

    def fail(*_args):
        raise OSError("changelog 被占用")

    monkeypatch.setattr(arp, "append_changelog", fail)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal", str(proposal), "--doc", str(doc)])
    with pytest.raises(SystemExit) as exc:
        arp.main()

    assert exc.value.code == 5
    out = capsys.readouterr().out
    assert "changelog 追加没写成功" in out and "元规则语料重建失败" in out and "语料构建失败明细" in out


# ---------------------------------------------------------------------------
# 重复合入防护：条目「已合入」标记 + 追加前查重
# ---------------------------------------------------------------------------

def _write_proposal(tmp_path, items):
    proposal = tmp_path / "CP-merge.json"
    proposal.write_text(json.dumps({"proposal_id": "CP-merge", "items": items}, ensure_ascii=False),
                        encoding="utf-8")
    return proposal


def _items_of(proposal):
    return json.loads(proposal.read_text(encoding="utf-8"))["items"]


def _merge_main(monkeypatch, proposal, doc):
    """跑一次合入 main（跳过真实 audit 与语料重建；changelog 不落项目目录）。"""
    monkeypatch.setattr(arp, "append_changelog", lambda *a, **k: None)
    monkeypatch.setattr("sys.argv", ["apply_rule_proposal", "--proposal", str(proposal),
                                     "--doc", str(doc), "--skip-audit", "--skip-maintain"])
    try:
        arp.main()
    except SystemExit as exc:
        assert exc.code == 0, exc.code  # 「无可合入」以 0 结束；其余退出码都是失败


def test_main_second_merge_writes_nothing_and_marks_items(monkeypatch, tmp_path, capsys):
    """合入成功后条目原位记 merged_at：同一批次再合一次不再写入（此前追加类会重复落行）。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _write_proposal(tmp_path, [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved", "suggested_text": "裁定甲"},
        {"id": "P-02", "type": "term_new", "target": "1.1", "status": "approved",
         "suggested_text": "| 新牌型 | 定义 | 人工确认 |"},
    ])

    _merge_main(monkeypatch, proposal, doc)

    merged_doc = doc.read_text(encoding="utf-8")
    assert "已合入 2 项" in capsys.readouterr().out
    assert merged_doc.count("| 19 | 裁定甲 |") == 1
    assert merged_doc.count("| 新牌型 | 定义 | 人工确认 |") == 1
    assert all(item.get("merged_at") for item in _items_of(proposal))

    _merge_main(monkeypatch, proposal, doc)

    assert "无可合入" in capsys.readouterr().out
    assert doc.read_text(encoding="utf-8") == merged_doc


def test_main_partial_merge_then_newly_approved_only_writes_new_items(monkeypatch, tmp_path, capsys):
    """先合 2 条、再审过 1 条合第二次：只写新通过的那条，前两条不再写一遍。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _write_proposal(tmp_path, [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved", "suggested_text": "裁定甲"},
        {"id": "P-02", "type": "faq_new", "target": "5.2", "status": "approved", "suggested_text": "裁定乙"},
        {"id": "P-03", "type": "faq_new", "target": "5.2", "status": "pending", "suggested_text": "裁定丙"},
    ])
    _merge_main(monkeypatch, proposal, doc)
    assert "已合入 2 项" in capsys.readouterr().out

    items = _items_of(proposal)
    items[2]["status"] = "approved"  # 同界面审阅写回：只改状态，前两条的标记原样保留
    proposal.write_text(json.dumps({"proposal_id": "CP-merge", "items": items}, ensure_ascii=False),
                        encoding="utf-8")

    _merge_main(monkeypatch, proposal, doc)

    merged_doc = doc.read_text(encoding="utf-8")
    assert "已合入 1 项" in capsys.readouterr().out
    assert (merged_doc.count("裁定甲"), merged_doc.count("裁定乙"), merged_doc.count("裁定丙")) == (1, 1, 1)
    assert all(item.get("merged_at") for item in _items_of(proposal))


def test_apply_proposal_dedups_identical_append_drafts():
    """同文草案（同一裁定 / 同一表格行 / 同一标题的小节出现多次）只落一行，其余记为已在文档中。"""
    proposal = {"items": [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "裁定甲", "source": "数据统计"},
        {"id": "P-02", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "裁定甲", "source": "人工确认"},
        {"id": "P-03", "type": "term_new", "target": "1.1", "status": "approved",
         "suggested_text": "| 新牌型 | 定义 | 来源 |"},
        {"id": "P-04", "type": "term_new", "target": "1.1", "status": "approved",
         "suggested_text": "| 新牌型 | 定义 | 来源 |"},
        {"id": "P-05", "type": "section_new", "target": "4", "status": "approved",
         "suggested_text": "### 4.11 新机制\n\n- 描述"},
        {"id": "P-06", "type": "section_new", "target": "4", "status": "approved",
         "suggested_text": "### 4.11 新机制\n\n- 另一种说法"},
    ]}

    new_text, applied, present, errors = arp.apply_proposal(DOC, proposal)

    assert (applied, present, errors) == (["P-01", "P-03", "P-05"], ["P-02", "P-04", "P-06"], [])
    assert new_text.count("裁定甲") == 1
    assert new_text.count("| 新牌型 | 定义 | 来源 |") == 1
    assert new_text.count("### 4.11 新机制") == 1


def test_apply_proposal_treats_already_landed_items_as_present():
    """条目没有「已合入」标记、内容却早已在文档里（标记机制上线前合入的批次）：不写、不算错，
    记为已在文档中——原位修订类同样认（此前重跑会报「找不到原行」「未产生任何修改」）。"""
    proposal = {"items": [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "新获得的技能是全新技能"},
        {"id": "P-02", "type": "faq_revise", "target": "faq_018", "status": "revised",
         "suggested_text": "增益效果在下个出牌阶段开始时才生效"},
        {"id": "P-03", "type": "row_revise", "status": "approved",
         "old_text": "| 行动牌 | 旧内容 | 已确认 |",
         "suggested_text": "| 行动牌 | 杀、闪避、蟠桃、怒气、易 | 已确认 |"},
    ]}

    new_text, applied, present, errors = arp.apply_proposal(DOC, proposal)

    assert (new_text, applied, errors) == (DOC, [], [])
    assert present == ["P-01", "P-02", "P-03"]


def test_main_nothing_to_write_only_marks_items(monkeypatch, tmp_path, capsys):
    """全部条目都已在文档里：母本一字不动、不跑校验与语料重建，只补条目标记与整批标记。"""
    doc = tmp_path / "doc.md"
    doc.write_text(DOC, encoding="utf-8")
    proposal = _write_proposal(tmp_path, [
        {"id": "P-01", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "新获得的技能是全新技能"},
        {"id": "P-02", "type": "row_revise", "status": "approved",
         "old_text": "| 行动牌 | 旧内容 | 已确认 |",
         "suggested_text": "| 行动牌 | 杀、闪避、蟠桃、怒气、易 | 已确认 |"},
    ])
    monkeypatch.setattr(arp, "run_audit_strict",
                        lambda _p: pytest.fail("母本未改动，不应跑校验"))
    monkeypatch.setattr(arp, "run_maintain_rules", lambda: pytest.fail("母本未改动，不应重建语料"))
    writes = _spy_atomic_write(monkeypatch)

    _merge_main(monkeypatch, proposal, doc)

    assert "无需写入：2 条已在文档中，已标记为已合入" in capsys.readouterr().out
    assert writes == [] and doc.read_text(encoding="utf-8") == DOC
    assert all(item.get("merged_at") for item in _items_of(proposal))
    assert (tmp_path / "CP-merge.json.merged").is_file()


def test_non_merge_types_skipped_even_when_approved():
    """无需动母本 / 修订指引 / 判定失败的条目即使被确认也不落文档（旧行为报"未知类型"整单失败）。"""
    proposal = {"items": [
        {"id": "P-01", "type": "none", "status": "approved"},
        {"id": "P-02", "type": "revise_manual", "target": "faq_017", "status": "approved",
         "suggested_text": "建议改成"},
        {"id": "P-03", "type": "triage_failed", "status": "approved"},
        {"id": "P-04", "type": "faq_new", "target": "5.2", "status": "approved",
         "suggested_text": "真实草案", "source": "人工确认"},
    ]}
    new_text, applied, _present, errors = arp.apply_proposal(DOC, proposal)
    assert applied == ["P-04"]
    assert errors == []
    assert "| 19 | 真实草案 | 人工确认 |" in new_text
    assert "建议改成" not in new_text


def test_append_changelog_writes_atomically_and_appends(monkeypatch, tmp_path):
    """changelog 追加只增不删且必须原子写（对齐 sync_rule_stats.append_changelog）。"""
    changelog = tmp_path / "changelog.md"
    changelog.write_text(
        "| 日期 | 段 | 动作 | 摘要 | 来源 | 状态 |\n|---|---|---|---|---|---|\n",
        encoding="utf-8")
    calls = _spy_atomic_write(monkeypatch)

    merged = arp.append_changelog({"proposal_id": "CP-test"}, ["P-01"], [],
                                  changelog_path=str(changelog))

    assert merged is not False  # applied 非空即走过追加路径（返回值本身无人消费）
    text = changelog.read_text(encoding="utf-8")
    assert "| 日期 |" in text and "CP-test" in text and "P-01" in text
    assert calls == [str(changelog)]

# ---------------------------------------------------------------------------
# 分诊脚本 main：基线推进、通道不可用、回放模式、md 不含技能原文
# ---------------------------------------------------------------------------

from src.business.rag import rule_doc_triage_service as ts  # noqa: E402

_SKILL_TEXT = "每轮开始时，你查看士族牌堆顶的5张牌，并且选择获得其中2张牌。"


def _dump(path, payload):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload if isinstance(payload, str)
                    else json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _triage_root(tmp_path, monkeypatch):
    """临时项目根：最新写前快照为旧基线，当前数据含 1 个技能变更 + 1 个新增武将。"""
    old_hero = {"id": 1, "name": "X", "skills": [
        {"name": "技能甲", "description": "旧描述", "settlement": "旧结算"}]}
    new_heroes = [
        {"id": 1, "name": "X", "last_updated": "2026-12-13", "skills": [
            {"name": "技能甲", "description": "新描述", "settlement": "新结算"}]},
        {"id": 2, "name": "王弘", "skills": [
            {"name": "琅琊王氏", "description": _SKILL_TEXT, "settlement": "牌堆独立"}]},
    ]
    root = tmp_path / "proj"
    _dump(root / "data" / "backups" / "heroes-20261213-225359-153445.json", [old_hero])
    _dump(root / "data" / "heroes.json", new_heroes)
    _dump(root / "replay" / "old" / "heroes.json", [old_hero])
    _dump(root / "replay" / "new" / "heroes.json", new_heroes)
    doc = root / "docs" / "元规则整理-完整版.md"
    _dump(doc, DOC)
    out_dir = root / "docs" / "archive" / "proposals"
    monkeypatch.setattr(prc, "ROOT", root)
    monkeypatch.setattr(prc, "DEFAULT_DOC", str(doc))
    monkeypatch.setattr(prc, "DEFAULT_PROPOSAL_DIR", str(out_dir))
    monkeypatch.setattr(prc, "setup_stdout", lambda: None)
    monkeypatch.setattr(prc, "install_crash_logger", lambda _name: lambda: None)
    return root, out_dir


def test_main_no_api_profile_exits_3_without_touching_baseline(tmp_path, monkeypatch):
    """未配置档案：退出码 3、不写提案、不推进基线（不会把未判定的变更记成已分诊）。"""
    root, out_dir = _triage_root(tmp_path, monkeypatch)
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: None)
    monkeypatch.setattr("sys.argv", ["propose_rule_changes"])
    with pytest.raises(SystemExit) as exc:
        prc.main()
    assert exc.value.code == prc.EXIT_LLM_UNAVAILABLE
    assert not out_dir.exists()
    assert not (root / ts.BASELINE_PATH).exists()


def test_main_all_calls_failed_writes_nothing(tmp_path, monkeypatch):
    """开头判定全部失败：视为通道不可用，不生成全是占位条目的提案单。"""
    root, out_dir = _triage_root(tmp_path, monkeypatch)
    generator = FakeGenerator([RuntimeError("401")] * 4)
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    monkeypatch.setattr("sys.argv", ["propose_rule_changes"])
    with pytest.raises(SystemExit) as exc:
        prc.main()
    assert exc.value.code == prc.EXIT_LLM_UNAVAILABLE
    assert not out_dir.exists()
    assert not (root / ts.BASELINE_PATH).exists()


def test_main_success_writes_proposal_and_advances_baseline(tmp_path, monkeypatch):
    root, out_dir = _triage_root(tmp_path, monkeypatch)
    generator = FakeGenerator([_response(_NONE), _response(_NONE)])
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    monkeypatch.setattr("sys.argv", ["propose_rule_changes"])
    prc.main()

    json_files = sorted(out_dir.glob("CP-*.json"))
    assert len(json_files) == 1
    proposal = json.loads(json_files[0].read_text(encoding="utf-8"))
    assert proposal["triage"]["baseline"].startswith("最新写前快照")  # 首次分诊回落到写前快照
    assert proposal["triage"]["changes"] == 2 and proposal["triage"]["none"] == 2
    assert (root / ts.BASELINE_PATH).read_bytes() == (root / "data" / "heroes.json").read_bytes()

    # 再次分诊：基线已推进到当前数据，无新变更、不再调用 LLM、不再生成提案
    prc.main()
    assert len(list(out_dir.glob("CP-*.json"))) == 1
    assert len(generator.calls) == 2


def test_main_md_never_contains_skill_text(tmp_path, monkeypatch):
    """入库的 md 只放变更摘要与草案文本；技能原文只进被 .gitignore 忽略的 json。"""
    _root, out_dir = _triage_root(tmp_path, monkeypatch)
    generator = FakeGenerator([_response(_NONE), _response({
        "verdict": "mechanism", "rationale": "新区域",
        "drafts": [{"type": "faq_new", "target": "5.2", "text": "士族牌堆为全场共用区域",
                    "source": "武将 王弘"}]})])
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    monkeypatch.setattr("sys.argv", ["propose_rule_changes"])
    prc.main()

    data = json.loads(next(out_dir.glob("CP-*.json")).read_text(encoding="utf-8"))
    md = next(out_dir.glob("CP-*.md")).read_text(encoding="utf-8")
    assert _SKILL_TEXT in json.dumps(data, ensure_ascii=False)
    assert _SKILL_TEXT not in md and "旧描述" not in md and "新结算" not in md
    assert "士族牌堆为全场共用区域" in md            # 草案文本仍进 md
    assert "王弘：新增武将（1 个技能）" in md        # 清单只有摘要
    assert "1 条建议处理（P-02）" in md              # 汇总条进 md 头部


def test_main_replay_dirs_do_not_advance_baseline(tmp_path, monkeypatch):
    """回放历史周（显式指定目录）：产物落指定目录，真实分诊基线不动。"""
    root, out_dir = _triage_root(tmp_path, monkeypatch)
    generator = FakeGenerator([_response(_NONE), _response(_NONE)])
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    replay_out = tmp_path / "replay_out"
    monkeypatch.setattr("sys.argv", [
        "propose_rule_changes", "--old-dir", str(root / "replay" / "old"),
        "--new-dir", str(root / "replay" / "new"), "--out-dir", str(replay_out)])
    prc.main()
    assert len(list(replay_out.glob("CP-*.json"))) == 1
    assert not out_dir.exists()
    assert not (root / ts.BASELINE_PATH).exists()
