# -*- coding: utf-8 -*-
"""组合语料构建测试：csv 亮点读取（BOM 容错 + 读到数据行却 0 命中即失败）。

脚本是模块级直跑形态，经 runpy 执行；输入与输出都打到临时项目（脚本按工作目录找
data/raw_guides/jinxia/combos），不读写仓库 data/。
"""

from __future__ import annotations

import json
import runpy
from pathlib import Path

import pytest
from src.scripts import rag_script_io

_SCRIPT = Path(__file__).resolve().parent.parent / "src" / "scripts" / "build_combo_corpus.py"
_SERIES_CSV = "bilibili_videos_weijiang.csv"
_MD_SOURCES = ("强力组合.md", "巴清搭配.md", "平阳公主强势组合盘点.md", "孟尝君 + 黄月英.md")
_SERIES_HEADER = "BV号,武将1,武将2,描述,标题,作者,发布时间"
_SERIES_ROWS = "BV1,甲,乙,甲乙配合的亮点,标题,作者,2026-01-01\n"
# 手录文件首列就是武将名：BOM 粘在首列名上时整行都对不上武将名
_IMPORT_TEXT = "武将1,武将2,描述,实战评价,底层解析,导入日期\n甲,乙,手录亮点,,,2026-01-01\n"


def _run_build(tmp_path: Path, monkeypatch, series_csv: str, import_csv: str | None = None) -> Path:
    """在临时项目里跑一遍构建脚本（系列 csv / 手录 csv 取给定文本），返回组合语料目录。"""
    combos = tmp_path / "data" / "raw_guides" / "jinxia" / "combos"
    combos.mkdir(parents=True)
    for name in _MD_SOURCES:
        (combos / name).write_text("", encoding="utf-8")
    (combos / _SERIES_CSV).write_text(series_csv, encoding="utf-8")
    if import_csv is not None:
        (combos / "combos_import.csv").write_text(import_csv, encoding="utf-8")
    (tmp_path / "data" / "heroes.json").write_text(
        json.dumps([{"id": 1, "name": "甲"}, {"id": 2, "name": "乙"}], ensure_ascii=False), encoding="utf-8")
    corpus = tmp_path / "data" / "rag_corpus"
    corpus.mkdir()
    monkeypatch.chdir(tmp_path)  # 脚本按工作目录定 raw_guides 的位置
    monkeypatch.setattr(rag_script_io, "CORPUS", corpus)
    monkeypatch.setattr(rag_script_io, "project_path", lambda *parts: tmp_path.joinpath(*parts))
    monkeypatch.setattr(rag_script_io, "setup_stdout", lambda: None)
    monkeypatch.setattr(rag_script_io, "install_crash_logger", lambda _name: lambda: None)
    runpy.run_path(str(_SCRIPT), run_name="__main__")
    return corpus


def _blocks(corpus: Path) -> list[dict]:
    return json.loads((corpus / "组合RAG语料.json").read_text(encoding="utf-8"))


def test_bom_series_csv_keeps_bv_numbers(tmp_path, monkeypatch) -> None:
    """系列 csv 带 BOM（Excel「CSV UTF-8」另存）时照常读出亮点与 BV 号：BOM 粘在首列名「BV号」上，
    此前每行的 BV 号都读成空串，任务照样显示成功。"""
    text = _SERIES_HEADER + "\n" + _SERIES_ROWS
    plain = _blocks(_run_build(tmp_path / "plain", monkeypatch, text))
    with_bom = _blocks(_run_build(tmp_path / "bom", monkeypatch, "\ufeff" + text))

    assert [(b["highlight"], b["bv"]) for b in plain] == [("甲乙配合的亮点", "BV1")]
    assert [(b["highlight"], b["bv"]) for b in with_bom] == [("甲乙配合的亮点", "BV1")]


def test_bom_import_csv_rows_are_parsed(tmp_path, monkeypatch) -> None:
    """手录 csv 带 BOM 时照常并入亮点：此前首列名「武将1」多了 BOM，每行都对不上武将名，
    静默解析出 0 行（日志「手录导入组合: 0」）而任务显示成功。"""
    corpus = _run_build(tmp_path, monkeypatch, _SERIES_HEADER + "\n" + _SERIES_ROWS, "\ufeff" + _IMPORT_TEXT)

    assert [b["highlight"] for b in _blocks(corpus)] == ["甲乙配合的亮点；手录亮点"]


def test_header_only_csv_builds_without_highlights(tmp_path, monkeypatch) -> None:
    """只有表头的空 csv 是合法输入：0 条亮点，照常构建。"""
    assert _blocks(_run_build(tmp_path, monkeypatch, _SERIES_HEADER + "\n")) == []


def test_rows_read_but_none_matched_fails_the_build(tmp_path, monkeypatch, capsys) -> None:
    """系列 csv 读到数据行却一行都没对上武将名（如列头改名）：构建失败并说明原因，不再输出一份
    亮点全丢的组合语料而任务显示成功。"""
    renamed = _SERIES_HEADER.replace("武将1", "武将A") + "\n" + _SERIES_ROWS

    with pytest.raises(SystemExit) as excinfo:
        _run_build(tmp_path, monkeypatch, renamed)

    assert excinfo.value.code == 1
    assert _SERIES_CSV in capsys.readouterr().out
    assert not (tmp_path / "data" / "rag_corpus" / "组合RAG语料.json").exists()
