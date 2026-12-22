# -*- coding: utf-8 -*-
"""audit_summary 数据源加载失败的语义回归。

heroes.json 读失败 ≠ 没有武将：不得拿空集合把全部已归类武将误报为
orphan（分类表引用未知武将），而应跳过武将相关校验并明确提示。
"""
import json
from pathlib import Path

import pytest
from src.business.rag.audit_service import audit_summary


def _write(path: Path, payload: object) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _make_root(root: Path, heroes_payload: object) -> Path:
    _write(root / "data" / "heroes.json", heroes_payload)
    # 分类表已归类两名武将：若空集合参与校验，二者都会被误报为 orphan
    _write(root / "data" / "hero_classification.json",
           {"hero_categories": {"曹操": ["控制"], "刘备": ["辅助"]}})
    _write(root / "data" / "special_cards.json", [])
    return root


def test_heroes_unreadable_skips_hero_checks_instead_of_false_orphans(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [])
    (root / "data" / "heroes.json").write_text("这不是合法 JSON {{{", encoding="utf-8")
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "heroes_source_unavailable" in kinds  # 明确提示数据源不可用
    assert "orphan_category_key" not in kinds    # 不再全量误报
    assert "unclassified_hero" not in kinds


def test_missing_heroes_file_same_semantics(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [])
    (root / "data" / "heroes.json").unlink()
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "heroes_source_unavailable" in kinds
    assert "orphan_category_key" not in kinds


def test_heroes_unreadable_skips_unknown_hero_check_too(tmp_path: Path) -> None:
    """专属牌的「未知武将」同样以武将名单为准：heroes.json 读失败时跳过，
    不拿空名单把专属牌引用的武将全部误报（名单正常时照常报）。"""
    root = _make_root(tmp_path / "proj", [])
    (root / "data" / "heroes.json").write_text("这不是合法 JSON {{{", encoding="utf-8")
    _write(root / "data" / "special_cards.json", [{"category": "专属牌", "name": "龙泉剑", "hero": "赵云"}])
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "heroes_source_unavailable" in kinds and "unknown_hero" not in kinds
    assert "引用校验已跳过" in next(i for i in issues if i.kind == "heroes_source_unavailable").message

    _write(root / "data" / "heroes.json", [{"name": "曹操"}])  # 名单可读：赵云确实不在其中
    assert "unknown_hero" in [issue.kind for issue in audit_summary(root)]


def test_valid_heroes_keeps_normal_checks(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [{"name": "曹操"}, {"name": "刘备"}])
    # 曹操已归类、刘备未归类
    _write(root / "data" / "hero_classification.json",
           {"hero_categories": {"曹操": ["控制"]}})
    issues = audit_summary(root)

    # 数据正常时不出现数据源告警；未归类校验正常工作
    assert all(issue.kind != "heroes_source_unavailable" for issue in issues)
    unclassified = next(i for i in issues if i.kind == "unclassified_hero")
    assert set(unclassified.target) == {"刘备"}


def test_collect_stale_card_curated_warns_when_changes_missing(tmp_path: Path, caplog) -> None:
    """card_changes.json 缺失 ≠ 没有超期卡牌：检查能力失效必须显式可见"""
    import logging

    from src.business.rag.audit_service import collect_stale_card_curated

    with caplog.at_level(logging.WARNING):
        assert collect_stale_card_curated(tmp_path) == []

    assert any("card_changes.json 不存在" in r.message for r in caplog.records)


# ---------------------------------------------------------------------------
# TD-A5-001 回归：结构不合规数据降级为提示条目，审计自身不再穿透崩溃
# ---------------------------------------------------------------------------


def test_collect_card_points_bad_rows_degrade_instead_of_crash() -> None:
    """cards 含非对象行/计数非数值：计 bad_row 提示，总张数校验继续。"""
    from src.business.rag.audit_service import collect_card_points

    issues = collect_card_points({
        "cards": [
            "x",  # 非对象行
            {"name": "闪", "suit": "黑桃", "point": "A", "count": "oops"},  # 计数非数值
        ]
    })
    kinds = [item["kind"] for item in issues]
    assert "bad_row" in kinds
    assert "total" in kinds  # 计数按 1 兜底参与合计，件数校验不被坏行中断


