"""公告解析、武将相关判定、百科 diff 与公告服务测试。"""

from __future__ import annotations

import json
import os
import re
import time
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from src.business.announcement import announcement_service as service_module
from src.business.announcement.announcement_service import AnnouncementService
from src.business.recognition.session_guard import BusyGate
from src.data.announcement_manager import (
    Announcement,
    AnnouncementManager,
    AnnouncementStatus,
    BaikeHeroEntry,
    BaikeSnapshot,
    HeroChange,
    load_baike_snapshot,
    save_baike_snapshot,
)
from src.data.baike_ignore_store import IgnoreEntry, ignore_entry, remove_entry
from src.data.hero_manager import HeroManager
from src.data.models import Hero
from src.scraper.official_source import announcement as announcement_module
from src.scraper.official_source.announcement import (
    build_hero_snapshot,
    build_update_candidates,
    classify_hero_related,
    diff_heroes,
    format_hero_full_text,
    hero_content_hash,
    hero_field_diff_summary,
    parse_announcement_list,
)
from src.ui.app.announcement_update_coordinator import AnnouncementUpdateCoordinator
from src.ui.app.main_window import MainWindow

HERO_NAMES = {"贾诩", "马钧", "山涛", "王元姬", "羊祜"}

SAMPLE_API_RESPONSE = {
    "code": 0,
    "data": {
        "total": 146,
        "current_page": 1,
        "last_page": 30,
        "list": [
            {
                "id": 209,
                "title": "8月13日05：00停服更新预告",
                "content": "<p>将军们好：</p><p>以下为8月13日停服更新内容。</p>",
                "publishdate": "2026-08-12 18:27:50",
                "defaulturl": "008-1786-000d1-530470.html",
            },
            {
                "id": 208,
                "title": "8月10日21：35在线更新通知,",
                "content": "<p>将军们好：</p>",
                "publishdate": "2026-08-10 21:32:00",
                "defaulturl": "003-1786-000d0-530245.html",
            },
        ],
    },
}

ANNOUNCEMENT_813 = """
<h1><strong>【新增武将】</strong></h1>
<h2>东方朔</h2>
<p>——4体力 4手牌上限 西汉 普通</p>
<p>奏牍三千：回合开始时……</p>
<h1><strong>【武将调整】</strong></h1>
<h2>贾诩（增强）</h2>
<p><u>算无遗策</u></p>
<p>修改前：你打出的战法牌无法被识破抵消；你可以将任意战法牌当作识破打出。</p>
<p>修改后：你打出的战法牌无法被识破抵消；当战法牌即将对你生效时，你可以将1张牌当作识破打出。</p>
<h2>马钧（削弱）</h2>
<p><u>龙骨汲流</u></p>
<p>修改前：……</p>
<p>修改后：……</p>
<h1><strong>【新增活动】</strong></h1>
<p>1.丹青阁上新……</p>
"""

ANNOUNCEMENT_810_DUNGEON = """
<p>将军们好：</p>
<p>本次更新内容如下：</p>
<p>1.收藏-形象界面的倒计时信息……</p>
<p>3.修正司马衷何不食肉糜描述；</p>
<p>4.司马衷何不食肉糜给贾南风出牌阶段效果，调整为每回合限1次；</p>
"""

ANNOUNCEMENT_FIX_WITH_HERO_NAMES = """
<p>1.修复山涛八斗方醉技能……</p>
<p>9.修复山涛八斗方醉发动后半段效果时会触发王元姬烛奸抑势技能的问题。</p>
"""

ANNOUNCEMENT_ADJUST_UNKNOWN = """
<h1><strong>【武将调整】</strong></h1>
<h2>神秘武将（增强）</h2>
<p>修改前：……</p>
<p>修改后：……</p>
"""

ANNOUNCEMENT_ADJUST_NO_PAREN = """
<h1><strong>【武将调整】</strong></h1>
<h2>山涛</h2>
<p>修改前：……</p>
<p>修改后：……</p>
"""

NOTICE_PAGE_HTML = """
<li>
  <span class="news-icon">公告</span>
  <a href="/news/008-1786-000d1-530470.html" rel="noopener noreferrer">
    <strong class="news-stro-title">8月13日05：00停服更新预告</strong>
    <div class="divmsg">将军们好： 以下为8月13日停服更新内容</div>
    <span class="time">2026-08-12</span>
  </a>
</li>
<li>
  <span class="news-icon">公告</span>
  <a href="/news/003-1786-000d0-530245.html" rel="noopener noreferrer">
    <strong class="news-stro-title">8月10日21：35在线更新通知,</strong>
    <div class="divmsg">将军们好</div>
    <span class="time">2026-08-10</span>
  </a>
</li>
"""


def _hero(**overrides) -> dict:
    hero = {
        "id": 1,
        "name": "贾诩",
        "title": "",
        "faction": "魏",
        "position": "控制",
        "max_hp": 4,
        "max_hand": 4,
        "gender": "男",
        "difficulty": 2,
        "mode_viability": {},
        "last_updated": "2026-07-16",
        "icon_url": "https://siteres.ztgame.com/a.png",
        "skills": [
            {"name": "算无遗策", "description": "你打出的战法牌无法被识破抵消。", "settlement": "结算详情。"},
        ],
    }
    hero.update(overrides)
    return hero


def _raw_announcement(announcement_id: int, url: str, **overrides) -> dict:
    raw = {
        "id": announcement_id,
        "title": "8月13日05：00停服更新预告",
        "content": ANNOUNCEMENT_813,
        "url": url,
        "publishdate": "2026-08-12 18:27:50",
    }
    raw.update(overrides)
    return raw


def _make_service(tmp_path, with_ignore: bool = False):
    manager = AnnouncementManager(tmp_path / "announcements.json")
    heroes = HeroManager()
    heroes._items = {
        1: Hero.model_validate(_hero(id=1, name="贾诩")),
        2: Hero.model_validate(_hero(id=2, name="马钧")),
    }
    service = AnnouncementService(
        manager,
        heroes,
        snapshot_path=tmp_path / "baike_snapshot.json",
        ignore_path=tmp_path / "baike_ignore.json" if with_ignore else None,
    )
    return service, manager


# ============================================================
# 公告解析
# ============================================================


def test_parse_announcement_list() -> None:
    items = parse_announcement_list(SAMPLE_API_RESPONSE)
    assert len(items) == 2
    assert items[0]["id"] == 209
    assert items[0]["url"] == "https://mjs.ztgame.com/news/008-1786-000d1-530470.html"
    assert items[1]["publishdate"] == "2026-08-10 21:32:00"


def test_parse_announcement_list_invalid() -> None:
    with pytest.raises(ValueError):
        parse_announcement_list({"code": 0, "data": {}})


def test_parse_notice_page_html_fallback() -> None:
    items = announcement_module._parse_notice_page_html(NOTICE_PAGE_HTML)
    assert len(items) == 2
    assert items[0]["title"] == "8月13日05：00停服更新预告"
    assert items[0]["url"] == "https://mjs.ztgame.com/news/008-1786-000d1-530470.html"
    assert items[0]["content"] == ""
    assert items[0]["content_missing"] is True


# ============================================================
# 公告翻页（两次检查间新增超过单页条数时补拉）
# ============================================================


def _api_page(items: list[dict]) -> str:
    return json.dumps({"code": 0, "data": {"list": items}})


def _api_item(item_id: int, filename: str) -> dict:
    return {
        "id": item_id,
        "title": f"公告{item_id}",
        "content": "<p>正文</p>",
        "publishdate": "2026-08-12 18:27:50",
        "defaulturl": filename,
    }


def _page_fetch_spy(pages: dict[int, list[dict]], requested: list[int]):
    """按 URL 中的 page 参数返回对应页响应，并记录请求过的页码。"""
    def fake_fetch(url: str, binary: bool = False) -> str:
        page = int(re.search(r"page=(\d+)", url).group(1))
        requested.append(page)
        return _api_page(pages[page])
    return fake_fetch


def test_fetch_latest_announcements_stops_first_page_when_all_known(monkeypatch) -> None:
    pages = {1: [_api_item(210, "a.html"), _api_item(209, "b.html")]}
    requested: list[int] = []
    monkeypatch.setattr(announcement_module, "fetch", _page_fetch_spy(pages, requested))
    known = {"https://mjs.ztgame.com/news/a.html", "https://mjs.ztgame.com/news/b.html"}

    items = announcement_module.fetch_latest_announcements(known_keys=known)

    assert requested == [1]
    assert [item["id"] for item in items] == [210, 209]


def test_fetch_latest_announcements_paginates_until_known_page(monkeypatch) -> None:
    # 修复场景：两次检查之间新公告挤满首页，更早的公告被挤到第 2 页——
    # 旧单页实现拿不到它，翻页后第 2 页整页已知即停
    pages = {
        1: [_api_item(212, "new1.html"), _api_item(211, "new2.html")],
        2: [_api_item(210, "old1.html"), _api_item(209, "old2.html")],
    }
    requested: list[int] = []
    monkeypatch.setattr(announcement_module, "fetch", _page_fetch_spy(pages, requested))
    known = {
        "https://mjs.ztgame.com/news/old1.html",
        "https://mjs.ztgame.com/news/old2.html",
    }

    items = announcement_module.fetch_latest_announcements(known_keys=known)

    assert requested == [1, 2]
    assert [item["id"] for item in items] == [212, 211, 210, 209]


def test_fetch_latest_announcements_stops_on_empty_page(monkeypatch) -> None:
    pages = {1: [_api_item(212, "new1.html")], 2: [_api_item(211, "new2.html")], 3: []}
    requested: list[int] = []
    monkeypatch.setattr(announcement_module, "fetch", _page_fetch_spy(pages, requested))

    items = announcement_module.fetch_latest_announcements(
        known_keys={"https://mjs.ztgame.com/news/none.html"}
    )

    assert requested == [1, 2, 3]
    assert [item["id"] for item in items] == [212, 211]


def test_fetch_latest_announcements_empty_known_fetches_max_pages(monkeypatch, caplog) -> None:
    # 空已知集合（首次运行）：翻满上限补时间轴历史，并留告警供人工关注
    pages = {page: [_api_item(900 + page, f"p{page}.html")] for page in range(1, 5)}
    requested: list[int] = []
    monkeypatch.setattr(announcement_module, "fetch", _page_fetch_spy(pages, requested))

    with caplog.at_level("WARNING", logger=announcement_module.logger.name):
        items = announcement_module.fetch_latest_announcements(known_keys=set())

    assert requested == [1, 2, 3, 4]
    assert len(items) == 4
    assert "上限" in caplog.text


def test_fetch_latest_announcements_default_call_fetches_max_pages(monkeypatch) -> None:
    # 无参调用（外部调用方兼容）：与空集合同行为但不告警
    pages = {page: [_api_item(900 + page, f"p{page}.html")] for page in range(1, 5)}
    requested: list[int] = []
    monkeypatch.setattr(announcement_module, "fetch", _page_fetch_spy(pages, requested))

    items = announcement_module.fetch_latest_announcements()

    assert requested == [1, 2, 3, 4]
    assert len(items) == 4


# ============================================================
# 武将相关判定
# ============================================================


def test_classify_813_hero_announcement() -> None:
    related, matched = classify_hero_related("8月13日05：00停服更新预告", ANNOUNCEMENT_813, HERO_NAMES)
    assert related is True
    by_name = {item["name"]: item for item in matched}
    assert by_name["东方朔"]["change"] == "新增"
    assert by_name["东方朔"]["known"] is False
    assert by_name["贾诩"]["change"] == "增强"
    assert by_name["贾诩"]["known"] is True
    assert by_name["马钧"]["change"] == "削弱"


def test_classify_new_hero_with_parenthesized_note() -> None:
    """新增武将行带获取渠道/生效时间后缀（赛季预告、停服更新预告的实际写法）仍解析出裸名。"""
    html = """
    <p>【新增武将】</p>
    <p>刘裕（战令武将）</p>
    <p>——7体力 3手牌上限 刘宋 传说</p>
    <p>龙行虎步：当你每累计打出4张行动牌后，可以选择手牌上限+1或装备上限+1。</p>
    <p>檀道济（大将军武将）</p>
    <p>周处（10月15日05:00更新）</p>
    <p>王羲之（战令武将，10月15日00:00新赛季更新）</p>
    <p>嬴政（2月15日开启）</p>
    <p>羊祜(大将军武将)</p>
    <p>金日磾</p>
    <p>（南山猛虎：其他角色与你的距离为1。）</p>
    <p>【新增活动】</p>
    <p>1.战令商店更新：本期新增武将为“王导”；</p>
    """
    related, matched = classify_hero_related("第11赛季将于11月15日开启！", html, HERO_NAMES)
    assert related is True
    # 括号说明全/半角、含时间、含逗号都剥掉；裸名行与整行括号的技能说明行各安其位
    assert [item["name"] for item in matched] == [
        "刘裕", "檀道济", "周处", "王羲之", "嬴政", "羊祜", "金日磾",
    ]
    assert {item["change"] for item in matched} == {"新增"}
    assert {item["name"]: item["known"] for item in matched}["羊祜"] is True


def test_classify_dungeon_adjustment_not_related() -> None:
    related, matched = classify_hero_related(
        "8月10日21：35在线更新通知,", ANNOUNCEMENT_810_DUNGEON, HERO_NAMES
    )
    assert related is False
    assert matched == []


def test_classify_fix_mentioning_heroes_not_related() -> None:
    related, matched = classify_hero_related(
        "8月7日17：40在线更新通知", ANNOUNCEMENT_FIX_WITH_HERO_NAMES, HERO_NAMES
    )
    assert related is False
    assert matched == []


