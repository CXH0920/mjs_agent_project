# 模块：数据模型与数据管理

> 对应目录：`src/data/`
> 职责：定义项目核心数据模型，提供对 JSON 数据文件的增删改查和原子持久化操作；承载"数据出库 + 私有数据仓同步"合规口径（源数据不入版本库）
> 文档日期：2026-12-23（基线 `7bcaa6e`）

---

## 一、模块职责

本模块是项目的**数据基础层**，承担四个核心角色：

1. **模型定义**（`models.py`）— 通过 Pydantic v2 定义 `Skill`、`Card`、`Hero`、`SynergyScore`、`Combo`、`HeroGuide`、`IncrementalUpdate` 等核心数据模型，作为项目唯一的 JSON 格式契约，确保官网爬虫与 AI 生成的输出格式一致
2. **数据管理**（`manager.py` / `facade.py` / `issues.py` + `*_manager.py`）— `DataManager[V_co]` 泛型基类提供通用 CRUD、加载、保存与内存快照回滚；六个子类 Manager 继承基类并添加各自的查询与领域方法；`DataFacade` 门面（`facade.py`，审计 F3 自 manager.py 拆出）统一访问入口，并可通过 `from_managers()` 复用外部 Manager；`DataIssue` / `LoadReport` 问题值对象独立于 `issues.py`
3. **JSON 仓库基类**（`json_repository.py`）— `JsonRepository` 统一维护仓库的原子写盘、加锁读盘与写盘失败内存回滚；模块级四基元 `atomic_write_json`（全库唯一 JSON 原子写入口，支持 `sort_keys`）/ `atomic_write_text`（配置与 env 文本写入）/ `snapshot_to_backups`（写前快照到 `backups/` 并按同 stem 轮转保留 10 份）/ `preserve_corrupt_file`（坏文件按原字节留底，供模块级容错读函数与 JsonRepository._issue 共用）是全库写盘与备份的统一入口；坏文件加载分支由 `_issue()` 收敛触发留底，`save_payload()` 增设加载完整性守卫（存在 error 拒绝覆盖保存）
4. **武将变更时间轴**（`hero_timeline.py`）— 维护 `data/mjs_adjustments.json` 的武将变更事件流，为 RAG 语料构建提供按版本打戳（`as_of` / `is_current`）与过时判定能力

---

## 二、文件结构

```
src/data/
├── __init__.py
├── models.py                     # Pydantic 核心模型：Skill / Card / Hero / SynergyScore / Combo / HeroGuide / IncrementalUpdate
├── manager.py                    # 默认路径常量 / DataManager[V_co] 泛型基类
├── facade.py                     # DataFacade 门面（组装三个 Manager，审计 F3 自 manager.py 拆出）/ apply_incremental_update()（审计 C1 迁入）
├── issues.py                     # DataIssue / LoadReport 问题值对象（审计 F3 自 manager.py 拆出）
├── json_repository.py            # atomic_write_json / atomic_write_text / snapshot_to_backups 三基元
│                                 #   + JsonRepository 基类（原子写 + 加锁读 + 写失败回滚 + 坏文件保底快照）
├── hero_manager.py               # Hero CRUD + JSON 持久化（继承 DataManager[Hero]）
├── synergy_manager.py            # SynergyScore CRUD + JSON 持久化（继承 DataManager[SynergyScore]）
├── guide_manager.py              # HeroGuide CRUD + JSON 持久化（继承 DataManager[HeroGuide]）
├── combo_manager.py              # Combo CRUD + JSON 持久化 + 手工配队维护 + 逻辑删除（继承 DataManager[Combo]）
├── combo_seats.py                # parse_seats() — 从 note 自由文本解析双方武将座次要求
├── announcement_manager.py       # AnnouncementStatus / Announcement / HeroChange 模型 + AnnouncementManager 状态机
├── hero_timeline.py              # 武将变更时间轴：读写 / 增量追加 / 版本戳（data/mjs_adjustments.json）
├── card_catalog.py               # CardRepository / CardFieldSchemaRepository / CardAnnotationRepository + CardViewModel
├── card_sync_store.py            # 卡牌百科快照与变更记录持久化（CardSnapshot / CardChangeRecord / load/save/append）
├── baike_ignore_store.py         # 百科 diff 忽略名单（data/baike_ignore.json，武将/卡牌两段覆盖式保存）
├── card_points_repository.py     # 卡牌点数花色维护（data/card_points.json，原 xlsx sheet1 迁移）
├── equip_attrs_repository.py     # 装备属性维护（data/equip_attrs.json，原 xlsx sheet2 迁移）
├── hero_classification_repository.py # 武将分类/克制链/武将归类维护（data/hero_classification.json）
├── special_cards_repository.py   # 专属牌/战法牌/特殊牌区/状态/概念维护（data/special_cards.json）
├── peak_win_rate_repository.py   # 巅峰赛单将胜率 + 出场排行 CSV 读取（独立于 2v2 胜率）
├── win_rate_repository.py        # 2v2 胜率 CSV 读取（运行时可写根 PROJECT_ROOT/data）
├── recommendation_index_repository.py # 武将推荐指数计算、快照写入与读取 / stale 状态自愈校验 / 官方导入落盘跨仓储联动
├── corpus_fields.py              # 语料索引字段契约（CARD_FIELDS / HERO_FIELDS / fields_for，精化服务与构建合并共用单一来源）
└── char_info_cache.json          # 武将名词表字形基线缓存（OCR 辅助，CI 覆盖率断言；472 字）
```

四个维护仓库（`card_points` / `equip_attrs` / `hero_classification` / `special_cards`）由 RAG 语料构建脚本（`build_cardpts.py` / `build_equip_attr.py` / `build_classification_corpus.py` / `build_special_corpus.py`）读取生成向量库语料，是**唯一的人工维护源**，不再从 xlsx 归档读取。2026-09 起（241e965），`hero_classification_repository.py` 在爬虫更新 `heroes.json` 后，归类/专属牌名单随刷新入口同步加载，无需手动重建语料。`card_catalog.py` 独立承担卡牌基础与追加信息仓储，其 `CardRepository` 只读加载 `data/cards.json`；`CardFieldSchemaRepository` 与 `CardAnnotationRepository` 分别维护 `card_field_schema.json` 与 `card_annotations.json`。`CardViewModel` 将基础卡牌与追加字段合并为可展示视图，`CardFieldDefinition` 支持字段归档（`archived`）与旧记录迁移（`EffectEntry.migrate_legacy_fields` 将 `effective_from` 映射为 `created_at/updated_at`）。基础文件从不提供保存入口。

四个维护仓库的磁盘实测规模（2026-11-18）：`card_points.json`（72 行牌面 + 12 条判定规则）、`equip_attrs.json`（26 件装备）、`special_cards.json`（85 条专属牌/战法/状态/概念）、`hero_classification.json`（7 个顶层键：`version` 2.0 / `updated_at` / `source` / `note` / `categories` 16 项分类定义（`a5fde97` 起条目不再携带 `typical_heroes` 字段）/ `hero_categories` 200 键武将归类映射 / `counter_chain` 8 键克制链）。**仓库口径注意**：上述数据文件连同 heroes/combos/cards 等源数据自 2026-10-03 起不入版本库（见 3.14 节），全新 clone 需先经 `pull_data pull` 获取。

百科 diff 忽略名单 `baike_ignore_store.py`（0007fc4 新增）管理 `data/baike_ignore.json`，为 `AnnouncementService`（武将）与 `CardSyncService`（卡牌）提供"用户显式压制的差异"持久化。`BaikeIgnoreStore` 模型含 `version` 与 `heroes` / `cards` 两段 `dict[str, IgnoreEntry]`，覆盖式保存；`IgnoreEntry` 以 `state`（added/modified/removed）+ `hash` 共同定位"同一差异"，`filter_ignored()` 在检查链路上过滤被压制条目——`modified/added` 需 state 匹配且 hash 等于当前官网哈希（官网内容再变即重现），`removed` 仅按 state 匹配（官网再上线会以 `added` 出现，state 不匹配自然重现）。忽略不影响基线快照推进，也不影响武将时间轴（时间轴数据源是公告列表，与 diff 无关）。

武将变更时间轴 `hero_timeline.py` 维护 `data/mjs_adjustments.json`（顶层 `init_imported_at` / `init_source_last_updated` / `corpus_base_date` + `events` 列表），由 `import_hero_adjustments.py` 全量注入与 `AnnouncementService` 公告捕获增量追加；`build_rag_corpus.py` / `build_guide_corpus.py` 据此给语料块打 `as_of` / `is_current` 版本戳，`rag_audit.py` / `audit_service.py` 据此审计 `heroes.json` 疑未同步武将。

2v2 胜率数据由 `win_rate_repository.load_win_rates()` 从 `PROJECT_ROOT/data/2v2胜率排行.csv` 读取（结果默认缓存）；巅峰赛胜率/出场排行由 `peak_win_rate_repository` 读取 `data/巅峰赛胜率排行.csv` 与 `data/巅峰赛出场排行.csv`，数据源未落地时返回空 dict。三仓常量均已锚定运行时可写根（6b21d75 读写根分裂治理）：`win_rate_repository.WIN_RATE_CSV`、`peak_win_rate_repository` 的 `PEAK_WIN_RATE_CSV` / `PEAK_PICK_RANK_CSV`、`recommendation_index_repository.DATA_DIR`（派生 `WIN_RATE_CSV` / `PICK_RANK_CSV`（2v2出场排行）/ `BAN_RANK_CSV`（武将放逐.csv）/ `HEROES_JSON` / `RECOMMENDATION_INDEX_CSV`（武将推荐指数.csv）五常量）全部由 `BUNDLE_ROOT/data` 换为 `PROJECT_ROOT/data`——修复 frozen 下"官方导入写可写根、算法读取钉死只读根"的分裂缺陷（用户 OCR 导入新榜单后推荐指数仍按旧基线计算）；开发态两根相等、行为不变。回归测试 `test_ranking_csv_runtime_root.py`（monkeypatch 双根 + `importlib.reload` 模拟分裂）。`recommendation_index_repository` 基于 2v2 三份榜单（胜率/出场/放逐）及 `heroes.json` 计算推荐指数，输出 `武将推荐指数.csv`；官方榜单导入落盘后经 `notify_official_outputs_written(output_names)` 做跨仓储联动——本批未含巅峰赛胜率榜（即导入 2v2/放逐数据）时写 `stale=true` 标记并清理对应胜率缓存，用户确认后立即重建；`is_recommendation_index_stale()` 带**自愈校验**：即使状态文件被外部误置 `stale=true`，只要三份榜单 CSV 修改时间均严格早于快照，忽略标记返回 `False` 避免误弹横幅（纯读路径不回写，`stale=true` 留待下次有新数据时自然翻转）。

---

## 三、核心逻辑

### 3.1 数据模型体系

所有核心模型定义在 `models.py` 中，继承 `pydantic.BaseModel`：