def test_collect_equip_attrs_bad_rows_degrade_instead_of_crash() -> None:
    """equips 含非对象行：bad_row 提示，正常行的细分类型校验照常。"""
    from src.business.rag.audit_service import collect_equip_attrs

    issues = collect_equip_attrs(["x", {"name": "测试", "subtype": "异常类型", "distance_mod": "+1"}])
    kinds = [item["kind"] for item in issues]
    assert "bad_row" in kinds
    assert "bad_subtype" in kinds


def test_collect_unclassified_ignores_nameless_hero_entries() -> None:
    """heroes.json 漏 name 的条目（None）不参与排序，未归类校验正常返回。"""
    from src.business.rag.audit_service import collect_unclassified

    assert collect_unclassified(
        {None, "刘备", "曹操"}, {"hero_categories": {}}
    ) == ["刘备", "曹操"]


def test_audit_summary_bad_rows_surface_as_issues(tmp_path: Path) -> None:
    """坏行经 audit_summary 透出为可跳转提示条目（映射链不静默丢弃）。"""
    root = _make_root(tmp_path / "proj", [])
    _write(root / "data" / "card_points.json", {"cards": ["x"]})
    _write(root / "data" / "equip_attrs.json", ["x"])
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "card_points_bad_row" in kinds
    assert "equip_attrs_bad_row" in kinds
    assert all(issue.target_tab for issue in issues if issue.kind.endswith("bad_row"))


def test_audit_summary_wrong_root_structure_reported(tmp_path: Path) -> None:
    """heroes/specials 根结构不符（可解析但非数组）按数据源不可读提示。"""
    root = _make_root(tmp_path / "proj", [])
    _write(root / "data" / "heroes.json", {"heroes": []})
    _write(root / "data" / "special_cards.json", {"items": []})
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "heroes_source_unavailable" in kinds
    assert "specials_unreadable" in kinds
    assert "orphan_category_key" not in kinds  # 根结构异常同"读失败"语义：跳过武将校验


@pytest.mark.parametrize("payload", [[], "归类表", 123])  # 合法 JSON 但根不是对象
def test_classification_wrong_root_reported_instead_of_mass_unclassified(tmp_path: Path, payload: object) -> None:
    """hero_classification.json 根不是对象：按数据源不可读报错，不把全部武将判成「未归类」——
    那是引导用户去补一份只是格式坏掉的文件，而文件损坏这个真问题没有任何提示。"""
    root = _make_root(tmp_path / "proj", [{"name": "曹操"}, {"name": "刘备"}])
    _write(root / "data" / "hero_classification.json", payload)
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "classification_unreadable" in kinds
    assert "unclassified_hero" not in kinds and "orphan_category_key" not in kinds
    unreadable = next(issue for issue in issues if issue.kind == "classification_unreadable")
    assert unreadable.severity == "error" and unreadable.target_tab == "武将分类维护"

    _write(root / "data" / "hero_classification.json", {"hero_categories": {"曹操": ["控制"]}})  # 对照：结构正常
    assert "unclassified_hero" in [issue.kind for issue in audit_summary(root)]


@pytest.mark.parametrize("heroes_payload, unsynced_hero", [
    ({"heroes": [{"id": 1, "name": "曹操", "last_updated": "2026-09-01"}]}, None),  # 根是对象：无从判断
    (["曹操", {"id": 1, "name": "曹操", "last_updated": "2026-09-01"}], "曹操"),  # 非对象条目跳过，其余照常
])
def test_malformed_heroes_keeps_other_audit_results(
    tmp_path: Path, heroes_payload: object, unsynced_hero: str | None,
) -> None:
    """heroes.json 结构畸形且时间轴存在：不因时间轴检查抛出的异常塌缩成单条「审计自身失败」——
    根不是数组时同步风险无从判断（由数据源条目告警），条目不是对象时跳过该条、其余照常判断。"""
    root = _make_root(tmp_path / "proj", heroes_payload)
    _write(root / "data" / "mjs_adjustments.json", {"events": [
        {"date": "2026-11-05", "hero": "曹操", "change_type": "调整", "skills": [{"skill": "奸雄"}]},
    ]})
    _write(root / "data" / "card_points.json", {"cards": ["x"]})  # 其他数据问题应照常透出
    issues = audit_summary(root)

    kinds = [issue.kind for issue in issues]
    assert "audit_self_failed" not in kinds and "card_points_bad_row" in kinds
    assert ("heroes_source_unavailable" in kinds) is (unsynced_hero is None)
    unsynced = next((issue.message for issue in issues if issue.kind == "heroes_unsynced"), "")
    assert ("曹操" in unsynced) is (unsynced_hero is not None)


