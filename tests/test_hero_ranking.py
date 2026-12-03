"""官网武将榜单采集测试。"""

from __future__ import annotations

import json
import urllib.error

import pytest
from src.scraper.official_source import hero_ranking as ranking_module
from src.scraper.official_source.hero_ranking import (
    HeroRankingFetchError,
    fetch_latest_hero_rankings,
    parse_boards,
    parse_default_period,
    parse_mode_ids,
)

_API_BASE = "https://actapi.ztgame.com/v1/mjs/GeneralMode/"

MODES = [
    {"mode_id": 3, "name": "楚汉争霸", "banner_img": "https://siteres.ztgame.com/a.png"},
    {"mode_id": 1, "name": "巅峰楚汉", "banner_img": "https://siteres.ztgame.com/b.png"},
    {"mode_id": 8, "name": "武将放逐", "banner_img": "https://siteres.ztgame.com/c.png"},
    {"mode_id": 2, "name": "巅峰身份", "banner_img": "https://siteres.ztgame.com/d.png"},
]

WIN_RATE_BOARD = {
    "board_title": "胜率榜",
    # 接口可能乱序、名称带首尾空白；dynasty/image_url 仅前三名有，不参与解析
    "list": [
        {"rank": 2, "general_name": " 偃师 ", "rate": 0.7015},
        {"rank": 1, "general_name": "王羲之", "rate": 0.7065, "dynasty": "东晋",
         "image_url": "https://siteres.ztgame.com/x.png"},
    ],
}
PICK_BOARD = {
    "board_title": "出场榜",
    "list": [{"rank": 1, "general_name": "王异"}, {"rank": 2, "general_name": "赵奢"}],
}
EXILE_BOARD = {"board_title": "武将放逐率", "list": [{"rank": 1, "general_name": "曹仁"}]}


def _envelope(data: object, err_code: int = 0, err_msg: str = "success") -> str:
    return json.dumps({"errCode": err_code, "errMsg": err_msg, "data": data})


def _periods(mode_id: int, period_id: int) -> dict:
    return {
        "mode_id": mode_id,
        "default_period_id": period_id,
        "periods": [{"period_id": period_id, "period_no": 1,
                     "start_date": "2026-11-19", "end_date": "2026-12-02"}],
    }


def _fetch_spy(responses: list[str], requested: list[str]):
    """按调用顺序吐出响应，并记录请求过的 URL。"""

    def fake_fetch(url: str, binary: bool = False) -> str:
        requested.append(url)
        return responses.pop(0)

    return fake_fetch


def test_fetch_latest_walks_modes_periods_rankings(monkeypatch) -> None:
    requested: list[str] = []
    monkeypatch.setattr(ranking_module, "fetch", _fetch_spy([
        _envelope({"modes": MODES}),
        _envelope(_periods(3, 3)), _envelope([WIN_RATE_BOARD, PICK_BOARD]),
        _envelope(_periods(1, 1)), _envelope([WIN_RATE_BOARD, PICK_BOARD]),
        _envelope(_periods(8, 8)), _envelope([EXILE_BOARD]),
    ], requested))

    rankings = fetch_latest_hero_rankings()

    # mode_id 按名称从 modes 解析，period_id 取 default_period_id（两者均不写死）
    assert requested == [
        _API_BASE + "modes",
        _API_BASE + "periods?mode_id=3", _API_BASE + "rankings?mode_id=3&period_id=3",
        _API_BASE + "periods?mode_id=1", _API_BASE + "rankings?mode_id=1&period_id=1",
        _API_BASE + "periods?mode_id=8", _API_BASE + "rankings?mode_id=8&period_id=8",
    ]
    assert [mode["mode_name"] for mode in rankings] == ["楚汉争霸", "巅峰楚汉", "武将放逐"]
    peak = rankings[1]
    assert (peak["period_id"], peak["period_range"]) == (1, "2026-11-19 ~ 2026-12-02")
    assert peak["boards"]["胜率榜"] == [
        {"rank": 1, "name": "王羲之", "rate": 0.7065},
        {"rank": 2, "name": "偃师", "rate": 0.7015},
    ]
    assert peak["boards"]["出场榜"] == [
        {"rank": 1, "name": "王异"}, {"rank": 2, "name": "赵奢"},
    ]
    assert rankings[2]["boards"] == {"武将放逐率": [{"rank": 1, "name": "曹仁"}]}


