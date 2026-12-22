# -*- coding: utf-8 -*-
"""语料有效性 AI 预判（validity_prejudge_service）：按被调整武将预判官方调整是否影响名下待判定语料。

预判只是建议，绝不自动改判定：结论写进本地缓存 data/validity_prejudge_cache.json
（不入库、不进私有数据仓），判定页据此把「预判不影响且无点名条目」的武将收进
「全部判有效」的候选，点名的条目单独标出、不进批量。失效只能由人工逐条判定。

缓存按武将存，对得上预判依据的指纹才生效——指纹覆盖该武将的调整证据与名下待判定
条目的正文，调整或语料一变旧预判即作废。脚本逐武将落盘（prejudge_validity），中途
取消不丢已完成的部分；预判失败的不算数，下次重跑会再试。

大模型调用与分诊脚本同一套做法：无响应（生成器内部重试已耗尽，多为 429 限流）
冷却后重试一次；输出不合法重试一次后记「预判失败」，不伪装成「不影响」。

纯函数、无 Qt。
"""

from __future__ import annotations

import hashlib
import json
import logging
import time
from collections.abc import Callable, Iterable
from dataclasses import replace
from datetime import date
from pathlib import Path

from src.business.rag.corpus_validity_service import (
    KIND_GUIDE,
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    PREJUDGE_VERDICTS,
    HeroGroup,
    Prejudgment,
    ValidityUnit,
    group_units_by_hero,
)
from src.data.json_repository import atomic_write_json

logger = logging.getLogger(__name__)

CACHE_FILE = "validity_prejudge_cache.json"
# 供应商按分钟配额限流（HTTP 429）：生成器重试耗尽后先冷却再由本模块重试一次
RATE_LIMIT_COOLDOWN_SECONDS = 60.0
# 单块正文进提示词的上限：超长只取开头，结论随之带截断块数（truncated_blocks）——
# 没看全正文的预判在判定页提示「长文只看了开头」，也不进「全部判有效」
MAX_BLOCK_CHARS = 1200

SYSTEM_PROMPT = (
    "你是名将杀（三国杀类）游戏的知识库维护助手。官方对武将做了调整，知识库里有一部分"
    "按旧版本撰写的攻略 / 配队语料需要人工确认是否仍然有效。请你预判：这次调整是否影响"
    "给出的语料内容。\n"
    "【判定规则】\n"
    "1. 只依据给出的「官方调整」与「待判定语料」判断，不要臆测文本之外的变化。\n"
    "2. 调整只改了数值、次数、距离、上限这类具体数字，而语料讲的是配合思路、定位、出牌顺序"
    "等不依赖该数字的内容：不影响。\n"
    "3. 语料的玩法依赖被改掉的具体机制（时机、对象范围、触发条件、技能还能不能这样用），"
    "按调整后的规则这段内容不再成立或会误导读者：影响，并在 affected 里点名这些条目。\n"
    "4. 语料没有提到被调整的技能，也不依赖其效果：不影响。\n"
    "5. 拿不准时按「影响」处理并点名存疑的条目——把已失效的内容漏过去，比多点名几条代价高。\n"
    "【输出】只输出一个 JSON 对象，不要解释：\n"
    '{"affects": true 或 false, "affected": ["条目名称", …], "reason": "一句话理由"}\n'
    "affected 只能填「待判定语料」里出现过的条目名称，原样照抄；affects 为 false 时 affected 为空数组。"
)


class InvalidPrejudgment(ValueError):
    """大模型有响应但输出不合法（JSON 破损、字段类型不对、点名了清单外的条目）。"""


# ---------------------------------------------------------------
# 缓存
# ---------------------------------------------------------------


def cache_path(root: Path) -> Path:
    return Path(root) / "data" / CACHE_FILE


def load_cache(root: Path) -> dict:
    """全部缓存条目（键见 entry_key）；缺失 / 损坏按空处理并告警（判定页每次重读快照都会走到）。"""
    path = cache_path(root)
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        return {}
    except (OSError, ValueError) as error:
        logger.warning("AI 预判缓存读取失败，按空处理 %s: %s", path, error)
        return {}
    heroes = data.get("heroes") if isinstance(data, dict) else None
    return heroes if isinstance(heroes, dict) else {}