```python
class Hero(BaseModel):
    id: int                        # 武将 ID（validation_alias="角色ID"，正整数校验）
    name: str                      # validation_alias="名称"，非空校验
    title: str = ""                # 称号
    faction: str = ""              # validation_alias="势力"
    position: str = ""             # validation_alias="定位"
    max_hp: int = 4                # validation_alias="体力上限"，范围 1-20
    max_hand: int = 4              # validation_alias="手牌上限"，范围 0-20
    gender: Gender = Gender.MALE   # 枚举：MALE="男" / FEMALE="女"
    skills: list[Skill] = []       # 最多 20 项
    difficulty: Difficulty = Difficulty.MEDIUM  # 1-5 枚举
    mode_viability: dict[str, ViabilityTier] = {}  # 仅允许键 1v1/2v2/3v3/5v5/乱斗
    last_updated: str              # 默认 date.today().isoformat()
    icon_url: str = ""
    # 校验器：name 非空 / id 正整数 / mode_viability 键合法

class SynergyScore(BaseModel):
    hero_a_id: int                 # 正整数校验
    hero_b_id: int                 # 正整数校验
    score: int                     # 范围 -10~10
    synergy_rating: str = "C"      # S/A/B/C/D，由 synergy_rating_for_score() 自动推导
    combo_ceiling: int = 5         # 1-10
    combo_stability: int = 5       # 1-10
    adaptability: int = 5          # 1-10
    description: str = ""          # 最大 4000 字符
    last_updated: str              # 默认 date.today().isoformat()
    # model_validator：双方不能是同 ID；rating 由 score 重新推导

class Combo(BaseModel):
    hero1_name: str                # 导入保留的原始名称（min_length=1）
    hero2_name: str                # min_length=1
    hero1_id: int                  # 正整数校验
    hero2_id: int                  # 正整数校验
    rating: int                    # 1-10
    position: str = "both"         # 配对级座位摘要（如 both/14/23，不含顺序）
    note: str = ""                 # 手录备注（座次顺序的权威来源）
    hero1_seats: list[int] = []    # 1-4，自动排序
    hero2_seats: list[int] = []    # 1-4，自动排序
    manual: bool = False           # 手工录入标记，导入合并时优先保留
    deleted: bool = False          # 逻辑删除标记：展示查询过滤，导入合并时无条件保留并屏蔽同 key 源记录
    deleted_at: str | None = None  # 删除时间（ISO 本地时间），恢复时清空
    # model_validator：双方不能是同 ID

class HeroGuide(BaseModel):
    hero_id: int
    key_points: list[str] = []     # 每项最大 1000 字符，最多 20 项
    weak_against_type: list[str] = []
    strong_against_type: list[str] = []
    synergizes_with: list[int] = []     # 武将 ID 列表，最多 20 项
    counter_strategy: str = ""          # 最大 1000 字符
    description: str = ""               # 最大 20000 字符
    tips_for_beginners: str = ""        # 最大 1000 字符
    last_updated: str = ""         # 默认 date.today().isoformat()
```

**官网字段映射**：Hero 模型使用 `validation_alias` 将官网中文字段名映射到英文属性名，AI 生成结果直接使用英文字段名，`model_config = {"populate_by_name": True}` 使两种数据源均可校验。

**Skill 字段禁止显式空串**（608ed62）：`Skill.description` 与 `Skill.settlement` 加 `min_length=1` 的 pydantic `Field` 约束——模型层拦截"显式空串"形态的采集失败数据（官网改版产出的空描述静默落库）。注意 pydantic v2 不校验 default 值，字段整体缺失仍会放行，该形态由 `scraper/official_source/full.py` 的空描述占比守卫负责，两层互补不重叠。

**`synergy_rating_for_score(score)`** 函数根据综合评分推定评级：`>=9 → S`、`>=6 → A`、`>=3 → B`、`>=0 → C`、其余 `D`，在 `SynergyScore` 的 `model_validator` 中自动赋值，外部赋值会被覆盖。

### 3.2 DataManager 泛型基类

`DataManager[V_co]` 定义了所有 Manager 共用的 CRUD 和能力接口：

```python
class DataManager(Generic[V_co]):
    def __init__(self, file_path: str | Path, model_class: type[V_co])
    def load(self) -> list[DataIssue]          # 加锁，委托 _load_unlocked()
    def _parse_items(self, data) -> dict        # 子类重写：从 JSON 构建 _items
    def _parse_models(self, data, key_of) -> dict  # 逐条 Pydantic 校验，跳过坏记录与重复键
    def save(self) -> None                      # 加锁，委托 _save_unlocked()
    def _save_unlocked(self) -> None            # 子类可重写（如 ComboManager 排序后写盘）
    def get(key) -> V_co | None                 # 加锁查询
    def list_all() -> list[V_co]                # 加锁返回全部
    def add(item, key) -> None                  # 已存在抛 ValueError
    def update(item, key) -> None               # 覆盖式 upsert
    def delete(key) -> None                     # 不存在静默
    def clear_all() -> int                      # 清空并返回条数
    def snapshot_items() / restore_items()      # 跨文件回滚用的内存快照
```

`_parse_models()` 对 JSON 数组逐条执行 `model_class.model_validate()`，校验失败记为 `invalid_record`，重复键记为 `duplicate_key`，均不影响其他合法记录的加载。

**坏文件保底副本**（b3327f1，`_preserve_corrupt_file`）：`load` 路径遇到解析失败/顶层非数组/坏记录等 error 时置空前先 `snapshot_to_backups(file_path)` 快照到 `data/backups/`——杜绝"解析失败 → 内存置空 → 用户保存 → 空数据原子写回"的不可逆丢失链。留底收敛点自 `cf923f4` 起统一在 `_record_issue()` 内（`severity == "error"` 且 `from_disk` 为真且未留底过），逐条 ValidationError 与整体解析失败走同一路径；`_corrupt_preserved` 标志位保证单次加载周期内仅成功留底一次（磁盘满/权限异常保持可重试，不会挤占后续留底机会）；`from_disk=False` 供外部输入容错路径使用（`merge_new` 对爬虫产出逐条校验），不触发留底——否则磁盘上完好的数据文件会被无意义快照进 backups/。80cc75b 将同语义补齐到 `JsonRepository.load` 与 `card_catalog._JsonRepository._load` 两族；`cf923f4` 进一步把 `card_catalog.py` 三个仓储收编到 `JsonRepository` 直接继承，废弃本地 `_JsonRepository` 副本。

> **设计思路：** 子类仅需实现 `_parse_items()`（通过 `key_of` lambda 确定字典键）与领域查询方法，完全共享 CRUD 骨架。`Generic[V_co]` 协变使 `DataManager[Hero]` 可安全赋值给 `DataManager[BaseModel]` 类型变量。

### 3.3 DataFacade 门面

`DataFacade` 定义在 `facade.py`（审计 F3 自 `manager.py` 拆出——门面须顶层 import 三个 Manager 子类，而子类继承 `manager.DataManager`，同文件会形成"基类模块 ↔ 子类"循环依赖，此前靠 `__init__` 内延迟导入压制），聚合三个 Manager，提供统一的数据访问入口：

```python
facade = DataFacade()                          # 默认 heroes/synergies/guides 文件
facade = DataFacade.from_managers(h, s, g)    # 复用已有 Manager（避免循环依赖）
report = facade.load_all()                     # 三个 load() + 跨实体校验 → LoadReport
stats  = facade.get_stats()                    # {"heroes": N, "synergies": N, "guides": N}
```

`load_all()` 内部对每个 Manager 执行 `load()` 后将 `DataIssue` 汇总到 `LoadReport`，随后 `_validate_references()` 校验跨实体引用：相性双方 ID、攻略归属 ID、攻略 `synergizes_with` 列表中的武将 ID 都必须存在于英雄库。失效引用仅记入报告（`kind="missing_reference"`），不在加载时删除内存数据；报告持久化到 `facade.last_load_report`。

`from_managers()` 使用 `__new__` 跳过 `__init__` 的默认构造，直接注入已有 Manager，供测试与业务层注入 mock。

`load_all()` 返回的 `LoadReport` 与 `DataIssue` 定义在 `issues.py`（审计 F3 自 `manager.py` 拆出——`json_repository`、各仓储与 business 层均需构造 `DataIssue`，留在基类模块会形成底层工具反向依赖基类的循环依赖，此前靠 `manager` 内延迟导入压制）。`manager.py` 回归为管理器基类与默认路径常量所在。

### 3.4 相性与配队的双向归一

相性是双向无向关系 — `(A=114, B=115)` 和 `(B=115, A=114)` 被视为同一条数据：

```python
# synergy_manager.py
def _synergy_key(a_id, b_id) -> tuple[int, int]:
    return tuple(sorted((a_id, b_id)))

# combo_manager.py
def _combo_key(a_id, b_id) -> tuple[int, int]:
    return tuple(sorted((a_id, b_id)))
```

`SynergyScore` 模型层的 `model_validator` 额外保证 `hero_a_id != hero_b_id`；`Combo` 同样保证 `hero1_id != hero2_id`。

### 3.5 ComboManager 落盘排序（消除 diffs 噪音）

`ComboManager._save_unlocked()` 覆写基类的默认写法，落盘前按 **`-rating`、`hero1_id`、`hero2_id`** 升序稳定排序，再写入 `combos.json`：

```python
def _save_unlocked(self) -> None:
    ordered = sorted(
        self._items.values(),
        key=lambda c: (-c.rating, c.hero1_id, c.hero2_id),
    )
    data = [v.model_dump(mode="json") for v in ordered]
    from src.data.json_repository import atomic_write_json
    atomic_write_json(self.file_path, data, indent=2)
```

逻辑删除记录（`deleted=True`）仍参与排序落盘——它们保留在内存 `_items` 中不被物理移除，仅在展示查询（`list_combos` / `list_combos_for_hero`）中被过滤。导入合并时通过 `list_all_combos()` 获取全部记录（含 deleted），deleted 记录无条件保留并屏蔽同 key 源记录。

> **设计思路：** 物理行序与武将名解绑——新增武将（id 较大）自然落到各 rating 段末尾，避免按名排序时新名字插入中段、其后条目整体平移造成的 git diff 噪音。逻辑删除采用软删除而非物理移除，确保导入合并时能看到已删除记录并屏蔽同 key 源记录，恢复时只需重置 `deleted` 标记。

### 3.6 公告记录与百科快照

`AnnouncementManager(DataManager[Announcement])` 管理 `data/announcements.json`；`Announcement` / `AnnouncementStatus` / `HeroChange` / `BaikeSnapshot` 均在本文件定义（不在 `models.py`）：

