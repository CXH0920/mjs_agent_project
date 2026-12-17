# -*- coding: utf-8 -*-
"""数据源变更词表（source_data_lexicon.py）。

数据源 diff 的机制关键词与字段中文名，供 scripts/diff_source_data.py（变更清单 CLI）
与 business/rag/rule_doc_triage_service.py（元规则分诊）共用。两者分处 scripts 与
business，业务层不得反向 import scripts，公共词表只能下沉到这里（同 doctor 下沉先例）。

新机制判定为启发式：命中关键词时只标"疑似"，不自动判定。
"""

MECH_KEYWORDS = [
    '时机', '触发', '状态', '区域', '资源', '牌型', '判定', '首次', '每轮', '回合开始时',
    '出牌阶段', '上限', '移除', '标记', '印记', '点数', '花色', '转化', '复制', '交换',
    '获得', '失去', '继承', '附加', '锁定', '限定', '濒死', '阵亡', '亡语', '卜卦',
    '烧毁', '销毁', '弃置', '装备', '距离', '伤害', '回复', '摸牌', '弃牌', '重铸',
    '洗牌', '查看', '放置', '移出', '结算', '同时', '插入', '响应', '识破', '增伤',
    '减伤', '叠加', '计数', '连用', '专属', '战法', '削弱', '增强', '资源', '印记',
]

FIELD_LABELS = {
    'max_hp': '体力', 'max_hand': '手牌上限', 'faction': '阵营', 'position': '定位',
    'title': '称号', 'gender': '性别', 'last_updated': '更新时间',
    'card_desc': '描述', 'card_detail': '详情', 'card_amount': '张数', 'card_type': '类型',
    'attack_range': '攻击范围', 'distance_mod': '距离修正', 'subtype': '细分', 'note': '备注',
    'suit': '花色', 'point': '点数', 'effect': '效果', 'settlement': '结算', 'hero': '归属武将',
}


def is_mechanism_like(text, words):
    if not text:
        return False
    for w in words:
        if w and w in text:
            return True
    return False
