# -*- coding: utf-8 -*-
"""load_hero_briefs 测试：正常读取、文件缺失回退、heroes.json 结构畸形时同样回退而不抛出。

主窗口装配知识库维护页时不包 try：这里一旦抛出，应用启动会在半截界面处中断。
"""

from __future__ import annotations

import json
import logging

import pytest
from src.business.rag.hero_brief import load_hero_briefs


def _write_heroes(tmp_path, payload) -> None:
    data_dir = tmp_path / "data"
    data_dir.mkdir(exist_ok=True)
    (data_dir / "heroes.json").write_text(
        payload if isinstance(payload, str) else json.dumps(payload, ensure_ascii=False),
        encoding="utf-8")


def test_loads_names_positions_and_skill_lines(tmp_path):
    _write_heroes(tmp_path, [
        {"name": "诸葛亮", "position": "控制", "skills": [
            {"name": "观星", "description": "摸牌阶段", "settlement": "亮出牌堆顶 X 张"},
            {"name": "空城", "description": "锁定技"}]},
        {"name": "", "skills": []},
    ])
    names, positions, skills = load_hero_briefs(tmp_path)
    assert names == {"诸葛亮"}
    assert positions == {"诸葛亮": "控制"}
    assert skills == {"诸葛亮": "观星：摸牌阶段　结算：亮出牌堆顶 X 张\n空城：锁定技"}


def test_missing_file_falls_back_to_given_names(tmp_path):
    names, positions, skills = load_hero_briefs(tmp_path, {"关羽", "张飞"})
    assert (names, positions, skills) == ({"关羽", "张飞"}, {}, {})


@pytest.mark.parametrize("payload", [
    '[{"name": "关羽", "skills": null}]',  # skills 为 null
    '{"name": "关羽", "skills": []}',  # 根不是数组
    '["关羽"]',  # 条目不是对象
    '[{"name": "关羽", "skills": ["观星"]}]',  # 技能不是对象
    '[{"name": "关羽"',  # JSON 被截断
])
def test_malformed_file_falls_back_instead_of_raising(tmp_path, caplog, payload):
    _write_heroes(tmp_path, payload)
    with caplog.at_level(logging.WARNING, logger="src.business.rag.hero_brief"):
        names, positions, skills = load_hero_briefs(tmp_path, {"关羽"})
    assert (names, positions, skills) == ({"关羽"}, {}, {})
    assert "heroes.json 读取失败" in caplog.text
