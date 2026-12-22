# -*- coding: utf-8 -*-
"""武将语料构建测试：.md 伴文件与入索引的 json 同源（合并精化值之后再渲染）。

脚本是模块级直跑形态，经 runpy 执行；数据路径与入口装饰（stdout 包装、崩溃日志）
都打到临时目录，时间轴置空，不读写仓库 data/。
"""

from __future__ import annotations

import json
import runpy
from pathlib import Path

from src.data import hero_timeline
from src.scripts import rag_script_io

_SCRIPT = Path(__file__).resolve().parent.parent / "src" / "scripts" / "build_rag_corpus.py"
_CURATED = {"timing": ["精化时机"], "trigger_condition": [], "target": ["精化目标"], "special_rules": [],
            "method": "manual", "updated_at": "2026-08-14"}


def _hero(hero_id: int, name: str, skill: str) -> dict:
    return {"id": hero_id, "name": name, "faction": "群", "position": "输出", "max_hp": 4, "max_hand": 5,
            "skills": [{"name": skill, "description": "出牌阶段，你可以摸一张牌。", "settlement": ""}]}


def _run_build(tmp_path: Path, monkeypatch, heroes: list[dict], old_blocks: list[dict]) -> Path:
    """在临时项目里跑一遍构建脚本，返回语料目录。"""
    data = tmp_path / "data"
    corpus = data / "rag_corpus"
    corpus.mkdir(parents=True)
    (data / "heroes.json").write_text(json.dumps(heroes, ensure_ascii=False), encoding="utf-8")
    (data / "cards.json").write_text("[]", encoding="utf-8")
    (corpus / "武将RAG语料.json").write_text(json.dumps(old_blocks, ensure_ascii=False), encoding="utf-8")
    monkeypatch.setattr(rag_script_io, "CORPUS", corpus)
    monkeypatch.setattr(rag_script_io, "project_path", lambda *parts: tmp_path.joinpath(*parts))
    monkeypatch.setattr(rag_script_io, "setup_stdout", lambda: None)
    monkeypatch.setattr(rag_script_io, "install_crash_logger", lambda _name: lambda: None)
    monkeypatch.setattr(hero_timeline, "load_timeline", lambda *_args, **_kwargs: {"events": []})
    runpy.run_path(str(_SCRIPT), run_name="__main__")
    return corpus


def test_markdown_companion_shows_curated_values(tmp_path, monkeypatch) -> None:
    """重建保留精化值后，.md 伴文件与入索引的 json 同源：语料查看器优先读 .md，
    不能还是合并前的规则抽取值（会被当成精化被重建冲掉）。"""
    heroes = [_hero(1, "甲", "技能甲"), _hero(2, "乙", "技能乙")]
    corpus = _run_build(tmp_path, monkeypatch, heroes, [
        {"block_id": "hero_1_skill_技能甲", "curated": _CURATED}])

    block = next(b for b in json.loads((corpus / "武将RAG语料.json").read_text(encoding="utf-8"))
                 if b["block_id"] == "hero_1_skill_技能甲")
    md = (corpus / "武将RAG语料.md").read_text(encoding="utf-8")

    assert block["timing"] == ["精化时机"]
    headings = [line for line in md.splitlines() if line.startswith(("## ", "### "))]
    assert headings == [
        "## 武将 1 甲",
        "### hero_1_overview 武将总览",
        "### hero_1_skill_技能甲 技能甲",
        "## 武将 2 乙",
        "### hero_2_overview 武将总览",
        "### hero_2_skill_技能乙 技能乙",
    ]
    refined = md.split("### hero_1_skill_技能甲 技能甲", 1)[1].split("## 武将 2", 1)[0]
    plain = md.split("### hero_2_skill_技能乙 技能乙", 1)[1]
    assert "【时机】精化时机" in refined and "【目标】精化目标" in refined
    assert "【时机】出牌阶段" not in refined  # 精化值覆盖了规则抽取值，伴文件里不能再是后者
    # 没有精化值的技能块照旧显示规则抽取结果
    assert "【时机】出牌阶段" in plain
