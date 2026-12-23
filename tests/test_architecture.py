# -*- coding: utf-8 -*-
"""架构守护测试：分层禁令 / 循环依赖 / 类规模棘轮 / UI 数据 import 白名单 /
跨层直连禁令 / 文件行数棘轮。

全部基于 stdlib AST 静态分析，不 import 项目代码，无 Qt 依赖，可无头运行。
预算/白名单只许收紧（缩小），放宽必须在 PR 说明里给出理由。
"""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "src"

# ---------------------------------------------------------------------------
# 底层包禁止向上依赖：ui 是最顶层，任何非 ui/main/scripts 的包不得反向 import ui。
# （main.py 是入口；scripts 允许 import ui：capture_ui_baselines 等基线工具驱动真实窗口。）
# ---------------------------------------------------------------------------
UI_IMPORTERS_ALLOWED = {"ui", "scripts", "main.py"}


def _iter_py_files() -> list[Path]:
    return [p for p in SRC.rglob("*.py") if "__pycache__" not in p.parts]


def _internal_imports(path: Path) -> set[str]:
    """解析文件运行期依赖的内部顶级包（src.data / src.ui / ...）。

    - 跳过 ``if TYPE_CHECKING:`` 块（仅类型检查用，非运行期依赖）；
    - 相对导入按文件所在包解析；
    - 函数内延迟导入也计入（运行期真实加载）。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: set[str] = set()

    def is_type_checking(node: ast.If) -> bool:
        test = node.test
        target = test.attr if isinstance(test, ast.Attribute) else (
            test.id if isinstance(test, ast.Name) else None)
        return target == "TYPE_CHECKING"

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and is_type_checking(node):
            return
        candidates: list[str] = []
        if isinstance(node, ast.Import):
            candidates = [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            if node.level == 0:
                base = (node.module or "").split(".") if node.module else []
            else:
                pkg_parts = list(path.parent.relative_to(ROOT).parts)
                base = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                base += (node.module or "").split(".") if node.module else []
            candidates = [".".join(base)] if base else []
            candidates += [".".join(base + [alias.name]) for alias in node.names]
        for cand in candidates:
            parts = cand.split(".")
            if len(parts) >= 2 and parts[0] == "src":
                found.add(parts[1])
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def test_no_upward_layer_dependency() -> None:
    offenders = []
    for py in _iter_py_files():
        top = py.relative_to(SRC).parts[0]
        if top in UI_IMPORTERS_ALLOWED:
            continue
        for dst in _internal_imports(py):
            if dst == "ui":
                offenders.append(f"{py.relative_to(ROOT)} -> src.ui")
            elif top == "config" and dst != "config":
                # config 为最底层：除 stdlib 外只准 import 本包（原子写盘等
                # 公用工具住 src.config.atomic_write；曾以函数内导入反向依赖
                # data.json_repository，本遍历含函数体内 import，后门同样拦截）
                offenders.append(f"{py.relative_to(ROOT)} -> src.{dst}")
    assert not offenders, (
        "底层包不得 import ui（唯一入口是 main.py）；"
        "config 为最底层，不得 import 其他项目包：\n" + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# 循环依赖：运行期 import 图中不允许出现任何强连通分量（SCC）。
#
# 历史：审计 F3 的循环簇（manager <-> json_repository/三个 manager，根因是
# DataIssue/DataFacade 放置在 manager.py）已随 issues.py / facade.py 拆分修复；
# scripts.sync_rule_stats <-> scripts.audit_rule_doc 互引环已随快照读写下沉
# rule_doc_snapshot.py 消除。白名单保持为空：发现任何循环一律直接修复。
# 2026-09 审计 C1：manager.py 的 TYPE_CHECKING 反向导入三个子 Manager 构成
# 类型级环（运行期不可见，上面的运行期 SCC 检测漏掉），随
# apply_incremental_update 迁 facade.py 消解；守护同步扩展到类型边
# （test_no_type_level_import_cycles）。
# ---------------------------------------------------------------------------
ALLOWED_CYCLES: list[frozenset[str]] = []


def _module_modules() -> dict[str, Path]:
    """dotted 模块名 -> 文件路径（含包 __init__.py）。

    键与 import 语句同命名空间（"src.x.y"，相对项目根）——此前误用
    ROOT.parent 前缀导致绝对导入永远解析不到，SCC 检测在空图上空转。
    """
    modules: dict[str, Path] = {}
    for py in _iter_py_files():
        rel = py.relative_to(ROOT).with_suffix("")
        parts = list(rel.parts)
        if parts[-1] == "__init__":
            parts = parts[:-1]
        modules[".".join(parts)] = py
    return modules


def _module_edges(include_type_checking: bool = False) -> dict[str, set[str]]:
    """模块级 import 边（含函数内延迟导入）。

    默认跳过 ``if TYPE_CHECKING:`` 块（仅类型检查用，非运行期依赖）；
    include_type_checking=True 时计入——类型级依赖同样不得成环
    （基类模块不得反向知晓子类），见 test_no_type_level_import_cycles。
    """
    modules = _module_modules()
    edges: dict[str, set[str]] = {m: set() for m in modules}

    def deepest_module(dotted: str) -> str | None:
        parts = dotted.split(".")
        while parts:
            if ".".join(parts) in modules:
                return ".".join(parts)
            parts.pop()
        return None

    for mod, path in modules.items():
        tree = ast.parse(path.read_text(encoding="utf-8"))

        def is_type_checking(node: ast.If) -> bool:
            test = node.test
            target = test.attr if isinstance(test, ast.Attribute) else (
                test.id if isinstance(test, ast.Name) else None)
            return target == "TYPE_CHECKING"

        def visit(node: ast.AST) -> None:
            if isinstance(node, ast.If) and is_type_checking(node) and not include_type_checking:
                return
            targets: list[str] = []
            if isinstance(node, ast.Import):
                targets = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom):
                if node.level == 0:
                    base = (node.module or "").split(".") if node.module else []
                else:
                    pkg_parts = list(path.parent.relative_to(ROOT).parts)
                    base = pkg_parts[: len(pkg_parts) - (node.level - 1)]
                    base += (node.module or "").split(".") if node.module else []
                targets = [".".join(base)] if base else []
                targets += [".".join(base + [alias.name]) for alias in node.names]
            for cand in targets:
                resolved = deepest_module(cand)
                if resolved and resolved != mod:
                    edges[mod].add(resolved)
            for child in ast.iter_child_nodes(node):
                visit(child)

        visit(tree)
    return edges


def _strongly_connected_components(edges: dict[str, set[str]]) -> list[set[str]]:
    """Kosaraju SCC。"""
    nodes = list(edges)
    visited: set[str] = set()
    order: list[str] = []

    def dfs1(u: str) -> None:
        stack = [(u, iter(edges[u]))]
        visited.add(u)
        while stack:
            node, it = stack[-1]
            advanced = False
            for v in it:
                if v not in visited:
                    visited.add(v)
                    stack.append((v, iter(edges[v])))
                    advanced = True
                    break
            if not advanced:
                order.append(stack.pop()[0])

    for n in nodes:
        if n not in visited:
            dfs1(n)

    reverse: dict[str, set[str]] = {n: set() for n in nodes}
    for u, vs in edges.items():
        for v in vs:
            reverse[v].add(u)

    components: list[set[str]] = []
    assigned: set[str] = set()

    def dfs2(root: str) -> set[str]:
        comp = {root}
        assigned.add(root)
        stack = [root]
        while stack:
            u = stack.pop()
            for v in reverse[u]:
                if v not in assigned:
                    assigned.add(v)
                    comp.add(v)
                    stack.append(v)
        return comp

    for n in reversed(order):
        if n not in assigned:
            components.append(dfs2(n))
    return components


def test_no_new_import_cycles() -> None:
    edges = _module_edges()
    cycles = [c for c in _strongly_connected_components(edges) if len(c) > 1]
    unexpected = [c for c in cycles if not any(c <= allowed for allowed in ALLOWED_CYCLES)]
    assert not unexpected, (
        "发现白名单之外的循环依赖（修复而非加白名单）：\n"
        + "\n".join("  {" + ", ".join(sorted(c)) + "}" for c in unexpected)
    )
    # 白名单簇若变小（成员退出循环），说明 F3 部分修复——同步收缩白名单
    shrunk = [c for c in cycles if any(c < allowed for allowed in ALLOWED_CYCLES)]
    assert not shrunk, (
        "已知循环簇缺少以下成员（很好，说明 F3 部分修复）——请同步收缩白名单：\n"
        + "\n".join("  {" + ", ".join(sorted(c)) + "}" for c in shrunk)
    )


def test_no_type_level_import_cycles() -> None:
    edges = _module_edges(include_type_checking=True)
    cycles = [c for c in _strongly_connected_components(edges) if len(c) > 1]
    assert not cycles, (
        "TYPE_CHECKING 类型级循环依赖（解法：搬函数/提取协议，而非加白名单）：\n"
        + "\n".join("  {" + ", ".join(sorted(c)) + "}" for c in cycles)
    )


# ---------------------------------------------------------------------------
# 类规模棘轮：单类直接方法数不得超过预算。预算 = 当前全仓最差值，
# 重构缩小后应下调预算；新增超过 DEFAULT_MAX_METHODS 的类会被拦下。
# ---------------------------------------------------------------------------
DEFAULT_MAX_METHODS = 40
CLASS_BUDGETS: dict[str, int] = {
    # IndexRefinementDialog 47 → 62：清单/编辑构建与纯渲染拆入
    # refinement_list_pane / refinement_editor_pane（审计 G4 切片 4.3，字段 34 → 12、
    # 文件 953 → 781 行）；方法数上涨全部来自 ~20 个单行 property 控件桥——
    # 为保持 151+ 处既有测试锚点名（dialog._table 等）不改动，编排留对话框经
    # property 读写 pane 控件。属机械膨胀非职责增加，后续测试锚点迁移后可回落。
    "ui/maintenance/index_refinement_dialog.py:IndexRefinementDialog": 69,  # 62 → 63：_apply_focus_query（P1-1 i）；63 → 64：_goto_next_focus（P1-1 ii 下一条导航）；64 → 66：进度小窗取消善后与关闭收口（P1-2 _cancel_suggest/_close_suggest_progress）；搜索词导航两方法（_apply_focus_query/_goto_next_focus）由「待复核」范围的 _goto_next_stale/_confirm_still_valid 顶替，预算持平；66 → 67：task_block_reason（精化页改为页内工作区后与重建任务并存，宿主启动任务前询问拦截原因，承载逻辑全在 maintenance_workbench_host）；67 → 68：release_suggestions（主窗口关闭时中止在途的 LLM 建议并释放生成器——线程不能随窗口销毁；关闭前的确认在宿主面板 confirm_close）；68 → 69：show_review（已打开的精化页里切到「待复核」并定位——「去复核」不再为定位重建实例，构造时的定位与宿主的定位共用一段）
    "ui/recommendation/recommendation_panel.py:RecommendationPanel": 41,
    # EmulatorConfigCoordinator 40 → 42：官方 PC 客户端直连（2026-10-25）——
    # is_pc_client property 与 refresh_pc_windows 枚举封装两个薄方法，职责
    # 仍为配置协调（UI 不直连 capture 层的架构转出口），无拆分必要
    # 42 → 43：连接类别单选切换（2026-10-26）——switch_connection_mode
    # 品牌记忆/恢复编排单方法
    # 43 → 45：探测结果品牌校验（2026-10-26）——_on_device_refresh_failed
    # 槽与 _discard_stale_refresh 补发两方法堵跨品牌切换竞态（过期结果
    # 覆盖当前品牌列表），接收后台结果的编排职责内聚
    "business/emulator/emulator_config_coordinator.py:EmulatorConfigCoordinator": 45,
    # EmulatorDevicePage 41：连接类别单选切换（2026-10-26）新增 _on_mode_activated
    # 入册（40 基线 + 双形态/单选接线），页面装配职责内聚
    "ui/configuration/emulator_device_page.py:EmulatorDevicePage": 41,
}


def _method_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for py in _iter_py_files():
        rel = py.relative_to(SRC).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if isinstance(node, ast.ClassDef):
                methods = sum(
                    1 for child in node.body
                    if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef))
                )
                counts[f"{rel}:{node.name}"] = methods
    return counts


def test_class_method_count_within_budget() -> None:
    offenders = []
    for key, count in _method_counts().items():
        budget = CLASS_BUDGETS.get(key, DEFAULT_MAX_METHODS)
        if count > budget:
            offenders.append(f"{key}: {count} > 预算 {budget}")
    assert not offenders, (
        "类方法数超出预算（重构缩小后请同步下调预算；放宽预算需在 PR 说明理由）：\n"
        + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# 类字段数棘轮：类体直属方法内 self.X 赋值的去重属性名数不得超过预算。
# 口径与 _method_counts 一致（仅直属成员，不含嵌套作用域）——pydantic/enum/
# dataclass 值对象走类级注解，天然计 0，无需豁免。2026-09-30 实测 236 类：
# 9 类超 30，次高 25，阈值切在干净带上。种子 = 当前实测值，只许收紧；
# 字段归组为状态对象是首选解法。
# ---------------------------------------------------------------------------
DEFAULT_MAX_FIELDS = 30
CLASS_FIELD_BUDGETS: dict[str, int] = {
    # RecommendationPanel 44 → 35：配队横条拆 combo_strip.py、捕获流抽
    # shared/capture_flow.py（审计 G5 切片 4.4a/4.4b）
    "ui/recommendation/recommendation_panel.py:RecommendationPanel": 35,
    # 41 → 34：实战配队条收敛复用 ComboStrip（第 13 批二轮 P3-3）——删
    # _matched_combos/_combo_title/_combo_manage_btn/_combo_toggle_btn/
    # _combo_chips_container/_combo_chip_flow/_combo_chips_collapsed 七字段
    "ui/match/peak_select_panel.py:PeakSelectPanel": 34,
    # RuleDocPanel 36 → 26：四页签拆入 rule_doc/ 子包（第二轮第 15 批审查），
    # 26 低于默认预算 30，条目出表
    "ui/match/match_guide_panel.py:MatchGuidePanel": 34,
    # index_refinement_dialog 34 → 12：清单/编辑控件拆入两个 pane（审计 G4 切片 4.3），
    # 12 低于默认预算 30，条目出表
    # MainWindow 33 → 34：对话框开启器编排以 self._dialogs 组合字段接入（审计 G1 切片
    # 4.2a）——以 1 个组合字段置换 16 个对话框/采集方法（方法数 49 → 33 出表），
    # 属结构性放宽，后续拆分状态条 chips 时可回落；
    # 34 → 35：状态栏数据新鲜度芯片挂载（self._freshness_chip，2026-10）
    "ui/app/main_window.py:MainWindow": 35,
    "ui/recommendation/hero_card_widget.py:HeroCardWidget": 32,
}


def _field_counts() -> dict[str, int]:
    counts: dict[str, int] = {}
    for py in _iter_py_files():
        rel = py.relative_to(SRC).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.ClassDef):
                continue
            fields: set[str] = set()
            for child in node.body:  # 仅直属成员，与 _method_counts 同口径
                if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    for st in ast.walk(child):
                        targets = st.targets if isinstance(st, ast.Assign) else (
                            [st.target] if isinstance(st, ast.AnnAssign) else [])
                        for t in targets:
                            if (isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name)
                                    and t.value.id == "self"):
                                fields.add(t.attr)
            counts[f"{rel}:{node.name}"] = len(fields)
    return counts


def test_class_field_count_within_budget() -> None:
    offenders = []
    for key, count in _field_counts().items():
        budget = CLASS_FIELD_BUDGETS.get(key, DEFAULT_MAX_FIELDS)
        if count > budget:
            offenders.append(f"{key}: {count} > 预算 {budget}")
    assert not offenders, (
        "类字段数超出预算（字段归组为状态对象是首选解法；预算只许收紧）：\n"
        + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# UI 禁止构造数据层仓储/Manager：持久化对象的装配只属于组合根（app_services）
# 与业务层工厂（maintenance_repositories.build 等）。名单由 src/data(+business)
# 对持久化基类的继承闭包动态生成，不依赖命名约定——值对象（pydantic/enum/
# dataclass）与模块级函数天然不在列。守卫落地前 UI 命中 7 处，落地后应为 0。
# ---------------------------------------------------------------------------
COMPOSITION_ROOTS = {"src/ui/app/app_services.py"}
PERSISTENCE_ROOTS = {"DataManager", "JsonRepository", "DataFacade"}


def _base_names(node: ast.ClassDef) -> list[str]:
    """提取基类名；泛型下标（DataManager[Hero]，5 个 Manager 均此写法）解包为 DataManager。"""
    names: list[str] = []
    for base in node.bases:
        if isinstance(base, ast.Name):
            names.append(base.id)
        elif isinstance(base, ast.Attribute):
            names.append(base.attr)
        elif isinstance(base, ast.Subscript):
            value = base.value
            if isinstance(value, ast.Name):
                names.append(value.id)
            elif isinstance(value, ast.Attribute):
                names.append(value.attr)
    return names


def _class_table() -> dict[str, dict]:
    """src/data 与 src/business 的类 -> {file, bases, dataclass}。"""
    table: dict[str, dict] = {}
    for pkg in ("data", "business"):
        for py in (SRC / pkg).rglob("*.py"):
            if "__pycache__" in py.parts:
                continue
            tree = ast.parse(py.read_text(encoding="utf-8"))
            for node in ast.walk(tree):
                if isinstance(node, ast.ClassDef):
                    table[node.name] = {
                        "file": py.relative_to(ROOT).as_posix(),
                        "bases": _base_names(node),
                        "dataclass": any(
                            (isinstance(d, ast.Name) and d.id == "dataclass")
                            or (isinstance(d, ast.Call) and isinstance(d.func, ast.Name) and d.func.id == "dataclass")
                            or (isinstance(d, ast.Attribute) and d.attr == "dataclass")
                            for d in node.decorator_list
                        ),
                    }
    return table


def _persistence_classes(table: dict[str, dict]) -> set[str]:
    """继承闭包：所有（传递地）可达持久化根的类名。"""
    resolved: set[str] = set()

    def reaches(name: str, seen: frozenset) -> bool:
        if name in resolved:
            return True
        if name in seen or name not in table:
            return False
        if name in PERSISTENCE_ROOTS:
            resolved.add(name)
            return True
        if any(reaches(base, seen | {name}) for base in table[name]["bases"]):
            resolved.add(name)
            return True
        return False

    for name in table:
        reaches(name, frozenset())
    return resolved


def test_ui_must_not_construct_data_layer() -> None:
    table = _class_table()
    repos = _persistence_classes(table)
    offenders = []
    for py in (SRC / "ui").rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        rel = py.relative_to(ROOT).as_posix()
        if rel in COMPOSITION_ROOTS:
            continue
        tree = ast.parse(py.read_text(encoding="utf-8"))
        local_classes = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call):
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else (
                func.attr if isinstance(func, ast.Attribute) else None)
            if name in repos and name not in local_classes:
                offenders.append(f"{rel}:{node.lineno}  {name}()")
    assert not offenders, (
        "UI 直接构造数据层仓储/Manager（装配只属于组合根 app_services 或业务层工厂）：\n"
        + "\n".join(f"  {o}" for o in offenders)
    )


def test_data_layer_classes_are_classified() -> None:
    """tripwire：src/data 新类必须归类为持久化闭包后代 / pydantic / enum / dataclass。

    从零手写、不继承任何现有基类的新存储类会让本测试变红——此时应继承
    DataManager/JsonRepository 复用原子写与文件锁，或在该 PR 中说明理由并
    显式扩充 PERSISTENCE_ROOTS。
    """
    table = _class_table()
    repos = _persistence_classes(table)
    unclassified = []
    for name, info in table.items():
        if not info["file"].startswith("src/data/"):
            continue
        if name in repos:
            continue
        bases = info["bases"]
        if "BaseModel" in bases or any("Enum" in b for b in bases) or info["dataclass"]:
            continue
        unclassified.append(f"{info['file']}  {name}")
    assert not unclassified, (
        "src/data 出现既非仓储后代也非值对象（pydantic/enum/dataclass）的新类：\n"
        + "\n".join(f"  {u}" for u in unclassified)
        + "\n新持久化类应继承 DataManager/JsonRepository；确需新根请在 PR 说明并扩充 PERSISTENCE_ROOTS"
    )


# ---------------------------------------------------------------------------
# UI 对数据层的 import 白名单：运行期只许消费值对象（pydantic/enum/dataclass）
# 与下列显式白名单符号；仓储/Manager 类一律由组合根（app_services）注入——
# 构造禁令见 test_ui_must_not_construct_data_layer，本条管住 import 层面。
# 棘轮哲学同上：白名单只许收紧，放宽必须在 PR 说明理由。
# ---------------------------------------------------------------------------
ALLOWED_DATA_CONSTANTS = {
    "EFFECT_STATUSES",        # 卡牌图鉴：效果状态词汇（UI 表单选项与入库校验同源）
    "FIELD_TYPES",            # 卡牌图鉴：字段类型词汇
    "SPECIAL_CATEGORIES",     # 专属牌：类别词汇
    "VALID_POINTS",           # 牌点维护：合法点数
    "VALID_SUITS",            # 牌点维护：合法花色
    "VALID_SUBTYPES",         # 装备属性：合法子类型
    "MAX_GUIDE_TEXT_LENGTH",  # 攻略文本长度上限（与模型约束同源）
}
ALLOWED_DATA_FUNCTIONS = {
    # 评分→相性评级映射：SynergyScore 模型校验器同源（data/models.py），
    # 搬出 data 会制造反向依赖，故白名单放行 UI 展示共用。
    "synergy_rating_for_score",
    # 相性落后判定（synergy_manager.py）：无状态纯函数，与 SynergyScore/
    # Hero 时间戳语义内聚，SynergyManager.list_outdated_synergies 与相性
    # 指定配对计算对话框共用同一判定事实源，搬出 data 会造成 manager 反向依赖。
    "is_synergy_outdated",
    # 原子写盘基元（json_repository.py）：无状态底层 IO 工具、非仓储/读函数，
    # 值对象同地位；UI 写配置文件（白名单覆盖、势力配色等）直接使用，
    # 注入反而造转发壳。atomic_write_text：faction_color_dialog 配色文件
    # 原子化接入（config/ 无备份链，半截 JSON 会静默丢用户配色）。
    "atomic_write_json",
    "atomic_write_text",
}


def _runtime_imports_from(path: Path, prefixes: tuple[str, ...]) -> list[tuple[str, str, int]]:
    """ui 文件运行期对指定前缀模块的 (模块, 符号, 行号) 清单。

    - 跳过 ``if TYPE_CHECKING:`` 块（与 _internal_imports 同语义）；
    - 函数内延迟导入计入（运行期真实加载）；
    - ``import a.b`` 形式以空符号记录（无符号可用，按模块判定）。
    """

    def is_type_checking(node: ast.If) -> bool:
        test = node.test
        target = test.attr if isinstance(test, ast.Attribute) else (
            test.id if isinstance(test, ast.Name) else None)
        return target == "TYPE_CHECKING"

    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[tuple[str, str, int]] = []

    def visit(node: ast.AST) -> None:
        if isinstance(node, ast.If) and is_type_checking(node):
            return
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            if node.module.startswith(prefixes):
                for alias in node.names:
                    found.append((node.module, alias.name, node.lineno))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name.startswith(prefixes):
                    found.append((alias.name, "", node.lineno))
        for child in ast.iter_child_nodes(node):
            visit(child)

    visit(tree)
    return found


def _is_value_object(table: dict[str, dict], symbol: str) -> bool:
    info = table.get(symbol)
    if not info or not info["file"].startswith("src/data/"):
        return False
    bases = info["bases"]
    return "BaseModel" in bases or any("Enum" in b for b in bases) or info["dataclass"]


def test_ui_data_import_allowlist() -> None:
    table = _class_table()
    repos = _persistence_classes(table)
    offenders = []
    for py in (SRC / "ui").rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        rel = py.relative_to(ROOT).as_posix()
        if rel in COMPOSITION_ROOTS:
            continue
        for module, symbol, lineno in _runtime_imports_from(py, ("src.data",)):
            if symbol in repos:
                offenders.append(
                    f"{rel}:{lineno}  {module} :: {symbol}（仓储/Manager 由组合根注入，不 import）")
                continue
            if _is_value_object(table, symbol):
                continue
            if symbol in ALLOWED_DATA_CONSTANTS:
                continue
            if symbol and symbol in ALLOWED_DATA_FUNCTIONS:
                continue
            offenders.append(f"{rel}:{lineno}  {module} :: {symbol or '(模块级 import)'}")
    assert not offenders, (
        "UI 运行期 import 了数据层非白名单符号（值对象/词汇常量除外；"
        "仓储与读函数经组合根或业务服务注入）：\n"
        + "\n".join(f"  {o}" for o in offenders)
    )


# ---------------------------------------------------------------------------
# UI 禁止直连基础设施层（ocr/scraper/capture）：跨层能力经 business 服务或
# 组合根注入。豁免须逐条写明理由；新豁免默认拒绝。
# ---------------------------------------------------------------------------
INFRA_IMPORT_EXCEPTIONS = {
    # ROI 版位定义是 UI 编辑、OCR 消费的同一份共享契约（拆出反而造两处真相）
    ("src/ui/configuration/roi_selector.py", "src.ocr.roi_config"),
}


def test_ui_must_not_import_infra() -> None:
    offenders = []
    for py in (SRC / "ui").rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        rel = py.relative_to(ROOT).as_posix()
        for module, _symbol, lineno in _runtime_imports_from(py, ("src.ocr", "src.scraper", "src.capture")):
            if (rel, module) in INFRA_IMPORT_EXCEPTIONS:
                continue
            offenders.append(f"{rel}:{lineno}  {module}")
    assert not offenders, (
        "UI 直连基础设施层（经 business 服务或组合根注入；豁免须在 INFRA_IMPORT_EXCEPTIONS 说明理由）：\n"
        + "\n".join(f"  {o}" for o in offenders)
    )


# ---------------------------------------------------------------------------
# scraper 直接构造 data 持久化类的棘轮：scraper/ai 是无组合根的 CLI 批处理
# 进程入口，断点续传读侧直接构造 Manager 属成文豁免——注入式改造对独立进程
# 收益不成立（2026-09 审计 C2 决策）。清单只许收紧；新增第 4 处构造必须先
# 在本清单写明理由。
# ---------------------------------------------------------------------------
SCRAPER_MANAGER_CONSTRUCTIONS: dict[tuple[str, str], int] = {
    ("src/scraper/ai/batch.py", "SynergyManager"): 1,
    ("src/scraper/ai/batch.py", "GuideManager"): 1,
    ("src/scraper/ai/utils.py", "HeroManager"): 1,
}


def test_scraper_manager_construction_ratchet() -> None:
    repos = _persistence_classes(_class_table())
    found: dict[tuple[str, str], int] = {}
    for py in (SRC / "scraper").rglob("*.py"):
        if "__pycache__" in py.parts:
            continue
        rel = py.relative_to(ROOT).as_posix()
        tree = ast.parse(py.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name):
                continue
            if node.func.id in repos:
                found[(rel, node.func.id)] = found.get((rel, node.func.id), 0) + 1
    added = {k: v for k, v in found.items() if k not in SCRAPER_MANAGER_CONSTRUCTIONS}
    assert not added, (
        "scraper 新增直接构造 data 持久化类（CLI 入口豁免清单之外，须注入或在此成文理由）：\n"
        + "\n".join(f"  {k[0]}  {k[1]} x{v}" for k, v in added.items())
    )
    stale = {k for k in SCRAPER_MANAGER_CONSTRUCTIONS if k not in found}
    assert not stale, (
        "豁免清单存在已消失的构造点（很好，说明解耦有进展）——请同步收缩清单：\n"
        + "\n".join(f"  {k[0]}  {k[1]}" for k in stale)
    )


# ---------------------------------------------------------------------------
# 文件行数棘轮：观察名单内单文件行数不得超过预算（种子 = 当前实测值）。
# 与类方法数棘轮互补——拦住"往大文件继续堆代码"；重构缩小后应下调种子。
# recognizer.py 条目即绞杀者规则的机械化：只减不增，新特征一律进新模块。
# ---------------------------------------------------------------------------
FILE_LINE_BUDGETS: dict[str, int] = {
    # 819 → 552：对话框开启器与菜单构建拆出 dialog_coordinator.py / menu_builder.py
    # （审计 G1 切片 4.2a/4.2b，方法数 49 → 33）；552 → 557：资料库编辑入口
    # 接入 AI 生成忙碌守卫闭包（T1 运维加固，2026-10）；
    # 557 → 561：启动 2 分钟后自动公告检查接线（P1-4，2026-10）；
    # 561 → 575：状态栏第三枚数据新鲜度芯片挂载接线（芯片本体在
    # data_freshness_chip.py 自足，此处仅构造与两条信号回接）
    # 575 → 584：closeEvent 中止三个抓取子进程（VUL-B2-002）——QProcess 随父
    # 对象析构不杀子进程树，browser 模式会孤儿化 Edge/node 并锁住 edge_profile
    # 590 → 592：closeEvent 末尾补挂向导修复子进程终止（P2-2，第 12 批审查
    # 修复——修复子进程游离于 fetch 退出协议外，退出后会孤儿化继续写 data/）
    # 592 → 599：三面板装配共享捕获单飞锁（第 13 批审查 P1-1）——跨面板重叠
    # 请求曾因广播回调错配清空对局阵容，共享锁 + owner 校验封住该路径
    # 599 → 620：构造期模态框挂起机制（第一轮 P2-3 / 第 12 批 [P3-2]）——置顶
    # splash 会盖住 _load_data 构造期弹出的确认框，表现为启动假死；拆出
    # _handle_missing_references + showEvent 延迟补弹，窗口显示前零模态交互
    # 620 → 626：配队管理对话框增删改经面板 combos_edited 信号上行，主窗口
    # 桥接到 hero_browser.refresh_synergies（相性表此前无刷新钩子，改配队后
    # 要等切换武将才自愈；与 synergies_changed 分发同模式）
    # 626 → 630：公告横幅增加关闭按钮（连线 coordinator.dismiss_banner，
    # 重弹判定与指纹全部内聚在协调器，主窗口只增按钮装配）
    # 630 → 639：语料欠账跳转桥接 _goto_rag_maintenance（P0-2；芯片菜单行
    # 信号 → 切页知识库维护，切页回调自动 refresh，属组合根桥接既定模式）
    # 639 → 642：知识库横幅「去更新武将数据」桥接 announcement_coordinator.
    # open_announcement_dialog（更新入口只在主窗口，同属组合根桥接既定模式）
    # 642 → 646：状态栏维护任务胶囊桥接——面板 task_state_changed 接
    # set_maintenance_state、胶囊点击接 _goto_rag_maintenance（跨页可见任务进行中/
    # 失败，同属组合根桥接既定模式，胶囊本体在 status_chips）
    # 646 → 651：closeEvent 关闭前先问知识库维护页 confirm_close——任务进行中 /
    # 未保存的精化修改先确认，不同意则不关；确认文案与善后（中止任务、释放建议
    # 线程）都在面板，主窗口只多一次询问与一处 ignore
    "ui/app/main_window.py": 651,
    # 首启向导主体（spec_onboarding T4–T6 三段体检 + T9 一键修复接线）。
    # 546 为复核修复后实测值（EnvCheckWorker 引用 GC 窗口修复 + 深链协调器
    # 整只重建防端口倒退）；三段渲染/协调器/预热接线为单一对话框内聚职责，
    # 拆分只会制造参数众多的小模块，登记预算限制继续膨胀
    # 547 → 551：段 2 分辨率体检的 ROI 截图回调补 finish 收尾（VUL-B4-004）——
    # 向导不进入 ROI 编辑态，不释放槽位会让"连接并体检"第二次起静默失效
    # 551 → 552：多品牌连接——零实例文案按所选品牌展示（EMULATOR_LABELS
    # 经协调器转出口，UI 不直连 src.capture），单行替换
    # 552 → 560：shutdown_fix_task——应用退出时终止仍在运行的一键修复子进程
    # （P2-2，第 12 批审查修复；关向导不杀任务、退出才杀，语义与维护面板一致）
    # 560 → 563：_on_accepted 落 completed 标记（第 12 批 [P3-3]）——零步骤
    # 完成也兑现"完成后不再打扰"，否则下次启动重弹
    # 563 → 574：「重建索引」一键修复接入检索让路（retriever_lifecycle）——启动前关闭
    # 本进程占着的索引连接（否则子进程整目录删除失败）、收尾恢复；编排与判定在业务层
    "ui/app/onboarding_dialog.py": 574,
    # emulator_config_dialog.py（原 771）出表：拆出 emulator_device_page.py 与
    # emulator_recognition_page.py 后仅余 224 行页装配（审计 G2 切片 4.1a/4.1b）
    "ui/recommendation/recommendation_panel.py": 860,
    # 940 → 955：崩溃/启动失败码不再进业务回调——_on_finished 标记
    # _last_run_ok，audit/sync 回调侧短路（第 15 批审查 P2-1 修复）
    # 955 → 993：三处防御性修复（第二轮第 15 批移交项）——refresh_all 入口
    # 未应用勾选/确认值编辑确认框 + _unsaved_diff_edit_count、提案 approved
    # 全类型非空校验、_add_pending 写盘 OSError 兜底
    # 993 → 337：四页签（audit/diff/proposal/pending）+ 三个对话框拆入
    # rule_doc/ 子包（第二轮第 15 批审查 P2，页签行数见台账登记）
    # 337 → 356：双运行器互斥——external_busy_check 入口拦截、
    # is_script_running/set_scripts_enabled 公共方法（P1-3）
    # 356 → 374：元规则分诊接线——去掉 propose 的 --no-llm 硬编码、分诊/合入的
    # 业务失败码定制提示（3 通道不可用 / 2 前置校验未过）、focus_proposal 落点与
    # 完成回调按退出码区分"脚本失败"和"无新变更"（分诊本体在 rule_doc_triage_service）
    # 374 → 380：文档状态页空态「开始检查」接线——check_requested 接 refresh_all，
    # 走与「刷新状态」相同的串行检查；_run_script 返回是否已启动，入口被拦时
    # 就地撤回检查态（页签本体改动在 rule_doc/audit_tab.py）
    # 380 → 393：脚本结束信号接线——_on_finished 按结局四类（成功/提醒/失败/取消）
    # 给结论、结果条数据下沉 rule_doc/script_feedback、下一步意图经 host_action_requested
    # 上行宿主、cancel_script/running_task 供日志头部「取消」、页签角标「提案工作台（N）」；
    # 结局判定与结果文案本体在 maintenance_task_state / script_feedback；
    # 393 → 392：需留意的结论行统一为「⚠ + 原因」（不再拼「执行完成：」前缀），文案对齐需求 5.1
    # 392 → 402：脚本崩溃的退出码是 1，与「无基线」「检测到差异」等业务码撞码——按输出里的
    # 崩溃标记行识别并按失败收尾；哨兵说明改为按码取（合入 4/5、应用差异 3 同为「已写入但需留意」）；
    # 402 → 407：提案工作台的待处理数一变就同步页签角标与下一步建议（ProposalTab.pending_count_changed
    # → _on_pending_changed）——此前标题只在 refresh() 里写，分诊 / 审阅后不点「刷新状态」就一直是旧数字
    "ui/maintenance/rule_doc_panel.py": 407,
    # 953 → 781：清单/编辑构建与纯渲染拆入 refinement_list_pane / refinement_editor_pane
    # （审计 G4 切片 4.3；字段 34 → 12，方法数经 property 桥说明见 CLASS_BUDGETS 注释）
    # 790 → 806：构造加 focus_query 参数与 _apply_focus_query 定位（P1-1 审计
    # 时效跳转：切「全部」范围 + 预填搜索，复用既有搜索/选中链路）
    # 806 → 842：总览条加"过期复核 i/N [下一条]"导航行 + _goto_next_focus
    # 环形循环（P1-1 ii，复用 _apply_focus_query 定位原语与 _update_overview 刷新）
    # 842 → 899：批量建议进度小窗接线（P1-2）——创建/逐块喂进度/取消善后
    # _cancel_suggest 与三路径关闭收口 _close_suggest_progress、单块按钮文字反馈
    # 899 → 901：_apply_focus_query 高亮回写由 button(2) 魔法索引改按 scope 名
    # 取按钮（_scope_buttons 映射声明与存入，消除与范围按钮枚举顺序的隐性耦合）
    # 901 → 908：已取消那一轮的迟到结果接线（P2-9）——stray_result_ready 接到
    # _on_suggest_result(stray=True)：照常落块，但不进新一轮进度小窗、不回填编辑框
    # 908 → 962：精化时效复核改为「待复核」范围（替换 P1-1 搜索词导航）——
    # _goto_next_stale 可见清单内环形定位、_confirm_still_valid 确认仍有效，及该
    # 范围的总览进度/空态/按钮显隐；复核依据（原因横幅 + 前后文本差异）与说明列的
    # 格式化下沉 refinement_editor_pane / refinement_list_pane / refinement_vocab，
    # 这里只留编排
    # 962 → 976：单块建议补数据保护——与批量建议同款的脏确认（启动前确认 + 到达时
    # 比对启动快照，请求在途期间的新输入不被覆盖）；「确认仍有效」出现时与
    # 「保存当前」互换主次（一行委托，主次切换本体在 refinement_editor_pane）
    # 976 → 989：精化页改为页内工作区——分割器存为 _splitter（宿主按默认比例分配
    # 清单/编辑区）与 task_block_reason（未保存修改 / 建议进行中时拦下重建任务）；
    # 承载、放大还原、语料监听都在 maintenance_workbench_host；989 → 995：release_suggestions
    # （主窗口关闭时中止在途的 LLM 建议并释放生成器，由宿主经承载者调用）；
    # 995 → 1003：show_review（已打开的页面里切到「待复核」并定位，方法 68 → 69）；
    # 1003 → 1010：corpus_written 信号（四条写盘路径各发一次——宿主据此回写实例的修改时间
    # 快照，精化页自己保存后再次打开不再被重建；方法数不变）；
    # 1010 → 1015：「保存全部」当前块所在文件写失败时保留脏标记与当前块（此前照常清掉，编辑无声丢失）
    # 1015 → 1029：批量 LLM 建议失败可定位——失败块的行状态记「建议失败」、批量行加
    # 「重试失败项（N）」（_suggest_all 增 blocks 参数，复用同一条启动链），失败汇总由模态框
    # 改为提示条并补全部成功的汇总（方法数不变：重试按钮经 _list_pane 直连，不加 property 桥）
    "ui/maintenance/index_refinement_dialog.py": 1029,
    # 911 → 492：两刀绞杀——4.6a 名称证据解析与页面消歧出仓 name_resolution.py，
    # 4.6b 批量画布三函数出仓 batch_canvas.py（审计 G3）
    # 492 → 498：B1 修复批——team 徽记归一化失败后的主/复核引擎链式单条重试
    # （修批量乱码绕过单槽回退的旁路 + v6 书法体徽记弱项，重放实测救回 14/18 槽）
    # 498 → 519：B1 收尾批 d1a55e1（白名单简繁变体退役+预热残留修复）与
    # 6ea1866（兜底批次零产出短路）+21 行未同步预算，补登记恢复绿灯；
    # 519 → 493：P1-6 模板方法合并——recognize/_recognize_match_guide 双路径
    # 收口为 _recognize_page(image, plan)，批次 0 借出的 21 行净偿还
    "ocr/recognizer.py": 493,
    # 2026-10-26 对局攻略页锚点判定（437 → 700，超 500 行 tripwire 入册）：
    # 双锚点 AND + 期望位置校验三层漏斗（缓存复验/基准+参考缩放局部/全图粗扫
    # 兜底），动态背景漏检收口；锚点加载失败自动回退原有大模板漏斗
    # 700 → 716：模板写盘原子化（mkstemp+fsync+replace）+ 用户模板损坏
    # 回退随包模板（第 2 批审查 P2-1 修复，封堵写入中断致页面判定持续失效）
    # 716 → 734：锚点加载失败告警负面缓存（同一清单版本只告警一次，
    # 防回退态轮询每拍刷 WARNING 挤爆日志轮转，第 13 批审查 P2-1）
    # 734 → 750：A2 粗扫单档探测——完全非目标页由基准档一档粗扫判否，
    # 免去其余档位粗扫（实测拒识 50ms → ~13ms）
    "ocr/template_manager.py": 750,
    # 2026-10-05 修复批：补齐 load_issues 出口与工作区同步检查（491 → 568，
    # 补提交说明承诺而未实现的两项检查），超 500 行 tripwire 入册
    # 2026-10-05 运维收尾：AI_LOG_PATTERNS "401"→"HTTP 401" 精确匹配注释（568 → 570）
    # 2026-10-06 B1 引擎切换：paddle 环境检查重写为 onnxruntime/rapidocr 双套件
    # 版本+模型就位检查，新增「白名单」冲突重检组（570 → 610，设计文档 §十四）
    # 2026-10-11 ONNX 迁移 S4：新增「RAG索引」检查组（体积/孤立段/编码器三件套，
    # embedding_onnx_migration.md §S4）
    # 2026-10-13 首启向导 T1：check_environment 拆分 check_dev_toolchain/check_runtime_env
    # （向导只跑运行时子集）+ run_checks 增 checks 形参（spec_onboarding §3.3），675 → 682
    # 2026-10-24 多品牌连接：check_devices 读 EMULATOR_* 键（双键回退）+ 序列号
    # 正则纳入 emulator-<n> 形态 + 新增 check_adb_versions 版本一致性诊断
    # （PATH adb 与配置 adb 混版是连接漂移高发根因），682 → 716
    # 2026-11-05 第18批二轮 P1 修复：检查逻辑整体迁出至 business/diagnostics/
    # doctor_checks.py（scripts 顶层入口不再被 ui import），本文件只剩 CLI 壳
    "scripts/doctor.py": 45,
    # 2026-11-05 第18批二轮 P1 修复：自 scripts/doctor.py 迁入的检查逻辑
    # （Finding/12 组检查/CHECK_GROUPS/run_checks/render），716 → 683 为
    # main 与 argparse 装配留在 CLI 壳所致；纯搬移，职责单一（体检域）
    "business/diagnostics/doctor_checks.py": 683,
    # 2026-09-30 审计补种（种子 = 当前实测值，只许收紧）
    # 877 → 900：版本调整编辑对话框补未保存关闭确认（快照比对 + reject
    # 拦截，第 14 批审查 P2-1），长文本效果草稿不再被 Esc 静默丢弃
    # 900 → 906：效果区即时操作触发 _rebuild 重建前先收集普通字段编辑器
    # 当前值（第 14 批二轮审查移交 P2）——修复标记失效/新增记录静默丢弃
    # 未保存输入，且丢失对 dirty 关闭确认不可见
    # 906 → 913：四处写路径失败补 logger.warning（对齐 run_edit_dialog
    # 分级），保存/新增/修改/归档失败不再是无日志留痕的哑失败
    "ui/library/card_management_panel.py": 913,
    # hero_classification_panel.py（原 827）出表：三页签拆入
    # classification/（2026-11 自 library 迁入 maintenance）后仅余
    # 181 行装配壳（审计 G6 切片 4.5）
    # 699 → 742：公告翻页补拉（第一轮审查 P2-5 修复）——两次检查间新增
    # 超过单页 5 条的公告靠翻页补回，known_keys 整页已知即停 + 上限防失控
    # 742 → 750：更新候选接入武将粒度消费——公告已消费武将过滤 +
    # 本地未收录候选补官网 id（所见即所得指定采集）
    # 750 → 772：新增与调整章节统一常规武将名形态（STANDARD_HERO_NAME_RE，2-10 字
    # 中文/间隔号），调整块头非标准名（如活动武将「《三国》曹操/刘备」）与
    # 「（羁绊调整）」子块均关闭上一武将并整块跳过防串位/覆写，技能名行兼容单字技能名
    "scraper/official_source/announcement.py": 772,
    # 670 → 570：官方导入网关 official_import_gateway、图像保存调度
    # image_save_scheduler、OCR 协调器 ocr_task_coordinator 依次出仓（审计 G8）
    # 570 → 575：截图存盘失败补 warning 日志（修复批 2026-10-05，+1 行，留余量）
    # 575 → 479：P1-8 绞杀第三刀——连接域（配置热更/会话状态/连接编排）出仓
    # capture_connection.py；关停守卫 _closed 改用共享 OneShotToken（P0-3）
    # 479 → 499：emulator 域修复批——_reconnect_if_needed 统一手动/轮询
    # 重连编排（TD-A2-001：轮询自愈重连同步状态+热更 is_current 校验）与
    # capture_for_poll 等待上界 _POLL_CAPTURE_TIMEOUT_S（VUL-B3-002）
    # 499 → 506：_handle_capture_result 补终止信号保证（TD-A5-001）——目录
    # 不可写/执行器已关停/协调器已退役时改走 capture_failed，避免在途锁
    # 永不释放导致界面永久停在"正在截图"
    # 506 → 511：官方 PC 客户端直连（2026-10-25）——采集会话注解放宽为
    # AdbCapture | PcClientCapture 双形态 + 连接失败前缀按形态分立（PC 无 ADB 字样）
    # 511 → 520：bind_pc_window / connect_capture 门面透传（第 7 批审查 P3-4，
    # PC 多窗口实例快照入队）
    "business/emulator/capture_service.py": 520,
    # 官方 PC 客户端直连采集模块（2026-10-25 首次入册，544 行）：窗口枚举
    # （EnumWindows ctypes 签名声明块）+ WGC 会话 + BitBlt 兜底 + 黑帧检测
    # + 客户区裁剪单文件内聚——接口对齐 adb_screen.py（431 行）惯例，Win32
    # 签名声明与降级链拆出去只会制造跨文件状态传递，登记预算限制膨胀
    # 544 → 568：WGC 错误 attach 修复批（2026-10-26）——window_hwnd 定向
    #（标题子串匹配命中"名将杀 Agent"工具自身窗口）+ 帧尺寸对账防线
    # 568 → 577：颜色与裁剪修复（2026-10-26）——BGRA→RGB 通道反转（帧实为
    # Direct3D B8G8R8A8，此前按 RGBA 读致红蓝互换）+ 回退路径左阴影自校准
    # 577 → 599：Linux CI 兼容（2026-10-25）——模块级 WinDLL 加载加
    # sys.platform 守卫与 _NullWinDLL 占位（capture_connection 顶层 import
    # 要求跨平台可导入；占位哑函数按 Win32 失败语义返回 0，调用方既有
    # 容错分支照常生效）
    # 599 → 601：probe_pc_windows 改名 discover_pc_windows 的 docstring 语义
    # 注记（第 1 批审查 P3-2 拍板改名）
    "capture/pc_client.py": 601,
    # 641 → 363：API 档案域拆出 profiles.py（审计 G7，2026-09）；
    # 363 → 366：get_emulator_config 补回截图模式键（T1 运维加固，2026-10）；
    # 366 → 368：MJS_DATA_REPO 私有仓位置映射（R3 生命线加固，2026-10）
    # 368 → 364：键元表单源化（P1-4/P1-7，2026-10）——key_mapping/三张类型
    # 清单/两个 getter 默认值四处登记收口为 _ENV_KEY_SPECS 单表；
    # 364 → 366：数据新鲜度透传键 DATA_FRESHNESS_TIMELINE_STALE_DAYS（2026-10）
    # 366 → 370：档位阈值可配置（TD-A6-001）——新增 DATA_FRESHNESS_STALE_GREEN_DAYS
    # / DATA_FRESHNESS_STALE_RED_DAYS 两键 + 说明注释；官方榜单约每半月更新，
    # 7/14 写死会让榜单长期停在黄/红并盖掉武将信号
    # 370 → 379：多品牌连接（2026-10-24）——新增 EMULATOR_TYPE + 三连接键
    # （default_from 回退旧 MUMU_* 实配值，老 config.env 平滑升级）
    # 379 → 382：官方 PC 客户端直连（2026-10-25）——新增 PC_WINDOW_TITLE 键
    #（真机取证定稿默认"名将杀"，窗口识别主键为进程名+类名）
    # 382 → 385：连接类别单选改造（2026-10-26）——新增 EMULATOR_BRAND 品牌
    # 记忆键（PC 客户端期间记住上次模拟器品牌，切回时恢复）
    # 385 → 408：连接键回退收口（2026-10-26）——LEGACY_CONNECTION_KEYS 与
    # connection_key 落位 config 层（连接域/OCR/doctor/UI 五处零散 or 回退
    # 统一调用，"空值也回退"语义钉死），capture_connection 删除本地副本
    # 408 → 410：BOM 容错（2026-10-27）——两处读侧 utf-8-sig 剥可选 BOM，
    # 防记事本「带 BOM 的 UTF-8」保存污染首键
    # 410 → 421：新增 runtime_root/runtime_data_dir 调用时求值函数——
    # 路径快照常量的根治出口，守护测试不再依赖 importlib.reload
    # 421 → 423：MUMU_OCR_MATCH_THRESHOLD 键退役注释（第16批遗留 P3 双阈值
    # 收敛）——UI/persist 不再写该键，default_from 回退源语义显式化
    # 423 → 426：DATA_FRESHNESS_DISABLED_ITEMS 透传键登记（监测项可配置）
    "config/env.py": 426,
    # 638 → 642：罕见字兜底改计数熔断（TD-A5-001）——单次瞬时异常只损失本格
    # 兜底，连续 3 次才熔断（熔断本体在 official_ocr_engines.py，含 60s 冷却），
    # 降级期间经 status_callback 明示
    # 642 → 664：20261022 拼接长图切分接入——读图后纵横比 >= 4 先按静默带切
    # 成补边虚拟分页（切分本体在 official_board_parser.split_stitched_image），
    # 页单元展开、状态提示与段 y 偏移注入复核原图坐标
    # 664 → 710：单格识别快通道（2x 单候选 + 质量门早退，未过门回退 4x 双
    # 候选原路径）——det 输入面积主导单次调用耗时，快通道对七种版式语料
    # 逐格结果零差异、整板约 2.5-3x 提速
    # 710 → 714：写盘卫生修复——复核行截图改走 atomic_write_bytes 原子写
    # （覆盖中断不留半截图片），待复核会话覆盖前补告警日志（旧复核现场
    # 不再静默丢失）；净增 4 行为告警与序列化步骤
    # 714 → 504：单格识别策略域出仓 official_cell_recognition.py（第 8 批
    # 二轮 P2-1）——9 方法 + FAST_PATH 常量（约 227 行）迁出为
    # OfficialCellRecognizer（独立变更原因：OCR 质量调优 vs 导入编排）；
    # 同步长图切分/逐版式行数校验抽私有方法、panel 任务元组改 _PanelTask
    # 消除魔法下标；本文件只留导入编排、校验复核与持久化会话
    # 504 → 513：正式榜单 CSV 写前快照补口（第 17 批二轮 P2-1）——新增
    # _write_official_csv（快照 + 原子写编排），两个正式写盘点换用
    "business/recognition/official_data_import_service.py": 513,
    # 首次入册（417 → 524 越过 500 绊线）：split_stitched_image 拼接长图切分
    # （20261022 版式兼容：静默带定位 + 补边 + 分页结构校验）；固定版式解析
    # 算法族（LAYOUTS/PAGED_LAYOUTS + 切行/切格/数字模板）高内聚且仅依赖
    # cv2/numpy，拆分只会制造间接层
    "ocr/official_board_parser.py": 524,
    # 610 → 639：四个编辑/删除入口补 AI 生成忙碌守卫（T1 运维加固，2026-10）
    # 639 → 643：编辑/删除武将两个入口补齐同款守卫（VUL-B3-001——删除级联
    # 写 3 文件，会被生成子进程下一批全量提交静默冲掉，2026-10）
    "ui/library/hero_browser.py": 643,
    # 601 → 605：基线置空/缺源显式报错 + 终局"基线不完整"标注（P1-5，2026-10）
    # 605 → 617：--apply-json 母本写入后的收尾（changelog / 基线快照）失败改为退出码 3「已写入但
    # 收尾未完成」，不再崩掉（崩溃的退出码 1 会被界面报成「未写入」）
    "scripts/sync_rule_stats.py": 617,
    # 2026-10 tripwire 落地补种（种子 = 当前实测值，只许收紧）。此前名单靠
    # 人工抄录，match_guide_panel 在名单外由 778 涨至 840 无拦截（0007fc4）
    # 840 → 848：接入共享捕获单飞锁与忙提示（第 13 批审查 P1-1）——构造参数
    # 注入共享锁、begin/finish 携带 owner、被占时状态栏提示
    # 848 → 856：捕获编排收敛接入 CaptureRequestFlow（第 13 批二轮 P3-4）——
    # 删手写 _set_importing 36 行换 flow 委托，新增 property 测试锚点与
    # bind_controls 登记；行为等价，净 +8 属结构性放宽
    "ui/match/match_guide_panel.py": 856,
    # 584 → 593：跨供应商空 model 保存硬校验（2026-10-27）——无预设默认模型
    # 的供应商（openai/ollama/openai-compatible）model 必填拦截 + 占位文案按供应商同步
    # 593 → 621：草稿丢弃保护接入（DirtyGuardDialogMixin，第16批遗留 P2）——
    # draft_state 快照 + mark_draft_loaded 装载基线；另补价格缓存命中
    # nan/inf 有限性校验（isfinite）
    "ui/configuration/settings_dialog.py": 621,
    # P0-1 会话状态收口（2026-10）：SessionGuard 替换裸 _session 比对，
    # _clear_session_state 统一 start/stop/牌面退出三处手抄重置清单（567 → 566）
    # 566 → 593：候选期卡数回升防抖——过场坏帧（模拟器旧帧/撕裂帧）扣住一拍
    # 签名复现再发布（2026-10-09 桑弘羊跳变事故：旧 9 张帧把已选走的牌打回面板）
    # 593 → 655：扣住只留回升方向（回落立即发布，禁将 14→11→9 不再各延迟一拍）；
    # 新增漏检补齐（存活卡原位一致时按上一拍卡位补齐，2026-10-12 11→9 面板跳变）
    # 与排布校验（5+4 非法排布不发）；退出阈值 2→4 拍（该局转场误退出 3 次）
    # 655 → 667：_publish_pool 锁内会话世代校验（VUL-B3-001）——旧拍/GUI 确认/
    # 图片导入在 stop 后不再回写牌面，堵住待确认复活与幽灵确认污染频次文件；
    # OCR 超时任务置位 cancelled（VUL-B3-002 配套），worker 取出时短路
    # 667 → 669：超时弃单改调 task.abandon() 同步释放整帧引用（审查缺口 1）；
    # 世代失配拦截补 debug 留痕（审查问题 4）
    # 669 → 677：图片导入回写确认表前加会话世代守卫（44837e3）——导入在途
    # 停止/重启换代后旧图校验结果直接丢弃，不再删除或错位新会话刚做的
    # 人工确认，与 _publish_pool 同一守卫口径
    # 677 → 498：牌面纯规则出仓 peak_board_rules.py（第 8 批二轮 P2-2）——
    # 候选池快照/确认存续验证/签名判等六纯函数 + 常量（约 165 行）迁出；
    # 本文件保留识别循环状态机（锁与世代守卫），4 职责基线见代码规模台账
    "business/recognition/peak_select_watcher.py": 498,
    # 561 → 565：截图未落盘时状态栏改真实提示（修复批 2026-10-05）
    # 565 → 567：接入共享捕获单飞锁（第 13 批审查 P1-1）——构造注入共享锁、
    # begin/finish 携带 owner，被占时状态栏提示
    # 567 → 504：实战配队条收敛复用 ComboStrip（第 13 批二轮 P3-3）——删本地
    # tooltip/排序/chip/管理入口四组重复实现，角标经 refresh 返回值 + 信号联动
    # 504 → 509：共享配队条的 combos_edited 透传上行（相性表刷新桥接的
    # 面板侧半边，主窗口侧见 main_window 预算注释）
    # 509 → 510：PoolSnapshot 改自 peak_board_rules 导入（第 8 批二轮 P2-2
    # 牌面纯规则出仓同步），import 拆两行
    "ui/match/peak_select_panel.py": 510,
    # 546 → 551：6ea1866（兜底批次零产出短路）+5 行未同步预算，补登记恢复绿灯
    # 551 → 518：P2-13a 五处 _log_timing 手抄 kwargs 收口为 stage_timing 字典展开
    # 518 → 520：reset_recognizer_cache 同步清 _page_cache——白名单变更后同指纹
    # 页面不再复用旧纠错结果（TD-A8-001，2026-10-14）
    # 520 → 529：OcrTask.cancelled 标志 + run() 取出短路（VUL-B3-002）——等待方
    # 超时放弃的任务不再执行过期 OCR/写 latest.json/记错法频次，队列与图像引用
    # 随出队释放；_execute 中 ocr_results 前移 + 调试产物落盘降级 try（VUL-B4-001）
    # 529 → 542：OcrTask.abandon()（置取消并即时释放整帧引用，等待方超时调用）
    # 与 _execute 开头 image 局部快照（审查缺口 1/2）——释放必须发生在弃单时刻，
    # worker 被官方导入占住期间滞留队列的任务到取出才释放的话峰值仍是 O(占用时长)
    # 542 → 556：弃单的预热任务出队时复位 _warmup_queued + reset_warmup_state()
    # 跨线程复位入口（VUL-B4-002，2026-10-22）——弃单走 cancelled 短路分支
    # 到不了 warmup_failed 复位点，标志悬挂会让重新预热永久无效
    # 556 → 564：整批官方导入部分失败时 detail 明示已生效组（第 8 批
    # 审查 P2-1），消除「弹窗报失败、数据已半生效」的认知矛盾
    # 564 → 572：D2 冷却期探测——recognize=False 出口带显式 probe 标记
    "business/recognition/ocr_worker.py": 572,
    # 首次入册（498 → 508 越过 500 绊线）：do_poll_work 补 except 兜底，未预期
    # 异常也回写 complete_poll，避免在途忙碌闸永久占用、轮询静默卡死（VUL-B3-001）
    # 508 → 511：wait_for_ocr_task 超时即弃单（VUL-B3-002 审查缺口 2）——置取消
    # 并释放整帧引用，滞留队列的任务被 worker 短路，不再执行过期识别
    # 511 → 540：A1 帧静止跳过——画面静止且任务集不变时整拍跳过识别，
    # 指纹改为无条件计算（闲置暂停关闭时仍服务跳过判定）
    # 540 → 572：D2 冷却期探测——探测任务循环（仅模板匹配）、
    # 路由探测分支（拒识清冷却/命中维持）与 A1 任务集口径扩展
    # 572 → 599：冷却期探测去抖（P2-4）——路由层连续 PROBE_LEAVE_CONFIRM_TICKS 拍
    # 拒识才解除冷却；轮询线程补 _last_probe_rejected，待确认的那一拍不参与帧静止
    # 跳过（否则画面静止时第二次确认永远等不来）。增量过半是两端「为什么」的说明
    "ui/app/poll_coordinator.py": 599,
    # 545 → 640：新增 robots.txt 解析与抓取前校验（VUL-B6-001 合规修复，
    # 2026-10-18）。不拆独立模块：6 个测试 monkeypatch 锚点（ROBOTS_CACHE_DIR /
    # _robots_rules_by_host / crawler.urllib.request）均在 crawler 命名空间，
    # 拆分需参数化薄包装层且拆后仍约 576 行，净收益为负。
    # 660 → 636：clean_html 的实体解码剥离与 carry_over_local_fields 迁出到
    # hero_fields.py（64 行纯函数无 IO，便于单测），本文件只保留重新导出。
    # 636 → 640：robots 抓取与图片下载超时从主数据 TIMEOUT 拆出专用短常量
    # （ROBOTS_FETCH_TIMEOUT / IMAGE_DOWNLOAD_TIMEOUT），CDN 或 robots 异常时
    # 快速失败降级，不再每个子进程白等满额 30 秒。
    # 640 → 532：清洗三函数 split_skill_desc/transform/validate_heroes 补齐
    # 迁往 hero_fields.py（兑现「专注抓取链路」承诺）+ fetch 重定向逐跳
    # robots 校验与 robots 通配符/$ 语法告警（第 5 批审查遗留 P2 修复）
    "scraper/official_source/crawler.py": 532,
    "ui/library/hero_detail_views.py": 538,
    "ui/recommendation/hero_card_widget.py": 531,
    # 首次入册（实测 503 越过 500 绊线）：榜单路径聚合 RANKING_CSV_PATHS 与
    # WATCH_DIR 改 ranking_csv_paths()/watch_dir() 调用时求值（reload 根治
    # 工单），判定逻辑未变
    # 503 → 543：监测项禁用 denylist——DISABLED_ITEM_KEYS 常量 +
    # load_disabled_items 解析 + compute 增参分流与全禁 fail-safe
    "business/freshness.py": 543,
    # 526 → 544：七路径常量函数化（调用时求值）+ 公开函数默认参数哨兵化
    # （reload 根治工单：榜单路径不再依赖 import 时快照）
    "data/recommendation_index_repository.py": 544,
    # 517 → 542：专属牌编辑对话框补未保存关闭确认（第 14 批审查 P2-1）
    "ui/maintenance/special_cards_panel.py": 542,
    # 514 → 547：指定模式（pair/single）武将条目字段校验——坏条目记
    # 失败项跳过不再裸 KeyError 中断整任务，同 id 去重防自配对（第 6 批
    # 审查 P2-3）
    # 547 → 553：三定向模式接入 --score-threshold 透传（第 6 批审查 P2-1，
    # 形参 + docstring）
    "scraper/ai/generation.py": 553,
    # 489 → 532：dry-run 三定向分支成本估算（第 6 批审查 P3：single/pair/list
    # 按实际配对数直估 + 清单不可读跳过 + 中性 Key 文案）
    "scraper/ai/batch.py": 532,
    # 502 → 568：审计收集函数行级结构守卫 + audit_summary 自身失败兜底
    # （TD-A5-001 修复，2026-10-21：坏数据降级为提示条目而非穿透崩溃）
    # 568 → 571：collect_timeline_risk_messages 显式传 root 下时间轴路径给
    # load_timeline（44837e3）——修复 root != PROJECT_ROOT（测试 tmp_path）时
    # 存在性检查与实际加载文件不一致导致的审计误报
    # 571 → 574：三类时效条目补挂结构化 target（P1-1，各 +1 行，供跳转定位）
    # 574 → 572：collect_stale_curated 复用 hero_timeline.event_skill_names，
    # 按有效非空技能名分流，避免空串/None 技能名卡死整将复核兜底
    # 572 → 585：_audit_summary 接入武将语料内容落后审计（hero_corpus_stale 条目）。
    # 比对逻辑本体放 corpus_freshness.collect_stale_hero_corpus（语料新鲜度归口，
    # 且保持本文件不继续膨胀），这里只有 import + 条目组装
    # 585 → 615：时效命中补 block_id 与变更明细 changes（日期/类型/公告标题与链接、
    # 技能修改前后文本或文字说明，逐次列出精化之后的调整）——供索引精化「待复核」
    # 对回语料块并展示复核依据
    # 615 → 626：元规则分诊欠账条目（横幅「N 条武将数据变更未分诊」，统计在
    # rule_doc_triage_service.triage_backlog，此处只做条目装配）
    # 626 → 642：语料有效性待判定条目（攻略 / 配队两类，统计在
    # corpus_validity_service.pending_validity，此处同样只做条目装配）
    # 642 → 644：时间轴风险拆成 timeline_missing / heroes_unsynced 两种条目（处置
    # 不同，横幅据此分别给「查看说明」「去更新武将数据」；缺失文案收敛为常量
    # TIMELINE_MISSING_MESSAGE 供分流比对），统计逻辑不变
    # 644 → 648：heroes.json 结构畸形（根不是数组 / 条目不是对象）时时间轴同步检查按读失败的
    # 语义跳过——此前抛出的异常让整份审计塌缩成单条「审计自身失败」；专属牌「未知武将」校验
    # 同样以名单读成功为前提（空名单会把引用的武将全部误报）；
    # 648 → 650：hero_classification.json 根不是对象时按「分类表不可读」报错——此前「已归类」
    # 为空集，全部武将被判成未归类，文件损坏这个真问题没有任何提示
    "business/rag/audit_service.py": 650,
    # 首次入册（实测 548 越过 500 绊线）：向量索引新鲜度（index_state 判定 +
    # 左栏第 11 项 ↻ 分派 _run_index，P0-1）与审计横幅展开/收起（P1-3）——
    # 两者均为本面板既有职责（语料状态计算与审计提示）的自然延伸
    # 548 → 705：执行历史内存快照（两路输出各留一条，历史下拉弹窗回看，
    # P1-4）与只读语料内容查看器入口/向量索引行元信息（P1-5）——同为
    # 「执行与语料状态的呈现职责」在本面板内的延伸，查看器本体已出仓到
    # readonly_viewer_dialog.py；706 → 723：审计时效跳转携带结构化命中定位
    # （P1-1，_open_refinement(focus) + 搜索词提取）
    # 641 → 645：分诊欠账「去分诊」按钮文案与跳转（切元规则母本并定位提案工作台）
    # 679 → 740：横幅条目补动作与面板内重建入口——此前无按钮的三类条目给出动作
    # （待精化「去精化」、武将语料落后「重建武将语料」直接执行、时间轴风险拆成
    # 「去更新武将数据」/「查看说明」两类并经 hero_update_requested 交主窗口桥接，
    # 说明正文 _TIMELINE_HELP 与 _show_timeline_help 在本面板），及 5 个维护对象
    # 面板操作行注入「重建语料」（随语料状态显隐、执行期间禁用）
    "ui/maintenance/rag_maintenance_panel.py": 753,  # 723 → 733：_refinement_focus_queries 复数版（P1-1 ii 导航站列表，去重保序）；733 → 645：task_states/index_state 判定下沉 src/business/rag/corpus_freshness.py（P0-2 多消费方单一事实源），顶部 re-export 保模块级名字；645 → 652：元规则脚本忙碌联动（互斥锁入口 + 双向拦截，P1-3）；652 → 641：审计时效跳转改传复核级别（_open_refinement(review_level)，复核清单取最近一次审计的三类命中），_refinement_focus_queries 搜索词提取随之删除；641 → 645：分诊欠账「去分诊」；645 → 679：语料有效性判定页接线——左栏「武将攻略」「组合语料」与审计横幅「去判定」共用入口 _open_validity（关闭时按注入状态是否变化询问重建向量索引，页面本体与判定逻辑在 corpus_validity_dialog / corpus_validity_service），只读查看器的攻略 150 字预览提示分支随之移除（判定页直接展示全文）；740 → 726：任务状态中枢接线（进度 / 取消 / 结局收尾 / 结果条 / 横幅收成一行摘要）的同时，语料查看器、时间轴说明、执行轨迹日志、友好名、状态摘要下沉 corpus_meta_viewer / rule_doc_ops_log / maintenance_task_state / maintenance_todo_badges（补反馈与闭环）；726 → 730：取消收尾如实说明停在哪——主窗口提示带完成/剩余数量与索引是否改动（取消说明本体在 maintenance_task_state，面板只多取一次 cancel_note 与两行注释）；730 → 651：设计评审三项——审计横幅升格为「本周待办」条（排版与按钮下沉 weekly_todo_banner，步骤换算并入 maintenance_todo_badges）、索引精化 / 有效性判定改为页内工作区（承载、放大还原、语料监听下沉 maintenance_workbench_host，关闭时的重建询问改由写盘后的结果条承接），面板只留入口、放大按钮与任务互斥接线；651 → 683：AI 预判接线——判定页的预判请求经 _run_prejudge 走任务通道（_run_module 增 prejudge 一类通道，预判不动语料、不受精化页未保存的拦截），收尾在 _finish_task 增预判分支（刷新判定页、通道不可用时留「打开 API 配置」结果条），页面级结果条的下一步由固定「立即同步」改为按意图键分派（_on_result_action）；预判的数据面、缓存与判定页显示在 validity_prejudge_service / prejudge_validity / 判定页各 pane，面板只多接线；683 → 727：主窗口关闭前的确认 confirm_close——可取消的任务说明后果、确认后经 _abort_run 终止（与日志头部「取消」共用一段）并等进程树退出（至多 3 秒，口径同抓取服务的退出等待），不可取消的（写母本）拒绝关闭，精化页有未保存内容时先问并让承载者中止在途建议；同日待办条第 ⑤ 步「去处理」先切到左栏「元规则母本」再进提案工作台（此前只切页内页签，右侧正显示别的对象时看不到变化）；同日索引精化改为只开独立窗口，「放大 / 还原」按钮只对能以页内形态显示的工作台出现（_sync_workbench_button 多问一次 can_embed）；730 → 736：重建向量索引的启动与收尾接入检索让路（retriever_lifecycle）——启动前关闭本进程占着的索引连接（否则子进程整目录删除失败），收尾无论成败都恢复；是否重建取自任务状态 rebuilds_index；736 → 740：关窗确认补上武将分类页的未保存修改（此前只问精化页），任务期间本周待办条随页面一起禁用（它的动作会进入页内工作区或另起任务）；740 → 745：关窗确认补上武将分类页在途的 LLM 建议（说明会被中止，确认后取消；线程的退出收口在 classification/hero_tab）；745 → 746：元规则脚本启动时清空工作台日志（与语料路径一致，日志只显示当前执行）；746 → 749：refresh() 只按索引状态重设索引同步类的结果条，预判没跑成留下的「打开 API 配置」入口留到预判跑成才撤下；749 → 753：任务期间四个数据对象面板整体禁用——保存源数据可能落进该语料任务「已读源、未写出」的窗口（按修改时间判定的「最新」不含这次保存，指纹还会被记成已处理）
    # 首次入册（实测 505 越过 500 绊线）：公告检查失败的收尾不再用空占位 diff 覆盖上次
    # 已知差异——否则横幅指纹记 0，下次成功检查会让用户已关闭的横幅自己弹回来（P2-3）。
    # 此前 78d98e2（按实际落盘武将消费）已从 480 行增至 499 行；本次增量几乎全是该处
    # 「为什么」的说明，判定本身只有 _on_check_finished 的一处采纳条件，不值得另拆模块
    # 505 → 499：全不勾提示改写（P2-1）——按可达性拼接一句文案，替换原先 if/else 两段 show_toast
    "ui/app/announcement_update_coordinator.py": 499,
    # ui/shared/style.py（1286 行）不入表：纯设计 token 与 QSS 常量字符串，
    # 无行为逻辑，拆分只会制造间接层（tripwire 豁免见 LINE_TRIPWIRE_EXEMPTS）。
}


def test_file_line_count_within_budget() -> None:
    offenders = []
    for rel, budget in FILE_LINE_BUDGETS.items():
        count = len((SRC / rel).read_text(encoding="utf-8").splitlines())
        if count > budget:
            offenders.append(f"src/{rel}: {count} > 预算 {budget}")
    assert not offenders, (
        "文件行数超出预算（重构缩小后请同步下调预算；放宽预算需在 PR 说明理由）：\n"
        + "\n".join(offenders)
    )


# ---------------------------------------------------------------------------
# 行数 tripwire：超过默认行数线的文件必须显式登记（入册或豁免），堵住
# "棘轮只保护名单上的文件"的盲区——match_guide_panel 曾在名单外
# 778 → 840 行无拦截。种子补种见 FILE_LINE_BUDGETS 尾部，豁免须写明理由。
# ---------------------------------------------------------------------------
LINE_TRIPWIRE = 500
LINE_TRIPWIRE_EXEMPTS = {
    # ui/shared/style.py：纯设计 token 与 QSS 常量字符串，无行为逻辑，
    # 拆分只会制造间接层（同 FILE_LINE_BUDGETS 注释）
    "ui/shared/style.py",
}


def test_files_over_line_tripwire_are_budgeted() -> None:
    missing = []
    for py in _iter_py_files():
        rel = py.relative_to(SRC).as_posix()
        if rel in FILE_LINE_BUDGETS or rel in LINE_TRIPWIRE_EXEMPTS:
            continue
        count = len(py.read_text(encoding="utf-8").splitlines())
        if count > LINE_TRIPWIRE:
            missing.append(f"src/{rel}: {count} 行")
    assert not missing, (
        "超过 500 行的文件既未入册 FILE_LINE_BUDGETS 也未豁免"
        "（入册种子 = 实测值只许收紧；豁免须写明理由）：\n" + "\n".join(missing)
    )
