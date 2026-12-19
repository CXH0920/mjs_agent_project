# -*- coding: utf-8 -*-
"""索引构建标记（src/rag/index_build_marker.py）测试。"""

from __future__ import annotations

import pytest
from src.rag import config
from src.rag import index_build_marker as marker


def test_marker_sits_beside_index_dir(tmp_path, monkeypatch) -> None:
    """标记在索引目录之外并列：目录重建时会被整目录删除，放里面必然丢失。"""
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    assert marker.marker_path() == tmp_path / "chroma.building"


def test_mark_then_clear(tmp_path, monkeypatch) -> None:
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    assert marker.building_since() is None  # 索引目录尚不存在（首次构建）也不抛
    marker.mark_building()  # 父目录缺失时一并创建
    since = marker.building_since()
    assert since and since != "时间未知"
    marker.clear_building()
    assert marker.building_since() is None
    marker.clear_building()  # 重复清除静默


def test_empty_marker_counts_as_building(tmp_path, monkeypatch) -> None:
    """创建与写入之间被中断：文件在即算「在」，不得因内容为空被当成没有标记。"""
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "chroma")
    marker.marker_path().write_text("", encoding="utf-8")
    assert marker.building_since() == "时间未知"


def test_mark_failure_aborts_instead_of_silent(tmp_path, monkeypatch) -> None:
    """标记写不出来不得继续重建：没有标记的不完整索引会被判成最新。"""
    (tmp_path / "blocker").write_text("x", encoding="utf-8")  # 父路径位置是个文件
    monkeypatch.setattr(config, "CHROMA_DIR", tmp_path / "blocker" / "chroma")
    with pytest.raises(RuntimeError, match="已中止重建"):
        marker.mark_building()


def test_building_since_for_given_dir(tmp_path) -> None:
    """新鲜度判定的 root 未必是配置目录：按给定索引目录推算，互不串扰。"""
    index_dir = tmp_path / "a" / "chroma"
    assert marker.building_since(index_dir) is None
    marker.marker_path(index_dir).parent.mkdir(parents=True)
    marker.marker_path(index_dir).write_text("2026-12-19 14:02:00", encoding="utf-8")
    assert marker.building_since(index_dir) == "2026-12-19 14:02:00"
    assert marker.building_since(tmp_path / "b" / "chroma") is None
