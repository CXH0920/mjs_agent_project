# -*- coding: utf-8 -*-
"""语料有效性 AI 预判脚本测试：退出码、逐武将落盘、进度行、限流放慢、重跑只补未判与预判失败的。"""

from __future__ import annotations

import pytest
from src.business.rag import validity_prejudge_service as svc
from src.business.rag.corpus_validity_service import (
    KIND_COMBO,
    KIND_GUIDE,
    PREJUDGE_FAILED,
    PREJUDGE_IMPACT,
    PREJUDGE_NO_IMPACT,
    group_units_by_hero,
    load_validity,
    sort_units,
)
from src.scripts import prejudge_validity as prj
from src.ui.maintenance.maintenance_task_state import TaskProgress

from tests.test_corpus_validity_service import HANXIN_CHANGE_EVENT
from tests.test_corpus_validity_service import _root as _service_root
from tests.test_rule_proposal import FakeGenerator
from tests.test_validity_prejudge_service import IMPACT, NO_IMPACT, _response

MALFORMED = {"verdict": "none"}  # 没有 affects：结构不合法


def _setup(tmp_path, monkeypatch, generator, extra_events=()):
    """组合语料有两名待判定武将（韩信在前、如姬在后）；冷却与放慢的等待都不真等，只记账。"""
    root = _service_root(tmp_path, [HANXIN_CHANGE_EVENT, *extra_events])
    monkeypatch.setattr(prj, "ROOT", root)
    monkeypatch.setattr(prj, "setup_stdout", lambda: None)
    monkeypatch.setattr(prj, "install_crash_logger", lambda _name: None)
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    waits: list[float] = []
    monkeypatch.setattr(prj.time, "sleep", waits.append)  # 服务与脚本用的是同一个 time 模块
    return root, waits


def _combo_groups(root):
    # 按判定页的读法读（CorpusValidityDialog._rows）：先 sort_units 再归并，与脚本的文件序不同
    return svc.prejudged_groups(root, sort_units(unit for unit in load_validity(root) if unit.kind == KIND_COMBO))


def test_page_reads_what_the_script_wrote_in_other_order(tmp_path, monkeypatch):
    """脚本按语料文件序归并、判定页按最近调整倒序归并：韩信名下两对的最近调整日期不同，两侧
    条目次序相反。预判落盘后判定页的读法也要挂得上——否则脚本报「全部武将已有预判」，
    页面上却没有这名武将的结论，重跑也补不回来。"""
    suwu_later = {"date": "2026-11-20", "hero": "苏武", "change_type": "削弱",
                  "skills": [{"skill": "汉使北牧", "before": "摸两张牌", "after": "摸一张牌"}],
                  "source": "announcement", "ref": "https://x/229", "announcement_title": "平衡性调整"}
    generator = FakeGenerator([_response(NO_IMPACT)] * 3)  # 韩信 / 苏武 / 如姬
    root, _ = _setup(tmp_path, monkeypatch, generator, extra_events=[suwu_later])
    prj.main(["--kind", "combo"])
    units = [unit for unit in load_validity(root) if unit.kind == KIND_COMBO]

    def labels(groups):
        return [[unit.label for unit in group.units] for group in groups]

    page_groups = _combo_groups(root)
    assert labels(page_groups) != labels(group_units_by_hero(units))  # 夹具确实让两侧次序不同
    hanxin = next(group for group in page_groups if group.hero == "韩信")
    assert hanxin.prejudge is not None and hanxin.prejudge.verdict == PREJUDGE_NO_IMPACT and hanxin.clean


def test_main_nothing_pending_exits_2_without_touching_llm(tmp_path, monkeypatch):
    """没有待判定的武将（只剩不会触发的配对）：退出码 2，不建缓存、不调用大模型。"""
    generator = FakeGenerator([])
    root, _ = _setup(tmp_path, monkeypatch, generator)
    calm = [unit for unit in load_validity(root) if unit.label == "主父偃 + 陈到"]
    monkeypatch.setattr(prj, "load_validity", lambda _root: calm)
    with pytest.raises(SystemExit) as exc:
        prj.main(["--kind", "combo"])
    assert exc.value.code == prj.EXIT_NOTHING_PENDING
    assert generator.calls == [] and not svc.cache_path(root).exists()


