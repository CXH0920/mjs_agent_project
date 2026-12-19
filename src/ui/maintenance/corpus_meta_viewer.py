# -*- coding: utf-8 -*-
"""知识库维护·只读元信息查看（corpus_meta_viewer.py）。

自 rag_maintenance_panel.py 平移（面板行数预算）：左栏只读语料行与向量索引行
点击后弹出的元信息弹窗、时间轴缺失说明。面板的 _show_corpus_meta 只做分派。
"""

from __future__ import annotations

import json
import time
from pathlib import Path

from src.business.rag.corpus_freshness import INDEX_DIR
from src.business.rag.task_defs import TASKS as _RAG_TASKS
from src.ui.maintenance.readonly_viewer_dialog import ReadonlyViewerDialog

CORPUS_DIR = "data/rag_corpus"

# 横幅「查看说明」正文：时间轴缺失的影响与补齐方式（事实源：pull_data.PRIVATE_PATHS、
# import_hero_adjustments 模块说明、README「数据与合规」）
TIMELINE_HELP = """\
缺失期间：
  · 武将数据新鲜度退回按文件时间估算；
  · 攻略/配队语料的有效性判定失去对照依据，不再产生待判定；
  · 本提示会一直出现。

补齐方式（二选一）：

1. 同步私有数据仓（已有私有仓时用这个）
   时间轴随维护数据一并不入公开仓，由私有数据仓同步到本地：
       python -m src.scripts.pull_data pull
   私有仓默认在项目同级目录 mjs_data_private，位置不同时用环境变量 MJS_DATA_REPO 指定。
   pull 会覆盖工作区中与私有仓不同的文件，覆盖前自动备份到 data/backups/。

2. 首次初始化（私有仓里也还没有时间轴时）
       python -m src.scripts.import_hero_adjustments --input <调整记录.json>
   从外部抓取的全量快照建立时间轴，可重复执行。

补齐后回到本页点「刷新状态」，左栏语料状态点会提示需要重建的语料。
"""


def _load_corpus_text(root: Path, row: dict) -> tuple[str, str]:
    """读语料正文：优先同名 .md 伴文件（与 json 同次构建生成），缺失降级 json 摘要。

    返回 (body, body_meta)。
    """
    rel = row["outputs"][0]
    md_path = root / CORPUS_DIR / (rel.rsplit(".", 1)[0] + ".md")
    try:
        body = md_path.read_text(encoding="utf-8")
    except OSError:
        return _summarize_corpus_json(root, rel)
    return body, f"\n正文：{len(body)} 字符（{md_path.name}）"


def _summarize_corpus_json(root: Path, rel: str) -> tuple[str, str]:
    """.md 伴文件缺失/不可读时的降级：json 前 50 块的 block_id 摘要。"""
    path = root / CORPUS_DIR / rel
    try:
        blocks = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        return f"（正文不可读：{error}）", "\n正文：读取失败"
    lines = [
        f"{block.get('block_id', '?')}｜"
        f"{block.get('name') or block.get('hero') or block.get('skill') or ''}"
        for block in blocks[:50] if isinstance(block, dict)
    ]
    body = "\n".join(lines) or "（语料为空）"
    return body, "\n正文：json 前 50 块摘要（.md 伴文件缺失）"


def show_corpus_meta(root: Path, row: dict, key: str, parent=None) -> None:
    """只读语料项：弹出该语料的元信息（状态/块数/来源/构建时间）与内容查看器。"""
    expected = next(
        (task.get("expected") for task in _RAG_TASKS if task["name"] == row["name"]), None)
    expect_text = "动态" if expected is None else str(expected)
    built = ""
    for rel in row["outputs"]:
        path = root / CORPUS_DIR / rel
        if path.exists():
            built = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(path.stat().st_mtime))
            break
    count = "—" if row["count"] is None else str(row["count"])
    body, body_meta = _load_corpus_text(root, row)
    meta_text = (
        f"任务：{row['name']}｜状态：{row['status']}｜输出块数：{count}（期望 {expect_text}）\n"
        f"来源文件：{'、'.join(row['sources'])}\n"
        f"上次构建：{built or '尚未构建'}{body_meta}"
    )
    ReadonlyViewerDialog(
        f"语料内容 · {key}", row["name"], meta_text, body, parent=parent).exec()


def show_index_meta(root: Path, row: dict | None, parent=None) -> None:
    """向量索引行：弹索引元信息与段目录文件清单；上次重建未完成时置顶提示。"""
    if row is None:
        return
    built = (time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(row["built"]))
             if row["built"] else "尚未构建")
    seg_root = root / INDEX_DIR
    files: list[str] = []
    total = 0
    if seg_root.is_dir():
        for sub in sorted(seg_root.iterdir()):
            if not sub.is_dir():
                continue
            for file in sorted(sub.iterdir()):
                if file.is_file():
                    size = file.stat().st_size
                    total += size
                    files.append(f"{sub.name}/{file.name}  {size / 1024:.1f} KB")
    unfinished = ""
    if row.get("building_since"):
        unfinished = (f"⚠ 上次重建自 {row['building_since']} 起未完成，索引不可用，"
                      "请重新重建\n")
    meta_text = (f"{unfinished}状态：{row['status']}｜上次构建：{built}\n"
                 f"目录：{seg_root}｜总大小：{total / 1024 / 1024:.1f} MB")
    ReadonlyViewerDialog(
        "向量索引", "检索用向量库（chroma）", meta_text,
        "\n".join(files) if files else "（索引目录为空）", parent=parent).exec()


def show_timeline_help(parent=None) -> None:
    """横幅「查看说明」：时间轴缺失的影响与两种补齐方式（随私有数据仓同步 / 首次初始化）。"""
    ReadonlyViewerDialog(
        "时间轴缺失说明", "data/mjs_adjustments.json",
        "武将变更时间轴记录每次官方调整的日期与涉及的武将，是语料块版本戳与过时判定的事实源",
        TIMELINE_HELP, parent=parent).exec()
