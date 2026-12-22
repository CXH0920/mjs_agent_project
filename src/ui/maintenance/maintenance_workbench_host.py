# -*- coding: utf-8 -*-
"""知识库维护·页内工作区承载（maintenance_workbench_host.py）。

索引精化（IndexRefinementDialog）与语料有效性判定（CorpusValidityDialog）原本是全屏
模态对话框：每次「打开 → 处理 → 关闭」，关闭时才问要不要重建向量索引。本模块把两个
工作台改成懒加载单例，承载为右侧工作区里的页内工作区：

- 放得下就进右侧工作区（QScrollArea 页容器：高度不够出纵向滚动、宽度不够出横向
  滚动，都不撑大主窗口）；主窗口比工作台最小宽度还窄时放不下，以独立窗口打开——位置与
  大小跟主窗口一致（主窗口最大化时它同样最大化）。两种形态是同一个实例，「放大 / 还原」
  只是换地方显示，筛选与选中不丢。索引精化不在此列：它只以独立窗口打开，右侧再宽也
  不嵌进去（WINDOW_ONLY_KEYS）。
- 离开沿用工作台自己的「关闭」→ reject()（精化页带未保存确认），finished 即离开页内；
  页内形态下吞掉 Esc，免得在搜索框里误按一下就离开页面；
- 语料目录监听（QFileSystemWatcher + 去抖 + 修改时间快照）：工作台写盘后通知宿主
  刷新并留「立即同步」，取代原来关闭时的一次性询问；
- 重建任务与精化页互斥：有未保存修改或建议进行中时拦下任务；语料任务结束后作废工作台
  快照。两个对话框本体不变，仍可独立 exec()。
"""

from __future__ import annotations

import logging
from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QEvent, QFileSystemWatcher, QObject, QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QFrame, QScrollArea, QWidget
from src.business.rag.corpus_validity_service import CORPUS_FILES
from src.ui.maintenance.corpus_validity_dialog import CorpusValidityDialog
from src.ui.maintenance.index_refinement_dialog import IndexRefinementDialog
from src.ui.maintenance.maintenance_workspace import MaintenanceWorkspace

logger = logging.getLogger(__name__)

WATCH_DEBOUNCE_MS = 300
# 页容器要在工作台最小宽度之外再有余量：高度不够出纵向滚动条时会占掉一段视口宽度
_SCROLL_SLACK = 20
# 清单区默认宽度上限：名称列要容下「四字武将 + 四字技能」全称；默认约占三分之一
LIST_WIDTH_CAP = 520
# 索引精化写卡牌/武将语料，有效性判定写攻略/配队语料（文件名与判定服务同源）
REFINED_CORPUS_FILES = ("武将RAG语料.json", "卡牌RAG语料.json")
# 语料组序 ↔ 写它的页内工作台（key 与显示名）
_PAGE_KEYS = ("refinement", "validity")
_WRITTEN_BY = ("索引精化", "有效性判定")
# 只以独立窗口打开的工作台：索引精化不再嵌进右侧工作区——右上角按钮与本周待办条的
# 「去精化 / 去复核」都开独立窗口，入口不同不会一个嵌在右侧、一个弹出来
WINDOW_ONLY_KEYS = frozenset({"refinement"})


def corpus_stamp(corpus_dir: Path, names: tuple[str, ...]) -> tuple[float, ...]:
    """语料文件的修改时间快照（不存在的按 0）：判断本次是否真的有写盘。"""
    return tuple(path.stat().st_mtime if (path := corpus_dir / name).exists() else 0.0
                 for name in names)


class _WorkbenchPage(QWidget):
    """页内工作区的页容器：把工作台铺满自己，但从不小于工作台的最小尺寸。

    故意不用布局：工作台的布局含按宽度折行的控件，滚动区会据其 heightForWidth 把高度
    顶到内容偏好（上千像素），最大化窗口里也出纵向滚动条。手工定尺寸后滚动区只认最小
    尺寸——视口够大就铺满，不够才出滚动条。位置也在这里定：嵌入的 QDialog 每次显示都会
    把自己居中摆放，没有布局把它摆回来，每次铺开都钉回左上角。
    """

    def __init__(self, widget: QWidget, parent=None) -> None:
        super().__init__(parent)
        self.widget: QWidget | None = None
        self.attach(widget)

    def attach(self, widget: QWidget) -> None:
        """把工作台放进页容器（setParent 顺带清掉窗口标志），并按当前大小铺开。"""
        self.widget = widget
        widget.setParent(self)
        widget.installEventFilter(self)
        widget.show()
        self._fit()

    def detach(self, widget: QWidget) -> None:
        widget.removeEventFilter(self)
        widget.setParent(None)
        self.widget = None

    def minimumSizeHint(self) -> QSize:
        return self.widget.minimumSizeHint() if self.widget else QSize(0, 0)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit()

    def showEvent(self, event) -> None:
        # 工作区在页隐藏期间进入时，工作台的显示事件推迟到本页显示时才发（子控件先于本页），
        # 它借那一刻把自己居中：这里再铺一次，钉回原点
        super().showEvent(event)
        self._fit()

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.LayoutRequest:
            self._fit()  # 工作台的最小尺寸变了：重新铺开并告知滚动区
            self.updateGeometry()
        return super().eventFilter(watched, event)

    def _fit(self) -> None:
        if self.widget is None:
            return
        hint = self.widget.minimumSizeHint()
        self.widget.move(0, 0)
        self.widget.resize(max(self.width(), hint.width()), max(self.height(), hint.height()))


