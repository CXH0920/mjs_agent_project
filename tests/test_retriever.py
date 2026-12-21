# -*- coding: utf-8 -*-
"""Retriever.search 过滤语义测试（内存块索引，不依赖 chromadb）。

collection 建连与「向量索引重建前释放连接」另有一组用例（假 chromadb）；其中
Windows 上的一例用真实 chromadb 复现索引文件占用锁，装不了 chromadb 时跳过。"""
import logging
import os
import shutil
import sys
import threading
import time
from types import SimpleNamespace

import pytest
from src.rag import config as rag_config
from src.rag import embedder as embedder_mod
from src.rag.retriever import Retriever, release_index_client, resume_index_client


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


# ---------------------------------------------------------------
# 向量索引连接的登记与「重建让路」：重建由子进程整目录删除旧索引，
# Windows 上本进程占着索引文件就删不掉——重建前关连接、恢复前不建连
# ---------------------------------------------------------------

def _patch_closable_chroma(monkeypatch, tmp_path, close=None):
    """假 chromadb：每次建连都记一笔，客户端带 close（默认记序号，可换成会抛错的）。"""
    clients, closed = [], []

    def _client(path):
        index = len(clients)
        client = SimpleNamespace(
            get_collection=lambda name: SimpleNamespace(
                metadata={"encoder_fingerprint": "onnx:testfp"}, opened=index),
            close=close or (lambda: closed.append(index)))
        clients.append(client)
        return client

    monkeypatch.setitem(sys.modules, "chromadb", SimpleNamespace(PersistentClient=_client))
    monkeypatch.setattr(rag_config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint", lambda: "onnx:testfp")
    return clients, closed


def test_release_closes_index_clients_and_pauses_retrieval_until_resumed(monkeypatch, tmp_path):
    """重建前释放：检索打开过的客户端全部关掉；恢复前旧实例与新建实例都不再建连；
    恢复后重新打开，拿到的是新连接（旧连接指向已删除的目录）。"""
    clients, closed = _patch_closable_chroma(monkeypatch, tmp_path)
    old = Retriever()
    old.collection  # 建连一次
    assert len(clients) == 1

    release_index_client()

    assert closed == [0]
    with pytest.raises(RuntimeError, match="正在重建"):
        old.collection
    with pytest.raises(RuntimeError, match="正在重建"):
        Retriever().collection  # 重建期间新建的实例同样不建连
    assert len(clients) == 1
    assert resume_index_client() is True

    assert old.collection.opened == 1 and len(clients) == 2


def test_release_without_open_client_pauses_new_opens_too(monkeypatch, tmp_path):
    """还没检索过就重建：释放无事可做，但重建期间第一次检索也不能建连。"""
    clients, closed = _patch_closable_chroma(monkeypatch, tmp_path)

    release_index_client()

    assert closed == []
    with pytest.raises(RuntimeError, match="正在重建"):
        Retriever().collection
    assert clients == []
    assert resume_index_client() is True


def test_resume_without_release_reports_nothing_to_resume(monkeypatch, tmp_path):
    """没让过路就没恢复：返回 False，供编排层决定是否作废检索器实例。"""
    _patch_closable_chroma(monkeypatch, tmp_path)

    assert resume_index_client() is False


def test_release_waits_for_running_query(monkeypatch, tmp_path):
    """释放与查询互斥：查询进行中不关连接（关了会查到一半断掉），等它跑完再关。"""
    started, proceed, released = threading.Event(), threading.Event(), threading.Event()
    order = []

    def _query(**kwargs):
        order.append("query:start")
        started.set()
        assert proceed.wait(10)  # 等测试放行；超时即失败，不挂死
        order.append("query:end")
        return {"ids": [[]], "documents": [[]], "distances": [[]], "metadatas": [[]]}

    coll = SimpleNamespace(metadata={"encoder_fingerprint": "onnx:testfp"}, query=_query)
    client = SimpleNamespace(get_collection=lambda name: coll, close=lambda: order.append("closed"))
    monkeypatch.setitem(sys.modules, "chromadb", SimpleNamespace(PersistentClient=lambda path: client))
    monkeypatch.setattr(rag_config, "CHROMA_DIR", tmp_path / "chroma")
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint", lambda: "onnx:testfp")
    retriever = Retriever()
    retriever._model = SimpleNamespace(
        encode=lambda text, normalize_embeddings: SimpleNamespace(tolist=lambda: [0.0, 1.0]))

    querying = threading.Thread(target=lambda: retriever._vector_search("出牌阶段"))
    querying.start()
    assert started.wait(10)
    releasing = threading.Thread(target=lambda: (release_index_client(), released.set()))
    releasing.start()

    assert not released.wait(0.3)  # 查询没跑完：释放一直在等
    assert "closed" not in order
    proceed.set()
    querying.join(10)
    releasing.join(10)

    assert released.is_set() and order == ["query:start", "query:end", "closed"]


def test_release_survives_client_close_failure(monkeypatch, tmp_path, caplog):
    """关连接出错不中断重建：记日志（索引器删目录失败会如实报原因），让路照常生效。"""
    def _broken_close():
        raise RuntimeError("boom")

    _patch_closable_chroma(monkeypatch, tmp_path, close=_broken_close)
    retriever = Retriever()
    retriever.collection

    with caplog.at_level(logging.WARNING, logger="src.rag.retriever"):
        release_index_client()

    assert "关闭向量索引连接失败" in caplog.text
    with pytest.raises(RuntimeError, match="正在重建"):
        retriever.collection


def _rmtree_eventually(path, timeout: float = 5.0) -> None:
    """释放后的删除允许有界重试：Windows 上刚关闭的文件可能正被杀毒 / 搜索索引短暂扫描
    （并行满载时窗口更长）。本进程自己占着连接时重试多久都删不掉，断言含义不变。"""
    deadline = time.monotonic() + timeout
    while True:
        try:
            shutil.rmtree(path)
            return
        except OSError:
            if time.monotonic() >= deadline:
                raise
            time.sleep(0.1)


@pytest.mark.skipif(os.name != "nt", reason="索引文件的占用锁只在 Windows 上可复现")
def test_release_lets_index_dir_be_deleted_on_windows(tmp_path, monkeypatch):
    """真实 chromadb：检索开着的连接让本进程也删不掉索引目录——重建向量索引的子进程
    同样删不掉（此前应用内检索过一次，重建必然失败）；释放连接后即可删除。"""
    chromadb = pytest.importorskip("chromadb")
    monkeypatch.setenv("ANONYMIZED_TELEMETRY", "False")  # 不往外发遥测
    index_dir = tmp_path / "chroma"
    monkeypatch.setattr(rag_config, "CHROMA_DIR", index_dir)
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint", lambda: "onnx:testfp")
    seed = chromadb.PersistentClient(path=str(index_dir))
    seed.get_or_create_collection("mjs_rag_v1", metadata={"encoder_fingerprint": "onnx:testfp"})
    seed.close()  # 只留检索路径打开的那一个连接

    retriever = Retriever()
    retriever.collection.count()

    with pytest.raises(OSError):
        shutil.rmtree(index_dir)  # 检索连接占着：删不掉
    release_index_client()
    _rmtree_eventually(index_dir)  # 释放后：删得掉
