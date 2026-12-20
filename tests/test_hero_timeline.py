"""武将变更时间轴（hero_timeline）解析、读写、查询与版本戳测试。"""

from __future__ import annotations

import hashlib

import pytest
from src.data.hero_timeline import (
    CORPUS_BASE_DATE,
    adjustments_after,
    append_announcement_events,
    block_validity,
    bound_validity,
    changes_after,
    combo_content_md5,
    event_skill_names,
    hero_last_change,
    is_wording_only,
    load_timeline,
    normalize_change_type,
    parse_skill_entry,
    save_timeline,
    split_wording_only,
    stamp_combo_block,
    stamp_guide_block,
    stamp_hero_block,
    stamp_validity,
)


def _md5(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


# 如姬/苏武为基线（2026-08-28）之后的公告事件，模拟"未来新调整"场景
FIXTURE_TIMELINE = {
    "events": [
        {"date": "2026-01-08", "hero": "法正", "change_type": "调整",
         "skills": [{"skill": "奇画策算", "change": "限制为出牌阶段触发"}], "source": "init"},
        {"date": "2026-01-29", "hero": "法正", "change_type": "削弱",
         "skills": [{"skill": "奇画策算", "change": "摸2张牌→获得2张同点数牌"}], "source": "init"},
        {"date": "2026-03-26", "hero": "韩信", "change_type": "增强",
         "skills": [{"skill": "背水一战", "change": "移除销毁和失去体力"},
                    {"skill": "登台拜将", "change": "新增技能"}], "source": "init"},
        {"date": "2026-09-10", "hero": "如姬", "change_type": "增强",
         "skills": [{"skill": "窃符救赵", "before": "出牌阶段开始时", "after": "出牌阶段限1次"}],
         "source": "announcement", "ref": "https://x/226", "announcement_title": "停服更新预告"},
        {"date": "2026-09-10", "hero": "苏武", "change_type": "新增",
         "skills": ["汉使北牧", "啮雪吞毡"], "source": "announcement", "ref": "https://x/226"},
    ]
}


# ---------------------------------------------------------------
# 解析与归一
# ---------------------------------------------------------------

def test_parse_skill_entry():
    assert parse_skill_entry("奇画策算：限制为出牌阶段触发") == ("奇画策算", "限制为出牌阶段触发")
    assert parse_skill_entry("背水一战:移除销毁")[0] == "背水一战"


def test_parse_skill_entry_degrades_without_colon():
    text = "体力上限改为4，删除浴火重生，新增入蜀三策和欲展骥足"
    assert parse_skill_entry(text) == (None, text)
    assert parse_skill_entry("") == (None, "")


def test_normalize_change_type():
    assert normalize_change_type("加强") == "增强"
    assert normalize_change_type("修改") == "调整"
    assert normalize_change_type("新增") == "新增"
    assert normalize_change_type("未知类型") == "调整"
    assert normalize_change_type(None) == "调整"


# ---------------------------------------------------------------
# 读写与幂等追加
# ---------------------------------------------------------------

def test_load_timeline_missing_returns_empty(tmp_path):
    assert load_timeline(tmp_path / "absent.json") == {"events": []}


def test_save_timeline_sorts_and_validates(tmp_path):
    path = tmp_path / "timeline.json"
    data = {"events": [
        {"date": "2026-01-29", "hero": "法正", "change_type": "削弱", "source": "init"},
        {"date": "2026-01-08", "hero": "法正", "change_type": "调整", "source": "init"},
    ]}
    save_timeline(data, path)
    dates = [e["date"] for e in load_timeline(path)["events"]]
    assert dates == ["2026-01-08", "2026-01-29"]


def test_save_timeline_rejects_incomplete_event(tmp_path):
    with pytest.raises(ValueError):
        save_timeline({"events": [{"date": "2026-01-08", "hero": "法正"}]}, tmp_path / "t.json")


def test_append_dedupes_by_ref_and_key(tmp_path):
    """盘内已有同 ref 公告事件 → 同公告其余事件跳过；(date, hero) 相同跳过。"""
    path = tmp_path / "timeline.json"
    save_timeline({"events": [dict(FIXTURE_TIMELINE["events"][0])]}, path)  # 法正 init（无 ref）
    batch = [FIXTURE_TIMELINE["events"][3], dict(FIXTURE_TIMELINE["events"][0])]
    assert append_announcement_events(batch, path) == 1
    assert len(load_timeline(path)["events"]) == 2


def test_append_same_ref_multiple_events_in_one_batch(tmp_path):
    """回归：同一公告的多条事件共享 ref，批内不得被 ref 去重连锁跳过。"""
    path = tmp_path / "timeline.json"
    batch = [e for e in FIXTURE_TIMELINE["events"] if e.get("ref") == "https://x/226"]
    assert len(batch) == 2
    assert append_announcement_events(batch, path) == 2
    # 重放整批：ref 已落盘，幂等不新增
    assert append_announcement_events(batch, path) == 0


def test_append_corrupt_timeline_backed_up_before_overwrite(tmp_path):
    """损坏的时间轴被覆盖写之前须按原字节留底（公告历史不可重建，无副本即灭失）。"""
    path = tmp_path / "timeline.json"
    corrupt = '{"events": [{"date": "2026-01-08", "hero": "法正"'  # 截断 JSON
    path.write_text(corrupt, encoding="utf-8")
    event = {"date": "2026-09-01", "hero": "贾诩", "change_type": "增强", "source": "announcement"}

    assert append_announcement_events([event], path) == 1

    backups = list((tmp_path / "backups").glob("timeline-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == corrupt
    assert load_timeline(path)["events"][0]["hero"] == "贾诩"


def test_append_structurally_invalid_timeline_backed_up(tmp_path):
    """结构异常（events 非列表）同样会被随后的保存覆盖，也须留底。"""
    path = tmp_path / "timeline.json"
    corrupt = '{"events": "not-a-list"}'
    path.write_text(corrupt, encoding="utf-8")
    event = {"date": "2026-09-01", "hero": "贾诩", "change_type": "增强", "source": "announcement"}

    assert append_announcement_events([event], path) == 1

    backups = list((tmp_path / "backups").glob("timeline-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == corrupt


# ---------------------------------------------------------------
# 查询
# ---------------------------------------------------------------

def test_hero_last_change():
    timeline = FIXTURE_TIMELINE
    assert hero_last_change("法正", timeline) == "2026-01-29"
    assert hero_last_change("左慈", timeline) is None


def test_changes_after_strict_and_sorted():
    changes = changes_after("法正", "2026-01-08", FIXTURE_TIMELINE)
    assert [e["date"] for e in changes] == ["2026-01-29"]


# ---------------------------------------------------------------
# 版本戳
# ---------------------------------------------------------------

def test_stamp_hero_block_always_current():
    block = {"block_id": "hero_1_skill_x", "hero": "法正"}
    stamp_hero_block(block, "法正", FIXTURE_TIMELINE)
    assert block["is_current"] == "true"
    assert block["as_of"] == CORPUS_BASE_DATE
    assert block["last_change_date"] == "2026-01-29"


def test_stamp_hero_block_without_record_falls_back_to_base():
    block = {"block_id": "hero_2_skill_y", "hero": "左慈"}
    stamp_hero_block(block, "左慈", FIXTURE_TIMELINE)
    assert block["last_change_date"] == CORPUS_BASE_DATE


def test_stamp_guide_block_no_change_after_as_of():
    block = {"block_id": "guide_法正_1", "hero": "法正", "text": "法正攻略正文"}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE)
    assert block["as_of"] == CORPUS_BASE_DATE
    assert block["is_current"] == "true"
    assert "staleness_reason" not in block
    assert "staleness_hint" not in block


def test_stamp_guide_block_hard_stale_when_text_mentions_changed_skill():
    block = {"block_id": "guide_如姬_1", "hero": "如姬",
             "text": "窃符救赵是如姬的核心技能，出牌阶段开始时查看手牌。"}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE)
    assert block["is_current"] == "false"
    assert "窃符救赵" in block["staleness_reason"]


def test_stamp_guide_block_new_hero_event_not_stale_evidence():
    """新增事件是登场本身：攻略提及登场技能名不构成过时依据。"""
    block = {"block_id": "guide_苏武_1", "hero": "苏武",
             "text": "苏武的汉使北牧让他获得牌，配合啮雪吞毡回复体力。"}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE)
    assert block["is_current"] == "true"
    assert "staleness_reason" not in block
    assert "staleness_hint" not in block


def test_stamp_guide_block_soft_hint_when_drift_only():
    block = {"block_id": "guide_如姬_2", "hero": "如姬", "text": "如姬整体运营思路，注意保护队友。"}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE)
    assert block["is_current"] == "true"
    assert "staleness_hint" in block


def test_stamp_guide_block_preserves_as_of_when_text_unchanged():
    block = {"block_id": "guide_法正_1", "hero": "法正", "text": "法正攻略初版内容。"}
    stamp_guide_block(block, prev_as_of="2026-08-20", prev_md5=_md5("法正攻略初版内容。"),
                      timeline=FIXTURE_TIMELINE)
    assert block["as_of"] == "2026-08-20"

    block["text"] = "重写后的攻略内容。"
    stamp_guide_block(block, prev_as_of="2026-08-20", prev_md5=_md5("法正攻略初版内容。"),
                      timeline=FIXTURE_TIMELINE)
    assert block["as_of"] == CORPUS_BASE_DATE


def test_event_skill_names_skips_none_and_blank_entries():
    """skill 为 None 或空串的 hero 级条目不得被转成字面量 'None'。"""
    event = {
        "date": "2026-09-05",
        "hero": "庞统",
        "change_type": "重做",
        "skills": [
            {"skill": None, "change": "体力上限改为4"},
            {"skill": "", "before": "a", "after": "b"},
            {"skill": "  "},
            {"skill": "铁索连舟", "change": "调整"},
            "连环",
            None,
        ],
    }
    assert event_skill_names(event) == ["铁索连舟", "连环"]

    block = {"block_id": "guide_庞统_1", "hero": "庞统", "text": "None 不应被误判为技能名"}
    stamp_guide_block(
        block,
        timeline={"events": [{
            "date": "2026-09-05", "hero": "庞统", "change_type": "调整",
            "skills": [{"skill": None, "change": "属性调整"}], "source": "init",
        }]},
    )
    assert block["is_current"] == "true"
    assert "staleness_hint" in block


# ---------------------------------------------------------------
# 人工有效性判定：绑定、沿用与对自动过时判定的优先级
# ---------------------------------------------------------------

def _validity(verdict: str, digest: str, reviewed_at: str = "2026-12-17", note: str = "") -> dict:
    return {"verdict": verdict, "reviewed_at": reviewed_at, "note": note, "content_md5": digest}


def test_adjustments_after_excludes_debut_events():
    """登场「新增」不是调整：攻略版本戳与待判定共用同一口径。"""
    assert adjustments_after("苏武", CORPUS_BASE_DATE, FIXTURE_TIMELINE) == []
    changes = adjustments_after("如姬", CORPUS_BASE_DATE, FIXTURE_TIMELINE)
    assert [e["change_type"] for e in changes] == ["增强"]
    assert adjustments_after("法正", CORPUS_BASE_DATE, FIXTURE_TIMELINE) == []  # 基线前


# 如姬的措辞级调整：公告把逗号改成句号、删了一个空格，技能文本一个字没动
WORDING_ONLY_EVENT = {
    "date": "2026-09-20", "hero": "如姬", "change_type": "调整",
    "skills": [{"skill": "窃符救赵", "before": "出牌阶段开始时，你可将一张手牌 交给其他角色。",
                "after": "出牌阶段开始时。你可将一张手牌交给其他角色。"}],
    "source": "announcement", "ref": "https://x/227", "announcement_title": "文本修正"}


def _adjust_event(*skills: dict) -> dict:
    return {"date": "2026-09-20", "hero": "如姬", "change_type": "调整",
            "skills": list(skills), "source": "announcement"}


def test_is_wording_only_only_when_punctuation_or_space_differ():
    """只差标点 / 空白才算措辞级。符号（+ − →）承载数值与方向，改了照常算调整；
    看不出改了什么（没有修改前后文本）同样不放行。"""
    assert is_wording_only(WORDING_ONLY_EVENT)
    assert is_wording_only(_adjust_event({"skill": "A", "before": "x，y。", "after": "x y"}))

    assert not is_wording_only(_adjust_event({"skill": "A", "before": "体力上限+1", "after": "体力上限1"}))
    assert not is_wording_only(_adjust_event({"skill": "A", "before": "摸两张牌→造成伤害", "after": "摸两张牌，造成伤害"}))
    assert not is_wording_only(_adjust_event({"skill": "A", "before": "摸1张", "after": "摸2张"}))
    # 多个技能里有一个实质修改：整次调整不算措辞级
    assert not is_wording_only(_adjust_event({"skill": "A", "before": "x，y", "after": "x y"},
                                             {"skill": "B", "before": "摸1张", "after": "摸2张"}))
    assert not is_wording_only(_adjust_event({"skill": "窃符救赵", "change": "限制为出牌阶段触发"}))  # A 类快照
    assert not is_wording_only(_adjust_event({"skill": "窃符救赵", "before": "旧文本"}))  # 缺修改后文本
    assert not is_wording_only(_adjust_event())  # 技能级解析失败
    assert not is_wording_only({"date": "2026-09-20", "hero": "如姬", "skills": ["汉使北牧"]})


def test_is_wording_only_needs_every_skill_to_show_its_change():
    """有一名技能看不出改了什么（只有文字说明 / 缺修改后文本 / 只有技能名），就不知道这次
    调整是不是只动了措辞：整次调整不算措辞级。各技能都有前后文本、且只差标点才算。"""
    def mixed(*others) -> dict:
        return _adjust_event({"skill": "甲", "before": "x，y。", "after": "x y"}, *others)

    assert not is_wording_only(mixed({"skill": "乙", "change": "改为出牌阶段限一次"}))
    assert not is_wording_only(mixed({"skill": "乙", "before": "旧文本"}))
    assert not is_wording_only(mixed("丙"))
    assert is_wording_only(mixed({"skill": "乙", "before": "摸1张。", "after": "摸 1张"}))


def test_is_wording_only_keeps_numeric_symbols_next_to_digits():
    """数字旁的 - . / % 是数值的一部分，改了就不算措辞级；远离数字时才是标点。"""
    def wording(before: str, after: str) -> bool:
        return is_wording_only(_adjust_event({"skill": "A", "before": before, "after": after}))

    for before, after in (("造成1.5倍伤害", "造成15倍伤害"), ("上限-1", "上限1"), ("上限 - 1", "上限1"),
                          ("概率1/2", "概率12"), ("伤害的50%", "伤害的50"), ("范围3-4", "范围34")):
        assert not wording(before, after), (before, after)
    for before, after in (("共计2.", "共计2"), ("北京-上海", "北京、上海"),
                          ("判定/移动牌", "判定、移动牌"), ("概率 50 %", "概率50%")):
        assert wording(before, after), (before, after)


def test_adjustments_after_skips_wording_only_unless_kept():
    """措辞级调整默认不作过时 / 待判定依据；keep_wording_only 取回来供判定页留痕。"""
    timeline = {"events": [*FIXTURE_TIMELINE["events"], WORDING_ONLY_EVENT]}
    assert [e["date"] for e in adjustments_after("如姬", CORPUS_BASE_DATE, timeline)] == ["2026-09-10"]
    kept = adjustments_after("如姬", CORPUS_BASE_DATE, timeline, keep_wording_only=True)
    assert [e["date"] for e in kept] == ["2026-09-10", "2026-09-20"]

    substantive, wording_only = split_wording_only(kept)
    assert [e["date"] for e in substantive] == ["2026-09-10"]
    assert [e["date"] for e in wording_only] == ["2026-09-20"]


def test_stamp_guide_block_ignores_wording_only_adjustment():
    """正文提及被「调整」的技能名也不因措辞级调整过时：当前版本、不留任何提示。"""
    timeline = {"events": [WORDING_ONLY_EVENT]}
    for text in ("窃符救赵是如姬的核心技能。", "如姬整体运营思路。"):
        block = {"block_id": "guide_如姬_1", "hero": "如姬", "text": text}
        stamp_guide_block(block, timeline=timeline)
        assert block["is_current"] == "true"
        assert "staleness_reason" not in block
        assert "staleness_hint" not in block


def test_stamp_guide_block_keeps_invalid_verdict_excluded():
    text = "窃符救赵是如姬的核心技能。"
    block = {"block_id": "guide_如姬_1", "hero": "如姬", "text": text}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE,
                      prev_validity=_validity("invalid", _md5(text), note="机制已重做"))
    assert block["is_current"] == "false"
    assert block["staleness_reason"] == "人工判定失效(2026-12-17)：机制已重做"
    assert block["validity"]["verdict"] == "invalid"
    assert "staleness_hint" not in block


