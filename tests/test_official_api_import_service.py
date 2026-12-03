"""官网榜单接口导入服务测试。"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest
from src.business import official_api_import_service as service_module
from src.business.official_api_import_service import OfficialApiImportService
from src.business.recognition.name_resolution import HeroNameResolver
from src.scraper.official_source.hero_ranking import HeroRankingFetchError

NAMES = ("王羲之", "偃师", "赵奢")
OUTPUT_NAMES = (
    "2v2胜率排行.csv", "2v2出场排行.csv",
    "巅峰赛胜率排行.csv", "巅峰赛出场排行.csv", "武将放逐.csv",
)
WIN_RATE_CSV = "排名,武将,胜率\n1,王羲之,72.91%\n2,偃师,72.50%\n3,赵奢,69.24%\n"
RANK_ONLY_CSV = "排名,武将\n1,赵奢\n2,偃师\n3,王羲之\n"


def _rankings() -> list[dict]:
    win_rate = [
        {"rank": rank, "name": name, "rate": rate}
        for rank, (name, rate) in enumerate(
            zip(NAMES, (0.7291, 0.725, 0.6924), strict=True), start=1,
        )
    ]
    pick = [
        {"rank": rank, "name": name}
        for rank, name in enumerate(reversed(NAMES), start=1)
    ]
    return [
        {"mode_name": "楚汉争霸", "period_id": 3, "period_range": "2026-11-19 ~ 2026-12-02",
         "boards": {"胜率榜": win_rate, "出场榜": pick}},
        {"mode_name": "巅峰楚汉", "period_id": 1, "period_range": "2026-11-19 ~ 2026-12-02",
         "boards": {"胜率榜": win_rate, "出场榜": pick}},
        {"mode_name": "武将放逐", "period_id": 8, "period_range": "2026-11-26 ~ 2026-12-09",
         "boards": {"武将放逐率": pick}},
    ]


@pytest.fixture
def import_env(tmp_path, monkeypatch):
    """写盘重定向到 tmp_path（runtime_data_dir 调用时求值），联动函数打桩记录调用。"""
    from types import SimpleNamespace

    env = SimpleNamespace(tmp_path=tmp_path, stale_calls=[], win_clears=[], peak_clears=[])
    monkeypatch.setattr("src.config.env.PROJECT_ROOT", tmp_path)
    # notify_official_outputs_written 直调定义处同名函数，须 patch 定义模块才能拦截
    monkeypatch.setattr(
        "src.data.recommendation_index_repository.mark_recommendation_index_stale",
        env.stale_calls.append,
    )
    monkeypatch.setattr(
        "src.data.win_rate_repository.clear_win_rate_cache",
        lambda: env.win_clears.append(True),
    )
    monkeypatch.setattr(
        "src.data.peak_win_rate_repository.clear_peak_win_rate_cache",
        lambda: env.peak_clears.append(True),
    )
    return env


def _csv_texts(data_dir: Path) -> dict[str, str]:
    return {name: (data_dir / name).read_bytes().decode("utf-8") for name in OUTPUT_NAMES}


def test_do_import_writes_five_csvs_in_image_import_schema(import_env, monkeypatch) -> None:
    data_dir = import_env.tmp_path / "data"
    data_dir.mkdir()
    (data_dir / "2v2胜率排行.csv").write_text("old", encoding="utf-8")
    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", _rankings)
    service = OfficialApiImportService(HeroNameResolver(list(NAMES)))

    summary = service._do_import()

    # UTF-8 无 BOM、LF 换行、列头与图片导入产物逐字节一致
    assert _csv_texts(data_dir) == {
        "2v2胜率排行.csv": WIN_RATE_CSV,
        "2v2出场排行.csv": RANK_ONLY_CSV,
        "巅峰赛胜率排行.csv": WIN_RATE_CSV,
        "巅峰赛出场排行.csv": RANK_ONLY_CSV,
        "武将放逐.csv": RANK_ONLY_CSV,
    }
    backups = list((data_dir / "backups").glob("2v2胜率排行-*.csv"))
    assert [backup.read_text(encoding="utf-8") for backup in backups] == ["old"]
    # 逐组联动同图片导入：2v2 组与放逐组各标记一次待重建，巅峰赛组不标记；
    # 两份胜率榜均更新 → 两个读取缓存都清
    assert import_env.stale_calls == [True, True]
    assert import_env.win_clears == [True]
    assert import_env.peak_clears == [True]
    assert summary == {
        "period_ranges": ["2026-11-19 ~ 2026-12-02", "2026-11-26 ~ 2026-12-09"],
        "counts": {
            "2v2": {"胜率榜": 3, "出场榜": 3},
            "peak": {"胜率榜": 3, "出场榜": 3},
            "exile": {"武将放逐率": 3},
        },
    }


def test_do_import_blocks_unknown_hero_without_touching_files(import_env, monkeypatch) -> None:
    data_dir = import_env.tmp_path / "data"
    data_dir.mkdir()
    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", _rankings)
    service = OfficialApiImportService(HeroNameResolver(["王羲之", "赵奢"]))

    with pytest.raises(ValueError) as excinfo:
        service._do_import()

    message = str(excinfo.value)
    assert message.startswith("官网榜单名称校验失败：")
    assert "存在未确认武将：2:偃师" in message
    assert "请先通过「检查公告更新」同步武将数据后重试" in message
    assert list(data_dir.iterdir()) == []
    assert import_env.stale_calls == []


def test_do_import_reports_partial_write_failure(import_env, monkeypatch) -> None:
    data_dir = import_env.tmp_path / "data"
    data_dir.mkdir()
    for name in OUTPUT_NAMES:
        (data_dir / name).write_bytes(b"old\n")
    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", _rankings)
    real_write = service_module.atomic_write_text

    def failing_write(path, content) -> None:
        if Path(path).name == "巅峰赛胜率排行.csv":
            raise PermissionError(13, "文件被占用")
        real_write(path, content)

    monkeypatch.setattr(service_module, "atomic_write_text", failing_write)
    service = OfficialApiImportService(HeroNameResolver(list(NAMES)))

    with pytest.raises(RuntimeError) as excinfo:
        service._do_import()

    message = str(excinfo.value)
    assert message.startswith("榜单写入失败，文件可能正被其他程序占用：")
    assert "2v2胜率排行.csv、2v2出场排行.csv 已更新" in message
    assert "巅峰赛胜率排行.csv、巅峰赛出场排行.csv、武将放逐.csv 未更新" in message
    texts = _csv_texts(data_dir)
    assert texts["2v2胜率排行.csv"] == WIN_RATE_CSV
    assert texts["2v2出场排行.csv"] == RANK_ONLY_CSV
    assert [texts[name] for name in OUTPUT_NAMES[2:]] == ["old\n"] * 3
    # 已写入的 2v2 两份联动生效（待重建 + 清 2v2 缓存），未写入的巅峰赛胜率缓存不动
    assert import_env.stale_calls == [True]
    assert import_env.win_clears == [True]
    assert import_env.peak_clears == []


def test_do_import_first_file_failure_skips_downstream_notify(import_env, monkeypatch) -> None:
    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", _rankings)

    def failing_write(path, content) -> None:
        raise PermissionError(13, "文件被占用")

    monkeypatch.setattr(service_module, "atomic_write_text", failing_write)
    service = OfficialApiImportService(HeroNameResolver(list(NAMES)))

    with pytest.raises(RuntimeError, match="注意：无 已更新；"):
        service._do_import()
    assert import_env.stale_calls == []
    assert import_env.win_clears == []


def test_run_import_emits_actionable_or_generic_failure(import_env, monkeypatch) -> None:
    failed: list[str] = []
    service = OfficialApiImportService(HeroNameResolver(list(NAMES)))
    service.failed.connect(failed.append)

    def broken_fetch() -> list[dict]:
        raise HeroRankingFetchError("官网接口返回错误（modes）：模式不可用（errCode=404）")

    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", broken_fetch)
    service._run_import()
    monkeypatch.setattr(
        service_module, "fetch_latest_hero_rankings",
        lambda: {}["period_range"],  # 未预期错误：文案只给兜底，细节在日志
    )
    service._run_import()

    assert failed == [
        "官网接口返回错误（modes）：模式不可用（errCode=404）",
        "官网榜单导入发生未预期错误，详见日志",
    ]


def test_import_latest_runs_in_background_and_rejects_while_busy(
    import_env, monkeypatch, qapp,
) -> None:
    release = threading.Event()

    def slow_fetch() -> list[dict]:
        release.wait(timeout=5)
        return _rankings()

    monkeypatch.setattr(service_module, "fetch_latest_hero_rankings", slow_fetch)
    completed: list[dict] = []
    failed: list[str] = []
    statuses: list[str] = []
    service = OfficialApiImportService(HeroNameResolver(list(NAMES)))
    service.progress.connect(statuses.append)
    service.completed.connect(completed.append)
    service.failed.connect(failed.append)

    assert service.import_latest() is True
    assert service.is_busy is True
    assert service.import_latest() is False

    release.set()
    service._thread.join(timeout=5)
    qapp.processEvents()  # 工作线程发出的信号排队到 GUI 线程，泵事件后送达

    assert service.is_busy is False
    assert failed == []
    assert len(completed) == 1
    assert statuses == ["正在从官网获取榜单...", "正在校验武将名称...", "正在写入榜单文件..."]
    assert _csv_texts(import_env.tmp_path / "data") == {
        "2v2胜率排行.csv": WIN_RATE_CSV, "2v2出场排行.csv": RANK_ONLY_CSV,
        "巅峰赛胜率排行.csv": WIN_RATE_CSV, "巅峰赛出场排行.csv": RANK_ONLY_CSV,
        "武将放逐.csv": RANK_ONLY_CSV,
    }
