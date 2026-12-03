"""官网武将榜单（武将胜率专题页 act/wjsl）采集。

- 数据源：actapi.ztgame.com/v1/mjs/GeneralMode（公开 JSON API，无鉴权）
- 链路：modes（板块列表）→ periods（期数）→ rankings（榜单），响应信封
  {errCode, errMsg, data}，errCode==0 视为成功
- 板块按名称匹配而非写死 mode_id（板块列表可能增删；period_id 全局递增，
  传参永远用 period_id）；期数取 default_period_id，即官网默认展示的最新一期
- 字段不齐是常态：dynasty/image_url 仅各榜前三名有，本模块只取榜单导入需要的
  rank / general_name / rate，其余结构异常一律按「与预期不符」报错
"""

from __future__ import annotations

import json
from typing import Any
from urllib.parse import urlencode

from src.scraper.official_source.crawler import fetch

GENERAL_MODE_API_BASE = "https://actapi.ztgame.com/v1/mjs/GeneralMode"
WIN_RATE_BOARD_TITLE = "胜率榜"
PICK_BOARD_TITLE = "出场榜"
EXILE_BOARD_TITLE = "武将放逐率"
# 各板块预期的榜单标题（顺序即官网页面展示序）；胜率榜条目带 rate，其余只有排名
BOARD_TITLES_BY_MODE = {
    "楚汉争霸": (WIN_RATE_BOARD_TITLE, PICK_BOARD_TITLE),
    "巅峰楚汉": (WIN_RATE_BOARD_TITLE, PICK_BOARD_TITLE),
    "武将放逐": (EXILE_BOARD_TITLE,),
}


class HeroRankingFetchError(RuntimeError):
    """官网榜单接口请求失败，或返回结构与预期不符。"""


def _structure_error(detail: str) -> HeroRankingFetchError:
    return HeroRankingFetchError(f"官网返回的榜单结构与预期不符：{detail}，未写入任何数据")


def _field(entry: object, key: str, types: tuple[type, ...], where: str) -> Any:
    """取条目字段并校验类型；bool 是 int 子类，需单独排除。"""
    value = entry.get(key) if isinstance(entry, dict) else None
    if isinstance(value, bool) or not isinstance(value, types):
        raise _structure_error(f"{where}的 {key} 缺失或类型异常：{value!r}")
    return value


def _api_get(endpoint: str, **params: str | int) -> Any:
    """GET 单个端点并返回信封 data；请求失败、非 JSON、errCode≠0 一律抛错。"""
    query = urlencode(params)
    url = f"{GENERAL_MODE_API_BASE}/{endpoint}" + (f"?{query}" if query else "")
    try:
        text = fetch(url)
    except Exception as exc:
        raise HeroRankingFetchError(
            f"官网榜单接口请求失败（{endpoint}：{exc}），请检查网络后重试"
        ) from exc
    try:
        payload = json.loads(text)
    except ValueError as exc:
        raise HeroRankingFetchError(f"官网榜单接口返回非 JSON 内容（{endpoint}）") from exc
    code = payload.get("errCode") if isinstance(payload, dict) else None
    if code not in (0, "0"):
        message = payload.get("errMsg") if isinstance(payload, dict) else None
        raise HeroRankingFetchError(f"官网接口返回错误（{endpoint}）：{message}（errCode={code}）")
    return payload.get("data")


def parse_mode_ids(data: object) -> dict[str, int]:
    """从 modes 响应取目标板块的 {名称: mode_id}，缺任一目标板块即报错。"""
    modes = _field(data, "modes", (list,), "板块列表")
    ids: dict[str, int] = {}
    for index, mode in enumerate(modes, start=1):
        where = f"板块条目 {index}"
        name = _field(mode, "name", (str,), where)
        ids[name] = _field(mode, "mode_id", (int,), where)
    missing = [name for name in BOARD_TITLES_BY_MODE if name not in ids]
    if missing:
        raise _structure_error(
            f"接口未返回目标板块 {'、'.join(missing)}（现有板块：{'、'.join(ids) or '无'}）"
        )
    return {name: ids[name] for name in BOARD_TITLES_BY_MODE}


