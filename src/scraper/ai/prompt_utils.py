"""
名将杀 Agent - Prompt 加载与构建工具

提供 AI 批量生成中共享的 prompt 加载、构建和成本估算函数。
拆分自 ai_utils.py，消除 ai_generator.py <-> ai_playwright.py 之间的代码重复。
"""

from __future__ import annotations

import logging
from pathlib import Path

from src.config.env import (
    DEFAULT_MODEL,
    get_model_pricing,
)
from src.scraper.ai.rag_prompt import build_rag_context, build_synergy_rag_context, is_rag_enabled
from src.scraper.ai.rule_summary import load_card_system, load_core_rules

logger = logging.getLogger(__name__)


# ============================================================
# Prompt 加载
# ============================================================

def load_prompt(filepath: str | Path) -> str:
    """加载 prompt 模板文件"""
    path = Path(filepath)
    if not path.exists():
        logger.warning("Prompt 文件不存在: %s", path)
        return ""
    return path.read_text(encoding="utf-8")


# ============================================================
# 成本估算
# ============================================================

def estimate_cost_by_tokens(tokens_input: int, tokens_output: int, model: str | None = None) -> float | None:
    """根据指定模型的版本控制价格估算费用。"""
    model = model or DEFAULT_MODEL
    pricing = get_model_pricing(model)
    if pricing is None:
        return None
    cost = (
        tokens_input * pricing["input_per_million"] / 1_000_000
        + tokens_output * pricing["output_per_million"] / 1_000_000
    )
    return round(cost, 4)


def estimate_cost(hero_count: int, mode: str, model: str | None = None, use_rag: bool = True) -> dict:
    """估算批量生成成本

    Args:
        hero_count: 武将数量
        mode: "guide" 或 "synergy"
        model: 模型名称（用于查找价格）
        use_rag: True = RAG 语料注入版本，False = 经典模式（无 RAG）

    Returns:
        dict: 成本估算结果
    """
    if model is None:
        model = DEFAULT_MODEL

    if mode == "guide":
        items = hero_count
    elif mode == "synergy":
        items = hero_count * (hero_count - 1) // 2
    else:
        raise ValueError(f"未知 mode: {mode}")

    return estimate_item_cost(items, mode, model, use_rag=use_rag)


def estimate_item_cost(
    item_count: int,
    mode: str,
    model: str | None = None,
    use_rag: bool = True,
) -> dict:
    """按实际 API 请求项数估算生成成本。

    use_rag: True = RAG 语料注入版本（输入 token 更高），False = 经典模式（无 RAG）。
    """
    if model is None:
        model = DEFAULT_MODEL

    if mode == "guide":
        input_per_item = 2000 if use_rag else 800
        output_tokens = item_count * 500
    elif mode == "synergy":
        input_per_item = 3500 if use_rag else 800
        output_tokens = item_count * 200
    else:
        raise ValueError(f"未知 mode: {mode}")

    input_tokens = item_count * input_per_item
    total_tokens = input_tokens + output_tokens
    pricing = get_model_pricing(model)
    cost_cny = estimate_cost_by_tokens(input_tokens, output_tokens, model)
    message = ""
    if pricing is None:
        message = f"模型 {model} 未配置价格，无法自动估算费用"

    return {
        "mode": mode,
        "items": item_count,
        "estimated_tokens": total_tokens,
        "estimated_input_tokens": input_tokens,
        "estimated_output_tokens": output_tokens,
        "estimated_cost_cny": cost_cny,
        "model": model,
        "pricing_available": pricing is not None,
        "message": message,
    }


# ============================================================
# Prompt 构建（共享函数，消除 AIBatchGenerator 和 PlaywrightGenerator 的重复）
# ============================================================