def test_main_no_api_profile_exits_3_without_cache(tmp_path, monkeypatch):
    """未配置档案：退出码 3，不建缓存。"""
    root, _ = _setup(tmp_path, monkeypatch, None)
    with pytest.raises(SystemExit) as exc:
        prj.main(["--kind", "combo"])
    assert exc.value.code == prj.EXIT_LLM_UNAVAILABLE
    assert not svc.cache_path(root).exists()


def test_main_leading_channel_failures_exit_3(tmp_path, monkeypatch, capsys):
    """开头的调用全部失败：视为通道不可用，整轮中止；已记下的「预判失败」留在缓存里，下次重跑再试。"""
    root, _ = _setup(tmp_path, monkeypatch, FakeGenerator([RuntimeError("401")] * 4))
    with pytest.raises(SystemExit) as exc:
        prj.main(["--kind", "combo"])
    assert exc.value.code == prj.EXIT_LLM_UNAVAILABLE
    assert "大模型通道不可用" in capsys.readouterr().out
    assert [key for key in svc.load_cache(root)] == ["combo/韩信"]  # 第二名没走到
    assert svc.load_cache(root)["combo/韩信"]["verdict"] == PREJUDGE_FAILED


def test_main_writes_cache_per_hero_and_reports_progress(tmp_path, monkeypatch, capsys):
    """逐名预判并落盘：进度行认得出结论，缓存带模型名与日期，判定页的数据来源能读到。"""
    root, waits = _setup(tmp_path, monkeypatch, FakeGenerator([_response(IMPACT), _response(NO_IMPACT)]))
    prj.main(["--kind", "combo"])
    out = capsys.readouterr().out
    assert "预判范围：组合语料；待判定武将 2 名，其中需要预判 2 名（其余已有预判）" in out
    assert "[1/2] 韩信 → 可能影响，点名 1 条（" in out
    assert "[2/2] 如姬 → 不影响（" in out
    assert "✔ AI 预判完成：不影响 1 名、可能影响 1 名、预判失败 0 名" in out
    assert waits == []  # 没触发限流：不放慢

    cache = svc.load_cache(root)
    assert set(cache) == {"combo/韩信", "combo/如姬"}
    assert (cache["combo/韩信"]["verdict"], cache["combo/韩信"]["affected"]) == (PREJUDGE_IMPACT, ["苏武 + 韩信"])
    assert cache["combo/韩信"]["model"] == "fake-model" and len(cache["combo/韩信"]["judged_at"]) == 10
    hanxin, riji = _combo_groups(root)
    assert (hanxin.prejudge.verdict, hanxin.prejudge.affected, hanxin.clean) == (
        PREJUDGE_IMPACT, ("苏武 + 韩信",), False)
    assert (riji.prejudge.verdict, riji.clean) == (PREJUDGE_NO_IMPACT, True)


def test_progress_line_feeds_task_header():
    """进度行与任务状态认的分诊格式一致：界面日志头部据此显示「i/total 武将名」。"""
    progress = TaskProgress("prejudge")
    assert progress.feed("[3/35] 项羽 → 可能影响，点名 2 条（4.5s）\n") == "3/35 项羽"
    assert progress.feed("[4/35] 白起 → 不影响（12.3s）\n") == "4/35 白起"


def test_invalid_output_is_recorded_as_failed_and_redone_on_rerun(tmp_path, monkeypatch, capsys):
    """输出不合法记「预判失败」而不是「不影响」；重跑只补预判失败与没判过的。"""
    root, _ = _setup(tmp_path, monkeypatch, FakeGenerator(
        [_response(NO_IMPACT), _response(MALFORMED), _response(MALFORMED)]))
    prj.main(["--kind", "combo"])
    out = capsys.readouterr().out
    assert "[2/2] 如姬 → 预判失败（" in out
    assert "预判失败 1 名" in out
    riji = _combo_groups(root)[1]
    assert riji.prejudge.verdict == PREJUDGE_FAILED and "预判失败：" in riji.prejudge.reason and not riji.clean
    assert riji.units[0].status == "pending"  # 语料与判定原样未动

    generator = FakeGenerator([_response(NO_IMPACT)])
    monkeypatch.setattr("src.business.rag.refinement_service.build_generator", lambda: generator)
    prj.main(["--kind", "combo"])
    assert len(generator.calls) == 1  # 韩信已有可用预判：不再调用
    assert "待判定武将 2 名，其中需要预判 1 名（其余已有预判）" in capsys.readouterr().out
    assert _combo_groups(root)[1].clean

    prj.main(["--kind", "combo"])  # 都有了：不调用
    assert "✔ 全部武将已有预判。" in capsys.readouterr().out and len(generator.calls) == 1