def test_classify_adjust_unknown_name() -> None:
    related, matched = classify_hero_related("停服更新预告", ANNOUNCEMENT_ADJUST_UNKNOWN, HERO_NAMES)
    assert related is True
    assert matched[0]["name"] == "神秘武将"
    assert matched[0]["change"] == "增强"
    assert matched[0]["known"] is False


def test_classify_adjust_known_without_paren() -> None:
    related, matched = classify_hero_related("停服更新预告", ANNOUNCEMENT_ADJUST_NO_PAREN, HERO_NAMES)
    assert related is True
    assert matched[0]["name"] == "山涛"
    assert matched[0]["change"] == "调整"
    assert matched[0]["known"] is True


def test_classify_adjust_ignores_activity_heroes_and_respects_name_bounds() -> None:
    """活动/联动前缀武将（如《三国》刘备/曹操）不入 matched_heroes；新增与调整统一 2-10 字纯中文/间隔号。"""
    html = """
    <h1><strong>【新增武将】</strong></h1>
    <h2>爱新觉罗·努尔哈赤（战令武将）</h2>
    <p>——4体力 4手牌上限 清 传说</p>
    <h2>一二三四五六七八九十</h2>
    <h2>一二三四五六七八九十一</h2>
    <h1><strong>【武将调整】</strong></h1>
    <h2>吕布（增强）</h2>
    <p>无双飞将</p>
    <h2>《三国》曹操（增强）</h2>
    <p>刺客之流</p>
    <p>《三国》刘备（削弱）</p>
    <p>无敌二弟</p>
    <h2>[活动]关羽（调整）</h2>
    <h2>爱新觉罗·皇太极（增强）</h2>
    <h2>甲乙丙丁戊己庚辛壬癸（削弱）</h2>
    <h2>一二三四五六七八九十一（调整）</h2>
    <h2>甲（增强）</h2>
    """
    related, matched = classify_hero_related("停服更新预告", html, HERO_NAMES)
    assert related is True
    assert [(item["name"], item["change"]) for item in matched] == [
        ("爱新觉罗·努尔哈赤", "新增"),
        ("一二三四五六七八九十", "新增"),
        ("吕布", "增强"),
        ("爱新觉罗·皇太极", "增强"),
        ("甲乙丙丁戊己庚辛壬癸", "削弱"),
    ]


def test_classify_activity_only_adjustment_closes_via_mark_ready(tmp_path) -> None:
    """调整章节全为活动武将时 matched 为空，合入后由 mark_ready_if_updated 自动收口为 APPLIED。"""
    html = """
    <h1><strong>【武将调整】</strong></h1>
    <h2>《三国》曹操（增强）</h2>
    <p>刺客之流</p>
    <p>《三国》刘备（削弱）</p>
    <p>无敌二弟</p>
    """
    related, matched = classify_hero_related("活动模式平衡性调整", html, HERO_NAMES)
    assert related is True
    assert matched == []

    manager = AnnouncementManager(tmp_path / "announcements.json")
    manager.merge_new([{
        "id": 999,
        "title": "活动模式平衡性调整",
        "content": html,
        "url": "https://mjs.ztgame.com/news/activity-only.html",
        "publishdate": "2026-11-05 10:00:00",
        "hero_related": related,
        "matched_heroes": matched,
    }])
    assert manager.list_all()[0].status is AnnouncementStatus.PENDING
    assert manager.mark_ready_if_updated({"added": [], "modified": [], "removed": []}, set()) is True
    assert manager.list_all()[0].status is AnnouncementStatus.APPLIED


# ============================================================
# 内容哈希与 diff
# ============================================================


def test_hero_content_hash_ignores_local_fields() -> None:
    base = _hero()
    local_edited = _hero(title="本地称号", mode_viability={"2v2": "T1"}, difficulty=3)
    assert hero_content_hash(base) == hero_content_hash(local_edited)


def test_hero_content_hash_normalizes_format_variations() -> None:
    plain = _hero(skills=[
        {"name": "算无遗策", "description": "可以将1张牌当作识破打出", "settlement": "结算详情。"},
    ])
    styled = _hero(skills=[
        {"name": "<b>算无遗策</b>", "description": "可以将１张牌当作识破打出  ", "settlement": "结算详情。  "},
    ])
    assert hero_content_hash(plain) == hero_content_hash(styled)


def test_hero_content_hash_changes_on_skill_change() -> None:
    before = _hero()
    after = _hero(skills=[
        {"name": "算无遗策", "description": "修改后的描述", "settlement": "结算详情。"},
    ])
    assert hero_content_hash(before) != hero_content_hash(after)


def test_build_hero_snapshot_and_diff() -> None:
    h1 = _hero(id=1, name="贾诩")
    h2 = _hero(id=2, name="马钧")
    h3 = _hero(id=3, name="东方朔")
    baseline = {int(k): v for k, v in build_hero_snapshot([h1, h2]).items()}

    current = {int(k): v for k, v in build_hero_snapshot([h1, h2, h3]).items()}
    diff = diff_heroes(current, baseline)
    assert [entry["id"] for entry in diff["added"]] == [3]
    assert diff["modified"] == []
    assert diff["removed"] == []

    modified = {int(k): v for k, v in build_hero_snapshot(
        [_hero(id=1, name="贾诩", position="输出"), h2, h3]
    ).items()}
    diff2 = diff_heroes(modified, baseline)
    assert [entry["id"] for entry in diff2["modified"]] == [1]

    removed = {int(k): v for k, v in build_hero_snapshot([h2]).items()}
    diff3 = diff_heroes(removed, baseline)
    assert [entry["id"] for entry in diff3["removed"]] == [1]


# ============================================================
# 公告管理器与快照
# ============================================================


def _hero_related_raw(url: str = "https://mjs.ztgame.com/news/008.html") -> dict:
    return {
        "id": 209,
        "title": "8月13日05：00停服更新预告",
        "content": "<p>x</p>",
        "url": url,
        "publishdate": "2026-08-12 18:27:50",
        "hero_related": True,
        "matched_heroes": [{"name": "贾诩", "change": "增强", "known": True}],
    }


def test_announcement_manager_merge_dedup_and_status(tmp_path) -> None:
    manager = AnnouncementManager(tmp_path / "announcements.json")
    raw = _hero_related_raw()
    new = manager.merge_new([raw])
    assert len(new) == 1
    assert new[0].status is AnnouncementStatus.PENDING
    assert manager.merge_new([raw]) == []

    other = {
        "id": 208,
        "title": "在线更新",
        "url": "https://mjs.ztgame.com/news/other.html",
        "publishdate": "2026-08-10",
        "hero_related": False,
    }
    manager.merge_new([other])
    statuses = {announcement.url: announcement.status for announcement in manager.list_all()}
    assert statuses[other["url"]] is AnnouncementStatus.APPLIED


def test_announcement_manager_merge_skips_invalid_records(tmp_path) -> None:
    """单条坏记录（外部爬虫产出）不得中断整批合并，也不得滞留半批数据。"""
    manager = AnnouncementManager(tmp_path / "announcements.json")
    bad = dict(_hero_related_raw())
    bad.pop("title")  # title 必填，缺失 → ValidationError

    good1 = _hero_related_raw()
    good2 = _hero_related_raw("https://mjs.ztgame.com/news/010.html")
    new = manager.merge_new([good1, bad, good2])

    assert [announcement.url for announcement in new] == [good1["url"], good2["url"]]
    assert [announcement.url for announcement in manager.list_all()] == [good1["url"], good2["url"]]
    assert any(issue.kind == "invalid_record" for issue in manager.load_issues)
    # 外部输入坏记录（from_disk=False）不得触发坏文件留底——磁盘文件完好，
    # 无意义快照会挤占 backups/ 轮转配额
    assert not (tmp_path / "backups").exists()
    # 落盘：两条好记录持久化，坏记录不写入
    manager.save()
    reloaded = AnnouncementManager(tmp_path / "announcements.json")
    reloaded.load()
    assert len(reloaded.list_all()) == 2
    assert not (tmp_path / "backups").exists()


def test_announcement_manager_merge_rolls_back_memory_when_save_fails(tmp_path, monkeypatch) -> None:
    """回归（数据域 VUL-B4-002）：合并写盘失败必须回滚内存。

    磁盘满/文件被占用时 UI 报"失败"而内存已变，下次任意保存会把
    未经确认的合并固化；回滚后重试仍然干净（幂等）。
    """
    manager = AnnouncementManager(tmp_path / "announcements.json")
    original_save = manager.save
    save_calls = {"count": 0}

    def flaky_save() -> None:
        save_calls["count"] += 1
        if save_calls["count"] == 1:
            raise OSError("磁盘已满")
        original_save()

    monkeypatch.setattr(manager, "save", flaky_save)

    with pytest.raises(OSError):
        manager.merge_new([_hero_related_raw()])

    assert manager.list_all() == []  # 内存已回滚，未固化半状态
    assert manager.get("https://mjs.ztgame.com/news/008.html") is None

    # 重试（磁盘恢复后）成功且不残留首次的影子记录
    merged = manager.merge_new([_hero_related_raw()])
    assert len(merged) == 1
    assert len(manager.list_all()) == 1


def test_announcement_manager_baseline_first_run(tmp_path) -> None:
    manager = AnnouncementManager(tmp_path / "announcements.json")
    new = manager.merge_new([_hero_related_raw()], baseline=True)
    assert new == []
    assert manager.list_all()[0].status is AnnouncementStatus.APPLIED


def test_announcement_manager_status_transitions(tmp_path) -> None:
    manager = AnnouncementManager(tmp_path / "announcements.json")
    manager.merge_new([_hero_related_raw()])
    assert manager.mark_ready_if_updated({"modified": [{"name": "贾诩", "id": 1}]}) is True
    assert manager.list_all()[0].status is AnnouncementStatus.READY

    manager.merge_new([_hero_related_raw("https://mjs.ztgame.com/news/009.html")])
    # 名称不匹配时保持 pending
    assert manager.mark_ready_if_updated({"modified": [{"name": "山涛", "id": 2}]}) is False
    pending = [a for a in manager.list_all() if a.status is AnnouncementStatus.PENDING]
    assert len(pending) == 1

    # 采集完成只推进 ready 公告；pending 公告保留，等待百科落地确认
    manager.mark_applied({"贾诩"})
    ready_announcement, pending_announcement = manager.list_all()
    assert ready_announcement.status is AnnouncementStatus.APPLIED
    assert pending_announcement.status is AnnouncementStatus.PENDING


def test_announcement_manager_mark_applied_keeps_pending(tmp_path) -> None:
    """pending 公告可能仍处百科滞后窗口（采集成功不代表落地），不得吞成终态。"""
    manager = AnnouncementManager(tmp_path / "announcements.json")
    manager.merge_new([_hero_related_raw()])
    manager.mark_applied({"贾诩"})
    assert manager.list_all()[0].status is AnnouncementStatus.PENDING


def test_announcement_manager_mark_applied_partial_consumption(tmp_path) -> None:
    """武将粒度消费：只记名单内武将，公告提及武将全部消费完才置 APPLIED。

    部分勾选更新后跳过武将所在公告保持 READY（萧思话场景回归），
    下次检查仍会作为候选提示。
    """
    manager = AnnouncementManager(tmp_path / "announcements.json")
    announcement = Announcement(
        id=213,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/partial.html",
        hero_related=True,
        matched_heroes=[
            HeroChange(name="贾诩", change="增强", known=True),
            HeroChange(name="萧思话", change="调整", known=True),
        ],
    )
    manager.merge_new([announcement.model_dump()])
    manager.mark_ready_if_updated(
        {"modified": [{"name": "贾诩", "id": 1}, {"name": "萧思话", "id": 2}]}
    )

    # 只更新贾诩：公告保持 READY，萧思话仍在提示范围
    manager.mark_applied({"贾诩"})
    stored = manager.list_all()[0]
    assert stored.status is AnnouncementStatus.READY
    assert stored.applied_heroes == ["贾诩"]

    # 名单与公告武将无交集：不消费
    manager.mark_applied({"马钧"})
    stored = manager.list_all()[0]
    assert stored.status is AnnouncementStatus.READY
    assert stored.applied_heroes == ["贾诩"]

    # 补上萧思话：全部消费完 → APPLIED
    manager.mark_applied({"萧思话"})
    stored = manager.list_all()[0]
    assert stored.status is AnnouncementStatus.APPLIED
    assert set(stored.applied_heroes) == {"贾诩", "萧思话"}


def test_announcement_manager_reload_keeps_applied_status(tmp_path) -> None:
    """重启后新实例须 load 磁盘公告：已 applied 状态保留，同 URL 不再当新公告。

    组合根（app_services）曾漏调用 load()，导致每次启动公告库为空、
    已处理公告被重新入库为 pending 并反复提示待更新。
    """
    path = tmp_path / "announcements.json"
    first = AnnouncementManager(path)
    first.merge_new([_hero_related_raw()])
    first.mark_ready_if_updated({"modified": [{"name": "贾诩", "id": 1}]})
    first.mark_applied({"贾诩"})

    restarted = AnnouncementManager(path)
    restarted.load()
    announcements = restarted.list_all()
    assert len(announcements) == 1
    assert announcements[0].status is AnnouncementStatus.APPLIED
    assert announcements[0].first_seen_at == first.list_all()[0].first_seen_at
    # 同 URL 重新检查不得重复入库或重置状态
    assert restarted.merge_new([_hero_related_raw()]) == []
    assert restarted.list_all()[0].status is AnnouncementStatus.APPLIED