- `Announcement` 模型字段：`id/title/content/url/publishdate/hero_related/matched_heroes/applied_heroes/content_missing/status/first_seen_at`（`applied_heroes` 为 e435cb0 新增的已消费武将名列表——武将粒度更新下 `matched_heroes` 全部消费完才置 APPLIED）；
- `AnnouncementStatus` 枚举：`PENDING("pending"，待生效) → READY("ready"，可更新) → APPLIED("applied"，已处理)`；
- 以 `url` 为主键去重（`stable_key()` 回退到 `f"id:{id}"`）；`merge_new(items, baseline=False)` 用于首次运行基线：只落盘、不返回、不提醒，非武将相关公告直接置 `APPLIED`。合并先 `snapshot_items()` 快照内存，逐条 `Announcement.model_validate` 失败仅记 error 并跳过（`from_disk=False`，坏的是爬虫产出而非磁盘文件），整批写盘失败则 `restore_items()` 回滚内存后重抛——避免 UI 报"失败"后内存已含未确认合并的脏状态。
- 状态推进：`mark_ready_if_updated(diff, current_names)`（公告提及的武将名与百科 diff 变更集匹配 → READY，或新增武将已全部落地百科 → READY；matched 为空的 PENDING 直接收口为 APPLIED）；`mark_applied(hero_names)`（仅将 READY 推进到 APPLIED，PENDING 因可能仍在百科滞后窗口内保留不动。**武将粒度消费（e435cb0；全不勾零消费 2448bc7）**：`hero_names` **必填**，只记录名单内武将到 `applied_heroes`（并集去重排序），公告提及武将全部消费完才置 APPLIED，否则保持 READY 继续提示；无提及武将的 READY 公告无可跳过对象直接整条消费；原 `hero_names=None` 整批消费分支已删除——确认框全不勾时数据层零写入，公告与差异原样保留待下次提示）。

`BaikeSnapshot` / `BaikeHeroEntry` / `load_baike_snapshot()` / `save_baike_snapshot()` 管理 `data/baike_snapshot.json`（覆盖式，结构 `{checked_at, heroes:{id:{name, hash}}}`）。快照解析失败时返回空快照（由调用方重建基线），失败前调 `preserve_corrupt_file()` 按原字节留底——否则调用方把空快照当"首次启用"重建基线并覆盖写回，损坏前的官网基线就不可逆丢失；`save_baike_snapshot()` 用 `mkstemp` 生成唯一中转名（固定 `.tmp` 名在并发时会互相覆盖）。

### 3.7 实战配队座次解析

`combo_seats.py` 从 note 自由文本解析双方武将座次。2026-09 起（4fa9a5d）匹配范围从单纯的"武将名+数字"扩展为 hero1/hero2 的全名 + ALIAS 别名 + 去首/尾简称片段（两将共享片段剔除；单字片段仅限座次词句式），句式覆盖"坐N/坐N号/坐前(面)=先手12号/坐后(面)=后手34号/不坐N·别坐N=取补/N号位+名/先手·后手"等：

| 规则 | 说明 |
|------|------|
| 优先级 1 | 匹配"武将名+数字"或"数字+武将名"（含 ALIAS 别名：牢布→吕布、甄姬→甄宓、夏侯停→夏侯惇；去首/尾简称片段，两将共享片段剔除） |
| 优先级 2 | 剥离武将名后取开头纯数字 token，按顺序对应 hero1/hero2 |
| 句式扩展 | 坐N/坐N号/坐前(面)=先手12号/坐后(面)=后手34号/不坐N·别坐N=取补/N号位+名/先手·后手 |
| "0" | 无座次要求，返回空列表 |
| 两位数字 | 可选区间（如 "34"=3 或 4 号） |

状态：`STATUS_PARSED` / `STATUS_PARTIAL` / `STATUS_NONE` / `STATUS_UNPARSED`。`parse_seats(note, hero1, hero2) -> (status, hero1_seats, hero2_seats)`。`format_seats(seats)` 将列表转为展示文本（如 "1/3/4" 或 "任意"）。

`Combo.position` 字段是配对级无序摘要（如 `both`/`14`/`23`），不含顺序信息；`note` 才是座次顺序的权威来源。

**Position 交叉校验（4fa9a5d 新增）**：`combo_import_service._check_position_mismatch()` 将解析出的座次与 `position` 字段交叉校验——座次全座 vs 单一 14/23；`position=="both"` 时不校验。不一致条目进 `position_mismatch` 报告供人工复核。

### 3.8 武将变更时间轴

`hero_timeline.py` 维护 `data/mjs_adjustments.json`——武将变更事件流的唯一事实源，用于给 RAG 语料块打版本戳并默认只召当前版本。实测 4 个顶层键（`init_imported_at` / `init_source_last_updated` / `corpus_base_date` / `events`），事件 144 条（126 条 `source=init` + 18 条 `source=announcement`）；2026-09-30 公告追加左思调整、陶渊明新增、魏华存增强三条事件（74234a8）。

**数据文件结构**（`DEFAULT_DATA_DIR / "mjs_adjustments.json"`）：

```json
{
  "init_imported_at": "2026-08-29",
  "init_source_last_updated": "2026-08-25",
  "corpus_base_date": "2026-08-28",
  "events": [
    {
      "date": "2026-08-26", "hero": "缑绮", "change_type": "增强",
      "skills": [{"skill": "对法如流", "before": "...", "after": "..."}],
      "source": "announcement",
      "ref": "https://mjs.ztgame.com/news/...html",
      "announcement_title": "8月27日05:00停机..."
    }
  ]
}
```

`change_type` 合法取值：`{新增, 增强, 削弱, 调整, 重做}`；`normalize_change_type()` 将公告侧"加强"→"增强"、"修改"→"调整"，未识别值回退为"调整"。

**两个写入源**：

- `src/scripts/import_hero_adjustments.py` — A 类全量快照一次性注入（`save_timeline({"events": ..., "init_imported_at": ..., "corpus_base_date": CORPUS_BASE_DATE})`），并回填历史公告（`append_announcement_events`）；
- `AnnouncementService` — 每次检查时全量扫描 `hero_related` 公告并调用 `append_announcement_events()` 增量追加，按 `ref` 或 `(date, hero)` 幂等去重。

**读取 / 写入**：

- `load_timeline(path=None) -> dict` — 缺失返回 `{"events": []}`；解析失败或结构异常时同样返回空结构，失败前调 `preserve_corrupt_file()` 按原字节留底（构建链路退化为无时间轴，不中断）；
- `save_timeline(data, path=None) -> None` — 校验事件必填字段（`date/hero/change_type/source`）后按 `(date, hero)` 排序原子写（indent=1）；
- `append_announcement_events(events, path=None) -> int` — 幂等追加；已存在 `ref`（跨公告引用）或 `(date, hero)` 键时跳过；无新增不写盘。

**查询接口**（`timeline=None` 时按需加载，构建脚本应传入以避免重复读盘）：

| 函数 | 返回 | 语义 |
|------|------|------|
| `hero_last_change(hero, timeline)` | `str \| None` | 该武将最近一次变更日期（含新增） |
| `changes_after(hero, as_of, timeline)` | `list[dict]` | 该武将 `as_of`（不含）之后的全部变更事件，按日期升序 |

**语料块版本戳**（`CORPUS_BASE_DATE = "2026-08-28"`）：

- `stamp_hero_block(block, hero, timeline)` — 武将语料块恒为当前版本（`as_of=CORPUS_BASE_DATE`、`is_current="true"`），同时写 `last_change_date` 供审计比对 heroes.json 同步状态，不入检索元数据；
- `stamp_guide_block(block, prev_as_of, prev_md5, timeline)` — 攻略语料块版本戳：
  - `content_md5 = md5(text)`；
  - 文本未变（`prev_md5 == digest`）保留原 `prev_as_of`，否则重置为 `CORPUS_BASE_DATE`；
  - 取 `changes_after(hero, as_of)` 中 `change_type != "新增"` 的事件（"新增"是登场本身，作为过时依据会把新将攻略永久排除）；
  - 硬证据 `is_current="false"` + `staleness_reason` — 块文本提及变更技能名，检索默认排除；
  - 软提示 `is_current="true"` + `staleness_hint` — 仅武将级时间漂移，本块未涉及变更技能；
  - 无变更 → `is_current="true"` 且不写额外字段。

**TRIGGER_OVERRIDES 人工精化触发条件表**已拆除（2026-09-14）：实测 35 条表值在语料中生效 0 条（465 个精化块全部由 curated 覆盖），构建期查表短路、失效审计与周更同步流程一并移除，触发条件语义由索引精化工作台的 curated 体系承接。

**精化时效检查（`audit_service` 消费）**：`collect_stale_curated(root)` 遍历武将语料块，将 `curated.updated_at` 与时间轴中该技能最近变更日期比对，输出两级提示：技能级确证（`curated_stale`，时间轴事件点名该技能）与武将级存疑（`curated_stale_possible`，公告未注明技能、仅武将级变更）。`collect_stale_card_curated(root)` 遍历卡牌语料块，将 `curated.updated_at` 与 `card_changes.json` 中该卡最近同步日期比对（卡牌无公告时间轴，依据为官网同步的应用记录），输出 `card_curated_stale` 提示。三者均为复核提示，不自动改数据。

> **设计思路：** 时间轴是 RAG 检索"当前版本"契约的物理载体——武将语料块直接由 `heroes.json` 构建，恒为当前版本；攻略语料块是文本生成物，需要通过时间轴 + 技能名提及判重做硬/软分级过时判定。"新增"事件被排除在过时依据之外，避免新将攻略被永久排除出检索。`collect_stale_curated` 是时间轴的又一下游消费方——它不再参与构建期的版本戳写入，而是读取时间轴 + 语料文件做精化时效审计。

### 3.9 巅峰赛胜率仓库

巅峰赛使用独立的单将胜率 + 出场排行 CSV（`data/巅峰赛胜率排行.csv` / `data/巅峰赛出场排行.csv`），与 2v2 胜率仓库互相独立。数据源尚未落地时返回空 dict。

```
load_peak_win_rates(path)   → {武将名: 百分比}     # 默认缓存
load_peak_pick_ranks(path)  → {武将名: 出场排名}    # 默认缓存
clear_peak_win_rate_cache()  # 清空胜率与出场排行
```

### 3.10 武将推荐指数

`recommendation_index_repository` 基于 2v2 三份榜单（`2v2胜率排行.csv` / `2v2出场排行.csv` / `武将放逐.csv`）及 `heroes.json` 计算武将推荐指数，输出 `武将推荐指数.csv` 快照。

核心流程：`refresh_recommendation_indexes(config) -> dict[str, RecommendationIndex]`：
1. 读取三份 CSV 与 `heroes.json` 武将 ID 映射；
2. 每武将校验胜率/出场排名/禁用排名/唯一 ID 是否齐全，缺失标记"数据不足"；
3. 有效武将按 `win_rate * preference * sigmoid` 计算 `raw_index`，再映射为 `[0, 100]` 的 `score` 与 S/A/B/C/D 评级；
4. 低胜率武将（低于中位数 - `low_win_rate_gap`）降序优先；
5. 写 CSV 快照后调 `mark_recommendation_index_stale(False)`。

`is_recommendation_index_stale()` 自愈校验：状态文件 `stale=true` 但三份榜单均未更新时忽略标记返回 `False`（不回写状态文件——纯读路径，`stale=true` 留待下次有新数据时自然翻转），避免状态文件被 git 历史或命令行操作意外置 true 后误弹横幅。`_has_newer_source_file()` 用 `>=` 而非严格 `>` 判定 mtime：文件系统时间戳粒度（FAT 2 秒）或亚秒级连续写入会让"刚导入的榜单"与快照 mtime 相等，严格大于会把"有新数据"判成"无"，宁可多提示一次重建（重建后快照严格新于源、横幅自消），不可漏报。

### 3.11 JsonRepository 基类

`src/data/json_repository.py` 提供维护仓库公共基建：