def test_stamp_guide_block_invalid_verdict_survives_later_adjustment():
    """判失效是终态：判定之后的新调整不会让块自动回到当前版本。"""
    text = "窃符救赵是如姬的核心技能。"
    block = {"block_id": "guide_如姬_1", "hero": "如姬", "text": text}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE,
                      prev_validity=_validity("invalid", _md5(text), reviewed_at="2026-09-01"))
    assert block["is_current"] == "false"
    assert block["staleness_reason"] == "人工判定失效(2026-09-01)"


def test_stamp_guide_block_valid_verdict_prevents_auto_stale():
    """人工确认有效后，重建不再被同一批调整自动打回过时（需求 §9.2）。"""
    text = "窃符救赵是如姬的核心技能，出牌阶段开始时查看手牌。"
    block = {"block_id": "guide_如姬_1", "hero": "如姬", "text": text}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE,
                      prev_validity=_validity("valid", _md5(text)))
    assert block["is_current"] == "true"
    assert "staleness_reason" not in block
    assert "staleness_hint" not in block
    assert block["validity"]["verdict"] == "valid"


def test_stamp_guide_block_valid_verdict_does_not_cover_later_adjustment():
    """判定日期早于调整：判定不覆盖这次调整，自动过时判定照常生效。"""
    text = "窃符救赵是如姬的核心技能，出牌阶段开始时查看手牌。"
    block = {"block_id": "guide_如姬_1", "hero": "如姬", "text": text}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE,
                      prev_validity=_validity("valid", _md5(text), reviewed_at="2026-09-05"))
    assert block["is_current"] == "false"
    assert "窃符救赵" in block["staleness_reason"]


