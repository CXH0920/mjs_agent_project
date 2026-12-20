# -*- coding: utf-8 -*-
"""语料有效性 AI 预判（prejudge_validity.py）。

按被调整武将逐名调用大模型，预判官方调整是否影响名下待判定的攻略 / 配队语料，结论
写入本地缓存 data/validity_prejudge_cache.json；判定页据此把「预判不影响且无点名条目」
的武将收进「全部判有效」的候选。预判只是建议：不写语料、不改判定，失效只能人工逐条判。

用法：python -m src.scripts.prejudge_validity [--kind guide|combo|all]
退出码：0 完成 / 2 没有待判定的武将 / 3 大模型通道不可用（未配置档案，或开头连续调用失败）。
「无待判定」不用 1：那是 Python 未捕获异常崩溃时的默认退出码，脚本真崩了会被当成无事可做。
逐武将落盘：中途取消不丢已完成的预判，下次只补未判与预判失败的。
"""

from __future__ import annotations

import argparse
import io
import logging
import sys
import time

from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    KIND_GUIDE,
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    Prejudgment,
    group_units_by_hero,
    load_validity,
)
from src.business.rag.validity_prejudge_service import (
    InvalidPrejudgment,
    entry_key,
    entry_of,
    load_cache,
    needs_prejudgment,
    prejudge_hero,
    save_cache,
    with_meta,
)
from src.config.env import PROJECT_ROOT as ROOT
from src.scripts.rag_script_io import install_crash_logger, setup_stdout

logger = logging.getLogger("prejudge_validity")

EXIT_NOTHING_PENDING = 2
EXIT_LLM_UNAVAILABLE = 3
# 触发过限流后其余调用放慢间隔（AIBatchGenerator 内部只退避 5/10 秒，等不到配额窗口翻页）
THROTTLED_CALL_INTERVAL_SECONDS = 30.0

KIND_CHOICES = ("guide", "combo", "all")
VERDICT_WORDS = {PREJUDGE_NO_IMPACT: "不影响", PREJUDGE_IMPACT: "可能影响", PREJUDGE_FAILED: "预判失败"}


class LlmUnavailable(Exception):
    """大模型通道不可用（开头的调用全部失败）；已完成的预判保留，整轮中止。"""


def _say(text: str) -> None:
    print(text, flush=True)


def prejudge_all(generator, groups, cache, root):
    """逐名预判并落盘，返回各结论的武将数。

    单条失败只降级本条：输出不合法记「预判失败」（下次重跑会再试），调用异常 / 无响应
    属于通道故障——开头连续两条都失败说明通道不可用（Key 失效 / 端点不通），不再空耗
    后续调用。每判完一名就落盘：进程被取消时已完成的部分已经在了。
    """
    counts = {PREJUDGE_NO_IMPACT: 0, PREJUDGE_IMPACT: 0, PREJUDGE_FAILED: 0}
    succeeded = channel_failures = 0
    interval = 0.0
    total = len(groups)
    for index, group in enumerate(groups, 1):
        if interval:
            time.sleep(interval)
        started = time.monotonic()
        result, throttled, error = None, False, None
        try:
            result, throttled = prejudge_hero(generator, group, note=_say)
        except Exception as exc:  # noqa: BLE001 -- 单条失败只降级本条，不拖垮整轮
            throttled, error = isinstance(exc, TimeoutError), exc
        if throttled:
            interval = THROTTLED_CALL_INTERVAL_SECONDS
        if error is not None and not isinstance(error, InvalidPrejudgment):
            channel_failures += 1
            if succeeded == 0 and channel_failures >= min(2, total):
                raise LlmUnavailable(str(error)) from error
        if result is None:
            result = Prejudgment(verdict=PREJUDGE_FAILED, reason=f"预判失败：{error}")
        else:
            succeeded += 1  # 只有拿到合法结果才算：失败的不能让后面的通道故障逃过「开头全败」的判定
        result = with_meta(result, generator)
        counts[result.verdict] += 1
        cache[entry_key(group)] = entry_of(group, result)
        save_cache(root, cache)
        named = f"，点名 {len(result.affected)} 条" if result.affected else ""
        print("[%d/%d] %s → %s%s（%.1fs）" % (
            index, total, group.hero, VERDICT_WORDS[result.verdict], named, time.monotonic() - started),
            flush=True)
    return counts


def main(argv=None) -> None:
    setup_stdout()
    install_crash_logger("prejudge_validity")
    parser = argparse.ArgumentParser(description="语料有效性 AI 预判")
    parser.add_argument("--kind", choices=KIND_CHOICES, default="all",
                        help="只预判一种语料（guide 武将攻略 / combo 组合语料），默认全部")
    args = parser.parse_args(argv)

    units = load_validity(ROOT)
    # 按语料类型各自归并，与判定页（一种类型一份清单）同一口径：并成一组的话缓存的键与指纹
    # 都对不上，攻略与配队都有待判定的武将，预判在页面上读不到
    kinds = (KIND_GUIDE, KIND_COMBO) if args.kind == "all" else (args.kind,)
    groups = [group for kind in kinds
              for group in group_units_by_hero(unit for unit in units if unit.kind == kind)]
    if not groups:
        print("✔ 没有待判定的武将，无需预判。")
        sys.exit(EXIT_NOTHING_PENDING)

    generator = None
    try:
        from src.business.rag.refinement_service import build_generator
        generator = build_generator()
    except Exception as exc:  # noqa: BLE001 -- 通道初始化失败按"未配置"引导，不裸奔 traceback
        logger.warning("LLM 通道初始化失败", exc_info=True)
        print(f"LLM 通道初始化失败：{exc}")
    if generator is None:
        print("❌ 未配置可用的大模型 API 档案：请在应用「配置 → API 配置」中新增并启用档案后重试。")
        sys.exit(EXIT_LLM_UNAVAILABLE)

    cache = load_cache(ROOT)
    todo = [group for group in groups if needs_prejudgment(cache, group)]
    kind_label = {"guide": "武将攻略", "combo": "组合语料", "all": "全部语料"}[args.kind]
    print(f"预判范围：{kind_label}；待判定武将 {len(groups)} 名，其中需要预判 {len(todo)} 名"
          f"（其余已有预判）")
    if not todo:
        print("✔ 全部武将已有预判。")
        return
    try:
        counts = prejudge_all(generator, todo, cache, ROOT)
    except LlmUnavailable as exc:
        print("❌ 大模型通道不可用（%s）：已完成的预判已保留，下次只补未判的。"
              "请检查「配置 → API 配置」中启用档案的地址与 Key；若为限流（HTTP 429），"
              "请稍后重试或更换档案。" % exc)
        sys.exit(EXIT_LLM_UNAVAILABLE)
    print("✔ AI 预判完成：不影响 %d 名、可能影响 %d 名、预判失败 %d 名。预判只是建议，"
          "判定仍由人工确认（知识库维护 → 有效性判定）。" % (
              counts[PREJUDGE_NO_IMPACT], counts[PREJUDGE_IMPACT], counts[PREJUDGE_FAILED]))


if __name__ == "__main__":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")
    main()
