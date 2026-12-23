"""名将杀 Agent - 实战配队导入脚本单元测试"""

import json
import tempfile
from pathlib import Path

import pytest
from src.data.combo_manager import ComboManager
from src.scripts.import_combos import run_import

HEROES = [
    {"id": 1, "name": "刘备"},
    {"id": 2, "name": "孙权"},
    {"id": 3, "name": "吕布"},
    {"id": 4, "name": "张辽"},
]

# 与真实导出一致的 combos 结构样例
SOURCE_COMBOS = [
    {"hero1": "刘备", "hero2": "孙权", "rating": 9, "position": "14",
     "note": "孙权4+刘备1：刘备留一张牌发动孙权技能", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "张辽", "hero2": "吕布", "rating": 8, "position": "both",
     "note": "牢布1张辽4：先手压製", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "刘备", "hero2": "吕布", "rating": 6, "position": "both",
     "note": "12 34", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "刘备", "hero2": "不存在武将", "rating": 5, "position": "both",
     "note": "1 2", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "孙权", "hero2": "刘备", "rating": 7, "position": "both",
     "note": "重复配对应被跳过", "video_url": "", "updated": "2026-08-19"},
    {"hero1": "吕布", "hero2": "张辽", "rating": 7, "position": "23",
     "note": "重复配对（反向）应被跳过", "video_url": "", "updated": "2026-08-19"},
]


def _write_json(path: Path, data) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _import(tmpdir: Path):
    source = tmpdir / "source.json"
    heroes = tmpdir / "heroes.json"
    output = tmpdir / "combos.json"
    _write_json(source, {"version": 1, "combos": SOURCE_COMBOS})
    _write_json(heroes, HEROES)
    report = run_import(source, heroes, output)
    return report, output