def test_announcement_manager_mark_ready_when_new_heroes_landed(tmp_path) -> None:
    """公告的新增武将已全部出现在百科现状中时，即使 diff 为空也提升 ready。

    兜底基线被已采集的本地数据污染（diff 永远检测不到该武将）的卡死场景。
    """
    manager = AnnouncementManager(tmp_path / "announcements.json")
    announcement = Announcement(
        id=211,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        matched_heroes=[
            HeroChange(name="东方朔", change="新增", known=False),
            HeroChange(name="贾诩", change="增强", known=True),
        ],
    )
    manager.merge_new([announcement.model_dump()])
    empty_diff = {"added": [], "modified": [], "removed": []}

    # 新增武将（东方朔）尚未落地百科 → 保持 pending
    assert manager.mark_ready_if_updated(empty_diff, {"贾诩", "马钧"}) is False
    assert manager.list_all()[0].status is AnnouncementStatus.PENDING

    # 已落地百科现状 → 提升 ready
    assert manager.mark_ready_if_updated(empty_diff, {"东方朔", "贾诩"}) is True
    assert manager.list_all()[0].status is AnnouncementStatus.READY


def test_announcement_manager_mark_ready_closes_pending_without_matched(tmp_path) -> None:
    """有武将章节但没解析出任何武将的 pending 公告：无可等变更、无可消费对象，直接收口。

    赛季预告把战令/大将军武将写成带括号说明的行，曾因 matched 为空卡在
    pending：升不了 ready（无名字可匹配）、mark_applied 又只处理 ready，
    横幅在全部更新完成后仍常驻「检测到武将相关公告」。
    """
    manager = AnnouncementManager(tmp_path / "announcements.json")
    announcement = Announcement(
        id=278,
        title="第11赛季将于11月15日开启！",
        url="https://mjs.ztgame.com/news/season11.html",
        hero_related=True,
        matched_heroes=[],
    )
    manager.merge_new([announcement.model_dump()])
    assert manager.list_all()[0].status is AnnouncementStatus.PENDING

    assert manager.mark_ready_if_updated({"added": [], "modified": [], "removed": []}) is True
    assert manager.list_all()[0].status is AnnouncementStatus.APPLIED
    assert manager.pending_count() == 0


def test_announcement_manager_membership_promotion_ignores_adjust_only(tmp_path) -> None:
    """仅含调整类武将的公告不适用落地检测（“存在”不代表“已变更”）。"""
    manager = AnnouncementManager(tmp_path / "announcements.json")
    announcement = Announcement(
        id=212,
        title="武将调整公告",
        url="https://mjs.ztgame.com/news/adjust.html",
        hero_related=True,
        matched_heroes=[HeroChange(name="山涛", change="调整", known=True)],
    )
    manager.merge_new([announcement.model_dump()])
    empty_diff = {"added": [], "modified": [], "removed": []}
    assert manager.mark_ready_if_updated(empty_diff, {"山涛"}) is False
    assert manager.list_all()[0].status is AnnouncementStatus.PENDING


def test_baike_snapshot_roundtrip(tmp_path) -> None:
    snapshot_path = tmp_path / "snapshot.json"
    snapshot = BaikeSnapshot(checked_at="2026-08-13T10:00:00", heroes={"1": {"name": "贾诩", "hash": "abc"}})
    save_baike_snapshot(snapshot, snapshot_path)
    loaded = load_baike_snapshot(snapshot_path)
    assert loaded.heroes["1"].name == "贾诩"
    assert loaded.heroes["1"].hash == "abc"
    assert load_baike_snapshot(tmp_path / "missing.json").heroes == {}


def test_baike_snapshot_corrupted_preserves_backup(tmp_path) -> None:
    """回归（TD-A5-002）：快照损坏时按原字节留底——调用方把空快照当首次
    启用重建基线并覆盖写回，没有副本损坏前的官网基线不可逆丢失。"""
    snapshot_path = tmp_path / "snapshot.json"
    snapshot_path.write_text("{invalid", encoding="utf-8")

    loaded = load_baike_snapshot(snapshot_path)

    assert loaded.heroes == {}
    backups = sorted((tmp_path / "backups").glob("snapshot-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == "{invalid"


# ============================================================
# 公告服务
# ============================================================


def _run_check(service) -> object:
    """按真实两阶段契约执行一次检查：worker 计算（_do_check）+ GUI 收尾（_finalize_check）。"""
    result = service._do_check()
    service._finalize_check(result)
    return result


def test_service_do_check_flow(tmp_path, monkeypatch) -> None:
    service, manager = _make_service(tmp_path)
    announcements = [
        _raw_announcement(208, "https://mjs.ztgame.com/news/old.html", title="8月10日在线更新"),
    ]
    baike = [_hero(id=1, name="贾诩"), _hero(id=2, name="马钧")]
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: announcements)
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: baike)

    # 首次检查：全部为基线，不提醒，并用本地 heroes.json 初始化百科基线
    result = _run_check(service)
    assert result.error is None
    assert result.new_announcements == []
    assert result.hero_related == []
    assert result.pending_count == 0
    baseline = load_baike_snapshot(tmp_path / "baike_snapshot.json")
    assert set(baseline.heroes) == {"1", "2"}

    # 第二次检查：出现新武将相关公告，百科未变 → pending
    announcements.append(
        _raw_announcement(209, "https://mjs.ztgame.com/news/new.html", content=ANNOUNCEMENT_813)
    )
    result2 = _run_check(service)
    assert len(result2.new_announcements) == 1
    assert len(result2.hero_related) == 1
    assert result2.pending_count == 1
    assert result2.ready_count == 0

    # 百科更新（马钧技能变化）→ pending 变 ready
    baike[1] = _hero(id=2, name="马钧", position="输出")
    result3 = _run_check(service)
    assert result3.ready_count == 1
    assert [entry["id"] for entry in result3.diff["modified"]] == [2]

    # 采集完成（全勾选：公告 matched 的东方朔/贾诩/马钧全部消费）→ applied
    # 且快照按勾选前移，再次检查 diff 归零、不重复提醒
    service.mark_applied({"东方朔", "贾诩", "马钧"}, {1, 2})
    assert manager.pending_count() == 0
    assert manager.ready_count() == 0
    result4 = _run_check(service)
    assert result4.ready_count == 0
    assert result4.diff["modified"] == []


def test_service_do_check_promotes_pending_when_heroes_landed(tmp_path, monkeypatch) -> None:
    """基线被本地已采集数据污染（含公告新增武将）时，落地检测仍能解卡提升。"""
    service, manager = _make_service(tmp_path)
    service._heroes._items[3] = Hero.model_validate(_hero(id=3, name="东方朔"))
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        matched_heroes=[HeroChange(name="东方朔", change="新增", known=False)],
    )
    manager.merge_new([announcement.model_dump()])
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [])
    monkeypatch.setattr(
        service_module,
        "fetch_baike_heroes",
        lambda: [_hero(id=1, name="贾诩"), _hero(id=2, name="马钧"), _hero(id=3, name="东方朔")],
    )

    # 首查：基线用含东方朔的本地数据初始化 → diff 恒空；落地检测提升 pending → ready
    result = _run_check(service)
    assert result.diff == {"added": [], "modified": [], "removed": []}
    assert manager.ready_count() == 1
    assert manager.pending_count() == 0


def test_service_do_check_announcement_failure(tmp_path, monkeypatch) -> None:
    service, _manager = _make_service(tmp_path)

    def _raise(**_kwargs):
        raise RuntimeError("网络失败")

    monkeypatch.setattr(service_module, "fetch_latest_announcements", _raise)
    result = _run_check(service)
    assert result.error is not None
    assert result.new_announcements == []
    assert result.diff == {"added": [], "modified": [], "removed": []}


def test_service_do_check_feeds_known_keys(tmp_path, monkeypatch) -> None:
    """服务层把已入库公告的去重键作为翻页停止游标传入。"""
    service, manager = _make_service(tmp_path)
    captured: dict = {}

    def fake_fetch(**kwargs):
        captured.clear()
        captured.update(kwargs)
        return []

    monkeypatch.setattr(service_module, "fetch_latest_announcements", fake_fetch)
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: None)

    # 首次运行：无已入库公告 → 空集合（翻满上限补历史）
    _run_check(service)
    assert captured["known_keys"] == set()

    # 入库一条后再查：键集合包含该公告的 stable_key
    manager.merge_new([_raw_announcement(1, "https://mjs.ztgame.com/news/x.html")])
    _run_check(service)
    assert captured["known_keys"] == {"https://mjs.ztgame.com/news/x.html"}


def test_service_do_check_baike_failure_keeps_snapshot(tmp_path, monkeypatch) -> None:
    service, _manager = _make_service(tmp_path)
    snapshot_path = tmp_path / "baike_snapshot.json"
    save_baike_snapshot(
        BaikeSnapshot(checked_at="x", heroes={"1": {"name": "贾诩", "hash": "old"}}),
        snapshot_path,
    )
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [])
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: None)
    result = _run_check(service)
    assert result.error is None
    assert result.baike_ok is False
    assert result.diff == {"added": [], "modified": [], "removed": []}
    assert load_baike_snapshot(snapshot_path).heroes["1"].hash == "old"


def test_service_do_check_skips_baseline_when_local_unavailable(tmp_path, monkeypatch) -> None:
    """本地 heroes 文件存在但列表为空时，不得用官网当前建基线（否则 diff 恒空）。"""
    heroes_file = tmp_path / "empty_heroes.json"
    heroes_file.write_text("[]", encoding="utf-8")
    heroes = HeroManager(heroes_file)  # 文件存在但列表为空 → items 空
    service = AnnouncementService(
        AnnouncementManager(tmp_path / "announcements.json"),
        heroes,
        snapshot_path=tmp_path / "baike_snapshot.json",
    )
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [])
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: [_hero(id=1, name="贾诩")])
    result = _run_check(service)
    assert result.error is None
    assert not (tmp_path / "baike_snapshot.json").exists()
    assert result.diff == {"added": [], "modified": [], "removed": []}


def test_service_do_check_uses_baike_baseline_when_no_local_file(tmp_path, monkeypatch) -> None:
    """本地 heroes 文件不存在（全新安装）时，以当前百科为基线。"""
    heroes = HeroManager(tmp_path / "missing_heroes.json")
    service = AnnouncementService(
        AnnouncementManager(tmp_path / "announcements.json"),
        heroes,
        snapshot_path=tmp_path / "baike_snapshot.json",
    )
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [])
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: [_hero(id=1, name="贾诩")])
    result = _run_check(service)
    assert result.error is None
    snapshot = load_baike_snapshot(tmp_path / "baike_snapshot.json")
    assert "1" in snapshot.heroes


