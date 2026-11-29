"""武将数据更新确认对话框测试。"""

from __future__ import annotations

import os

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel
from src.data.baike_ignore_store import ignore_entry, load_baike_ignores
from src.ui.data_admin import hero_update_confirm_dialog as dialog_module
from src.ui.data_admin.hero_update_confirm_dialog import HeroUpdateConfirmDialog


def _app() -> QApplication:
    return QApplication.instance() or QApplication([])


def _candidate(**overrides) -> dict:
    candidate = {
        "name": "贾诩",
        "hero_id": 161,
        "change": "增强",
        "source": "公告：8月13日停服更新预告",
        "known": True,
        "summary": ["定位：本地「共计」→ 官网「控制」"],
        "local_full": "本地全文",
        "official_full": "官网全文",
    }
    candidate.update(overrides)
    return candidate


def test_dialog_renders_candidates() -> None:
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(),
        _candidate(name="东方朔", hero_id=None, change="新增", known=False,
                   summary=["官网新增：东方朔（本地未收录，ID 188）"]),
    ])
    assert dialog._list.count() == 2
    assert "贾诩（增强）" in dialog._list.item(0).text()
    assert "东方朔（新增）·未收录" in dialog._list.item(1).text()
    assert "8月13日停服更新预告" in dialog._list.item(0).text()
    assert dialog._list.item(0).checkState() == Qt.CheckState.Checked
    dialog.close()


def test_clear_and_select_all() -> None:
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(),
        _candidate(name="马钧", hero_id=184, change="削弱"),
    ])
    dialog._clear_selection()
    assert all(
        dialog._list.item(index).checkState() == Qt.CheckState.Unchecked
        for index in range(2)
    )
    dialog._select_all()
    assert all(
        dialog._list.item(index).checkState() == Qt.CheckState.Checked
        for index in range(2)
    )
    dialog.close()


def test_accept_selection_excludes_unchecked() -> None:
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(),
        _candidate(name="马钧", hero_id=184, change="削弱"),
    ])
    dialog._list.item(1).setCheckState(Qt.CheckState.Unchecked)
    dialog._accept_selection()
    assert dialog.selected_ids == [161]
    assert [c["name"] for c in dialog.selected_candidates] == ["贾诩"]


def test_accept_selection_includes_checked_new() -> None:
    """勾选的新增武将（官网 id）直接进入指定采集名单（所见即所得）。"""
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(),
        _candidate(name="东方朔", hero_id=188, change="新增", known=False),
    ])
    dialog._accept_selection()
    assert dialog.selected_ids == [161, 188]
    assert [c["name"] for c in dialog.selected_candidates] == ["贾诩", "东方朔"]


def test_official_unavailable_banner_shown(tmp_path) -> None:
    """官网获取失败（official_ok=False）时顶部展示降级原因提示条；正常时不展示。"""
    from src.ui.shared.widgets import NoticeBanner

    _app()
    dialog = HeroUpdateConfirmDialog([_candidate()], official_ok=False)
    banners = dialog.findChildren(NoticeBanner)
    assert len(banners) == 1
    assert banners[0].title_label.text() == "官网数据获取失败"
    assert "忽略功能暂不可用" in banners[0].message_label.text()
    dialog.close()

    # 未注入忽略服务：没有提示条，入口隐藏，副标题也不指引一个不存在的按钮
    bare = HeroUpdateConfirmDialog([_candidate()])
    assert not bare.findChildren(NoticeBanner)
    assert "忽略此条差异" not in bare.findChild(QLabel, "pageHeaderSubtitle").text()
    bare.close()

    # 正常模式且带忽略入口：副标题保留忽略指引
    normal = HeroUpdateConfirmDialog(
        [_candidate()], ignore_service=_IgnoreServiceStub(tmp_path / "ignore.json"))
    assert not normal.findChildren(NoticeBanner)
    assert "忽略此条差异" in normal.findChild(QLabel, "pageHeaderSubtitle").text()
    normal.close()


