# -*- coding: utf-8 -*-
"""元规则分诊服务测试：分诊基线回落与推进、武将变更粒度与证据、欠账统计、提案汇总。"""

from __future__ import annotations

import json
import logging
from pathlib import Path

from src.business.rag import rule_doc_triage_service as ts


def _hero(hero_id, name, skills, **fields):
    hero = {"id": hero_id, "name": name, "faction": "汉", "max_hp": 4, "max_hand": 5, "skills": skills}
    hero.update(fields)
    return hero


def _skill(name, description="描述", settlement="结算"):
    return {"name": name, "description": description, "settlement": settlement}


def _write(path: Path, payload) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False),
                    encoding="utf-8")


# ---------------------------------------------------------------------------
# 结构化武将变更
# ---------------------------------------------------------------------------

def test_collect_changes_granularity_and_evidence():
    old = [_hero(1, "甲", [_skill("技一", "旧描述", "旧结算"), _skill("技二")]),
           _hero(2, "乙", [_skill("技三")]),
           _hero(3, "丙", [_skill("技四")]),
           _hero(4, "丁", [_skill("技五")])]
    new = [_hero(1, "甲", [_skill("技一", "新描述", "新结算"), _skill("技二")], last_updated="2026-12-13"),
           _hero(2, "乙", [_skill("技三"), _skill("技六", "新增技能描述")], max_hp=6),
           _hero(3, "丙", []),
           _hero(5, "戊", [_skill("技七")])]
    changes = ts.collect_hero_changes(old, new)

    # 每个技能变化单独一条（审阅时能看出是哪个技能引入了机制）；属性变化按武将合计一条
    assert [(c["kind"], c["name"], c["skill"]) for c in changes] == [
        ("skill_changed", "甲", "技一"),
        ("skill_added", "乙", "技六"), ("scalars_changed", "乙", ""),
        ("skill_removed", "丙", "技四"),
        ("hero_removed", "丁", ""),
        ("new_hero", "戊", "")]
    assert [c["cid"] for c in changes] == ["C-01", "C-02", "C-03", "C-04", "C-05", "C-06"]

    changed = changes[0]
    assert changed["evidence"]["old"]["description"] == "旧描述"
    assert changed["evidence"]["new"]["settlement"] == "新结算"
    assert [s["name"] for s in changed["evidence"]["siblings"]] == ["技二"]
    assert changed["summary"] == "技能:技一 描述/结算变更" and "疑似新机制" in changed["mechanism"]
    assert changes[1]["evidence"]["old"] is None
    assert changes[1]["evidence"]["new"]["description"] == "新增技能描述"
    assert changes[2]["summary"] == "体力:4→6"
    assert changes[2]["evidence"]["scalars"] == [
        {"field": "max_hp", "label": "体力", "old": 4, "new": 6}]
    assert changes[3]["evidence"]["new"] is None
    assert changes[4]["mechanism"] == "否"
    assert [s["name"] for s in changes[5]["evidence"]["skills"]] == ["技七"]
    assert changes[5]["summary"] == "新增武将（1 个技能）"


def test_collect_changes_ignores_last_updated_only_and_reports_rename():
    """last_updated 随每次官方调整一起变：单独变化不成分诊条，只作证据里的调整日期。"""
    old = [_hero(1, "甲", [_skill("技一")]), _hero(2, "乙", [_skill("技二")])]
    new = [_hero(1, "甲", [_skill("技一")], last_updated="2026-12-13"),
           _hero(2, "乙二", [_skill("技二")])]
    changes = ts.collect_hero_changes(old, new)
    assert [(c["kind"], c["name"], c["summary"]) for c in changes] == [
        ("hero_renamed", "乙二", "武将改名:乙→乙二")]
    assert changes[0]["evidence"]["old_name"] == "乙"


def test_collect_changes_handles_string_ids_and_skillless_heroes():
    old = [{"id": "a", "name": "甲", "skills": []}, {"name": "无 id", "skills": []}]
    new = [{"id": "a", "name": "甲", "skills": [_skill(None)]}]
    changes = ts.collect_hero_changes(old, new)
    assert [(c["kind"], c["object"], c["skill"]) for c in changes] == [("skill_added", "a", "")]


def test_change_row_keeps_diff_source_shape():
    change = {"kind": "new_hero", "file": "heroes.json", "object": 5, "name": "戊",
              "summary": "新增武将（1 个技能）", "mechanism": "疑似"}
    assert ts.change_row(change) == {
        "type": "新增", "file": "heroes.json", "object": 5, "name": "戊",
        "summary": "新增武将（1 个技能）", "mechanism": "疑似"}
    assert ts.change_row(dict(change, kind="skill_changed"))["type"] == "修改"
    assert ts.change_row(dict(change, kind="hero_removed"))["type"] == "下架"


# ---------------------------------------------------------------------------
# 分诊基线
# ---------------------------------------------------------------------------

def test_load_baseline_prefers_triage_baseline_then_newest_backup(tmp_path):
    assert ts.load_baseline(tmp_path) == {"heroes": None, "source": "", "path": None}
    _write(tmp_path / "data" / "backups" / "heroes-20261201-000000-000000.json", [_hero(1, "甲", [])])
    _write(tmp_path / "data" / "backups" / "heroes-20261213-225359-153445.json", [_hero(1, "乙", [])])

    baseline = ts.load_baseline(tmp_path)  # 首次分诊前：回落到最新写前快照
    assert baseline["source"] == "newest_backup" and baseline["heroes"][0]["name"] == "乙"

    _write(tmp_path / ts.BASELINE_PATH, [_hero(1, "丙", [])])
    baseline = ts.load_baseline(tmp_path)
    assert baseline["source"] == "triage_baseline" and baseline["heroes"][0]["name"] == "丙"


