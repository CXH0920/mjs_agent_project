# -*- coding: utf-8 -*-
"""卡牌语料构建测试：.md 伴文件与入索引的 json 同源（合并精化值之后再渲染）。

脚本是模块级直跑形态，经 runpy 执行；数据路径与入口装饰（stdout 包装、崩溃日志）
都打到临时目录，不读写仓库 data/。
"""

from __future__ import annotations

import json
import runpy
from pathlib import Path

from src.scripts import rag_script_io

_SCRIPT = Path(__file__).resolve().parent.parent / "src" / "scripts" / "build_card_corpus.py"
_CARDS = [
    {"id": "8", "name": "杀", "card_type": "基本牌", "card_amount": "30",
     "card_desc": "出牌阶段，对你攻击范围内的一名角色使用", "card_detail": ""},
    {"id": "9", "name": "桃", "card_type": "基本牌", "card_amount": "8",
     "card_desc": "出牌阶段，回复一名角色1点体力", "card_detail": ""},
]
_CURATED = {"timing": ["精化时机"], "trigger_condition": ["精化条件"],
            "method": "manual", "updated_at": "2026-08-14"}


def _run_build(tmp_path: Path, monkeypatch, old_blocks: list[dict]) -> Path:
    """在临时项目里跑一遍构建脚本，返回语料目录。"""
    data = tmp_path / "data"
    corpus = data / "rag_corpus"
    corpus.mkdir(parents=True)
    (data / "cards.json").write_text(json.dumps(_CARDS, ensure_ascii=False), encoding="utf-8")
    (corpus / "卡牌RAG语料.json").write_text(json.dumps(old_blocks, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(rag_script_io, "CORPUS", corpus)
    monkeypatch.setattr(rag_script_io, "project_path", lambda *parts: tmp_path.joinpath(*parts))
    monkeypatch.setattr(rag_script_io, "setup_stdout", lambda: None)
    monkeypatch.setattr(rag_script_io, "install_crash_logger", lambda _name: lambda: None)
    runpy.run_path(str(_SCRIPT), run_name="__main__")
    return corpus


def _section(md: str, block_id: str) -> str:
    return md.split(f"### {block_id}", 1)[1].split("### ", 1)[0]


def test_markdown_companion_shows_curated_values(tmp_path, monkeypatch) -> None:
    """重建保留精化值后，.md 伴文件与入索引的 json 同源：语料查看器优先读 .md，
    不能还是合并前的规则抽取值（会被当成精化被重建冲掉）。"""
    corpus = _run_build(tmp_path, monkeypatch, [
        {"block_id": "card_8_杀", "curated": _CURATED}])

    block = next(b for b in json.loads((corpus / "卡牌RAG语料.json").read_text(encoding="utf-8"))
                 if b["block_id"] == "card_8_杀")
    md = (corpus / "卡牌RAG语料.md").read_text(encoding="utf-8")

    assert block["timing"] == ["精化时机"]
    assert "【时机】精化时机" in _section(md, "card_8_杀")
    assert "【触发条件】精化条件" in _section(md, "card_8_杀")
    # 没有精化值的块照旧显示规则抽取结果，块序不变
    assert "【时机】出牌阶段" in _section(md, "card_9_桃")
    assert md.index("### card_8_杀") < md.index("### card_9_桃")