- **`atomic_write_json(path, data, indent=2, sort_keys=False)`** — UTF-8/LF 原子写：`mkstemp` 生成同目录唯一临时文件 → 写入后 `flush + fsync` → `replace`；任一异常清理临时文件并重新抛出（原文件保持不变）。`path.parent.mkdir(parents=True, exist_ok=True)` 保证目标目录存在。**全库唯一 JSON 原子写入口**：2026-10 T1 收敛后 crawler `save_json_atomic`、AI `_save_json`、pending_stats、汉字特征缓存、env/profiles 配置写盘、白名单覆盖等原独立实现均委托于此（`src/config/env.py`、`profiles.py` 经函数内延迟导入以避免 config↔data 循环初始化）。
- **`atomic_write_text(path, content)`** — 文本版原子写（同骨架），供 env 文件回写、ROI/价格配置等字符串写入使用。
- **`snapshot_to_backups(source, keep=10)`** — 写前快照到同目录 `backups/`（命名 `{stem}-{时间戳}{suffix}`，与数据管理服务备份及 `diff_source_data` 基线 glob 约定一致；同一时间戳内的第二次快照微秒位顺延、不覆盖前一份——Windows 上时钟粒度约 1ms，此前同名即静默覆盖，2026-12-22），同 stem 自动轮转仅留最近 keep 份；`corrupt-*` 与手工抢救文件不匹配轮转模式永不清。接入点：官网全量/增量采集、AI 批量生成入口、`_ManagerTransaction._backup`。
- **`preserve_corrupt_file(path)`** — 坏文件按原字节留底到 `backups/`（委托 `snapshot_to_backups`，无轮转配额挤占的顾虑——`corrupt-*` 命名件不匹配 `{stem}-[0-9]*` 轮转模式永不清），返回是否留底成功。供两类调用方共用：`JsonRepository._issue()`（磁盘侧 error 收敛点）与模块级容错读函数（`hero_timeline.load_timeline` / `baike_ignore_store.load_baike_ignores` / `card_sync_store.load_card_snapshot` / `load_card_changes` / `announcement_manager.load_baike_snapshot`）——这些函数损坏时降级返回空数据，随后的覆盖式保存会把降级数据原子写回，没有这份副本"读不出来的数据"就升级成"不可逆丢失"。
- **`JsonRepository` 基类** — 子类职责：`__init__` 先 `super().__init__(file_path)`；`load()` 用 `_read_root()` 取 `(root, ok)` 后做根结构校验与逐条解析；`save()` 构造 payload 后调 `save_payload(payload)`；CRUD 用 `_snapshot()/_restore()/_save_or_rollback()` 实现"先改内存、写盘失败回滚"。
  - `_read_root()` 加 `RLock`（防止与写盘并发），重置 `load_issues` / `available` / `_corrupt_preserved` 三态；文件缺失记 warning、解析失败记 error（`DataIssue`），均经 `_issue()` 统一处理——`_issue()` 是坏文件保底副本的收敛点：`severity == "error"` 且尚未留底过时调 `preserve_corrupt_file(file_path)`，逐条 ValidationError 与整体读失败同构（坏记录跳过后任意一次保存都会把它永久覆盖掉）；仅成功留底才置位 `_corrupt_preserved`，失败保持可重试；
  - `save_payload(payload)` 设有**加载完整性守卫**：`load_issues` 中若存在 `error` 级别问题（内存库是残缺子集，坏记录已被跳过、原始字节已留底 backups/），抛 `RuntimeError` 拒绝覆盖保存并提示修复文件或从 backups/ 恢复——避免静默丢弃坏记录；
  - 写盘失败时 `_save_or_rollback()` 恢复内存快照并重新抛出，避免"看似失败、实际已变"的脏状态。

四个维护仓库已继承本基类（`CardPointsRepository` / `EquipAttrsRepository` / `HeroClassificationRepository` / `SpecialCardRepository`）；`card_catalog.py` 的 `CardRepository` / `CardFieldSchemaRepository` / `CardAnnotationRepository` 于 `cf923f4` 起直接继承本基类（原本地 `_JsonRepository` 副本无锁且与守卫逻辑双份维护已废弃，TD-A2-002），`manager.py` 的 `DataManager._save_unlocked`、`hero_timeline.save_timeline()` 与 `card_sync_store` / `baike_ignore_store` 的写盘也统一委托 `atomic_write_json` / `atomic_write_text`（全库原子写收敛）。

另有社区侧 combo/guide 语料由 `src/scripts/build_combo_corpus.py`（组合 RAG 语料，509 块，combo 类，不贴单值 hero 但贴 heroes 列表）与 `build_guide_corpus.py`（武将攻略 RAG 语料，357 块，guide 类，贴 hero）从 `data/raw_guides/` 生成，进向量库供 RAG 检索，非 Pydantic 模型不入维护仓库。

### 3.14 数据出库与私有数据仓同步（2026-10-03 起）

自 7bdf075 / 8d23493 起，抓取数据与维护数据**不入版本库**，公开仓只含源代码、测试与 `data/samples/` 全虚构示例数据：

- **出库范围**：`heroes.json` / `combos.json` / `cards.json` / `card_annotations.json` / `special_cards.json` / `card_points.json` / `equip_attrs.json` / `hero_classification.json` / `mjs_adjustments.json` / `announcements.json` / `baike_snapshot.json` / `raw_guides/` / `rag_corpus/` / `images/`（共 14 项，`pull_data.PRIVATE_PATHS`）。`guides.json` / `synergies.json` 为 AI 生成物，不入私有仓也不入公开仓。
- **来源登记**：`data/SOURCES.md` 登记每项内容的来源、采集时间与备注（合规台账，不登记数据本身）。
- **同步工具** `src/scripts/pull_data.py`：`pull` / `push` / `verify` 三子命令 + `--dry-run`；私有仓位置三级解析（环境变量 `MJS_DATA_REPO` > `config.env` > 默认项目同级 `mjs_data_private`）；私有仓根 `manifest.json` 记录 `{path, sha256}`，`verify()` 逐条比对；**push 守卫链**——数据有效性校验（JSON 可解析非空、heroes 条数 ≥ `MIN_HERO_COUNT=100` 防截断）+ 脏工作区拒绝 + `git pull --ff-only` 对齐远端后才提交；**pull 原子落位**——先拷进项目内同盘 staging（`.tmp_test/.pull_staging-*`）再逐文件 `Path.replace` 原子替换，发现本地文件与私有仓不同（可能未 push 的本地修改）先备份到 `data/backups/`（扁平命名 `data__<名>-<时间戳>`）再覆盖；**git 输出显式 UTF-8 解码**（2945f29）——`_git()` 显式 `encoding="utf-8", errors="replace"`，修复中文 Windows 控制台无 `PYTHONUTF8` 时 git 输出（恒 UTF-8）按 GBK 解码致读取线程 `UnicodeDecodeError`（git 本身已成功但输出丢失）；回归测试 `test_pull_data.py::test_git_output_decoded_as_utf8`（参数断言 + 中文提交主题读回无损）。
- 本模块各 Manager / Repository 的读写逻辑不变——它们仍按本地路径读写文件，"文件从哪来"由 `pull_data` 解决；doctor「私有仓」「数据」检查组负责日常工作区一致性巡检。

### 3.12 卡牌百科快照与变更记录（`card_sync_store.py`）

`card_sync_store.py` 维护卡牌百科同步的两个持久化文件，与 `CardSyncService`（`src/business/card_sync.py`）配合使用：

**CardSnapshot**（`data/card_snapshot.json`，覆盖式保存）：官网逐卡内容哈希快照，恒定大小，结构镜像 `BaikeSnapshot`（公告侧武将快照）：

```json
{
  "checked_at": "2026-09-14T10:30:00",
  "cards": {
    "1": {"name": "杀", "hash": "a1b2c3d4e5f6..."},
    "2": {"name": "闪", "hash": "f6e5d4c3b2a1..."}
  }
}
```

- `CardSnapshotEntry`：单卡快照 `{name, hash}`；
- `load_card_snapshot(path=None)`：读取快照；文件缺失返回空快照（调用方重建基线），损坏时返回空快照前调 `preserve_corrupt_file()` 按原字节留底（否则空快照当"首次启用"重建基线并覆盖写回，损坏前的官网基线不可逆丢失）；
- `save_card_snapshot(snapshot, path=None)`：原子写入快照。

**CardChangeRecord**（`data/card_changes.json`，追加式保存）：每次同步应用的变更记录，驱动卡牌精化时效检查：

```json
[
  {"date": "2026-09-14", "applied_ids": ["1", "5"], "added_ids": ["20"]}
]
```

- `CardChangeRecord`：`date`（应用日）+ `applied_ids`（修改的卡 ID）+ `added_ids`（新增的卡 ID）；
- `load_card_changes(path=None)`：读取变更记录；文件缺失返回空列表，损坏时返回空列表前调 `preserve_corrupt_file()` 留底（单条坏记录跳过）；
- `append_card_change(record, path=None)`：幂等追加（date + id 集合完全相同视为重复），返回是否真的写入。

**首次启用策略**：`CardSyncService._do_check()` 在基线为空时用本地 `cards.json` 初始化快照，避免人工编辑被误判为官网变更；本地文件存在但为空时不写快照（避免用官网基线掩盖本地缺失）；本地文件不存在（全新安装）则以当前官网为基线。

**哈希口径**：`card_baike.py` 的 `CARD_HASH_FIELDS = ("name", "card_type", "card_desc", "card_detail")` 四件套；`card_amount`（官网不提供）与 `img_url` / `story_source` / `design_idea` / `display_priority` / `status`（本地不存）均不入哈希。`normalize_text()` 去标签/HTML 解码/去空白/全半角统一，`clean_card_detail()` 去 HTML 但保留分段结构。

### 3.13 百科 diff 忽略名单（`baike_ignore_store.py`）

0007fc4 新增，管理 `data/baike_ignore.json`——用户显式压制的百科差异条目。忽略 = 该差异条目在检查链路上视为不存在（服务层 diff 产出即过滤，公告 ready 判定随之一致压制，恢复忽略后下次检查自动重现）。**不影响基线快照推进，也不影响武将时间轴**——时间轴数据源是公告列表，与 diff 无关。

**数据模型**：

```python
class IgnoreEntry(BaseModel):
    name: str = ""            # 展示名
    state: str = ""           # added / modified / removed
    hash: str = ""            # 忽略时的官网内容哈希；removed 时官网侧无哈希可比
    ignored_at: str = ""      # ISO 时间戳

class BaikeIgnoreStore(BaseModel):
    version: int = 1
    heroes: dict[str, IgnoreEntry] = {}   # 键为武将 ID
    cards:  dict[str, IgnoreEntry] = {}   # 键为卡牌 ID
```

**两段覆盖式保存**：`heroes`（武将，由 `AnnouncementService` 操作）与 `cards`（卡牌，由 `CardSyncService` 操作）共用同一文件，各占一段；`ignore_entry()` / `remove_entry()` 均为 load-modify-save 覆盖式写入（非追加），与 `card_snapshot.json` / `baike_snapshot.json` 的快照推进相互独立。

**`filter_ignored()` 过滤矩阵**（核心判定逻辑）：