def save_cache(root: Path, cache: dict) -> None:
    path = cache_path(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    atomic_write_json(path, {"version": 1, "heroes": cache}, indent=1)


def _row_key(row: list) -> str:
    """指纹里各行的排序键：行内嵌着列表（技能明细、块正文），统一按序列化后的文本排。"""
    return json.dumps(row, ensure_ascii=False)


def fingerprint(group: HeroGroup) -> str:
    """预判依据的指纹：该武将的调整证据 + 名下待判定条目的正文。

    只认内容、不认排列：条目与调整各自排序后再算——脚本按语料文件序归并，判定页按最近
    调整倒序归并（sort_units），名下各条的最近调整日期不同时两侧次序就不同。
    """
    payload = {
        "changes": sorted(
            ([change.hero, change.date, change.change_type, change.title, change.ref, change.note,
              [[skill["skill"], skill["before"], skill["after"], skill["note"]] for skill in change.skills]]
             for change in group.changes), key=_row_key),
        "units": sorted(([unit.kind, unit.label, [block.text for block in unit.blocks]]
                         for unit in group.units), key=_row_key),
    }
    return hashlib.md5(json.dumps(payload, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def entry_key(group: HeroGroup) -> str:
    return f"{group.units[0].kind}/{group.hero}"


def entry_of(group: HeroGroup, result: Prejudgment) -> dict:
    """写进缓存的条目：结论 + 依据指纹（指纹对不上的条目读出来即作废）。"""
    return {"fingerprint": fingerprint(group), "verdict": result.verdict,
            "affected": list(result.affected), "reason": result.reason,
            "model": result.model, "judged_at": result.judged_at}


def cached_entry(cache: dict, group: HeroGroup) -> dict | None:
    """仍对得上指纹的缓存条目；调整或语料变了返回 None。"""
    entry = cache.get(entry_key(group))
    return entry if isinstance(entry, dict) and entry.get("fingerprint") == fingerprint(group) else None


def needs_prejudgment(cache: dict, group: HeroGroup) -> bool:
    """没有可用预判（没判过，或上次预判失败）的武将才需要调用大模型。"""
    entry = cached_entry(cache, group)
    return entry is None or entry.get("verdict") == PREJUDGE_FAILED


def truncated_blocks(group: HeroGroup) -> int:
    """预判时只取了开头的语料块数（单块正文超过 MAX_BLOCK_CHARS）：结论没有看全正文。"""
    return sum(1 for unit in group.units for block in unit.blocks if len(block.text) > MAX_BLOCK_CHARS)


def prejudged_groups(root: Path, units: Iterable[ValidityUnit]) -> list[HeroGroup]:
    """按武将归并待判定单元，并把仍有效的预判挂到各武将行（判定页清单的数据来源）。"""
    cache = load_cache(root)
    groups = []
    for group in group_units_by_hero(units):
        entry = cached_entry(cache, group)
        result = None
        if entry is not None and entry.get("verdict") in PREJUDGE_VERDICTS:
            result = Prejudgment(
                verdict=entry["verdict"],
                affected=tuple(str(name) for name in entry.get("affected") or ()),
                reason=str(entry.get("reason") or ""), model=str(entry.get("model") or ""),
                judged_at=str(entry.get("judged_at") or ""), truncated=truncated_blocks(group))
        groups.append(replace(group, prejudge=result))
    return groups


# ---------------------------------------------------------------
# 提示词
# ---------------------------------------------------------------


def evidence_text(group: HeroGroup) -> str:
    """官方调整的纯文本证据：逐次调整的日期·类型·公告标题 + 各技能修改前后全文。"""
    lines: list[str] = []
    for change in group.changes:
        head = f"{change.date} · {change.change_type}"
        if change.title:
            head += f" 公告《{change.title}》"
        lines.append(head)
        if change.note and not change.skills:
            lines.append(f"  说明：{change.note}")
        for skill in change.skills:
            name = skill["skill"] or "（公告未注明技能）"
            if skill["before"] and skill["after"]:
                lines.append(f"  技能「{name}」修改前：{skill['before']}")
                lines.append(f"  技能「{name}」修改后：{skill['after']}")
            else:
                lines.append(f"  技能「{name}」：{skill['note']}")
    return "\n".join(lines)


def corpus_text(group: HeroGroup) -> str:
    """名下待判定语料：逐条「名称 + 正文」，单块超长截断。"""
    parts: list[str] = []
    for unit in group.units:
        blocks = []
        for block in unit.blocks:
            text = block.text
            if len(text) > MAX_BLOCK_CHARS:
                text = text[:MAX_BLOCK_CHARS] + "…（截断）"
            blocks.append(f"〔{block.label or block.block_id}〕\n{text}" if len(unit.blocks) > 1 else text)
        parts.append(f"### {unit.label}\n" + "\n".join(blocks))
    return "\n\n".join(parts)


def build_messages(group: HeroGroup) -> list[dict]:
    kind_label = "武将攻略" if group.units[0].kind == KIND_GUIDE else "配队语料"
    user = (f"【官方调整】武将：{group.hero}\n{evidence_text(group)}\n\n"
            f"【待判定语料】（{kind_label}，共 {len(group.units)} 条；条目名称即「### 」后那一行）\n"
            f"{corpus_text(group)}")
    return [{"role": "system", "content": SYSTEM_PROMPT}, {"role": "user", "content": user}]


# ---------------------------------------------------------------
# 调用与解析
# ---------------------------------------------------------------


def _squash(name: str) -> str:
    """条目名称的宽松比对：去掉空白（模型常把「A + B」写成「A+B」）。"""
    return "".join(str(name).split())


def parse_prejudgment(response: dict | None, group: HeroGroup) -> Prejudgment:
    """一次大模型返回 → 预判结论（model / judged_at 由 with_meta 补）；输出不合法抛 InvalidPrejudgment。"""
    from src.scraper.ai.json_extract import extract_json  # noqa: PLC0415 — scraper 依赖较重，调用时才引入

    try:
        data = extract_json(str((response or {}).get("content") or ""))
    except ValueError as exc:
        # extract_json 抛的是原生 ValueError：不转成 InvalidPrejudgment 就会被当成通道故障
        raise InvalidPrejudgment(f"输出不是合法 JSON：{exc}") from exc
    if not isinstance(data, dict):
        raise InvalidPrejudgment("输出不是 JSON 对象")
    affects = data.get("affects")
    if not isinstance(affects, bool):
        raise InvalidPrejudgment(f"affects 不是布尔值：{affects!r}")
    names = data.get("affected") or []
    if not isinstance(names, list) or not all(isinstance(name, str) for name in names):
        raise InvalidPrejudgment("affected 不是字符串数组")
    labels = {unit.label: unit.label for unit in group.units}
    by_squashed = {_squash(label): label for label in labels}
    affected: list[str] = []
    for name in names:
        label = labels.get(name.strip()) or by_squashed.get(_squash(name))
        if label is None:
            # 点名了清单里没有的条目：模型的输出已不可信，不猜它想指哪条
            raise InvalidPrejudgment(f"点名了清单里没有的条目：{name.strip()}")
        if label not in affected:
            affected.append(label)
    # 说是「不影响」却点名了条目：以点名为准，按「可能影响」处理
    return Prejudgment(verdict=PREJUDGE_IMPACT if affects or affected else PREJUDGE_NO_IMPACT,
                       affected=tuple(affected), reason=str(data.get("reason") or "").strip())


def prejudge_hero(generator, group: HeroGroup, *, note: Callable[[str], None] = lambda _text: None
                  ) -> tuple[Prejudgment, bool]:
    """对一名武将调用大模型预判，返回 (预判, 是否触发过限流冷却)。

    输出不合法原地重试一次（弱模型偶发输出破损 JSON）；无响应冷却后重试一次，
    冷却前经 note 说一声（脚本接到 stdout，界面日志看得到为什么停住）。仍失败则抛异常，
    由调用方记「预判失败」或判通道故障。
    """
    messages = build_messages(group)
    last_error: Exception | None = None
    throttled = False
    for attempt in range(2):
        response = None
        try:
            response = generator.complete(messages, temperature=0.2, label=f"prejudge:{group.hero}")
            if not response:
                raise TimeoutError("大模型无响应")  # 生成器内部重试已耗尽（多为 429 限流），与内容不合法区分
            return parse_prejudgment(response, group), throttled
        except Exception as exc:  # noqa: BLE001 -- 任何失败都按「重试一次」处理
            last_error = exc
            logger.warning("AI 预判失败（第 %d 次）%s: %s", attempt + 1, group.hero, exc)
            if response is not None:
                # 内容问题要看模型到底返回了什么才能定位（解析缺口还是模型违约）
                logger.warning("LLM 原始返回（截断）：%s", str(response.get("content", ""))[:1500])
            if isinstance(exc, TimeoutError):
                throttled = True
                if attempt == 0:  # 末次失败后已没有下一次：不再白等 60 秒，提示里也不说「重试」
                    note(f"  ⚠ 大模型无响应（疑似限流），冷却 {RATE_LIMIT_COOLDOWN_SECONDS:g} 秒后重试 {group.hero}")
                    time.sleep(RATE_LIMIT_COOLDOWN_SECONDS)
    raise last_error


def with_meta(result: Prejudgment, generator) -> Prejudgment:
    """补上模型名与预判日期（缓存里看得出是哪个模型哪天预判的）。"""
    return replace(result, model=str(getattr(generator, "model", "") or ""),
                   judged_at=date.today().isoformat())
