# -*- coding: utf-8 -*-
"""索引构建标记（index_build_marker.py）。

向量索引重建的写入阶段会先清空旧目录再分批写入；中途失败、被取消或被杀都会
留下「能查但少一半」的索引，而按文件时间判定的新鲜度看不出来（段文件时间
可能晚于全部语料）。索引器在第一次写入动作之前创建本标记、条数核对通过后
清除；其余任何情况标记保留，直到下一次成功重建。

标记与索引目录并列而不是放在里面：目录在重建时会被整目录删除。
两个读取方：新鲜度判定（corpus_freshness.index_state → 未完成）与检索器
（Retriever.collection → 拒绝服务，生成路径降级为无语料增强）。
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from src.rag import config

logger = logging.getLogger(__name__)


def marker_path(index_dir: Path | None = None) -> Path:
    """标记文件路径；index_dir 缺省取配置的索引目录（按给定目录推算供多 root 场景）。"""
    index_dir = Path(index_dir) if index_dir is not None else config.CHROMA_DIR
    return index_dir.parent / (index_dir.name + ".building")


def mark_building() -> None:
    """声明写入阶段开始；标记写不出来就不冒进（调用方据此中止重建）。"""
    path = marker_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(time.strftime("%Y-%m-%d %H:%M:%S"), encoding="utf-8")
    except OSError as error:
        raise RuntimeError(f"无法创建索引构建标记 {path}，已中止重建: {error}") from error


def clear_building() -> None:
    """条数核对通过后清除；清除失败只告警并保留标记（多重建一次是安全方向）。"""
    try:
        marker_path().unlink(missing_ok=True)
    except OSError as error:
        logger.warning("索引构建标记清除失败，索引将显示为未完成: %s", error)


def building_since(index_dir: Path | None = None) -> str | None:
    """标记存在时返回写入开始时间，不存在返回 None。

    文件在而内容为空（创建与写入之间被中断）同样算「在」，时间记为未知。
    """
    try:
        text = marker_path(index_dir).read_text(encoding="utf-8")
    except OSError:
        return None
    return text.strip() or "时间未知"