| 差异状态 | 忽略生效条件 | 重新出现条件 |
|----------|-------------|-------------|
| `modified` | `entry.state == "modified"` 且 `entry.hash == 当前官网哈希` | 官网内容再变（哈希不等） |
| `added` | `entry.state == "added"` 且 `entry.hash == 当前官网哈希` | 官网内容再变（哈希不等） |
| `removed` | `entry.state == "removed"`（官网侧无哈希可比） | 官网再上线（以 `added` 出现，state 不匹配自然重现） |

**按名兜底匹配**（801c9f1，`_entry_for`）：UI 忽略"本地未收录"的新增武将时无本地 id，只能以武将名作 `entry_id` 写入（`hero_update_confirm_dialog._ignore_candidate`）。`_entry_for(item, entries)` 先按 `str(item["id"])` 取条目，取不到时按 `item["name"]` 在名单 values 中线性匹配——与候选侧 `_hero_is_ignored` 的按名兜底同口径，避免两处判定分叉表现为"横幅提示有变化、点更新却没有候选"。官网哈希仍按 diff 条目的真实 id 取，与名单条目用哪个键命中无关。

**降级策略**：`load_baike_ignores()` 在文件缺失或解析失败时返回空名单（无忽略），不中断检查流程；解析失败前调 `preserve_corrupt_file()` 按原字节留底。

> **设计思路：** 忽略名单以 `state + hash` 定位"同一差异"而非仅凭 ID——同一武将/卡牌在忽略期间若官网再次变化，新差异不会被误压制。`removed` 状态因官网侧无内容可哈希，退化为仅按 state 匹配，安全性由"官网再上线必然以 added 出现"的 diff 语义保证。覆盖式保存（非追加）使文件恒定大小，与快照语义一致。

### 3.15 卡牌基础与追加信息仓储（`card_catalog.py`）

`card_catalog.py` 独立承担卡牌基础与追加信息仓储，含三个继承 `JsonRepository` 的仓储类与 `CardViewModel` 展示视图。`cf923f4` 起三个仓储直接继承本基类（原本地 `_JsonRepository` 副本无锁且与守卫逻辑双份维护已废弃，TD-A2-002）：锁、坏文件留底、加载完整性守卫、写盘失败内存回滚统一由基类提供。

**`CardRepository`**（`data/cards.json`）：官方基础卡牌，常规维护只读，唯一写入接口为官网同步 `apply_official_updates(modified, added)`。该方法**先验证全部输入再改动内存**——`modified` 逐条 `Card.model_validate` 后立即收集到 `updated` dict、`added` 逐条校验后去重收集到 `new_cards` list，任一条畸形数据在写盘前抛出，避免留下"看似失败、实际部分已变"的半更新状态；写前 `dict(self._cards)` 快照内存（`Card` 是不可变值对象，浅拷贝字典即足够），`_save()` 走 `save_payload()`（内含加载完整性守卫与原子写），写盘失败则 `self._cards = dict(snapshot)` 回滚后重抛（VUL-B4-002）——调用方报"应用失败"后内存必须与磁盘一致。

**`CardFieldSchemaRepository`**（`data/card_field_schema.json`）：字段定义维护，`schema_version=1` + `fields` 列表，`add_field` / `update_field` 中 key 创建后不可修改。

**`CardAnnotationRepository`**（`data/card_annotations.json`）：追加内容维护。`cf923f4` 起补入 `_snapshot()` / `_restore()`（`dict(self._annotations)` 浅拷贝），配合 `_save_or_rollback()` 实现"先改内存、写盘失败回滚"（1dc08d5 注解保存回滚）；`_restore()` 直接 `self._annotations = dict(snapshot)`，与 `HeroClassificationRepository` 的多字段 tuple 快照同构但更简单（CardAnnotation 不可变）。

**`CardViewModel`**：将基础卡牌与追加字段合并为可展示视图，`EffectEntry` 支持字段归档（`archived`）与旧记录迁移（`EffectEntry.migrate_legacy_fields` 将 `effective_from` 映射为 `created_at/updated_at`）。基础文件从不提供保存入口。

---

## 四、关键代码片段

### 4.1 JSON 原子写入

```python
# src/data/json_repository.py（全库统一入口）
def atomic_write_json(path: Path | str, data: Any, indent: int = 2, sort_keys: bool = False) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary = tempfile.mkstemp(prefix=f".{path.stem}.", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as stream:
            json.dump(data, stream, ensure_ascii=False, indent=indent)
            stream.write("\n")
            stream.flush()
            os.fsync(stream.fileno())
        Path(temporary).replace(path)
    except Exception:
        try:
            Path(temporary).unlink(missing_ok=True)
        except OSError:
            pass
        raise
```

> **设计思路：** 所有写盘统一走此入口：`mkstemp` 保证临时文件唯一（根治固定名 `.tmp` 并发互截——AI 子进程批量提交与 UI 编辑写同一路径的既有冲突形态）、`fsync` 保证断电/崩溃不留下空或半截文件、`replace` 原子替换；任何异常清理临时文件，原文件保持不变。`sort_keys=True` 供汉字特征缓存等既有键序敏感方兼容（be40d26）。2026-08 起 `DataManager`、`card_catalog` 与四个维护仓库统一委托于此；9737d52 进一步把全库 8 处独立原子写实现收敛到本基元。

### 4.2 增量更新级联删除

```python
# src/data/facade.py
def apply_incremental_update(hero_mgr, synergy_mgr, guide_mgr, update) -> dict[str, int]:
    # 新增武将
    for hero in update.added_heroes:
        try: hero_mgr.add_hero(hero); stats["added_heroes"] += 1
        except ValueError: logger.warning("武将已存在，跳过: %s", hero.id)

    # 删除武将（同时清理关联的相性和攻略）
    for hid in update.removed_hero_ids:
        hero_mgr.delete_hero(hid)
        synergy_mgr.delete_synergies_for_hero(hid)
        guide_mgr.delete_guide(hid)
        stats["removed_heroes"] += 1
    # 相性/攻略的新增/修改/删除依次类推
```

> **设计思路：** 删除武将时必须同时清理关联的相性和攻略，否则 UI 中会出现"幽灵 ID"导致显示 `#114` 而非武将名。返回的 `stats` dict 供调用方记录变更明细。

### 4.3 写盘失败内存回滚（以 SpecialCardRepository 为例）

```python
# src/data/special_cards_repository.py
class SpecialCardRepository(JsonRepository):
    def _snapshot(self) -> list[SpecialCardItem]:
        return list(self._items)

    def _restore(self, snapshot: list[SpecialCardItem]) -> None:
        self._items = snapshot

    def add_item(self, item: SpecialCardItem) -> None:
        if self.get_item(item.category, item.name) is not None:
            raise ValueError(f"同类别已存在同名条目: ...")
        snapshot = self._snapshot()
        self._items.append(item)
        self._save_or_rollback(snapshot)     # 内部：try save(); except: _restore(snapshot); raise
```

---

## 五、接口说明

### HeroManager

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `load()` | 无 | `list[DataIssue]` | 从 JSON 加载 |
| `save()` | 无 | `None` | 原子写入 JSON |
| `get_hero(id)` | int | `Hero \| None` | 精确 ID 查找 |
| `get_hero_by_name(name)` | str | `Hero \| None` | 精确名称查找 |
| `list_heroes()` | — | `list[Hero]` | 全部武将 |
| `list_factions()` | — | `list[str]` | 所有势力（排序去重） |
| `add_hero(hero)` | Hero | `None` | 已存在抛 ValueError |
| `update_hero(hero)` | Hero | `None` | 覆盖式 upsert |
| `delete_hero(id)` | int | `None` | 不存在静默 |

### SynergyManager

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `get_synergy(a, b)` | int, int | `SynergyScore \| None` | 双向归一查找 |
| `list_synergies_for_hero(id)` | int | `list[SynergyScore]` | 武将涉及的所有相性 |
| `list_synergies()` | — | `list[SynergyScore]` | 全部相性 |
| `list_outdated_synergies(hero_lookup)` | Mapping[int, Hero] | `list[SynergyScore]` | 已有但落后于武将资料的相性；跳过任一侧武将缺失的孤儿记录 |
| `add_synergy(score)` | SynergyScore | `None` | 重复抛 ValueError |
| `update_synergy(score)` | SynergyScore | `None` | 覆盖 |
| `delete_synergy(a, b)` | int, int | `None` | 双向归一删除 |
| `delete_synergies_for_hero(id)` | int | `int` | 删除某武将关联所有相性，返回条数 |
| `replace_loaded_data(synergies, issues)` | list, list | `None` | 主线程原子替换后台校验结果 |

模块级函数 `is_synergy_outdated(pair, hero_a, hero_b)`：判定相性是否落后于两侧武将资料中较新的一方（`pair.last_updated < max(两侧 hero.last_updated)`，日期无法解析时保守视为落后）；`list_outdated_synergies()` 与相性指定配对计算对话框的武将状态标注共用该单一判定事实源。

### GuideManager

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `get_guide(hero_id)` | int | `HeroGuide \| None` | 按武将 ID 查询 |
| `list_guides()` | — | `list[HeroGuide]` | 全部攻略 |
| `add_guide(guide)` | HeroGuide | `None` | 重复抛 ValueError |
| `update_guide(guide)` | HeroGuide | `None` | 覆盖 |
| `delete_guide(hero_id)` | int | `None` | 不存在静默 |

### ComboManager

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `get_combo(a_id, b_id)` | int, int | `Combo \| None` | 双向归一查找（含逻辑删除记录，供编辑覆盖检查与导入合并依赖） |
| `list_combos_for_hero(hero_id)` | int | `list[Combo]` | 某武将参与的所有配队（不含逻辑删除记录） |
| `list_combos()` | — | `list[Combo]` | 全部配队（不含逻辑删除记录，供展示查询） |
| `list_all_combos()` | — | `list[Combo]` | 全部记录（含逻辑删除），供导入合并等需要看到已删除记录的场景 |
| `save_manual_combo(combo, previous=None)` | Combo, Combo\|None | `None` | 新增/编辑手工配队，原子落盘 |
| `delete_combo(combo)` | Combo | `None` | 逻辑删除：标记 `deleted=True`、`deleted_at` 为当前时间，原子落盘（不物理移除） |
| `restore_combo(combo)` | Combo | `None` | 恢复逻辑删除的配队：`deleted=False`、`deleted_at=None`，原子落盘 |

### AnnouncementManager

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `list_announcements()` | — | `list[Announcement]` | 按发布时间倒序 |
| `pending_count()` | — | `int` | 待生效公告数 |
| `ready_count()` | — | `int` | 可更新公告数 |
| `merge_new(items, baseline=False)` | list[dict], bool | `list[Announcement]` | 合并并返回新增列表 |
| `mark_ready_if_updated(diff, current_names=None)` | dict | `bool` | pending→ready 状态推进 |
| `mark_applied(hero_names)` | `set[str]`（必填） | `None` | ready→applied 状态推进；按武将粒度消费（`applied_heroes` 记录，全部消费完才置 APPLIED，e435cb0；`hero_names=None` 整批分支已删除，全不勾零消费 2448bc7） |