class _Page:
    """一个页内工作区的承载记录：工作台本体 + 页容器（+ 滚动区）+ 创建时的快照依据。"""

    def __init__(self, key: str, name: str, widget: QDialog, parent: QWidget) -> None:
        self.key, self.name, self.widget = key, name, widget
        self.host = _WorkbenchPage(widget)  # 内部 setParent 清掉窗口标志：对话框从此是子控件
        self.scroll = QScrollArea(parent)
        self.scroll.setWidgetResizable(True)
        self.scroll.setFrameShape(QFrame.Shape.NoFrame)
        self.scroll.setWidget(self.host)
        self.zoomed = False
        self.shown = False
        self.stamp: tuple[float, ...] = ()  # 精化页：创建时精化语料的修改时间
        self.hits: list[dict] = []          # 精化页：创建时审计给出的时效命中


class MaintenanceWorkbenchHost(QObject):
    """索引精化 / 有效性判定两个页内工作台的承载者（实例复用、放大、离开、语料监听）。"""

    corpus_changed = Signal(str)  # 语料目录有写盘：写盘的工作台名；外部改动为空串
    page_changed = Signal()       # 显示中的工作台或其放大状态变了
    prejudge_requested = Signal(str)  # 判定页请求 AI 预判（语料类型），脚本由面板执行

    def __init__(self, root: Path, workspace: MaintenanceWorkspace, parent=None) -> None:
        super().__init__(parent)
        self._root = Path(root)
        self._corpus_dir = self._root / "data" / "rag_corpus"
        self._workspace = workspace
        self._pages: dict[str, _Page] = {}
        self._enabled = True
        self._stamp = self._snapshot()
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(WATCH_DEBOUNCE_MS)
        self._debounce.timeout.connect(self._report_corpus_change)
        self._watcher = QFileSystemWatcher(self)
        self._watch()
        self._watcher.directoryChanged.connect(lambda _path: self._debounce.start())
        self._workspace.stack.currentChanged.connect(lambda _index: self.page_changed.emit())

    # ---------------------------------------------------------------
    # 入口
    # ---------------------------------------------------------------
    def open_refinement(self, review_hits: list[dict] | None, review_focus: str = "") -> None:
        """进入索引精化；review_level（skill/hero/card）非空时进「待复核」范围并定位到该类首条。"""
        self._collect_zoom("refinement")
        page = self._pages.get("refinement")
        hits = list(review_hits or [])
        if page and not page.widget.task_block_reason() and self._snapshot_stale(page, hits):
            # 快照过期（语料在别处被改写、审计出现页面不知道的时效命中）：重建实例。
            # 有未保存修改 / 建议进行中时不动它——那正是用户要回来处理的内容
            self._drop(page)
            page = None
        reused = page is not None
        if page is None:
            page = self._create("refinement", _WRITTEN_BY[0], lambda: IndexRefinementDialog(
                self._corpus_dir, review_hits=hits, review_focus=review_focus))
            page.widget.corpus_written.connect(lambda p=page: self._note_written(p))
            page.stamp, page.hits = self._refined_stamp(), hits
        self._enter(page)
        if reused and review_focus and not page.widget.task_block_reason():
            # 在已打开的页面里定位，不为「去复核」另起一个新页面
            page.widget.show_review(review_focus)

    def open_validity(self, kind: str) -> None:
        """进入语料有效性判定（语料类型由入口决定）；每次进入重读快照。"""
        self._collect_zoom("validity")
        page = self._pages.get("validity")
        if page is None:
            page = self._create("validity", _WRITTEN_BY[1], lambda: CorpusValidityDialog(self._root, kind=kind))
            page.widget.prejudge_requested.connect(self.prejudge_requested)
        page.widget.show_kind(kind)
        self._enter(page)

    def refresh_validity(self) -> None:
        """AI 预判结束：判定页重读快照（预判结论挂在武将行上），保持当前选中。"""
        page = self._pages.get("validity")
        if page:
            page.widget.reload()

    def toggle_zoom(self) -> None:
        """「放大工作区 / 还原工作区」。"""
        page = self._current()
        if page is None:
            return
        if page.zoomed:
            self._unzoom(page)
        else:
            self._zoom(page)
        self.page_changed.emit()

    def state(self) -> tuple[str, bool]:
        """(显示中的工作台名, 是否放大)；没有显示中的工作台时名为空串。"""
        page = self._current()
        return (page.name, page.zoomed) if page else ("", False)

    def can_embed(self) -> bool:
        """显示中的工作台能否以页内形态显示（「放大 / 还原」只对它有意义）。"""
        page = self._current()
        return page is not None and page.key not in WINDOW_ONLY_KEYS

    def set_enabled(self, enabled: bool) -> None:
        """维护任务期间禁用页内工作台（与左栏一致）；任务期间的语料写盘不当作工作台写盘。"""
        self._enabled = enabled
        for page in self._pages.values():
            page.widget.setEnabled(enabled)
        if enabled:
            self._stamp = self._snapshot()

    def task_block_reason(self) -> str:
        """启动重建任务前的拦截原因；空串表示不拦。"""
        page = self._pages.get("refinement")
        return page.widget.task_block_reason() if page else ""

    def invalidate(self) -> None:
        """语料任务结束：作废工作台快照（下次进入重建）。任务期间页面已禁用，不会有未保存修改。"""
        for page in list(self._pages.values()):
            self._drop(page)
        self._watch()  # 语料目录可能此刻才建出来

    def shutdown(self) -> None:
        """主窗口关闭：中止精化页在途的 LLM 建议（线程不能随窗口销毁），未保存的修改随之丢弃。"""
        page = self._pages.get("refinement")
        if page:
            page.widget.release_suggestions()

    # ---------------------------------------------------------------
    # 承载：进入 / 离开 / 放大
    # ---------------------------------------------------------------
    def _create(self, key: str, name: str, factory: Callable[[], QDialog]) -> _Page:
        page = _Page(key, name, factory(), self._workspace)
        page.widget.finished.connect(lambda _code, k=key: self._on_finished(k))
        page.widget.installEventFilter(self)
        self._pages[key] = page
        return page

    def _drop(self, page: _Page) -> None:
        self._pages.pop(page.key, None)
        self._embed(page)  # 放大中的先收回页容器，随页容器一并销毁
        self._workspace.hide_page(page.scroll, drop=True)
        page.scroll.deleteLater()

    def _enter(self, page: _Page) -> None:
        if page.zoomed:  # 放大窗口还开着：提到前面
            page.widget.show()
            page.widget.raise_()
            page.widget.activateWindow()
        elif self._fits(page):
            self._show(page, ratio=not page.shown)
        else:
            self._zoom(page)
        self.page_changed.emit()

    def _show(self, page: _Page, *, ratio: bool) -> None:
        """以页内形态显示；ratio 为真时按默认比例分配清单与编辑区（首次显示、放大还原时）。"""
        self._embed(page)
        self._workspace.show_page(page.scroll)
        page.widget.show()  # 上次「关闭」后被工作台自己藏起
        if ratio:
            page.shown = True
            QTimer.singleShot(0, lambda: self._apply_ratio(page))

    def _zoom(self, page: _Page) -> None:
        """放大：工作台离开页容器，以主窗口为父成为独立窗口；右侧回到进入前的对象面板。

        位置与大小跟主窗口走：主窗口最大化时它同样最大化，否则与主窗口同位同大小——
        铺满全屏会盖住别的窗口，也比用户习惯的主窗口大一圈。几何在 show() 之后设：
        QDialog 显示时会把自己摆到父窗口居中的位置。
        """
        page.zoomed = True
        self._workspace.hide_page(page.scroll)
        page.host.detach(page.widget)
        window = self._workspace.window()
        page.widget.setParent(window, Qt.WindowType.Window)
        maximized = window.isMaximized() or window.isFullScreen()
        page.widget.setWindowState(
            Qt.WindowState.WindowMaximized if maximized else Qt.WindowState.WindowNoState)
        page.widget.show()
        if not maximized:
            page.widget.setGeometry(window.geometry())

    def _embed(self, page: _Page) -> None:
        """收回页容器（setParent 清掉窗口标志，重新成为子控件）。"""
        page.zoomed = False
        page.host.attach(page.widget)

    def _unzoom(self, page: _Page) -> None:
        """放大窗口关闭或点「还原」：收回页容器；放得下回页内，放不下就停在进入前的对象面板。"""
        self._embed(page)
        if self._fits(page):
            self._show(page, ratio=True)

    def _on_finished(self, key: str) -> None:
        """工作台「关闭」/ 放大窗口的 × 与 Esc：页内形态即离开，放大形态收回（见 _unzoom）。"""
        page = self._pages.get(key)
        if page is None:  # 等待布局期间已被作废
            return
        if page.zoomed:
            self._unzoom(page)
        else:
            self._workspace.hide_page(page.scroll)
        self.page_changed.emit()

    def _fits(self, page: _Page) -> bool:
        """右侧工作区放得下工作台的最小宽度。只开独立窗口的工作台恒为放不下。"""
        return (page.key not in WINDOW_ONLY_KEYS
                and self._workspace.stack.width() >= page.widget.minimumSizeHint().width() + _SCROLL_SLACK)

    def _current(self) -> _Page | None:
        """显示中的工作台：放大中的优先，其次是右侧工作区正显示的那一个。"""
        current = self._workspace.stack.currentWidget()
        return (next((page for page in self._pages.values() if page.zoomed), None)
                or next((page for page in self._pages.values() if page.scroll is current), None))

    def _collect_zoom(self, keep: str = "") -> None:
        """把放大中的工作台收回页容器：放大窗口是非模态的，别的入口被再次触发时它可能还开着。

        keep 是正要再次进入的那一个：不收回它，由 _enter 提到前面——收回再弹出会让窗口
        回到主窗口的位置与大小，用户拖出来的窗口位置就丢了。
        """
        for key, page in self._pages.items():
            if page.zoomed and key != keep:
                self._embed(page)

    def _apply_ratio(self, page: _Page) -> None:
        """清单区默认约占三分之一（不小于其最小宽度，至多 520），其余给编辑 / 详情区。

        工作台原先固定 520px，窗口不够宽时编辑区只剩最小宽度；用户拖动后不再干预。
        要等布局完成才拿得到分割器的真实宽度，故由调用方延后一拍调用。
        """
        if self._pages.get(page.key) is not page:
            return
        splitter = page.widget._splitter
        width = splitter.width()
        if width <= 0:
            return
        left = min(LIST_WIDTH_CAP, max(splitter.widget(0).minimumSizeHint().width(), width // 3))
        splitter.setSizes([left, width - left])

    def eventFilter(self, watched: QObject, event: QEvent) -> bool:
        # 页内形态吞掉 Esc：工作台自己的 Esc = reject()，在搜索框里误按一下就离开页面；
        # 放大窗口里沿用对话框行为（Esc 关闭窗口，等同「还原」）
        if (event.type() == QEvent.Type.KeyPress and event.key() == Qt.Key.Key_Escape
                and not watched.isWindow()):
            return True
        return super().eventFilter(watched, event)

    # ---------------------------------------------------------------
    # 语料目录监听
    # ---------------------------------------------------------------
    def _watch(self) -> None:
        path = str(self._corpus_dir)
        # addPath 对「已在监听」的路径同样返回 False：先排除，别把重复挂载记成监听失败
        if (self._corpus_dir.is_dir() and path not in self._watcher.directories()
                and not self._watcher.addPath(path)):
            logger.warning("语料目录监听失败: %s", path)

    def _refined_stamp(self) -> tuple[float, ...]:
        return corpus_stamp(self._corpus_dir, REFINED_CORPUS_FILES)

    def _snapshot(self) -> tuple[tuple[float, ...], ...]:
        return (self._refined_stamp(), corpus_stamp(self._corpus_dir, tuple(CORPUS_FILES.values())))

    def _snapshot_stale(self, page: _Page, hits: list[dict]) -> bool:
        """精化页的创建依据是否已过期（页面自己写盘、自己复核掉的命中都不算，见 _note_written）。"""
        if page.stamp != self._refined_stamp():
            return True
        # 页面里复核过的块会从审计命中里退场（精化日期已不早于官方调整），这类消失不是新情况；
        # 新出现或内容变了的命中才是页面不知道的官方调整
        return any(hit not in page.hits for hit in hits)

    def _note_written(self, page: _Page) -> None:
        """精化页自己写盘：修改时间跟着走，下次进入不当成语料在别处被改写而重建实例
        （会话里其它块的 LLM 建议、筛选与选中只存在于这个实例里）。"""
        page.stamp = self._refined_stamp()

    def _report_corpus_change(self) -> None:
        """去抖到点：真有文件变了才上报；只有一组语料变了、且写它的那个工作台开着，才归到它名下。"""
        if not self._enabled:
            return  # 维护任务期间的写盘由任务收尾统一反馈
        stamp = self._snapshot()
        changed = [index for index, (old, new) in enumerate(zip(self._stamp, stamp, strict=True))
                   if old != new]
        self._stamp = stamp
        if not changed:
            return
        named = ""
        if len(changed) == 1 and (page := self._pages.get(_PAGE_KEYS[changed[0]])) is not None:
            # 判定没改变检索版本戳（只是补了判定记录）时不必重建向量索引：刷新状态即可
            if changed[0] == 0 or page.widget.index_outdated:
                named = page.name
        self.corpus_changed.emit(named)