def test_audit_summary_self_failure_degrades_to_single_issue(
    tmp_path: Path, monkeypatch, caplog,
) -> None:
    """审计自身缺陷（未预见的异常）降级为单条 audit_self_failed，不向上抛。"""
    import logging

    def _boom(root: Path) -> list[str]:
        raise RuntimeError("审计自身炸了")

    monkeypatch.setattr(
        "src.business.rag.audit_service.collect_timeline_risk_messages", _boom
    )
    with caplog.at_level(logging.ERROR):
        issues = audit_summary(_make_root(tmp_path / "proj", []))

    assert [issue.kind for issue in issues] == ["audit_self_failed"]
    assert "审计自身失败" in issues[0].message
    assert issues[0].severity == "error" and issues[0].count == 1  # 角标标红
    assert any("审计自身失败" in r.message for r in caplog.records)


def test_data_file_problems_are_error_level_and_issues_carry_counts(tmp_path: Path) -> None:
    """数据文件缺失 / 结构非法 = 错误级（角标标红、排在待办前）；条目带待处理对象数，
    界面不解析文案取数：清单型 target 取长度，其余在产生条目处给出。"""
    root = _make_root(tmp_path / "proj", [{"name": "曹操"}, {"name": "刘备"}, {"name": "孙权"}])
    _write(root / "data" / "card_points.json", {"cards": "不是数组"})  # 结构非法
    # equip_attrs.json 缺失
    issues = audit_summary(root)
    by_kind = {issue.kind: issue for issue in issues}

    assert {kind for kind, issue in by_kind.items() if issue.severity == "error"} == {
        "equip_attrs_unreadable", "card_points_structure"}
    assert by_kind["equip_attrs_unreadable"].count == 1
    assert by_kind["card_points_structure"].target_tab == "卡牌点数维护"
    unclassified = by_kind["unclassified_hero"]  # 一般待办：warning
    assert unclassified.severity == "warning"
    assert unclassified.count is None and unclassified.target == ["孙权"]  # 清单型：长度即对象数
    assert by_kind["timeline_missing"].severity == "warning"


def test_curated_stale_issue_carries_structured_target(tmp_path: Path) -> None:
    """P1-1：curated_stale 条目携带结构化命中清单（hero/skill/日期），供跳转定位。"""
    from src.business.rag.audit_service import audit_summary

    root = _make_root(tmp_path / "proj", [{"name": "诸葛亮"}])
    _write(root / "data" / "mjs_adjustments.json", {
        "events": [{"date": "2026-11-05", "hero": "诸葛亮", "change_type": "调整",
                    "skills": [{"skill": "观星"}]}],
    })
    _write(root / "data" / "rag_corpus" / "武将RAG语料.json", [
        {"block_id": "hero_1_观星", "hero": "诸葛亮", "skill": "观星",
         "curated": {"updated_at": "2026-10-01", "method": "manual"}},
    ])
    issues = audit_summary(root)
    stale = next(issue for issue in issues if issue.kind == "curated_stale")
    # 命中另带 block_id 与变更明细：索引精化「待复核」据此对回语料块并展示复核依据
    assert stale.target == [{
        "level": "skill", "hero": "诸葛亮", "skill": "观星",
        "curated_at": "2026-10-01", "changed_at": "2026-11-05",
        "block_id": "hero_1_观星",
        "changes": [{"date": "2026-11-05", "change_type": "调整", "title": "", "ref": "",
                     "before": "", "after": "", "note": ""}],
    }]


def test_audit_summary_reports_stale_hero_corpus(tmp_path: Path) -> None:
    """武将语料落后于 heroes.json → hero_corpus_stale 条目（结构化命中清单，无跳转页签）。

    落后的语料块在 RAG 注入时会盖住最新技能描述，而 mtime 判定只有源文件
    变得更晚才报——逐块比对才有确证。
    """
    root = _make_root(tmp_path / "proj", [
        {"id": 1, "name": "曹操", "skills": [{"name": "奸雄", "description": "新描述"}]},
    ])
    _write(root / "data" / "rag_corpus" / "武将RAG语料.json", [
        {"block_id": "hero_1_skill_奸雄", "hero": "曹操", "skill": "奸雄", "description": "旧描述"},
    ])
    issue = next(i for i in audit_summary(root) if i.kind == "hero_corpus_stale")
    assert issue.target == [{"reason": "changed", "hero": "曹操", "skill": "奸雄"}]
    assert issue.target_tab == ""                      # 处置是重建语料，无定位目标
    assert "重建武将语料" in issue.message and "曹操/奸雄" in issue.message