def _skill_lines(skills: list, hero_id, rag: str, indent: str) -> list[str]:
    """技能行构建：语料块已注入时指针化省 token，未注入时保留完整描述兜底。

    判定粒度为单个技能：RAG 关闭/运行时降级/预算挤掉整块/语料落后被剔除
    （rag_prompt._drop_stale_skill_blocks）时该技能自动回退完整描述（含结算）。
    语料块 id 格式 hero_{id}_skill_{技能名} 与 build_rag_corpus.py 生成规则一致；
    格式漂移时包含判定失败，同样良性回退。按完整的 [块id] 匹配——技能名是
    另一技能名前缀时（忍/忍2），裸 id 子串会误判为已注入。
    """
    out = []
    for sk in skills or []:
        name = sk.get("name", "")
        block_id = f"hero_{hero_id}_skill_{name}"
        if rag and f"[{block_id}]" in rag:
            out.append(f"{indent}- {name}:（完整描述见 [{block_id}] 语料块）")
            continue
        line = f"{indent}- {name}: {sk.get('description', '')}"
        settlement = sk.get("settlement", "")
        if settlement:
            line += f" ｜结算：{settlement}"
        out.append(line)
    return out


def build_guide_prompt(hero: dict, rag_max_chars: int | None = None) -> str:
    """构建单个武将的攻略 prompt（含武将 ID，兼容 API 和 Browser 双模式）"""
    lines = [f"武将ID: {hero.get('id', 0)}"]
    lines.append(f"武将: {hero.get('name', '')}")
    lines.append(f"势力: {hero.get('faction', '')}")
    lines.append(f"定位: {hero.get('position', '')}")
    lines.append(f"体力: {hero.get('max_hp', 4)}  手牌: {hero.get('max_hand', 4)}")
    lines.append(f"性别: {hero.get('gender', '男')}")
    lines.append(f"难度: {hero.get('difficulty', 2)}")
    rag = build_rag_context(hero, max_chars=rag_max_chars)
    if hero.get("skills"):
        lines.append("")
        lines.append("技能:")
        lines.extend(_skill_lines(hero["skills"], hero.get("id", 0), rag, "  "))
    if rag:
        lines.extend(["", rag])
    if is_rag_enabled() and rag:
        # RAG 开：card 块向量召不回，兜底注入卡牌体系段防战法/装备牌名串味
        card_sys = load_card_system()
        if card_sys:
            lines.extend(["", card_sys])
    else:
        # 无 RAG 或 RAG 运行时降级（上下文为空）：注入核心规则摘要兜底。
        # 卡牌体系段是核心规则摘要的子集，降级时只给前者反而弱于无 RAG 路径
        rules = load_core_rules()
        if rules:
            lines.extend(["", rules])
    return "\n".join(lines)


def build_synergy_prompt(hero_a: dict, hero_b: dict, rag_max_chars: int | None = None) -> str:
    """构建武将对的相性评分 prompt（含武将 ID + 可选 RAG 语料，兼容 API 和 Browser 双模式）"""
    rag = build_synergy_rag_context(hero_a, hero_b, max_chars=rag_max_chars)

    def hero_block(label: str, h: dict) -> list[str]:
        lines = [f"## {label}: {h.get('name', '')} (ID={h.get('id', 0)})"]
        lines.append(f"  势力: {h.get('faction', '')}")
        lines.append(f"  定位: {h.get('position', '')}")
        lines.append(f"  体力/手牌: {h.get('max_hp', 4)}/{h.get('max_hand', 4)}")
        if h.get("skills"):
            lines.append("  技能:")
            lines.extend(_skill_lines(h["skills"], h.get("id", 0), rag, "    "))
        return lines

    lines = []
    lines.extend(hero_block("武将 A", hero_a))
    lines.append("")
    lines.extend(hero_block("武将 B", hero_b))
    if rag:
        lines.extend(["", rag])
    if is_rag_enabled() and rag:
        # RAG 开：card 块向量召不回，兜底注入卡牌体系段防战法/装备牌名串味
        card_sys = load_card_system()
        if card_sys:
            lines.extend(["", card_sys])
    else:
        # 无 RAG 或 RAG 运行时降级（上下文为空）：注入核心规则摘要兜底，
        # 口径同 build_guide_prompt
        rules = load_core_rules()
        if rules:
            lines.extend(["", rules])
    return "\n".join(lines)