def test_update_no_candidates_shows_toast(monkeypatch) -> None:
    """无候选时点击更新给出明确 toast，而不是静默无反应。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module,
        "show_toast",
        lambda parent, message, **kwargs: toasts.append(message),
    )

    class _Heroes:
        def list_heroes(self):
            return []

    fake = SimpleNamespace(
        _fetch_service=SimpleNamespace(is_busy=False),
        _service=SimpleNamespace(
            collect_base_candidates=lambda local, announcements, diff: [],
        ),
        _manager=SimpleNamespace(list_announcements=lambda: []),
        _last_diff={"added": [], "modified": [], "removed": []},
        _data=SimpleNamespace(heroes=_Heroes()),
        _window=None,
        _heroes_provider=lambda: [],
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
    )
    AnnouncementUpdateCoordinator.update_hero_data_from_announcements(fake)
    assert toasts
    assert "没有需要更新" in toasts[0]


def test_service_check_now_busy_guard(tmp_path) -> None:
    service, _manager = _make_service(tmp_path)
    calls = []
    service.check_started.connect(lambda: calls.append(1))

    class _AliveThread:
        def is_alive(self) -> bool:
            return True

    service._thread = _AliveThread()
    assert service.check_now() is False
    assert calls == []


def test_service_check_now_cooldown(tmp_path, monkeypatch) -> None:
    service, _manager = _make_service(tmp_path)
    calls = []
    service.check_started.connect(lambda: calls.append(1))

    class _FakeThread:
        def __init__(self, target, args=(), daemon=True):
            self.target = target
            self.args = args
            self.started = False

        def is_alive(self) -> bool:
            return False

        def start(self) -> None:
            self.started = True

    monkeypatch.setattr(service_module.threading, "Thread", _FakeThread)

    # 冷却期内：拒绝且不发信号
    service._gate.try_acquire()
    assert service.cooldown_remaining > 0
    assert service.check_now() is False
    assert calls == []

    # 冷却结束后：允许启动
    service._gate.backdate(service_module.CHECK_COOLDOWN_SECONDS + 1)
    assert service.cooldown_remaining == 0
    assert service.check_now() is True
    assert calls == [1]


def test_service_run_prepare_official_ok(tmp_path, monkeypatch) -> None:
    """_run_prepare 正常路径：官网数据可用时 payload 携带候选与 official_ok=True。"""
    service, _manager = _make_service(tmp_path)
    payloads = []
    service.update_candidates_prepared.connect(payloads.append)
    monkeypatch.setattr(
        service_module, "fetch_baike_heroes", lambda: [_hero(id=99, name="东方朔")]
    )
    diff = {"added": [{"name": "东方朔", "id": 99}], "modified": [], "removed": []}
    service._run_prepare([{"id": 1, "name": "贾诩"}], [], diff)
    assert len(payloads) == 1
    payload = payloads[0]
    assert payload["official_ok"] is True
    assert "error" not in payload
    assert [candidate["name"] for candidate in payload["candidates"]] == ["东方朔"]
    # 官网数据可用时，候选携带官网内容哈希（忽略名单写入时同源）
    assert payload["candidates"][0]["content_hash"]


def test_service_run_prepare_official_unavailable(tmp_path, monkeypatch) -> None:
    """官网获取失败（返回 None）不中断：候选仍产出、official_ok=False。"""
    service, _manager = _make_service(tmp_path)
    payloads = []
    service.update_candidates_prepared.connect(payloads.append)
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: None)
    diff = {"added": [{"name": "东方朔", "id": 99}], "modified": [], "removed": []}
    service._run_prepare([{"id": 1, "name": "贾诩"}], [], diff)
    payload = payloads[0]
    assert payload["official_ok"] is False
    assert "error" not in payload
    assert [candidate["name"] for candidate in payload["candidates"]] == ["东方朔"]


def test_service_run_prepare_exception_produces_error_payload(tmp_path, monkeypatch) -> None:
    """_run_prepare 异常兜底：产出空候选 + error 文案，信号仍发射（UI 进度条可收尾）。"""
    service, _manager = _make_service(tmp_path)
    payloads = []
    service.update_candidates_prepared.connect(payloads.append)

    def _raise():
        raise RuntimeError("官网崩了")

    monkeypatch.setattr(service_module, "fetch_baike_heroes", _raise)
    service._run_prepare([{"id": 1, "name": "贾诩"}], [], {"added": [], "modified": [], "removed": []})
    assert len(payloads) == 1
    assert payloads[0]["candidates"] == []
    assert payloads[0]["official_ok"] is False
    assert payloads[0]["error"]


def test_service_finalize_check_updates_snapshot_and_saves(tmp_path, monkeypatch) -> None:
    """_finalize_check 收尾契约：写 _last_snapshot、落盘 pending_saves、再广播结果。"""
    service, _manager = _make_service(tmp_path)
    saved = []
    monkeypatch.setattr(service_module, "save_baike_snapshot", lambda s, p: saved.append(s))
    finished = []
    service.check_finished.connect(finished.append)

    snapshot = BaikeSnapshot(heroes={"1": {"name": "贾诩", "hash": "h1"}})
    pending = BaikeSnapshot(heroes={"2": {"name": "马钧", "hash": "h2"}})
    result = service_module.AnnouncementCheckResult(snapshot=snapshot, pending_saves=[pending])
    service._finalize_check(result)

    assert service._last_snapshot is snapshot
    assert saved == [pending]
    assert finished == [result]


def test_service_finalize_check_save_failure_still_emits(tmp_path, monkeypatch) -> None:
    """落盘 OSError 只记录不中断：_last_snapshot 仍更新、check_finished 仍发射。"""
    service, _manager = _make_service(tmp_path)

    def _boom(snapshot, path):
        raise OSError("disk full")

    monkeypatch.setattr(service_module, "save_baike_snapshot", _boom)
    finished = []
    service.check_finished.connect(finished.append)

    snapshot = BaikeSnapshot(heroes={"1": {"name": "贾诩", "hash": "h1"}})
    result = service_module.AnnouncementCheckResult(
        snapshot=snapshot, pending_saves=[BaikeSnapshot()]
    )
    service._finalize_check(result)

    assert service._last_snapshot is snapshot
    assert finished == [result]


def test_service_mark_applied_partial_merges_baseline_by_hero(tmp_path) -> None:
    """武将粒度基线前移：只更新已消费武将的快照哈希，跳过武将的旧基线保留。

    跳过武将下次检查 diff 仍会报（基线未前移）。
    """
    service, manager = _make_service(tmp_path)
    save_baike_snapshot(
        BaikeSnapshot(
            heroes={
                "1": BaikeHeroEntry(name="贾诩", hash="old-jia"),
                "2": BaikeHeroEntry(name="萧思话", hash="old-xiao"),
            }
        ),
        tmp_path / "baike_snapshot.json",
    )
    service._last_snapshot = BaikeSnapshot(
        heroes={
            "1": BaikeHeroEntry(name="贾诩", hash="new-jia"),
            "2": BaikeHeroEntry(name="萧思话", hash="new-xiao"),
        }
    )
    announcement = Announcement(
        id=213,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/partial.html",
        hero_related=True,
        matched_heroes=[
            HeroChange(name="贾诩", change="增强", known=True),
            HeroChange(name="萧思话", change="调整", known=True),
        ],
    )
    manager.merge_new([announcement.model_dump()])
    manager.mark_ready_if_updated(
        {"modified": [{"name": "贾诩", "id": 1}, {"name": "萧思话", "id": 2}]}
    )

    # 只更新贾诩（id 1）：基线仅贾诩哈希前移
    service.mark_applied({"贾诩"}, {1})
    stored = load_baike_snapshot(tmp_path / "baike_snapshot.json")
    assert stored.heroes["1"].hash == "new-jia"
    assert stored.heroes["2"].hash == "old-xiao"
    assert manager.list_all()[0].status is AnnouncementStatus.READY


def test_service_prepare_update_candidates_cooldown(tmp_path, monkeypatch) -> None:
    """prepare 自身冷却期内被拦截：返回 False 且不启动线程（TD-A6-001 回归）。"""
    service, _manager = _make_service(tmp_path)
    started = []

    class _FakeThread:
        def __init__(self, target, args=(), daemon=True, name=None):
            pass

        def is_alive(self) -> bool:
            return False

        def start(self) -> None:
            started.append(1)

    monkeypatch.setattr(service_module.threading, "Thread", _FakeThread)
    service._prepare_gate.try_acquire()
    diff = {"added": [], "modified": [], "removed": []}
    assert service.prepare_update_candidates([], [], diff) is False
    assert started == []


def test_service_prepare_first_run_not_blocked_by_check_cooldown(tmp_path, monkeypatch) -> None:
    """公告检查刚占用冷却窗口：首次获取武将变更仍可立即启动（独立窗口）。"""
    service, _manager = _make_service(tmp_path)
    started = []

    class _FakeThread:
        def __init__(self, target, args=(), daemon=True, name=None):
            pass

        def is_alive(self) -> bool:
            return False

        def start(self) -> None:
            started.append(1)

    monkeypatch.setattr(service_module.threading, "Thread", _FakeThread)
    service._gate.try_acquire()  # 模拟公告检查刚启动，处于 60 秒冷却窗口内
    assert service.cooldown_remaining > 0
    diff = {"added": [], "modified": [], "removed": []}
    assert service.prepare_update_candidates([], [], diff) is True
    assert started == [1]


def test_service_prepare_update_candidates_records_cooldown(tmp_path, monkeypatch) -> None:
    """prepare 成功启动记录自身冷却起点：窗口内重复获取被拦，公告检查不受牵连。"""
    service, _manager = _make_service(tmp_path)

    class _FakeThread:
        def __init__(self, target, args=(), daemon=True, name=None):
            pass

        def is_alive(self) -> bool:
            return False

        def start(self) -> None:
            pass

    monkeypatch.setattr(service_module.threading, "Thread", _FakeThread)
    assert service._prepare_gate.last_started_at is None
    diff = {"added": [], "modified": [], "removed": []}
    assert service.prepare_update_candidates([], [], diff) is True
    assert service._prepare_gate.last_started_at is not None
    assert service.prepare_cooldown_remaining > 0
    # 获取窗口内重复点击被拦；公告检查是独立窗口，不被 prepare 占用牵连
    assert service.prepare_update_candidates([], [], diff) is False
    assert service.cooldown_remaining == 0
    assert service.check_now() is True


def test_update_cooldown_shows_dialog(monkeypatch) -> None:
    """获取武将变更冷却期内点「更新武将数据」给出剩余秒数提示；公告检查冷却不拦更新入口。"""
    from PySide6.QtWidgets import QMessageBox
    from src.ui.app import announcement_update_coordinator as coordinator_module

    messages = []
    monkeypatch.setattr(
        QMessageBox, "information", lambda parent, title, text: messages.append((title, text))
    )
    fake = SimpleNamespace(
        _fetch_service=SimpleNamespace(is_busy=False),
        _service=SimpleNamespace(
            collect_base_candidates=lambda local, announcements, diff: [
                {"name": "东方朔", "change": "新增"}
            ],
            cooldown_remaining=0,
            prepare_cooldown_remaining=30,
        ),
        _manager=SimpleNamespace(list_announcements=lambda: []),
        _last_diff={"added": [], "modified": [], "removed": []},
        _heroes_provider=lambda: [],
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
    )
    coordinator_module.AnnouncementUpdateCoordinator.update_hero_data_from_announcements(fake)
    assert len(messages) == 1
    assert messages[0][0] == "更新武将数据"
    assert "秒后再试" in messages[0][1]


def test_service_mark_applied_skipped_when_busy(tmp_path, monkeypatch) -> None:
    """检查/候选准备在途时 mark_applied 被跳过：不推进状态、不写快照（VUL-B3-001 回归）。"""
    service, manager = _make_service(tmp_path)
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[HeroChange(name="山涛", change="调整", known=True)],
    )
    manager.merge_new([announcement.model_dump()])
    service._last_snapshot = BaikeSnapshot(heroes={"1": {"name": "贾诩", "hash": "h1"}})
    saved = []
    monkeypatch.setattr(service_module, "save_baike_snapshot", lambda snapshot, path: saved.append(snapshot))

    class _AliveThread:
        def is_alive(self) -> bool:
            return True

    service._thread = _AliveThread()
    service.mark_applied({"山涛"}, {1})
    assert manager.ready_count() == 1  # 状态未推进
    assert saved == []  # 快照未写


def test_announcement_dialog_check_routes_through_coordinator(tmp_path, monkeypatch, qapp) -> None:
    """对话框「检查更新」经协调器入口：冷却/忙碌有提示，不再静默（TD-A4-002 回归）。"""
    from PySide6.QtCore import QObject, Signal
    from src.ui.app.progress_reporter import ProgressReporter

    class _FakeFetchService(QObject):
        fetch_completed = Signal(bool)
        is_busy = False

    service, manager = _make_service(tmp_path)
    reporter = ProgressReporter()
    coordinator = AnnouncementUpdateCoordinator(service, manager, _FakeFetchService(), reporter)
    called = []
    monkeypatch.setattr(
        AnnouncementUpdateCoordinator, "check_announcements", lambda self: called.append(1)
    )
    coordinator.open_announcement_dialog()
    coordinator._dialog.check_requested.emit()
    assert called == [1]


def test_main_window_check_announcements_shows_dialogs(monkeypatch) -> None:
    from PySide6.QtWidgets import QMessageBox

    messages = []
    monkeypatch.setattr(
        QMessageBox,
        "information",
        lambda parent, title, text: messages.append((title, text)),
    )

    class _CooldownService:
        is_busy = False
        cooldown_remaining = 30

        def check_now(self):
            raise AssertionError("冷却期不应启动检查")

    AnnouncementUpdateCoordinator.check_announcements(SimpleNamespace(_window=None, _service=_CooldownService()))
    assert len(messages) == 1
    assert messages[0][0] == "公告检查"
    assert "秒后再试" in messages[0][1]

    class _BusyService:
        is_busy = True
        cooldown_remaining = 0

        def check_now(self):
            raise AssertionError("忙碌时不应启动检查")

    messages.clear()
    AnnouncementUpdateCoordinator.check_announcements(SimpleNamespace(_window=None, _service=_BusyService()))
    assert len(messages) == 1
    assert "正在进行" in messages[0][1]

    class _ReadyService:
        is_busy = False
        cooldown_remaining = 0

        def __init__(self):
            self.started = False

        def check_now(self):
            self.started = True
            return True

    messages.clear()
    ready = _ReadyService()
    AnnouncementUpdateCoordinator.check_announcements(SimpleNamespace(_window=None, _service=ready))
    assert messages == []
    assert ready.started is True


def test_on_announcement_check_finished_hero_related_toast(monkeypatch) -> None:
    """回归：matched_heroes 是 HeroChange 模型对象，不能用下标访问。"""
    from src.business.announcement.announcement_service import AnnouncementCheckResult
    from src.data.announcement_manager import Announcement, HeroChange
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module,
        "show_toast",
        lambda parent, message, **kwargs: toasts.append(message),
    )

    announcement = Announcement(
        id=211,
        title="新公告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        matched_heroes=[
            HeroChange(name="贾诩", change="增强", known=True),
            HeroChange(name="东方朔", change="新增", known=False),
        ],
    )
    result = AnnouncementCheckResult(
        new_announcements=[announcement],
        hero_related=[announcement],
        pending_count=1,
        ready_count=0,
        diff={"added": [], "modified": [], "removed": []},
        baike_ok=True,
    )
    fake = SimpleNamespace(
        _last_diff={"added": [], "modified": [], "removed": []},
        _window=None,
        _heroes_provider=lambda: [],
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
    )
    fake._refresh_banner = lambda: None
    fake._refresh_dialog = lambda: None

    AnnouncementUpdateCoordinator._on_check_finished(fake, result)
    assert toasts
    assert "贾诩" in toasts[0]
    assert "东方朔" in toasts[0]


def test_update_phase_token_ignores_foreign_fetch_completion(monkeypatch) -> None:
    """令牌未置位时，无关采集的完成事件不得消费公告更新阶段（H5 回归）。

    成功收尾按子进程回报的实际落盘武将消费：mark_applied 收到落盘的勾选武将，
    diff 只清已消费条目、剩余武将保留。
    """
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    # P0-2 尾串读真实数据盘（stale_summary），patch 隔离避免断言随数据状态漂移
    monkeypatch.setattr(coordinator_module, "_corpus_stale_suffix", lambda: "")
    applied = []
    window = SimpleNamespace(
        _window=None,
        _heroes_provider=lambda: [],
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=[("specific", [161])],
        _pending_consume=[{"name": "贾诩", "hero_id": 161}],
        _phase_gate=BusyGate(),
        _fetch_service=SimpleNamespace(written_hero_ids={161}, unwritten_hero_ids=set()),
        _service=SimpleNamespace(mark_applied=lambda *args: applied.append(args)),
        _last_diff={
            "added": [{"name": "贾诩", "id": 161}, {"name": "马钧", "id": 184}],
            "modified": [],
            "removed": [],
        },
        _refresh_banner=lambda: None,
        _refresh_dialog=lambda: None,
    )

    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert window._pending_phases == [("specific", [161])]
    assert applied == []
    assert toasts == ["武将数据已采集完成，请重新加载数据。"]

    window._phase_gate.acquire()
    # 非绑定调用下把真实 diff 过滤接回假对象，断言才覆盖真实现
    window._filter_consumed_diff = AnnouncementUpdateCoordinator._filter_consumed_diff
    window._split_written = AnnouncementUpdateCoordinator._split_written
    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert window._pending_phases is None
    assert applied == [({"贾诩"}, {161})]
    assert window._last_diff == {
        "added": [{"name": "马钧", "id": 184}],
        "modified": [],
        "removed": [],
    }


def _phase_window(monkeypatch, written: set[int] | None, consume: list[dict], diff: dict):
    """阶段令牌在位的假协调器：记录 mark_applied 实参、toast 与状态栏消息。

    written 为子进程回报的落盘武将 id（None = 未回报）；语料尾串替换为固定标记。
    """
    from src.ui.app import announcement_update_coordinator as coordinator_module

    applied: list = []
    toasts: list[str] = []
    messages: list[str] = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    monkeypatch.setattr(coordinator_module, "_corpus_stale_suffix", lambda: "\n【语料尾串】")
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=messages.append, hide_progress=lambda: None),
        _pending_phases=[("specific", sorted(c["hero_id"] for c in consume))],
        _pending_consume=consume,
        _phase_gate=BusyGate(),
        _fetch_service=SimpleNamespace(written_hero_ids=written),
        _service=SimpleNamespace(mark_applied=lambda *args: applied.append(args)),
        _last_diff=diff,
        _refresh_banner=lambda: None,
        _refresh_dialog=lambda: None,
        # 非绑定调用下把真实的落盘切分与 diff 过滤接回假对象，断言才覆盖真实现
        _split_written=AnnouncementUpdateCoordinator._split_written,
        _filter_consumed_diff=AnnouncementUpdateCoordinator._filter_consumed_diff,
    )
    window._phase_gate.acquire()
    return window, applied, toasts, messages


def test_update_phase_consumes_only_written_heroes(monkeypatch) -> None:
    """按实际落盘消费：子进程回报未写入的武将不 mark_applied、diff 保留、toast 点名。

    回归：此前按勾选集消费——指定采集对校验未通过/官网未找到的武将只跳过不报错，
    这些武将的公告与差异被静默吞掉。
    """
    consume = [
        {"name": "贾诩", "hero_id": 1}, {"name": "萧思话", "hero_id": 2},
        {"name": "东方朔", "hero_id": 188},
    ]
    diff = {
        "added": [{"name": "萧思话", "id": 2}, {"name": "东方朔", "id": 188}],
        "modified": [],
        "removed": [],
    }
    window, applied, toasts, messages = _phase_window(monkeypatch, {1, 188}, consume, diff)

    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert applied == [({"贾诩", "东方朔"}, {1, 188})]
    assert window._last_diff == {"added": [{"name": "萧思话", "id": 2}], "modified": [], "removed": []}
    assert messages == ["萧思话 未能更新；它们和未勾选的武将下次检查仍会提示。"]
    # 阶段路径的 toast 同样带语料尾串
    assert toasts[-1].endswith("萧思话 未能更新；它们和未勾选的武将下次检查仍会提示。\n【语料尾串】")


def test_update_phase_without_written_report_consumes_nothing(monkeypatch) -> None:
    """子进程未回报落盘情况：一个也无法确认，全部不消费并明示（宁可多提示不丢提示）。"""
    consume = [{"name": "贾诩", "hero_id": 1}, {"name": "萧思话", "hero_id": 2}]
    diff = {"added": [{"name": "萧思话", "id": 2}], "modified": [{"name": "贾诩", "id": 1}], "removed": []}
    window, applied, toasts, _messages = _phase_window(monkeypatch, None, consume, diff)

    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert applied == []
    assert window._last_diff is diff
    assert any("无法确认哪些武将已更新" in message for message in toasts)


def test_manual_specific_fetch_toast_names_unwritten_heroes(monkeypatch) -> None:
    """手动指定获取：子进程未写入的所选武将按编号点名（此路径主程序只有编号）。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    monkeypatch.setattr(coordinator_module, "_corpus_stale_suffix", lambda: "")
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=None,
        _fetch_service=SimpleNamespace(unwritten_hero_ids={5, 2}),
    )

    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert toasts == ["武将数据已采集完成，请重新加载数据。其中 2 个所选武将未能更新（ID 2、5），详见日志。"]


