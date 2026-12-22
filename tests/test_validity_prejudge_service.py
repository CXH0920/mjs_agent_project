# -*- coding: utf-8 -*-
"""语料有效性 AI 预判服务测试：依据指纹、缓存读写与作废、提示词装配、结果解析、调用重试与冷却。"""

from __future__ import annotations

import json
from dataclasses import replace

import pytest
from src.business.rag import validity_prejudge_service as svc
from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    Prejudgment,
    ValidityChange,
    load_validity,
)

from tests.test_corpus_validity_service import HANXIN_CHANGE_EVENT
from tests.test_corpus_validity_service import _root as _service_root
from tests.test_rule_proposal import FakeGenerator

IMPACT = {"affects": True, "affected": ["苏武 + 韩信"], "reason": "背水一战摸牌数变了"}
NO_IMPACT = {"affects": False, "affected": [], "reason": "窃符救赵只是改了措辞"}


def _response(payload) -> dict:
    return {"content": json.dumps(payload, ensure_ascii=False)}


def _root(tmp_path):
    """带韩信基线后调整的项目：组合语料有两名待判定武将。"""
    return _service_root(tmp_path, [HANXIN_CHANGE_EVENT])


def _combo_groups(tmp_path):
    """组合语料的待判定武将行：韩信（11-01 调整，2 条）在前、如姬（09-10，1 条）在后。"""
    root = _root(tmp_path)
    units = [unit for unit in load_validity(root) if unit.kind == KIND_COMBO]
    return svc.prejudged_groups(root, units)


def test_fingerprint_follows_evidence_and_corpus_text(tmp_path):
    """指纹覆盖调整证据与名下条目正文：任一变化即与旧缓存对不上。"""
    hanxin, riji = _combo_groups(tmp_path)
    assert svc.fingerprint(hanxin) == svc.fingerprint(_combo_groups(tmp_path)[0])
    assert svc.fingerprint(hanxin) != svc.fingerprint(riji)
    assert svc.fingerprint(hanxin) != svc.fingerprint(replace(
        hanxin, changes=(replace(hanxin.changes[0], date="2026-11-02"), hanxin.changes[0])))
    assert svc.fingerprint(hanxin) != svc.fingerprint(replace(
        hanxin, units=(replace(hanxin.units[0], blocks=(replace(hanxin.units[0].blocks[0], text="改写"),)),)))
    assert svc.entry_key(hanxin) == "combo/韩信"


def test_fingerprint_ignores_order_of_units_and_changes(tmp_path):
    """指纹只认内容、不认排列：脚本按语料文件序归并，判定页按最近调整倒序归并（sort_units），
    名下各条的最近调整日期不同时两侧次序就不同——指纹随次序变的话，预判写进了缓存在页面上却读不到。"""
    hanxin, riji = _combo_groups(tmp_path)
    assert len(hanxin.units) == 2
    reordered = replace(hanxin, units=hanxin.units[::-1])  # 名下条目换个次序
    assert svc.fingerprint(reordered) == svc.fingerprint(hanxin)
    two_changes = replace(hanxin, changes=(*hanxin.changes, *riji.changes))
    assert svc.fingerprint(replace(two_changes, changes=two_changes.changes[::-1])) == svc.fingerprint(two_changes)