### CardRepository / CardFieldSchemaRepository / CardAnnotationRepository

三个仓储均直接继承 `JsonRepository`（`cf923f4` 起，原本地 `_JsonRepository` 副本废弃），共享加锁、坏文件留底、加载完整性守卫、写盘失败内存回滚基建。

| 仓储 | 方法 | 说明 |
|------|------|------|
| `CardRepository` | `load()` / `list_cards()` / `get_card(id)` / `apply_official_updates(modified, added)` | 只读加载；官网同步唯一写入口，先验证全部输入再改内存，写盘失败回滚（VUL-B4-002） |
| `CardFieldSchemaRepository` | `load()` / `list_fields()` / `get_field(key)` / `add_field()` / `update_field()` / `save()` | 字段定义维护，key 不可修改 |
| `CardAnnotationRepository` | `load()` / `list_annotations()` / `get_annotation(id)` / `update_annotation()` / `save()` | 追加内容维护；`_snapshot()` / `_restore()` 提供写盘失败回滚（1dc08d5） |

### 维护仓库（继承 JsonRepository）

| 仓库 | 数据文件 | 关键 CRUD |
|------|----------|-----------|
| `CardPointsRepository` | `data/card_points.json` | `add_card/replace_card/delete_card` + `add_rule/update_rule/delete_rule` |
| `EquipAttrsRepository` | `data/equip_attrs.json` | `add_equip/update_equip` |
| `HeroClassificationRepository` | `data/hero_classification.json` | `add_category/update_category/delete_category` + `set_counter_chain` + `set_hero_categories` + `list_unclassified` + `list_classified` + `heroes_in_category`（按分类反查实际归类名单，5f5268c） |
| `SpecialCardRepository` | `data/special_cards.json` | `add_item/update_item/delete_item`（同类别同名不可重复） |

### 武将变更时间轴（`hero_timeline.py` 模块级函数）

| 函数 | 说明 |
|------|------|
| `load_timeline(path=None)` | 读取时间轴；缺失/损坏返回 `{"events": []}` |
| `save_timeline(data, path=None)` | 校验事件并原子写入（按 `(date, hero)` 排序） |
| `append_announcement_events(events, path=None)` | 幂等追加公告来源事件（按 `ref` 或 `(date, hero)` 去重），返回新增条数 |
| `normalize_change_type(raw)` | 归一公告/A 类快照的变更类型到标准词汇（未知→"调整"） |
| `parse_skill_entry(raw)` | 解析"技能名：变更描述"；无冒号或超长→ `(None, 原文)` |
| `hero_last_change(hero, timeline=None)` | 该武将最近一次变更日期（含新增） |
| `changes_after(hero, as_of, timeline=None)` | 该武将 `as_of` 之后的全部变更事件，按日期升序 |
| `stamp_hero_block(block, hero, timeline=None)` | 武将语料块版本戳（恒 `is_current="true"`，附 `last_change_date`） |
| `stamp_guide_block(block, prev_as_of, prev_md5, timeline=None)` | 攻略语料块版本戳：写 `content_md5/as_of`，按硬证据（提及变更技能）/软提示分级 |
| `event_skill_names(event)` | 提取事件中所有非空有效技能名（忽略 `skill` 为 None 或空串的 hero 级条目）；原私有 `_event_skill_names`（4a614a1 修复三元表达式优先级缺陷——`skill=None` 时原先绕过 `or ""` 被转为字面量 `"None"`）公开为公共函数，供 `stamp_guide_block` 与 `audit_service.collect_stale_curated` 跨模块复用 |
| 常量 | `DEFAULT_TIMELINE_FILE` / `CORPUS_BASE_DATE` / `VALID_CHANGE_TYPES` |

### 巅峰赛 / 2v2 胜率 / 推荐指数（模块级函数）

| 函数 | 说明 |
|------|------|
| `load_peak_win_rates(path)` | 巅峰赛胜率 `{武将名: 百分比}`，默认缓存 |
| `load_peak_pick_ranks(path)` | 巅峰赛出场排行 `{武将名: 排名}`，默认缓存 |
| `clear_peak_win_rate_cache()` | 清空巅峰赛缓存 |
| `load_win_rates(path)` | 2v2 胜率 `{武将名: 百分比}`，默认缓存 |
| `clear_win_rate_cache()` | 清空 2v2 胜率缓存 |
| `refresh_recommendation_indexes(config)` | 基于三份榜单重建推荐指数 CSV |
| `load_recommendation_indexes(path)` | 读取已有推荐指数快照 |
| `is_recommendation_index_stale(path)` | 快照是否过期（带自愈校验） |
| `mark_recommendation_index_stale(stale, path)` | 原子写入 stale 状态 |
| `notify_official_outputs_written(output_names)` | 官方榜单正式 CSV 落盘后的跨仓储联动：未含巅峰胜率榜时标记 stale，含 2v2/巅峰胜率榜时清理对应读取缓存 |

### 卡牌百科快照与变更记录（`card_sync_store.py` 模块级函数）

| 函数 | 说明 |
|------|------|
| `load_card_snapshot(path=None)` | 读取卡牌快照；缺失/损坏返回空快照 |
| `save_card_snapshot(snapshot, path=None)` | 原子写入卡牌快照 |
| `load_card_changes(path=None)` | 读取变更记录列表；缺失/损坏返回空列表 |
| `append_card_change(record, path=None)` | 幂等追加变更记录（date+id 集合去重），返回是否写入 |
| 模型 | `CardSnapshot` / `CardSnapshotEntry` / `CardChangeRecord` |
| 常量 | `DEFAULT_CARD_SNAPSHOT_FILE` / `DEFAULT_CARD_CHANGES_FILE` |

### 百科 diff 忽略名单（`baike_ignore_store.py` 模块级函数）

| 函数 | 说明 |
|------|------|
| `load_baike_ignores(path=None)` | 读取忽略名单；文件缺失或损坏返回空名单（降级为无忽略） |
| `save_baike_ignores(store, path=None)` | 原子写入忽略名单 |
| `ignore_entry(kind, entry_id, name, state, content_hash="", path=None)` | 写入一条忽略（load-modify-save 覆盖式，UI 忽略按钮调用） |
| `remove_entry(kind, entry_id, path=None)` | 恢复一条忽略（下次检查该差异将重新显示） |
| `filter_ignored(diff, official_hashes, entries)` | 过滤 diff 三态中被忽略的条目，返回 `(过滤后 diff, 被过滤条数)` |
| 模型 | `IgnoreEntry`（`name`/`state`/`hash`/`ignored_at`）/ `BaikeIgnoreStore`（`version`/`heroes`/`cards` 两段） |
| 常量 | `DEFAULT_BAIKE_IGNORE_FILE` |

> 业务服务不直接导入本模块——`AnnouncementService`（武将段）与 `CardSyncService`（卡牌段）各封装一组方法（`ignore_hero` / `ignored_hero_count` / `list_ignored_heroes` / `restore_heroes`；`ignore_card` / `ignored_card_count` / `list_ignored_cards` / `restore_cards`），UI 经服务操作不触数据层。

---

## 六、模块间关系

| 方向 | 模块 | 说明 |
|------|------|------|
| 依赖 | `pydantic` / Python 标准库 | 模型校验、JSON/CSV/tempfile/csv/math 等 |
| 被调用方 | `src/scraper/` | 爬虫采集写入数据文件后通知 Manager 重新加载；`src/scraper/official_source/announcement.py` 用 `load_timeline()` / `normalize_change_type()` 归一变更类型；`src/scraper/official_source/card_baike.py` 提供卡牌百科抓取清洗与逐卡 diff 基元 |
| 被调用方 | `src/business/` | 业务服务在子进程结束后调用 `manager.load()` 刷新缓存；索引精化通过 `DataFacade` 读取 heroes/synergies/guides；`announcement_service` 用 `append_announcement_events()` 落地 hero_related 公告变更，并通过 `ignore_hero` / `ignored_hero_count` / `list_ignored_heroes` / `restore_heroes` / `filter_ignored()` 操作武将忽略名单；`audit_service` 用 `hero_last_change()` / `load_timeline()` 审计 `heroes.json` 疑未同步武将，并调用 `collect_stale_curated()`（技能块精化时效，curated.updated_at 对比变更时间轴）与 `collect_stale_card_curated()`（卡牌块精化时效，curated.updated_at 对比 card_changes.json）；`CardSyncService` 用 `load_card_snapshot` / `save_card_snapshot` / `append_card_change` 持久化卡牌快照与变更记录，并通过 `ignore_card` / `ignored_card_count` / `list_ignored_cards` / `restore_cards` / `filter_ignored()` 操作卡牌忽略名单 |
| 被调用方 | `src/rag/` | `src/rag/indexer.py` 引用 `CORPUS_BASE_DATE` 统一检索基线 |
| 被调用方 | `src/ui/` | UI 层通过 `DataFacade` / 各 Manager / 各 Repository 读取与写入数据 |
| 被调用方 | `src/scripts/build_*_corpus.py` | RAG 语料构建脚本读取四个维护仓库（card_points/equip_attrs/hero_classification/special_cards）JSON 源生成向量库；`build_rag_corpus.py` / `build_guide_corpus.py` 通过 `hero_timeline` 的 `stamp_hero_block` / `stamp_guide_block` 给语料块打版本戳 |
| 被调用方 | `src/scripts/import_hero_adjustments.py` | 从 A 类全量快照注入 `mjs_adjustments.json` 初始化 `hero_timeline`，并回填历史公告 |
| 内部依赖 | `src/data/json_repository.atomic_write_json` | `DataManager` / `card_catalog` / 四个维护仓库 / `hero_timeline` / `card_sync_store` / `baike_ignore_store` 统一委托此函数原子写盘 |
| 内部依赖 | `src/data/json_repository.preserve_corrupt_file` | 坏文件按原字节留底 `backups/` 的统一入口；由 `JsonRepository._issue()` 收敛触发（磁盘侧 error）与五个模块级容错读函数直接调用（`hero_timeline.load_timeline` / `baike_ignore_store.load_baike_ignores` / `card_sync_store.load_card_snapshot` / `load_card_changes` / `announcement_manager.load_baike_snapshot`） |
| 内部依赖 | `src/data/issues.DataIssue` | `json_repository` 的 `_issue()` 与各仓储、`facade._add_reference_issue()` 统一使用 `DataIssue` 结构收集加载问题（审计 F3 自 `manager.py` 拆至 `issues.py`） |
| 被调用方 | `src/data/combo_manager` | `src/scripts/import_combos.py` 调用 `save_manual_combo()` 持久化手工配队 |
| 被调用方 | `src/scripts/pull_data.py` | 私有数据仓同步工具按 `PRIVATE_PATHS`（14 项）整体搬运 `data/` 下源数据文件与目录（见 3.14 节）；doctor「私有仓/数据」检查组复用 `pull_data.verify()` 与 Manager `load_issues` 做工作区巡检 |

---

## 七、本轮文档校准（2026-10-06）

自基线 `885ea96`（2026-10-02 校准）以来的变更：