class TestRunImport:
    """run_import 导入流程"""

    def test_import_counts_and_output(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            report, output = _import(Path(tmpdir))

            assert report["total"] == 6
            assert report["imported"] == 3  # 6 - 未匹配1 - 重复2
            assert report["unmatched"] == [
                {"index": 3, "hero1": "刘备", "hero2": "不存在武将"}
            ]
            assert len(report["duplicates"]) == 2

            mgr = ComboManager(output)
            mgr.load()
            assert len(mgr.list_combos()) == 3

            combo = mgr.get_combo(1, 2)  # 刘备+孙权
            assert combo.rating == 9
            assert combo.hero1_name == "刘备"
            assert combo.hero1_seats == [1]
            assert combo.hero2_seats == [4]
            assert combo.position == "14"

    def test_alias_and_bare_token_seats(self):
        with tempfile.TemporaryDirectory() as tmpdir:
            _, output = _import(Path(tmpdir))
            mgr = ComboManager(output)
            mgr.load()

            alias_combo = mgr.get_combo(3, 4)  # 张辽+吕布，note 用"牢布"
            assert alias_combo.hero1_seats == [4]
            assert alias_combo.hero2_seats == [1]

            bare_combo = mgr.get_combo(1, 3)  # 刘备+吕布，note "12 34"
            assert bare_combo.hero1_seats == [1, 2]
            assert bare_combo.hero2_seats == [3, 4]

    def test_position_mismatch_reported(self):
        """note 座次与 position 字段矛盾时进报告，position 留原值"""
        source = [dict(c) for c in SOURCE_COMBOS[:1]]
        source[0]["position"] = "23"  # note 为 1/4 号位，position 却是 23
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / "source.json"
            heroes = tmp / "heroes.json"
            output = tmp / "combos.json"
            _write_json(src, {"combos": source})
            _write_json(heroes, HEROES)
            report = run_import(src, heroes, output)

            assert len(report["position_mismatch"]) == 1
            assert report["position_mismatch"][0]["position"] == "23"
            mgr = ComboManager(output)
            mgr.load()
            assert mgr.get_combo(1, 2).position == "23"  # 原值保留

    def test_seat_review_for_unparsed(self):
        """部分解析/失败的条目照常导入（座次留空）并进复核清单"""
        source = [
            {"hero1": "吕布", "hero2": "张辽", "rating": 7, "position": "both",
             "note": "吕布5号位非法数字", "video_url": "", "updated": "2026-08-19"},
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / "source.json"
            heroes = tmp / "heroes.json"
            output = tmp / "combos.json"
            _write_json(src, {"combos": source})
            _write_json(heroes, HEROES)
            report = run_import(src, heroes, output)

            assert report["imported"] == 1
            assert report["seat_stats"]["parsed"] == 0
            assert len(report["seat_review"]) == 1
            mgr = ComboManager(output)
            mgr.load()
            combo = mgr.get_combo(3, 4)
            assert combo.hero1_seats == [] and combo.hero2_seats == []

    def test_idempotent_rerun(self):
        """重复执行输出稳定（幂等）"""
        with tempfile.TemporaryDirectory() as tmpdir:
            _, output = _import(Path(tmpdir))
            first = output.read_text(encoding="utf-8")
            _import(Path(tmpdir))
            second = output.read_text(encoding="utf-8")
            assert first == second

    def test_invalid_rating_reported(self):
        source = [
            {"hero1": "刘备", "hero2": "孙权", "rating": 99, "position": "both",
             "note": "0", "video_url": "", "updated": "2026-08-19"},
        ]
        with tempfile.TemporaryDirectory() as tmpdir:
            tmp = Path(tmpdir)
            src = tmp / "source.json"
            heroes = tmp / "heroes.json"
            output = tmp / "combos.json"
            _write_json(src, {"combos": source})
            _write_json(heroes, HEROES)
            report = run_import(src, heroes, output)

            assert report["imported"] == 0
            assert len(report["invalid"]) == 1


def _seed_output(output: Path, combos: list[dict]) -> None:
    from src.data.models import Combo

    mgr = ComboManager(output)
    for c in combos:
        combo = Combo(**c)
        mgr.update(combo, tuple(sorted((combo.hero1_id, combo.hero2_id))))
    mgr.save()


def _source_only(comb: list[dict]) -> Path:
    return Path(json.dumps({"combos": comb}, ensure_ascii=False))


def test_manual_records_survive_import(tmp_path: Path) -> None:
    """manual 手工记录不在源导出中时，导入后原样保留。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "手工记录", "manual": True},
        {"hero1_name": "刘备", "hero2_name": "吕布", "hero1_id": 1, "hero2_id": 3,
         "rating": 5, "position": "both", "note": "旧导出记录", "manual": False},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "吕布", "hero2": "张辽", "rating": 6, "position": "both", "note": "12 34"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    report = run_import(source, heroes, output)

    mgr = ComboManager(output)
    mgr.load()
    assert len(mgr.list_combos()) == 2
    kept = mgr.get_combo(1, 2)
    assert kept.manual is True and kept.note == "手工记录" and kept.rating == 8
    assert mgr.get_combo(1, 3) is None  # 非手工且源中不存在 → 移除
    assert [f"{i['hero1']}+{i['hero2']}" for i in report["removed_stale"]] == ["刘备+吕布"]
    assert len(report["manual_kept"]) == 1
    assert report["imported"] == 1


def test_manual_wins_on_collision(tmp_path: Path) -> None:
    """源导出与手工记录同 key 冲突时，保留手工版本并进报告。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 7, "position": "both", "note": "手工修正版", "manual": True},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "刘备", "hero2": "孙权", "rating": 9, "position": "14", "note": "孙权4+刘备1"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    report = run_import(source, heroes, output)

    mgr = ComboManager(output)
    mgr.load()
    combo = mgr.get_combo(1, 2)
    assert combo.manual is True and combo.rating == 7 and combo.note == "手工修正版"
    assert len(report["manual_collisions"]) == 1
    assert report["imported"] == 0
    assert report["removed_stale"] == []


def test_idempotent_rerun_with_manual(tmp_path: Path) -> None:
    """含手工记录时重复导入输出仍稳定。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "手工记录", "manual": True},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "吕布", "hero2": "张辽", "rating": 6, "position": "both", "note": "12 34"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    run_import(source, heroes, output)
    first = output.read_text(encoding="utf-8")
    run_import(source, heroes, output)
    assert output.read_text(encoding="utf-8") == first


def test_deleted_records_block_source_and_survive(tmp_path: Path) -> None:
    """逻辑删除永久屏蔽同 key 源记录（内容更新也不复活），源中消失仍保留。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧导出记录", "manual": False,
         "deleted": True},
        {"hero1_name": "刘备", "hero2_name": "吕布", "hero1_id": 1, "hero2_id": 3,
         "rating": 5, "position": "both", "note": "旧导出记录", "manual": False},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "孙权", "hero2": "刘备", "rating": 9, "position": "both", "note": "源更新版"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    report = run_import(source, heroes, output)

    mgr = ComboManager(output)
    mgr.load()
    deleted = mgr.get_combo(1, 2)
    assert deleted.deleted is True and deleted.rating == 8  # 源更新未进入
    assert len(mgr.list_combos()) == 0  # 展示查询过滤已删除
    assert [f"{i['hero1']}+{i['hero2']}" for i in report["deleted_skipped"]] == ["孙权+刘备"]
    assert report["imported"] == 0
    assert [f"{i['hero1']}+{i['hero2']}" for i in report["removed_stale"]] == ["刘备+吕布"]
    assert mgr.get_combo(1, 3) is None  # 活跃旧记录仍按 removed_stale 移除