def test_load_baseline_corrupt_file_falls_back_with_warning(tmp_path, caplog):
    _write(tmp_path / ts.BASELINE_PATH, "{not json")
    _write(tmp_path / "data" / "backups" / "heroes-20261213-225359-153445.json", [_hero(1, "乙", [])])
    with caplog.at_level(logging.WARNING, logger=ts.__name__):
        baseline = ts.load_baseline(tmp_path)
    assert baseline["source"] == "newest_backup"
    assert "分诊基线不可读" in caplog.text


def test_save_baseline_is_exact_copy(tmp_path):
    source = tmp_path / "data" / "heroes.json"
    _write(source, [_hero(1, "甲", [_skill("技一")])])
    target = ts.save_baseline(tmp_path)
    assert target == tmp_path / ts.BASELINE_PATH
    assert target.read_bytes() == source.read_bytes()


# ---------------------------------------------------------------------------
# 欠账统计
# ---------------------------------------------------------------------------

def test_triage_backlog_counts_everything_since_baseline_not_latest_backup(tmp_path):
    """跳周/同日多次写入：欠账必须从分诊基线起算。真实数据里 11-19 一天 4 次写前快照，
    只看最新快照会漏掉 16:31 那批 10 名武将的修改。"""
    v0 = [_hero(1, "甲", [_skill("技一", "描述零")]), _hero(2, "乙", [_skill("技二")])]
    v1 = [_hero(1, "甲", [_skill("技一", "描述一，获得1张牌")]), _hero(2, "乙", [_skill("技二")])]
    v2 = v1 + [_hero(3, "丙", [_skill("技三")])]
    _write(tmp_path / ts.BASELINE_PATH, v0)
    _write(tmp_path / "data" / "backups" / "heroes-20261119-162714-000000-000000.json", v0)
    _write(tmp_path / "data" / "backups" / "heroes-20261119-212146-000000-000000.json", v1)
    _write(tmp_path / "data" / "heroes.json", v2)

    assert len(ts.collect_hero_changes(v1, v2)) == 1  # 只看最新快照：只剩丙新增
    backlog = ts.triage_backlog(tmp_path)
    assert backlog == {"total": 2, "mechanism": 2, "baseline": "triage_baseline"}


def test_triage_backlog_zero_without_data_or_baseline(tmp_path):
    assert ts.triage_backlog(tmp_path) == {"total": 0, "mechanism": 0, "baseline": ""}
    _write(tmp_path / "data" / "heroes.json", [_hero(1, "甲", [])])
    assert ts.triage_backlog(tmp_path)["total"] == 0  # 无任何基线：无从界定，不虚报


def test_triage_backlog_cleared_after_baseline_saved(tmp_path):
    old = [_hero(1, "甲", [_skill("技一", "旧")])]
    _write(tmp_path / "data" / "backups" / "heroes-20261213-225359-153445.json", old)
    _write(tmp_path / "data" / "heroes.json", [_hero(1, "甲", [_skill("技一", "新描述，获得牌")])])
    assert ts.triage_backlog(tmp_path)["total"] == 1
    ts.save_baseline(tmp_path)
    assert ts.triage_backlog(tmp_path) == {"total": 0, "mechanism": 0, "baseline": "triage_baseline"}


# ---------------------------------------------------------------------------
# 提案分诊汇总
# ---------------------------------------------------------------------------

def _proposal():
    return {
        "changes": [{"cid": "C-01"}, {"cid": "C-02"}, {"cid": "C-03"}, {"cid": "C-04"}],
        "items": [
            {"id": "P-01", "type": "none", "change_id": "C-01"},
            {"id": "P-02", "type": "faq_new", "change_id": "C-02", "validation_error": "x"},
            {"id": "P-03", "type": "revise_manual", "change_id": "C-03"},
            {"id": "P-04", "type": "triage_failed", "change_id": "C-04"},
        ],
    }


def test_summarize_proposal_classes_each_change():
    summary = ts.summarize_proposal(_proposal())
    assert (summary["changes"], summary["none"], summary["actionable"], summary["failed"]) == (4, 1, 2, 1)
    assert summary["actionable_ids"] == ["P-02", "P-03"]
    assert summary["failed_ids"] == ["P-04"]
    assert summary["invalid_ids"] == ["P-02"]
    assert ts.summarize_text(_proposal()) == (
        "4 条变更：1 条无需动母本，2 条建议处理（P-02、P-03），"
        "1 条判定失败（需人工，P-04），1 条草案待修正（P-02）")


def test_summarize_text_empty_for_non_triage_proposal():
    assert ts.summarize_text({"items": [{"id": "P-01", "type": "faq_new"}]}) == ""
    assert ts.summarize_text({}) == ""


def test_display_order_sinks_none_and_keeps_groups_stable():
    items = [{"type": "none"}, {"type": "faq_new"}, {"type": "triage_failed"},
             {"type": "none"}, {"type": "revise_manual"}]
    # 判定失败 → 修订指引 → 草案 → 无需动母本；只影响展示，不改动原列表
    assert ts.display_order(items) == [2, 4, 1, 0, 3]
    assert items[0]["type"] == "none"