**数据出库与私有数据仓**
- 抓取数据与维护数据自 2026-10-03 起不入版本库（7bdf075 / 8d23493）：heroes/combos/cards/card_annotations/special_cards/card_points/equip_attrs/hero_classification/mjs_adjustments/announcements/baike_snapshot + raw_guides/ + rag_corpus/ + images/ 共 14 项；公开仓只含源代码、测试与 `data/samples/` 虚构示例；`data/SOURCES.md` 来源登记
- 新增 `src/scripts/pull_data.py`（pull/push/verify + `--dry-run`；MJS_DATA_REPO 三级解析；manifest sha256；push 有效性守卫 `MIN_HERO_COUNT=100` + 脏工作区拒绝；pull staging + `Path.replace` 原子落位 + 脏覆盖先备份 `data/backups/` 扁平命名）；工作流详见 3.14 节

**写盘与备份基建**
- `snapshot_to_backups(source, *, keep=10)` 写前快照基元（be40d26）：AI 生成入口（d2c5b83，每次运行快照一次而非每 10 条一批）与数据管理备份（`_ManagerTransaction._backup` 委托，8a46a43 移除失效 timestamp 参数）统一接入
- `atomic_write_json` 补 `sort_keys` 参数（be40d26，兼容汉字特征缓存键序）；全库 8 处固定名 `.tmp` 写盘收敛（9737d52）
- 坏文件保底副本：`DataManager._preserve_corrupt_file`（b3327f1）+ `JsonRepository.load` / `card_catalog._JsonRepository._load` 两族（80cc75b）——置空前先快照，杜绝"损坏 → 置空 → 保存 → 空数据覆盖"

**模型校验**
- `Skill.description` / `Skill.settlement` 加 `min_length=1`（608ed62，pydantic Field 约束；整体缺失形态由 full.py 空描述占比守卫互补）

**数字口径**
- 组合 RAG 语料 437 → 509 块；维护仓库数据文件标注"不入版本库"口径

---

## 八、本轮文档校准（2026-10-11）

自基线 `0ffed36`（2026-10-06 校准）以来的变更：

**读写根分裂治理**（6b21d75）
- frozen 下"写入可写根、读取钉死只读根"缺陷修复：官方导入/爬虫把榜单写 `PROJECT_ROOT/data`，而 `win_rate_repository` / `peak_win_rate_repository` / `recommendation_index_repository` 的读取常量钉在 `BUNDLE_ROOT/data`——用户 OCR 导入新榜单后算法仍读旧基线；三仓常量全部换根（`win_rate_repository.WIN_RATE_CSV`、`peak_win_rate_repository` 两 CSV、`recommendation_index_repository.DATA_DIR` 及派生五常量），开发态两根相等无差异（详见「二、文件结构」后的数据源说明段落）
- 回归测试 `test_ranking_csv_runtime_root.py`（90 行）：monkeypatch 双根 + `importlib.reload` 模拟打包态分裂
- 同批换根还涉及 `src/scraper/ai/batch.py`、`rule_summary.py`、`official_source/full.py`、`incremental.py` 与 `src/ocr/character_feature_repository.py`（归各自模块文档）

**char_info_cache.json**
- 424 → 437 字（6b21d75）：运行时动态补齐的识别条目回填进随包基线；`src/ocr/character_feature_repository.py` 注释登记该文件为随包只读基线（frozen 下 `BUNDLE_ROOT/src/data/char_info_cache.json`，不在 `_ensure_clean_runtime` 部署清单），`save()` 在 frozen 下无 UI/`-m` 触发链属理论债——将来维护页若接入须先解决写入根，勿简单换根（详见该文件注释）
- 437 → 472 字（8d8bd62）：随官网接口导入提交一并重建——补齐王羲之、檀道济、刘裕等 11 名武将名所需的 16 字，并折入本机 OCR 运行期动态补齐的 19 个常见误读字，修复字库覆盖测试在当前武将名单下失败

**pull_data 编码修复**（2945f29）
- `_git()` 显式 `encoding="utf-8", errors="replace"`：中文 Windows 控制台无 `PYTHONUTF8` 时 git 输出（恒 UTF-8）按 GBK 解码致读取线程 `UnicodeDecodeError`（git 本身已成功但输出丢失）；回归测试 `test_pull_data.py::test_git_output_decoded_as_utf8`（详见 3.14 节）

---

## 九、本轮文档校准（2026-10-23）

自基线 `2081b5b`（2026-10-11 校准）以来的变更，覆盖 `f206eed` / `cf923f4` / `a78e801` / `801c9f1` / `1dc08d5` / `9ccc2fc` / `062071a` 等提交：

**写盘与备份基建收敛**（`json_repository.py`，cf923f4 / f206eed）
- 新增模块级基元 `preserve_corrupt_file(path) -> bool`：坏文件按原字节留底到 `backups/`，与 `JsonRepository._read_root` 内的坏文件保底语义同构，但独立成函数供模块级容错读函数共用（hero_timeline / baike_ignore_store / card_sync_store / announcement_manager）
- `JsonRepository._issue()` 成为坏文件保底副本的**唯一收敛点**：`severity == "error"` 且尚未留底过时调 `preserve_corrupt_file()`，逐条 ValidationError 与整体读失败同构（坏记录跳过后任意一次保存都会把它永久覆盖掉）；`_corrupt_preserved` 标志位保证单次加载周期内仅成功留底一次，失败保持可重试
- `JsonRepository._read_root()` 重置三态 `load_issues` / `available` / `_corrupt_preserved`
- `JsonRepository.save_payload()` 新增**加载完整性守卫**：`load_issues` 存在 `error` 级别问题时抛 `RuntimeError` 拒绝覆盖保存——内存库是残缺子集（坏记录已跳过、原始字节已留底 backups/），继续覆盖会静默丢弃坏记录
- `DataManager._record_issue()` 新增 `from_disk: bool = True` 参数：坏文件留底收敛点统一在此；`from_disk=False` 供外部输入容错路径（如 `merge_new` 对爬虫产出的逐条校验）使用，不触发留底——否则磁盘上完好的数据文件会被无意义快照进 backups/ 挤占轮转配额
- `DataManager._preserve_corrupt_file()` 返回 bool（原返回 None），失败保持可重试

**数据回滚与先验后写**（cf923f4 / 062071a / 9ccc2fc / 1dc08d5）
- `AnnouncementManager.merge_new()`：合并前 `snapshot_items()` 快照内存，逐条 `Announcement.model_validate` 失败仅记 error 并跳过（`from_disk=False`），整批写盘失败 `restore_items()` 回滚内存后重抛——UI 报"失败"后内存必须与磁盘一致，否则下次任意保存会固化未经确认的合并
- `CardRepository.apply_official_updates()`：先验证全部 `modified` / `added` 输入再改内存（`updated` dict + `new_cards` list + `seen_new_ids` 去重），写前 `dict(self._cards)` 快照，写盘失败回滚后重抛（VUL-B4-002）
- `CardAnnotationRepository` 补 `_snapshot()` / `_restore()`，配合 `_save_or_rollback()` 实现写盘失败回滚

**card_catalog 仓储统一**（cf923f4）
- `CardRepository` / `CardFieldSchemaRepository` / `CardAnnotationRepository` 直接继承 `JsonRepository`，废弃本地 `_JsonRepository` 副本（原副本无锁且与守卫逻辑双份维护，TD-A2-002）
- 三个仓储统一获得：锁、坏文件留底、加载完整性守卫、写盘失败内存回滚

**外部输入防御**（f206eed / 801c9f1）
- `hero_timeline.load_timeline()`：解析失败或结构异常时返回空结构前调 `preserve_corrupt_file()` 留底
- `baike_ignore_store.load_baike_ignores()`：解析失败返回空名单前调 `preserve_corrupt_file()` 留底
- `card_sync_store.load_card_snapshot()` / `load_card_changes()`：损坏返回空数据前调 `preserve_corrupt_file()` 留底
- `announcement_manager.load_baike_snapshot()`：损坏返回空快照前调 `preserve_corrupt_file()` 留底

**生成期入口拦截与数据回滚**（manager.py / synergy_manager.py）
- `DataManager._load_unlocked()` 重置 `_corrupt_preserved`，加载完整性守卫生效
- `SynergyManager` 新增模块级函数 `is_synergy_outdated(pair, hero_a, hero_b)`：判定相性是否落后于两侧武将资料中较新的一方（`pair.last_updated < max(hero.last_updated)`，日期无法解析时保守视为落后）
- `SynergyManager.list_outdated_synergies(hero_lookup)`：列出已有但落后于武将资料的相性，跳过任一侧武将缺失的孤儿记录；与相性指定配对计算对话框的武将状态标注共用该单一判定事实源

**推荐指数 stale 判定修正**（cf923f4）
- `is_recommendation_index_stale()` 改为**纯读路径**：`stale=true` 但三份榜单均未更新时忽略标记返回 `False`，**不回写状态文件**（原自动写回 false 的自愈改为只读判定，`stale=true` 留待下次有新数据时自然翻转）
- `_has_newer_source_file()` 用 `>=` 而非 `>` 判定 mtime：文件系统时间戳粒度（FAT 2 秒）或亚秒级连续写入会让"刚导入的榜单"与快照 mtime 相等，严格大于会把"有新数据"判成"无"
- `load_recommendation_indexes()`：`OSError` 上抛（原静默返回空 dict）——首启空态用 `FileNotFoundError` 合法处理，其余读取失败不应被吞

**忽略名单名字兜底**（801c9f1）
- `baike_ignore_store._entry_for(item, entries)` 新增：先按 `str(item["id"])` 取条目，取不到时按 `item["name"]` 在名单 values 中线性匹配——UI 忽略"本地未收录"的新增武将时无本地 id，只能以武将名作 entry_id 写入，与候选侧 `_hero_is_ignored` 的按名兜底同口径，避免两处判定分叉
- `filter_ignored()` 改用 `_entry_for`，官网哈希仍按 diff 条目的真实 id 取

**公告合并容错**（f206eed）
- `AnnouncementManager.merge_new()` 对爬虫产出逐条 `Announcement.model_validate` 容错，单条坏记录跳过并记 issue（`from_disk=False`），不中断整批

**可用态延迟置位**（hero_classification_repository.py）
- `HeroClassificationRepository.load()`：`self.available = True` 从"根结构校验通过后立即置位"改为"全部结构校验通过后才置位"——categories 等结构损坏时保持 `available=False`，面板 `_ensure_writable` 与 `save_payload` 守卫据此拒绝覆盖保存

### 3.15 仓储写盘模式与锁纪律对照（新增仓储对号入座用）

数据域并存四种写盘模式，各有其面板交互形态支撑，**不是缺陷而是有意分歧**；新写仓储按下表对号入座，不要发明第五种：

| 模式 | 代表 | 写盘时机 | 适用交互形态 |
|---|---|---|---|
| 内存编辑 + 显式 save | `DataManager` 系（heroes/synergies/guides/combos/announcements） | 调用方编辑完批量 `save()` | 资料库编辑、AI 批量生成 |
| 单条 CRUD 即写盘 | `card_points` / `equip_attrs` / `special_cards` 仓储 | `add_*/update_*/delete_*` 内 `_save_or_rollback` | 知识库维护的单条增删改 |
| 显式 save + 回滚快照 | `hero_classification_repository` | CRUD 只改内存，面板保存时 `save()`（失败回滚 `_saved_snapshot`） | 分类/克制链批量编辑后一次保存 |
| 只读 + 唯一写入口 | `CardRepository` | 仅 `apply_official_updates`（官网同步） | 官方数据，用户不手编 |