def test_parse_mode_ids_reports_missing_target_modes() -> None:
    with pytest.raises(
        HeroRankingFetchError,
        match="未返回目标板块 楚汉争霸、巅峰楚汉、武将放逐（现有板块：巅峰身份）",
    ):
        parse_mode_ids({"modes": [{"mode_id": 2, "name": "巅峰身份"}]})
    with pytest.raises(HeroRankingFetchError, match="板块列表的 modes 缺失或类型异常"):
        parse_mode_ids(None)


def test_parse_default_period_rejects_default_not_listed() -> None:
    assert parse_default_period(_periods(3, 3)) == (3, "2026-11-19 ~ 2026-12-02")
    data = {**_periods(3, 3), "default_period_id": 9}
    with pytest.raises(HeroRankingFetchError, match="默认期数 9 不在期数列表内"):
        parse_default_period(data)


def test_parse_boards_reports_missing_board_title_and_bad_container() -> None:
    with pytest.raises(HeroRankingFetchError, match="巅峰楚汉缺少「出场榜」榜"):
        parse_boards([WIN_RATE_BOARD], "巅峰楚汉")
    with pytest.raises(HeroRankingFetchError, match="楚汉争霸榜单不是列表"):
        parse_boards(WIN_RATE_BOARD, "楚汉争霸")
    with pytest.raises(HeroRankingFetchError, match="楚汉争霸「出场榜」榜单为空"):
        parse_boards([WIN_RATE_BOARD, {"board_title": "出场榜", "list": []}], "楚汉争霸")


@pytest.mark.parametrize(("entries", "detail"), [
    ([{"rank": 0, "general_name": "王异"}], "楚汉争霸「出场榜」存在非法排名：0"),
    ([{"rank": "1", "general_name": "王异"}], "的 rank 缺失或类型异常：'1'"),
    ([{"general_name": "王异"}], "的 rank 缺失或类型异常：None"),
    ([{"rank": True, "general_name": "王异"}], "的 rank 缺失或类型异常：True"),
    ([{"rank": 1, "general_name": "王异"}, {"rank": 1, "general_name": "赵奢"}], "排名重复：1"),
    ([{"rank": 1, "general_name": "  "}], "排名 1 的武将名为空"),
    ([{"rank": 1}], "的 general_name 缺失或类型异常：None"),
])
def test_parse_boards_rejects_invalid_entries(entries, detail) -> None:
    boards = [WIN_RATE_BOARD, {"board_title": "出场榜", "list": entries}]
    with pytest.raises(HeroRankingFetchError, match=detail) as excinfo:
        parse_boards(boards, "楚汉争霸")
    assert "未写入任何数据" in str(excinfo.value)


@pytest.mark.parametrize(("entry", "detail"), [
    ({"rank": 2, "general_name": "赵奢"}, "排名 2（赵奢）的 rate 缺失或类型异常：None"),
    ({"rank": 2, "general_name": "赵奢", "rate": "0.69"}, "的 rate 缺失或类型异常：'0.69'"),
    ({"rank": 2, "general_name": "赵奢", "rate": 69.17}, "胜率超出 0~1：69.17"),
])
def test_parse_boards_requires_valid_rate_on_win_rate_board(entry, detail) -> None:
    board = {"board_title": "胜率榜", "list": [{"rank": 1, "general_name": "王羲之", "rate": 0.7}, entry]}
    with pytest.raises(HeroRankingFetchError, match=detail):
        parse_boards([board, PICK_BOARD], "楚汉争霸")


def test_api_error_envelope_raises_with_code_and_message(monkeypatch) -> None:
    monkeypatch.setattr(
        ranking_module, "fetch",
        lambda url, binary=False: _envelope(None, 404, "模式不可用"),
    )
    with pytest.raises(
        HeroRankingFetchError, match="官网接口返回错误（modes）：模式不可用（errCode=404）",
    ):
        fetch_latest_hero_rankings()


def test_fetch_failure_wrapped_with_network_hint(monkeypatch) -> None:
    def failing_fetch(url: str, binary: bool = False) -> str:
        raise urllib.error.URLError("connection refused")

    monkeypatch.setattr(ranking_module, "fetch", failing_fetch)
    with pytest.raises(
        HeroRankingFetchError,
        match="官网榜单接口请求失败（modes：.*connection refused.*），请检查网络后重试",
    ):
        fetch_latest_hero_rankings()


def test_non_json_response_raises(monkeypatch) -> None:
    monkeypatch.setattr(ranking_module, "fetch", lambda url, binary=False: "<html>502</html>")
    with pytest.raises(HeroRankingFetchError, match="官网榜单接口返回非 JSON 内容（modes）"):
        fetch_latest_hero_rankings()