def test_filter_consumed_diff_falls_back_to_name_and_keeps_removed() -> None:
    """消费剔除规则：id 优先、无 id（或 id 不中）按名兜底；removed 原样保留。

    名兜底与忽略名单过滤（baike_ignore_store._entry_for）同口径——兜底静默
    失效会让已消费差异下次检查重现（用户侧表现为重复提示）。
    """
    diff = {
        "added": [
            {"name": "贾诩"},                # 无 id → 按名兜底剔除
            {"name": "山涛", "id": 999},     # id 不中、名中 → 名兜底剔除
            {"name": "新武将甲", "id": 200},  # 名不在消费集 → id 优先剔除
            {"name": "马钧", "id": 184},     # 双不中 → 保留
        ],
        "modified": [{"name": "王元姬"}],    # modified 组同规则 → 剔除
        "removed": [{"name": "羊祜", "id": 5}],  # 不在更新流程内 → 保留
    }

    kept = AnnouncementUpdateCoordinator._filter_consumed_diff(
        diff, {"贾诩", "山涛", "王元姬"}, {200})

    assert kept == {
        "added": [{"name": "马钧", "id": 184}],
        "modified": [],
        "removed": [{"name": "羊祜", "id": 5}],
    }


@pytest.mark.parametrize("has_ignorable", [True, False])
def test_hero_update_all_unchecked_defers_batch_and_guides_ignore_only_when_reachable(
    monkeypatch, has_ignorable,
) -> None:
    """全不勾 + 确定：零消费（公告/基线/diff 原样，下次检查仍提示）。

    toast 陈述事实：候选的出现恰因百科已更新（没更新的是本地），不得说成「百科
    尚未同步」；忽略指引只在其可达时给出——候选有 content_hash 才能忽略，官网
    查无此武将时忽略入口对每条都是禁用的（与降级模式同类，6a9a35d 只修了降级）。
    """
    from PySide6.QtWidgets import QDialog
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    applied = []
    candidate = {"name": "贾诩", "hero_id": 1}
    if has_ignorable:
        candidate["content_hash"] = "hash-jiaxu"

    class _AllUncheckedDialog:
        selected_ids = []
        selected_candidates = []

        def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _AllUncheckedDialog)
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _service=SimpleNamespace(mark_applied=lambda *args: applied.append(args)),
        _last_diff={"added": [1], "modified": [], "removed": []},
    )

    AnnouncementUpdateCoordinator._on_hero_update_prepared(window, {"candidates": [candidate]})

    assert applied == []  # 零消费：公告/已处理名单/比对基准均未动
    assert window._last_diff == {"added": [1], "modified": [], "removed": []}
    assert len(toasts) == 1
    assert "百科尚未同步" not in toasts[0]
    assert "本次未更新任何武将" in toasts[0] and "下次检查仍会提示" in toasts[0]
    assert ("忽略此条差异" in toasts[0]) is has_ignorable


def test_hero_update_all_unchecked_degraded_toast_omits_ignore_guidance(monkeypatch) -> None:
    """降级模式（official_ok=False）全不勾：同样零消费，但 toast 不指引忽略
    ——降级候选无 content_hash，忽略入口已禁，指引不可达。"""
    from PySide6.QtWidgets import QDialog
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    applied = []

    class _AllUncheckedDialog:
        selected_ids = []
        selected_candidates = []

        def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
            pass

        def exec(self):
            return QDialog.DialogCode.Accepted

    monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _AllUncheckedDialog)
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _service=SimpleNamespace(mark_applied=lambda *args: applied.append(args)),
        _last_diff={"added": [1], "modified": [], "removed": []},
    )

    AnnouncementUpdateCoordinator._on_hero_update_prepared(
        window,
        {"candidates": [{"name": "贾诩", "hero_id": 1}], "official_ok": False},
    )

    assert applied == []  # 零消费：公告/已处理名单/比对基准均未动
    assert window._last_diff == {"added": [1], "modified": [], "removed": []}
    assert any(
        "官网数据获取失败" in message and "下次检查仍会提示" in message
        for message in toasts
    )
    assert all("忽略此条差异" not in message for message in toasts)


