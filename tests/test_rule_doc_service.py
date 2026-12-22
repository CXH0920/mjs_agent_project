# -*- coding: utf-8 -*-
"""元规则维护服务测试：audit 解析、sync 差异解析、提案/疑难、FAQ 评估集。"""

import json
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from src.business.rag import rule_doc_service as rds  # noqa: E402
from src.scripts import eval_rule_faqs as erf  # noqa: E402


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        path.write_text(payload, encoding="utf-8")
    else:
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def test_parse_audit_output():
    text = """[ERROR] L1 解析丢弃
[WARN] 数据段一致性：2 处全自动差异
[INFO] 数据段候选：1 处
汇总：ERROR 1 / WARN 1 / INFO 1"""
    issues = rds.parse_audit_output(text)
    counts = rds.audit_issue_counts(issues)
    assert counts == {"ERROR": 1, "WARN": 1, "INFO": 1}
    assert any(i["level"] == "SUMMARY" for i in issues)


def test_parse_sync_diff(tmp_path):
    payload = [{"section": "0.2", "line_no": 29, "kind": "full",
                "old": "| 武将数 | 171 |", "new": "| 武将数 | 172 |", "message": "m"}]
    path = tmp_path / "diff.json"
    _write(path, payload)
    diffs = rds.parse_sync_diff(path)
    assert diffs[0]["section"] == "0.2"
    assert diffs[0]["kind"] == "full"


def test_list_proposals(tmp_path):
    d = tmp_path / "docs" / "archive" / "proposals"
    _write(d / "CP-2026-08-16-01.json",
           {"proposal_id": "CP-2026-08-16-01", "created_at": "2026-08-16",
            "items": [{"id": "P-01", "status": "approved"}, {"id": "P-02", "status": "rejected"}]})
    props = rds.list_proposals(tmp_path)
    assert len(props) == 1
    assert props[0]["approved"] == 1
    assert props[0]["rejected"] == 1


def test_confirmed_diff_path(tmp_path):
    # 运行时状态文件落在 src/scripts/（脚本迁移后的既有落点，.gitignore 已覆盖）
    assert rds.sync_json_path(tmp_path) == tmp_path / "src" / "scripts" / ".sync_rule_stats_report.json"
    assert rds.confirmed_diff_path(tmp_path) == tmp_path / "src" / "scripts" / ".sync_confirmed_diffs.json"


def _write_proposal(tmp_path) -> Path:
    path = tmp_path / "docs" / "archive" / "proposals" / "CP-2026-08-16-01.json"
    _write(path, {
        "proposal_id": "CP-2026-08-16-01",
        "items": [
            {"id": "P-01", "type": "faq_new", "target": "5.2", "suggested_text": "原文本",
             "status": "pending", "edited_text": None},
        ],
    })
    return path


def test_update_proposal_item_statuses(tmp_path):
    path = _write_proposal(tmp_path)
    rds.update_proposal_item(tmp_path, str(path), "P-01", "approved")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["items"][0]["status"] == "approved"
    # revised + edited_text
    rds.update_proposal_item(tmp_path, str(path), "P-01", "revised", "修改后文本")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["items"][0]["status"] == "revised"
    assert data["items"][0]["edited_text"] == "修改后文本"
    # rejected
    rds.update_proposal_item(tmp_path, str(path), "P-01", "rejected")
    data = json.loads(path.read_text(encoding="utf-8"))
    assert data["items"][0]["status"] == "rejected"


def test_update_proposal_item_rejects_invalid(tmp_path):
    path = _write_proposal(tmp_path)
    before = path.read_text(encoding="utf-8")
    with pytest.raises(ValueError):
        rds.update_proposal_item(tmp_path, str(path), "P-01", "approved-typo")
    with pytest.raises(ValueError):
        rds.update_proposal_item(tmp_path, str(path), "P-99", "approved")
    assert path.read_text(encoding="utf-8") == before  # 拒绝时文件不变


def test_update_proposal_item_no_tmp_residue(tmp_path):
    path = _write_proposal(tmp_path)
    rds.update_proposal_item(tmp_path, str(path), "P-01", "approved")
    assert not path.with_name(path.name + ".tmp").exists()