def test_idempotent_rerun_with_deleted(tmp_path: Path) -> None:
    """含已删除记录时重复导入输出仍稳定。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧导出记录", "manual": False,
         "deleted": True, "deleted_at": "2026-09-01T10:00:00"},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "刘备", "hero2": "孙权", "rating": 9, "position": "both", "note": "源记录"},
        {"hero1": "吕布", "hero2": "张辽", "rating": 6, "position": "both", "note": "12 34"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    run_import(source, heroes, output)
    first = output.read_text(encoding="utf-8")
    run_import(source, heroes, output)
    assert output.read_text(encoding="utf-8") == first


def test_restored_imported_record_upserts_when_in_source(tmp_path: Path) -> None:
    """恢复后的记录回到正常生命周期：源中重新出现则正常 upsert。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧记录", "manual": False,
         "deleted": True},
    ])
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    # 界面恢复（清除删除标记）后再导入
    restore_mgr = ComboManager(output)
    restore_mgr.load()
    restore_mgr.restore_combo(restore_mgr.get_combo(1, 2))

    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "刘备", "hero2": "孙权", "rating": 9, "position": "both", "note": "源记录"},
    ]}, ensure_ascii=False), encoding="utf-8")
    report = run_import(source, heroes, output)

    mgr = ComboManager(output)
    mgr.load()
    combo = mgr.get_combo(1, 2)
    assert combo.deleted is False and combo.rating == 9
    assert report["deleted_skipped"] == []


def test_hero_name_alias_mapping(tmp_path: Path) -> None:
    """hero1/hero2 字段的手录简称（临海/平阳）映射到全名武将，落库存全名。"""
    output = tmp_path / "combos.json"
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "临海", "hero2": "刘备", "rating": 7, "position": "both", "note": "0"},
        {"hero1": "孙权", "hero2": "平阳", "rating": 8, "position": "both", "note": "0"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES + [{"id": 5, "name": "临海公主"}, {"id": 6, "name": "平阳公主"}])

    report = run_import(source, heroes, output)

    assert report["unmatched"] == []
    assert report["imported"] == 2
    mgr = ComboManager(output)
    mgr.load()
    assert mgr.get_combo(1, 5).hero1_name == "临海公主"
    assert mgr.get_combo(2, 6).hero2_name == "平阳公主"


