# -*- coding: utf-8 -*-
"""向量索引重建前后「检索让路」的编排测试（src/business/rag/retriever_lifecycle.py）。"""

from __future__ import annotations

import pytest
from src.business.rag import retriever_lifecycle
from src.scraper.ai import rag_prompt


@pytest.mark.parametrize(("module", "args", "expected"), [
    ("src.rag.indexer", [], True),
    ("src.scripts.maintain_rag", ["--force", "--build-index"], True),
    ("src.scripts.maintain_rag", ["--force"], False),
    ("src.scripts.maintain_rag", ["--force", "--only", "元规则"], False),
    ("src.scripts.prejudge_validity", ["--kind", "combo"], False),
    ("src.scripts.fetch_recheck_models", [], False),
])
def test_is_index_rebuild_covers_standalone_and_corpus_chained_rebuilds(module, args, expected) -> None:
    """会重建向量索引的命令只有两种：单独重建，或语料重建后联动重建。"""
    assert retriever_lifecycle.is_index_rebuild(module, args) is expected


def test_suspend_releases_index_client(monkeypatch) -> None:
    released: list[str] = []
    monkeypatch.setattr("src.rag.retriever.release_index_client", lambda: released.append("release"))

    retriever_lifecycle.suspend_retrieval_for_rebuild()

    assert released == ["release"]


def test_resume_after_rebuild_reopens_index_and_drops_cached_corpus(monkeypatch) -> None:
    """任务收尾：撤销让路，并作废进程内 Retriever 单例（内存语料与集合都停在重建前）。"""
    calls: list[str] = []
    monkeypatch.setattr("src.rag.retriever.resume_index_client",
                        lambda: calls.append("resume") or True)
    monkeypatch.setattr(rag_prompt, "reset_retriever", lambda: calls.append("reset"))

    retriever_lifecycle.resume_retrieval_after_rebuild()

    assert calls == ["resume", "reset"]


def test_resume_without_suspension_leaves_retriever_alone(monkeypatch) -> None:
    """没让过路（任务没启动成功，或启动的不是索引重建）：恢复是空操作，不白作废检索器。"""
    monkeypatch.setattr("src.rag.retriever.resume_index_client", lambda: False)
    monkeypatch.setattr(rag_prompt, "reset_retriever",
                        lambda: pytest.fail("不应作废检索器单例"))

    retriever_lifecycle.resume_retrieval_after_rebuild()
