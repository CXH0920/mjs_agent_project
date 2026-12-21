# -*- coding: utf-8 -*-
"""向量索引重建前后的「检索让路」（retriever_lifecycle.py）。

重建由子进程整目录删除旧索引，Windows 上只要有进程占着索引里的文件就删不掉。
GUI 进程检索过一次就一直占着，所以凡从 GUI 启动重建（知识库维护页、首启向导的
一键修复）都走这一对：启动前关闭本进程的索引连接并暂停检索，任务收尾时恢复。
连接的登记与让路状态在 src.rag.retriever，这里只做编排（UI 不直连 rag）。
"""

from __future__ import annotations


def is_index_rebuild(module: str, args: list[str]) -> bool:
    """该维护命令是否会重建向量索引：单独重建，或语料重建后联动重建。"""
    return module.endswith("indexer") or "--build-index" in args


def suspend_retrieval_for_rebuild() -> None:
    """重建任务启动前：关闭本进程占着的索引连接，暂停检索到任务收尾。"""
    from src.rag.retriever import release_index_client  # noqa: PLC0415 — 按需引入，不把 rag 依赖链拖进 UI 模块加载

    release_index_client()


def resume_retrieval_after_rebuild() -> None:
    """重建任务收尾（无论成败）：恢复检索；下次检索重新打开索引并重读语料。"""
    from src.rag.retriever import resume_index_client  # noqa: PLC0415
    from src.scraper.ai import rag_prompt  # noqa: PLC0415

    if resume_index_client():
        # 内存语料与集合都停在重建前：作废单例，下次检索重新加载
        rag_prompt.reset_retriever()