def test_cache_round_trip_and_stale_entries_drop(tmp_path, monkeypatch):
    """写进去读得出来；语料变了旧条目作废；缺失 / 损坏按空处理（判定页每次重读快照都会读）。"""
    root = _root(tmp_path)
    assert svc.load_cache(root) == {}  # 还没有缓存
    hanxin, riji = _combo_groups(tmp_path)
    cache = {svc.entry_key(hanxin): svc.entry_of(
        hanxin, Prejudgment(PREJUDGE_IMPACT, ("苏武 + 韩信",), "理由", "m", "2026-12-20"))}
    svc.save_cache(root, cache)
    loaded = svc.load_cache(root)
    assert loaded == cache and svc.cached_entry(loaded, hanxin)["verdict"] == PREJUDGE_IMPACT
    assert svc.cached_entry(loaded, riji) is None  # 没判过
    assert not svc.needs_prejudgment(loaded, hanxin) and svc.needs_prejudgment(loaded, riji)

    # 语料正文变了：条目还在文件里，但指纹对不上即作废
    path = root / "data" / "rag_corpus" / "组合RAG语料.json"
    blocks = json.loads(path.read_text(encoding="utf-8"))
    blocks[2]["highlight"] = "重写后的亮点"  # 「苏武 + 韩信」
    path.write_text(json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
    changed = svc.prejudged_groups(  # 不能再调 _combo_groups：它会重写夹具文件
        root, [unit for unit in load_validity(root) if unit.kind == KIND_COMBO])[0]
    assert svc.cached_entry(loaded, changed) is None and svc.needs_prejudgment(loaded, changed)

    # 预判失败的不算数：下次重跑要再试
    failed = {svc.entry_key(hanxin): svc.entry_of(
        hanxin, Prejudgment(PREJUDGE_FAILED, (), "预判失败：x", "m", "2026-12-20"))}
    assert svc.needs_prejudgment(failed, hanxin)

    path = svc.cache_path(root)
    for broken in ("{broken", json.dumps(["not", "a dict"]), json.dumps({"heroes": "not-a-dict"})):
        path.write_text(broken, encoding="utf-8")
        assert svc.load_cache(root) == {}
    monkeypatch.setattr(svc, "CACHE_FILE", "sub/none/validity_prejudge_cache.json")
    assert svc.load_cache(root) == {}  # 目录不存在同样按空处理


def test_prejudged_groups_attaches_fresh_prejudgments(tmp_path):
    """清单的数据来源：按武将归并后把仍有效的预判挂上去；结论词不认识的条目不挂。"""
    root = _root(tmp_path)
    hanxin, riji = _combo_groups(tmp_path)
    assert hanxin.prejudge is None and riji.prejudge is None and not hanxin.clean
    svc.save_cache(root, {
        svc.entry_key(hanxin): svc.entry_of(
            hanxin, Prejudgment(PREJUDGE_NO_IMPACT, (), "只是措辞", "fake", "2026-12-20")),
        svc.entry_key(riji): {"fingerprint": svc.fingerprint(riji), "verdict": "maybe"},
    })
    judged_hanxin, judged_riji = _combo_groups(tmp_path)
    assert (judged_hanxin.prejudge.verdict, judged_hanxin.prejudge.reason, judged_hanxin.clean) == (
        PREJUDGE_NO_IMPACT, "只是措辞", True)
    assert judged_riji.prejudge is None  # 不认识的结论词按没有预判处理，不当成「不影响」


def test_truncated_long_blocks_are_flagged_and_kept_out_of_batch(tmp_path):
    """单块正文超过上限、预判只看了开头：结论带上截断的块数（界面据此提示），
    这名武将不因「不影响」进「全部判有效」。"""
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / "组合RAG语料.json"
    blocks = json.loads(path.read_text(encoding="utf-8"))
    next(block for block in blocks if block["block_id"] == "combo_苏武_韩信")["highlight"] = "长" * svc.MAX_BLOCK_CHARS
    path.write_text(json.dumps(blocks, ensure_ascii=False), encoding="utf-8")
    units = [unit for unit in load_validity(root) if unit.kind == KIND_COMBO]
    hanxin = next(group for group in svc.group_units_by_hero(units) if group.hero == "韩信")
    assert svc.truncated_blocks(hanxin) == 1 and "…（截断）" in svc.corpus_text(hanxin)
    svc.save_cache(root, {svc.entry_key(hanxin): svc.entry_of(
        hanxin, Prejudgment(PREJUDGE_NO_IMPACT, (), "只是措辞"))})

    judged = next(group for group in svc.prejudged_groups(root, units) if group.hero == "韩信")

    assert (judged.prejudge.verdict, judged.prejudge.truncated) == (PREJUDGE_NO_IMPACT, 1)
    assert not judged.clean  # 预判没看全正文：不进批量


def test_evidence_text_covers_before_after_and_note_only_changes(tmp_path):
    """调整证据的纯文本：修改前后全文；A 类快照只有文字说明时出说明行。"""
    hanxin, _ = _combo_groups(tmp_path)
    assert svc.evidence_text(hanxin) == (
        "2026-11-01 · 削弱 公告《平衡性调整》\n"
        "  技能「背水一战」修改前：摸两张牌\n"
        "  技能「背水一战」修改后：摸一张牌")
    note_only = ValidityChange(
        hero="法正", date="2026-10-01", change_type="削弱", title="", ref="", note="武将级说明",
        skills=({"skill": "", "before": "", "after": "", "note": "体力上限改为3"},))
    assert svc.evidence_text(replace(hanxin, changes=(note_only,))) == (
        "2026-10-01 · 削弱\n  技能「（公告未注明技能）」：体力上限改为3")
    hero_level = replace(note_only, note="武将级说明", skills=())
    assert svc.evidence_text(replace(hanxin, changes=(hero_level,))) == "2026-10-01 · 削弱\n  说明：武将级说明"


def test_build_messages_carries_evidence_and_units(tmp_path):
    """提示词带全该武将的调整证据与名下每一条语料（名称 + 正文）；多块条目标出块名，超长块截断。"""
    hanxin, _ = _combo_groups(tmp_path)
    system, user = svc.build_messages(hanxin)
    assert "拿不准时按「影响」处理" in system["content"] and '"affects"' in system["content"]
    assert user["content"] == (
        "【官方调整】武将：韩信\n" + svc.evidence_text(hanxin) + "\n\n"
        "【待判定语料】（配队语料，共 2 条；条目名称即「### 」后那一行）\n"
        "### 如姬 + 韩信\n〔配对亮点〕\n亮点：如姬+韩信亮点\n〔配对亮点〕\n亮点：如姬+韩信亮点\n\n"
        "### 苏武 + 韩信\n亮点：苏武+韩信亮点")  # 多块条目逐块标出块名，单块不标

    guide_units = [unit for unit in load_validity(_root(tmp_path)) if unit.heroes == ("如姬",)]
    guide = svc.prejudged_groups(_root(tmp_path), guide_units)[0]
    guide_user = svc.build_messages(guide)[1]["content"]
    assert "【待判定语料】（武将攻略，共 1 条" in guide_user
    assert "### 如姬\n〔章节1〕\n窃符救赵是如姬的核心技能\n〔章节2〕\n如姬的运营思路" in guide_user

    long_text = "很长" * 2000
    long_unit = replace(hanxin.units[0], blocks=(replace(hanxin.units[0].blocks[0], text=long_text),))
    long_user = svc.build_messages(replace(hanxin, units=(long_unit,)))[1]["content"]
    assert "…（截断）" in long_user and long_text not in long_user


def test_parse_prejudgment_accepts_wellformed_output(tmp_path):
    hanxin, _ = _combo_groups(tmp_path)
    parsed = svc.parse_prejudgment(_response(NO_IMPACT), hanxin)
    assert (parsed.verdict, parsed.affected, parsed.reason) == (PREJUDGE_NO_IMPACT, (), "窃符救赵只是改了措辞")

    # 点名的条目名容许少写空格；重复点名只记一次；只记清单里的名称
    named = svc.parse_prejudgment(_response(
        {"affects": True, "affected": ["苏武+韩信", "如姬 + 韩信", "苏武 + 韩信"], "reason": " 都依赖摸牌数 "}), hanxin)
    assert (named.verdict, named.affected, named.reason) == (
        PREJUDGE_IMPACT, ("苏武 + 韩信", "如姬 + 韩信"), "都依赖摸牌数")

    # 说是「不影响」却点名了条目：以点名为准，不把点过名的武将放进批量
    assert svc.parse_prejudgment(_response({"affects": False, "affected": ["苏武 + 韩信"]}), hanxin).verdict == PREJUDGE_IMPACT
    # 说是「影响」但没点名：照常记「可能影响」，不进批量
    unnamed = svc.parse_prejudgment(_response({"affects": True, "affected": []}), hanxin)
    assert (unnamed.verdict, unnamed.affected) == (PREJUDGE_IMPACT, ())


def test_parse_prejudgment_rejects_malformed_output(tmp_path):
    """结构不合法、点名了清单外的条目：一律抛 InvalidPrejudgment（由调用方记「预判失败」），不猜。"""
    hanxin, _ = _combo_groups(tmp_path)
    for bad in ({"affects": "false", "affected": []}, {"affected": []},
                {"affects": True, "affected": "苏武 + 韩信"}, {"affects": True, "affected": [1]},
                {"affects": True, "affected": ["荀彧 + 韩信"]},   # 名下没有这条
                {"affects": True, "affected": ["张仪 + 项羽"]}):
        with pytest.raises(svc.InvalidPrejudgment):
            svc.parse_prejudgment(_response(bad), hanxin)
    with pytest.raises(svc.InvalidPrejudgment, match="点名了清单里没有的条目"):
        svc.parse_prejudgment(_response({"affects": True, "affected": ["荀彧 + 韩信"]}), hanxin)


@pytest.mark.parametrize("response", [None, {"content": ""}, {"content": "不是 JSON"}, {"content": "[1, 2]"}])
def test_parse_prejudgment_rejects_non_json_object(tmp_path, response):
    hanxin, _ = _combo_groups(tmp_path)
    with pytest.raises(svc.InvalidPrejudgment, match="输出不是"):
        svc.parse_prejudgment(response, hanxin)


def test_prejudge_hero_retries_once_per_failure_kind(tmp_path, monkeypatch):
    """无响应：冷却后重试本名（经 note 说一声）；输出不合法：原地重试；各失败两次才抛。"""
    hanxin, _ = _combo_groups(tmp_path)
    sleeps, notes = [], []
    monkeypatch.setattr(svc.time, "sleep", sleeps.append)

    generator = FakeGenerator([None, _response(NO_IMPACT)])
    result, throttled = svc.prejudge_hero(generator, hanxin, note=notes.append)
    assert (result.verdict, throttled, len(generator.calls)) == (PREJUDGE_NO_IMPACT, True, 2)
    assert len(notes) == 1 and "冷却 60 秒后重试 韩信" in notes[0]

    generator = FakeGenerator([_response({"verdict": "none"}), _response(NO_IMPACT)])
    result, throttled = svc.prejudge_hero(generator, hanxin)
    assert (result.verdict, throttled, len(generator.calls)) == (PREJUDGE_NO_IMPACT, False, 2)

    for failures, error in (([None, None], TimeoutError), ([RuntimeError("401")] * 2, RuntimeError),
                            ([_response({"verdict": "none"})] * 2, svc.InvalidPrejudgment)):
        with pytest.raises(error):
            svc.prejudge_hero(FakeGenerator(failures), hanxin, note=notes.append)
    # 只有「无响应」才冷却，而且只在后面还有一次尝试时冷却：重试成功后一次、连续两次无响应一次
    # （末次失败后已没有下一次，不再白等 60 秒，提示里也不说「重试」）
    assert sleeps == [60.0] * 2
    assert len(notes) == 2

    assert svc.prejudge_hero(FakeGenerator([_response(IMPACT)]), hanxin)[0].affected == ("苏武 + 韩信",)


def test_with_meta_stamps_model_and_date():
    stamped = svc.with_meta(Prejudgment(PREJUDGE_NO_IMPACT, (), "理由"), FakeGenerator([]))
    assert stamped.model == "fake-model" and len(stamped.judged_at) == 10
    assert svc.with_meta(Prejudgment(PREJUDGE_FAILED), object()).model == ""  # 没有模型名的生成器不崩