def test_degraded_dialog_tells_one_consistent_story(tmp_path, monkeypatch) -> None:
    """降级模式：副标题、忽略按钮、全文对比入口与提示条说法一致。

    回归：提示条写「忽略功能暂不可用」，副标题却仍指引「使用忽略此条差异」；
    「查看全文对比」保持可点，打开后官网一侧为空，差异页会把本地内容整篇显示成
    「被删除」。候选特意带上 content_hash——忽略入口须由「是否降级」决定，而不是
    碰巧没有哈希。
    """
    opened: list = []

    class _FakeDetailDialog:
        def __init__(self, title, local_text, official_text, parent=None):
            opened.append(title)

        def exec(self):
            return 0

    monkeypatch.setattr(dialog_module, "HeroDiffDetailDialog", _FakeDetailDialog)
    _app()
    from src.ui.shared.widgets import NoticeBanner

    service = _IgnoreServiceStub(tmp_path / "ignore.json")
    dialog = HeroUpdateConfirmDialog(
        [_candidate(content_hash="hash-jiaxu", official_full="", summary=[])],
        ignore_service=service, official_ok=False,
    )

    subtitle = dialog.findChild(QLabel, "pageHeaderSubtitle").text()
    assert "下次检查仍会提示" in subtitle and "忽略" not in subtitle
    banner = dialog.findChildren(NoticeBanner)[0]
    assert "全文对比" in banner.message_label.text()  # 提示条如实声明入口不可用
    assert dialog._ignore_button.isEnabled() is False
    assert dialog._detail_button.isEnabled() is False
    # 摘要区不再把人引向已禁用的全文对比；双击列表项走的同一入口在禁用态下不打开
    assert dialog._summary_browser.toPlainText() == "（官网数据暂不可用，无法比对差异）"
    dialog._show_detail()
    assert opened == []
    dialog.close()


def test_detail_entry_disabled_without_official_text(monkeypatch) -> None:
    """没有官网全文（官网查无此武将）时全文对比只剩本地一侧：入口禁用，双击也不打开。"""
    opened: list = []

    class _FakeDetailDialog:
        def __init__(self, title, local_text, official_text, parent=None):
            opened.append(title)

        def exec(self):
            return 0

    monkeypatch.setattr(dialog_module, "HeroDiffDetailDialog", _FakeDetailDialog)
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(),
        _candidate(name="马钧", hero_id=184, official_full="", summary=[]),
    ])

    assert dialog._detail_button.isEnabled()  # 首行有官网全文
    dialog._list.setCurrentRow(1)
    assert dialog._detail_button.isEnabled() is False
    assert dialog._summary_browser.toPlainText() == "（官网数据暂不可用，无法比对差异）"
    dialog._show_detail()
    assert opened == []

    dialog._list.setCurrentRow(0)
    assert dialog._detail_button.isEnabled()
    dialog._show_detail()
    assert opened == ["贾诩 本地 vs 官网"]
    dialog.close()


def test_unfetchable_candidate_disabled_and_identical_default_unchecked() -> None:
    """无 id 候选灰显禁勾（官网不可用无法采集）；内容一致候选默认不勾。"""
    _app()
    dialog = HeroUpdateConfirmDialog([
        _candidate(hero_id=None, summary=[]),
        _candidate(name="苏武", hero_id=193, summary=["本地与官网内容一致"]),
        _candidate(),
    ])
    disabled_item = dialog._list.item(0)
    assert not (disabled_item.flags() & Qt.ItemFlag.ItemIsUserCheckable)
    assert not (disabled_item.flags() & Qt.ItemFlag.ItemIsEnabled)
    assert "无法采集" in disabled_item.toolTip()
    assert dialog._list.item(1).checkState() == Qt.CheckState.Unchecked
    assert dialog._list.item(2).checkState() == Qt.CheckState.Checked

    # 全选不波及禁勾项；禁勾项不会进入采集名单
    dialog._select_all()
    assert not (dialog._list.item(0).flags() & Qt.ItemFlag.ItemIsUserCheckable)
    dialog._accept_selection()
    assert dialog.selected_ids == [193, 161]
    dialog.close()


def test_diff_detail_dialog_has_tabs_and_diff_view() -> None:
    from src.ui.data_admin.hero_update_confirm_dialog import HeroDiffDetailDialog

    _app()
    dialog = HeroDiffDetailDialog("标题", "旧行\n相同行", "新行\n相同行")
    assert dialog._tabs.count() == 3
    assert dialog._tabs.tabText(0) == "差异对比"
    assert dialog._tabs.tabText(1) == "本地原文"
    assert dialog._tabs.tabText(2) == "官网原文"
    assert dialog._tabs.currentIndex() == 0
    html = dialog._diff_browser.toHtml()
    assert "-" in html and "+" in html
    assert "相同行" in dialog._local_browser.toPlainText()
    dialog.close()