def test_hero_update_fetch_failure_consumes_nothing(monkeypatch) -> None:
    """整批采集失败：零消费、无消费后刷新（横幅保留可重试），仅弹失败警告。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    warnings = []
    monkeypatch.setattr(
        coordinator_module, "QMessageBox",
        SimpleNamespace(warning=lambda *args, **kwargs: warnings.append(args)),
    )
    applied = []
    refreshed = []
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=[("specific", [161])],
        _pending_consume=[{"name": "贾诩", "hero_id": 161}],
        _phase_gate=BusyGate(),
        _service=SimpleNamespace(mark_applied=lambda *args: applied.append(args)),
        _last_diff={
            "added": [{"name": "贾诩", "id": 161}, {"name": "马钧", "id": 184}],
            "modified": [],
            "removed": [],
        },
        _refresh_banner=lambda: refreshed.append("banner"),
        _refresh_dialog=lambda: refreshed.append("dialog"),
    )

    window._phase_gate.acquire()
    AnnouncementUpdateCoordinator._on_fetch_completed(window, False)

    assert applied == []  # 零消费：勾选武将下次检查照常提示
    assert window._pending_phases is None  # 更新队列作废，重试需重新确认
    assert window._last_diff == {
        "added": [{"name": "贾诩", "id": 161}, {"name": "马钧", "id": 184}],
        "modified": [],
        "removed": [],
    }
    assert refreshed == []  # 无消费后刷新，横幅保持原状可重试
    assert [call[1:] for call in warnings] == [("采集失败", "武将数据更新失败")]


def test_hero_update_prepared_official_unavailable_notifies_and_degrades(monkeypatch) -> None:
    """官网拉取失败（official_ok=False）：弹框透传降级标记并先说明原因。"""
    from PySide6.QtWidgets import QDialog
    from src.ui.app import announcement_update_coordinator as coordinator_module

    messages = []
    constructed = []

    class _Dialog:
        def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
            constructed.append({"official_ok": official_ok, "count": len(candidates)})

        def exec(self):
            return QDialog.DialogCode.Rejected

    monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _Dialog)
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(
            show_message=lambda text: messages.append(text), hide_progress=lambda: None
        ),
        _service=object(),
    )

    AnnouncementUpdateCoordinator._on_hero_update_prepared(
        window,
        {"candidates": [{"name": "贾诩", "hero_id": 1}], "official_ok": False},
    )

    assert constructed == [{"official_ok": False, "count": 1}]
    assert any("官网数据获取失败" in message for message in messages)


def test_announcement_names_excludes_consumed_heroes() -> None:
    """横幅武将标签过滤已消费武将：部分更新后只提示剩余待更新武将。"""
    announcement = Announcement(
        id=215,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/filter.html",
        hero_related=True,
        matched_heroes=[
            HeroChange(name="贾诩", change="增强", known=True),
            HeroChange(name="萧思话", change="调整", known=True),
        ],
        applied_heroes=["贾诩"],
    )
    names = AnnouncementUpdateCoordinator._announcement_names([announcement])
    assert names == ["萧思话（调整）"]


def test_update_phase_aborts_when_fetch_service_busy(monkeypatch) -> None:
    """发起前 is_busy 检查拦下时整条更新流作废且不 mark_applied（H5 回归）。"""
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
    )
    started = []

    class _BusyFetchService:
        is_busy = True

        def fetch_specific(self, hero_ids):
            started.append(("specific", hero_ids))
            return True

        def fetch_incremental(self):
            started.append(("incremental", None))
            return True

    window = SimpleNamespace(
        _window=None,
        _heroes_provider=lambda: [],
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=[("specific", [3]), ("incremental", None)],
        _phase_gate=BusyGate(),
        _fetch_service=_BusyFetchService(),
    )
    # 非绑定调用下把真实中止逻辑接回假对象，断言才覆盖真实现
    window._abort_pending_phases = lambda: AnnouncementUpdateCoordinator._abort_pending_phases(window)

    AnnouncementUpdateCoordinator._start_next_phase(window)

    assert window._pending_phases is None
    assert window._phase_gate.is_busy is False
    assert started == []
    assert warnings


def test_update_phase_aborts_when_dispatch_reports_busy(monkeypatch) -> None:
    """发起瞬间被占用（返回 False）时同样作废整条更新流（H5 回归）。"""
    from PySide6.QtWidgets import QMessageBox

    warnings = []
    monkeypatch.setattr(
        QMessageBox, "warning", lambda parent, title, text: warnings.append(text)
    )

    class _RacyFetchService:
        is_busy = False

        def fetch_specific(self, hero_ids):
            return False  # 发起瞬间已被占用

    window = SimpleNamespace(
        _window=None,
        _heroes_provider=lambda: [],
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=[("specific", [3])],
        _phase_gate=BusyGate(),
        _fetch_service=_RacyFetchService(),
    )
    window._abort_pending_phases = lambda: AnnouncementUpdateCoordinator._abort_pending_phases(window)
    window._dispatch_phase = lambda: AnnouncementUpdateCoordinator._dispatch_phase(window)

    AnnouncementUpdateCoordinator._start_next_phase(window)

    assert window._pending_phases is None
    assert window._phase_gate.is_busy is False
    assert warnings


def _small_corpus(tmp_path):
    """tmp 一致小数据三件套（批次6 J3 改造）：heroes 含贾诩/马钧固定 id，
    相性/攻略只引用这些 id——三管理器绑定后 load_all 走真实校验链且 0 失效
    关联，构造 MainWindow 不触发缺失引用模态弹窗，与真实 data/ 解耦。"""
    import json

    def write(path, payload):
        path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")

    heroes = tmp_path / "heroes.json"
    synergies = tmp_path / "synergies.json"
    guides = tmp_path / "guides.json"
    write(heroes, [
        Hero(id=101, name="贾诩").model_dump(mode="json"),
        Hero(id=102, name="马钧").model_dump(mode="json"),
    ])
    write(synergies, [
        {"hero_a_id": 101, "hero_b_id": 102, "score": 6},
    ])
    write(guides, [
        {"hero_id": 101, "weak_against_type": ["控制型"], "synergizes_with": [102]},
    ])
    return heroes, synergies, guides


def test_main_window_announcement_integration(tmp_path, monkeypatch, qapp) -> None:
    """全路径：横幅文案、对话框全文、更新联动（覆盖模型/字典混用点）。

    三管理器绑定 tmp 一致小数据（贾诩/马钧固定 id），构造走真实加载与引用
    校验链且 0 失效关联——不触发缺失引用模态弹窗，也不再绑定真实 data/ 三件套，
    数据文件变更不影响本用例（J3 改造）。
    """
    from PySide6.QtWidgets import QDialog
    from src.business.announcement.announcement_service import AnnouncementCheckResult
    from src.data.announcement_manager import Announcement, AnnouncementStatus, HeroChange
    from src.data.guide_manager import GuideManager
    from src.data.synergy_manager import SynergyManager
    from src.ui.app import announcement_update_coordinator as coordinator_module

    toasts = []
    monkeypatch.setattr(
        coordinator_module,
        "show_toast",
        lambda parent, message, **kwargs: toasts.append(message),
    )

    heroes_file, synergies_file, guides_file = _small_corpus(tmp_path)
    window = MainWindow(
        HeroManager(heroes_file=heroes_file),
        SynergyManager(synergies_file=synergies_file),
        GuideManager(guides_file=guides_file),
    )
    window.show()
    qapp.processEvents()
    try:
        announcement = Announcement(
            id=209,
            title="8月13日停服更新预告",
            url="https://mjs.ztgame.com/news/008-1786-000d1-530470.html",
            content="<p>【武将调整】贾诩（增强）</p>",
            hero_related=True,
            status=AnnouncementStatus.READY,
            matched_heroes=[
                HeroChange(name="东方朔", change="新增", known=False),
                HeroChange(name="贾诩", change="增强", known=True),
            ],
        )
        # 隔离本机默认 data/announcements.json（AppServices 启动即加载）
        window._announcement_coordinator._manager._items.clear()
        window._announcement_coordinator._manager._items[announcement.url] = announcement

        jia_id = window._data.heroes.get_hero_by_name("贾诩").id
        ma_id = window._data.heroes.get_hero_by_name("马钧").id
        window._announcement_coordinator._on_check_finished(AnnouncementCheckResult(
            new_announcements=[],
            hero_related=[],
            pending_count=0,
            ready_count=1,
            diff={
                "added": [{"name": "东方朔", "id": 188}],
                "modified": [{"name": "贾诩", "id": jia_id}, {"name": "马钧", "id": ma_id}],
                "removed": [],
            },
            baike_ok=True,
        ))
        assert window._announcement_banner.isVisible()
        banner_text = window._announcement_banner.message_label.text()
        assert "东方朔（新增）·未收录" in banner_text
        assert "贾诩（增强）" in banner_text
        assert toasts

        window._announcement_coordinator.open_announcement_dialog()
        qapp.processEvents()
        dialog = window._announcement_coordinator._dialog
        assert dialog._list.count() == 1
        dialog._list.setCurrentRow(0)
        qapp.processEvents()
        full_text = dialog._content.toPlainText()
        assert "8月13日停服更新预告" in full_text
        assert "东方朔（新增）·未收录" in full_text

        calls = []
        monkeypatch.setattr(
            window._announcement_coordinator._service, "mark_applied", lambda *args: None
        )

        class _FakeFetchService:
            is_busy = False
            # 对齐生产契约：指定采集完成后可查本轮「请求 / 实际写入」的武将 id
            written_hero_ids = None
            requested_hero_ids: set[int] = set()

            def fetch_specific(self, hero_ids):
                calls.append(("specific", hero_ids))
                self.requested_hero_ids = set(hero_ids)
                self.written_hero_ids = set(hero_ids)  # 假定子进程全部写入
                return True

            def fetch_incremental(self):
                calls.append(("incremental", None))
                return True

            @property
            def unwritten_hero_ids(self) -> set[int]:
                written = self.written_hero_ids
                return self.requested_hero_ids - written if written is not None else set()

        window._announcement_coordinator._fetch_service = _FakeFetchService()

        # 基础候选：公告 ready matched + diff added/modified 并集、去重
        base = window._announcement_coordinator._service.collect_base_candidates(
            [hero.model_dump(mode="json") for hero in window._data.heroes.list_heroes()],
            window._announcement_coordinator._manager.list_announcements(),
            window._announcement_coordinator._last_diff,
        )
        base_names = [candidate["name"] for candidate in base]
        assert "贾诩" in base_names and "东方朔" in base_names and "马钧" in base_names
        by_name = {candidate["name"]: candidate for candidate in base}
        assert by_name["贾诩"]["hero_id"] == jia_id
        assert by_name["东方朔"]["known"] is False
        assert by_name["马钧"]["source"] == "百科 diff"

        # 确认流程：勾选全部（调整 + 新增武将官网 id）→ 单阶段指定采集（所见即所得）
        class _AcceptDialog:
            def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
                self.selected_candidates = list(candidates)
                self.selected_ids = [jia_id, ma_id, 188]

            def exec(self):
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _AcceptDialog)
        window._announcement_coordinator._on_hero_update_prepared({"candidates": base, "official_ok": True})
        assert calls == [("specific", [jia_id, ma_id, 188])]
        window._announcement_coordinator._on_fetch_completed(True)  # 单阶段完成：队列清空并按勾选消费
        assert any("未勾选的武将下次检查仍会提示" in message for message in toasts)

        # 全不勾 + 确定：零消费（不采集、不推进公告/基线），diff 原样、横幅保留
        applied = []
        monkeypatch.setattr(
            window._announcement_coordinator._service,
            "mark_applied",
            lambda *args: applied.append(args),
        )

        class _AllUncheckedDialog:
            selected_ids = []
            selected_candidates = []

            def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
                pass

            def exec(self):
                return QDialog.DialogCode.Accepted

        monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _AllUncheckedDialog)
        calls.clear()
        window._announcement_coordinator._pending_phases = None
        window._announcement_coordinator._last_diff = {
            "added": [{"name": "东方朔", "id": 188}],
            "modified": [],
            "removed": [],
        }
        unchecked_diff = window._announcement_coordinator._last_diff
        window._announcement_coordinator._on_hero_update_prepared({"candidates": base, "official_ok": True})
        assert calls == []
        assert applied == []
        assert window._announcement_coordinator._last_diff is unchecked_diff
        assert window._announcement_banner.isVisible()

        # 用户取消：不采集、不刷新
        class _RejectDialog:
            def __init__(self, candidates, parent=None, ignore_service=None, official_ok=True):
                pass

            def exec(self):
                return QDialog.DialogCode.Rejected

        monkeypatch.setattr(coordinator_module, "HeroUpdateConfirmDialog", _RejectDialog)
        applied.clear()
        window._announcement_coordinator._on_hero_update_prepared({"candidates": base, "official_ok": True})
        assert calls == []
        assert applied == []

        # 无候选：不启动线程，直接提示
        window._announcement_coordinator._manager._items.clear()
        window._announcement_coordinator._last_diff = {"added": [], "modified": [], "removed": []}
        window._announcement_coordinator.update_hero_data_from_announcements()
        assert "没有需要更新" in window._reporter.message_label.text()

        # pending 公告：横幅显示等待文案，但更新按钮仍可用（点击有反馈）
        pending_ann = Announcement(
            id=214,
            title="待生效公告",
            url="https://mjs.ztgame.com/news/pending.html",
            hero_related=True,
            status=AnnouncementStatus.PENDING,
            matched_heroes=[HeroChange(name="贾诩", change="增强", known=True)],
        )
        window._announcement_coordinator._manager._items[pending_ann.url] = pending_ann
        window._announcement_coordinator._refresh_banner()
        assert window._announcement_banner.isVisible()
        assert window._announcement_update_button.isEnabled()

        # 有候选：经公告服务后台线程准备候选（mock 百科拉取走降级路径），
        # queued 信号回 GUI 后弹出确认框（此刻 patch 为 Reject → 走"已取消"终态）
        monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: None)
        window._announcement_coordinator._manager._items[announcement.url] = announcement
        window._announcement_coordinator._last_diff = {
            "added": [],
            "modified": [{"name": "贾诩", "id": jia_id}, {"name": "马钧", "id": ma_id}],
            "removed": [],
        }
        window._announcement_coordinator.update_hero_data_from_announcements()
        deadline = time.time() + 5
        while "正在获取官网数据" in window._reporter.message_label.text() and time.time() < deadline:
            qapp.processEvents()
            time.sleep(0.01)
        assert "已取消更新武将数据" in window._reporter.message_label.text()

        # 进度条生命周期：检查开始显示/结束隐藏；子进程进度驱动；完成隐藏
        window._announcement_coordinator._on_check_started()
        assert window._reporter.progress_bar.isVisible()
        window._reporter.set_progress_text("正在获取百科数据...")
        assert "百科" in window._reporter.progress_bar.format()
        window._announcement_coordinator._on_check_finished(AnnouncementCheckResult(baike_ok=True))
        assert not window._reporter.progress_bar.isVisible()
        window._reporter.show_progress(2, 5, "数据清洗")
        assert window._reporter.progress_bar.isVisible()
        assert window._reporter.progress_bar.maximum() == 5
        assert window._reporter.progress_bar.value() == 2
        window._announcement_coordinator._on_fetch_completed(True)
        assert not window._reporter.progress_bar.isVisible()
        dialog.close()
    finally:
        window.close()
        qapp.processEvents()


def test_banner_dismiss_fingerprint(tmp_path, monkeypatch, qapp) -> None:
    """横幅关闭与状态指纹：状态未变保持隐藏，仅新公告/diff 变多/ready 升级重弹。

    直接改内存公告状态驱动刷新（不经 mark_applied，避免真实 save 写盘）。
    """
    from src.data.guide_manager import GuideManager
    from src.data.synergy_manager import SynergyManager

    heroes_file, synergies_file, guides_file = _small_corpus(tmp_path)
    window = MainWindow(
        HeroManager(heroes_file=heroes_file),
        SynergyManager(synergies_file=synergies_file),
        GuideManager(guides_file=guides_file),
    )
    window.show()
    qapp.processEvents()
    coordinator = window._announcement_coordinator
    banner = window._announcement_banner
    try:
        ready_ann = Announcement(
            id=311,
            title="已确认公告",
            url="https://mjs.ztgame.com/news/ready.html",
            hero_related=True,
            status=AnnouncementStatus.READY,
            matched_heroes=[HeroChange(name="贾诩", change="增强", known=True)],
        )
        pending_ann = Announcement(
            id=312,
            title="待生效公告",
            url="https://mjs.ztgame.com/news/pending.html",
            hero_related=True,
            status=AnnouncementStatus.PENDING,
            matched_heroes=[HeroChange(name="马钧", change="增强", known=True)],
        )
        manager = coordinator._manager
        manager._items.clear()
        manager._items[ready_ann.url] = ready_ann
        manager._items[pending_ann.url] = pending_ann
        coordinator._last_diff = {
            "added": [{"name": "东方朔"}],
            "modified": [],
            "removed": [],
        }

        # ready+pending 并存：显示"武将数据可更新"；关闭后同状态刷新保持隐藏
        coordinator._refresh_banner()
        assert banner.isVisible()
        coordinator.dismiss_banner()
        assert not banner.isVisible()
        coordinator._refresh_banner()
        assert not banner.isVisible()

        # 陷阱回归：更新成功（ready→applied、diff 清零）属预期回落，不得重弹
        ready_ann.status = AnnouncementStatus.APPLIED
        coordinator._last_diff = {"added": [], "modified": [], "removed": []}
        coordinator._refresh_banner()
        assert not banner.isVisible()

        # 从未见过的公告出现 → 重弹
        new_ann = Announcement(
            id=313,
            title="新公告",
            url="https://mjs.ztgame.com/news/new.html",
            hero_related=True,
            status=AnnouncementStatus.PENDING,
            matched_heroes=[HeroChange(name="贾诩", change="新增", known=True)],
        )
        manager._items[new_ann.url] = new_ann
        coordinator._refresh_banner()
        assert banner.isVisible()
        coordinator.dismiss_banner()

        # 已见 pending 升级 ready（无新公告、diff 不变）→ 重弹可更新横幅
        pending_ann.status = AnnouncementStatus.READY
        coordinator._refresh_banner()
        assert banner.isVisible()
        assert banner.title_label.text() == "武将数据可更新"
        coordinator.dismiss_banner()

        # diff 总量增大 → 重弹；回落不重弹（跟随式记录），再次变多仍重弹
        coordinator._last_diff = {
            "added": [{"name": "东方朔"}, {"name": "武将甲"}, {"name": "武将乙"}],
            "modified": [],
            "removed": [],
        }
        coordinator._refresh_banner()
        assert banner.isVisible()
        coordinator.dismiss_banner()
        coordinator._last_diff = {
            "added": [{"name": "东方朔"}],
            "modified": [],
            "removed": [],
        }
        coordinator._refresh_banner()
        assert not banner.isVisible()
        coordinator._last_diff = {
            "added": [{"name": "东方朔"}, {"name": "武将甲"}, {"name": "武将乙"}],
            "modified": [],
            "removed": [],
        }
        coordinator._refresh_banner()
        assert banner.isVisible()
    finally:
        window.close()
        qapp.processEvents()


def test_banner_ignores_failed_check_for_known_diff(tmp_path, monkeypatch, qapp) -> None:
    """没取到百科的检查不改变已知差异：已关闭的横幅不会在下次成功检查后自己弹回来。

    回归：公告或百科拉取失败的检查带着空占位 diff 回来，此前被无条件采纳——内存
    差异被清空且横幅指纹记下 0，下次成功检查的差异仍是同一批却被当成「变多」，
    用户已关闭的横幅重弹；公告对话框的差异清单也被清空到下次成功检查为止。
    走真实的 _on_check_finished（此前失败路径没有任何用例覆盖）。
    """
    from src.business.announcement.announcement_service import AnnouncementCheckResult
    from src.data.guide_manager import GuideManager
    from src.data.synergy_manager import SynergyManager
    from src.ui.app import announcement_update_coordinator as coordinator_module

    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, message, **kwargs: None
    )
    empty_diff = {"added": [], "modified": [], "removed": []}
    known_diff = {
        "added": [{"name": f"武将{i}", "id": i} for i in range(5)],
        "modified": [],
        "removed": [],
    }

    def _check(diff: dict) -> AnnouncementCheckResult:
        """取到百科的检查；失败形态直接用生产里的两种构造（见下），不经带默认值的辅助。"""
        return AnnouncementCheckResult(diff=diff, baike_ok=True)

    heroes_file, synergies_file, guides_file = _small_corpus(tmp_path)
    window = MainWindow(
        HeroManager(heroes_file=heroes_file),
        SynergyManager(synergies_file=synergies_file),
        GuideManager(guides_file=guides_file),
    )
    window.show()
    qapp.processEvents()
    coordinator = window._announcement_coordinator
    banner = window._announcement_banner
    try:
        # 隔离本机默认 data/announcements.json（AppServices 启动即加载）：只由差异驱动横幅
        coordinator._manager._items.clear()

        coordinator._on_check_finished(_check(known_diff))
        assert banner.isVisible()

        # 百科没拉到（_do_check 的 baike_ok=False 分支）：横幅与已知差异都保持原样
        # （此前横幅先消失，下次成功检查再闪回）
        coordinator._on_check_finished(AnnouncementCheckResult(baike_ok=False))
        assert banner.isVisible()
        assert coordinator._last_diff == known_diff

        coordinator.dismiss_banner()
        assert not banner.isVisible()

        # 公告没拉到（_do_check 的 error 分支）：同样不改变已知差异
        coordinator._on_check_finished(AnnouncementCheckResult(error="公告获取失败: 连接超时"))
        assert not banner.isVisible()
        assert coordinator._last_diff == known_diff

        # 下次成功检查仍是同一批差异：没有新东西，保持关闭
        coordinator._on_check_finished(_check(known_diff))
        assert not banner.isVisible()

        # 真有新变化时照常重弹；真的没有差异时照常采纳（不把旧差异一直攥着）
        coordinator._on_check_finished(_check({
            "added": known_diff["added"] + [{"name": "新武将", "id": 99}],
            "modified": [],
            "removed": [],
        }))
        assert banner.isVisible()
        coordinator._on_check_finished(_check(empty_diff))
        assert coordinator._last_diff == empty_diff
        assert not banner.isVisible()
    finally:
        window.close()
        qapp.processEvents()


# ============================================================
# 字段级差异摘要与更新候选
# ============================================================


def _hero_dict(id_: int, name: str, position: str = "控制", skills=None, **overrides) -> dict:
    hero = _hero(id=id_, name=name, position=position)
    hero["skills"] = skills if skills is not None else [
        {"name": "技能A", "description": "技能A的描述", "settlement": "结算详情。"},
    ]
    hero.update(overrides)
    return hero


def test_hero_field_diff_summary_position() -> None:
    local = _hero_dict(167, "刘据", position="共计")
    official = _hero_dict(167, "刘据", position="控制")
    lines = hero_field_diff_summary(local, official)
    assert any("定位" in line and "共计" in line and "控制" in line for line in lines)


def test_hero_field_diff_summary_skill_description() -> None:
    local = _hero_dict(106, "曹丕", skills=[
        {"name": "嗣承魏武", "description": "受伤，随机获得1张牌。受伤，随机获得1张牌。", "settlement": "结算详情。"},
    ])
    official = _hero_dict(106, "曹丕", skills=[
        {"name": "嗣承魏武", "description": "受伤，随机获得1张牌。", "settlement": "结算详情。"},
    ])
    lines = hero_field_diff_summary(local, official)
    assert any("嗣承魏武" in line and "描述不一致" in line for line in lines)


def test_hero_field_diff_summary_new_skill() -> None:
    local = _hero_dict(1, "贾诩", skills=[{"name": "技能A", "description": "描述", "settlement": "结算详情。"}])
    official = _hero_dict(1, "贾诩", skills=[
        {"name": "技能A", "description": "描述", "settlement": "结算详情。"},
        {"name": "技能B", "description": "新技能", "settlement": "结算详情。"},
    ])
    lines = hero_field_diff_summary(local, official)
    assert any("官网新增技能" in line and "技能B" in line for line in lines)


def test_hero_field_diff_summary_max_hp() -> None:
    local = _hero_dict(1, "贾诩", max_hp=4)
    official = _hero_dict(1, "贾诩", max_hp=5)
    lines = hero_field_diff_summary(local, official)
    assert any("体力上限" in line for line in lines)


def test_hero_field_diff_summary_no_diff() -> None:
    assert hero_field_diff_summary(_hero_dict(1, "贾诩"), _hero_dict(1, "贾诩")) == []


def test_hero_field_diff_summary_truncates() -> None:
    local = _hero_dict(1, "贾诩", position="长" * 200)
    official = _hero_dict(1, "贾诩", position="控制")
    lines = hero_field_diff_summary(local, official)
    assert lines
    assert len(lines[0]) <= 200
    assert "…" in lines[0]


def test_format_hero_full_text_contains_fields() -> None:
    text = format_hero_full_text(_hero_dict(167, "刘据", position="共计"))
    assert "刘据" in text
    assert "共计" in text
    assert "技能A" in text


def test_build_update_candidates_combines_announcement_and_diff() -> None:
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/008.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[
            HeroChange(name="贾诩", change="增强", known=True),
            HeroChange(name="东方朔", change="新增", known=False),
        ],
    )
    local = [_hero_dict(161, "贾诩"), _hero_dict(184, "马钧")]
    diff = {
        "added": [{"name": "东方朔", "id": 188}],
        "modified": [{"name": "马钧", "id": 184}],
        "removed": [],
    }
    candidates = build_update_candidates([announcement], local, None, diff)
    by_name = {candidate["name"]: candidate for candidate in candidates}
    assert list(by_name) == ["贾诩", "东方朔", "马钧"]  # 按名称去重
    assert by_name["贾诩"]["hero_id"] == 161
    assert by_name["贾诩"]["change"] == "增强"
    assert by_name["贾诩"]["source"].startswith("公告：")
    assert by_name["贾诩"]["known"] is True
    assert by_name["东方朔"]["hero_id"] == 188
    assert by_name["东方朔"]["known"] is False
    assert by_name["马钧"]["source"] == "百科 diff"
    assert by_name["马钧"]["hero_id"] == 184


def test_build_update_candidates_summary_with_official() -> None:
    local = [_hero_dict(167, "刘据", position="共计")]
    official = [_hero_dict(167, "刘据", position="控制")]
    diff = {"added": [], "modified": [{"name": "刘据", "id": 167}], "removed": []}
    candidates = build_update_candidates([], local, official, diff)
    assert candidates[0]["summary"]
    assert any("定位" in line for line in candidates[0]["summary"])
    assert "共计" in candidates[0]["local_full"]
    assert "控制" in candidates[0]["official_full"]


def test_build_update_candidates_new_with_official_summary() -> None:
    official = [_hero_dict(188, "东方朔", position="辅助")]
    diff = {"added": [{"name": "东方朔", "id": 188}], "modified": [], "removed": []}
    candidates = build_update_candidates([], [], official, diff)
    assert candidates[0]["summary"] == ["官网新增：东方朔（本地未收录，ID 188）"]
    assert candidates[0]["known"] is False


def test_build_update_candidates_added_local_identical_skipped() -> None:
    """diff added 但本地已抢先收录且与官网一致 → 剔除，不再误报“新增·未收录”。"""
    local = _hero_dict(193, "苏武")
    official = _hero_dict(193, "苏武")
    diff = {"added": [{"name": "苏武", "id": 193}], "modified": [], "removed": []}
    assert build_update_candidates([], [local], [official], diff) == []


def test_build_update_candidates_added_local_differs_downgraded() -> None:
    """diff added 且本地已有但有差异 → 降级“调整”，双侧全文 + 字段级摘要。"""
    local = _hero_dict(193, "苏武", position="控制")
    official = _hero_dict(193, "苏武", position="辅助")
    diff = {"added": [{"name": "苏武", "id": 193}], "modified": [], "removed": []}
    candidates = build_update_candidates([], [local], [official], diff)
    assert len(candidates) == 1
    candidate = candidates[0]
    assert candidate["change"] == "调整"
    assert candidate["known"] is True
    assert candidate["hero_id"] == 193
    assert "苏武" in candidate["local_full"]
    assert any("定位" in line for line in candidate["summary"])


def test_build_update_candidates_added_name_fallback() -> None:
    """diff id 与本地不一致时按名字兜底回查，本地原文仍能显示。"""
    local = _hero_dict(999, "苏武", position="辅助")
    official = _hero_dict(193, "苏武", position="控制")
    diff = {"added": [{"name": "苏武", "id": 193}], "modified": [], "removed": []}
    candidates = build_update_candidates([], [local], [official], diff)
    candidate = candidates[0]
    assert candidate["change"] == "调整"
    assert candidate["hero_id"] == 193  # 保留官网 id 供定向采集
    assert "辅助" in candidate["local_full"]
    assert any("定位" in line for line in candidate["summary"])


def test_build_update_candidates_official_unavailable_keeps_local_side() -> None:
    """官网拉取失败（official_heroes=None）时本地已有武将降级“调整”并显示本地原文。"""
    local = _hero_dict(193, "苏武")
    diff = {"added": [{"name": "苏武", "id": 193}], "modified": [], "removed": []}
    candidates = build_update_candidates([], [local], None, diff)
    candidate = candidates[0]
    assert candidate["change"] == "调整"
    assert candidate["known"] is True
    assert "苏武" in candidate["local_full"]
    assert candidate["official_full"] == ""
    assert candidate["summary"] == ["官网数据暂不可用，无法比对差异"]


def test_build_update_candidates_identical_shows_consistent_summary() -> None:
    """公告新增武将本地已收录且与官网一致 → 摘要明确标注一致而非空白。"""
    announcement = Announcement(
        id=211,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[HeroChange(name="东方朔", change="新增", known=True)],
    )
    local = _hero_dict(188, "东方朔")
    official = _hero_dict(188, "东方朔")
    candidates = build_update_candidates(
        [announcement], [local], [official], {"added": [], "modified": [], "removed": []}
    )
    assert len(candidates) == 1
    assert candidates[0]["summary"] == ["本地与官网内容一致"]
    assert "东方朔" in candidates[0]["local_full"]
    assert "东方朔" in candidates[0]["official_full"]


def test_service_do_check_suppresses_ignored_heroes(tmp_path, monkeypatch) -> None:
    """忽略武将差异 = 检查链路一致压制：diff 扣除、公告不 ready；恢复后自动回 ready。"""
    service, manager = _make_service(tmp_path, with_ignore=True)
    announcements = [
        _raw_announcement(208, "https://mjs.ztgame.com/news/old.html", title="8月10日在线更新"),
    ]
    baike = [_hero(id=1, name="贾诩"), _hero(id=2, name="马钧")]
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: announcements)
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: baike)
    _run_check(service)

    # 新公告 → pending；百科变化 + 忽略马钧 → 公告不 ready、diff 一致扣除
    announcements.append(
        _raw_announcement(209, "https://mjs.ztgame.com/news/new.html", content=ANNOUNCEMENT_813)
    )
    baike[1] = _hero(id=2, name="马钧", position="输出")
    ignore_entry("heroes", "2", "马钧", "modified",
                 hero_content_hash(_hero(id=2, name="马钧", position="输出")),
                 tmp_path / "baike_ignore.json")
    result = _run_check(service)
    assert result.pending_count == 1
    assert result.ready_count == 0
    assert result.diff["modified"] == []
    assert result.ignored_count == 1

    # 恢复忽略：下次检查公告自动回到 ready
    remove_entry("heroes", "2", tmp_path / "baike_ignore.json")
    result2 = _run_check(service)
    assert result2.ready_count == 1
    assert [entry["id"] for entry in result2.diff["modified"]] == [2]


def test_build_update_candidates_skips_consumed_announcement_heroes() -> None:
    """公告已消费武将（applied_heroes）不再作为候选：部分更新后不反复提示。"""
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/008.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[HeroChange(name="贾诩", change="增强", known=True)],
        applied_heroes=["贾诩"],
    )
    empty_diff = {"added": [], "modified": [], "removed": []}
    assert build_update_candidates([announcement], [], None, empty_diff) == []


def test_build_update_candidates_backfills_official_id_for_new_hero() -> None:
    """公告来源新增武将在官网可用时补官网 id：确认框按 id 指定采集（所见即所得）。"""
    announcement = Announcement(
        id=214,
        title="新武将公告",
        url="https://mjs.ztgame.com/news/new-hero.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[HeroChange(name="东方朔", change="新增", known=False)],
    )
    official = [_hero_dict(188, "东方朔")]
    empty_diff = {"added": [], "modified": [], "removed": []}
    candidates = build_update_candidates([announcement], [], official, empty_diff)
    assert candidates[0]["hero_id"] == 188


def test_build_update_candidates_suppresses_announcement_source_by_ignore() -> None:
    """公告来源候选同样被忽略名单压制（官网哈希与忽略时一致才压制）。"""
    official = _hero(id=2, name="马钧", position="输出")
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        matched_heroes=[HeroChange(name="马钧", change="调整", known=True)],
        status=AnnouncementStatus.READY,
    )
    ignored = {"2": IgnoreEntry(name="马钧", state="modified",
                                hash=hero_content_hash(official), ignored_at="2026-09-29")}

    candidates = build_update_candidates(
        [announcement], [_hero(id=2, name="马钧")], [official],
        {"added": [], "modified": [], "removed": []},
        ignore_entries=ignored,
    )
    assert candidates == []

    # 官网内容再变化（哈希不匹配）→ 公告来源候选重新出现
    changed_official = _hero(id=2, name="马钧", position="爆发")
    candidates = build_update_candidates(
        [announcement], [_hero(id=2, name="马钧")], [changed_official],
        {"added": [], "modified": [], "removed": []},
        ignore_entries=ignored,
    )
    assert [candidate["name"] for candidate in candidates] == ["马钧"]
    assert candidates[0]["content_hash"] == hero_content_hash(changed_official)


def test_service_do_check_suppresses_ignored_by_name_key(tmp_path, monkeypatch) -> None:
    """以武将名作键的忽略条目在检查链路同样生效（VUL-B4-102 回归）。

    忽略本地未收录的新增武将时没有本地 id，UI 以武将名作 entry_id 写入；
    检查链路若只认 id，会出现「横幅提示有变化、点更新却没有候选」。
    """
    service, _manager = _make_service(tmp_path, with_ignore=True)
    announcements = [
        _raw_announcement(208, "https://mjs.ztgame.com/news/old.html", title="8月10日在线更新"),
    ]
    baike = [_hero(id=1, name="贾诩")]
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: announcements)
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: baike)
    _run_check(service)

    # 官网新增东方朔，本地未收录 → 以武将名为键忽略
    new_hero = _hero(id=188, name="东方朔")
    baike.append(new_hero)
    ignore_entry(
        "heroes", "东方朔", "东方朔", "added",
        hero_content_hash(new_hero), tmp_path / "baike_ignore.json",
    )

    result = _run_check(service)

    assert result.diff["added"] == []
    assert result.ignored_count == 1


def test_service_mark_applied_save_failure_does_not_raise(tmp_path, monkeypatch) -> None:
    """mark_applied 快照写盘失败不得抛错（TD-A5-101 回归）。

    异常冒泡进 Qt 槽会跳过其后的横幅/对话框刷新与成功提示，用户只看到
    「没反应」；公告已置 applied 而快照没推进，下次检查仍提示可更新。
    """
    service, manager = _make_service(tmp_path)
    announcement = Announcement(
        id=209,
        title="8月13日停服更新预告",
        url="https://mjs.ztgame.com/news/new.html",
        hero_related=True,
        status=AnnouncementStatus.READY,
        matched_heroes=[HeroChange(name="山涛", change="调整", known=True)],
    )
    manager.merge_new([announcement.model_dump()])
    # 预置非空基线：merge 路径对空基线直接跳过，写盘不会被触发
    save_baike_snapshot(
        BaikeSnapshot(heroes={"1": BaikeHeroEntry(name="贾诩", hash="old")}),
        tmp_path / "baike_snapshot.json",
    )
    service._last_snapshot = BaikeSnapshot(heroes={"1": {"name": "贾诩", "hash": "h1"}})

    save_attempts: list = []

    def _boom(snapshot, path):
        save_attempts.append(path)
        raise OSError("disk full")

    monkeypatch.setattr(service_module, "save_baike_snapshot", _boom)

    service.mark_applied({"山涛"}, {1})  # 不抛错

    # 写盘确被触发：否则（如名单/基线条件变化导致提前返回）本用例什么都没测到也照常通过
    assert len(save_attempts) == 1
    assert manager.ready_count() == 0  # 公告状态照常推进


def test_service_finalize_check_survives_non_oserror_save(tmp_path, monkeypatch) -> None:
    """收尾阶段非 OSError 异常不得中断 check_finished 发射（TD-A5-103 回归）。

    收尾中断会让进度条与「正在检查」状态永久停留。
    """
    service, _manager = _make_service(tmp_path)

    def _boom(snapshot, path):
        raise ValueError("序列化失败")

    monkeypatch.setattr(service_module, "save_baike_snapshot", _boom)
    finished = []
    service.check_finished.connect(finished.append)

    result = service_module.AnnouncementCheckResult(
        snapshot=BaikeSnapshot(), pending_saves=[BaikeSnapshot()],
    )
    service._finalize_check(result)

    assert finished == [result]


def test_service_do_check_treats_corrupt_announcements_as_first_run(tmp_path, monkeypatch) -> None:
    """公告文件存在但加载报错时按首跑处理（TD-A5-102 回归）。

    否则损坏留底后内存为空、exists() 仍为真，全部历史公告会被当新公告
    重新入库并覆盖写回，用户此前「已处理」的进度与历史记录一并丢失。
    """
    announcements_path = tmp_path / "announcements.json"
    announcements_path.write_text("{broken", encoding="utf-8")
    manager = AnnouncementManager(announcements_path)
    manager.load()  # 触发解析失败 → load_issues 记录 error
    assert any(issue.severity == "error" for issue in manager.load_issues)

    service = AnnouncementService(
        manager,
        HeroManager(),
        snapshot_path=tmp_path / "baike_snapshot.json",
    )
    monkeypatch.setattr(
        service_module,
        "fetch_latest_announcements",
        lambda **_: [_raw_announcement(209, "https://mjs.ztgame.com/news/new.html")],
    )
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: [_hero(id=1, name="贾诩")])

    result = _run_check(service)

    # 首跑语义：只记录、不提醒
    assert result.new_announcements == []
    assert result.hero_related == []


def test_service_first_run_does_not_stick_after_corrupt_recovery(tmp_path, monkeypatch) -> None:
    """损坏恢复重建历史后，同会话的下一次检查应恢复正常提醒。

    load_issues 只在 load() 时清空而 load() 仅启动调一次；恢复检查已把
    文件重写为合法内容，残留的过期 error 若仍触发首跑，恢复后的新公告
    会被静默吞掉。
    """
    announcements_path = tmp_path / "announcements.json"
    announcements_path.write_text("{broken", encoding="utf-8")
    manager = AnnouncementManager(announcements_path)
    manager.load()  # 触发解析失败 → load_issues 记录 error

    service = AnnouncementService(
        manager,
        HeroManager(tmp_path / "heroes.json"),
        snapshot_path=tmp_path / "baike_snapshot.json",
    )
    old = _raw_announcement(208, "https://mjs.ztgame.com/news/old.html")
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [old])
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: [_hero(id=1, name="贾诩")])
    first = _run_check(service)
    assert first.new_announcements == []  # 损坏后首跑：只记录、不提醒

    fresh = _raw_announcement(209, "https://mjs.ztgame.com/news/new.html")
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [old, fresh])
    second = _run_check(service)
    assert [ann.id for ann in second.new_announcements] == [209]


def test_service_runtime_bad_record_does_not_poison_first_run(tmp_path, monkeypatch) -> None:
    """merge_new 跳过坏爬虫记录记的 error 不得让下次检查误判为首跑。

    该 error（from_disk=False）同样永驻 load_issues；首跑判定若只看 error，
    一条坏记录会把同会话后续检查全部变成「只记录、不提醒」。
    """
    service, manager = _make_service(tmp_path)
    manager.load()
    manager.save()  # 建立合法的空历史文件，消除「文件不存在」首跑因素
    manager.load()
    assert not [i for i in manager.load_issues if i.severity == "error"]

    good = _raw_announcement(208, "https://mjs.ztgame.com/news/old.html")
    bad = {"id": 999, "url": "https://mjs.ztgame.com/news/bad.html"}  # 缺 title → 校验失败
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [good, bad])
    monkeypatch.setattr(service_module, "fetch_baike_heroes", lambda: [])
    first = _run_check(service)
    assert [ann.id for ann in first.new_announcements] == [208]  # 好记录正常提醒
    assert any(i.severity == "error" for i in manager.load_issues)  # 坏记录记了 error

    fresh = _raw_announcement(209, "https://mjs.ztgame.com/news/new.html")
    monkeypatch.setattr(service_module, "fetch_latest_announcements", lambda **_: [good, fresh])
    second = _run_check(service)
    assert [ann.id for ann in second.new_announcements] == [209]


def test_fetch_completed_toast_appends_corpus_stale_suffix(monkeypatch) -> None:
    """P0-2：采集成功 toast 按语料欠账追加尾串（SimpleNamespace 直调真方法）。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module
    from src.ui.app.announcement_update_coordinator import AnnouncementUpdateCoordinator

    toasts = []
    monkeypatch.setattr(
        coordinator_module, "show_toast", lambda parent, msg, **kwargs: toasts.append(msg)
    )
    monkeypatch.setattr(
        coordinator_module, "_corpus_stale_suffix",
        lambda: "\n4 项语料待重建（武将语料、武将分类语料、组合语料等）")
    window = SimpleNamespace(
        _window=None,
        _reporter=SimpleNamespace(show_message=lambda s: None, hide_progress=lambda: None),
        _pending_phases=None,
        _fetch_service=SimpleNamespace(unwritten_hero_ids=set()),
    )

    AnnouncementUpdateCoordinator._on_fetch_completed(window, True)

    assert toasts == [
        "武将数据已采集完成，请重新加载数据。\n4 项语料待重建（武将语料、武将分类语料、组合语料等）"]


