# -*- coding: utf-8 -*-
"""语料有效性判定服务测试：待判定推导、证据装配、判定写回与容错。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import replace
from pathlib import Path

import pytest
from src.business.rag import corpus_validity_service as service
from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    KIND_GUIDE,
    STATUS_INVALID,
    STATUS_PENDING,
    STATUS_VALID,
    judge_validity,
    load_validity,
    pending_counts,
    pending_validity,
    sort_units,
)

BASE = "2026-08-28"
TIMELINE = {"events": [
    {"date": "2026-03-26", "hero": "韩信", "change_type": "增强",
     "skills": [{"skill": "背水一战", "change": "移除销毁"}], "source": "init"},
    {"date": "2026-09-10", "hero": "如姬", "change_type": "增强",
     "skills": [{"skill": "窃符救赵", "before": "出牌阶段开始时", "after": "出牌阶段限1次"}],
     "source": "announcement", "ref": "https://x/226", "announcement_title": "停服更新预告"},
    {"date": "2026-09-10", "hero": "苏武", "change_type": "新增", "skills": ["汉使北牧"], "source": "init"},
    {"date": "2026-10-01", "hero": "法正", "change_type": "削弱",
     "skills": [{"skill": None, "change": "体力上限改为3"}], "source": "init"},
]}


def _digest(text: str) -> str:
    return hashlib.md5(text.encode("utf-8")).hexdigest()


def _bound(verdict: str, text: str, reviewed_at: str, note: str = "") -> dict:
    return {"verdict": verdict, "reviewed_at": reviewed_at, "note": note, "content_md5": _digest(text)}


def _guide(hero: str, index: int, text: str, **extra) -> dict:
    block = {"block_id": f"guide_{hero}_{index}", "hero": hero, "section": f"章节{index}",
             "text": text, "as_of": BASE, "is_current": "true", "content_md5": _digest(text)}
    block.update(extra)
    return block


def _combo(a: str, b: str, pub_date: str = "", suffix: str = "", **extra) -> dict:
    block = {"block_id": f"combo_{a}_{b}{suffix}", "hero_a": a, "hero_b": b, "highlight": f"{a}+{b}亮点",
             "bv": "", "pub_date": pub_date, "mechanism": "", "source_md": "", "song": ""}
    block.update(extra)
    return block


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _root(tmp_path: Path) -> Path:
    root = tmp_path / "proj"
    _write(root / "data" / "mjs_adjustments.json", TIMELINE)
    _write(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE], [
        _guide("如姬", 1, "窃符救赵是如姬的核心技能"),
        _guide("如姬", 2, "如姬的运营思路"),
        _guide("韩信", 1, "背水一战是韩信的核心技能"),                      # 基线前的调整不触发
        _guide("苏武", 1, "苏武的汉使北牧让他获得牌"),                         # 登场事件不触发
        _guide("法正", 1, "法正攻略", validity=_bound("valid", "法正攻略", "2026-10-15")),  # 判定晚于调整
        _guide("法正", 2, "法正进阶", validity=_bound("valid", "法正进阶", "2026-09-01")),  # 判定早于调整
        _guide("张郃", 1, "张郃攻略", validity=_bound("invalid", "张郃攻略", "2026-12-01", "已重做")),
    ])
    _write(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_COMBO], [
        _combo("主父偃", "陈到", "2026-08-18"),       # 无调整
        _combo("如姬", "韩信", "2026-09-01"),         # 如姬 09-10 调整晚于发布日期 → 待判定
        _combo("如姬", "韩信", "2026-09-20", suffix="_x"),  # 发布晚于调整 → 有效（独立块，并入同一对）
        _combo("苏武", "韩信"),                       # 无发布日期：基线 2026-08-28，登场不算调整
        _combo("孟尝君", "黄月英", "2026-08-01"),
        _combo("孟尝君", "黄月英", suffix="_1", song="第一曲：定情", mechanism="曲解一"),
        _combo("孟尝君", "黄月英", suffix="_2", song="第二曲：离殇", mechanism="曲解二"),
    ])
    return root


def _units(root: Path, kind: str) -> dict:
    return {unit.label: unit for unit in load_validity(root) if unit.kind == kind}


# ---------------------------------------------------------------
# 推导
# ---------------------------------------------------------------

def test_load_validity_derives_status_from_baseline_and_verdict(tmp_path: Path) -> None:
    guides = _units(_root(tmp_path), KIND_GUIDE)
    assert guides["如姬"].status == STATUS_PENDING
    assert guides["如姬"].baseline == BASE
    assert guides["如姬"].last_change == "2026-09-10"
    assert [block.status for block in guides["如姬"].blocks] == [STATUS_PENDING, STATUS_PENDING]
    assert guides["韩信"].status == STATUS_VALID
    assert guides["苏武"].status == STATUS_VALID
    # 判定晚于调整：不再待判定，带上判定日期；判定早于调整：重新待判定
    assert guides["法正"].status == STATUS_PENDING
    assert guides["法正"].reviewed_at == ""  # 组内两块判定日期不同，不算整组已判定
    assert guides["张郃"].status == STATUS_INVALID
    assert guides["张郃"].reviewed_at == "2026-12-01"
    assert guides["张郃"].note == "已重做"


def test_load_validity_assembles_evidence_with_before_after(tmp_path: Path) -> None:
    guides = _units(_root(tmp_path), KIND_GUIDE)
    assert len(guides["如姬"].changes) == 1
    change = guides["如姬"].changes[0]
    assert (change.hero, change.date, change.change_type, change.title) == ("如姬", "2026-09-10", "增强", "停服更新预告")
    assert change.skills == ({"skill": "窃符救赵", "before": "出牌阶段开始时",
                              "after": "出牌阶段限1次", "note": ""},)
    # 公告未注明技能（skill 为 None）的武将级事件：只有文字说明
    assert guides["法正"].changes[-1].skills == ({"skill": "", "before": "", "after": "", "note": "体力上限改为3"},)


def test_load_validity_groups_pairs_including_song_splits(tmp_path: Path) -> None:
    combos = _units(_root(tmp_path), KIND_COMBO)
    assert set(combos) == {"主父偃 + 陈到", "如姬 + 韩信", "苏武 + 韩信", "孟尝君 + 黄月英"}
    assert combos["主父偃 + 陈到"].status == STATUS_VALID
    # 同一武将对的多块合并为一个判定单元：任一块待判定即整对待判定
    pair = combos["如姬 + 韩信"]
    assert pair.status == STATUS_PENDING
    assert [block.baseline for block in pair.blocks] == ["2026-09-01", "2026-09-20"]
    assert [block.status for block in pair.blocks] == [STATUS_PENDING, STATUS_VALID]
    assert pair.heroes == ("如姬", "韩信")  # 武将名排序，与 block_id / 展示名同序
    assert pair.meta["pub_date"] == "2026-09-01"
    songs = combos["孟尝君 + 黄月英"]
    assert len(songs.blocks) == 3
    assert [block.label for block in songs.blocks] == ["配对亮点", "第一曲：定情", "第二曲：离殇"]
    assert "曲解一" in songs.blocks[1].text


def test_load_validity_tolerates_missing_or_malformed_corpus(tmp_path: Path) -> None:
    root = tmp_path / "empty"  # 无时间轴、无语料
    assert load_validity(root) == []
    assert pending_validity(root) == {"guide": 0, "combo": 0}
    _write(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE], {"not": "a list"})
    _write(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_COMBO],
           [{"block_id": "x"}, "garbage", {"block_id": "y", "hero_b": "如姬"}])
    (root / "data" / "mjs_adjustments.json").write_text("{broken", encoding="utf-8")
    assert load_validity(root) == []  # 畸形块（缺武将名 / 非对象）跳过而非抛异常


def test_pending_counts_and_sort_order(tmp_path: Path) -> None:
    root = _root(tmp_path)
    assert pending_validity(root) == {"guide": 2, "combo": 1}
    units = [unit for unit in load_validity(root) if unit.kind == KIND_GUIDE]
    ordered = sort_units(units)
    # 待判定在前（最近调整越新越靠前），其余按名称
    assert [unit.label for unit in ordered[:2]] == ["法正", "如姬"]
    assert [unit.status for unit in ordered[2:]] == [STATUS_INVALID, STATUS_VALID, STATUS_VALID]
    assert pending_counts(ordered) == {"guide": 2, "combo": 0}
    # 调用方常传生成器：非待判定条目不能因迭代器耗尽而丢失
    assert sort_units(unit for unit in units) == ordered


# ---------------------------------------------------------------
# 判定写回
# ---------------------------------------------------------------

def _read(path: Path) -> list[dict]:
    return json.loads(path.read_text(encoding="utf-8"))


def test_judge_invalid_excludes_blocks_and_snapshots(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    from src.scraper.ai import rag_prompt

    monkeypatch.setattr(rag_prompt, "_retriever_instance", object())
    unit = _units(root, KIND_GUIDE)["如姬"]
    assert judge_validity(root, unit, "invalid", "  技能已重做  ", "2026-12-17") == 2  # 两块都被排除

    blocks = {block["block_id"]: block for block in _read(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE])}
    for block_id in ("guide_如姬_1", "guide_如姬_2"):
        assert blocks[block_id]["is_current"] == "false"
        assert blocks[block_id]["staleness_reason"] == "人工判定失效(2026-12-17)：技能已重做"
        assert blocks[block_id]["validity"] == {
            "verdict": "invalid", "reviewed_at": "2026-12-17", "note": "技能已重做",
            "content_md5": blocks[block_id]["content_md5"]}
    assert blocks["guide_韩信_1"] == _guide("韩信", 1, "背水一战是韩信的核心技能")  # 其他块原样
    backups = list((root / "data" / "rag_corpus" / "backups").glob("武将攻略RAG语料-*.json"))
    assert len(backups) == 1  # 写前快照是唯一本地回滚点
    assert rag_prompt._retriever_instance is None  # 内存块索引随之作废
    # 重新加载：失效为终态，不再待判定
    judged = _units(root, KIND_GUIDE)["如姬"]
    assert (judged.status, judged.reviewed_at, judged.note) == (STATUS_INVALID, "2026-12-17", "技能已重做")
    assert pending_validity(root) == {"guide": 1, "combo": 1}


def test_judge_valid_restores_injection_and_rolls_baseline(tmp_path: Path) -> None:
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE]
    blocks = _read(path)
    blocks[0].update(is_current="false", staleness_reason="自动过时", staleness_hint="漂移提示")
    _write(path, blocks)

    # 只有第 1 块需要从排除中恢复；第 2 块本就在注入中
    assert judge_validity(root, _units(root, KIND_GUIDE)["如姬"], "valid", "", "2026-12-17") == 1
    blocks = {block["block_id"]: block for block in _read(path)}
    for block_id in ("guide_如姬_1", "guide_如姬_2"):
        assert blocks[block_id]["is_current"] == "true"
        assert "staleness_reason" not in blocks[block_id]
        assert "staleness_hint" not in blocks[block_id]
    judged = _units(root, KIND_GUIDE)["如姬"]
    assert (judged.status, judged.reviewed_at) == (STATUS_VALID, "2026-12-17")
    assert judged.changes == ()  # 基线滚到判定日期后，旧调整不再作为证据


def test_judge_valid_on_injected_blocks_needs_no_reindex(tmp_path: Path, monkeypatch) -> None:
    """块本就在注入中时，确认有效只记判定：检索版本戳不变，不作废缓存、不提示重建。"""
    root = _root(tmp_path)
    from src.scraper.ai import rag_prompt

    sentinel = object()
    monkeypatch.setattr(rag_prompt, "_retriever_instance", sentinel)
    assert judge_validity(root, _units(root, KIND_GUIDE)["如姬"], "valid", "", "2026-12-17") == 0
    assert rag_prompt._retriever_instance is sentinel


def test_judge_combo_pair_writes_every_block(tmp_path: Path) -> None:
    root = _root(tmp_path)
    judge_validity(root, _units(root, KIND_COMBO)["孟尝君 + 黄月英"], "invalid", "", "2026-12-17")
    blocks = [block for block in _read(root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_COMBO])
              if block["hero_a"] == "孟尝君"]
    assert len(blocks) == 3
    assert {block["is_current"] for block in blocks} == {"false"}
    assert all(block["validity"]["verdict"] == "invalid" for block in blocks)
    # 组合块没有 content_md5 时按内容字段补算指纹，供重建沿用
    assert len({block["validity"]["content_md5"] for block in blocks}) == 3


def test_judge_rejects_without_touching_file(tmp_path: Path) -> None:
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE]
    before = path.read_text(encoding="utf-8")
    unit = _units(root, KIND_GUIDE)["如姬"]
    with pytest.raises(ValueError, match="未知判定结论"):
        judge_validity(root, unit, "maybe", "", "2026-12-17")
    # 判定页打开期间语料被重建、块已不在：拒绝写入而不是写丢
    ghost = replace(unit.blocks[0], block_id="guide_如姬_9")
    with pytest.raises(ValueError, match="已找不到该条目的块"):
        judge_validity(root, replace(unit, blocks=(ghost,)), "valid", "", "2026-12-17")
    assert path.read_text(encoding="utf-8") == before


def test_judge_failure_leaves_file_untouched(tmp_path: Path, monkeypatch) -> None:
    root = _root(tmp_path)
    path = root / "data" / "rag_corpus" / service.CORPUS_FILES[KIND_GUIDE]
    before = path.read_text(encoding="utf-8")

    def _boom(_path):
        raise OSError("磁盘已满")

    monkeypatch.setattr(service, "snapshot_to_backups", _boom)
    with pytest.raises(OSError, match="磁盘已满"):
        judge_validity(root, _units(root, KIND_GUIDE)["如姬"], "invalid", "", "2026-12-17")
    assert path.read_text(encoding="utf-8") == before


def test_reset_retriever_drops_singleton() -> None:
    from src.scraper.ai import rag_prompt

    rag_prompt._retriever_instance = object()
    rag_prompt.reset_retriever()
    assert rag_prompt._retriever_instance is None