def test_show_detail_opens_comparison(monkeypatch) -> None:
    _app()
    opened = []

    class _FakeDetailDialog:
        def __init__(self, title, local_text, official_text, parent=None):
            opened.append((title, local_text, official_text))

        def exec(self):
            return 0

    monkeypatch.setattr(dialog_module, "HeroDiffDetailDialog", _FakeDetailDialog)
    dialog = HeroUpdateConfirmDialog([_candidate()])
    dialog._list.setCurrentRow(0)
    dialog._show_detail()
    assert len(opened) == 1
    assert opened[0][0] == "贾诩 本地 vs 官网"
    assert opened[0][1] == "本地全文"
    assert opened[0][2] == "官网全文"
    dialog.close()


def test_summary_browser_shows_selected_candidate() -> None:
    _app()
    dialog = HeroUpdateConfirmDialog([_candidate()])
    dialog._list.setCurrentRow(0)
    assert "定位" in dialog._summary_browser.toPlainText()
    dialog.close()

class _IgnoreServiceStub:
    """AnnouncementService 忽略名单子集的桩：直写 tmp 文件，验证对话框经服务操作。"""

    def __init__(self, path) -> None:
        self._path = path

    def ignore_hero(self, entry_id, name, state, content_hash="") -> None:
        ignore_entry("heroes", entry_id, name, state, content_hash, self._path)

    def ignored_hero_count(self) -> int:
        return len(load_baike_ignores(self._path).heroes)


def test_dialog_ignore_current_writes_heroes_section_and_updates_label(tmp_path) -> None:
    _app()
    service = _IgnoreServiceStub(tmp_path / "ignore.json")
    candidates = [
        _candidate(content_hash="hash-jiaxu"),
        _candidate(name="东方朔", hero_id=None, change="新增", known=False,
                   content_hash="hash-dongfangshuo"),
    ]
    dialog = HeroUpdateConfirmDialog(candidates, ignore_service=service)
    assert dialog._ignore_manager_button.text() == "已忽略 0 条（管理）"

    dialog._list.setCurrentRow(0)
    assert dialog._ignore_button.isEnabled()
    dialog._ignore_current()

    assert dialog._list.count() == 1
    assert dialog._list.item(0).text().startswith("东方朔")
    store = load_baike_ignores(service._path)
    assert store.heroes["161"].name == "贾诩"
    assert store.heroes["161"].state == "modified"
    assert store.heroes["161"].hash == "hash-jiaxu"
    assert dialog._ignore_manager_button.text() == "已忽略 1 条（管理）"


def test_dialog_ignore_button_disabled_without_content_hash(tmp_path) -> None:
    """官网数据不可用（无 content_hash）的候选不可忽略——忽略后无法匹配压制。"""
    _app()
    service = _IgnoreServiceStub(tmp_path / "ignore.json")
    dialog = HeroUpdateConfirmDialog([_candidate(content_hash="")], ignore_service=service)
    dialog._list.setCurrentRow(0)
    assert not dialog._ignore_button.isEnabled()


def test_dialog_hides_ignore_entry_without_service() -> None:
    """未注入忽略服务（如独立复用对话框）时隐藏忽略入口。"""
    _app()
    dialog = HeroUpdateConfirmDialog([_candidate()])
    assert not hasattr(dialog, "_ignore_button")
    assert not hasattr(dialog, "_ignore_manager_button")


def test_ignore_write_failure_keeps_entry_and_alerts(tmp_path, monkeypatch) -> None:
    """忽略写盘失败：列表项保留、弹窗报错，不再异常穿透 slot 表现为点击无响应。"""
    _app()
    service = _IgnoreServiceStub(tmp_path / "ignore.json")
    dialog = HeroUpdateConfirmDialog(
        [_candidate(content_hash="hash-jiaxu")], ignore_service=service,
    )
    criticals: list[str] = []
    monkeypatch.setattr(
        "src.ui.data_admin.ignoreable_diff_list.QMessageBox",
        type("_M", (), {"critical": staticmethod(lambda *a, **k: criticals.append(a[2]))}),
    )

    def _boom(entry_id, name, state, content_hash=""):
        raise OSError("磁盘已满")

    monkeypatch.setattr(service, "ignore_hero", _boom)
    dialog._list.setCurrentRow(0)
    dialog._ignore_current()

    assert criticals and "无法写入忽略名单" in criticals[0]
    assert dialog._list.count() == 1  # 条目保留在列表中