def test_audit_summary_no_stale_hero_corpus_when_in_sync(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [
        {"id": 1, "name": "曹操", "skills": [{"name": "奸雄", "description": "描述"}]},
    ])
    _write(root / "data" / "rag_corpus" / "武将RAG语料.json", [
        {"block_id": "hero_1_skill_奸雄", "hero": "曹操", "skill": "奸雄", "description": "描述"},
    ])
    assert not any(i.kind == "hero_corpus_stale" for i in audit_summary(root))


# ---------------------------------------------------------------------------
# 语料有效性待判定：攻略/配队在基线后有官方调整，等人工确认
# ---------------------------------------------------------------------------

def test_validity_pending_issues_follow_corpus_and_timeline(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [{"id": 1, "name": "曹操"}, {"id": 2, "name": "刘备"}])
    _write(root / "data" / "mjs_adjustments.json", {"events": [
        {"date": "2026-09-10", "hero": "曹操", "change_type": "增强",
         "skills": [{"skill": "奸雄", "change": "手牌上限+1"}], "source": "init"},
    ]})
    _write(root / "data" / "rag_corpus" / "武将攻略RAG语料.json", [
        {"block_id": "guide_曹操_1", "hero": "曹操", "text": "攻略", "as_of": "2026-08-28"},
        {"block_id": "guide_刘备_1", "hero": "刘备", "text": "攻略", "as_of": "2026-08-28"},
    ])
    _write(root / "data" / "rag_corpus" / "组合RAG语料.json", [
        {"block_id": "combo_刘备_曹操", "hero_a": "刘备", "hero_b": "曹操", "pub_date": "2026-09-01"},
    ])
    issues = {issue.kind: issue for issue in audit_summary(root)}
    assert "audit_self_failed" not in issues
    assert "攻略语料待判定 1 个武将" in issues["guide_validity_pending"].message
    assert issues["guide_validity_pending"].target_tab == "武将攻略"  # 左栏项 key，点击打开判定页
    assert "配队语料待判定 1 对" in issues["combo_validity_pending"].message
    assert issues["combo_validity_pending"].target_tab == "组合语料"


def test_validity_pending_issues_absent_without_corpus_or_triggers(tmp_path: Path) -> None:
    root = _make_root(tmp_path / "proj", [{"id": 1, "name": "曹操"}])
    kinds = [issue.kind for issue in audit_summary(root)]
    assert not any(kind.endswith("_validity_pending") for kind in kinds)  # 语料未构建

    _write(root / "data" / "mjs_adjustments.json", {"events": [
        {"date": "2026-01-10", "hero": "曹操", "change_type": "增强",
         "skills": [{"skill": "奸雄", "change": "手牌上限+1"}], "source": "init"},
    ]})
    _write(root / "data" / "rag_corpus" / "武将攻略RAG语料.json", [
        {"block_id": "guide_曹操_1", "hero": "曹操", "text": "攻略", "as_of": "2026-08-28"},
    ])
    kinds = [issue.kind for issue in audit_summary(root)]
    assert not any(kind.endswith("_validity_pending") for kind in kinds)  # 调整在基线前，不触发


def test_timeline_risks_split_into_actionable_kinds(tmp_path: Path) -> None:
    """时间轴缺失与 heroes.json 疑未同步处置不同，分两种条目：横幅据此分别给「查看说明」「去更新武将数据」。"""
    root = _make_root(tmp_path / "proj", [{"id": 1, "name": "曹操", "last_updated": "2026-09-01"}])
    issues = {issue.kind: issue for issue in audit_summary(root)}
    assert "时间轴未初始化" in issues["timeline_missing"].message
    assert "heroes_unsynced" not in issues  # 缺时间轴时无从判断是否同步，不叠加第二条

    _write(root / "data" / "mjs_adjustments.json", {"events": [
        {"date": "2026-11-05", "hero": "曹操", "change_type": "调整", "skills": [{"skill": "奸雄"}]},
    ]})
    issues = {issue.kind: issue for issue in audit_summary(root)}
    assert "timeline_missing" not in issues
    assert "timeline_risk" not in issues  # 合成条目已拆分，不再出现
    assert "疑未同步 1 人：曹操" in issues["heroes_unsynced"].message