@pytest.mark.parametrize("bad_source", ['"一段文本"', "123", "null", "true"])
def test_rejects_scalar_source_with_path_in_error(tmp_path: Path, bad_source: str) -> None:
    """源 JSON 顶层非对象/数组（误选纯值 JSON）时抛带路径的 ValueError，不写输出。"""
    source = tmp_path / "source.json"
    source.write_text(bad_source, encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)
    output = tmp_path / "combos.json"

    with pytest.raises(ValueError, match="source.json"):
        run_import(source, heroes, output)
    assert not output.exists()


def test_rejects_non_list_combos_field(tmp_path: Path) -> None:
    """combos 字段非数组（如字符串）时抛带路径的 ValueError，不写输出。"""
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": "abc"}), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)
    output = tmp_path / "combos.json"

    with pytest.raises(ValueError, match="source.json"):
        run_import(source, heroes, output)
    assert not output.exists()


def test_import_snapshots_existing_output_before_overwrite(tmp_path: Path) -> None:
    """覆盖已有 combos.json 前先快照到同目录 backups/（误选源文件可回退）。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧记录"},
    ])
    before = output.read_text(encoding="utf-8")
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "吕布", "hero2": "张辽", "rating": 6, "position": "both", "note": "12 34"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    run_import(source, heroes, output)

    backups = list((tmp_path / "backups").glob("combos-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == before


def test_first_import_creates_no_backup(tmp_path: Path) -> None:
    """输出文件不存在（首次导入）时不产生备份。"""
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": []}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)
    output = tmp_path / "combos.json"

    run_import(source, heroes, output)

    assert output.exists()
    assert not (tmp_path / "backups").exists()


# ---------------------------------------------------------------
# 回归：审查修复批（VUL-B4-002 / VUL-B4-003）
# ---------------------------------------------------------------

@pytest.mark.parametrize("bad_heroes", [
    {"data": HEROES},          # 顶层对象缺 heroes 数组（同步工具改格式的典型形态）
    {"heroes": {"1": "刘备"}},  # heroes 字段非数组
    [],                        # 空列表 → 空映射
])
def test_rejects_bad_heroes_map_without_touching_output(tmp_path: Path, bad_heroes) -> None:
    """回归（VUL-B4-002）：武将映射无法识别/为空时中止导入，既有 combos.json 字节不变。

    空映射放行会让全部源记录落 unmatched、既有导入记录全判 stale 而被清空，
    且界面仍显示"导入完成"。
    """
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧记录"},
    ])
    before = output.read_text(encoding="utf-8")
    source = tmp_path / "source.json"
    _write_json(source, {"combos": SOURCE_COMBOS})
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, bad_heroes)

    with pytest.raises(ValueError, match="heroes.json"):
        run_import(source, heroes, output)

    assert output.read_text(encoding="utf-8") == before


def test_invalid_source_record_keeps_existing_combo(tmp_path: Path) -> None:
    """回归（VUL-B4-003）：源记录字段校验失败时保留同 key 既有记录，不判为 stale 移除。"""
    output = tmp_path / "combos.json"
    _seed_output(output, [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧记录"},
    ])
    source = tmp_path / "source.json"
    source.write_text(json.dumps({"combos": [
        {"hero1": "刘备", "hero2": "孙权", "rating": 99, "position": "both",
         "note": "0", "video_url": "", "updated": "2026-08-19"},
        {"hero1": "吕布", "hero2": "张辽", "rating": 6, "position": "both", "note": "12 34"},
    ]}, ensure_ascii=False), encoding="utf-8")
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    report = run_import(source, heroes, output)

    assert len(report["invalid"]) == 1
    assert report["removed_stale"] == []  # 同 key 既有记录未被移除
    mgr = ComboManager(output)
    mgr.load()
    assert mgr.get_combo(1, 2).rating == 8
    assert mgr.get_combo(3, 4).rating == 6  # 正常源记录照常导入

    # 幂等：源中坏记录仍在时重复导入输出稳定
    run_import(source, heroes, output)
    first = output.read_text(encoding="utf-8")
    run_import(source, heroes, output)
    assert output.read_text(encoding="utf-8") == first


# ---------------------------------------------------------------
# 回归：审查修复批（VUL-B1-002）
# ---------------------------------------------------------------

def test_rejects_output_pointing_at_other_data_file(tmp_path: Path) -> None:
    """回归（VUL-B1-002）：--output 误指其他数据文件时中止导入，目标文件字节不变。

    武将形列表逐条 Combo 校验全败、内存降级空集，旧逻辑照常导入会把
    目标文件原内容整体覆盖（如 heroes.json 被写成配队数据/空数组）。
    """
    output = tmp_path / "output.json"
    _write_json(output, HEROES)
    before = output.read_text(encoding="utf-8")
    source = tmp_path / "source.json"
    _write_json(source, {"combos": SOURCE_COMBOS})
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    with pytest.raises(ValueError, match="已中止导入"):
        run_import(source, heroes, output)

    assert output.read_text(encoding="utf-8") == before


def test_rejects_dict_shaped_output(tmp_path: Path) -> None:
    """回归（VUL-B1-002）：输出文件顶层为对象（invalid_root）时中止导入。"""
    output = tmp_path / "output.json"
    _write_json(output, {"combos": SOURCE_COMBOS})
    before = output.read_text(encoding="utf-8")
    source = tmp_path / "source.json"
    _write_json(source, {"combos": SOURCE_COMBOS})
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    with pytest.raises(ValueError, match="output.json"):
        run_import(source, heroes, output)

    assert output.read_text(encoding="utf-8") == before


def test_rejects_output_with_corrupt_records(tmp_path: Path) -> None:
    """输出文件混有坏记录时同样拒绝（行为收口）：静默丢弃坏记录再覆盖保存，
    会让"读不出来的记录"经一次看似成功的导入被静默固化清除。"""
    output = tmp_path / "combos.json"
    records = [
        {"hero1_name": "刘备", "hero2_name": "孙权", "hero1_id": 1, "hero2_id": 2,
         "rating": 8, "position": "both", "note": "旧记录"},
        {"hero1_name": "残缺记录"},
    ]
    output.write_text(json.dumps(records, ensure_ascii=False), encoding="utf-8")
    source = tmp_path / "source.json"
    _write_json(source, {"combos": SOURCE_COMBOS})
    heroes = tmp_path / "heroes.json"
    _write_json(heroes, HEROES)

    with pytest.raises(ValueError, match="1 条错误"):
        run_import(source, heroes, output)

    assert json.loads(output.read_text(encoding="utf-8")) == records


# ---------------------------------------------------------------
# 按武将导入（hero_ids）：仅命中记录参与合并、只增改不删除
# ---------------------------------------------------------------

def _src(hero1: str, hero2: str, rating: int = 5, **fields) -> dict:
    """最简源记录：仅 hero1/hero2/rating 有意义，座次无要求。"""
    return {"hero1": hero1, "hero2": hero2, "rating": rating, "position": "both", "note": "", **fields}


def _existing(hero1_id: int, hero2_id: int, **fields) -> dict:
    """预置既有配队的最简记录：武将名按 HEROES 取。"""
    names = {hero["id"]: hero["name"] for hero in HEROES}
    return {
        "hero1_name": names[hero1_id], "hero2_name": names[hero2_id],
        "hero1_id": hero1_id, "hero2_id": hero2_id,
        "rating": 5, "position": "both", "note": "既有记录", **fields,
    }


def _hero_import(
    tmp_path: Path,
    combos: list[dict],
    seeded: list[dict],
    hero_ids: list[int],
    heroes: list[dict] | None = None,
) -> tuple[dict, Path]:
    """按武将导入夹具：写源文件与武将库、按需预置输出，返回（报告, 输出路径）。"""
    source = tmp_path / "source.json"
    heroes_file = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(source, {"combos": combos})
    _write_json(heroes_file, heroes or HEROES)
    if seeded:
        _seed_output(output, seeded)
    report = run_import(source, heroes_file, output, hero_ids=hero_ids)
    return report, output


def _load(output: Path) -> ComboManager:
    mgr = ComboManager(output)
    mgr.load()
    return mgr


def test_full_import_report_has_no_hero_fields(tmp_path: Path) -> None:
    """全量导入报告结构不变：matched 等于源条数，hero_hits 为空。"""
    report, _ = _import(tmp_path)

    assert report["hero_hits"] == {}
    assert report["matched"] == report["total"] == 6


def test_hero_import_only_touches_selected_hero_combos(tmp_path: Path) -> None:
    """选 1 名武将：仅该武将参与的配队新增/更新，其余武将的既有配队原样不变。"""
    report, output = _hero_import(
        tmp_path,
        combos=[
            _src("刘备", "孙权", rating=9, note="孙权4+刘备1"),
            _src("刘备", "吕布", rating=6),
            _src("吕布", "张辽", rating=7, note="源更新版"),
            _src("孙权", "张辽", rating=5),
        ],
        seeded=[_existing(1, 2, rating=8), _existing(3, 4)],
        hero_ids=[1],
    )

    assert report["imported"] == 2
    assert report["matched"] == 2
    assert report["hero_hits"] == {"刘备": 2}
    assert report["removed_stale"] == []
    mgr = _load(output)
    assert mgr.get_combo(1, 2).rating == 9  # 命中：既有配队被源记录更新
    assert mgr.get_combo(1, 3).rating == 6  # 命中：新配队入库
    untouched = mgr.get_combo(3, 4)  # 未命中（不含刘备）：源记录不参与，本地配队原样
    assert untouched.rating == 5 and untouched.note == "既有记录"
    assert mgr.get_combo(2, 4) is None  # 未命中：不入库

    # 幂等：重复执行输出稳定
    first = output.read_text(encoding="utf-8")
    run_import(tmp_path / "source.json", tmp_path / "heroes.json", output, hero_ids=[1])
    assert output.read_text(encoding="utf-8") == first


def test_hero_import_keeps_local_combo_missing_from_source(tmp_path: Path) -> None:
    """源文件缺少本地已有的该武将配队：保留不删（删除同步只属于全量导入）。"""
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "孙权", rating=9)],
        seeded=[_existing(1, 3, note="本地有、源里没有"), _existing(1, 2)],
        hero_ids=[1],
    )

    assert report["removed_stale"] == []
    kept = _load(output).get_combo(1, 3)
    assert kept is not None and kept.note == "本地有、源里没有"


def test_hero_import_hit_needs_only_one_end(tmp_path: Path) -> None:
    """选多名武将：任一端命中即入库，两端都不在集合内不入库。

    两端均为所选的记录让每武将各计 1，总命中只计 1（条数之和可大于总数）。
    """
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "孙权"), _src("刘备", "吕布"), _src("吕布", "张辽"), _src("孙权", "张辽")],
        seeded=[],
        hero_ids=[1, 2],
    )

    assert report["imported"] == report["matched"] == 3
    assert report["hero_hits"] == {"刘备": 2, "孙权": 2}
    assert _load(output).get_combo(3, 4) is None


def test_hero_import_keeps_manual_and_deleted_guards(tmp_path: Path) -> None:
    """手工记录优先、已删除屏蔽：命中记录走与全量相同的保护规则。"""
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "孙权", rating=9), _src("刘备", "吕布", rating=9), _src("孙权", "吕布")],
        seeded=[
            _existing(1, 2, rating=7, note="手工修正版", manual=True),
            _existing(1, 3, deleted=True),
        ],
        hero_ids=[1, 2],
    )

    assert [item["index"] for item in report["manual_collisions"]] == [0]
    assert [item["index"] for item in report["deleted_skipped"]] == [1]
    assert report["imported"] == 1
    mgr = _load(output)
    manual = mgr.get_combo(1, 2)
    assert manual.manual is True and manual.rating == 7 and manual.note == "手工修正版"
    deleted = mgr.get_combo(1, 3)
    assert deleted.deleted is True and deleted.rating == 5  # 源内容更新未复活
    assert mgr.get_combo(2, 3) is not None  # 经孙权命中的配队正常入库


def test_hero_import_reports_unmatched_partner_only_for_hit_records(tmp_path: Path) -> None:
    """命中记录另一端未匹配 → 进报告不入库；两端都无法识别的记录不参与、不报告。"""
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "不存在武将"), _src("不存在甲", "不存在乙"), _src("刘备", "孙权")],
        seeded=[],
        hero_ids=[1],
    )

    assert report["unmatched"] == [{"index": 0, "hero1": "刘备", "hero2": "不存在武将"}]
    assert report["matched"] == 2 and report["imported"] == 1
    assert report["hero_hits"] == {"刘备": 2}
    assert _load(output).get_combo(1, 2) is not None


def test_hero_import_hits_via_name_alias(tmp_path: Path) -> None:
    """源文件写手录简称（临海）时，按全名武将（临海公主）的 ID 同样命中。"""
    heroes = HEROES + [{"id": 5, "name": "临海公主"}]
    report, output = _hero_import(
        tmp_path,
        combos=[_src("临海", "刘备"), _src("孙权", "吕布")],
        seeded=[],
        hero_ids=[5],
        heroes=heroes,
    )

    assert report["imported"] == 1
    assert report["hero_hits"] == {"临海公主": 1}
    combo = _load(output).get_combo(1, 5)
    assert combo.hero1_name == "临海公主" and combo.hero2_name == "刘备"  # 落库存全名，端序随源
    assert _load(output).get_combo(2, 3) is None


def test_hero_import_zero_hits_changes_nothing(tmp_path: Path) -> None:
    """指定武将在源文件中命中 0 条：正常执行、数据不变、报告明示 0。"""
    seeded = [_existing(1, 2), _existing(3, 4)]
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "孙权", rating=9), _src("刘备", "吕布")],
        seeded=seeded,
        hero_ids=[4],  # 张辽：源文件中没有
    )

    assert report["matched"] == report["imported"] == 0
    assert report["hero_hits"] == {"张辽": 0}
    assert report["removed_stale"] == []
    reference = tmp_path / "reference.json"
    _seed_output(reference, seeded)
    assert output.read_text(encoding="utf-8") == reference.read_text(encoding="utf-8")


def test_hero_import_invalid_hit_record_keeps_existing_combo(tmp_path: Path) -> None:
    """命中记录字段校验失败：与全量一致，保留同 key 既有记录（命中数按源记录计）。"""
    report, output = _hero_import(
        tmp_path,
        combos=[_src("刘备", "孙权", rating=99)],
        seeded=[_existing(1, 2, rating=8)],
        hero_ids=[1],
    )

    assert len(report["invalid"]) == 1
    assert report["imported"] == 0
    assert report["hero_hits"] == {"刘备": 1}
    assert _load(output).get_combo(1, 2).rating == 8


def test_hero_import_rejects_empty_or_unknown_hero_ids(tmp_path: Path) -> None:
    """空名单或含资料库外 ID：中止且不写盘（空名单若放行等于一次什么都不合并的全量重建）。"""
    source = tmp_path / "source.json"
    heroes_file = tmp_path / "heroes.json"
    output = tmp_path / "combos.json"
    _write_json(source, {"combos": [_src("刘备", "孙权", rating=9)]})
    _write_json(heroes_file, HEROES)
    _seed_output(output, [_existing(1, 2)])
    before = output.read_text(encoding="utf-8")

    with pytest.raises(ValueError, match="至少需要指定一名武将"):
        run_import(source, heroes_file, output, hero_ids=[])
    with pytest.raises(ValueError, match="不在武将资料库"):
        run_import(source, heroes_file, output, hero_ids=[1, 99])

    assert output.read_text(encoding="utf-8") == before


