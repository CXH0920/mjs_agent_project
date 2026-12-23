# -*- coding: utf-8 -*-
"""索引精化工作台的渲染词汇表（审计 G4 切片 4.3）。

字段标签/提示词、字段卡片状态、清单行状态的颜色文案常量，及时效复核的展示词与
总览文案。对话框与 RefinementListPane / RefinementEditorPane 共用，避免 pane 反向 import
对话框模块造成循环；对话框模块保留 `_NOT_APPLICABLE_HINT` 等历史名字
绑定（测试经 dialog_module 读取）。
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Mapping

from src.ui.shared.style import DANGER, MUTED_TEXT, PRIMARY, SUCCESS, TONE_INFO, TONE_NEUTRAL, TONE_SUCCESS, WARNING

FIELD_LABELS = {
    "timing": "时机",
    "trigger_condition": "触发条件",
    "target": "影响对象",
    "special_rules": "结算边界",
}

FIELD_HINTS = {
    "timing": "每行一个时机锚点，如：出牌阶段、其他角色的回合结束时、常驻被动",
    "trigger_condition": "每行一个完整触发情形（时机+前提+次数写成一句话，前提交集用“且”，"
                         "多个触发器分多行），如：出牌阶段结束时，且你本回合未发动过技能；"
                         "常驻技能写：常驻生效",
    "target": "每行一个影响对象，如：一名其他角色、所有角色",
    "special_rules": "每行一条结算边界，只压缩结算说明原文，如：被封禁时首次达到条件仍算已达成",
}

NOT_APPLICABLE_HINT = "卡牌块无此字段"

# 字段卡片状态：空 / LLM 建议 / 已精化（磁盘已有内容）/ 人工修改
FIELD_STATE_LABELS = {"empty": "待填写", "llm": "LLM 建议", "saved": "已精化", "manual": "已修改"}
FIELD_STATE_TONES = {"empty": TONE_NEUTRAL, "llm": TONE_INFO, "saved": TONE_SUCCESS, "manual": TONE_SUCCESS}

# 清单行状态
ROW_STATE_TEXT = {"pending": "○ 未处理", "suggested": "◉ 已建议", "modified": "✎ 已修改",
                  "refined": "✓ 已精化", "generated": "○ 已生成", "stale": "⚠ 待复核",
                  "failed": "✕ 建议失败"}
ROW_STATE_COLOR = {"pending": MUTED_TEXT, "suggested": PRIMARY, "modified": SUCCESS,
                   "refined": SUCCESS, "generated": MUTED_TEXT, "stale": WARNING, "failed": DANGER}

# 时效复核：命中级别 → 展示词（skill=公告点名该技能的确证；hero=公告未注明技能的存疑）
REVIEW_LEVEL_LABELS = (("skill", "确证"), ("hero", "存疑"), ("card", "卡牌"))


def review_overview_text(stale_hits: Mapping[str, dict], total: int) -> str:
    """「待复核」范围的总览文案：剩余数（按确证/存疑/卡牌分列）与已复核数。"""
    stale = len(stale_hits)
    counts = Counter(hit["level"] for hit in stale_hits.values())
    breakdown = " · ".join(f"{label} {counts[level]}" for level, label in REVIEW_LEVEL_LABELS if counts[level])
    return f"待复核 {stale} 块" + (f"（{breakdown}）" if breakdown else "") + f" · 已复核 {total - stale} 块"