def test_add_pending_and_to_proposal(tmp_path):
    rds.add_pending(tmp_path, "组合结算盲点", "张华+主父偃", "实战")
    items = rds.load_pending(tmp_path)
    assert items[0]["description"] == "组合结算盲点"
    path = rds.pending_to_proposal(tmp_path, items[0]["id"])
    proposal = json.loads(Path(path).read_text(encoding="utf-8"))
    assert proposal["items"][0]["type"] == "faq_new"
    assert proposal["items"][0]["suggested_text"] == "组合结算盲点"
    assert rds.load_pending(tmp_path)[0]["status"] == "proposed"


def test_to_proposal_rejects_already_converted_and_keeps_proposal(tmp_path):
    """已转过的疑难不能再转：同日再转会覆盖同名提案文件，把已写回的审阅结论一并抹掉。"""
    rds.add_pending(tmp_path, "组合结算盲点", "张华+主父偃", "实战")
    path = rds.pending_to_proposal(tmp_path, 1)
    reviewed = json.loads(Path(path).read_text(encoding="utf-8"))
    reviewed["items"][0]["status"] = "approved"  # 审阅结论已写回提案
    Path(path).write_text(json.dumps(reviewed, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError):
        rds.pending_to_proposal(tmp_path, 1)

    assert json.loads(Path(path).read_text(encoding="utf-8"))["items"][0]["status"] == "approved"


def _write_doc(tmp_path) -> Path:
    doc = tmp_path / "元规则整理-完整版.md"
    _write(doc, """### 5.2 武将类裁定（15 条）
| # | 裁定 | 来源 |
|---|---|---|
| 60 | 武器攻击范围：龙舌弓5/惊羽弓5 | 装备属性表 |
| 61 | 限定技=本局限1次，描述以"限定，"开头（31个技能） | 数据统计 |
| 62 | 特殊机制（专属牌22/战法牌20） | 数据统计 |
""")
    return doc


def test_doc_target_line_faq(tmp_path):
    doc = _write_doc(tmp_path)
    item = {"type": "faq_revise", "target": "faq_61", "suggested_text": "x"}
    assert rds.doc_target_line(doc, item).startswith("| 61 |")


def test_doc_target_line_accepts_zero_padded_faq_no(tmp_path):
    """faq_061 与 faq_61 指同一行：校验和合入都按整数处理，取证定位不能拿原串去匹配——
    否则审阅窗口显示「未找到目标行：文档可能已变化」而合入却正常。"""
    doc = _write_doc(tmp_path)
    item = {"type": "faq_revise", "target": "faq_061", "suggested_text": "x"}
    assert rds.doc_target_line(doc, item).startswith("| 61 |")
    assert "| 61 |" in rds.doc_section_context(doc, "faq_061")


def test_doc_target_line_row_revise(tmp_path):
    doc = _write_doc(tmp_path)
    old = "| 61 | 限定技=本局限1次，描述以\"限定，\"开头（31个技能） | 数据统计 |"
    item = {"type": "row_revise", "target": "5.2", "old_text": old}
    assert rds.doc_target_line(doc, item) == old


def test_doc_target_line_not_found(tmp_path):
    doc = _write_doc(tmp_path)
    assert rds.doc_target_line(doc, {"type": "faq_revise", "target": "faq_999"}) is None
    assert rds.doc_target_line(tmp_path / "不存在.md", {"type": "faq_revise", "target": "faq_61"}) is None


def test_doc_section_context(tmp_path):
    doc = _write_doc(tmp_path)
    ctx = rds.doc_section_context(doc, "faq_61")
    assert ctx is not None
    assert "| 60 |" in ctx and "| 62 |" in ctx  # 目标行 ± 上下文
    ctx_sec = rds.doc_section_context(doc, "5.2")
    assert "### 5.2" in ctx_sec
    assert rds.doc_section_context(doc, "9.9") is None


def test_doc_line_at(tmp_path):
    doc = _write_doc(tmp_path)
    assert rds.doc_line_at(doc, 3).startswith("| 60 |")
    assert rds.doc_line_at(doc, 999) is None
    assert rds.doc_line_at(tmp_path / "不存在.md", 0) is None


def test_doc_context_around(tmp_path):
    doc = _write_doc(tmp_path)
    ctx = rds.doc_context_around(doc, 3)
    assert "| 60 |" in ctx and "| 62 |" in ctx
    assert rds.doc_context_around(doc, 0).startswith("### 5.2")  # 越界自动裁剪
    assert rds.doc_context_around(doc, 999) is None


class FakeRetriever:
    def _vector_search(self, query, where=None, n=30):
        if "只有打出的杀" in query:
            return [{"block_id": "faq_001"}, {"block_id": "faq_999"}]
        return [{"block_id": "faq_002"}, {"block_id": "faq_999"}]


def test_eval_generate_and_run(tmp_path):
    faq_path = tmp_path / "FAQ裁定块.json"
    _write(faq_path, [
        {"block_id": "faq_001", "faq_no": 1, "ruling": "只有打出的杀有目标才执行伤害"},
        {"block_id": "faq_002", "faq_no": 2, "ruling": "响应效果的杀不造成伤害"},
    ])
    ds_path = tmp_path / "rule_faq_eval.json"
    ds = erf.generate_dataset(faq_path, ds_path, version="t")
    assert len(ds["items"]) == 2
    report = erf.run_eval(ds, FakeRetriever(), top_k=2)
    assert report["passed"] == 2
    assert report["hit_rate"] == 1.0

def test_doc_lines_cache_invalidates_on_file_change(tmp_path) -> None:
    """mtime 缓存失效：文件变更后下次读取返回新内容（第 9 批审查 P3-4）。"""
    rds._DOC_LINES_CACHE.clear()
    doc = tmp_path / "doc.md"
    doc.write_text("旧内容\n", encoding="utf-8")

    assert rds._doc_lines(doc) == ["旧内容"]
    doc.write_text("新内容\n更多\n", encoding="utf-8")
    stamp = doc.stat().st_mtime
    os.utime(doc, (stamp + 10, stamp + 10))  # Windows 同 tick 写入 mtime 不变，强制失效
    assert rds._doc_lines(doc) == ["新内容", "更多"]
    rds._DOC_LINES_CACHE.clear()


def test_doc_lines_cache_hit_returns_same_object_without_reread(tmp_path) -> None:
    rds._DOC_LINES_CACHE.clear()
    doc = tmp_path / "doc.md"
    doc.write_text("内容\n", encoding="utf-8")

    first = rds._doc_lines(doc)

    assert rds._doc_lines(doc) is first  # 命中缓存：同一列表对象，零重读
    rds._DOC_LINES_CACHE.clear()


def test_doc_lines_non_utf8_returns_none(tmp_path) -> None:
    """GBK 等错编码文件：读侧按不可读降级返回 None，不抛 UnicodeDecodeError。"""
    rds._DOC_LINES_CACHE.clear()
    doc = tmp_path / "gbk.md"
    doc.write_bytes("中文内容".encode("gbk"))

    assert rds._doc_lines(doc) is None
    rds._DOC_LINES_CACHE.clear()


# ---------------------------------------------------------------------------
# 母本落位位置与提案项校验（起草前置校验与确认对话框共用）
# ---------------------------------------------------------------------------

_DOC_FULL = """# 元规则整理（完整版）

## 0. 游戏体系总览

### 0.3 区域清单（统一）
| 区域 | 说明 | 来源 |
|---|---|---|
| 手牌区 | 角色手中的牌 | 卡牌 53 |

## 1. 术语表

### 1.3 状态定义
| 状态 | 定义/要点 | 来源 |
|---|---|---|
| 流血 | 回合结束时失去1点体力 | 朱亥 |

## 3. 时机系统

### 3.5 次数限制体系
| 限制 | 含义 | 示例 |
|---|---|---|
| 每回合限1次 | 每个回合限1次 | 甲 |

## 4. 通用结算原则

### 4.1 打出杀 vs 使用杀
1. 所有"打出杀"都是打出杀

## 5. 常见裁定汇总（FAQ 语料）

### 5.1 卡牌类裁定
| # | 裁定 | 来源 |
|---|---|---|
| 1 | 只有打出的杀有目标才执行伤害 | 卡牌 8 |

### 5.2 武将类裁定
| # | 裁定 | 来源 |
|---|---|---|
| 17 | 新获得的技能是全新技能 | 王元姬躬执纺绩 |
"""


@pytest.fixture
def full_doc(tmp_path):
    path = tmp_path / "元规则整理-完整版.md"
    _write(path, _DOC_FULL)
    return path


def test_doc_target_catalog(full_doc):
    catalog = rds.doc_target_catalog(full_doc)
    assert catalog["0.3"]["columns"] == ["区域", "说明", "来源"]
    assert catalog["5.2"] == {"title": "5.2 武将类裁定", "columns": ["#", "裁定", "来源"]}
    # 章级条目：范围内最后一张表的表头；只有小节没有表的章为 None
    assert catalog["4"]["columns"] is None
    assert set(catalog) == {"0", "0.3", "1", "1.3", "3", "3.5", "4", "4.1", "5", "5.1", "5.2"}


def test_doc_faq_rulings_and_table_first_cells(full_doc):
    assert rds.doc_faq_rulings(full_doc) == {
        1: "只有打出的杀有目标才执行伤害", 17: "新获得的技能是全新技能"}
    assert rds.doc_table_first_cells(full_doc, "1.3") == ["流血"]
    assert rds.doc_table_first_cells(full_doc, "9.9") == []


@pytest.mark.parametrize("item, expected", [
    ({"type": "none", "target": "-", "suggested_text": ""}, None),
    ({"type": "none", "target": "-", "suggested_text": "任意"}, None),
    ({"type": "triage_failed", "target": "-", "suggested_text": "x"}, "判定失败的条目需先改判类型，或直接驳回"),
    ({"type": "bogus", "target": "-", "suggested_text": "x"}, "未知类型：bogus"),
    ({"type": "faq_new", "target": "5.2", "suggested_text": ""}, "缺少合入文本"),
    ({"type": "faq_new", "target": "5.2", "suggested_text": "含|竖线"}, "裁定文本含竖线会破坏表格行"),
    ({"type": "faq_new", "target": "5.2", "suggested_text": "士族牌堆为全场共用区域"}, None),
    ({"type": "faq_new", "target": "1.3", "suggested_text": "不是 FAQ 表"}, "目标位置 1.3 不是 FAQ 表（应为 5.1 或 5.2）"),
    ({"type": "faq_new", "target": "5.2", "suggested_text": "新获得的技能是全新技能"}, "与既有 FAQ 裁定重复"),
    ({"type": "faq_revise", "target": "faq_017", "suggested_text": "修订后"}, None),
    ({"type": "faq_revise", "target": "faq_999", "suggested_text": "修订后"}, "目标 faq_999 不是既有 FAQ（应为 faq_编号）"),
    ({"type": "term_new", "target": "1.3", "suggested_text": "| 士族 | 定义 | 来源 |"}, None),
    ({"type": "term_new", "target": "1.3", "suggested_text": "士族 | 定义 | 来源"}, "需为完整表格行（以 | 开头和结尾）"),
    ({"type": "term_new", "target": "1.3", "suggested_text": "| 士族 | 两列 |"},
     "列数 2 与目标表不一致（该表 3 列：状态 | 定义/要点 | 来源）"),
    ({"type": "term_new", "target": "1.3", "suggested_text": "| 流血 | 重复定义 | x |"}, "「流血」在 1.3 已存在，应走修订流程"),
    ({"type": "term_new", "target": "9.9", "suggested_text": "| a | b | c |"}, "找不到目标章节 9.9，或该章节没有可追加的表格"),
    # 回放实测：LLM 把新的限次口径追加到 3.5（sync_rule_stats 维护的统计表）
    ({"type": "term_new", "target": "3.5", "suggested_text": "| 每个字数限1次 | 按牌名字数记录 | 武将 X |"},
     "3.5 是 sync_rule_stats 自动同步的数据统计段，不能手工追加表格行"),
    ({"type": "row_revise", "target": "3.5", "suggested_text": "| 每回合限1次 | 改 | 乙 |"},
     "3.5 是 sync_rule_stats 自动同步的数据统计段，不能手工追加表格行"),
    ({"type": "section_new", "target": "4", "suggested_text": "### 4.2 新机制\n\n- 说明"}, None),
    ({"type": "section_new", "target": "9", "suggested_text": "### 9.1 x"}, "找不到目标章 9"),
    ({"type": "revise_manual", "target": "faq_017", "suggested_text": "建议改成"}, None),
    ({"type": "revise_manual", "target": "1.3", "suggested_text": "流血定义需补充"}, None),
    ({"type": "revise_manual", "target": "faq_999", "suggested_text": "x"}, "目标 faq_999 不存在（需为 faq_编号 或小节号）"),
])
def test_validate_proposal_item(full_doc, item, expected):
    assert rds.validate_proposal_item(item, full_doc) == expected


def test_stats_sections_match_sync_rule_stats():
    """漂移守护：sync_rule_stats 接管的小节集合变化时，提案校验的禁落集合必须同步
    （5.2 仅数据类 FAQ 行受管，裁定行仍可手工追加，故排除）。"""
    from src.scripts import sync_rule_stats
    assert set(sync_rule_stats.SECTION_NAMES) - {"5.2"} == rds.STATS_SECTIONS


def test_validate_proposal_item_without_doc_only_checks_text():
    """无文档上下文（doc_path=None）：只做不依赖文档的文本检查。"""
    assert rds.validate_proposal_item({"type": "faq_new", "suggested_text": "x"}) is None
    assert rds.validate_proposal_item({"type": "faq_new", "suggested_text": ""}) == "缺少合入文本"
    assert rds.validate_proposal_item({"type": "term_new", "suggested_text": "| a | b |"}) is None


def test_validate_proposal_item_source_cross_reference(full_doc):
    """来源引用未知武将/技能 → 拦截：来源须可追溯到现有武将/技能（母本来源列规范 §4.3）。
    匹配口径与 audit 交叉引用一致（前缀命中即通过，数字开头不校验）。"""
    item = {"type": "faq_new", "target": "5.2", "suggested_text": "新裁定", "source": "武将 王弘"}
    assert rds.validate_proposal_item(item, full_doc, {"华佗"}) == (
        "来源引用未知武将/技能「王弘」（母本要求来源可追溯到现有武将/技能）")
    assert rds.validate_proposal_item(item, full_doc, {"华佗", "王弘"}) is None
    assert rds.validate_proposal_item(dict(item, source="公告 2026-12-09"), full_doc, {"华佗"}) is None
    # 与 audit 口径一致：以数字开头的引用（版本号等）不校验
    assert rds.validate_proposal_item(dict(item, source="武将 2"), full_doc, {"华佗"}) is None
    # 未提供名单（界面确认场景）时不做交叉引用，交给合入后的 audit 兜底
    assert rds.validate_proposal_item(item, full_doc) is None


def test_list_proposals_counts_none_separately(tmp_path):
    d = tmp_path / "docs" / "archive" / "proposals"
    _write(d / "CP-2026-12-16-01.json", {"items": [
        {"id": "P-01", "type": "none", "status": "pending"},
        {"id": "P-02", "type": "faq_new", "status": "pending"},
        {"id": "P-03", "type": "none", "status": "approved"}]})
    props = rds.list_proposals(tmp_path)
    assert (props[0]["total"], props[0]["none"], props[0]["approved"]) == (3, 2, 1)
    assert props[0]["pending"] == 1  # 需人工处置且尚未处置：none 条目不算待办
    assert props[0]["merged"] is False  # 合入器回写的 .merged 标记：原文件保留、不算新提案
    _write(d / "CP-2026-12-16-01.json.merged", {"merged_at": "2026-12-17 10:00:00"})
    assert rds.list_proposals(tmp_path)[0]["merged"] is True
    # 旧提案里 none 条目被驳回：按条目计数仍是 0（旧公式「总数 − none − approved − rejected」重复扣减得 −1）
    _write(d / "CP-2026-12-15-01.json", {"items": [{"id": "P-01", "type": "none", "status": "rejected"}]})
    assert rds.list_proposals(tmp_path)[1]["pending"] == 0


def test_update_proposal_item_reclassifies_type_and_target(tmp_path):
    path = _write_proposal(tmp_path)
    rds.update_proposal_item(tmp_path, path, "P-01", "approved", "新裁定", "faq_new", "5.2")
    item = json.loads(path.read_text(encoding="utf-8"))["items"][0]
    assert (item["type"], item["target"], item["status"], item["edited_text"]) == (
        "faq_new", "5.2", "approved", "新裁定")
    # 未传 new_type/new_target 时保持原值
    rds.update_proposal_item(tmp_path, path, "P-01", "rejected")
    item = json.loads(path.read_text(encoding="utf-8"))["items"][0]
    assert (item["type"], item["target"], item["status"]) == ("faq_new", "5.2", "rejected")