def test_stamp_guide_block_voids_verdict_when_text_changed():
    """正文变了：旧判定作废，回到自动判定（本例未提及变更技能 → 软提示）。"""
    block = {"block_id": "guide_如姬_2", "hero": "如姬", "text": "重写后的如姬运营思路。"}
    stamp_guide_block(block, timeline=FIXTURE_TIMELINE,
                      prev_validity=_validity("invalid", _md5("旧正文")))
    assert "validity" not in block
    assert block["is_current"] == "true"
    assert "staleness_hint" in block


def test_bound_validity_rejects_unbound_or_malformed():
    digest = _md5("x")
    assert bound_validity(_validity("valid", digest), digest)["verdict"] == "valid"
    assert bound_validity(_validity("valid", "其他指纹"), digest) is None
    assert bound_validity(_validity("maybe", digest), digest) is None
    assert bound_validity(None, digest) is None
    assert bound_validity("valid", digest) is None


def test_block_validity_reads_only_bound_verdict():
    digest = _md5("x")
    assert block_validity({"content_md5": digest, "validity": _validity("valid", digest)})
    assert block_validity({"content_md5": "变了", "validity": _validity("valid", digest)}) is None
    assert block_validity({"validity": _validity("valid", digest)}) is None  # 块无指纹
    assert block_validity({}) is None


