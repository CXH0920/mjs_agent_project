# -*- coding: utf-8 -*-
"""Retriever.search 过滤语义测试（内存块索引，不依赖 chromadb）。"""
import sys
from types import SimpleNamespace

import pytest
from src.rag import config as rag_config
from src.rag import embedder as embedder_mod
from src.rag.retriever import Retriever


def _fake_blocks():
    """每次返回全新语料，用例间零共享状态（此前模块级 FAKE_BLOCKS 曾被原地改写）。"""
    blocks = [
        ("hero_甲_skill_1", "【武将技能】甲｜魏｜攻击\n技能：奇画策算\n时机：出牌阶段\n描述：出牌阶段摸2张牌",
         {"block_id": "hero_甲_skill_1", "kind": "hero", "hero": "甲", "skill": "奇画策算"}),
        ("hero_乙_skill_1", "【武将技能】乙｜蜀｜防御\n技能：奇智佐谋\n时机：出牌阶段\n描述：出牌阶段出杀限1次",
         {"block_id": "hero_乙_skill_1", "kind": "hero", "hero": "乙", "skill": "奇智佐谋"}),
        ("hero_丙_skill_1", "【武将技能】丙｜吴｜辅助\n技能：万军取首\n时机：出牌阶段\n描述：出牌阶段造成伤害时摸1张",
         {"block_id": "hero_丙_skill_1", "kind": "hero", "hero": "丙", "skill": "万军取首"}),
        ("guide_丁_1", "【武将攻略】丁｜思路\n出牌阶段可以弃置一张牌然后摸一张牌",
         {"block_id": "guide_丁_1", "kind": "guide", "hero": "丁"}),
    ]
    for _bid, _text, meta in blocks:
        meta.setdefault("is_current", "true")
        meta.setdefault("as_of", "2026-08-28")
    return blocks


class FakeRetriever(Retriever):
    """注入内存块并屏蔽向量检索，专测关键词兜底的过滤语义。

    语料经生产同款 _set_blocks 注入（id2meta/id2text/hero_index 与关键词
    倒排全部由真实代码构建），仅屏蔽向量检索——生产索引结构的变动会
    直接反映到本文件测试，而不是被复刻的假索引掩盖。
    """

    def __init__(self, blocks):
        super().__init__()
        self._set_blocks(blocks)
        self.wheres = []  # 逐次记录下推给向量侧的 where 条件

    def _vector_search(self, query, where=None, n=30):
        self.wheres.append(where)
        return []


def test_heroes_filter_blocks_keyword_fallback_leak():
    """回归：关键词兜底命中时不得把非目标武将的块注入结果。"""
    retriever = FakeRetriever(_fake_blocks())
    results = retriever.search("出牌阶段摸2张牌", heroes=["甲"], top_k=10)
    heroes_in_results = {item["metadata"].get("hero") for item in results}
    assert heroes_in_results == {"甲"}


def test_heroes_filter_supports_multiple_heroes():
    retriever = FakeRetriever(_fake_blocks())
    results = retriever.search("出牌阶段", heroes=["甲", "乙"], top_k=10)
    heroes_in_results = {item["metadata"].get("hero") for item in results}
    assert heroes_in_results == {"甲", "乙"}


def test_no_heroes_keeps_keyword_hits():
    """未指定 heroes 时关键词兜底行为不变。"""
    retriever = FakeRetriever(_fake_blocks())
    results = retriever.search("出牌阶段", top_k=10)
    assert len(results) >= 3


def test_stale_blocks_excluded_regardless_of_heroes():
    """is_current=false 的块仍被剔除（原有语义不回退）。"""
    blocks = _fake_blocks()
    blocks[1][2]["is_current"] = "false"  # 改的是本用例私有副本，无跨用例污染
    retriever = FakeRetriever(blocks)
    results = retriever.search("出牌阶段", heroes=["甲", "乙"], top_k=10)
    heroes_in_results = {item["metadata"].get("hero") for item in results}
    assert heroes_in_results == {"甲"}


def test_hero_blocks_excludes_stale_blocks():
    """hero_blocks 与 search 的默认口径一致：is_current=false 的过时块不返回。

    此前不过滤，时间轴判定的过时攻略块经此路径绕过版本过滤注入 prompt。
    """
    blocks = _fake_blocks()
    blocks[2][2]["is_current"] = "false"
    retriever = FakeRetriever(blocks)
    assert [it["block_id"] for it in retriever.hero_blocks("甲")] == ["hero_甲_skill_1"]
    assert retriever.hero_blocks("丙") == []                       # 仅有过时块 → 空
    assert [it["block_id"] for it in retriever.hero_blocks("丁")] == ["guide_丁_1"]
    assert all(it["source"] == "hero" for it in retriever.hero_blocks("甲"))


# ---------------------------------------------------------------
# exclude_kinds：不参与召回的语料类型（已由其他途径确定性拿到、注定被丢弃）
# ---------------------------------------------------------------