def parse_default_period(data: object) -> tuple[int, str]:
    """从 periods 响应取 (default_period_id, 起止日期)；默认期不在列表内即报错。"""
    default_id = _field(data, "default_period_id", (int,), "期数列表")
    periods = _field(data, "periods", (list,), "期数列表")
    matched = [
        period for period in periods
        if isinstance(period, dict) and period.get("period_id") == default_id
    ]
    if len(matched) != 1:
        raise _structure_error(f"默认期数 {default_id} 不在期数列表内")
    start = _field(matched[0], "start_date", (str,), f"期数 {default_id}")
    end = _field(matched[0], "end_date", (str,), f"期数 {default_id}")
    return default_id, f"{start} ~ {end}"


def _parse_entries(entries: object, mode_name: str, title: str) -> list[dict]:
    if not isinstance(entries, list) or not entries:
        raise _structure_error(f"{mode_name}「{title}」榜单为空")
    requires_rate = title == WIN_RATE_BOARD_TITLE
    rows: list[dict] = []
    seen_ranks: set[int] = set()
    for entry in entries:
        where = f"{mode_name}「{title}」"
        rank = _field(entry, "rank", (int,), where)
        name = _field(entry, "general_name", (str,), where).strip()
        if rank < 1:
            raise _structure_error(f"{where}存在非法排名：{rank}")
        if rank in seen_ranks:
            raise _structure_error(f"{where}排名重复：{rank}")
        if not name:
            raise _structure_error(f"{where}排名 {rank} 的武将名为空")
        seen_ranks.add(rank)
        row = {"rank": rank, "name": name}
        if requires_rate:
            rate = _field(entry, "rate", (int, float), f"{where}排名 {rank}（{name}）")
            if not 0 <= rate <= 1:
                raise _structure_error(f"{where}排名 {rank}（{name}）胜率超出 0~1：{rate}")
            row["rate"] = float(rate)
        rows.append(row)
    rows.sort(key=lambda row: row["rank"])
    return rows


def parse_boards(data: object, mode_name: str) -> dict[str, list[dict]]:
    """从 rankings 响应取 {榜单标题: 条目列表}，条目按排名升序。"""
    if not isinstance(data, list):
        raise _structure_error(f"{mode_name}榜单不是列表")
    lists_by_title = {
        board["board_title"]: board.get("list")
        for board in data if isinstance(board, dict) and "board_title" in board
    }
    board_titles = BOARD_TITLES_BY_MODE[mode_name]
    missing = [title for title in board_titles if title not in lists_by_title]
    if missing:
        raise _structure_error(f"{mode_name}缺少「{'」「'.join(missing)}」榜")
    return {title: _parse_entries(lists_by_title[title], mode_name, title) for title in board_titles}


def fetch_latest_hero_rankings() -> list[dict]:
    """拉取各目标板块官网默认期（最新一期）的榜单。

    返回 [{"mode_name", "period_id", "period_range", "boards": {榜单标题: 条目}}]，
    条目为 {"rank", "name", "rate"}：rate 保持接口原值（0~1 小数），仅胜率榜有。
    """
    mode_ids = parse_mode_ids(_api_get("modes"))
    rankings: list[dict] = []
    for mode_name, mode_id in mode_ids.items():
        period_id, period_range = parse_default_period(_api_get("periods", mode_id=mode_id))
        boards = parse_boards(
            _api_get("rankings", mode_id=mode_id, period_id=period_id), mode_name,
        )
        rankings.append({
            "mode_name": mode_name,
            "period_id": period_id,
            "period_range": period_range,
            "boards": boards,
        })
    return rankings
