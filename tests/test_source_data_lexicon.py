# -*- coding: utf-8 -*-
"""数据源变更词表测试：机制关键词启发式，以及下沉后 diff 脚本与分诊服务共用同一份。"""

from src.business.rag.source_data_lexicon import FIELD_LABELS, MECH_KEYWORDS, is_mechanism_like
from src.scripts import diff_source_data as dsd


def test_is_mechanism_like_matches_keywords_and_handles_empty():
    assert is_mechanism_like("造成伤害后摸牌", set(MECH_KEYWORDS))
    assert not is_mechanism_like("体力:6→4", set(MECH_KEYWORDS))
    assert not is_mechanism_like("", set(MECH_KEYWORDS))
    assert not is_mechanism_like("任意文本", set())


def test_diff_script_shares_the_sunk_lexicon():
    """diff_source_data 与分诊服务必须用同一份词表与字段中文名（不得各留一份漂移）。"""
    assert dsd.MECH_KEYWORDS is MECH_KEYWORDS
    assert dsd.is_mechanism_like is is_mechanism_like
    assert FIELD_LABELS["max_hp"] == "体力" and FIELD_LABELS["settlement"] == "结算"
