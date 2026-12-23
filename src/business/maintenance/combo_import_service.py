# -*- coding: utf-8 -*-
"""导入实战配队（业务逻辑）：外部工具导出 JSON → data/combos.json

- 武将名 → 角色 ID 映射（heroes.json，含 hero 字段手录简称），未匹配项进报告，不静默丢弃；
  heroes.json 结构无法识别或映射为空时直接抛 ValueError（带路径）中止，
  防止空映射把既有导入记录全判 stale 而清空；
- note 座次解析（src.data.combo_seats，含别名表、去首尾简称片段与座次词句式），
  解析失败的条目照常导入（座次留空）并列入报告供人工复核；
  单边座次（partial）视为正常结果直接入库；
- 解析结果与 position 字段交叉校验（以 note 为准），不一致清单进报告；
- 源文件顶层须为对象（含 combos 数组）或数组本身，结构非法直接抛
  ValueError（带路径），不进入报告；
- 输出文件加载存在 error（--output 误指其他数据文件、或混有坏记录）时
  同样直接抛 ValueError 中止，禁止在残缺集合上覆盖保存；
- 合并语义：源导出记录 upsert；manual 手工记录保留（同 key 冲突时手工优先）；
  逻辑删除记录无条件保留并跳过同 key 源记录（含源内容更新的情况）；
  非手工活跃记录若源中已不存在则移除并计数；字段校验失败的源记录视同
  源中存在（保留同 key 既有记录，仅进报告）；重复执行输出稳定（幂等）；
- 按武将导入（hero_ids，仅 UI 页签使用，CLI 不传）：任一端命中指定武将的源记录
  才参与校验与合并，流程与全量逐行相同；只增改不删除——未命中的既有导入记录
  原样保留（含指定武将在源中已不存在的配队），删除同步只属于全量导入。

CLI 入口（src/scripts/import_combos.py）与 UI 导入对话框共用本模块。
"""
from __future__ import annotations

import json
from pathlib import Path

from src.config.env import PROJECT_ROOT
from src.data.combo_manager import ComboManager
from src.data.combo_seats import (
    STATUS_PARSED,
    STATUS_UNPARSED,
    parse_seats,
)
from src.data.json_repository import snapshot_to_backups
from src.data.models import Combo

DEFAULT_HEROES = PROJECT_ROOT / "data" / "heroes.json"
DEFAULT_OUTPUT = PROJECT_ROOT / "data" / "combos.json"

# 源 hero1/hero2 字段的手录简称 → heroes.json 全名（管身份映射；note 简称见 combo_seats 片段规则）
HERO_NAME_ALIAS: dict[str, str] = {
    "临海": "临海公主",
    "平阳": "平阳公主",
}


def _load_hero_name_map(heroes_path: Path) -> dict[str, int]:
    """读武将名 → ID 映射；结构无法识别或映射为空时抛带路径的 ValueError。

    空映射若放行，全部源记录会落 unmatched、既有导入记录全判 stale
    而被清空，且界面仍显示"导入完成"，必须在此中止。
    """
    heroes_raw = json.loads(Path(heroes_path).read_text(encoding="utf-8"))
    if isinstance(heroes_raw, dict):
        if not isinstance(heroes_raw.get("heroes"), list):
            raise ValueError(f"武将文件顶层对象缺少 heroes 数组: {heroes_path}")
        hero_list = heroes_raw["heroes"]
    elif isinstance(heroes_raw, list):
        hero_list = heroes_raw
    else:
        raise ValueError(f"武将文件顶层必须是 JSON 对象或数组: {heroes_path}")
    name2id = {
        hero["name"]: hero["id"]
        for hero in hero_list
        if isinstance(hero, dict) and "name" in hero and "id" in hero
    }
    if not name2id:
        raise ValueError(f"武将名称映射为空，已中止导入: {heroes_path}")
    return name2id


def _load_source_combos(source_path: Path) -> list:
    """读源导出并取 combos 列表；顶层/combos 字段结构非法时抛带路径的 ValueError。"""
    source = json.loads(Path(source_path).read_text(encoding="utf-8"))
    if isinstance(source, dict):
        combos_raw = source.get("combos", [])
    elif isinstance(source, list):
        combos_raw = source
    else:
        raise ValueError(f"源文件顶层必须是 JSON 对象或数组: {source_path}")
    if not isinstance(combos_raw, list):
        raise ValueError(f"源文件的 combos 字段必须是数组: {source_path}")
    return combos_raw