**保存守卫（两种基类同口径）**：`JsonRepository.save_payload` 与 `DataManager._check_save_allowed` 都在「加载存在磁盘来源 error」时拒绝覆盖保存（坏记录已留底 backups/，覆盖即静默丢弃）。三处细化：`DataIssue.from_disk=False` 的 error（爬虫坏记录、跨实体引用缺失）不拦——公告合并靠跳过坏记录继续工作；DataManager 侧 `invalid_json`/`file_read_error`（整体不可用、内存为空）不拦——此时的保存必是有意重建（公告损坏按首跑重建，TD-A5-102），原文件已整份留底，无「静默丢记录」可言；调用方已自行留底、有意覆盖时用显式豁免口 `save(force=True)`（AI 批量生成的 `_preserve_invalid_data_file`：坏文件改名 `.corrupt-*` 后把校验通过的子集写回原路径）。

**锁纪律（两种基类一致声明）**：`DataManager` 的 CRUD 全程持 RLock；`JsonRepository._lock` 仅保单次 IO 互斥，CRUD 序列不默认持锁，**调用方须保证仓储实例单线程访问**。唯一例外：存在跨线程读者的仓储（`CardRepository` 被 CardSyncService 检查线程读内存做 diff）须在子类对读写方法自行包锁（RLock 可重入）。新增后台读者时必须回头补锁。

## 本轮文档校准（2026-11-06）

自基线 `ed8b4ac`（2026-10-25）以来共 13 个提交（至 `65dff21`），本模块受影响项：

- **`DataManager.save` 保存守卫 + `force` 显式豁免**（`b24cfbd` / `a5c1a37`）：保存前校验对象来自完整加载（`save_payload()` 守卫），`force=True` 显式豁免用于备份恢复、坏文件改名后写回子集等有意覆盖场景；来源标记同步补齐。
- **`CardRepository` 读写锁 + 置位**（`b24cfbd`）：补 `threading.RLock` 包读写方法（被 CardSyncService 检查线程跨线程读内存做 diff 的唯一例外），`available` 置位延迟到全部结构校验通过后；写盘模式文档化。
- **相性重载对文件被删误判修复**（`69fe226`，第一轮审查 P3-1）：`_reload_stale` 的 OSError 分支改判"已变化"并放弃写回——消除重载完成把启动时旧快照（或空数据）写回内存、经 UI 保存复活已删文件的残留路径。
- **`atomic_write.py` 新增**（`src/config/`）：全库原子写收敛基元（`atomic_write_json` / `atomic_write_text` / `snapshot_to_backups`），数据层落盘链路统一引用。
- **`special_cards_panel` / `hero_classification_panel` UI 路径迁入 `maintenance`**（`977a9dc`）：UI 侧路径变更，`src/data/` 数据仓储层无函数签名变化。

本模块其余链路（Pydantic 模型、DataFacade/manager/issues 解环、json_repository 四基元、武将变更时间轴 `hero_timeline`、卡牌百科快照 `card_sync_store`、百科忽略名单 `baike_ignore_store`、私有数据仓同步 `pull_data`）函数签名本轮无变更。

## 本轮文档校准（2026-11-14）

自基线 `65dff21`（2026-11-06）以来共 11 个提交（至 `d1ff679`），`src/data/` 域无代码变更——DataFacade 门面、manager/issues 解环拆分、hero_timeline / card_sync_store / baike_ignore_store 与 json_repository 三基元口径延续；测试域两笔迁移（`38fee32` / `3dea9b3`）仅触及 `tests/`。

## 本轮文档校准（2026-11-18）

自基线 `d1ff679`（2026-11-14）以来共 4 个提交（至 `a5fde97`），本模块受影响项：

- **`ClassificationCategory` 删除 `typical_heroes` 字段**（`a5fde97`）：模型 docstring 同步为「机制分类：核心特征 / 占比仅供参考展示」；pydantic 宽松配置兜底使旧格式 JSON（含典型字段）仍可加载、保存后该键消失；数据文件已一次性迁移清洗（categories 16 项 / hero_categories 200 键 / counter_chain 8 键内容零 diff）。该字段 RAG 语料生成与 LLM 建议归类均不消费，删除无下游影响
- **新增 `heroes_in_category(category)` 反查方法**（`5f5268c`）：按名称排序返回实际归类到该分类的武将名单，与 `list_classified` 同口径不过滤已移除武将的脏数据；消费方 `ui/maintenance/classification/category_tab.py` 详情区名单展示
- 数据快照刷新（私有仓同步推进，非本轮代码变更）：`hero_categories` 186 → 200 键，规模口径日期 2026-10-01 → 2026-11-18

## 本轮文档校准（2026-11-20）

自基线 `a5fde97`（2026-11-18）以来共 9 个提交（11-19 至 11-20，至 `1acaa76`），本模块受影响项：

- **`announcement_manager.py`（236 行，+25）武将粒度消费**（`e435cb0`，见 §3.6 / §五）：`Announcement` 模型新增 `applied_heroes` 消费记录字段；`mark_applied(hero_names=None)` 支持按武将名单消费——只记录名单内武将（并集去重排序），公告提及武将全部消费完才置 APPLIED，否则保持 READY；无参调用保留整批语义（全取消"视为已查看"）
- 百科快照（`baike_snapshot.json`）本身**格式与读写无变更**——"合并式前移"由服务层 `AnnouncementService._merge_snapshot_baseline()` 实现（读-合并-写，见 [`./module_business.md`](./module_business.md) §3.6），仓储口径不变
- 其余仓储/门面/时间轴/基元无代码变更

## 本轮文档校准（2026-11-21）

自基线 `1acaa76`（2026-11-20）以来共 4 个提交（至 `e7e59b0`），本模块受影响项：

- **`announcement_manager.py`（232 行，-4）「全不勾+确定」改为零消费**（`2448bc7`，见 §3.6）：`mark_applied(hero_names)` 的 `hero_names` 变更**必填参数**，删除 `None` 整批消费分支——全不勾时本层零写入，READY 公告与 `applied_heroes` 记录原样保留，下次检查仍会提示；按武将消费语义（并集去重排序、提及武将全部消费完才 APPLIED）不变
- 新鲜度胶囊监测项开关（`e7e59b0`）不触及数据层；其余仓储/门面/时间轴/基元无代码变更

## 本轮文档校准（2026-12-01）

自基线 `e7e59b0`（2026-11-21）以来共 8 个代码提交（11-22 至 12-01，至 `99d0d78`），本模块受影响项：

- **`announcement_manager.py`（237 行，+6）空匹配公告收口**（`99d0d78`，见 §三 状态推进）：`mark_ready_if_updated()` 对有武将章节但 `matched_heroes` 为空的 PENDING 公告直接置 APPLIED——此类公告没有可等的百科变更、也没有可消费的武将对象，此前永远停在 pending，导致武将数据全部更新完成后「检测到武将相关公告」横幅仍不关闭。配套 `announcement.py` 的 `NEW_HERO_LINE_RE` 带括号说明解析为裸名（记录于 [`./module_scraper.md`](./module_scraper.md)）
- 指定采集按实际落盘武将消费公告（`78d98e2`）消费侧在协调器（[`./module_ui.md`](./module_ui.md)），本层 `mark_applied` 签名与语义无变更
- 其余仓储/门面/时间轴/基元无代码变更

## 本轮文档校准（2026-12-07）

自基线 `99d0d78`（2026-12-01）以来共 4 个代码提交（12-02 至 12-03，至 `a5eca65`），本模块受影响项：

- **`hero_timeline.py`（8d8bd62 内 +4 / 4a614a1 调整）`event_skill_names()` 公开**（`4a614a1`，见 §六 函数表）：原私有 `_event_skill_names` 公开为公共函数并修复三元表达式优先级缺陷——`entry={"skill": None}` 时原先绕过 `or ""` 被转为字面量 `"None"`（`stamp_guide_block` 据此防误命中 "None" 的用例同步补充）；`stamp_guide_block` 内部调用同步改名。消费方：`audit_service.collect_stale_curated`（RAG 域，记录于 [`./module_rag.md`](./module_rag.md)）改按其非空有效技能名列表分流兜底
- **`char_info_cache.json` 437 → 472 字**（`8d8bd62`，见 §char_info_cache 段）：补齐王羲之、檀道济、刘裕等 11 名武将名所需 16 字并折入运行期动态补齐的 19 个常见误读字，修复字库覆盖测试在当前武将名单下失败
- `data/char_info_cache.json` 为官网接口导入提交中唯一的数据文件变更；其余仓储/门面/基元/公告管理器本轮无代码变更

## 本轮文档校准（2026-12-23）

自基线 `a5eca65`（2026-12-07）以来至 `7bcaa6e`（2026-12-23），本模块受影响项（`corpus_validity_service` 等消费方见 [`./module_rag.md`](./module_rag.md)）：

- **`hero_timeline.py` 新增语料有效性判定数据面**（`fc632f7`，见 §六 函数表）：① `adjustments_after(hero, since, timeline=None, *, keep_wording_only=False)`——since（不含）之后的实质调整，排除 `change_type='新增'`（登场不触发待判定）与措辞级调整；`keep_wording_only=True` 时把措辞级一并取回供判定页留痕。② `is_wording_only(event)` / `split_wording_only(events)`（`6257f0e` 新增、`cc5f1ee` 收紧）——每个技能都带修改前后文本且去掉标点空白后完全相同才算措辞级；数字旁的 `-` / `%`（含全角与真减号）与夹在数字间的 `.` `,` `:` 不当标点去掉（防「上限-1」→「上限1」被判为措辞级）。③ `guide_content_md5(block)` / `combo_content_md5(block)`——攻略取章节 text、组合取字段 sort_keys 序列化（与书写顺序无关）。④ `bound_validity(validity, digest)` / `block_validity(block)`——人工判定绑定 `content_md5` 正文指纹，文本已变即返回 None（判定自动作废）。⑤ `stamp_validity(block, validity)`——invalid 写 `is_current="false"` + staleness_reason「人工判定失效(日期)：备注」（失效终态，只能人工翻案），valid 恢复 `is_current="true"` 并清提示。⑥ `stamp_combo_block(block, prev_block=None)`——组合块记 `content_md5` 并沿用未变块的旧判定。⑦ `stamp_guide_block` 新增第 4 参 `prev_validity`——文本未变沿用 as_of 与人工判定，判定后基线取 `max(as_of, reviewed_at)`：**人工判定优先于自动过时**，刚确认有效的武将重建不再被打回失效
- **`json_repository.snapshot_to_backups` 同名快照不再覆盖**（`e3ce53a`）：Windows 时钟粒度约 1ms，本机实测 200 次连拍 198 次落同一毫秒——此前同名即静默覆盖丢掉前一份快照；现撞名时微秒位顺延（文件名仍按时间可排序），轮转清掉的才是真正最旧的一份
- `announcement_manager` / `card_sync_store` / `baike_ignore_store` / 四个维护仓库本轮无代码变更
