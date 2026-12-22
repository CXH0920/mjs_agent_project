# -*- coding: utf-8 -*-
"""语料精化(curated)合并：重跑 build 脚本时保留人工/LLM 精化的索引字段。

供 build_card_corpus.py / build_rag_corpus.py 在写文件前调用；
旧语料中同 block_id 的 curated 会覆盖新生成块的顶层逻辑层字段并保留 curated。
"""

import json
import os
import sys

from src.data.corpus_fields import CURATED_FIELDS


def _refuse_overwrite(old_json_path, reason):
    """旧语料读不出却接着构建 = 拿没有精化字段的新语料覆盖精化结果的唯一副本：中止并说明（同 load_json）。"""
    print(f'❌ 旧语料读不出（{reason}），精化字段无法保留，已中止构建、未覆盖该文件；'
          f'请先修复或移走它再重建：{old_json_path}')
    sys.exit(1)


def merge_curated(blocks, old_json_path):
    """将旧语料中的 curated 合并到新生成块。返回合并的块数。

    旧语料不存在（首次构建）视为没有精化；存在却读不出则中止构建，见 _refuse_overwrite。
    """
    if not os.path.exists(old_json_path):
        return 0
    try:
        with open(old_json_path, encoding='utf-8-sig') as f:  # 编辑器存出的 BOM 不算读不出
            old_data = json.load(f)
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        _refuse_overwrite(old_json_path, f'读取或解析失败：{exc}')
    if not isinstance(old_data, list):
        _refuse_overwrite(old_json_path, '根不是数组')
    old = {b.get('block_id'): b for b in old_data if isinstance(b, dict)}
    merged = 0
    for b in blocks:
        curated = old.get(b.get('block_id'), {}).get('curated')
        if not isinstance(curated, dict):
            continue
        # 并集遍历：旧 curated 缺键（如存量块无 target/special_rules）时 no-op，
        # 顶层保留构建重新抽取的值；keywords/related 为自动只读字段不回填
        for f in CURATED_FIELDS:
            value = curated.get(f)
            if isinstance(value, list):
                b[f] = list(value)
        b['curated'] = curated
        merged += 1
    return merged