def test_exclude_kinds_filters_keyword_path():
    """关键词兜底走内存索引、绕过向量侧 where，排除类型须在此同步剔除。

    未排除时「出牌阶段」命中的三个 hero 块占满纯关键词上限，guide 块被挤掉。
    """
    retriever = FakeRetriever(_fake_blocks())
    assert {it["metadata"]["kind"] for it in retriever.search("出牌阶段", top_k=10)} == {"hero"}
    results = retriever.search("出牌阶段", top_k=10, exclude_kinds=("hero",))
    assert [it["block_id"] for it in results] == ["guide_丁_1"]


def test_exclude_kinds_pushed_down_to_vector_where():
    """向量侧以 kind $nin 下推；默认调用的 where 保持原样。"""
    retriever = FakeRetriever(_fake_blocks())
    retriever.search("内容", top_k=5)
    assert retriever.wheres[-1] == {"is_current": "true"}
    retriever.search("内容", top_k=5, exclude_kinds=("hero", "classification"))
    assert retriever.wheres[-1] == {
        "$and": [{"is_current": "true"}, {"kind": {"$nin": ["hero", "classification"]}}]}
    retriever.search("内容", heroes=["甲"], top_k=5, exclude_kinds=("hero",))
    assert retriever.wheres[-1] == {
        "$and": [{"is_current": "true"}, {"hero": {"$in": ["甲"]}},
                 {"kind": {"$nin": ["hero"]}}]}


# ---------------------------------------------------------------
# collection 建连的编码器指纹校验（04 审查 P2：索引-编码器必须同源）
# ---------------------------------------------------------------

def _patch_chroma(monkeypatch, tmp_path, metadata):
    """注入假 chromadb：get_collection 返回带指定 metadata 的集合。"""
    coll = SimpleNamespace(metadata=metadata)
    client = SimpleNamespace(get_collection=lambda name: coll)
    monkeypatch.setitem(sys.modules, "chromadb",
                        SimpleNamespace(PersistentClient=lambda path: client))
    monkeypatch.setattr(rag_config, "CHROMA_DIR", tmp_path / "chroma")
    return coll


def test_collection_rejects_missing_fingerprint(monkeypatch, tmp_path):
    """旧版本构建的无章索引：拒绝服务并指引重建，不静默继续查询。"""
    _patch_chroma(monkeypatch, tmp_path, metadata={})
    retriever = Retriever()
    with pytest.raises(RuntimeError, match="缺少编码器指纹"):
        retriever.collection


def test_collection_rejects_fingerprint_mismatch(monkeypatch, tmp_path):
    """换过编码器的旧索引：拒绝服务，错误信息带两侧指纹与重建指引。"""
    _patch_chroma(monkeypatch, tmp_path,
                  metadata={"encoder_fingerprint": "onnx:oldenc"})
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint",
                        lambda: "onnx:newenc")
    retriever = Retriever()
    with pytest.raises(RuntimeError, match="指纹不匹配") as excinfo:
        retriever.collection
    assert "onnx:oldenc" in str(excinfo.value)
    assert "onnx:newenc" in str(excinfo.value)


def test_collection_accepts_matching_fingerprint(monkeypatch, tmp_path):
    """指纹一致的正常路径：建连成功并缓存，后续访问不再重连。"""
    coll = SimpleNamespace(metadata={"encoder_fingerprint": "onnx:testfp"})
    calls = []

    def _get(name):
        calls.append(name)
        return coll

    client = SimpleNamespace(get_collection=_get)
    monkeypatch.setitem(sys.modules, "chromadb",
                        SimpleNamespace(PersistentClient=lambda path: client))
    monkeypatch.setattr(rag_config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint",
                        lambda: "onnx:testfp")
    retriever = Retriever()
    assert retriever.collection is coll
    assert retriever.collection is coll
    assert calls == ["mjs_rag_v1"]  # 第二次命中缓存，未重连


def test_collection_rejects_unfinished_index(monkeypatch, tmp_path):
    """写入阶段被中断（构建标记在）：与指纹错配同样拒绝服务，不查条数不可信的库。"""
    from src.rag import index_build_marker as marker

    _patch_chroma(monkeypatch, tmp_path, metadata={"encoder_fingerprint": "onnx:testfp"})
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint", lambda: "onnx:testfp")
    marker.marker_path().parent.mkdir(parents=True, exist_ok=True)
    marker.marker_path().write_text("2026-12-19 14:02:00", encoding="utf-8")
    retriever = Retriever()
    with pytest.raises(RuntimeError, match="重建未完成") as excinfo:
        retriever.collection
    # 文案见需求 5.4「检索被拒绝时」
    assert str(excinfo.value) == ("向量索引重建未完成（自 2026-12-19 14:02:00 起中断），已停止检索；"
                                  "请在「知识库维护」重建向量索引")