def test_channel_failure_after_a_success_only_degrades_that_hero(tmp_path, monkeypatch, capsys):
    """已有成功的预判后通道出错：只把这一名记「预判失败」，不中止整轮。"""
    generator = FakeGenerator([_response(NO_IMPACT), RuntimeError("500"), RuntimeError("500")])
    root, _ = _setup(tmp_path, monkeypatch, generator)
    prj.main(["--kind", "combo"])
    assert "预判失败 1 名" in capsys.readouterr().out
    hanxin, riji = _combo_groups(root)
    assert hanxin.clean and riji.prejudge.verdict == PREJUDGE_FAILED

    # 一共只有一名武将时：它的调用全败就是通道不可用
    with pytest.raises(prj.LlmUnavailable):
        prj.prejudge_all(FakeGenerator([RuntimeError("500")] * 2), [hanxin], {}, root)


def test_cancel_keeps_completed_prejudgments(tmp_path, monkeypatch):
    """进程中途被取消：已判完的武将已经落盘，下次只补剩下的。"""

    class _Halfway:
        model = "fake-model"

        def __init__(self):
            self.calls = 0

        def complete(self, messages, temperature=0.7, label="chat"):
            self.calls += 1
            if self.calls > 1:
                raise KeyboardInterrupt  # 等同进程在第二名武将处被终止
            return _response(IMPACT)

    root, _ = _setup(tmp_path, monkeypatch, _Halfway())
    with pytest.raises(KeyboardInterrupt):
        prj.main(["--kind", "combo"])
    assert set(svc.load_cache(root)) == {"combo/韩信"}  # 第二名没写进去


def test_throttling_slows_down_following_calls(tmp_path, monkeypatch):
    """生成器重试耗尽（多为限流）冷却后重试成功：不算失败，其余调用放慢。"""
    generator = FakeGenerator([None, _response(IMPACT), _response(NO_IMPACT)])
    root, waits = _setup(tmp_path, monkeypatch, generator)
    prj.main(["--kind", "combo"])
    # 无响应先冷却 60 秒再重试本名；之后每名武将开跑前放慢 30 秒
    assert waits == [svc.RATE_LIMIT_COOLDOWN_SECONDS, prj.THROTTLED_CALL_INTERVAL_SECONDS]
    assert [group.prejudge.verdict for group in _combo_groups(root)] == [PREJUDGE_IMPACT, PREJUDGE_NO_IMPACT]


def test_kind_filter_limits_scope(tmp_path, monkeypatch):
    """--kind 只预判一种语料：攻略有三名待判定武将，组合语料的不动。"""
    generator = FakeGenerator([_response(NO_IMPACT)] * 3)
    root, _ = _setup(tmp_path, monkeypatch, generator)
    prj.main(["--kind", "guide"])
    assert len(generator.calls) == 3
    assert all(key.startswith("guide/") for key in svc.load_cache(root))


def test_all_kind_keeps_guide_and_combo_groups_apart(tmp_path, monkeypatch, capsys):
    """--kind all（命令行默认）按类型各自归并：韩信的攻略与配队都有待判定，是两组（键带类型），
    与判定页一种类型一份清单的口径一致——并成一组的话指纹永远对不上，页面读不到这些预判。"""
    generator = FakeGenerator([_response(NO_IMPACT)] * 5)  # 攻略 3 名 + 配队 2 名
    root, _ = _setup(tmp_path, monkeypatch, generator)
    prj.main(["--kind", "all"])
    assert len(generator.calls) == 5
    assert "预判范围：全部语料；待判定武将 5 名，其中需要预判 5 名（其余已有预判）" in capsys.readouterr().out
    assert set(svc.load_cache(root)) == {
        "combo/如姬", "combo/韩信", "guide/法正", "guide/如姬", "guide/韩信"}
    units = load_validity(root)
    for kind, count in ((KIND_GUIDE, 3), (KIND_COMBO, 2)):  # 判定页按类型读：每一名都挂得上预判
        groups = svc.prejudged_groups(root, [unit for unit in units if unit.kind == kind])
        assert len(groups) == count and all(group.clean for group in groups)