def _stale_summary(stale: list[str]) -> object:
    """构造欠账摘要假对象；index/built_at 不参与尾串拼接，填占位值。

    生产 stale_summary 直读数据盘 mtime，patch 它（而非 _corpus_stale_suffix
    整体）即可直测拼串规则，断言不随数据盘状态漂移。
    """
    from src.business.rag.corpus_freshness import CorpusStaleSummary

    return CorpusStaleSummary(
        stale_tasks=stale, index_status="最新", corpus_built_at="11-02 08:00")


def test_corpus_stale_suffix_empty_when_no_stale_tasks(monkeypatch) -> None:
    """无欠账返回空串：采集成功 toast 保持原文案，不凭空多出提醒行。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    monkeypatch.setattr(
        coordinator_module, "stale_summary", lambda: _stale_summary([]))

    assert coordinator_module._corpus_stale_suffix() == ""


def test_corpus_stale_suffix_lists_all_names_up_to_three(monkeypatch) -> None:
    """欠账恰 3 项时全列、不加「等」：>3 是严格大于，边界处不得吞掉任务名。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    monkeypatch.setattr(
        coordinator_module, "stale_summary",
        lambda: _stale_summary(["武将语料", "武将分类语料", "组合语料"]))

    assert coordinator_module._corpus_stale_suffix() == (
        "\n3 项语料待重建（武将语料、武将分类语料、组合语料）")


def test_corpus_stale_suffix_truncates_beyond_three(monkeypatch) -> None:
    """欠账超 3 项只列前 3 加「等」；计数为真实任务总数，不随截断变小。"""
    from src.ui.app import announcement_update_coordinator as coordinator_module

    monkeypatch.setattr(
        coordinator_module, "stale_summary",
        lambda: _stale_summary(
            ["武将语料", "武将分类语料", "组合语料", "武将攻略语料"]))

    assert coordinator_module._corpus_stale_suffix() == (
        "\n4 项语料待重建（武将语料、武将分类语料、组合语料等）")