def test_stamp_validity_writes_and_clears_version_marks():
    block = {"staleness_hint": "旧提示"}
    stamp_validity(block, _validity("invalid", "x", note="  配队已不成立  "))
    assert block["is_current"] == "false"
    assert block["staleness_reason"] == "人工判定失效(2026-12-17)：配队已不成立"
    assert "staleness_hint" not in block

    stamp_validity(block, _validity("invalid", "x"))  # 无备注不带冒号
    assert block["staleness_reason"] == "人工判定失效(2026-12-17)"

    block["staleness_hint"] = "旧提示"
    stamp_validity(block, _validity("valid", "x"))
    assert block["is_current"] == "true"
    assert "staleness_reason" not in block
    assert "staleness_hint" not in block


def _combo(**overrides) -> dict:
    block = {"block_id": "combo_主父偃_陈到", "hero_a": "主父偃", "hero_b": "陈到",
             "highlight": "相互递牌增伤组合", "bv": "BV1", "pub_date": "2026-08-18",
             "mechanism": "", "song": "", "related": ["武将:主父偃"]}
    block.update(overrides)
    return block


def test_combo_content_md5_covers_content_fields_only():
    base = combo_content_md5(_combo())
    assert combo_content_md5(_combo(bv="BV9", pub_date="2026-09-01")) == base
    assert combo_content_md5(_combo(highlight="改写")) != base
    assert combo_content_md5(_combo(mechanism="机制：递牌")) != base


def test_stamp_combo_block_carries_verdict_only_for_same_content():
    digest = combo_content_md5(_combo())
    prev = dict(_combo(), validity=_validity("invalid", digest, note="陈到已重做"))
    block = stamp_combo_block(_combo(), prev)
    assert block["content_md5"] == digest
    assert block["validity"]["verdict"] == "invalid"
    assert block["is_current"] == "false"
    assert block["staleness_reason"] == "人工判定失效(2026-12-17)：陈到已重做"

    changed = stamp_combo_block(_combo(highlight="亮点改写"), prev)
    assert "validity" not in changed
    assert "is_current" not in changed  # 回到 indexer 默认的当前版本

    fresh = stamp_combo_block(_combo())
    assert fresh["content_md5"] == digest
    assert "validity" not in fresh