def _check_position_mismatch(combo: Combo, seats1: list[int], seats2: list[int]) -> bool:
    """parsed 座次与 position 摘要是否矛盾（seat 全座 vs 单一 14/23）；both 不校验。"""
    if combo.position == "both":
        return False
    union = sorted(set(seats1) | set(seats2))
    if len(union) == 4:
        return True
    return len(union) == 2 and "".join(str(s) for s in union) != combo.position


def run_import(
    source_path: Path,
    heroes_path: Path,
    output_path: Path,
    *,
    hero_ids: list[int] | None = None,
) -> dict:
    """执行合并导入，返回报告 dict。重复执行输出稳定（幂等）。

    hero_ids=None 为全量导入；传入武将 ID 则为按武将导入：仅任一端命中指定
    武将的源记录参与合并，且只增改不删除（未命中的既有记录原样保留）。
    """
    combos_raw = _load_source_combos(source_path)
    name2id = _load_hero_name_map(heroes_path)

    hero_set: frozenset[int] | None = None
    id_to_name: dict[int, str] = {}
    hero_hits: dict[str, int] = {}
    if hero_ids is not None:
        if not hero_ids:
            raise ValueError("按武将导入至少需要指定一名武将")
        hero_set = frozenset(hero_ids)
        # 报告按武将名呈现命中数，故由 name2id 反查 ID → 名；指定 ID 不在资料库
        # 说明调用方传参有误，照常导入会把该武将的配队静默判成未命中
        id_to_name = {hero_id: name for name, hero_id in name2id.items()}
        unknown = sorted(hero_id for hero_id in hero_set if hero_id not in id_to_name)
        if unknown:
            raise ValueError(f"指定武将不在武将资料库中: {unknown}")
        hero_hits = {id_to_name[hero_id]: 0 for hero_id in hero_ids}

    manager = ComboManager(output_path)
    manager.load()
    # 输出目标误指其他数据文件（如 CLI --output 补全路径时选错）时，逐条 Combo
    # 校验会失败、内存降级为空/残缺集，照常导入会把目标文件原内容整体覆盖；
    # 与 JsonRepository.save_payload 的完整性守卫同语义：加载存在 error 即禁止覆盖
    output_errors = [issue for issue in manager.load_issues if issue.severity == "error"]
    if output_errors:
        raise ValueError(
            f"输出文件加载存在 {len(output_errors)} 条错误，已中止导入"
            f"（请检查输出路径是否指错文件，或先修复该文件）: {output_path}"
        )
    manual_by_key: dict[tuple[int, int], Combo] = {}
    deleted_by_key: dict[tuple[int, int], Combo] = {}
    imported_keys: set[tuple[int, int]] = set()
    for combo in manager.list_all_combos():
        key = tuple(sorted((combo.hero1_id, combo.hero2_id)))
        if combo.deleted:
            deleted_by_key[key] = combo
        elif combo.manual:
            manual_by_key[key] = combo
        else:
            imported_keys.add(key)

    report: dict = {
        "total": len(combos_raw),
        # 按武将导入为命中条数（参与合并的源记录数，一条只计一次）；全量等于 total
        "matched": 0 if hero_set is not None else len(combos_raw),
        # 按武将导入：武将名 → 命中条数（按传入顺序，未命中记 0）；全量为空
        "hero_hits": hero_hits,
        "imported": 0,
        "unmatched": [],
        "duplicates": [],
        "invalid": [],
        "seat_stats": {"parsed": 0, "none": 0, "partial": 0, "unparsed": 0},
        "seat_review": [],
        "position_mismatch": [],
        "manual_kept": [],
        "manual_collisions": [],
        "deleted_skipped": [],
        "removed_stale": [],
    }

    merged: dict[tuple[int, int], Combo] = {}
    seen_keys: set[tuple[int, int]] = set()
    # 字段校验失败的源记录视同"源中仍存在"：保留同 key 既有记录，不判为 stale
    kept_invalid_keys: set[tuple[int, int]] = set()
    for index, raw in enumerate(combos_raw):
        name1, name2 = str(raw.get("hero1", "")).strip(), str(raw.get("hero2", "")).strip()
        name1, name2 = HERO_NAME_ALIAS.get(name1, name1), HERO_NAME_ALIAS.get(name2, name2)
        id1, id2 = name2id.get(name1), name2id.get(name2)
        if hero_set is not None:
            # 命中判定放在 ID 映射之后：别名已归一，且命中记录的后续分支与全量
            # 逐行相同；两端都无法识别的记录视同与指定武将无关，不参与也不进报告
            hits = hero_set.intersection((id1, id2))
            if not hits:
                continue
            report["matched"] += 1
            for hero_id in hits:
                hero_hits[id_to_name[hero_id]] += 1
        if id1 is None or id2 is None:
            report["unmatched"].append({"index": index, "hero1": name1, "hero2": name2})
            continue
        key = tuple(sorted((id1, id2)))
        if key in seen_keys:
            report["duplicates"].append({"index": index, "hero1": name1, "hero2": name2})
            continue

        if key in deleted_by_key:
            # 逻辑删除永久屏蔽：同 key 源记录不导入（源内容更新也不复活）
            seen_keys.add(key)
            report["deleted_skipped"].append({"index": index, "hero1": name1, "hero2": name2})
            continue

        if key in manual_by_key:
            # 手工记录优先：跳过源导出版本，保留手工内容
            seen_keys.add(key)
            report["manual_collisions"].append({"index": index, "hero1": name1, "hero2": name2})
            continue

        note = str(raw.get("note", ""))
        status, seats1, seats2 = parse_seats(note, name1, name2)
        report["seat_stats"][status] += 1
        if status == STATUS_UNPARSED:
            # 单边座次（partial）视为正常结果入库，仅解析失败进人工复核
            report["seat_review"].append({"index": index, "hero1": name1, "hero2": name2, "note": note})

        try:
            combo = Combo(
                hero1_name=name1,
                hero2_name=name2,
                hero1_id=id1,
                hero2_id=id2,
                rating=int(raw.get("rating", 0)),
                position=str(raw.get("position", "both")),
                note=note,
                hero1_seats=seats1,
                hero2_seats=seats2,
            )
        except Exception as error:
            report["invalid"].append({"index": index, "hero1": name1, "hero2": name2, "error": str(error)})
            # 源记录字段非法不代表配对已从源中消失：保留同 key 既有记录，
            # 否则会被 imported_keys - seen_keys 判成 stale 而移除
            if key not in merged:
                existing = manager.get_combo(*key)
                if existing is not None:
                    merged[key] = existing
                    kept_invalid_keys.add(key)
            continue

        if status == STATUS_PARSED and _check_position_mismatch(combo, seats1, seats2):
            report["position_mismatch"].append(
                {"index": index, "hero1": name1, "hero2": name2, "position": combo.position, "note": note}
            )

        seen_keys.add(key)
        merged[key] = combo
        report["imported"] += 1

    # 不在本次导出中的手工记录原样保留
    for key, combo in manual_by_key.items():
        if key not in merged:
            merged[key] = combo
            report["manual_kept"].append(
                {"hero1": combo.hero1_name, "hero2": combo.hero2_name, "note": combo.note}
            )
    # 逻辑删除记录无条件保留（源中是否存在均不影响，直至界面恢复）
    for key, combo in deleted_by_key.items():
        merged[key] = combo
    if hero_set is None:
        # 非手工旧记录若源中已不存在 → 移除（kept_invalid_keys 已视同源中存在）
        for key in imported_keys - seen_keys - kept_invalid_keys:
            combo = manager.get_combo(*key)
            report["removed_stale"].append(
                {"hero1": combo.hero1_name, "hero2": combo.hero2_name}
            )
    else:
        # 按武将导入只增改不删除：未参与合并的既有导入记录原样放回，含指定武将
        # 本地有、源中已不存在的配队——管线是 clear_all 后全量重建，不放回即等于删除
        for key in imported_keys:
            if key not in merged:
                existing = manager.get_combo(*key)
                if existing is not None:
                    merged[key] = existing

    manager.clear_all()
    for key, combo in merged.items():
        manager.update(combo, key)
    # 覆盖前快照：combos.json 已出库无版本历史，误选源文件/合并缺陷凭 backups/ 回退
    snapshot_to_backups(output_path)
    manager.save()
    return report
