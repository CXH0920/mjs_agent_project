# -*- coding: utf-8 -*-
"""merge_curated 测试：重跑构建时保留人工 / LLM 精化的索引字段。

旧语料存在却读不出时中止构建：接着写盘会拿没有精化字段的新语料覆盖掉精化结果的唯一副本，
不能静默当作「没有精化」。
"""

from __future__ import annotations

import json

import pytest
from src.scripts.rag_curated import merge_curated

_CURATED = {"timing": ["精化值"], "trigger_condition": [], "keywords": [], "related": [],
            "method": "manual", "updated_at": "2026-12-01"}


def _blocks() -> list[dict]:
    """新建语料块（merge_curated 原地修改，逐用例新建）。"""
    return [{"block_id": "hero_1_skill_甲", "timing": ["规则抽取"], "trigger_condition": [],
             "keywords": [], "related": []}]


def test_old_corpus_with_bom_keeps_curated(tmp_path) -> None:
    """编辑器存出的 BOM 不是读不出：照常合并，精化值覆盖规则抽取值。"""
    old = tmp_path / "old.json"
    old.write_text(json.dumps([{"block_id": "hero_1_skill_甲", "curated": _CURATED}], ensure_ascii=False),
                   encoding="utf-8-sig")
    blocks = _blocks()
    assert merge_curated(blocks, str(old)) == 1
    assert blocks[0]["timing"] == ["精化值"]


def test_missing_old_corpus_merges_nothing(tmp_path) -> None:
    """首次构建没有旧语料：视为没有精化，不是错误。"""
    blocks = _blocks()
    assert merge_curated(blocks, str(tmp_path / "absent.json")) == 0
    assert blocks[0]["timing"] == ["规则抽取"]


@pytest.mark.parametrize("payload, reason", [
    ('[{"block_id": "hero_1_skill_甲", "curated": {"timing": ["精化值"]', "读取或解析失败"),  # JSON 半截
    ('{"blocks": []}', "根不是数组"),
    ('[{"name": "甲"}]'.encode("gbk"), "读取或解析失败"),  # 不是 UTF-8
])
def test_unreadable_old_corpus_aborts_instead_of_dropping_curated(tmp_path, capsys, payload, reason) -> None:
    """旧语料存在却读不出：退出码 1 并说明原因与文件位置，不带着「没有精化」的结果继续。"""
    old = tmp_path / "old.json"
    old.write_bytes(payload if isinstance(payload, bytes) else payload.encode("utf-8"))
    blocks = _blocks()

    with pytest.raises(SystemExit) as exc:
        merge_curated(blocks, str(old))

    assert exc.value.code == 1
    assert "curated" not in blocks[0]
    out = capsys.readouterr().out
    assert f"旧语料读不出（{reason}" in out and str(old) in out and "未覆盖" in out
