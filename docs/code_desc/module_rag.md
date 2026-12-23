# 模块：RAG 知识库（语料 / 向量索引 / 混合检索 / 索引精化 / 元规则维护）

> 对应目录：`src/rag/`、`src/business/rag/`、`src/business/maintenance/`（RAG 三文件）、`src/ui/maintenance/`、`src/scripts/`（语料构建与维护脚本）
> 代码基线：`cfa4453`（2026-12-23）。历史基线：`7bcaa6e`（2026-12-23 早）、`a5eca65`（2026-12-07）、`99d0d78`（2026-12-01）、`e7e59b0`（2026-11-21）、`1acaa76`（2026-11-20）、`a5fde97`（2026-11-18）。历史增量：commit `d1ff679`（2026-11-14）→ 2026-11-14 增量更新（含 `3c19e7e` RAG 索引编码器指纹双端校验）；`a63bc3c`（2026-10-23）→ 2026-10-23 增量更新（含 `2f4a529` RAG 域审查修复批——审计容错、建议线程并发收口、语料写前快照与用量补记；`3a8845f` 导入前备份与源结构校验加固并补规则确认服务测试；`25606a8` 放宽 rule_doc_panel.py 行数预算至 935；`9ccc2fc` 第二梯队审查修复批）
> 职责：维护游戏规则的三层语料资产，构建本地向量索引，向 AI 生成注入检索到的规则依据，并提供一套人工维护工作台

---

## 通俗概述

这个模块做的事情，可以类比成一个"游戏攻略编委会"：

1. **收集原始资料**。游戏官方的武将、卡牌、规则文档是"权威原文"，社区博主写的攻略和配队心得是"参考资料"。它们被原样存起来，不做改动。
2. **整理成便于查找的小卡片**。把大段原文拆成一块一块的"知识卡片"，每张卡片除了正文，还额外标注了"什么时机生效""触发条件是什么""目标是什么""特殊规则"等精化字段（卡牌块标注时机与触发条件，武将块标注时机、触发条件、目标与特殊规则）。这些标注一开始由程序按固定规则抽取，抽不全的再交给大模型或人工补齐。关键词与关联引用由构建脚本自动抽取，不参与精化。
3. **建一个能"按意思搜"的目录**。每一张卡片被转换成一组数字（一段文字变成一串数字），存进本地向量数据库。用户用大白话提问时，就能按意思相近的程度找到最相关的卡片，而不只是按关键词匹配。
4. **让 AI 有据可依地写作**。当软件批量生成武将攻略或武将相性评分时，先把最相关的卡片挑出来塞进提示词，AI 就能照着官方规则写，而不是凭想象编。
5. **提供维护工作台**。软件里有一整个"知识库维护"页面：可以看到每类资料是否需要重新生成、哪些数据源有问题、哪些卡片的标注还空着（叫"待精化"）、官方的规则母本文档有没有和数据对不上。发现问题可以一键跳转过去修。

分层上遵循数据仓库的三段式：原始资料（贴源层）→ 加工后的检索语料（明细层）→ AI 生成的攻略与相性（集市层）。集市层只写不读，绝不反哺回明细层——因为那是 AI 的产物，不是权威资料。

---

## 一、模块职责

本模块承担六个角色：

1. **语料资产分层管理** — 把数据文件按来源性质与加工程度归入贴源层（ODS）、明细层（DWD）与集市层（mart），并保证集市层不被回读加工
2. **语料构建管线** — 10 个生成脚本从权威原文产出 12 个语料 JSON 文件，全部由 `src/business/rag/task_defs.py` 的 `TASKS` 统一定义，调度脚本 `maintain_rag.py` 按文件指纹增量重跑；构建时按武将变更时间轴给每块打 `is_current` / `as_of` 版本戳
3. **向量索引基础设施** — 语料块规范化为文本、编码器抽象层（`embedder.py`：ONNX 默认 / sentence-transformers 回滚档）向量化、写入 ChromaDB 持久化集合；整目录重建语义（rmtree + 新建，清理孤立段）
4. **混合检索** — 元数据硬过滤（默认只召当前版本）+ 向量相似度 + 关键词兜底，经 RRF 排名融合与语料类型配额产出最终召回块
5. **RAG 注入 AI 生成** — 为攻略/相性生成提供检索块与提示词预算控制（实际提示词拼装归 `module_ai_batch.md`，本模块只到 `src/rag/retriever.py` 的召回边界）
6. **人工维护工作台** — 五个数据源编辑面板 + 元规则 T0 母本维护 + 索引精化三层架构 + 结构化审计驱动跳转

核心设计原则：**任务定义单一事实源**（`task_defs.py`）、**写盘一律原子**（委托 `src.data.json_repository.atomic_write_json`）、**UI 不持有业务逻辑**（清单归属、基线判定、线程编排全部下沉业务层）。

### 代码规模

- 测试模块：194 个含 `test_*` 函数的测试文件（`tests/` 下 py 文件共 198 个）
- 测试用例：2397 个 `test_*` 函数（2026-10-11 基线为 145 / 1626；2026-11-21 基线为 194 / 2375）

---

## 二、文件结构与分层对应

本章给出"文件属于哪一层"的完整归属表。分层判别标准是**来源性质 + 加工程度**，不是"是否被检索"——`data/rag_corpus/` 虽然被检索，但它是权威原文的理解整合产物，属明细层不属集市层。

### 2.1 分层模型

```
ODS（贴源·官方权威母本）
  │  build_*_corpus.py 加工
  ▼
DWD / DWS（加工语料，进向量库）
  │  混合检索召回 → 注入 prompt
  ▼
mart（AI 生成产物，只写不读，绝不反喂 DWD）
```

- **ODS（Operational Data Store，贴源层）**：官方原文原样入库，不做加工。改动即需人工操作。
- **DWD（Data Warehouse Detail，明细层）/ DWS（Data Warehouse Summary，汇总层）**：经脚本加工成检索块，可整体重建。
- **mart（Data Mart，集市层）**：AI 生成的最终产物，由 RAG 增强后重新生成覆盖。

### 2.2 ODS（贴源层，权威原文）

| 文件 | 说明 |
|------|------|
| `data/heroes.json` | 武将与技能权威源。磁盘实测 186 武将 / 461 技能（2026-09-30 新增谢灵运、陶渊明，74234a8） |
| `data/cards.json` | 官方卡牌 49 张 |
| `data/card_annotations.json` | 卡牌追加内容（与 `cards.json` 同为权威侧） |
| `data/card_points.json` | 卡牌点数花色：72 行牌面明细，`count` 合计 162 张；含 `judge_rules` 判定规则 |
| `data/equip_attrs.json` | 装备属性 26 件（`subtype` / `attack_range` / `distance_mod`） |
| `data/special_cards.json` | 专属牌 / 专属战法牌 / 特殊牌区 / 状态标记 / 概念 |
| `data/mjs_adjustments.json` | 武将变更时间轴（官方更新公告侧原始素材，非裁定权威 6 JSON 之一）：`import_hero_adjustments.py` 导入 A 类全量快照后按公告增量追加。顶层 4 键（`init_imported_at` / `init_source_last_updated` / `corpus_base_date` / `events`）；实测 144 事件（126 条 `source=init` + 18 条 `source=announcement`），是语料块版本戳与攻略过时判定的唯一依据 |
| `docs/元规则整理-完整版.md` | 规则侧 T0 母本（T0 指本项目内部约定的"权威母本文档"），`build_rule_corpus.py` 的唯一 source |

### 2.3 DWD / DWS（明细层）

| 文件 | 说明 |
|------|------|
| `data/rag_corpus/*.json` | 10 个语料任务产出的 12 个语料文件，脚本生成、可重建、进向量库。**git 跟踪范围（2026-09 收窄）**：仅含 `curated` 精化字段的 2 个文件纳入 git 版本控制——`武将RAG语料.json`、`卡牌RAG语料.json`；其余 10 个纯生成物语料退回 `.gitignore` 忽略 |
| `data/rag_corpus/*.md` | 每个语料 JSON 的同名 Markdown 双写（JSON 供检索，MD 供人工阅读与审计跳转） |
| `data/rag_corpus/核心规则摘要.md` | 仅 MD 无 JSON，**不入向量检索**，是"非 RAG 模式"的手维护规则速查兜底。git 豁免保持不变 |
| `data/rag_index/` | 向量索引（ChromaDB 持久化），**不入 git** |
| `data/rag_models/` | 嵌入模型缓存，**不入 git** |
| `data/raw_guides/jinxia/guides/` | 社区侧攻略 45 篇，已被 `build_guide_corpus.py` 加工成检索块 |
| `data/raw_guides/jinxia/combos/` | 社区侧配队素材（4 个 md + 2 个 csv），已被 `build_combo_corpus.py` 加工（csv 按 `utf-8-sig` 读；2026-12-22 前按 `utf-8` 读，带 BOM 时系列 csv 的 BV 号整列读空、手录 csv 解析出 0 行而任务显示成功——现系列 csv 读到数据行却 0 命中即构建失败） |
| `data/hero_classification.json` | AI 全量修订产物（文件自述 `note`：基于 `heroes.json` 技能文本逐将核对；`source` 指向 `data/武将分类20260724.md`，标注"2026-08-15 AI 全量修订"），`hero_categories` 200 键、`categories` 16 类（2026-11-18 快照；`a5fde97` 起分类条目不再携带 `typical_heroes` 字段） |

> **入库 ≠ ODS**：`hero_classification.json` 虽在 `data/` 下，但它是 AI 修订成果，权威性不成立，故归 DWD。链路为 `heroes.json`(ODS) → 分类快照 MD → `hero_classification.json` → `武将分类语料.json`(检索块)。

> **2026-09 git 跟踪范围收窄**：含 `curated` 精化字段的 `武将RAG语料.json` 与 `卡牌RAG语料.json` 纳入 git 版本控制（精化成果是人工维护资产，需版本追踪）；其余 10 个纯生成物语料退回 `.gitignore` 忽略；`核心规则摘要.md` 豁免保持不变；向量索引与模型缓存维持不入库。

### 2.4 mart（集市层，AI 生成产物）

| 文件 | 说明 |
|------|------|
| `data/guides.json` | 武将攻略，由 AI 经 RAG 检索 ODS+DWD 语料后生成 |
| `data/synergies.json` | 相性组合评分，同上 |

**只写不读**：这两个文件从不出现在任何 `build_*_corpus.py` 的 `sources` 中，也不进向量库。现有内容为旧版，将被 RAG 增强后的更高质量版本覆盖。

### 2.5 代码文件归属

```
src/rag/                          # 向量索引基础设施层
├── config.py                     # 路径 / 开关 / 检索参数 / KIND_MAX 类型配额 / 编码器后端
├── embedder.py                   # 编码器抽象：OnnxEmbedder（默认）/ STEmbedder（回滚档），
│                                 #   侧车哈希自校验、缺件熔断、单例缓存；encode 返回 np.ndarray
├── indexer.py                    # 语料规范化 + 向量化 + ChromaDB 写入（重建=整目录 rmtree）
└── retriever.py                  # 混合检索（向量 + 关键词 RRF 融合；trace 插桩可观测）

src/business/rag/                 # 业务层（11 文件，本模块全部）
├── task_defs.py                  # 语料任务单一事实源（10 任务）
├── corpus_freshness.py           # 语料新鲜度判定单一事实源（task_states / index_state /
│                                 #   stale_summary 欠账摘要 / rag_generation_enabled，1acaa76 新增）
├── corpus_validity_service.py    # 语料有效性判定（攻略/配队待判定推导、判定证据装配、判定写回，
│                                 #   AI 预判结论模型 Prejudgment，2026-12-17 新增）
├── validity_prejudge_service.py  # 语料有效性 AI 预判（提示词装配/结果解析/本地缓存与依据指纹，纯函数，
│                                 #   2026-12-20 新增）
├── retrieval_diagnostic.py       # 检索诊断业务服务（diagnose 纯 dict + QThread worker）
├── refinement_service.py         # 索引精化纯函数（扫描 / 建议 / 写回）
├── refinement_session.py         # 索引精化会话状态（三池 + 双基线）
├── suggest_controller.py         # LLM 建议 Qt 线程编排
├── rule_doc_service.py           # 元规则 T0 母本维护纯函数
├── audit_service.py              # 结构化审计（AuditIssue；时效三类条目 target 挂结构化命中清单）
└── hero_brief.py                 # 武将概要视图（技能文本格式归位）

src/business/maintenance/         # 本模块占 3 文件
├── corpus_services.py            # 四个数据源写路径薄服务
├── classification_suggest.py     # 武将分类 LLM 建议
└── rule_doc_ops_service.py       # 元规则确认行校验与确认清单落盘

src/ui/maintenance/               # 维护工作台 UI（全部）
├── maintenance_workspace.py      # 工作台外壳（左栏导航 + 右工作区 + 折叠日志；头部历史下拉；可挂页内工作区页）
├── rag_maintenance_panel.py      # 业务逻辑：语料与索引状态 / 本周待办条 / 一键重建 / 执行历史快照
├── weekly_todo_banner.py         # 本周待办条（六步排版与按钮；步骤换算在 maintenance_todo_badges，2026-12-19 新增）
├── maintenance_workbench_host.py # 页内工作区承载（索引精化 / 有效性判定的实例复用、放大还原、语料目录监听，2026-12-19 新增；
│                                 #   转发判定页的 AI 预判请求并在预判结束后刷新判定页，2026-12-20）
├── readonly_viewer_dialog.py     # 只读文本查看对话框（语料内容查看 + 执行历史回看共用，6db5355 新增）
├── suggest_progress_dialog.py    # 批量 LLM 建议非模态进度小窗（dc377e6 新增）
├── retrieval_diagnostic_dialog.py # 检索诊断只读抽屉（11 列候选去向表 + 武将过滤 + 与上次结果对照）
├── index_refinement_dialog.py    # 索引精化工作台（范围/选中/保存编排 + 时效复核定位导航 + 建议进度小窗；由 workbench_host 承载为页内工作区）
├── refinement_vocab.py           # 索引精化渲染词汇表（字段标签/提示/状态色，对话框与 pane 共用）
├── refinement_list_pane.py       # 清单区 pane（搜索/筛选/表格填充，纯渲染）
├── refinement_editor_pane.py     # 编辑区 pane（条目头/原文/字段卡片构建，纯渲染）
├── corpus_validity_dialog.py     # 语料有效性判定工作台（总览/类型切换 + 清单/详情编排；2026-12-20 起清单可按武将归并、详情区两页、
│                                 #   AI 预判结论展示与「全部判有效」；由 workbench_host 承载为页内工作区）
├── validity_list_pane.py         # 判定页清单区 pane（搜索/分组/武将/状态筛选 + 表格，纯渲染；按武将行与按条目行同一张表）
├── validity_hero_pane.py         # 判定页武将详情 pane（调整证据只展示一次/名下条目/整将判定/AI 预判徽标与点名标色，纯渲染，2026-12-20）
├── validity_detail_pane.py       # 判定页条目详情 pane（基线横幅/调整对比/正文/判定操作，纯渲染）
├── validity_evidence_view.py     # 调整证据视图（限高滚动、高度贴合内容；武将详情与条目详情共用，2026-12-20）
├── validity_vocab.py             # 判定页渲染词汇表（状态文案/总览文案/证据 HTML/武将行与横幅文案/AI 预判徽标文案）
├── rule_doc_panel.py             # 元规则母本四个子页签
├── card_points_panel.py          # 卡牌点数维护面板
└── equip_attrs_panel.py          # 装备属性维护面板

src/scripts/                      # 语料构建与维护脚本（见 4.5 参数表）
                                  #   + export_embedding_onnx.py（ONNX 编码器导出链，dev）
                                  #   + rag_eval_history.py（评估历史 JSONL，纯库无 CLI）
```

> **物理位置说明**：知识库数据源维护面板的文件**跨目录分布**。`hero_classification_panel.py`（武将分类）与 `special_cards_panel.py`（专属牌）自 `977a8dc` 起位于 `src/ui/maintenance/`；两者的宿主都是 `src/ui/maintenance/maintenance_workspace.py` 装配的同一个工作台，由 `rag_maintenance_panel.py` 统一创建实例并接入左栏导航。精化字段契约 `corpus_fields.py` 已迁至 `src/data/`（字段集单一事实源归数据层，见 4.2）。

---

## 三、核心逻辑

本章按数据流向分八小节：先讲语料怎么生成、索引怎么建、检索怎么做，再讲索引精化与元规则维护两条人工工作流，最后讲数据源编辑与审计。

### 3.1 语料构建管线

语料由 `src/scripts/` 下的生成脚本产出，全部依赖 `rag_script_io.py` 提供的公共工具：`setup_stdout()` 统一 stdout UTF-8、`load_json()` 带 UTF-8-SIG（带 BOM 的 UTF-8）容错、`save_json()` 委托原子写。脚本日志分两层：`get_script_logger()` 只取命名 logger 并阻断传播（惰性——import 时不 mkdir、不开 FileHandler，避免 Windows 句柄锁栓住测试进程），`install_crash_logger()` 在脚本入口装好 FileHandler（DEBUG+ 写 `logs/rag/<script>.log`）并把未处理异常落文件、stdout 只留一行 ❌，返回恢复函数供测试 `finally` 还原 `sys.excepthook`。stdout 是 QProcess 进度契约，诊断信息一律走 logger 不占 stdout 协议通道。

**块 ID 稳定性是设计红线**，因为索引精化按 `block_id` 定位块：武将技能块用 `hero_{id}_skill_{技能名}`（用技能名而非数组序号，技能调序或增删不改变精化块定位）；元规则章节块 `rule_section_{章}` / `rule_section_{章}_{节}`、FAQ 块 `faq_%03d`（编号单调递增不回收，废弃条目划线保留编号）、术语块 `term_{名称}`；组合块 `combo_{A}_{B}`（武将名排序保证唯一；孟尝君+黄月英深解按曲拆 `_1..4`）；攻略块 `guide_{hero}_{i}`（按 `##` 章节序号）。

**跨任务联动**：`build_equip_attr.py` 除了产出装备属性语料，还会回写 `卡牌RAG语料.json`（把装备细分/攻击范围/距离修正注入装备牌块）。因此 `task_defs.py` 把 `卡牌RAG语料.json` 登记为"装备属性语料"任务的 source 之一，确保装备属性变更后卡牌语料也不会被判为最新。

**索引字段的两条来源**：

1. **规则抽取**（`build_rag_corpus.py`）—— `TIMING_PATTERNS` 三段正则抽时机、`FIXED_TRIGGER_PATTERNS` 固定句式 + `FIXED_TRIGGER_REGEXES` 抽触发条件、`TERMS`（按长度降序避免短词先命中）抽关键词、`RULE_MAP` + 牌名扫描抽关联引用。
2. **人工精化 / 大模型精化**（`refinement_service.py`，见 3.5）。

**精化成果不被重建冲掉**：`rag_curated.merge_curated(blocks, old_json_path)` 在 build 脚本写文件前调用，把旧语料中同 `block_id` 的 `curated` 覆盖回新生成块的顶层索引字段并保留 `curated` 字段。带 BOM 的旧语料按 `utf-8-sig` 照常读出。旧语料存在却读不出（JSON 半截 / 不是 UTF-8 / 根不是数组）时中止构建——打印原因与文件位置、退出码 1，不覆盖该文件（2026-12-22；此前静默当作「没有精化」接着写盘，精化结果的唯一副本被冲掉而任务仍显示成功）。武将 / 卡牌两个脚本的 `.md` 伴文件在合并之后渲染（2026-12-22；此前先渲染 `.md` 再合并，语料查看器优先读的伴文件是合并前的规则抽取值，与入索引的 json 不一致）。

**语料块版本戳（时间轴接入）**：版本元数据唯一事实源是 `data/mjs_adjustments.json`，由 `import_hero_adjustments.py` 一次性导入外部抓取的 A 类全量快照（`source=init`）后回填 `data/announcements.json` 中快照截止日（`init_source_last_updated`）之后的 `hero_related` 公告（`source=announcement`，经 `build_timeline_events()` 提取）；运行期由公告捕获增量追加，按 `ref` / `(date, hero)` 幂等去重。`CORPUS_BASE_DATE`（人工推进的时间基线，当前 `2026-08-28`）是全量语料块的默认 `as_of`。两类打戳规则不同：

- `stamp_hero_block(block, hero, timeline)` —— 武将语料块由当前 `heroes.json` 构建，恒为当前版本（`is_current="true"` / `as_of=CORPUS_BASE_DATE`）；另写 `last_change_date` 供审计比对 heroes.json 是否跟得上公告，该字段不入检索元数据。
- `stamp_guide_block(block, prev_as_of, prev_md5, timeline)` —— 攻略块先算 `content_md5`：文本未变则沿用旧 `as_of`，变了重置到基线（避免整批攻略因一次重建被误判过时）。再取 `changes_after(hero, as_of)` 之后的变更并**排除 `change_type="新增"`**——"新增"是武将登场本身而非技能调整，登场后生成的攻略必然提及登场技能名，若计入会导致新武将攻略被永久排除出检索。块文本提及被改技能名则 `is_current="false"` 并写 `staleness_reason`（硬证据，检索默认排除）；仅有武将级时间漂移则 `is_current="true"` 并写 `staleness_hint`（软提示，仍参与召回）。
- **人工有效性判定优先于自动判定**（2026-12-17）：块上绑定于当前正文指纹的 `validity`（见 3.11）生效时，`stamp_guide_block(..., prev_validity=)` 的比较基线取 `max(as_of, reviewed_at)`——确认过有效的块不再被旧调整自动打回过时；判失效的块恒 `is_current="false"`（`staleness_reason="人工判定失效(日期)[：备注]"`），直到人工翻案。登场「新增」事件的排除口径抽为 `adjustments_after()`，攻略版本戳与待判定推导共用。**措辞级调整同样不作依据**（2026-12-20，`is_wording_only(event)`）：每个技能都带修改前后文本、且各自去掉标点与空白后完全相同才算措辞级——有技能看不出改了什么（只有文字说明、缺修改前或后文本）或含实质改动的不算；`+ − × →` 这类符号不当标点，紧贴数字的 `- / %` 与夹在数字间的 `. , :` 是数值的一部分、同样保留（「上限-1」不等于「上限1」）；`adjustments_after()` 默认滤掉（`keep_wording_only=True` 取回留痕），`stamp_guide_block` 因此不会因措辞级调整把块打成过时或留提示。组合语料块由 `stamp_combo_block(block, prev_block)` 记 `content_md5`（内容字段 md5），正文未变沿用旧块判定。

`indexer.load_all_blocks()` 对所有语料块统一兜底注入 `is_current` / `as_of`（缺省 `CORPUS_BASE_DATE`），`retriever.build_search_where()` 默认叠加 `is_current='true'` 硬过滤，因此检索**默认只召当前版本**。

**增量调度**（`maintain_rag.py`）：`file_fingerprint()` 对文件源取 `(md5, size, mtime)`，对目录源（如 `raw_guides/jinxia/guides/`）聚合内部全部文件的相对路径 + 内容 md5（Windows 上不能直接 open 目录）；`task_changed()` 同时检查依赖源与脚本自身；状态落盘到项目根 `.rag_state.json`。关键防护：`update_state_fingerprints()` 让失败任务及其依赖路径一律保持旧指纹，否则失败任务的变更被"洗掉"后会永久跳过，坏语料一直驻留。

### 3.2 向量索引与嵌入

`src/rag/config.py` 定义路径与参数。编码器经 `RAG_EMBEDDING_BACKEND`（环境变量 > `config.env` > 默认 `"onnx"`）选择后端：

- **onnx（默认）**：`OnnxEmbedder` 走 onnxruntime CPU 推理 + `tokenizers` 直读 `tokenizer.json`，运行期完全不 import torch / transformers / sentence-transformers。模型三件套（`model.onnx` / `tokenizer.json` / `sha256.json` 侧车）位于 `data/rag_models/onnx`（`config.ONNX_MODEL_DIR`）；**构造即校验**——三件套缺失或哈希与侧车不符直接 `RuntimeError` 熔断，错误信息带修复指引 `python -m src.scripts.export_embedding_onnx`，阻止"带病运行产出与索引不同源的向量"。推理线程数 `RAG_EMBED_THREADS`（默认 4，`SessionOptions.intra_op_num_threads`），设备恒 CPU。池化取 CLS（`hidden[:, 0]`，右 padding 保证 CLS 恒在 0 位）后 L2 归一化。
- **st（回滚档）**：`STEmbedder` 保留原 sentence-transformers 行为（`SentenceTransformer(config.EMBEDDING_MODEL, device='cpu')`）。模型查找顺序：项目内 `data/rag_models/modelscope` → 环境变量 `RAG_MODEL_DIR` → 环境变量 `MJS_EMBEDDING_MODEL` → 在线下载 `BAAI/bge-small-zh-v1.5`，由 `_find_local_model()` 定位。`HF_HOME` / `SENTENCE_TRANSFORMERS_HOME` / `HF_ENDPOINT` 三个 setdefault 仅此档需要。

两个实现共享同一 `encode` 契约不变量（供 retriever 的 `q.tolist()` 与 indexer 的批量编码消费）：单字符串返回一维 `(D,)`、列表返回 `(B, D)` 的 `np.float32` ndarray、空列表返回 `(0, 0)`、归一化后余弦相似度等价于内积。`get_embedder()` 锁内按后端单例派发，未知后端直接 `RuntimeError`。模块级 `encoder_fingerprint()` 返回当前编码器身份（onnx = 侧车记录的 `model.onnx` sha256 前 12 个十六进制位；st = 模型名），只读侧车记录值、不实例化模型，供 indexer 建索引盖章与 retriever 建连比对共用。三件套由 `src/scripts/export_embedding_onnx.py`（dev 依赖 torch/onnx）从同一份源权重导出：opset 18 + 动态 batch/seq 轴、两条不等长校准样本（防 dynamo 把 batch/seq 维专门化）、`do_lower_case` 按 `sentence_bert_config.json` 对齐 + `strip_accents=False`（保证与 ST 运行时分词逐 token 一致）、权重内联回单文件；`--int8` 追加动态量化（S7 裁决维持 fp32 打包，int8 不入包），导出幂等（文件存在且哈希与侧车一致即跳过）。

`indexer.build_index(rebuild=True)` 四阶段执行：

1. **加载语料** —— `load_all_blocks()` 遍历 `CORPUS_FILES`（12 个文件 × 对应 `_norm_*` 规范化函数）。缺文件只记 warning 跳过；规范化块数与源数据条数不一致直接抛 `ValueError`；块 ID 重复抛 `ValueError`（重复会让 Chroma 覆盖或写入失败）。统一注入版本元数据 `is_current` / `as_of`（默认 `CORPUS_BASE_DATE`）。
2. **加载编码器** —— `get_embedder()`（日志报 `backend=onnx|st`）。
3. **向量化** —— `model.encode(docs, batch_size=32, normalize_embeddings=True)`。
4. **写入 ChromaDB** —— 集合名固定 `mjs_rag_v1`，`metadata={'hnsw:space': 'cosine', 'description': '名将杀 RAG 语料', 'encoder_fingerprint': encoder_fingerprint()}`——给索引盖"出生章"（onnx=侧车 `model.onnx` sha256 前 12 位，st=模型名），使索引向量与编码器的同源性可被代码校验。HNSW（Hierarchical Navigable Small World，可导航小世界图）是 ChromaDB 的向量近似最近邻索引结构；`hnsw:space` 指定距离度量。批量 `BATCH=200`。

**重建与增量语义不同**：`rebuild=True`（2081b5b 起）不再 `delete_collection`，而是 `shutil.rmtree(config.CHROMA_DIR)` 整目录删除 + 新建——`delete_collection` 会遗留孤立段目录（实测累计 21 组，索引体积 80.9MB→14.8MB）；rmtree 抛 `OSError` 时转 `RuntimeError("旧索引目录…删除失败，请关闭占用该目录的程序后重试")` 中止，不静默在残留旧向量上继续；`PersistentClient` 在 rmtree 之后才创建。`rebuild=False` 则做集合同步：新增 `add` / 交集 `update` / 过期 `delete`，保留 collection 结构与 HNSW 索引；**同步前先校验集合 `encoder_fingerprint`**——缺章的旧库或指纹失配（换过编码器/重导出）均 `RuntimeError` 中止并指引全量重建，跨编码器的增量 add/update 只会把异源向量越混越深。

### 3.3 混合检索

`Retriever.collection` 建连（首次访问）即校验集合 `encoder_fingerprint`：缺章（旧版本构建）或与当前编码器失配直接 `RuntimeError` 并带重建指引（`python -m src.rag.indexer`）——换编码器后旧索引的相似度全盘失真且无自曝，宁可拒绝服务也不静默错配；错误经检索诊断抽屉呈现给用户，AI 生成路径（rag_prompt）按既有降级语义转为"无 RAG + 告警日志"。

`Retriever.search(query, heroes=None, top_k=None)` 三路取块再融合：

1. **元数据硬过滤** —— `build_search_where(heroes)` 构造 Chroma `where` 条件，默认只召当前版本（`is_current='true'`），叠加武将名 `$in` 硬过滤保证人物召回。
2. **向量相似度** —— 查询先拼 `EMBEDDING_QUERY_INSTRUCTION`（"为这个句子生成表示以用于检索相关文章："），`normalize_embeddings=True` 编码；返回 `score = 1 - cosine distance`（余弦距离为 0 表示方向完全一致，故 1 减距离可转为相似度）。低于 `MIN_VECTOR_SCORE=0.25` 的块直接丢弃。
3. **关键词兜底** —— `_keyword_hits()`：静态 `KEYWORDS`（约 60 个规则高频状态/术语词）走惰性构建的倒排索引；查询里出现的武将/技能/牌名/术语名保持线性扫描。命中数乘以 `KEYWORD_BONUS=0.15` 得到绝对加分。

**RRF 融合**（Reciprocal Rank Fusion，倒数排名融合）：两路各自按分数降序排名，融合分 = `1/(RRF_K + rank)`，`RRF_K=60`。同一块两路都命中则两项相加，来源标记为 `vector+kw`。之所以用名次倒数而不是原始分数相加，是因为向量分数（0~1 连续）与关键词加分（0.15 的整数倍）量纲不同，直接相加会让某一侧主导结果。

**融合后的统一补齐**：关键词兜底走内存索引，绕过了向量侧的 `where` 过滤，因此融合后统一补回 `heroes` 硬过滤与 `is_current` 剔除，再对纯关键词块施加 `MAX_KEYWORD_ONLY=3` 的数量上限（RRF 单边分天然靠后，此上限仅防数量失控），最后 `_apply_kind_quota()` 按 `KIND_MAX` 类型配额截取 `top_k`。

**检索 trace 可观测（2081b5b）**：`search(query, heroes, top_k, trace=None)` 新增可选 trace 参数——传列表时逐候选记录 `block_id / kind / hero / score(4位) / source / rrf(5位) / is_current / as_of / dropped / text`（text 为语料正文，2026-12-23），覆盖五个丢弃点：`below_threshold`（向量分低于阈值）、`not_current`（非当前版本，优先于 hero_filter 判定）、`hero_filter`（武将过滤）、`max_keyword_only`（纯关键词超限）、`kind_quota`（类型配额）；保留块 `dropped=None`。`trace=None`（默认）零开销，返回结构与旧版逐块一致（有专门测试锁定）。CLI 侧 `python -m src.rag.retriever --query … --explain` 打印每条候选去向与保留/丢弃计数，用于定位语料/索引变动前后的召回差异。

### 3.4 RAG 注入 AI 生成

本模块的边界止于"召回块"。`Retriever` 对外提供两种召回口径：

- `search(query, heroes, top_k)` —— 按问题召回，`top_k` 默认 `TOP_K=12`
- `hero_blocks(hero)` —— 按武将名**全量**召回该武将的语料块（攻略/相性生成用，保证人物召回完整，不走相似度阈值）

提示词预算常量集中在 `config.py`：`MAX_PROMPT_CHARS=12000`（注入提示词的语料块总字符预算）、`RAG_PROMPT_CHARS=6000`、`RAG_SYNERGY_PROMPT_CHARS=6000`、`RAG_BROWSER_PROMPT_CHARS=3000`（浏览器自动化模式的收窄预算）。具体拼装逻辑（按 kind 分"官方硬依据 / 社区参考"两段、社区池 combo 优先 guide、官方未用块滚给社区）位于 `src/scraper/ai/rag_prompt.py`，归 `module_ai_batch.md`。

`KIND_MAX` 保证召回结果类型多样，不被单一语料占满：`hero` 6、`card` 2、`rule` 2、`faq` 2、`combo` 3、`guide` 2、`term` 1、`special` 1、`cardpt` 1、`equip` 1、`modify` 1、`classification` 1（共 12 类，与 `CORPUS_FILES` 一一对应）。其中 combo / guide 两条是社区素材配额（设计点 B）：组合块**不贴单值 `hero` 元数据**（避免 post-filter，即召回后再按条件筛选，丢掉配队中的一侧武将），但贴 `heroes: [hero_a, hero_b]` 列表供过滤；攻略块贴 `hero` 保证生成该武将时必召回。

### 3.5 索引精化三层架构

语料块的精化字段集由 `src/data/corpus_fields.py` 统一定义（字段契约单一来源）：

| 字段集 | 字段 | 适用 |
|--------|------|------|
| `CARD_FIELDS` | `("timing", "trigger_condition")` | 卡牌块 |
| `HERO_FIELDS` | `("timing", "trigger_condition", "target", "special_rules")` | 武将块 |
| `CURATED_FIELDS` | `HERO_FIELDS` | 精化写回 |
| `fields_for(kind)` | 按块类型返回对应字段集 | 统一接口 |

> `keywords` / `related` 已从精化模型中退出（构建时自动抽取，精化工作台不再维护）。旧版 `INDEX_FIELDS = ("timing", "trigger_condition", "keywords", "related")` 已替换。

逻辑下沉为三层，对话框只负责渲染与交互确认：

**① 纯函数服务层 `refinement_service.py`**

`PendingBlock` dataclass：`corpus`（语料文件名）、`block_id`、`name`（卡牌块从 `block_id` 取 `card_{id}_{name}` 的卡名段，无名称字段时回退）、`kind`、`text`、`fields`（字段集元组）、`missing`（缺失字段列表）、`method`、`updated_at`。

`RefinementUpdate` dataclass：`timing` / `trigger_condition` / `target` / `special_rules`（四字段，按 `fields_for` 取子集）+ `method` + `updated_at`。

`scan_blocks(corpus_dir)` 一次扫描 `REFINABLE_FILES`（`卡牌RAG语料.json` / `武将RAG语料.json`）并**三分类**（读文件全程持 `_CORPUS_LOCK` 进程内互斥，Windows 下 `os.replace` 与并发读同文件会 `PermissionError`）：

- `pending` 待精化 —— 无 `curated` 且任一精化字段为空
- `curated` 已精化 —— 有 `curated`（此时 `fields` 以 `curated` 已有键为权威；缺键时回退读顶层，存量 curated 无 `target`/`special_rules` 键时不会静默清空）
- `normal` 普通块 —— 无 `curated` 且精化字段全非空

`list_pending()` / `list_curated()` / `list_normal()` 三方法供 UI 按分类读取。

`suggest_one(block, generator)` 用 `REFINEMENT_SYSTEM_PROMPT` 提示 LLM 输出字段 JSON，经 `extract_json()` 解析；调用 `generator.complete()` 时传 `label=block.block_id`（供上游日志定位）；`_to_update()` 截断上限按字段集动态计算，同时对每条 LLM 输出条目做 `_clean_item()` 清洗（空白折叠为单空格、剔除控制/零宽字符、限长 `MAX_ITEM_CHARS=100`——防超长文本污染 embedding 与检索排序；清洗后为空的条目丢弃）。

`apply_curated()` / `clear_curated()` 原子读写语料文件：读-改-写全程持 `_CORPUS_LOCK`，写前调 `snapshot_to_backups(path)` 把原文件快照到同目录 `backups/`（语料出 git 后的唯一本地回滚点；快照失败宁可让本次保存失败也不无备份覆写）。

**② 会话状态层 `RefinementSession`（纯 Python，无 Qt 依赖）**

持有**三池清单**、**双基线**与**行状态**：

- 三池：`_pending` / `_curated` / `_normal`，由构造时一次 `scan_blocks()` 初始化；`_total` 为初始待精化总数，作为进度条分母，不随保存/跳过变化
- 磁盘基线 `saved_baseline`：`block_id → {field: 文本}`，判定"是否真的改了"的依据
- LLM 基线 `llm_baseline`：本次会话的 LLM 建议内容，判定精化来源（`llm` 还是 `manual`）的依据
- 行状态 `row_states`：`pending` / `suggested` / `modified` / `refined` / `generated` / `stale`（待复核）/ `failed`（建议失败，2026-12-23），文案与颜色映射归 UI 层

`apply_updates(updates_by_file)` 按语料文件分组批量写回：**单文件失败不迁移其任何块**（内存与磁盘保持一致），其他文件正常保存，返回 `(成功块数, {文件名: 错误})`。

**③ Qt 线程编排层 `SuggestController`**

持有 worker 引用链与 generator 善后，dialog 销毁不连带析构运行中的线程。四个关键防护：① `SuggestWorker` 的 `LIVE_WORKERS` 引用**在 `__init__` 即注入**（若等 `run()` 内才 add，`start()` 与 `run()` 执行之间的窗口里 GC 会析构 running QThread，Qt6 qFatal）；`finished` 信号经 `_retire()` 安全退场（`LIVE_WORKERS.discard` + `deleteLater`）；② `cancel_and_shutdown()` 不立即 close generator——worker 可能正处于 httpx 请求中，另一线程关闭 client 会破坏连接池（`RuntimeError: client has been closed`）——等 `worker.wait(1000)` 确认线程退出后才释放，仍在运行则转 `_zombies` 列表持续持有（防 QThread 在 `run()` 未结束时析构导致进程崩溃）；生成器释放挂到该 worker 自身的 `finished` 上延迟执行（闭包捕获本轮实例，不触碰此后新一轮的 `self._generator`）；③ `_on_worker_finished()` 用 `self.sender() is not self._worker` 拦截迟到 `finished`——取消后僵尸线程的迟到信号若不拦截，会清空新一轮的 worker 引用、关闭新生成器并误发 `finished`（提前"宣告完成"）；④ `_on_result_ready()` 同款来源校验（a2eee24）——取消后僵尸线程的迟到**结果**若计入当前轮，新一轮的进度与失败数会虚增，还会被以新一轮的 `is_single` 转发（单块建议时回填编辑框、弹出不属于它的失败框）；迟到结果改经 `stray_result_ready(block, update)` 信号原样转交宿主（已完成的建议不浪费），无信号来源的直接调用按当前轮处理。

`is_single` property（dc377e6）透出当前轮是否单块建议——宿主据此区分单块/批量渲染按钮反馈（单块运行中按钮文字「建议中…」，批量另开进度小窗），不再由对话框自记状态。

### 3.6 元规则 T0 文档维护

`docs/元规则整理-完整版.md` 是规则知识库的 T0 母本，原则是**只增不删、机器校验**。`rule_doc_service.py` 提供纯函数，命令执行由 UI 层 `rule_doc_panel.py` 用 QProcess 完成：

| 工作流 | 脚本 | 业务层职责 |
|--------|------|-----------|
| 文档校验 | `audit_rule_doc.py` | `parse_audit_output()` 解析 `[ERROR]/[WARN]/[INFO]` 行与"汇总："行；`audit_issue_counts()` 统计级别 |
| 数据段同步 | `sync_rule_stats.py` | `parse_sync_diff()` 读 `--json` 差异报告（段/行号/类型/旧值/新值）；`sync_json_path()` / `confirmed_diff_path()` 定位两个隐藏文件 |
| 变更提案 | `propose_rule_changes.py` / `apply_rule_proposal.py` | `list_proposals()` / `parse_proposal()` / `doc_target_line()` / `doc_section_context()` / `doc_line_at()` / `doc_context_around()`；`update_proposal_item()` 原位更新条目 |
| 疑难登记 | 无脚本（本地待办） | `load_pending()` / `add_pending()` / `pending_to_proposal()`（转 FAQ 新增提案） |

`sync_rule_stats.py` 处理六个数据段 `SECTION_NAMES = ('0.1', '0.2', '3.1', '3.2', '3.5', '5.2')`，其中 `3.1/3.2` 是时机频次、`3.5` 是"每种牌限 1 次 / 首次类 / 累计阈值"（checkpoint 段仅报告不自动应用）。`rule_doc_service._doc_lines()` 带 mtime 缓存，文档未变化时不重复整文件读取；缓存键在读取之后再取 stat 且读取期间 mtime 变化即重读，杜绝 stat→read 两步竞态把新内容配旧键。

**快照读写公共层 rule_doc_snapshot.py（commit `d43d549` 下沉）**：

`.rule_doc_snapshot.json` 的格式与读写（构建 / 写入 / 加载 / 计数）原先分居 `audit_rule_doc.py` 与 `sync_rule_stats.py` 并互相函数内延迟导入，形成运行期互引环（`scripts.sync_rule_stats` ↔ `scripts.audit_rule_doc`）；下沉至本模块后两个脚本均只向下依赖，环消除。私有助手（`norm` / `chapters`）在此即为跨脚本 API，故去掉下划线前缀。

| 接口 | 说明 |
|------|------|
| `doc_md5(path)` | 文档 MD5 哈希 |
| `norm(content_lines)` | 行列表规范化（去首尾空行） |
| `chapters(doc_path)` | 扫描 `##` 章标题，返回 `[{'no': int, 'title': str}]` |
| `load_snapshot(path)` | 加载快照（不存在或解析失败返回 `None`，按无快照处理） |
| `snapshot_counts(path)` | 供 `maintain_rag.py` 使用：返回语料文件名 → 快照期望块数 |
| `build_snapshot(doc_path, root)` | 构建快照：解析文档生成章节/块/FAQ/术语计数 |
| `write_snapshot(snap, path)` | 写入快照 JSON（UTF-8 / LF / indent=2；2026-12-22 起经 `atomic_write_json` 原子写，写到一半被杀不留截断快照） |

### 3.7 数据源编辑与原子写回

五个可编辑数据源面板的写路径经 `corpus_services.py` 的四个薄服务中转，把 UI 与 `src/data` 仓储解耦；读写规则仍集中在仓储的原子写/回滚实现中，读查询经 `service.repository` 透传。

**两种保存语义**：卡牌点数、专属牌、装备属性是"**方法即落盘**"（每次 add/update/delete 立即写盘）；武将分类是"**内存修改 + 显式保存**"（面板 `mark_dirty` 后统一 `save()`），`ClassificationService` 单独只暴露 `save()` 与分类增删改方法。

底层统一委托 `src.data.json_repository.atomic_write_json()`：`mkstemp` 生成同目录唯一临时文件 → 写入后 `flush + fsync` → `os.replace` 原子替换；任一异常清理临时文件并重新抛出，原文件保持不变。写盘失败时仓储 `_save_or_rollback()` 恢复内存快照，避免"看似失败、实际已变"的脏状态。

`hero_brief.load_hero_briefs(root, fallback_names)` 是跨面板共享的武将概要视图，返回 `(names, positions, skills)` 三元组。技能文本格式 `名称：描述　结算：settlement` 是 RAG 语料域知识，归位业务层后 UI 不再自行拼接。

**归类/专属牌名单同步（241e965）**：爬虫更新 `heroes.json` 后，`rag_maintenance_panel.py` 的归类/专属牌名单随刷新入口自动同步加载，无需手动重建语料或手动刷新面板。

### 3.8 审计与工作流

`audit_service.audit_summary(root, pending_refinement=None)` 返回 `AuditIssue` 列表（frozen dataclass，含 `kind` / `message` / `severity` / `target_tab` / `target` / `count`），供 UI 渲染跳转按钮。`severity` 为 `error` 的条目（数据文件缺失 / 无法解析 / 结构非法、审计自身失败）在左栏角标标红、横幅展开时排在待办前；`count` 是待处理对象数（左栏角标与精化按钮取数用，2026-12-19）——`target` 为结构化清单的取其长度，其余在产生条目处直接给出，界面不解析文案取数。`pending_refinement` 参数允许调用方传入已算好的待精化清单，避免同一轮刷新重复读语料文件。**审计自身容错**：`audit_summary()` 整体包裹 `try/except`——收集函数对畸形数据的未预见缺陷降级为单条 `audit_self_failed` 提示（审计功能最该发挥作用的时刻恰是数据变坏时，不能让坏数据把整个"知识库维护"页刷成崩溃）；实际校验逻辑委托私有 `_audit_summary()`。此外 `heroes.json` / `special_cards.json` 根结构异常（非数组）抛 `ValueError` 走 `*_unreadable` 分支，不静默通过；`hero_classification.json` 根不是对象同样抛 `ValueError` 走 `classification_unreadable`（2026-12-22：此前「已归类」为空集，全部武将被判成「未归类」，文件损坏这个真问题没有任何提示）；`collect_card_points()` / `collect_equip_attrs()` 对非对象条目与计数非数值降级为 `bad_row` kind 跳过并提示，不抛异常；`collect_unclassified()` 过滤无名条目（`None`）防 `sorted` 因 `None` 与 `str` 比较抛 `TypeError`；`_maybe_int()` 容错 `int()` 解析失败返回 `None`。`collect_timeline_risk_messages()` 对 `heroes.json` 根不是数组 / 条目不是对象按读失败跳过（2026-12-22：此前抛出的 `AttributeError` 会让整份审计塌缩成单条 `audit_self_failed`）；`heroes.json` 读失败时专属牌的 `unknown_hero` 校验同样跳过——空名单会把引用的武将全部误报，与「引用校验已跳过」的提示自相矛盾。

**校验清单**（校验规则的花色/点数/张数/件数/细分类型/距离修正常量全部取自 `src/data` 各仓储，单一事实源）：

| kind | 校验内容 | 跳转目标 |
|------|---------|---------|
| `pending_refinement` | 索引字段待精化块数（排在第一位） | 直接打开索引精化对话框 |
| `unclassified_hero` | `heroes.json` 中未在 `hero_categories` 归类的武将 | 武将分类，`focus_unclassified()` |
| `orphan_category_key` | 分类表引用了 `heroes.json` 中不存在的武将（反向校验） | 武将分类 |
| `unknown_hero` | 专属牌 `hero` 字段引用未知武将 | 专属牌，`focus_item()` |
| `missing_settlement` | 专属牌/战法牌缺结算详情（"死士"为非实体牌标记，豁免） | 专属牌，`focus_item()` |
| `card_points_*` | 结构 / 总张数 162 / 异常花色 / 异常点数 / 记录非对象或计数非数值（`bad_row`，跳过并提示） | 卡牌点数 |
| `equip_attrs_*` | 结构 / 件数 26 / 细分类型 / 距离修正 / 记录非对象（`bad_row`，跳过并提示） | 装备属性 |
| `audit_self_failed` | 审计自身异常（收集函数对畸形数据的未预见缺陷） | 无跳转（提示检查各数据文件结构） |
| `hero_corpus_stale` | 武将语料内容落后于 `heroes.json`（文本过期 / 缺失 / 多余技能块），统计在 `corpus_freshness.collect_stale_hero_corpus` | 横幅「重建武将语料」直接执行（`--only 武将语料`，无落点页签；2026-12-19） |
| `heroes_unsynced` | `heroes.json` 的 `last_updated` 早于该武将最近一次官方调整（疑未同步；原 `timeline_risk` 的一支，2026-12-19 拆分） | 横幅「去更新武将数据」→ `hero_update_requested` 信号经主窗口打开公告更新对话框 |
| `timeline_missing` | 武将变更时间轴未初始化（缺 `data/mjs_adjustments.json`；原 `timeline_risk` 的另一支） | 横幅「查看说明」→ `corpus_meta_viewer.show_timeline_help()` 弹补齐说明（随私有数据仓同步 / 首次初始化） |
| `curated_stale` | 技能块精化早于该技能最近调整（时间轴点名技能，确证复核项）；`target` 挂结构化命中清单（bd0ee62） | 索引精化工作台（定位到具体精化块） |
| `curated_stale_possible` | 精化早于武将级调整记录（公告未注明技能，存疑兜底）；`target` 挂武将级命中清单（bd0ee62） | 索引精化工作台（按武将名定位） |
| `card_curated_stale` | 卡牌精化早于官网同步变更记录（`data/card_changes.json`，block_id 按 `card_{id}_{name}` 前缀反解卡牌 id）；`target` 挂卡牌命中清单（bd0ee62） | 索引精化工作台（按卡牌名定位） |
| `guide_validity_pending` / `combo_validity_pending` | 攻略 / 配队语料在基线后有官方调整、等人工确认是否仍有效（统计在 `corpus_validity_service.pending_validity`，2026-12-17） | 语料有效性判定页（左栏「武将攻略」/「组合语料」，见 3.11） |
| `*_unreadable` / `heroes_source_unavailable` | 数据源缺失或无法解析 | 对应面板 |

**精化时效复核**（2026-09 新增）：

- `collect_stale_curated(root)` — 武将精化时效检查，两级判定（4a614a1 起分流按**有效技能名**）：
  - **技能级（确证，`level="skill"`）**：时间轴事件经 `hero_timeline.event_skill_names()` 提取出的非空有效技能名，被事件点名且日期晚于 `curated.updated_at` → 触发 `curated_stale`；
  - **武将级（存疑兜底，`level="hero"`）**：事件**无任何有效技能名**（`event_skill_names` 为空）的变更类事件（公告未注明技能、或 skills 列表非空但条目全为空串/None——如司马懿「忍」的原始异常事件与 A 类快照属性调整事件）晚于 `curated.updated_at` → 触发 `curated_stale_possible`；
  - `"新增"` 事件不触发（登场后生成的攻略必然提及登场技能名）。修复背景：旧判定按 `skills` 列表是否非空分流，列表非空但无有效技能名时事件两头都不落——技能级收不到可用键、武将级兜底又不触发，司马懿「忍」精化过期在维护页静默漏报。
- `collect_stale_card_curated(root)` — 卡牌精化时效检查，数据源为 `data/card_changes.json`（官网同步应用记录）；`block_id` 形如 `card_{id}_{name}`，按前缀反解卡牌 id，生成 `card_curated_stale` 条目。
- 时效命中自带 `block_id` 与 `changes`（精化之后的逐次调整：日期/类型/公告标题与链接、技能修改前后文本或文字说明），供索引精化「待复核」范围对回语料块并展示复核依据。
- 两种时效提示均带"去复核"按钮，点击打开索引精化工作台并进入「待复核」范围。

**审计双消费方**：`collect_*()` 系列函数由 UI 侧 `audit_summary()` 与脚本侧 `scripts/rag_audit.py` 共用，避免两侧各维护一份校验逻辑。`rag_audit.py` 额外做两项 UI 不做的事：技能描述中疑似牌名/道具名的启发式提取（`_SUFFIX` 结尾字 + `_BLACKLIST` 通用术语黑名单 + 已知名称区间覆盖，仅作人工确认提示），以及语料目录 `is_current='false'` 过时块统计。`collect_card_points()` 新增 `bad_row` kind（记录非对象或计数非数值，跳过并提示）；`collect_equip_attrs()` 新增 `bad_row` kind（记录非对象，跳过并提示）；`_maybe_int()` 容错 `int()` 解析失败返回 `None`——审计对坏计数降级提示，不自身抛异常。

**跳转实现**：`AuditIssue.target_tab` 仍存页签名（如"武将分类维护"），`removesuffix("维护")` 即左栏项 key，因此 `audit_service.py` 无需随布局重排改动。

**时效复核「待复核」范围（2026-12-14，取代 bd0ee62 / c0ef7a8 的搜索词定位与逐站导航）**：三类时效审计条目（`curated_stale` / `curated_stale_possible` / `card_curated_stale`）的 `target` 是结构化命中清单（hero/skill/card、精化与调整日期、`block_id`、`changes`）。跳转链路：`_jump_to_issue` 时效分支按条目类别（`_STALE_REVIEW_LEVELS`：curated_stale→skill、curated_stale_possible→hero、card_curated_stale→card）调用 `_open_refinement(review_level)`，后者取最近一次审计 `_audit_issues` 中三类条目的 `target` 合成命中清单（与横幅同源，打开时不重算），以 `review_hits` / `review_focus` 构造参数传入 `IndexRefinementDialog`。弹窗侧：`RefinementSession.set_review_hits` 按 `block_id` 对回语料块登记复核清单（`review_blocks`），`is_stale(block)` 以 `changed_at > curated.updated_at` 判定（与审计同规），`mark_reviewed(block)` 内容不变只把精化日期记为今天；有复核清单时范围按钮追加「待复核 (N)」，`review_focus` 非空则进该范围并经 `_goto_next_stale(level)` 定位同类首条（「下一条待复核 ▸」复用同一原语，在可见清单内环形定位、跳过已处理的）。工作区由 `RefinementEditorPane.show_review(hit)` 渲染复核依据——分栏上方原因横幅（按级别：官方调整过此技能 / 该武将近期有调整（存疑） / 官网更新过此卡）+ 左栏原文上方的前后文本差异（复用 `rich_diff` 字符级差异；仅有文字说明出说明行）；差异放左栏而非顶部横条，避免压矮右栏字段编辑框。「确认仍有效」`_confirm_still_valid` 与「保存当前」在待复核范围内处理后自动跳下一条，`stale_hits` 清空即进度变绿并提示全部处理；待复核块在其他范围的状态列同样标 ⚠。

**保存→重建闭环**：维护对象保存后发 `data_changed` → `refresh()` → 左栏对应项状态点即时变"待重建"并亮出 ↻，全程不离开当前视图。重建档位：左栏 ↻ 单项——语料任务走 `--only <语料>`（`_on_rebuild_requested` 按任务名分派），**「向量索引」第 11 项待同步时 ↻ 走 `python -m src.rag.indexer` 全量重建**（eab529d，分钟级，复用 `ScriptRunner` 忙守卫与底部日志实时输出）；顶部"重建全部语料"`--force`、"重建语料+索引"`--force --build-index`（全模块唯一 `ROLE_PRIMARY`）。`_run` / `_run_index` 抽出公共 `_run_module(module, extra_args)` 承载忙守卫/日志编排/启动失败复位，左栏重建入口由 lambda 改具名槽。

**双运行器互斥（f27dfe3，P1-3）**：`rag_maintenance_panel`（语料/索引构建运行器）与内嵌 `rule_doc_panel`（元规则脚本运行器）共享底部日志与执行历史快照（单一 `_active_run`），并发会让快照归属错乱（元规则输出灌进语料重建的记录、退出码封错条目）。入口处**双向拦截**：宿主构造 `RuleDocPanel` 时注入 `external_busy_check=lambda: self._runner.is_running()`，`_run_script()` 起手检查自身 runner + 外部检查任一在跑即弹「正在执行」拦截；反向 `_run_module()` 忙守卫扩为 `self._runner.is_running() or self._rule_doc.is_script_running()`。联动锁：元规则脚本 `script_started` → `_set_busy(True)`（锁页面执行入口，`set_scripts_enabled(False)` 管住外壳「刷新状态」按钮——子页签脚本按钮启用随勾选数实时重算，外壳强禁会被覆盖，由 `_run_script` 入口拦截兜底）、`script_finished` → `_set_busy(False)`。`RuleDocPanel` 新增公共方法 `is_script_running()` / `set_scripts_enabled(enabled)`；`external_busy_check=None` 时本面板独立复用（仅自身 runner 互斥）。

### 3.9 检索诊断与评估历史（2081b5b）

**检索诊断**（`src/business/rag/retrieval_diagnostic.py` + `src/ui/maintenance/retrieval_diagnostic_dialog.py`）是只读定位工具：在"语料/索引维护前后召回为什么变了"的场景下，把每次检索的候选去向摆到桌面上。业务层 `diagnose(query, top_k, heroes)` 纯 dict 输出、不碰 Qt（函数内惰性 import Retriever），返回 `{query, heroes, top_k, items, trace, known_heroes, backend, elapsed_ms}`；`DiagnosticWorker(QThread)` 把检索搬出 GUI 线程，模块级 `LIVE_WORKERS: set` 兜底持有运行中线程——对话框销毁后 Python 引用丢失也不会连带析构运行中 QThread（Qt6 对 running QThread 析构是 qFatal），线程结束自移除。UI 层抽屉呈现 11 列候选去向表（block_id / 类型 / 武将 / 得分 / 来源 / rrf / 当前版 / as_of / 剔除原因 / 对照 / 正文；2026-12-23 加武将过滤框、正文列与「对照」列——同一条件的上一次结果在程序运行期间留作基线，再跑一次标出新增 / 丢失 / 保留与丢弃之间的转变，`known_heroes` 用于提示过滤的武将名不在语料里），剔除原因经 `DROP_LABELS` 中文映射（与 retriever 五个丢弃点一一对应，有测试防新增丢弃点漏映射）；`below_threshold` 行的 rrf 列显示占位符"—"（RRF 融合前被丢弃，无融合分）。一个 Qt 细节：表格填充前必须 `setSortingEnabled(False)`、填完恢复——排序开启下逐 `setItem` 即时重排会错位后续按坐标写入（实测丢列/串行）。入口在知识库维护页「检索诊断」按钮（只读，关闭不触发 `refresh()`）。

**评估历史**（`src/scripts/rag_eval_history.py`，纯库无 CLI）：`eval_rule_faqs` / `eval_guide_quality` 每次运行默认追加 `logs/rag/eval_history.jsonl`，entry 含 `ts / script / 各自指标 / backend / model_sha256（侧车前 12 位；没有侧车是常态不告警，侧车在却读不出时告警并留空）/ corpus_blocks / index_mb`，用于观察编码器切换与语料重建前后的指标漂移；`--no-record` 逃生，落盘失败只告警不影响评估结果，两个脚本的退出码契约不变（FAQ 命中 exit 0 / 未中 exit 1）。doctor 侧配套「RAG索引」检查组（12 组之一）：索引目录存在性、体积 ≤25MB、集合段目录唯一性（多组即历次孤立段残留）、ONNX 三件套哈希（st 回滚档 SKIP）——全部只读，不打开 chroma 数据库。

### 3.10 语料新鲜度判定与维护台执行回看（eab529d / 6db5355 / 1acaa76）

**语料新鲜度判定单一事实源 `src/business/rag/corpus_freshness.py`**（163 行，P0-2 下沉，无 Qt 依赖）：原 `rag_maintenance_panel.py` 内的 `task_states()` / `index_state()`（含块数缓存）平移出仓，供三个消费方同源共用——知识库维护面板（原宿主，顶部 import 兼容 re-export 保持 `TASK_DEFS` / `INDEX_TASK_NAME` / `index_state` / `task_states` 模块级名字不变，生产调用零改动）、数据新鲜度芯片菜单、AI 生成发起前的知情预检（后两者归 `module_ui.md` 消费侧）。核心口径：

| 接口 | 说明 |
|------|------|
| `task_states(root, with_counts=True)` | 10 个语料任务状态判定（源 mtime > 输出 mtime + 1 秒容差 → 「待重建」；缺源→「缺源」不算过期）；`with_counts=False` 跳过 JSON 解析，供毫秒级预检。源/输出 mtime 均 `stat()` 一步取修改时间并以 `FileNotFoundError` 捕获判缺失（32cc939）——不用 exists 预判：两步之间文件被删会抛未捕获异常，冒泡到 Qt 槽中断整次刷新/胶囊菜单构建（本函数有多个 UI 入口） |
| `index_state(root)` | 向量索引四态（最新/待同步/未构建/未完成）。**构建时间取段目录（`chroma/<uuid>/`）二进制文件 mtime**——`chroma.sqlite3` 的 mtime 会被查询路径的 `PersistentClient` 触碰，实测查询后即变，不能作判定信号；段文件 mtime 与构建台账精确吻合。容差 +1 秒与 `task_states` 同口径，防同秒写入抖动误报。**未完成**（2026-12-19）：索引目录旁的构建标记 `data/rag_index/chroma.building` 存在即判「未完成」并带 `building_since`（标记写入时间，缺失记「时间未知」）——`indexer` 首次写入前建标记、写后块数校验通过才清除，残留标记只能靠成功重建清除；此时 `Retriever.collection` 拒绝服务（见 3.12） |
| `stale_summary(root=None)` | `CorpusStaleSummary` 欠账摘要（mtime-only 快照）：`stale_tasks`（「缺源」不入——首装缺源≠过期）、`index_status`、`corpus_built_at`（"%m-%d %H:%M"，从未构建如实标注）。毫秒级，采集完成回调与生成前预检直接现算 |
| `rag_generation_enabled()` | UI 侧读 `RAG_ENABLED` 的隔离包装（`src/rag/config` import 有构建路径副作用，延迟导入隔离；经模块属性读取便于测试 monkeypatch） |

模块刻意不 import `audit_service`（其经 `refinement_service` 拉入 `src.scraper` 重依赖链），`CORPUS_DIR` 同值自带。

### 3.11 语料有效性判定（2026-12-17）

武将攻略语料与组合语料（配队）按历史版本撰写，官方调整后是否仍有效由人工确认——武将语料技能块与卡牌语料已有「索引精化·待复核」判定流，本节补齐攻略 / 配队的人工确认层。数据面在 `src/business/rag/corpus_validity_service.py`（纯函数、无 Qt），页面在 `corpus_validity_dialog.py` + `validity_list_pane.py` / `validity_hero_pane.py` / `validity_detail_pane.py` / `validity_evidence_view.py` / `validity_vocab.py`，版本戳沿用规则在 `src/data/hero_timeline.py`（见 3.1）。

**数据模型**：人工判定写在语料块上，`validity = {verdict: valid|invalid, reviewed_at, note, content_md5}`，只在 `content_md5` 等于块当前正文指纹时绑定生效（`block_validity`）；失效另写 `is_current="false"` + `staleness_reason="人工判定失效(日期)[：备注]"`，复用检索层既有的三处版本过滤，有效写 `is_current="true"` 并清除自动过时的 `staleness_reason` / `staleness_hint`（`stamp_validity`）。组合语料块此前没有任何版本戳字段，`build_combo_corpus.py` 自本次起写 `content_md5`（`combo_content_md5`：hero_a / hero_b / highlight / mechanism / song 的 md5）。

**判定单元与待判定推导**：攻略按武将组（该武将全部块）、配队按武将对（含按曲拆的 `_1..4` 块）。`load_validity(root)` 读两份语料 + 时间轴，产出 `ValidityUnit` 列表（`kind` / `label` / `heroes` / `blocks` / `status` / `baseline` / `last_change` / `changes` / `reviewed_at` / `note` / `meta`）。**待判定是运行时推导、不落盘**（`_assess`，与 `stamp_guide_block` 同规）：判失效的块恒为失效；其余块以「内容基线（攻略块 `as_of`；配对 `pub_date`，无视频来源取 `CORPUS_BASE_DATE`）与最近有效判定日期的较晚者」为基线，相关武将在基线之后有调整即待判定——登场「新增」事件不算（`adjustments_after`），只改标点 / 空白的措辞级调整也不算（`split_wording_only`，与 `adjustments_after` 默认口径同一条规则），单列在 `ValidityUnit.exempt_changes` 供详情说明。单元状态：全部块失效 → 失效；任一块待判定 → 待判定；否则有效。组内全部块绑定同一判定才算「已判定」（`reviewed_at` 非空），文本变化使部分块判定作废时不算。语料缺失 / 损坏 / 畸形块（缺武将名）一律容错（空或跳过），因为审计每次刷新都会调用 `pending_validity(root)`。`sort_units`：待判定在前（最近调整越新越靠前），其余按名称。

**按武将归并**（2026-12-20）：`group_units_by_hero(units) -> list[HeroGroup]` 把待判定单元按被调整武将归并——`HeroGroup{hero, units, changes}`（`label` / `heroes` / `status` / `blocks` 与 `ValidityUnit` 的读取接口对齐，清单区同一套筛选与搜索直接复用；`whole` 只由该武将触发的单元、`mixed` 另有其他武将触发的单元、`last_change`）。同时被两名武将调整触发的配队在两名武将名下都出现，但都只进 `mixed`，不进任何一方的 `whole`。排序同 `sort_units`（最近调整越新越靠前，同日按武将名）。

**判定写回** `judge_units(root, units, verdict, note, today) -> int`（`judge_validity` 是单元数为 1 的特例）：读-改-写全程持模块级 `_VALIDITY_LOCK`；`_load_targets` 按语料文件读盘并按 `block_id` 定位各单元的全部块，全部文件读完且块都在才开始写（块已不在——判定页打开期间语料被重建——则整体拒绝写入）；每个文件写前 `snapshot_to_backups`（快照失败即本次判定失败），`atomic_write_json(indent=1)`；返回**检索版本戳（`is_current`）发生变化的块数**。`validity` 字段本身不进索引，只有 `is_current` 变化（失效排除 / 翻案恢复）才影响注入——此时作废进程内 Retriever 单例（`rag_prompt.reset_retriever()`）：`hero_blocks` 与关键词兜底读的是构造时加载一次的内存块索引，不作废则要到重启应用才反映。

**页面与闭环**：左栏「武将攻略」「组合语料」（`VALIDITY_KIND_BY_KEY` → `_open_validity(kind)`）与待办条里两类条目的「去判定」共用入口，入口只决定语料类型。**清单分组**（2026-12-20）：详情区是 `QStackedWidget` 两页——按武将看武将详情（`ValidityHeroPane`：调整证据只展示一次、名下待判定条目表标「可整将判定 / 需逐条确认」、「整将全部判定有效（N）」只写 `whole`，确认框列出范围，没填备注默认记「整将判定有效」），点名下某一条进条目详情逐条判定（多一个「◂ 返回武将」，失效只能在这里判）。分组落点 `_sync_mode`：用户没点过分组按钮时，当前语料有待判定按武将、没有按条目（全部判完自动落回按条目）；点过之后跟用户的。判定后 `_reload_after_judge`：按武将且该武将名下还有待判定就停在它那里，否则到环形次序的下一条——「还有待判定」按行的状态判断而不是按名称是否还在清单里，否则自动落回按条目时刚判过的武将会被当成还有待判定。2026-12-19 设计评审起判定页是页内工作区（承载见 3.13）：判定写盘后由语料目录监听通知宿主，有版本戳变化（`dialog.index_outdated`）且向量索引落后时，维护页顶部留「立即同步」结果条——向量检索读的是索引内存储的版本戳，必须重建才生效（点按钮走现有 `_run_index()`，底部日志实时输出；不点则左栏「向量索引」仍显示待同步）。仅确认有效而块本就在注入中时只刷新状态、不出结果条、不作废缓存。判定详情、确认弹窗、重载快照与「跳到下一条待判定」都在工作台内完成（判定前先记下下一条待判定，重载后定位过去）。

**AI 预判**（2026-12-20，数据面 `validity_prejudge_service.py` + 脚本 `src/scripts/prejudge_validity.py`）：按被调整武将预判官方调整是否影响名下待判定语料，把「可以放心整将判有效」的武将挑出来；**预判只是建议，绝不自动改判定**，失效永远只能人工逐条判。每名武将一次调用（`prejudge_hero`，`build_generator()` 与分诊脚本同一套限流 / 重试做法）：提示词 = 该武将的调整证据（日期 · 类型 · 公告标题 + 各技能修改前后全文）+ 名下待判定语料（逐条「名称 + 正文」，单块超 `MAX_BLOCK_CHARS=1200` 只取开头，`truncated_blocks(group)` 数出截断的块数），只认 `{"affects": bool, "affected": [条目名], "reason": 一句话}`；拿不准按「影响」并点名。`parse_prejudgment` 把返回翻成 `Prejudgment{verdict, affected, reason, model, judged_at, truncated}`（挂在 `HeroGroup.prejudge` 上），三态 `PREJUDGE_NO_IMPACT` / `PREJUDGE_IMPACT` / `PREJUDGE_FAILED`：输出不合法（JSON 破损、字段类型不对、点名了清单里没有的条目）抛 `InvalidPrejudgment`、原地重试一次后记「预判失败」，不伪装成「不影响」；说是「不影响」却点名了条目的以点名为准；无响应冷却 60 秒（`RATE_LIMIT_COOLDOWN_SECONDS`）后重试一次，其余调用放慢到 30 秒间隔。**缓存** `data/validity_prejudge_cache.json`（已加入 .gitignore：只留本地，不入库也不进私有数据仓）键 `语料类型/武将`，条目带依据指纹（`fingerprint`：该武将的调整证据 + 名下条目正文，条目与调整各自排序后再算）——调整或语料一变，旧预判读出来即作废（`cached_entry` 返回 `None`）；预判失败的条目留着，`needs_prejudgment` 让下次重跑再试。**按语料类型各自归并**：脚本 `--kind all`（命令行默认）是「攻略一组、配队一组」，与判定页一种类型一份清单同一口径——并成一组的话缓存的键与指纹都对不上，攻略与配队都有待判定的武将在页面上读不到预判。脚本逐武将落盘（取消不丢已完成的部分），进度行 `[i/total] 武将 → 不影响|可能影响，点名 N 条|预判失败（x.xs）`；退出码 0 完成 / 2 没有待判定的武将 / 3 大模型通道不可用（未配置档案，或开头连续调用失败——`succeeded == 0 and channel_failures >= min(2, total)`，已完成的预判保留）。**界面**：判定页按武将时清单行的来源是 `prejudged_groups(root, units)`（归并 + 挂上仍有效的预判）；「说明」列报预判结论（`detail_text`：`N 条 · AI 预判不影响` / `N 条 · AI 点名 M 条` / `N 条 · AI 预判失败`；预判不影响但有超长块只取了开头的写 `N 条 · 长文只看了开头`，悬停 `detail_tooltip` 给出截断了几块、上限多少、为什么不进批量）；武将详情 `ValidityHeroPane` 顶部操作行「AI 预判」「全部判有效（M 名武将 · N 条）」面向整份清单，武将头的 AI 徽标（`ai_badge`，不影响绿 / 可能影响黄 / 失败中性色，悬停看理由、模型、日期），被点名的条目标色并提示逐条确认。「全部判有效」（`CorpusValidityDialog._on_judge_all`）只覆盖**当前清单**（筛选后的范围）里 `HeroGroup.clean`（预判不影响、没有点名条目、正文也都看全）且名下有可整将条目的武将，各写各的 `whole`（需逐条确认的不在其中），确认框逐名列出武将并写明依据只是 AI 预判，备注记「AI 预判不影响，批量判定有效」。**只看了开头的长文不进批量**：`truncated` 非零说明预判没有看全正文，是否整将判定由人看过证据后决定（武将自己的「整将全部判定有效」照旧可用）；此时徽标带「长文只看了开头」后缀并改用提醒色。现有数据单块最长 598 字，截断从未触发，这条是给以后的超长块兜底。**任务通道**：「AI 预判」按钮只上报语料类型（`CorpusValidityDialog.prejudge_requested(str)` → `MaintenanceWorkbenchHost.prejudge_requested` → 面板 `_run_prejudge(kind)`），脚本经 `_run_module` 执行、kind=`prejudge`；预判只写本地缓存不动语料——`_run_module` 不拿精化页未保存的修改拦它，收尾不查向量索引、不作废工作区，只 `refresh_validity()` 让判定页重读快照（保持选中）。没有可用的大模型档案（`has_available_api_profile()` 为假）时不启动，结果条「预判未执行 · [打开 API 配置]」（`_PREJUDGE_BLOCKED`）；脚本以 3 结束同样留这条入口，结果条的下一步由面板 `_on_result_action(key)` 按意图键分派（`OPEN_API_CONFIG` 打开 `SettingsDialog`，其余按「立即同步」）。

**重建存活**：`build_guide_corpus.py` 把旧块 `validity` 随 `(as_of, content_md5)` 一并传入 `stamp_guide_block`；`build_combo_corpus.py` 写盘前逐块 `stamp_combo_block(b, 旧块)`。正文指纹相同才沿用，变了即作废、回到按日期推导的状态。

**知识库维护台执行日志历史回看与只读查看器（6db5355）**：

- **执行历史内存快照**：`_log_runs` 列表（上限 `_MAX_LOG_RUNS=10` 丢最旧，单次正文 `_MAX_RUN_TEXT_CHARS=100_000` 字符截断防长会话膨胀），语料/索引重建（路① `_run_module`，命令行与友好名 `_friendly_label()`：`重建向量索引` / `重建语料+索引` / `重建<任务名>` / `语料维护`）与元规则脚本（路② `rule_doc_panel` 输出转发，封口时从快照正文首行正则解析脚本名映射 `_RULE_DOC_SCRIPT_LABELS` 四条友好名；首行是模块形态 `$ python -m src.scripts.<脚本>`、没有 `.py`——2026-12-22 修正解析正则，此前只认 `.py`、条目一律显示「元规则脚本」）两路输出各留一条执行记录；条目收尾追加结局标记（✔ 成功 / ⚠ 提醒 / ✘ 失败 / ⊘ 取消，2026-12-19 起不再显示退出码）与耗时。
- **历史下拉**：底部日志头部新增 `log_history_combo`（`MaintenanceWorkspace.history_selected = Signal(int)`，仅用户点选上报——程序重建 `blockSignals` 防误弹），倒序喂入最新在上，选中弹 `ReadonlyViewerDialog` 回看该次完整输出（命令行、开始时间、结局与耗时；退出码只留在日志正文与 `rule_doc_ops.log`），解决执行前清屏导致的历史不可回溯。
- **`readonly_viewer_dialog.py`**（96 行）：只读长文本查看对话框——头部元信息可选中复制、可选警示行、正文用只读 `QPlainTextEdit`（语料正文实测 408KB/6471 行，惰性布局适合长文档，且不走 `render_markdown` 的 2 万字符渲染上限）、简易查找框**到尾回绕续找**（先 `find()`，失败光标移到开头再找一次，仍无则提示「无匹配」），供语料内容查看与执行历史弹窗共用。
- **只读语料左栏行点击升级为内容查看器**：`_show_corpus_meta()` 由 QMessageBox 元信息升级为 `ReadonlyViewerDialog`——正文优先读与 json 同批生成的 `.md` 伴文件全文（附字符数），伴文件缺失降级 json 前 50 块 `block_id` 摘要不显示空白；武将攻略语料如实标注「前 150 字预览（构建截断）」（`build_guide_corpus.py` 构建时截断，不冒充全量）。2026-12-17 起「武将攻略」「组合语料」两项改开语料有效性判定页（见 3.11，直接展示全文），150 字预览提示随之移除。连带修复：向量索引左栏行点击此前静默无反应（`READONLY_TASK_BY_KEY` 缺该 key 致 `_show_corpus_meta` 早退断链）——现补 `_show_index_meta()` 弹索引元信息（状态/上次构建时间/目录总大小）与段文件清单（查看器入口 2026-12-19 下沉 `corpus_meta_viewer.py`，索引「未完成」时元信息置顶警示）。

### 3.12 任务结束信号、状态中枢与索引构建标记（2026-12-19）

此前维护台的脚本结论一律按「退出码非 0 即失败」判，而 `maintain_rag` 无论结果都返回 0（语料没建成也报成功，合入脚本与周更脚本随之误判）；索引重建中途崩溃后残留的半成品目录被当作可用索引；长任务没有取消入口与进度，切到别的页面后既看不到在跑也看不到失败。本节收口这几处。

**结束信号与结局四类**：退出码是结果类型的载体（见 §4.5）——`maintain_rag` 0/1/2、`apply_rule_proposal` 0/1/2/3/4、`propose_rule_changes` 0/1/3、`sync_rule_stats --apply-json` 0/1/2（`--json` 的 1 是哨兵差异，不混用）、`prejudge_validity` 0/2/3（2026-12-20：「无待判定」用 2 而不是 1——1 是 Python 崩溃的默认退出码）。面板把退出码翻成四种结局，用户界面不再出现「退出码 N」（只留在执行记录与 `rule_doc_ops.log`）：

- `success` ✔：全部完成；预判「没有待判定的武将」（退出码 2）也算成功，结论行写原因「✔ 没有待判定的武将，无需预判」（结论行按结局走而不按退出码是否为 0）；
- `notice` ⚠「完成，需留意」：主体完成、留一处要人跟进——合入退出码 4「已合入，但元规则语料重建失败」、`maintain_rag` 退出码 2「语料已更新，但向量索引重建失败」、预判退出码 3「大模型通道不可用，预判未执行」（2026-12-20：什么都没改，配好 API 再跑一次就行，面板另留「打开 API 配置」结果条）。不按失败报，否则主窗口弹「合入失败」、状态栏留红胶囊，与事实相反；
- `failure` ✘：按退出码给具体原因（前置校验未过 / 回滚写入失败 / 判定通道不可用 / 有语料任务失败…），码外失败写「执行失败，详见上方输出」；启动失败（`FAILED_TO_START_EXIT_CODE`）单独成句。语料任务失败点名结果——「✘ 有语料任务失败：完成 4 项，失败 1 项（装备属性语料），其余 5 项未执行」，数量与名字取自 `maintain_rag` 现有的计划行 / 执行行 / 判定行（`TaskProgress.failure_text`，脚本不改；调度脚本自身中途崩溃时正在跑的那项记为没完成，没有计划行则退回「详见上方输出」）；点名只进日志末行，日志头与主窗口提示仍是「任务名 · 失败 · 耗时」；
- `cancelled` ⊘：用户点了取消且退出码非 0（点了取消但脚本自己正常跑完仍记成功）。

**状态中枢 `MaintenanceTaskState`**（`maintenance_task_state.py`，331 行）：语料 / 索引 / 元规则脚本 / AI 预判四路任务共用一份进行中状态（任务名、开始时间、进度、可否取消、结局）。进度直接读脚本现有输出——阶段行（`[i/4] …`、`[i/total] … → …（x.xs）`）与计划 / 计数行，不另造进度协议；子进程统一以 `-u` 启动，否则 `print` 在管道下全缓冲、日志头部进度不动。每秒 `tick` 刷新日志头部「任务名 · 进度 · 已用时」，状态变化经 `state_changed` 上报主窗口状态栏维护胶囊（进行中蓝、失败红，空闲隐藏；点击回维护页，归 `module_ui.md`）——**只有长任务**（`CHIP_KINDS`：语料重建、索引重建、分诊起草、AI 预判）进行中才显示蓝胶囊，秒级的检查 / 同步 / 合入不占状态栏，失败同样变红保留、下一次任务开始即收起。取消入口在日志头部「取消」按钮，任务进行中出现，**每次点击都确认**，确认文案按任务与所处阶段写明后果（分诊：已完成的判定不保留、费用无法收回；AI 预判：已完成的预判保留、下次只补未判的，费用无法收回；索引写入阶段：会留下不完整索引需重建；其余：已完成的语料保留）。可取消范围：语料 / 索引重建全部可取消；元规则脚本里只有分诊起草（结果最后一次性落盘，中途终止不留半成品），写母本的合入 / 应用差异不可取消。

**结果条与下一步**：分诊 / 合入 / 应用差异结束后，结论与至多一个「下一步」留在发起动作的页签内（`ScriptResultBar`），直到下一次操作；需宿主执行的意图（同步向量索引 / 重建元规则语料 / 查看日志）经 `RuleDocPanel.host_action_requested` 上行后在面板内执行。语料有变更的收尾（含「索引没建成」的提醒）都看一眼向量索引：待同步 / 未构建 / 未完成则维护面板顶部留结果条「立即同步」（位置：操作栏下方、本周待办条上方）。没有可用的 API 档案时点「分诊并起草」不启动脚本，直接落与退出码 3 相同的「分诊未执行：大模型通道不可用 · [打开 API 配置]」结果条。脚本执行期间子页签 `set_busy` 置灰脚本入口。

**索引构建标记**（`src/rag/index_build_marker.py`）：标记文件 `data/rag_index/chroma.building` 放在会被整目录删除重建的 `chroma/` 之外，`indexer` 首次写入前创建、写后块数校验通过才清除。残留标记意味着上次重建中断：`corpus_freshness.index_state` 判「未完成」（左栏红点 + ↻ 重建入口、只读查看器头部警示），`Retriever.collection` 拒绝服务并抛出指引，`rag_prompt` 相应降级为不带语料增强并留一条可见提示，AI 生成前预检提示「向量索引未完成」。标记只能靠成功重建清除——自动忽略等于把半成品索引当可用。

**待办角标**：审计条目带 `severity` 与 `count`，`maintenance_todo_badges` 一处算清左栏各项角标（同项数量相加、任一条错误级即标红、悬停逐条列明细）、「索引精化（N · M 待复核）」按钮文案、操作栏摘要与本周待办条的六步数字；「元规则母本」角标另计提案待处理数，页签标题带「提案工作台（N）」。审计提示条自 2026-12-19 设计评审起升格为「本周待办」条（见 3.13）：默认只留「下一步」一行，展开后逐步、逐条带动作（错误在前），展开状态跨刷新保留。

### 3.13 本周待办条与页内工作区（2026-12-19 设计评审）

**本周待办条**（`weekly_todo_banner.py` + `maintenance_todo_badges.weekly_steps`）：审计提示条从「问题清单」升级为一条按处理次序排列的待办，把五个工作台串起来。六步固定次序：① 数据源维护（四个数据源面板的条目 + 武将数据疑未同步 / 时间轴缺失）→ ② 重建语料（语料状态「待重建 / 缺源」项，左栏没报而审计报武将语料内容落后时以条目为准）→ ③ 有效性判定（攻略 / 配队待判定）→ ④ 索引精化（待精化 + 待复核）→ ⑤ 元规则母本（未分诊变更 + 提案待处理）→ ⑥ 同步向量索引（索引非「最新」）。先判定后精化——已失效的语料不必再花精化工夫；索引同步收尾。`issue_step(issue)` 把审计条目归步（`audit_self_failed` 这类不属于任何步骤的条目单列），`weekly_steps` 产出六个 `TodoStep(order, title, count, summary, action_text, issues)`，`todo_headline` 生成收起态的一行；数量与左栏角标、精化按钮同源。控件 `WeeklyTodoBanner` 只管排版与按钮：收起时标题行下一行「· 下一步「③ 有效性判定」：… [去判定]」，标题行右端是「展开全部」；展开是一张三列清单（2026-12-20 精简）——步骤列（`step_mark` 圈码 + 步骤名，固定 112px，续行留空）/ 说明 / 右缘至多一个动作按钮：有条目的步骤第一条与步骤名同行、其余条目续行，没有条目的步骤说明列是步骤概要；说明只留条目的第一分句（`brief_text`，完整文案悬停可见）；「先做前序」只在标题行提示一次（「按次序处理，先完成 ① 数据源维护」），「展开全部 / 收起」是标题行右端的同一个按钮（`toggle_button`，切换前后位置不变；2026-12-20「展开全部」从内容行右端挪了过来）；当前下一步那一行的按钮用次要样式，其余是无边框的文字按钮，统一紧凑尺寸（`#weeklyTodoAction`）。步骤之外的条目归「提示」名下。`expanded` 留在控件内，`render()` 重排时沿用。步骤按钮的落点在面板 `_on_todo_step`：② 重建全部语料、⑥ 重建向量索引、④ 进索引精化窗口、⑤ 切到左栏「元规则母本」再进提案工作台（2026-12-20 前只切面板内的页签，右侧正显示别的对象时看不到变化），① ③ 跳到该步第一条条目（沿用 `_jump_to_issue`）。

**页内工作区**（`maintenance_workbench_host.py`，389 行）：有效性判定与索引精化两个工作台改为懒加载单例，由 `MaintenanceWorkbenchHost(root, workspace)` 承载（索引精化自 2026-12-20 起只以独立窗口打开，见下）；两个对话框本体不变，仍可独立 `exec()`。

- **索引精化只开独立窗口**（2026-12-20 产品决定）：`WINDOW_ONLY_KEYS` 里的工作台 `_fits` 恒为假——右上角「索引精化」按钮与本周待办条的「去精化 / 去复核」都开独立窗口（与主窗口同位同大小），`can_embed()` 为假、面板不出「放大 / 还原」。此前两个入口在右侧宽度 733–834px 之间时不一致：精化页默认范围最小宽 713px、切到「待复核」是 814px（多一个「下一条待复核 ▸」按钮），放得下默认范围却放不下「待复核」，于是右上角按钮嵌在右侧、「去复核」弹出独立窗口。
- **放得下才页内**：`_fits` 以右侧工作区（`workspace.stack`）当前宽度对比工作台 `minimumSizeHint().width()`（+20px 余量）。放得下 → `MaintenanceWorkspace.show_page`（入栈、置顶、清空左栏选中，并记下进入前选中的左栏项）；放不下（默认 1100 宽的主窗口右侧约 680px，而判定页最小约 780px——判定减负前约 870px）→ `_zoom`：以主窗口为父的独立窗口打开，位置与大小跟主窗口一致（主窗口最大化时它同样最大化；2026-12-20 前一律最大化），不入栈。两种形态都不撑大主窗口。
- **页容器**：`QScrollArea`（`widgetResizable`、无框）+ `_WorkbenchPage`（无布局的承载件，手工把工作台铺满自己且不小于其最小尺寸）。不走布局的原因：工作台布局含按宽度折行的控件，滚动区会据 `hasHeightForWidth` 把高度顶到内容偏好（精化页实测 1200px），最大化窗口里也出纵向滚动条。高度不够出纵向滚动、宽度不够出横向滚动；工作台最小尺寸变化（如总览文字变长）经 `LayoutRequest` 过滤器重新铺开并告知滚动区。嵌入的 `QDialog` 每次显示都会把自己居中摆放，`_fit` 每次铺开都钉回左上角，并在页的 `showEvent` 再铺一次（工作区在页隐藏期间进入时，工作台的显示事件推迟到那时才发）——否则右下被裁掉而滚动区报无可滚动。
- **进入 / 离开**：`_enter` → 放大窗口已开着则提到前面，否则按放得下与否页内显示或放大。离开沿用工作台自己的「关闭」→ `reject()`（精化页带未保存确认）→ `finished`：页内形态经 `hide_page` 回到进入前的对象面板；放大形态 `_unzoom` 收回页容器，放得下回页内、放不下停在对象面板。点左栏别的事项只是离开显示，页留在栈里、状态不丢。宿主在工作台上装事件过滤器：页内形态（非窗口）吞掉 Esc——否则在搜索框里误按一下就离开；放大窗口里沿用对话框行为。主窗口关闭前由面板 `confirm_close()` 先确认（任务进行中、或精化页有未保存的修改 / 在途的 LLM 建议；2026-12-20 前不问，直接随窗口销毁）；确认关闭后经 `shutdown()` 让精化页中止在途的建议并释放生成器（`IndexRefinementDialog.release_suggestions`），未保存的修改随窗口丢弃。
- **放大 / 还原**：`toggle_zoom`，`state()` 返回 `(显示中的工作台名, 是否放大)` 供面板切换操作栏按钮文案（「放大工作区 / 还原工作区」，仅能以页内形态显示的工作台——有效性判定——显示时出现，看 `can_embed()`）。放大窗口是非模态的：`_collect_zoom(keep)` 在打开另一工作台前把放大中的那个收回页容器，正要再次进入的那一个不收回——由 `_enter` 提到前面，否则收回再弹出会让窗口回到主窗口的位置与大小。放大窗口的几何在 `show()` 之后设——`QDialog` 显示时会把自己摆到父窗口居中的位置；铺满全屏会盖住别的窗口，也比用户习惯的主窗口大一圈，所以不最大化而是与主窗口同位同大小（主窗口最大化时同样最大化）。
- **默认比例**：`_apply_ratio` 把清单区设为 `clamp(工作区宽 // 3, 清单区最小宽度, 520)`，其余给编辑 / 详情区（原固定 520px）；首次显示与放大还原回页内时应用（延后一拍等布局完成；只管页内形态，独立窗口不套用），拖动后不再干预、不记忆。两个工作台为此把分割器存为 `_splitter`。
- **实例复用与快照**：判定工作区每次进入调 `CorpusValidityDialog.show_kind(kind)` 重读快照（保留搜索、选中与输入到一半的备注，换类型则从新清单首行开始）；精化工作区只在「没有未保存内容（`IndexRefinementDialog.task_block_reason()` 为空）且语料修改时间（`corpus_stamp`）或审计时效命中变了」时 `_drop` 重建；待办条「去复核」带 `review_focus` 进入时，已打开且没有未保存内容的页面原样复用，只经 `IndexRefinementDialog.show_review(level)` 切到「待复核」并定位到该级别第一条（2026-12-20 前为定位重建实例——每次「去复核」都换一个新页面）。
- **写盘反馈取代关闭询问**：`QFileSystemWatcher` 监听 `data/rag_corpus`（`addPath` 对已在监听的路径同样返回 `False`，重挂前先排除），300ms 去抖后 `_report_corpus_change` 比对两组语料（精化写卡牌 / 武将语料，判定写攻略 / 配队语料，文件名取 `CORPUS_FILES`）的修改时间快照：只有一组变了且写它的那个工作区开着才发 `corpus_changed(工作台名)`；判定没改变注入状态（`index_outdated` 为假）、两组都变（外部同步）或没有工作区时发空串。面板 `_on_corpus_changed(source)`：一律 `refresh()`，带工作台名且向量索引落后时留结果条（「本次索引精化写入了语料；同步前向量检索仍是旧内容。[立即同步]」/「本次有效性判定改变了语料的注入状态；…」）。
- **与重建任务互斥**：面板 `_run_module` 启动前问 `task_block_reason()`，精化工作区有未保存修改或建议进行中则拦下并说明原因（重建会改写它读着的语料）；`_set_busy` 经 `set_enabled` 一并禁用页内工作区（禁用期间的写盘不上报，恢复启用时以当下为准）；语料重建结束（`maintain_rag` 且进程确实启动过）后 `invalidate()` 作废全部工作区快照（页移出栈、回到对象面板，下次进入重建），只重建向量索引、任务没启动起来都不作废。任务期间四个数据对象面板（武将分类 / 专属牌 / 卡牌点数 / 装备属性）整体 `setEnabled(False)`（2026-12-23）——保存源数据可能落进该语料任务「已读源、未写出」的窗口：语料按修改时间判为「最新」却不含这次保存，重建脚本在末尾记指纹还会把它记成已处理；元规则母本的「开始检查」经 `AuditTab.set_busy` 置灰（页签记下忙碌态重算，检查结束的回调不会把它提前恢复），审阅与登记疑难不写语料来源、不受影响。

---

## 四、接口说明

### 4.1 `src/rag/` 向量索引基础设施

**`config.py`（模块级常量）**

| 常量 | 值 | 说明 |
|------|-----|------|
| `CORPUS_DIR` | `data/rag_corpus` | 语料目录 |
| `CHROMA_DIR` | `data/rag_index/chroma` | ChromaDB 持久化目录 |
| `RAG_ENABLED` | `true` | RAG 总开关（环境变量 > `config.env` > 默认） |
| `EMBEDDING_BACKEND` | `"onnx"` | 编码器后端（`RAG_EMBEDDING_BACKEND`，可选 `onnx` / `st`） |
| `ONNX_MODEL_DIR` | `data/rag_models/onnx` | ONNX 三件套目录（model.onnx / tokenizer.json / sha256.json） |
| `RAG_EMBED_THREADS` | 4 | onnxruntime `intra_op_num_threads` |
| `TOP_K` | 12 | 默认召回块数 |
| `MAX_PROMPT_CHARS` | 12000 | 注入提示词的语料块总字符预算 |
| `KEYWORD_BONUS` | 0.15 | 关键词命中的绝对加分 |
| `RRF_K` | 60 | RRF 常数 |
| `MIN_VECTOR_SCORE` | 0.25 | 向量相似度下限（1 - 余弦距离） |
| `MAX_KEYWORD_ONLY` | 3 | 纯关键词命中块数量上限 |
| `KIND_MAX` | 见 3.4 | 12 类语料的类型配额 |

**`indexer.py`**

| 接口 | 签名 | 说明 |
|------|------|------|
| `load_all_blocks()` | `-> list[tuple[str, str, dict]]` | 读取全部 12 个语料 JSON，返回 `(block_id, text, metadata)`；缺文件 warning 跳过，块数不一致或 ID 重复抛异常 |
| `build_index()` | `(rebuild=True) -> (int, str)` | 全量重建或增量同步；返回 `(块数, 集合名)`。重建语义 2081b5b 起**整目录 rmtree + 新建**（清理孤立段，删除失败 `RuntimeError` 中止）。构建完成后做**写后条数一致性校验**（b3327f1）：`coll.count()` 必须等于语料块数，否则 `RuntimeError('索引 mjs_rag_v1 条数不一致：语料 N 块，库中 M 块（疑似写入中断）'）`；构建失败以 `exc_info=True` 落完整堆栈，并写 `rag_index` 任务台账 |
| `CORPUS_FILES` | `list[tuple[str, Callable]]` | 12 个 `(文件名, 规范化函数)` 对，规范化函数契约：入参 JSON 数组，返回等长 `(block_id, text, meta)` 列表 |

**`retriever.py`**

| 接口 | 签名 | 说明 |
|------|------|------|
| `Retriever.search()` | `(query, heroes=None, top_k=None, trace=None) -> list[dict]` | 混合检索主入口，返回块含 `block_id` / `text` / `metadata` / `score` / `source` / `rrf`；传列表 `trace` 时逐候选记录去向（五种丢弃原因，见 3.3），默认 None 零开销 |
| `Retriever.hero_blocks()` | `(hero) -> list[dict]` | 按武将名全量召回（不过阈值），`source='hero'` |
| `Retriever._set_blocks()` | `(blocks) -> None` | 注入内存语料并重建索引（生产走懒加载，测试用它注入内存语料） |
| `build_search_where()` | `(heroes=None) -> dict` | 构造 Chroma `where` 条件（`is_current` + 可选武将 `$in`） |
| `KEYWORDS` | `list[str]` | 61 个规则高频状态/术语词，关键词兜底用 |

属性 `collection` / `model`（`get_embedder()` 单例）/ `blocks` 均为惰性加载；`_id2meta`、`_id2text`、`_hero_index`、`_keyword_index` 是内部索引，随 `_set_blocks()` 重建。

### 4.2 `src/business/rag/`（11 文件）

**`task_defs.py`**

| 接口 | 说明 |
|------|------|
| `TASKS` | `list[dict]`，10 个任务。字段：`name` / `script` / `sources` / `outputs` / `expected` |

`expected` 三种语义：`int` = 精确匹配块数；`"snapshot"` = 以快照基线只增不删；`None` = 动态数量只报不校验。

| # | 任务名 | 脚本 | 期望块数 |
|---|--------|------|----------|
| 1 | 武将语料 | `build_rag_corpus.py` | `"snapshot"`（af8cd06，基线 647） |
| 2 | 卡牌语料 | `build_card_corpus.py` | 49 |
| 3 | 点数花色语料 | `build_cardpts.py` | 49 |
| 4 | 装备属性语料 | `build_equip_attr.py` | 27 |
| 5 | 加强削弱语料 | `build_modify_corpus.py` | 49 |
| 6 | 元规则/术语/FAQ | `build_rule_corpus.py` | `"snapshot"` |
| 7 | 特殊机制语料 | `build_special_corpus.py` | `"snapshot"`（af8cd06，基线 85） |
| 8 | 武将分类语料 | `build_classification_corpus.py` | `None` |
| 9 | 组合语料 | `build_combo_corpus.py` | `None` |
| 10 | 武将攻略语料 | `build_guide_corpus.py` | `None` |

> 块数校验切**快照基线**（af8cd06）：武将/特殊机制两项由精确 int 改 `"snapshot"`——int 精确匹配在加将后必然漂移误报（627 校准于 09-13，5 名新武将各产 4 块致实际 647）；快照语义下 `verify_outputs()` 经 `audit_rule_doc.snapshot_counts()` 取基线：基线未建立不拦、`n >= 基线` 通过（只增允许）、`n < 基线` 判"低于快照基线，疑似丢块"。snapshot 任务成功并刷新文档基线后由 `_record_corpus_baseline(task)` 把实际块数写入快照 `corpus_counts` 通用段作为下次基线（单文件失败整段不写）。其余 4 项 int（卡牌/点数花色/加强削弱/装备）针对静态卡牌集不会随加将漂移，维持精确匹配。

**`corpus_freshness.py`**（1acaa76 新增，语料新鲜度判定单一事实源——消费方与判定口径见 3.10）

| 接口 | 说明 |
|------|------|
| `TASK_DEFS` | `[(name, sources, outputs)]`，自 `task_defs.TASKS` 派生（与旧面板字段一致） |
| `CORPUS_DIR` / `INDEX_DIR` / `INDEX_TASK_NAME` | 常量：`data/rag_corpus` / `data/rag_index/chroma` / `"向量索引"`（CORPUS_DIR 同值自带，刻意不 import audit_service 避免拉入 scraper 重依赖链） |
| `task_states(root, with_counts=True)` | 各任务状态行 `{name, status, count, sources, outputs}`；`with_counts=False` 不解析语料 JSON（毫秒级预检路径） |
| `index_state(root)` | `{name, status, built}` 三态判定；`built` 取段目录文件 mtime 最大值 |
| `stale_summary(root=None)` | `CorpusStaleSummary(stale_tasks, index_status, corpus_built_at)` 欠账摘要（mtime-only） |
| `rag_generation_enabled()` | 经模块属性读 `src.rag.config.RAG_ENABLED`（延迟导入隔离副作用，测试可 monkeypatch） |

> 任务 6 一个任务产出**三个** JSON（章节块 / 术语表 / FAQ 裁定块），故 10 个任务产出 12 个语料文件。

**`corpus_fields.py`**（已迁至 `src/data/`，字段集单一事实源归数据层；`refinement_service` / `rag_curated` 经 `src.data.corpus_fields` 引用）

| 接口 | 说明 |
|------|------|
| `CARD_FIELDS` | `("timing", "trigger_condition")` — 卡牌块精化字段 |
| `HERO_FIELDS` | `("timing", "trigger_condition", "target", "special_rules")` — 武将块精化字段 |
| `CURATED_FIELDS` | `HERO_FIELDS` — 精化写回字段集别名 |
| `fields_for(kind)` | 按块类型（`"card"` / `"hero"`）返回对应字段集 |

**`refinement_service.py`**

| 接口 | 说明 |
|------|------|
| `PendingBlock` / `RefinementUpdate` | 数据类：块视图（`corpus` / `block_id` / `name` / `kind` / `text` / `fields` / `missing` / `method` / `updated_at`）与精化结果（按 `fields_for` 取子集 + `method` + `updated_at`）；卡牌块无名称字段时从 `block_id` 取 `card_{id}_{name}` 的卡名段 |
| `scan_blocks(corpus_dir)` | 一次扫描三分类，返回 `{"pending": [], "curated": [], "normal": []}`；读文件全程持 `_CORPUS_LOCK` 进程内互斥 |
| `list_pending()` / `list_curated()` / `list_normal()` | 三分类之一的薄封装 |
| `suggest_one(block, generator)` | 单块 LLM 建议（公开接口），调用 `generator.complete(messages, temperature=0.2, label=block.block_id)`，API/解析失败返回 `None` |
| `generate_suggestions(pending, generator)` | 逐块调用，返回 `{block_id: RefinementUpdate}`，单块失败跳过 |
| `apply_curated(corpus_dir, updates, fname)` | 写回精化结果：更新顶层精化字段并新增 `curated` 字段；读-改-写全程持 `_CORPUS_LOCK`，写前 `snapshot_to_backups(path)` 快照到同目录 `backups/`（快照失败宁让本次保存失败也不无备份覆写），原子保存，返回写入块数 |
| `clear_curated(corpus_dir, block_id, fname)` | 删除 `curated` 字段（取消精化）；读-改-写全程持锁，写前快照；块不存在抛 `ValueError`，本就没有 curated 返回 `False` |
| `build_generator(profile_name=None)` | 按 API 档案构造 `AIBatchGenerator`；供应商语义缺 Key 返回 `None` |
| `REFINABLE_FILES` / `DEFAULT_CORPUS_DIR` | 常量：两个可精化语料文件名 / 语料目录 |
| `MAX_ITEM_CHARS` | 常量 `100`：LLM 建议单条清洗上限 |
| `_CORPUS_LOCK` | 模块级 `threading.RLock`：语料读-改-写进程内互斥（Windows 下 `os.replace` 与并发读同文件会 `PermissionError`） |
| `_clean_item(text)` | LLM 建议单条清洗：空白折叠为单空格、剔除控制/零宽字符、限长；只在 LLM 输出入口（`_to_update`）施加，人工编辑保存不经此路径 |

**`refinement_session.py` — `RefinementSession(corpus_dir)`**

| 接口 | 说明 |
|------|------|
| `pending` / `curated` / `normal` | 三池清单（只读属性） |
| `total` / `skipped_count` | 初始待精化总数 / 跳过条目数 |
| `saved_baseline` / `llm_baseline` / `row_states` | 双基线与行状态（只读属性，供对话框直读） |
| `blocks_for_scope(scope)` | `scope` 取 `pending` / `curated` / `all`，只过滤内存快照不重复读文件 |
| `is_pending(block_id)` | 判断块是否仍在待精化池 |
| `note_suggested(block, update)` | 记录批量建议：写 LLM 基线并置行状态 `suggested`（不回填编辑器） |
| `note_failed(block)` / `failed_blocks()` | 批量建议没出结果的块：行状态置 `failed`（清单标红「✕ 建议失败」）/ 按清单顺序取回建议失败、仍在待精化池的块（「重试失败项（N）」的重试范围，2026-12-23） |
| `record_llm_baseline(block_id, baseline)` | 单块建议回填编辑器时同步基线（不改行状态） |
| `baseline_update(block_id)` | 把 LLM 建议基线还原为 `RefinementUpdate`；无建议返回 `None` |
| `collect_update(block_id, texts)` | 收集字段文本为 `RefinementUpdate`；与磁盘基线一致返回 `None` |
| `apply_updates(updates_by_file)` | 批量写回，返回 `(成功块数, {文件名: 错误})` |
| `sync_saved(block, update)` | 写盘成功后的内存同步（基线 / 行状态 / 池迁移） |
| `skip_block(block)` | 移出待精化清单并清理基线与行状态 |
| `clear_curated_block(block)` | 取消精化；写盘成功前不做任何内存变更，失败原样上抛 |

**`suggest_controller.py` — `SuggestController`**

| 接口 | 说明 |
|------|------|
| `start(blocks, generator, *, single=False)` | 启动批量/单块建议；`single=True` 时结果需回填编辑器 |
| `cancel_and_shutdown()` | 中止在途建议：置取消标志并等线程收尾，线程确认退出后才释放 generator（防 httpx 连接池被另一线程关闭破坏）；仍在运行则转僵尸列表持有，生成器释放挂到该 worker 自身 `finished` 延迟执行（闭包捕获本轮实例）。僵尸持有只管应用存活期间——进程退出时对象照样被销毁，运行中的线程会让进程崩溃退出，退出前的等待见 `LIVE_WORKERS` 一行 |
| `is_running` / `total` / `done` / `failed` / `current_worker` | 状态属性，供对话框渲染总览与按钮可用性 |
| `is_single` | 只读 property（dc377e6）：当前轮是否单块建议，宿主区分单块/批量渲染按钮反馈 |
| 信号 `result_ready(block, update, is_single)` | **当前轮**逐块结果转发，进度计数已先行更新；非当前轮 worker 的迟到结果不进此信号（来源校验，a2eee24） |
| 信号 `stray_result_ready(block, update)` | 已取消那一轮 worker 的迟到结果（a2eee24）：不计任何计数，宿主按需落到块上——已完成的建议不浪费，但不得进新一轮进度小窗或按单块回填编辑框 |
| 信号 `finished(is_single)` | worker 正常结束且 generator 已释放后发出（取消/关闭路径不发） |
| `SuggestWorker` | `QThread`，`parent=None` + `__init__` 即入 `LIVE_WORKERS`（防 `start()` 与 `run()` 窗口期 GC 析构 running QThread）+ `finished→_retire()` 安全退场（`discard` + `deleteLater`）；`cancel()`（2026-12-22）置取消标志并取消生成器——不打断进行中的请求，等它返回后循环即退出 |
| `LIVE_WORKERS` | 模块级 `set`，持有运行中 worker 防 GC 析构。模块级 `atexit` 钩子 `_drain_live_workers()` 在进程退出前对其逐一取消并等线程结束（至多 15 秒，仍未结束则 `logging.shutdown()` + `os._exit(0)`，同 `ocr_worker` 的退役收口；2026-12-22）——此前持有引用挡不住进程退出时的析构，报「QThread: Destroyed while thread is still running」并崩溃（Windows 退出码 `0xC0000409`） |

**`rule_doc_service.py`**

| 分组 | 接口 |
|------|------|
| 常量 | `VALID_PROPOSAL_STATUSES` |
| audit 解析 | `parse_audit_output(text)` / `audit_issue_counts(issues)` |
| 数据段差异 | `parse_sync_diff(path)` / `sync_json_path(root)` / `confirmed_diff_path(root)` |
| 提案读写 | `list_proposals(root)`（每条含 total / none / approved / rejected / pending / merged；`pending` 为 2026-12-19 新增——按条目计「非 none 且 status=pending」，取代会重复扣减成负数的「总数 − none − approved − rejected」；`merged` 取 `.merged` 标记文件）/ `parse_proposal(path)` / `update_proposal_item(root, proposal_path, item_id, status, edited_text=None)` |
| 文档定位 | `doc_target_line()` / `doc_section_context()` / `doc_line_at()` / `doc_context_around()` |
| FAQ 原位修订 | `build_faq_revise_row(line, text)`（脚本实合入与 UI 差异预览共用，仅替换裁定列 `cells[2]`） |
| 疑难登记 | `load_pending()` / `add_pending()` / `pending_to_proposal()` |

**`audit_service.py`**

| 接口 | 说明 |
|------|------|
| `AuditIssue` | frozen dataclass：`kind` / `message` / `severity` / `target_tab` / `target`；三类时效条目（`curated_stale` / `curated_stale_possible` / `card_curated_stale`）的 `target` 自 bd0ee62 起挂**结构化命中清单**（hero/skill/card 与精化、调整日期的 dict 列表），供跳转逐站定位 |
| `audit_summary(root, pending_refinement=None)` | 汇总审计条目，空列表表示无问题；整体 `try/except` 包裹，异常降级为单条 `audit_self_failed` 提示（委托私有 `_audit_summary()` 执行实际校验） |
| `format_audit_issues(issues)` | 结构化条目 → 纯文本列表（兼容旧消费方/测试） |
| `collect_card_points(payload)` | 卡牌点数校验（`structure` / `total` / `bad_suit` / `bad_point` / `bad_row`：记录非对象或计数非数值，跳过并提示） |
| `collect_equip_attrs(equips)` | 装备属性校验（`structure` / `count` / `bad_subtype` / `bad_distance` / `bad_row`：记录非对象，跳过并提示） |
| `collect_missing_settlements(specials)` | 专属牌/战法牌缺结算详情（死士豁免） |
| `collect_unclassified(hero_names, classification)` | 未归类武将名（升序）；过滤无名条目（`None`）防 `sorted` 因 `None` 与 `str` 比较抛 `TypeError` |
| `collect_orphan_category_keys(hero_names, classification)` | 分类表引用未知武将（反向校验，升序） |
| `collect_unknown_heroes(specials, hero_names)` | 专属牌引用未知武将（泛指/括号注释跳过，升序） |
| `collect_timeline_risk_messages(root)` | 时间轴风险（UI 横幅用），返回文案列表 `list[str]`。**2026-09 变更**：移除 override 风险段（TRIGGER_OVERRIDES 已删除）。**2026-12-19 变更**：缺失文案收敛为常量 `TIMELINE_MISSING_MESSAGE`，`_audit_summary` 据此把返回的文案分流为 `timeline_missing` / `heroes_unsynced` 两种条目（处置不同，待办条分别给动作）；名称与返回契约不变——这两类处置不在左栏行上，不计角标、不随文案带出涉及武将数 |
| `collect_stale_curated(root)` | 精化时效复核（武将）：技能级确证 + 武将级存疑兜底，按 `event_skill_names` 有效技能名分流（4a614a1），`"新增"` 事件不触发 |
| `collect_stale_card_curated(root)` | 精化时效复核（卡牌）：数据源 `data/card_changes.json`，block_id 按 `card_{id}_{name}` 前缀反解卡牌 id |
| `GENERIC_HERO_NAMES` | 泛指/占位武将名 `{"通用", "—", "众多武将"}`，校验与 UI 共用 |
| `_maybe_int(value)` | 容错 `int()`：解析失败返回 `None`，审计对坏计数降级提示不自身抛异常 |

**`hero_brief.py`**

| 接口 | 说明 |
|------|------|
| `load_hero_briefs(root, fallback_names=None)` | 返回 `(names: set[str], positions: dict[str,str], skills: dict[str,str])`；`heroes.json` 缺失时用传入回退集合，技能文本按行拼接 |

**`corpus_validity_service.py`**（2026-12-17 新增，语料有效性判定，见 3.11）

| 接口 | 说明 |
|------|------|
| `KIND_GUIDE` / `KIND_COMBO` / `CORPUS_FILES` | 判定对象语料：kind → `武将攻略RAG语料.json` / `组合RAG语料.json` |
| `STATUS_PENDING` / `STATUS_VALID` / `STATUS_INVALID` | 条目状态：待判定（运行时推导）/ 有效 / 失效 |
| `VERDICT_VALID` / `VERDICT_INVALID` | 人工判定结论（写入块 `validity.verdict`） |
| `PREJUDGE_NO_IMPACT` / `PREJUDGE_IMPACT` / `PREJUDGE_FAILED` / `PREJUDGE_VERDICTS` | AI 预判结论三态：不影响 / 可能影响（点名条目）/ 预判失败（2026-12-20） |
| `Prejudgment` | 冻结数据类（2026-12-20）：一名武将的 AI 预判——`verdict` / `affected`（被点名的条目名称，只含该武将名下确实存在的条目）/ `reason` / `model` / `judged_at` / `truncated`（预判时超长只取了开头的语料块数：由 `prejudged_groups` 按当前正文现算，不进缓存）；只是建议，不进语料文件 |
| `ValidityChange` / `ValidityBlock` / `ValidityUnit` | 冻结数据类：一次官方调整的证据（hero/date/change_type/title/ref/note/skills）/ 单元内语料块的只读视图 / 判定单元（攻略武将组、配队武对阵；`exempt_changes` 为基线后已自动豁免的措辞级调整，2026-12-20） |
| `HeroGroup` / `group_units_by_hero(units)` | 待判定单元按被调整武将归并（2026-12-20）：`hero` / `units` / `changes` + 与 `ValidityUnit` 对齐的 `label` / `heroes` / `status` / `blocks`，`whole`（只由该武将触发，可整将判定）/ `mixed`（另有其他武将触发，需逐条）/ `last_change`；`prejudge` 为仍对得上依据指纹的 `Prejudgment`（没有为 `None`），`clean` = 预判不影响、没有点名条目、正文也都看全（可进跨武将的「全部判有效」）；最近调整越新越靠前，同日按武将名 |
| `load_validity(root)` | 两份语料的全部判定单元（攻略在前、配对在后，各按语料块序）；语料缺失/损坏按空处理并告警，畸形块跳过 |
| `pending_validity(root)` / `pending_counts(units)` | `{"guide": 武将组数, "combo": 武将对数}` 的待判定数（审计横幅与总览文案用） |
| `sort_units(units)` | 待判定在前（最近调整越新越靠前），其余按名称 |
| `judge_units(root, units, verdict, note, today)` | 同一结论写回多个单元（整将判定有效，2026-12-20）：全部文件读完并核对块都在才开始写，每个语料文件一次快照 + 原子写；返回 `is_current` 变化的块数，>0 时作废进程内 Retriever 单例；失败抛 `OSError` / `ValueError` |
| `judge_validity(root, unit, verdict, note, today)` | 单个单元的判定写回（`judge_units` 单元数为 1 的特例）；持锁 + 写前快照 + 原子写，返回 `is_current` 变化的块数；失败抛 `OSError` / `ValueError`，不留半写状态 |

**`validity_prejudge_service.py`**（2026-12-20 新增，语料有效性 AI 预判，见 3.11；纯函数、无 Qt）

| 接口 | 说明 |
|------|------|
| `CACHE_FILE` / `RATE_LIMIT_COOLDOWN_SECONDS` / `MAX_BLOCK_CHARS` / `SYSTEM_PROMPT` | 常量：缓存文件名 `validity_prejudge_cache.json`（`data/` 下，不入库）/ 无响应冷却 60 秒 / 单块正文进提示词的上限 1200 字（超长只取开头）/ 系统提示词（判定规则 + 只输出 `{"affects", "affected", "reason"}`） |
| `cache_path(root)` / `load_cache(root)` / `save_cache(root, cache)` | 缓存读写：文件 `{"version": 1, "heroes": {键: 条目}}`，原子写；缺失 / 损坏按空处理并告警（判定页每次重读快照都会读） |
| `fingerprint(group)` / `entry_key(group)` / `entry_of(group, result)` / `cached_entry(cache, group)` / `needs_prejudgment(cache, group)` | 依据指纹（该武将的调整证据 + 名下条目正文的 md5；条目与调整各自排序后再算，只认内容不认排列）/ 键 `语料类型/武将` / 缓存条目（结论 + 指纹 + 模型名 + 日期）/ 仍对得上指纹的条目（对不上返回 `None`）/ 没有可用预判（没判过或上次失败）才需要再调用 |
| `prejudged_groups(root, units)` / `truncated_blocks(group)` | 归并待判定单元并把仍有效的预判挂到各武将行（判定页按武将时清单的数据来源），预判带 `truncated`（超长只取了开头的块数，按当前正文现算、不进缓存）/ 数出这样的块数 |
| `evidence_text(group)` / `corpus_text(group)` / `build_messages(group)` | 提示词装配：调整证据纯文本 / 名下待判定语料（逐条「名称 + 正文」）/ `[system, user]` 消息列表 |
| `parse_prejudgment(response, group)` | 大模型返回 → `Prejudgment`；不合法抛 `InvalidPrejudgment`（点名了清单里没有的条目也算）；`affects=false` 却点名了条目的按「可能影响」 |
| `prejudge_hero(generator, group, *, note)` | 一名武将的调用：输出不合法原地重试一次，无响应冷却后重试一次（冷却前经 `note` 说一声；只在后面还有一次尝试时冷却，末次失败后不再白等，2026-12-22）；返回 `(Prejudgment, 是否触发过限流冷却)`，仍失败抛最后一次的异常 |
| `with_meta(result, generator)` | 补模型名（`generator.model`）与预判日期 |

**`retrieval_diagnostic.py`（2081b5b 新增）**

| 接口 | 说明 |
|------|------|
| `diagnose(query, top_k=12, heroes=None) -> dict` | 纯 dict 输出、不碰 Qt；函数内惰性 import Retriever。返回 `{query, heroes, top_k, items, trace, known_heroes, backend, elapsed_ms}`，items 行含 `block_id / kind / hero / score(4位) / source / rrf(5位) / is_current / as_of / dropped / text[:160]` |
| `DiagnosticWorker(QThread)` | 信号 `result_ready = Signal(object)` / `failed = Signal(str)`；`run()` 中 `LIVE_WORKERS.add(self)` … `finally: discard(self)`，异常经 `failed` 回 GUI |
| `LIVE_WORKERS` | 模块级 `set`，兜底持有运行中线程防对话框销毁连带析构（Qt6 running QThread 析构 = qFatal） |

### 4.3 `src/business/maintenance/`（RAG 三文件）

| 文件 | 接口 | 说明 |
|------|------|------|
| `corpus_services.py` | `CardPointsService` | `add_card` / `replace_card` / `delete_card` / `add_rule` / `update_rule` / `delete_rule` + `repository` 透传 |
| | `SpecialCardsService` | `add_item` / `update_item` / `delete_item` + `repository` |
| | `ClassificationService` | `save` / `add_category` / `update_category` / `delete_category` / `set_counter_chain` / `set_hero_categories` + `repository` |
| | `ComboService` | `save_manual_combo` / `delete_combo` + `repository`（归 `module_peak_combos.md`） |
| `classification_suggest.py` | `suggest_hero_categories(hero, skills_text, position, categories, generator)` | LLM 从分类清单中选机制分类（可多选）；返回 `None`=失败，`list`=已过滤（只含清单内、去重保序，可能空） |
| `rule_doc_ops_service.py` | `validate_confirmed_row(diff, new)` | 校验确认行：非空、完整表格行（以竖线开头结尾）、列数与原文一致；返回错误消息，`None` 表示通过 |
| | `save_confirmed_diffs(root, rows)` | 确认清单原子写盘（`sync_rule_stats.py --apply-json` 的输入） |

### 4.4 `src/ui/maintenance/`

| 文件 | 关键接口 |
|------|---------|
| `maintenance_workspace.py` | `MaintenanceSourceNav`（`WIDTH=230`；信号 `source_selected` / `rebuild_requested` / `meta_requested`；`add_group` / `add_source` / `select` / `set_selected` / `set_task_states` / `set_badges(badges)` / `item_keys` / `status_text`；状态词 → 色调映射含 `待同步`=warning / `未构建`、`未完成`=danger，`待同步` / `待重建` / `未构建` / `未完成` 亮 ↻ 单项重建按钮；行内待办角标 `badge_label`（名称与状态词之间，`_NavItem.set_badge(count, danger, tooltip)`：数量 0 隐藏、任一条错误级即红否则橙、悬停逐条列明细，2026-12-19））；`MaintenanceWorkspace`（`LOG_COLLAPSED_HEIGHT=32` / `LOG_EXPANDED_HEIGHT=180`；`add_group` / `add_source` / `select_source` / `has_source` / `current_source_key` / `set_interactive` / `expand_log` / `collapse_log` / `is_log_expanded` / `on_log_output` / `reset_unread` / `set_log_meta` / `set_cancel_visible(visible)`（日志头部「取消」按钮，`cancel_requested = Signal()`，2026-12-19）/ `set_log_history(items)` 历史下拉刷新——`history_selected = Signal(int)` 仅用户点选上报；`show_page(widget)` / `hide_page(widget, *, drop=False)` 页内工作区入栈显示 / 离开回到进入前的左栏项，2026-12-19） |
| `rag_maintenance_panel.py` | `RagMaintenancePanel`（信号 `data_changed`——预留信号，当前全仓无消费方，注释说明未来组合根桥接方向；`hero_update_requested`——待办条「去更新武将数据」交主窗口打开公告更新对话框，2026-12-19；`task_state_changed = Signal(str, str)`——任务进行中 / 失败 / 空闲上报主窗口状态栏维护胶囊（`status_chips.set_maintenance_state`，2026-12-19）；`refresh()` / `reload_data()` / `_run_module(module, extra_args)`（`_run` / `_run_index` 薄包装；忙守卫含 `self._rule_doc.is_script_running()` 跨运行器互斥，f27dfe3）/ `_jump_to_issue(issue)`（无落点页签的三类条目在此直接处置：`hero_corpus_stale` 重建武将语料、`heroes_unsynced` 发信号、`timeline_missing` 弹说明；待办条按钮有无 = `weekly_todo_banner.issue_button_text` 非空）/ `_show_corpus_meta(key)`（分派 `corpus_meta_viewer` 的只读查看器，「向量索引」行在索引「未完成」时带警示行）/ `_open_diagnostic()`——打开只读检索诊断抽屉，关闭不触发 `refresh()`；`_open_refinement(review_level="")` 最近一次审计的时效命中清单 → 待复核范围定位 / `_open_validity(kind)`——两个入口都委托 `_workbench`（`MaintenanceWorkbenchHost`，页内工作区，2026-12-19；左栏「武将攻略」「组合语料」与待办条「去判定」共用）；`_run_prejudge(kind)`——判定页「AI 预判」请求的落点（2026-12-20）：没有可用的大模型档案时不启动、落 `_PREJUDGE_BLOCKED` 结果条，否则 `_run_module("src.scripts.prejudge_validity", ["--kind", kind])`）；左栏 11 项（`EDITABLE_SOURCE_ITEMS` 5 + `READONLY_CORPUS_ITEMS` 5 + `INDEX_TASK_NAME` 向量索引）；`task_states` / `index_state` / `INDEX_TASK_NAME` / `INDEX_DIR` 顶部 re-export 自 `corpus_freshness`（模块级名字兼容）；执行历史快照 `_log_runs`（`_MAX_LOG_RUNS=10` / `_MAX_RUN_TEXT_CHARS=100_000`）+ `_begin_log_run` / `_finish_log_run` / `_sync_history_combo` / `_show_log_run`；任务状态中枢 `_task`（`MaintenanceTaskState`，2026-12-19）：语料 / 索引 / 元规则脚本 / AI 预判统一经 `_finish_task(code, outcome, note, corpus_changed)` 收尾（日志结论行、toast、状态栏胶囊、执行历史），语料有变更且成功后经结果条 `ScriptResultBar` 提示「立即同步」向量索引，AI 预判（kind=`prejudge`，2026-12-20）只写本地缓存不动语料——收尾改为刷新判定页、通道不可用时留「预判未执行 · [打开 API 配置]」结果条（入口留到预判跑成才撤下；`refresh()` 只按索引状态重设「立即同步」类结果条，此前一律重设、索引最新就把入口收起，2026-12-22），`_run_module` 不拿精化页未保存的修改拦它；页面级结果条的下一步由 `_on_result_action(key)` 按意图键分派（`OPEN_API_CONFIG` 打开 `SettingsDialog`，其余是「立即同步」），`_on_rule_doc_host_action(key)` 承接元规则页签结果条的下一步意图（查看日志 / 重建元规则语料 / 同步向量索引），`_cancel_run()` 供日志头部「取消」（每次确认），`confirm_close()` 供主窗口 `closeEvent` 关闭前确认（2026-12-20：任务进行中或精化页有未保存内容时弹「知识库维护尚未完成」；可取消的任务确认后经 `_abort_run()` 终止——与「取消」同一段——并等进程树退出、至多 `_CLOSE_WAIT_SECONDS=3` 秒；不可取消的只提示「等它结束后再关闭」；元规则脚本转 `RuleDocPanel.cancel_script()`）；待办数字一次算清（`maintenance_todo_badges`：左栏角标、精化按钮文案、操作栏摘要、本周待办条六步同源）；本周待办条 `_weekly_banner`（`WeeklyTodoBanner`）由 `_refresh_todo_banner(issues)` 喂入 `weekly_steps` 与步骤之外的条目，`_on_todo_step(step)` 把各步的下一步落到对应工作台（⑤ 先切到左栏「元规则母本」再进提案工作台，2026-12-20）；页内工作区 `_workbench`（`MaintenanceWorkbenchHost`，2026-12-19）：操作栏 `_zoom_button` 随 `state()` 切换「放大工作区 / 还原工作区」（仅有效性判定显示时出现：索引精化只开独立窗口，`can_embed()` 为假，2026-12-20），`_on_corpus_changed(source)` 处理工作区写盘反馈（刷新 + 索引落后时留「立即同步」结果条，取代原关闭弹窗时的 `_ask_rebuild_index` 询问），`_run_module` 启动前以 `task_block_reason()` 拦截，`_set_busy` 一并禁用工作区，语料重建收尾 `invalidate()` 作废快照；面板内「重建语料」`_rebuild_buttons`（2026-12-19：`_setup_sources` 向 5 个维护对象面板的 `_action_bar.actions_layout` 最左各注入一个按钮，`refresh()` 按对应语料是否「待重建」显隐，点击走 `_on_rebuild_requested(task)`，`_set_busy` 一并禁用） |
| `readonly_viewer_dialog.py` | `ReadonlyViewerDialog(title, subtitle, meta_text, body, *, note="", parent)`（6db5355 新增，96 行）：只读长文本查看器——元信息可选中复制、可选 ⚠ 警示行、只读 `QPlainTextEdit` 正文（408KB 级语料惰性布局，不走 2 万字符 Markdown 渲染上限）、查找框回车/「下一个」到尾回绕续找（`_find_next`），「无匹配」状态提示；供语料内容查看与执行历史弹窗共用 |
| `suggest_progress_dialog.py` | `SuggestProgressDialog(total, parent)`（dc377e6 新增，79 行）：批量 LLM 建议非模态进度小窗——进度条「建议中 %v/%m」、状态行「失败 N · 最新完成：X」（失败块传 `latest_name=None` 只累计失败不冲掉成功记录）、去掉标题栏关闭按钮只留「取消」（`cancelled = Signal()` 交宿主善后，退出路径不绕开宿主）；宿主逐块结果回调经 `update_progress(done, total, failed, latest_name)` 喂数 |
| `retrieval_diagnostic_dialog.py` | `RetrievalDiagnosticDialog`（880×560 只读抽屉，2081b5b 新增）：查询框（回车触发）+ `top_k` 下拉（5/8/12/20）+ 9 列候选去向表（排序开启、首列 Stretch）；`DROP_LABELS` 剔除原因中文映射；填充前 `setSortingEnabled(False)` 填完恢复（防逐 setItem 即时重排串行）；`closeEvent` 只摘引用 + `worker.wait(2000)`，不 deleteLater 运行中线程（`LIVE_WORKERS` 兜底） |
| `index_refinement_dialog.py` | 清单/编辑构建与纯渲染拆入 `refinement_list_pane.py` / `refinement_editor_pane.py`（对话框以 ~20 个单行 property 桥保持既有测试锚点名）；`IndexRefinementDialog(corpus_dir, parent, *, review_hits=None, review_focus="")`（2026-12-14：审计时效命中清单 + 复核级别 skill/hero/card，进「待复核」范围并定位同类首条；取代 bd0ee62 / c0ef7a8 的 `focus_queries` 搜索词定位），构造时 `resize(1160, 720)`；2026-12-19 起由 `maintenance_workbench_host` 承载为页内工作区——分割器存为 `_splitter` 供宿主按默认比例分配清单 / 编辑区，`task_block_reason()` 供宿主在重建任务前拦截（未保存修改 / 建议进行中），`release_suggestions()` 供宿主窗口关闭时中止在途建议并释放生成器（不做未保存确认，2026-12-20），`show_review(level)` 在已打开的页面里切到「待复核」并定位到该级别第一条（构造时的定位与宿主「去复核」的定位共用一段，2026-12-20）。顶部范围 `pending`/`curated`/`all` + 有复核清单时追加的 `review`；行状态 `pending`/`suggested`/`modified`/`refined`/`generated`/`stale`/`failed`（2026-12-23）；字段状态 `empty`/`llm`/`manual`/`saved`。时效复核：「待复核」范围由会话 `review_blocks` / `stale_hits` 供数，`_goto_next_stale(level, after_current)` 在可见清单内环形定位（「下一条待复核 ▸」与处理后的自动跳转共用），`_confirm_still_valid` 内容不变只刷新精化日期；复核依据（原因横幅 + 左栏前后文本差异）由 `RefinementEditorPane.show_review` 渲染。建议进度小窗（dc377e6）：`_suggest_all` 先建小窗后启动（身份比对守卫防同步替身链路下已关闭小窗复活）、`_on_suggest_result` 逐块喂进度（丢弃守卫之前喂数，被丢弃块计数照走）、`_cancel_suggest` 取消后留在对话框恢复按钮（已返回建议保留在清单）、`reject` 先行关闭小窗；关闭善后三路径（任务结束/取消/宿主关闭）收口 `_close_suggest_progress()`；单块建议按钮「建议中…」文字与可用性统一收口 `_update_overview_buttons`。范围按钮经 `_scope_buttons` dict 按名引用（195f212）——程序切范围（`_set_scope`）回写高亮用 `self._scope_buttons[scope]`，不再依赖 `QButtonGroup.button(2)` 魔法索引（ghost 角色 `:checked` 选中态规则 2026-12-14 补齐）。迟到结果隔离（a2eee24）：`stray_result_ready` 接 `_on_suggest_result(..., stray=True)`——已取消那轮的迟到建议照常落到块上，但不进新一轮进度小窗计数、不按单块回填编辑框或弹失败框。单块建议数据保护（2026-12-19）：`_suggest_current` 与批量建议同款脏确认，启动时记 `_suggest_start_texts` 编辑器快照，`_on_suggest_result` 到达时内容有变即不覆盖只提示；`_update_overview_buttons` 算出 `confirm_primary` 后委托 `RefinementEditorPane.set_confirm_primary`（「确认仍有效」出现时为主按钮、「保存当前」降次；操作行顺序 建议 / 跳过 / 取消精化（GHOST）/ 保存 / 确认仍有效）。**建议失败重试（2026-12-23，cfe06a4）**：批量建议失败块由 `_on_suggest_result` 记账 `note_failed`（清单标红「✕ 建议失败」，不再逐块弹窗），`_suggest_all(blocks=None)` 参数化后「重试失败项（N）」按钮（`refinement_list_pane.retry_failed_button`，仅清单里有失败块时可见）传 `failed_blocks()` 只重跑失败块；`_finish_suggest_all` 失败汇总由模态框改为页内 toast（全部成功也提示「已为 N 块生成建议」） |
| `rule_doc_panel.py` | `RuleDocPanel(root, parent=None, *, external_busy_check=None)`（宿主注入跨面板互斥检查，None 时仅自身 runner 互斥），四个子页签（文档状态 / 数据段差异 / 提案工作台 / 疑难登记）；信号 `data_changed` / `script_started` / `script_output(bytes)` / `script_finished(int)`；公共方法 `is_script_running()`（供宿主互斥检查）/ `set_scripts_enabled(enabled)`（宿主构建执行期间禁脚本入口）；`_run_script(...) -> bool` 返回是否已启动（2026-12-19：`refresh_audit` 据此在入口被拦时就地撤回 `AuditTab.set_checking(False)`；`AuditTab.check_requested` 接 `refresh_all`，空态「开始检查」与「刷新状态」同一条串行检查链）。**补反馈与闭环（2026-12-19）**：信号 `host_action_requested = Signal(str)`（子页签结果条「下一步」中需宿主执行的意图：查看日志 / 重建元规则语料 / 同步向量索引）；`running_task() -> (友好名, module, 可否取消)` 与 `cancel_script()` 供宿主日志头部「取消」；`_on_finished(code, status, on_finished, *, sentinel_codes, sentinel_note, failure_codes, cancelled)` 按结局四类（成功 / 提醒 / 失败 / 取消）给结论行，结果文案与下一步在 `rule_doc/script_feedback.py`；子进程以 `-u` 启动（管道下 `print` 全缓冲，日志头部进度靠脚本阶段行实时解析）；页签角标「提案工作台（N）」取 `pending_count`，待处理数一变（`ProposalTab.pending_count_changed`）即回写并重算下一步建议（2026-12-22；此前只在 `refresh()` 里写，分诊 / 审阅后不点「刷新状态」就一直是旧数字） |
| `rule_doc/audit_tab.py` | `AuditTab`（2026-12-19）：首次结果到达前只显示中性空态 + 「开始检查」，横幅 / 汇总表 / 明细表 / 「无问题明细」空态一律隐藏（此前绿色横幅 + 空表头 + 「文档校验通过」空态会拼出「已检查且通过」的假象）；`set_checking(checking)` 检查进行中禁用按钮并切「正在检查文档…」；`apply_audit_result` 在从未拿到结果时崩溃 → 横幅「文档校验未完成」+ 空态「检查未完成」可重试 |
| `rule_doc/pending_add_dialog.py` | `PendingAddDialog`（2026-12-19）：疑难登记单表单弹窗（描述必填多行 + 涉及可空，`values()` 取值）；取代 `pending_tab._add_pending` 里两步 `QInputDialog` 串联 |
| `rule_doc/proposal_tab.py` | `ProposalTab`：提案清单 / 详情 / 逐条确认；`_sync_apply_button`（2026-12-19）按可合入条数启停「合入已确认提案（N）」，清单标签带「待处理 N」「已合入」且已合入批次沉底（`_proposal_pending` 与标签同取 `list_proposals` 的 `pending`），`_apply` 确认框写明条数与回滚、此前合入过再提醒。**2026-12-19**：操作列只留一个「审阅」按钮（双击行等同），`_open_confirm_dialog(row)` 以回调模式驱动 `ProposalItemConfirmDialog` 连续审阅——从当前行起的后继待确认条目成队，审完汇总 toast「已审阅 N 条：通过 a · 驳回 b」；`_result_bar` 页签内结果条（`show_result`）+ `next_step_requested = Signal(str)` 下一步意图，`set_busy(busy, running)` 脚本期间置灰脚本入口。没有可用的 API 档案时 `_generate` 不启动脚本、不弹询问框，直接落 `generate_result(3, "failure")` 结果条（「分诊未执行：大模型通道不可用 · [打开 API 配置]」，与脚本报告通道不可用时同一条）。**重复合入防护（2026-12-23）**：`_refresh_table` 按条目 `merged_at` 把状态列显示为「已合入」、汇总条追加「· 已合入 N」且已合入不计入三态统计；`_sync_apply_button` 与合入器同口径排除已合入（合入完成后按钮回到（0）并禁用）；确认框改说明「已合入的条目不会重复写入，本次只合入新通过的条目」 |
| `rule_doc/proposal_confirm_dialog.py` | `ProposalItemConfirmDialog(item, parent, doc_path, *, change=None, on_decide=None, position=None)`（2026-12-19 重写为审阅窗口，312 行，取代只读的 `ProposalDetailDialog`）：左证据区三页签（变更原文 / 差异对比 / 文档上下文——锚点段落黄底高亮、前后各 6 段）+ 右决定区（来源落位、判定依据、理由、改判类型与落位、草案文本、校验提示、驳回 / 修订 / 主按钮）。理由放进限高滚动区（`_RATIONALE_MAX_HEIGHT` = 140，`_fit_rationale_height` 按折行后的内容高度收口，做法同 `validity_evidence_view` 的证据区）：过长可滚动，不挤压下方的合入文本。回调模式 `on_decide(status, edited_text, reclassified)`：返回 `False` 留在当前条目（写盘失败）、`None` 全部审完关窗、元组则载入下一条；有下一条时三个决定按钮文案带「并下一条」，Ctrl+Return 触发主按钮，手动切过证据页签后不再跟随条目类型自动切页。判定失败条目停在占位项上直接驳回时，回调拿到的改判类型是条目原类型——占位项不是类型（2026-12-22 修复：此前空串被写回，条目类型清成空白、分诊结论失真；「通过」仍被「请先选择改判类型」拦下）。非回调模式（`choice()` / `reclassified()`）保留供单条确认复用 |
| `rule_doc/diff_tab.py` | `DiffTab`（2026-12-19）：`_result_bar` 页签内结果条（`show_result`，下一步意图经 `next_step_requested = Signal(str)` 上行）+ `set_busy(busy, running)`（脚本期间禁用刷新与应用，`--apply-json` 在跑时应用按钮显示「应用中…」）。**交互加固（2026-12-23）**：统计行加类型筛选下拉（`_KIND_FILTERS` 全部/仅全自动/仅候选/仅校验点，`_apply_kind_filter` 只藏行不改勾选，统计与应用按整表计）与「全选/全不选」（`_set_all_checked` 只作用于筛选后可见且可勾选的行）；详情弹窗加「打开文档」（`QDesktopServices.openUrl`，无 .md 关联时提示给路径）；`apply_diff_result` 重建前 `_collect_edits()` 按行身份 `_edit_key`（段+行号+类型+old 快照）认回勾选与确认值——刷新不再丢弃编辑，`RuleDocPanel.refresh_all` 删除丢弃确认分支；`_collect_confirmed_rows` 校验一次报全、恢复筛选并定位第一条出错行（行号用文档行号） |
| `rule_doc/script_feedback.py` | 脚本结果文案与下一步意图（纯函数，192 行，2026-12-19）：意图键 `SYNC_INDEX` / `REBUILD_RULE_CORPUS` / `OPEN_API_CONFIG` / `GOTO_DIFF` / `VIEW_LOG` / `REFRESH`；`generate_result(code, outcome, output="")` / `apply_proposal_result(code, output)` / `apply_json_result(code, output)` 按（退出码, 结局）给出 `(语气, 标题, 正文, (按钮文案, 意图键) 或 None)`；`next_step_status` 顶部下一步建议；失败码文案表 `GENERATE_FAILURE_NOTES` / `APPLY_FAILURE_NOTES` / `APPLY_JSON_FAILURE_NOTES`；需留意文案表 `APPLY_NOTICE_NOTES`（4 已合入但语料重建失败 / 5 已合入但收尾未完成，按提醒不按失败；`APPLY_NOTICE_CODE = 4` / `APPLY_NOTICE_NOTE` 是其中 4 的别名；说明与结果条结论是同一句，日志末行写「⚠ 已合入，但元规则语料重建失败」）与 `APPLY_JSON_NOTICE_CODE = 3` / `APPLY_JSON_NOTICE_NOTE`（数据段已写入但收尾未完成）；`CRASH_MARK` + `script_crashed(code, output)`（2026-12-22）：脚本未捕获异常的退出码恒为 1、与业务码撞码，退出码 1 且输出含崩溃标记行即按失败收尾、不套业务码文案；**合入附带结论（2026-12-23）**：`_NOOP_RE` 识别「无需写入：N 条已在文档中」给「无需写入」结局（母本未动、语料未重建，不套「合入完成」）、`_SKIPPED_RE` 识别「另有 N 条已在文档中」在「合入完成」正文附注未重复写入条数 |
| `maintenance_task_state.py` | `MaintenanceTaskState(QObject)`（331 行，2026-12-19）：知识库维护页任务状态中枢——`begin(label, module, args, *, kind, cancellable)` / `note_output(text)`（`TaskProgress.feed` 解析脚本现有阶段行与计数行得进度，不另造进度协议）/ `request_cancel()` / `header_text()`（日志头部：任务名 · 进度 · 已用时）/ `kind`（本次任务的通道类型）/ `outcome_for(code)` / `conclusion_text` / `result_text` / `finish(outcome)`；信号 `tick(str)`（每秒）/ `state_changed(str, str)`（running / failed / idle）。`CHIP_KINDS`：只有长任务（语料重建 / 索引重建 / 分诊 / AI 预判）进行中才上报 `running` 占状态栏胶囊，失败一律上报 `failed`。结局四类 `success` / `notice` / `failure` / `cancelled`（`OUTCOME_WORDS` / `OUTCOME_MARKS`：✔ ⚠ ✘ ⊘）；`CANCELLABLE_SCRIPTS` 登记可取消脚本（分诊起草）；`TaskProgress.failure_text()` 从 `maintain_rag` 的判定行点名语料任务失败（完成 / 失败 / 未执行各几项）；`friendly_label` / `rule_doc_script_label` 把命令行翻成友好任务名（「重建全部语料」「重建语料+索引」「重建某语料」「重建向量索引」「AI 预判有效性」…）。AI 预判（2026-12-20，kind=`prejudge`）：进度行沿用分诊的 `[i/total] 名称 → 结论（耗时）` 格式；退出码常量 `PREJUDGE_EXIT_NOTHING_PENDING = 2` / `PREJUDGE_EXIT_LLM_UNAVAILABLE = 3`——2 是成功并写明原因，3 是提醒「大模型通道不可用，预判未执行」；结论行按结局走而不按退出码（`conclusion_text` 的兜底分支看 `outcome == "success"`）；取消文案「已完成武将的预判结果会保留，下次只补未判的；已产生的大模型调用费用无法收回」 |
| `maintenance_todo_badges.py` | 待办呈现换算（纯函数，232 行，2026-12-19）：`nav_badges(issues, proposal_pending)` 左栏项 key → (数量, 是否错误级, 悬停明细)、`refinement_counts` / `refine_button_text` 精化按钮「索引精化（N · M 待复核）」、`status_summary` 操作栏摘要；本周待办条（2026-12-19 设计评审）：`issue_step(issue)` 审计条目归入六步之一（`STEP_SOURCES`…`STEP_INDEX`）或不属于任何步骤、`weekly_steps(issues, rows, proposal_pending, index_row)` 产出六个 `TodoStep(order, title, count, summary, action_text, issues)`、`unassigned_issues` 步骤之外的条目、`todo_headline` 收起态的一行、`step_mark(order)` 步骤序号的界面写法（圈码 ①–⑥，收起态导语与展开态步骤行共用，2026-12-20）、`banner_order` 同组内错误在前 |
| `weekly_todo_banner.py` | `WeeklyTodoBanner(QFrame)`（220 行，2026-12-19；2026-12-20 精简展开态）：本周待办条控件，objectName 以 `noticeBanner*` 为主（动作按钮另用 `#weeklyTodoAction` 紧凑尺寸的 QSS）；`render(steps, others)` 按六步现状重排（收起时标题行下一行「下一步」+ 该步动作；展开则三列清单——步骤列 / 说明 / 右缘动作），标题行右端是「展开全部 / 收起」同一个按钮（`toggle_button`，切换前后位置不变），`toggle()` 展开 / 收起（`expanded` 留在控件内、刷新不折叠）；信号 `step_requested(TodoStep)` / `issue_requested(AuditIssue)`；`ISSUE_BUTTON_TEXT` + `issue_button_text(issue)` 条目动作按钮文案（无落点页签且未登记的类型没有按钮）；`brief_text(message)` 条目的短文案（第一分句） |
| `maintenance_workbench_host.py` | `MaintenanceWorkbenchHost(root, workspace)`（389 行，2026-12-19）：索引精化 / 有效性判定的页内工作区承载（见 3.13）——`open_refinement(review_hits, review_focus="")` / `open_validity(kind)` / `toggle_zoom()` / `state() -> (工作台名, 是否放大)` / `can_embed() -> bool`（显示中的工作台能否以页内形态显示，2026-12-20）/ `set_enabled(enabled)` / `task_block_reason()` / `invalidate()` / `refresh_validity()`（AI 预判结束后让判定页重读快照，没有判定页时为空操作，2026-12-20）/ `shutdown()`（主窗口关闭确认后让精化页中止在途的 LLM 建议，2026-12-20）；信号 `corpus_changed(str)`（语料目录有写盘：写盘的工作区名，外部改动为空串）/ `page_changed()` / `prejudge_requested(str)`（判定页请求 AI 预判：转发当前语料类型，脚本由面板执行，2026-12-20）；内部 `_WorkbenchPage`（无布局的承载件，手工铺满且不小于工作台最小尺寸，并钉在左上角）、`_Page`（工作台 + 页容器 + 滚动区 + 快照依据）；`corpus_stamp(corpus_dir, names)` 修改时间快照，`REFINED_CORPUS_FILES` / `LIST_WIDTH_CAP=520` / `WATCH_DEBOUNCE_MS=300` / `_SCROLL_SLACK=20` |
| `corpus_validity_dialog.py` | `CorpusValidityDialog(root, parent, *, kind)`（459 行）：语料有效性判定工作台——总览 / 类型切换 + 清单 / 详情编排；2026-12-19 起分割器存为 `_splitter`，`show_kind(kind)` 供宿主每次进入时切类型并重读快照（类型不变时保留选中与输入到一半的备注），`reload()` 供预判结束后保持选中重读；清单分组（按武将 / 按条目）的落点 `_sync_mode`、详情区两页 `_detail_stack`（`_show_row` / `_open_unit` / `_back_to_hero`）、整将判定 `_on_judge_group` 与判定后定位 `_reload_after_judge`；按武将时清单来源 `_rows` = `prejudged_groups`，`_render` 末尾按当前清单里可批量的武将刷新「全部判有效」的数字；信号 `prejudge_requested(str)`（当前语料类型）；`_on_judge_all` / `_confirm_judge_all`（2026-12-20）：只写当前清单里预判不影响、没有点名、正文也都看全且可整将的武将各自的 `whole`，备注「AI 预判不影响，批量判定有效」 |
| `validity_hero_pane.py` | `ValidityHeroPane(QFrame)`（227 行，2026-12-20）：按武将判定的详情区——顶部操作行（「AI 预判」`prejudge_button` / 「全部判有效」`judge_all_button`，面向整份清单，`set_batch_scope(heroes, units)` 随可批量的武将数改文案与启停）/ 武将头（含 AI 预判徽标 `ai_badge`）/ 横幅 / 调整证据（只展示一次）/「名下待判定条目」表（`unit_table`，`cellClicked` 而非 `currentCellChanged`：从条目详情返回后再点同一行也要能进去；被 AI 点名的条目黄字 + `NAMED_TOOLTIP`）/「整将全部判定有效（N）」；信号 `unit_requested(ValidityUnit)` / `judge_requested(HeroGroup)` / `prejudge_requested()` / `judge_all_requested()`，确认与写盘留给对话框 |
| `validity_evidence_view.py` | `ValidityEvidenceView(QScrollArea)`（66 行，2026-12-20）：调整证据视图（`label` + `set_html`），`EVIDENCE_MAX_HEIGHT=280`，高度贴合内容且改上限后立即让父布局重算（原 `validity_detail_pane._fit_evidence_height` 的做法，两个详情页共用） |
| `corpus_meta_viewer.py` | `show_corpus_meta(root, row, key, parent)` / `show_index_meta(root, row, parent)`（索引「未完成」时头部带警示行）/ `show_timeline_help(parent)`（正文 `TIMELINE_HELP`）——自 `rag_maintenance_panel` 平移的只读查看器入口（130 行，2026-12-19） |
| `rule_doc_ops_log.py` | `ensure_ops_handler(root)` / `log_operation(command, code, conclusion)`——`logs/rule_doc_ops.log` 执行轨迹，自 `rule_doc_panel` 平移（43 行，2026-12-19） |
| `script_result_bar.py` | `ScriptResultBar(NoticeBanner)`（49 行，2026-12-22 增 `action_key` 只读属性——宿主据此分辨结果条是哪一类）：页签内脚本结果条——`show_result(result)`（`None` 隐藏），至多一个「下一步」按钮经 `action_requested = Signal(str)` 上报意图键 |
| `card_points_panel.py` | `CardPointsPanel(repository, root)`，信号 `data_changed`；牌行 + `judge_rules` 判定规则增删改；「从 xlsx 导入」经 `ScriptRunner` 异步执行 |
| `equip_attrs_panel.py` | `EquipAttrsPanel(repository)`，信号 `data_changed`；列 `("名称","细分类型","攻击范围","距离修正","备注")`，名称/备注只读 |

> 另外两个维护对象面板位于 `src/ui/maintenance/`：`hero_classification_panel.py`（`HeroClassificationPanel`，含 `focus_unclassified()`）、`special_cards_panel.py`（`SpecialCardsPanel`，含 `focus_item(category, name)`）。

**启动失败统一处理（2f4a529）**：`ScriptRunner.run()` 返回 `False` 表示本次未启动（已有任务在跑或启动失败），此时**不会**发 `finished`——调用方须据此自行复位忙碌状态，否则面板按钮永久禁用。三个维护面板（`rule_doc_panel.py` / `rag_maintenance_panel.py` / `card_points_panel.py`）均按此模式处理：检查 `run()` 返回值，`False` 时复位 `_set_busy(False)` 或按钮状态，并输出"启动失败"日志。`rule_doc_panel.py` 额外引入 `FAILED_TO_START_EXIT_CODE`（`-1`），经 `_on_finished(FAILED_TO_START_EXIT_CODE, ...)` 走统一失败收尾链路。2026-12-22 起执行器把失败原因（`errorString()` 与程序路径）也经 `output` 信号送出：工作台日志里命令行之后紧跟原因，结论行「请查看日志」说的就是这份日志（此前原因只写进文件日志，界面日志只有命令行和一句「任务启动失败」）；「同步启动失败不发 finished」的契约不变。

### 4.5 CLI 脚本参数表

除 `maintain_rag.py` 外的脚本均以 `python -m src.scripts.<模块名>` 运行。10 个语料生成脚本（全部 `build_*`）与 `rag_audit.py` 无参数，直接运行即执行。`install_crash_logger()` 已挂在全部 build 脚本与元规则脚本入口（模块级直跑脚本装在模块层，带 `main()` 的脚本装在 `main` 首行——被测试作为库导入时不污染 `sys.excepthook`）。

| 脚本 | 作用 | 参数 | 影响的层 |
|------|------|------|---------|
| `maintain_rag.py` | 语料维护调度主脚本，按依赖顺序重跑 build 脚本 | `--force` 强制重跑全部；`--check` 只检测不执行；`--only 关键词` 只跑名称含关键词的任务；`--keep-going` 单个失败后继续；`--build-index` 语料更新后重建向量索引；`--strict-audit` 审计未覆盖项视为失败。**结束信号**（2026-12-19）：0 全部成功 / 1 有任务失败（含 `--strict-audit` 中止）/ 2 语料成功但向量索引重建失败——此前任何情况都返回 0，调用方（合入脚本、`ops.weekly`）无从得知语料没建成 | DWD（+ 向量索引） |
| `src.rag.indexer` | 构建向量索引 | `--no-rebuild` 增量同步（默认全量重建）；首次写入前建标记 `data/rag_index/chroma.building`（`index_build_marker.mark_building`），写后块数校验通过才清除（`clear_building`）——中断残留的标记使索引判为「未完成」、检索拒绝服务，直到下次成功重建（2026-12-19） | 向量索引 |
| `src.rag.retriever` | 检索测试（不调用 LLM） | `--query`（必填）/ `--hero` 可重复 / `--top-k` / `--explain` 打印每条候选去向（五种丢弃原因）与保留/丢弃计数 | 只读 |
| `import_hero_adjustments.py` | 初始化导入武将变更时间轴：A 类全量快照归一化入库 + 回填快照截止日之后的公告事件 | `--input`（默认 `.tmp_test/mjs_adjustments.json`） | ODS（时间轴） |
| `audit_rule_doc.py` | 元规则 T0 文档机器校验 | `--strict` 有 ERROR/WARN 退出码 1；`--update-snapshot` 校验后刷新基线快照；`--doc`；`--snapshot` | ODS（只读，快照为审计基准） |
| `sync_rule_stats.py` | 元规则数据段同步（六个数据段） | `--only 0.1` 等只处理指定段；`--apply` 应用差异（默认仅报告）；`--apply-candidates` 同时应用候选段；`--apply-json` 应用确认清单（退出码 0=成功/1=预检失败/2=前置失败/3=已写入但收尾未完成）；`--doc`；`--json` 差异报告输出路径 | ODS（可写） |
| `propose_rule_changes.py` | 变更提案起草器 | `--changes-json` 变更清单 JSON；`--no-llm` 不调用 LLM 生成占位提案；`--out-dir`；`--doc`。退出码 0 / 1 无分诊基线 / 3 判定通道不可用（不写提案、不推进基线） | ODS（只读）+ 提案档案 |
| `prejudge_validity.py` | 语料有效性 AI 预判（2026-12-20）：按被调整武将逐名调用大模型，结论写本地缓存 `data/validity_prejudge_cache.json`（不入库）；不写语料、不改判定 | `--kind guide\|combo\|all`（默认 all = 两种语料类型各自归并）。退出码 0 完成 / 2 没有待判定的武将 / 3 大模型通道不可用（未配置档案，或开头连续调用失败；已完成的预判保留） | 本地缓存（`data/`，不入 git） |
| `apply_rule_proposal.py` | 提案合入器 | `--proposal`（必填）；`--doc`；`--skip-maintain`；`--skip-audit`。**退出码**（2026-12-19 补全）：0 已合入 / 1 未写入（条目有误或已回滚）/ 2 前置校验未过 / 3 回滚写入失败 / 4 文档已合入但元规则语料重建失败（变更记录与 `.merged` 标记先于语料重建落盘，故 4 不重复合入）/ 5 文档已合入但变更记录或 `.merged` 标记写失败（收尾未完成，本批次不可再合入；2026-12-22 补，此前崩溃的退出码 1 会被界面报成「已回滚」）。重复合入防护（2026-12-23）：条目落文档后原位记 `merged_at`，之后的合入跳过它；追加前查重（FAQ 按裁定列、表格行按整行、小节按标题行），内容早已在文档里的条目记为「已在文档中」并同样补标记，全部如此时母本不动、退出 0「无需写入」 | ODS（可写）+ DWD |
| `eval_rule_faqs.py` | FAQ 裁定回归评估 | `--generate` 生成/重建评估集后退出；`--dataset`（默认 `data/rag_evals/rule_faq_eval.json`）；`--top-k`；`--limit`；`--no-record` 不追加评估历史 | 只读（评测非检索）；每次运行默认追加 `logs/rag/eval_history.jsonl` |
| `eval_guide_quality.py` | 攻略/相性生成质量评估 | `--pick-sample` 采样 20 武将 + 10 对；`--stats`；`--guides`；`--synergies`（可多个）；`--attempts`；`--no-record` | 只读；同上追加评估历史 |
| `export_embedding_onnx.py` | ONNX 编码器导出链（dev，依赖 torch/onnx）：fp32 导出（opset 18 + 动态轴）→ 权重内联 → 侧车 sha256.json；`--int8` 追加动态量化（产物不入包）；`--check` 只校验三件套就位；幂等（产物哈希与侧车一致即跳过） | `--int8` / `--check` | `data/rag_models/onnx`（不入 git） |
| `diff_source_data.py` | 数据源变更清单生成 | `--old`（默认 `data/backups`）；`--data` 逗号分隔；`--out` 输出 markdown 路径 | 只读 |
| `run_synergy_drift.py` | 10 对 × 3 次相性漂移采样 | `--out-prefix`；`--rounds`（默认 3）；`--pairs`；`--heroes` | 只读（产物可删） |
| `build_*.py`（10 个） | 语料生成（各 build 脚本产出前调用 `rag_curated.merge_curated()` 保留精化成果，仅卡牌/武将两个） | 无参数 | DWD |

> `src/scripts/` 下另有六个跨模块脚本，参数与职责归其所属模块文档：`import_combos.py`（巅峰赛配队，见 `module_peak_combos.md`）、`build_character_feature_cache.py`（武将特征缓存，见 `module_capture_ocr.md`）、`capture_ui_baselines.py`（UI 基线截图，见 `module_ui.md`）、`migrate_excel_to_json.py`（xlsx 应急导入，见 `module_data.md`）、`ocr_baseline.py`（OCR 回归基线工具，见 `module_capture_ocr.md`，cd35c98 新增）、`calibrate_idle_threshold.py`（闲置阈值校准工具，见 `module_config.md`，bca4092 新增）；`rag_script_io.py`（公共基建）、`rag_curated.py`（curated 合并）与 `rule_doc_snapshot.py`（快照读写公共层）无 CLI 入口。

---

## 五、关键代码片段

### 5.1 混合检索的 RRF 融合（`src/rag/retriever.py`）

```python
def search(self, query, heroes=None, top_k=None, trace=None):
    """混合检索：向量 + 关键词经 RRF 排名融合，再按类型配额取 top_k。
    heroes: 指定武将名列表（元数据硬过滤，保证召回）。
    trace: 传入列表时逐候选记录去向（默认 None 零开销，返回结构不变）。"""
    top_k = top_k or config.TOP_K
    where = build_search_where(heroes)
    vec = [v for v in self._vector_search(query, where=where, n=max(top_k * 2, 30))
           if v['score'] >= config.MIN_VECTOR_SCORE]
    kw = self._keyword_hits(query)

    # RRF：向量与关键词各自按分数降序排名，融合分 = 1/(RRF_K + rank)
    merged = {}
    for r, item in enumerate(sorted(vec, key=lambda x: x['score'], reverse=True), start=1):
        merged[item['block_id']] = dict(item, rrf=1.0 / (config.RRF_K + r), source='vector')
    for r, (bid, bonus) in enumerate(sorted(kw.items(), key=lambda x: x[1], reverse=True), start=1):
        item = merged.get(bid)
        if item is None:
            item = {'block_id': bid, 'text': self._text_of(bid),
                    'metadata': self._meta_of(bid), 'score': bonus, 'source': 'keyword'}
            merged[bid] = item
        item['rrf'] = item.get('rrf', 0.0) + 1.0 / (config.RRF_K + r)
        if item['source'] == 'vector':
            item['source'] = 'vector+kw'

    # 关键词兜底走内存索引，绕过了向量侧 where 过滤；融合后统一补齐
    # heroes 硬过滤（与 build_search_where 的 $in 语义一致）与 is_current 剔除
    hero_filter = set(heroes) if heroes else None
    merged = {bid: item for bid, item in merged.items()
              if item.get('metadata', {}).get('is_current', 'true') != 'false'
              and (hero_filter is None
                   or item.get('metadata', {}).get('hero') in hero_filter)}
    ...
    ranked = sorted(merged.values(), key=lambda x: x['rrf'], reverse=True)
    return self._apply_kind_quota(ranked, top_k)
```

**解读**：三个容易漏掉的细节——① 向量侧 `n=max(top_k*2, 30)` 取两倍召回量，给关键词融合留出余量，否则阈值过滤后块数不足；② 融合后必须**重新补齐**硬过滤，因为 `_keyword_hits()` 走的是内存块索引而非 Chroma `where`，向量侧的过滤对它无效，否则会出现"指定武将 A 却召回武将 B 的块"；③ 两个通道量纲不同（相似度 0~1 vs 加分 0.15 整数倍），用名次倒数而非原始分求和才能避免单侧主导。`trace` 参数（2081b5b）把每个候选最终"保留还是丢弃、为何丢弃"记录下来（`below_threshold` / `not_current` / `hero_filter` / `max_keyword_only` / `kind_quota` 五种），默认 None 时行为与无 trace 版逐块一致——这是检索诊断抽屉（3.9）的数据来源。

### 5.2 编码器缺件熔断（`src/rag/embedder.py`）

```python
def _verify_files(self) -> None:
    """构造即校验：三件套齐全且哈希与侧车一致才允许加载，阻止带病运行。"""
    sidecar = self._model_dir / "sha256.json"
    if not sidecar.is_file():
        raise RuntimeError(f"缺少 {sidecar}（先运行 {FIX_HINT}）")
    manifest = json.loads(sidecar.read_text(encoding="utf-8"))
    for name in ("model.onnx", "tokenizer.json"):
        path = self._model_dir / name
        if name not in manifest or not path.is_file():
            raise RuntimeError(f"ONNX 三件套缺 {name}（先运行 {FIX_HINT}）")
        digest = _sha256_of(path)
        if digest != manifest[name]["sha256"]:
            raise RuntimeError(f"{name} 哈希与 sha256.json 不符（先运行 {FIX_HINT}）")
    self._expected_input_names = tuple(manifest.get("input_names", ()))
```

**解读**：`sha256.json` 侧车是"语料-索引-编码器同源"保障的核心——它记录三件套各自哈希、输入名清单与源权重指纹，由 `export_embedding_onnx.py` 导出时写入。`OnnxEmbedder.__init__` 即调 `_verify_files()`，模型文件被替换/损坏/缺件都在**构造期**熔断，而不是等检索时才产出不可复现的向量；`input_names` 从侧车读取，规避不同导出批次的 `token_type_ids` 有无差异在运行期报错。发版门禁（release.py）与 doctor「RAG索引」检查组复用同一校验语义。

### 5.3 精化写回入口（`src/business/rag/refinement_session.py`）

```python
def collect_update(self, block_id: str, texts: dict[str, str]) -> RefinementUpdate | None:
    """把字段文本收集为 RefinementUpdate；与磁盘基线一致（无改动）返回 None。

    method 判定沿用现状：与本次 LLM 建议完全一致 → llm，否则 manual。
    """
    block = self._find_block(block_id)
    fields = block.fields  # 来自 corpus_fields.fields_for(block.kind)
    saved = self._saved_baseline.get(block_id, {})
    llm = self._llm_baseline.get(block_id)
    values: dict[str, list[str]] = {}
    changed = False
    for field in fields:
        text = texts[field]
        values[field] = [line.strip() for line in text.splitlines() if line.strip()]
        if text != saved.get(field, ""):
            changed = True
    if not changed:
        return None
    if llm is not None:
        modified = any(texts[f] != llm.get(f, "") for f in fields)
        method = "manual" if modified else "llm"
    else:
        method = "manual"
    return RefinementUpdate(
        timing=values.get("timing", []),
        trigger_condition=values.get("trigger_condition", []),
        target=values.get("target", []),
        special_rules=values.get("special_rules", []),
        method=method,
    )
```

**解读**：这里用**双基线**解决两个不同的判定问题。磁盘基线回答"用户到底改没改"——完全一致就返回 `None`，让 UI 跳过保存，避免把已有内容反复写盘；LLM 基线回答"这份内容是机器给的还是人改的"——与 LLM 建议逐字段完全一致才标 `method="llm"`，否则 `"manual"`，反映人工干预程度。这一区分直接影响块在界面上的标签与后续审计口径。

配套的批量写回 `apply_updates()`：

```python
def apply_updates(
    self, updates_by_file: dict[str, dict[str, RefinementUpdate]],
) -> tuple[int, dict[str, str]]:
    """按语料文件分组批量写回并同步内存。

    Returns:
        (成功保存块数, {文件名: 错误信息})——出错的文件不迁移其任何块。
    """
    saved = 0
    errors: dict[str, str] = {}
    for fname, updates in updates_by_file.items():
        try:
            apply_curated(self._corpus_dir, updates, fname)
        except (OSError, ValueError) as error:
            logger.error("保存精化失败 %s: %s", fname, error)
            errors[fname] = str(error)
            continue  # 出错文件不迁移任何块
        for block_id, update in updates.items():
            block = next(b for b in (*self._pending, *self._curated, *self._normal)
                         if b.block_id == block_id)
            self.sync_saved(block, update)
            saved += 1
    return saved, errors
```

**解读**：`continue` 而非 `break` 是关键——单文件失败不阻断其他文件，但也不迁移该文件的任何块，保证内存与磁盘状态一致（不会出现"界面显示已精化、磁盘其实没写"的假成功）。

### 5.4 语料任务注册机制（`src/business/rag/task_defs.py`）

```python
TASKS: list[dict] = [
    {
        "name": "武将语料",
        "script": "build_rag_corpus.py",
        "sources": ["data/heroes.json", "data/cards.json", "data/mjs_adjustments.json"],
        "outputs": ["武将RAG语料.json"],
        "expected": "snapshot",
    },
    ...
    {
        "name": "组合语料",
        "script": "build_combo_corpus.py",
        "sources": [
            "data/raw_guides/jinxia/combos/bilibili_videos_weijiang.csv",
            "data/raw_guides/jinxia/combos/强力组合.md",
            "data/raw_guides/jinxia/combos/巴清搭配.md",
            "data/raw_guides/jinxia/combos/平阳公主强势组合盘点.md",
            "data/raw_guides/jinxia/combos/孟尝君 + 黄月英.md",
            "data/heroes.json",
        ],
        "outputs": ["组合RAG语料.json"],
        "expected": None,
    },
]
```

**解读**：这是新增或修改语料任务的**唯一入口**。同一个 `TASKS` 被三个消费方读取：`rag_maintenance_panel.py` 的 `TASK_DEFS`（`[(task["name"], task["sources"], task["outputs"]) for task in _RAG_TASKS]`）用于左栏状态点与"待重建"判定；`maintain_rag.py` 用于增量调度、依赖顺序与块数校验；`verify_outputs()` 按 `expected` 三种语义校验产出。新增任务只需在此追加一条 dict，无需改 UI 或调度代码。

> **注意**：`sources` 不只是输入依赖，也参与 `task_changed()` 的变更检测。`装备属性语料` 任务的 sources 里登记了 `data/rag_corpus/卡牌RAG语料.json`，因为 `build_equip_attr.py` 会回写该文件——若不登记，装备属性变更后卡牌语料会被误判为"最新"。

---

## 六、模块间关系

| 方向 | 模块 | 说明 |
|------|------|------|
| 依赖 | `src.data.json_repository` | `atomic_write_json()`：语料 JSON、curated 写回、提案/确认清单全部经此原子写盘；`snapshot_to_backups()`：语料写前快照到同目录 `backups/`（语料出 git 后的唯一本地回滚点，快照失败宁让本次保存失败也不无备份覆写） |
| 依赖 | `src.data.card_points_repository` | `EXPECTED_TOTAL_CARDS=162` / `VALID_SUITS`（♥♣♠♦太极）/ `VALID_POINTS`（1~8）——卡牌点数校验常量单一事实源 |
| 依赖 | `src.data.equip_attrs_repository` | `EXPECTED_EQUIP_COUNT=26` / `VALID_SUBTYPES`（武器/防具/坐骑）/ `VALID_DISTANCE_MODS` |
| 依赖 | `src.data.hero_classification_repository` | 武将分类数据源仓储（UI 面板持有，审计读 JSON） |
| 依赖 | `src.data.special_cards_repository` | 专属牌数据源仓储 |
| 依赖 | `src.data.combo_manager` | `ComboService` 的手工配队写路径（归 `module_peak_combos.md`） |
| 依赖 | `src.data.hero_timeline` | `CORPUS_BASE_DATE` / `VALID_CHANGE_TYPES` / `load_timeline` / `save_timeline` / `append_announcement_events` / `normalize_change_type` / `parse_skill_entry` / `hero_last_change` / `changes_after` / `stamp_hero_block` / `stamp_guide_block` / `DEFAULT_TIMELINE_FILE`——语料版本戳与时间轴读写。**2026-09 变更**：删除 TRIGGER_OVERRIDES 映射表、TRIGGER_OVERRIDES_AUTHORED、stale_overrides()、skill_last_change()、hero_first_seen()；模块回归纯时间轴读写与版本戳职责 |
| 依赖 | `src.scraper.official_source.announcement` | `build_timeline_events()`：公告正文 → 时间轴事件（`import_hero_adjustments.py` 回填与公告捕获增量共用；归 `module_scraper.md`） |
| 依赖 | `src.scraper.ai.api_generator` | `AIBatchGenerator.complete()`：精化建议与武将分类建议的 LLM 调用 |
| 依赖 | `src.scraper.ai.json_extract` | `extract_json()` 解析 LLM 输出 |
| 依赖 | `src.config.env` | `PROJECT_ROOT` / `parse_env_file()` / `resolve_api_config()` / `PROVIDER_PRESETS` |
| 依赖 | `src.ui.shared.widgets` | `ScriptRunner`（QProcess 异步执行脚本）/ `PageActionBar` / `StatusBadge` / `DialogFooter` |
| 依赖 | `src.ui.maintenance.hero_classification_panel` / `special_cards_panel` | 两个维护对象面板（2026-11 自 library 迁入 maintenance） |
| 依赖 | `chromadb` / `onnxruntime` + `tokenizers`（onnx 默认档）/ `sentence-transformers`（st 回滚档）/ `tqdm` | 向量库客户端、本地编码器栈、进度条；运行期默认不 import torch 栈 |
| 被调用方 | `src.scraper.ai.rag_prompt` | 经 `Retriever.search()` / `hero_blocks()` 取召回块并拼装提示词（提示词拼装归 `module_ai_batch.md`） |
| 被调用方 | `src.ui.app.main_window` | 主导航第 4 页挂载 `RagMaintenancePanel` |
| 被调用方 | `src.business.rag.refinement_service` ← `audit_service` | `list_pending()` 供 `audit_summary()` 计算待精化块数 |

**交叉引用（不归本模块，仅在此声明边界）**：

- `src/data/` 的 `hero_classification_repository.py` / `equip_attrs_repository.py` / `special_cards_repository.py` / `card_points_repository.py` / `recommendation_index_repository.py` / `json_repository.py` → 归 `module_data.md`
- `src/scraper/ai/rag_prompt.py` / `prompt_utils.py` → 归 `module_ai_batch.md`
- `src/business/maintenance/combo_import_service.py` → 归 `module_peak_combos.md`；`data_management_service.py` → 归 `module_business.md`
- `src/scripts/` 的 `import_combos.py`（peak_combos）、`migrate_excel_to_json.py`（data）、`build_character_feature_cache.py`（capture_ocr）、`capture_ui_baselines.py`（ui）

---

## 七、待确认信息清单

1. **【已核定 2026-10-05】武将语料块数口径**：磁盘 `data/rag_corpus/武将RAG语料.json` 实测 **647** 块（2026-09-30 新增谢灵运、陶渊明后重建，74234a8），与 `heroes.json`（186 武将）匹配。`task_defs.py` 的 `expected` 已改 `"snapshot"`（af8cd06），快照基线 647（加将自动适应，丢块仍按"低于快照基线"拦截）；**不再需要随加将手动同步 `expected`**，本条由"待确认"转为"已解决"。
2. **【已解决 2026-10-05】语料快照基线存储**：`corpus_counts` 段（`武将RAG语料.json: 647` / `特殊机制语料.json: 85`）写入 `.rule_doc_snapshot.json`，`rule_doc_snapshot.snapshot_counts()` 合并 `counts`（元规则三件）与 `corpus_counts` 两段返回；`audit_rule_doc` 重建快照时保留 `corpus_counts` 段，避免元规则刷新抹掉语料基线。
3. **【已解决 2026-10-06】模块间文档的过期数字**：`module_data.md` 的"组合 RAG 语料块数"已更新为实测 **509** 块（`expected=None` 动态值）；`module_ui.md` 第七节与 `equip_attrs_panel.py` docstring 记"26 件装备"，与仓储常量 `EXPECTED_EQUIP_COUNT=26` 一致，但语料块数为 **27**——差额 1 块是 `build_equip_attr.py` 额外追加的 `equipattr_规则_距离计算` 规则块（已在 3.1 核实）。
4. **【假设】`rag_curated.py` 字段集与新版精化模型不一致**：`rag_curated.INDEX_FIELDS` 含 5 个字段 `("timing", "trigger_condition", "keywords", "related", "target")`，而新版 `corpus_fields.py` 将精化字段改为 `CARD_FIELDS=("timing","trigger_condition")` 与 `HERO_FIELDS=("timing","trigger_condition","target","special_rules")`（`keywords/related` 已退出精化模型，`special_rules` 新增）。重建时 `merge_curated()` 仍会把旧 `curated` 中的 `keywords/related` 覆盖回块顶层。`rag_curated.py` 的字段集是否应同步收敛至新版字段集，待确认。
5. **【假设】`build_cardpts.py` 块数与牌行数关系**：`card_points.json` 有 72 行牌面明细（`count` 合计 162），脚本按**牌名去重聚合**产出 49 块（与 `expected=49` 一致）。聚合规则已核实，但 72 行的 `suit`/`point` 组合维度在聚合中是否仍有信息丢失，属设计取舍，未进一步核对。
6. **【已解决 2026-10-03】`data/rag_corpus/` 的版本库口径**：磁盘 12 个 `.json` + 同名 `.md` + 1 个仅 MD 的 `核心规则摘要.md` 不变；`indexer.CORPUS_FILES` 只登记 12 个 JSON；`核心规则摘要.md` 不入向量检索。**2026-10-03 起语料全部出库**（7bdf075）：`data/rag_corpus/` 整目录退回 `.gitignore`，改经私有数据仓同步（`pull_data`），不再有部分入库状态。
7. **【已核定】时间轴数据源归属**：`data/mjs_adjustments.json` 由 `import_hero_adjustments.py`（本模块脚本）导入，源是官方更新公告侧的 A 类全量快照与公告正文，故归 ODS（贴源层，官方权威原文），但**不属"裁定权威 6 个 JSON"之列**——那 6 个 JSON 才是武将/卡牌/规则事实的裁定依据，时间轴只提供"何时变过"的版本线索。它被登记为"武将语料"与"武将攻略语料"两个任务的 source，`build_guide_corpus.py` 调用 `load_timeline()` / `stamp_guide_block()`。写入口径有两条：`import_hero_adjustments.py` 一次性初始化 + 公告捕获增量（`append_announcement_events` 按 `ref` / `(date, hero)` 幂等去重），均经 `save_timeline()` 校验后原子写，不属人工可编辑面板。
8. **【已核定】审计正反校验当前为空**：`hero_classification.json` 的 `hero_categories` 实测 186 键，`heroes.json` 实测 186 武将，`collect_unclassified()` 与 `collect_orphan_category_keys()` 双向结果均为空列表（此前 178 键 / 172 武将时存在"贾诩(限定)""赵姬妾→刘弗陵"类脏键，已清理）。`audit_summary()` 输出未实际运行，其余条目（专属牌/卡牌点数/装备属性/时间轴）以实际运行结果为准，本文不给出具体数量。
9. **【部分核定】评测集规模与集合条目数**：`data/rag_evals/rule_faq_eval.json` 实测 `{"version", "k": 5, "items": 82 题}`，与 `FAQ裁定块.json` 的 82 块**同源**——`eval_rule_faqs.py --generate` 由 FAQ 语料逐条生成（问句＝裁定文本 + ？），并非数值巧合。12 个语料 JSON 磁盘实测合计 **2128** 块（82+38+49+49+49+50+647+186+357+85+509+27），ChromaDB 集合 `mjs_rag_v1` 的实际条目数未打开核对，二者理论上应相等（`indexer.build_index()` 对块 ID 重复直接抛异常，故一致是硬约束）。

---

## 八、本轮文档校准（2026-10-06）

自基线 `885ea96`（2026-10-02 校准）以来的变更：

**语料块数校验切快照基线**（af8cd06，根治口径过期）
- `task_defs.py` 的 `expected` 三态语义：`int` 精确匹配 / `"snapshot"` 快照基线只增不删 / `None` 动态只报不校验；"武将语料"与"特殊机制语料"由 627/83 改 `"snapshot"`
- `maintain_rag.verify_outputs()` snapshot 分支：基线未建立不拦 / `n>=基线` 通过 / `n<基线` 判"低于快照基线疑似丢块"；`_record_corpus_baseline()` 把实际块数写入快照 `corpus_counts` 通用段（失败不部分写）
- `rule_doc_snapshot.snapshot_counts()` 合并 `counts`（元规则三件）与 `corpus_counts` 两段；`audit_rule_doc` 重建快照时保留 `corpus_counts`
- 台账 reason 携带详情（"块数校验未通过: 实际647/期望627"），可区分数据问题与口径过期
- **maintain_rag 主循环误报修复**（80cc75b）：`else`（块数校验失败）块缩进归位——修复前全部任务成功时最后一个任务被误记块数校验未通过（台账恒失败、指纹不记录致重复重跑、索引联动永不触发），真实失败反而漏记

**索引与脚本健壮性**
- `indexer.build_index()` 写后条数一致性校验（b3327f1）+ 构建失败 `exc_info=True` + `rag_index` 任务台账（`task_ledger`）
- `maintain_rag.py` / `audit_rule_doc.py` / `ocr_baseline.py` 补装 `install_crash_logger`（b3327f1）——此前只调 `get_script_logger`，handler 永不装载且 propagate=False
- `maintain_rag` 逐任务台账 `maintain_rag:<任务名>` + 总控 `maintain_rag`

**数据出库口径**
- `data/rag_corpus/` 自 2026-10-03 起不入版本库（7bdf075），整目录退回 `.gitignore`，改经私有数据仓同步（`pull_data`）；`data/raw_guides/`、维护数据四件同理

**数字口径**
- 测试规模：129 文件 / 1481 个 `test_*` 函数（原 112 / 1350）
- 谢灵运/陶渊明 6 个技能语料块人工精修（cf9c927：`curated` 子对象 `method: "manual"` + `special_rules` 数组）

---

## 九、本轮文档校准（2026-10-11）

自基线 `0ffed36`（2026-10-06 校准）以来的变更（主体为 `2081b5b` RAG 编码器 ONNX 化）：

**编码器抽象层与 ONNX 切换**
- 新增 `src/rag/embedder.py`：`OnnxEmbedder`（onnxruntime CPU + tokenizers 直读 tokenizer.json，CLS 池化 + L2 归一化，构造即校验三件套哈希、缺件熔断带修复指引）+ `STEmbedder` 回滚档 + `get_embedder()` 单例派发（`RAG_EMBEDDING_BACKEND`，默认 `onnx`）；retriever / indexer 模型加载统一走 `get_embedder()`，运行期不 import torch 栈
- `src/scripts/export_embedding_onnx.py` 导出链：opset 18 + 动态 batch/seq 轴、两条不等长校准样本、`do_lower_case` 按 `sentence_bert_config.json` 对齐 + `strip_accents=False`、权重内联回单文件、`--int8` 量化（S7 裁决 fp32 打包，int8 不入包）、幂等跳过、`--check`
- 对齐门禁 `tests/test_rag_onnx_parity.py`：fp32 逐条余弦对 ST ≥0.999 / top-30 重合 ≥29/30（"先测量后固化"定档，CI 无 torch 自动跳过）；int8 信息性下限

**检索与索引**
- `Retriever.search` 新增 `trace` 插桩（五个丢弃点，默认 None 零开销）与 `--explain` CLI（3.3/5.1）
- `build_index(rebuild=True)` 改整目录 `rmtree` + 新建（孤立段根除，80.9→14.8MB），删除失败 `RuntimeError` 中止
- 检索诊断：`retrieval_diagnostic.py`（diagnose 纯 dict + DiagnosticWorker + LIVE_WORKERS 兜底）+ `retrieval_diagnostic_dialog.py`（11 列去向表：含对照与正文；武将过滤框；DROP_LABELS 中文映射、填充前禁排序防串行）+ 维护页「检索诊断」按钮（3.9）
- `config.py` 新增 `EMBEDDING_BACKEND` / `ONNX_MODEL_DIR` / `RAG_EMBED_THREADS`（4.1）

**评估与体检**
- `rag_eval_history.py` 新增：`eval_rule_faqs` / `eval_guide_quality` 默认追加 `logs/rag/eval_history.jsonl`（backend / 模型指纹 / corpus_blocks / index_mb），`--no-record` 逃生，退出码契约不变
- `doctor` 新增「RAG索引」检查组（12 组之一）：索引体积 ≤25MB、集合段目录唯一性、ONNX 三件套哈希（st 档 SKIP），只读不打开 chroma

**打包与发版**
- mjs_agent.spec：chromadb / rag_index / rag_models/onnx 收集移出 `if FULL`（精简版自带完整 RAG），移除 tokenizers 排除，新增排除 scipy/sklearn/pandas/matplotlib/hf_xet，顶部 ONNX 三件套前置断言；FULL 块只剩 playwright；两包实测 658.9/764.1MB（发版断言 670/800MB）
- release.py 四连门禁：ONNX 就位（缺则自动导出）/ 强制 onnx 后端同源重建索引 + 块数断言 / 包内产物校验（发现 int8 即 die）/ 包内 eval 检索门禁；manifest 新增 `encoder_backend / onnx_model_sha256 / index_blocks / unpacked_mb / eval_gate`
- environment.yml 显式声明 `tokenizers==0.22.2` / `torch==2.12.0` / `onnx==1.23.2` / `onnxscript==0.7.2`

**文档结构勘误**
- 2.5 归属图：`corpus_fields.py` 实际位于 `src/data/`（2026-10-01 校准已迁移，本图漏改），本次修正并在 4.2 标注；`src/business/rag/` 补 `retrieval_diagnostic.py` 后为 8 文件
- 代码规模：145 文件 / 1626 个 `test_*` 函数（原 129 / 1481）

---

## 十、本轮文档校准（2026-10-23）

自基线 `2081b5b`（2026-10-11 校准）以来的变更（主体为 `2f4a529` RAG 域审查修复批）：

**审计容错加固**（`audit_service.py` +90）
- `audit_summary()` 整体包裹 `try/except`：收集函数对畸形数据的未预见缺陷降级为单条 `audit_self_failed` 提示，委托私有 `_audit_summary()` 执行实际校验（3.8）
- `_maybe_int(value)` 容错 `int()` 解析失败返回 `None`（4.2）
- `collect_card_points()` 新增 `bad_row` kind（记录非对象或计数非数值，跳过并提示）
- `collect_equip_attrs()` 新增 `bad_row` kind（记录非对象，跳过并提示）
- `collect_unclassified()` 过滤无名条目（`None`）防 `sorted` 因 `None` 与 `str` 比较抛 `TypeError`
- `collect_unknown_heroes()` / `collect_missing_settlements()` 增加 `isinstance` 守卫
- `heroes.json` / `special_cards.json` 根结构异常（非数组）抛 `ValueError` 走 `*_unreadable` 分支

**建议线程并发收口**（`suggest_controller.py` +81）
- `SuggestWorker.__init__` 即入 `LIVE_WORKERS`（防 `start()` 与 `run()` 窗口期 GC 析构 running QThread，Qt6 qFatal）；`finished` 经 `_retire()` 安全退场（`discard` + `deleteLater`）；`run()` 不再管理 `LIVE_WORKERS`（3.5）
- `cancel_and_shutdown()` 不立即 close generator（防 httpx 连接池被另一线程关闭破坏），`worker.wait(1000)` 确认退出后才释放；僵尸路径生成器释放挂到该 worker 自身 `finished` 延迟执行（闭包捕获本轮实例，不触碰此后新一轮的 `self._generator`）
- `_on_worker_finished()` 用 `self.sender() is not self._worker` 拦截迟到 `finished`（防取消后僵尸线程清空新一轮引用、关闭新生成器并误发 `finished`）
- `_release_generator()` 不再静默 `pass`，改 `logger.warning` 记录释放失败

**语料写前快照与用量补记**（`refinement_service.py` +103）
- `_CORPUS_LOCK = threading.RLock()`：语料读-改-写进程内互斥（Windows 下 `os.replace` 与并发读同文件会 `PermissionError`）；`scan_blocks()` / `apply_curated()` / `clear_curated()` 全程持锁（3.5）
- `apply_curated()` / `clear_curated()` 写前调 `snapshot_to_backups(path)` 快照到同目录 `backups/`（语料出 git 后的唯一本地回滚点，快照失败宁让本次保存失败也不无备份覆写）
- `_clean_item(text)`：LLM 建议单条清洗——空白折叠为单空格、剔除控制/零宽字符、限长 `MAX_ITEM_CHARS=100`；`_INVISIBLE_RE` 正则覆盖零宽/双向控制/控制字符范围（VUL-B1-001 防提示注入）；`_to_update()` 对每条 LLM 输出条目施加，人工编辑保存不经此路径
- `suggest_one()` 调用 `generator.complete()` 新增 `label=block.block_id`（供上游日志定位）

**导入前备份与源结构校验加固**（`3a8845f`）
- `data/json_repository.py` 的 `snapshot_to_backups()` 从 `data/manager.py` 下沉，`refinement_service` 新增调用（语料写前快照）

**UI 面板启动失败处理**（`2f4a529`）
- `rule_doc_panel.py` / `rag_maintenance_panel.py` / `card_points_panel.py` 检查 `ScriptRunner.run()` 返回值，`False` 时复位忙碌状态并输出"启动失败"日志（4.4）
- `rule_doc_panel.py` 引入 `FAILED_TO_START_EXIT_CODE` 经 `_on_finished()` 走统一失败收尾链路

**其他**
- `25606a8`：放宽 `rule_doc_panel.py` 行数预算至 935（配合测试）
- `9ccc2fc`：第二梯队审查修复批（含数据回滚/子进程工作目录）

## 本轮文档校准（2026-11-06）

自基线 `ed8b4ac`（2026-10-25）以来共 13 个提交（至 `65dff21`），本模块受影响项：

- **元规则面板四页签拆分出仓**（`977a9dc`）：`ui/maintenance/rule_doc_panel.py`（原 879 行）拆出 `ui/maintenance/rule_doc/`（`audit_tab.py` / `diff_tab.py` / `pending_tab.py` / `proposal_tab.py` 四子页签），面板本体瘦身；`rule_doc_service`（纯函数）+ `audit_service` 业务侧无签名变更，UI 装配链路引用同步。
- **scripts 共用模块更名**（`65dff21`，第 18 批命名债）：`scripts/rag_common.py` → `scripts/rag_script_io.py`、`scripts/snapshot_common.py` → `scripts/rule_doc_snapshot.py`——语料构建与元规则维护脚本的 IO/快照共用模块按命名规范收口（`rag_common` 专指 RAG 语料 IO、`rule_doc_snapshot` 专指元规则快照），import 路径与 monkeypatch/spec 字符串路径同步更名。
- **武将分类与专属牌面板自 `library` 迁入 `maintenance`**（`977a9dc`）：`ui/library/classification/` → `ui/maintenance/classification/`、`special_cards_panel` / `hero_classification_panel` → `ui/maintenance/`——知识库维护工作台左栏维护对象导航引用同步。
- **`atomic_write.py` 新增**（`src/config/`）：全库原子写收敛基元，RAG 语料写前快照与索引重建落盘统一引用。
- **RAG 评估历史 / 检索诊断 / 索引精化三层架构**（`refinement_service` + `RefinementSession` + `SuggestController`）：本轮无函数签名变更，2026-10-11 基线口径延续。

本模块其余链路（语料构建 ODS/DWD/mart 分层 10 任务、向量索引、混合检索、编码器抽象层 `embedder.py`、检索 trace、武将变更时间轴驱动版本戳）函数签名本轮无变更。

## 本轮文档校准（2026-11-14）

自基线 `65dff21`（2026-11-06）以来共 11 个提交（至 `d1ff679`），本模块受影响项：

- **RAG 索引编码器指纹双端校验**（`3c19e7e`）：`embedder.encoder_fingerprint()` / `indexer.build_index()` 盖章与增量前校验 / `Retriever.collection` 建连校验——§三（编码器抽象层）与索引构建流程段已含此口径
- **元规则坏 JSON 消费侧降级**（`5849094`）：`ui/maintenance/rule_doc/diff_tab.py` 的 `apply_diff_result()` 对手改/半截写坏的差异报告解析失败（`OSError/ValueError`，覆盖 JSONDecodeError 与 UnicodeDecodeError）降级为空表而非页面崩溃；`proposal_tab.py` 提案解析异常放宽为 `ValueError`（错编码坏提案降级为空态/提示框）
- **`rule_doc_service._doc_lines()` 缓存键-内容同源**（`5849094`）：stat→read 竞态窗口读取后重取 stat，mtime 变化即重读再落键
- **AI 失败清单原子写**（`25bbd08`）：`logs/ai_last_failures.json` 经 `config/atomic_write.atomic_write_json` 原子替换——`--retry-failed` 读侧不再可能读到半截清单；`ai_batch --rebuild-rag-index` 链路无变化
- 其余链路（语料构建、注入、索引精化三层架构、元规则 audit/sync/propose/apply 工作流）无函数级变更；测试域两笔迁移（`38fee32` / `3dea9b3`）不触及本模块源码

## 本轮文档校准（2026-11-18）

自基线 `d1ff679`（2026-11-14）以来共 4 个提交（至 `a5fde97`），本模块受影响项（均属 `src/ui/maintenance/classification/` 与武将归类页签，RAG 语料构建链路无变更——`build_classification_corpus.py` 只读 `name` / `core_features`，`typical_heroes` 移除无下游影响）：

- **分类管理详情页实名化**（`5f5268c`）：`CategoryTab` 详情区撤下「典型武将」区块，改为「该分类下的武将」——`HeroClassificationRepository.heroes_in_category()` 反查内存态归类（与武将归类页签同源，未保存修改即时反映）；标题 badge 由「N 名典型武将」改「已归类 N 名」（计数为 0 整枚隐藏）；名单超 8 名默认收起（`_MEMBER_PREVIEW_COUNT = 8`），「展开全部（共 N 名）/收起」往返，切换选中分类自动收起
- **典型武将字段移除**（`a5fde97`）：`CategoryEditDialog` 撤下「典型武将」表单行；详情页移除「（典型）」后缀与「典型（未归类）」差集提示——实际归类名单已完整展示，该举例字段冗余且无消费方；`hero_classification.json` 数据已迁移清洗
- **武将归类变更跨页签联动**（`5f5268c`）：宿主 `_hero_tab.changed` 改接 `_on_hero_tab_changed()`（`_category_tab.refresh()` + `_mark_dirty()`），未保存的内存修改即时反映
- **勘正与快照刷新**：§二物理位置说明与维护面板小节两处"位于 `src/ui/library/`"历史残留勘正为 `src/ui/maintenance/`；`hero_categories` 数据快照 186 → 200 键（私有仓同步推进，非本轮代码变更）

## 本轮文档校准（2026-11-20）

自基线 `a5fde97`（2026-11-18）以来共 9 个提交（11-19 至 11-20，至 `1acaa76`），本模块受影响项（知识库维护台五笔 + 审计定位两笔 + 建议进度一笔 + 判定下沉一笔）：

**语料新鲜度判定下沉与欠账联动**（`1acaa76`，P0-2）
- 新增 `src/business/rag/corpus_freshness.py`（163 行）：`task_states` / `index_state`（含块数缓存）自 `rag_maintenance_panel.py` 平移下沉为业务层单一事实源，新增 `with_counts` 快速路径（跳过 JSON 解析毫秒级预检）、`stale_summary()` 欠账摘要（「缺源」不算欠账）与 `rag_generation_enabled()` 隔离包装——三个消费方（维护面板 / 数据新鲜度芯片菜单 / AI 生成前预检）同源共用（见 3.10 / 4.2）
- 维护面板语料判定逻辑下沉后行数预算 733 → 645；顶部 re-export 保持模块级名字兼容，生产调用零改动
- **向量索引三态判定**（`eab529d`）：左栏新增「向量索引」第 11 项（10 → 11），`index_state()` 以段目录文件 mtime 为构建时间（`chroma.sqlite3` 的 mtime 会被查询路径触碰，不可作判定信号）判最新/待同步/未构建；待同步时 ↻ 单项同步按钮经 `_on_rebuild_requested` 分派 `python -m src.rag.indexer` 全量重建；状态摘要落后时追加「索引待同步/未构建」警示
- **审计时效跳转定位到具体精化块**（`bd0ee62`）：`audit_service` 三类时效条目 `target` 补挂结构化命中清单；面板 `_jump_to_issue` 时效分支传定位目标，`IndexRefinementDialog` 新增 `focus_query` 定位入口（自动切「全部」范围 + 回写按钮高亮 + 立即过滤 + 无匹配空态）
- **过期复核逐站导航**（`c0ef7a8`，P1-1 ii）：精化弹窗总览条新增「过期复核 i/N [下一条 ▸]」环形导航组（无目标整组隐藏）；面板新增 `_refinement_focus_queries` 复数版导航站提取（技能名优先、去重保序），`focus_query` 升级为 `focus_queries` 列表
- **批量建议进度小窗**（`dc377e6`）：新增 `suggest_progress_dialog.py`（79 行）非模态小窗（进度/失败数/最新完成 + 取消善后），`SuggestController` 透出 `is_single` property 供单块按钮「建议中…」文字反馈；对话框 `_cancel_suggest` 取消后留在原窗、已返回建议保留
- **执行历史回看与只读查看器**（`6db5355`）：维护台执行日志内存快照（10 条丢最旧 / 10 万字符截断）+ 底部日志头部历史下拉 + 新增 `readonly_viewer_dialog.py`（96 行，查找到尾回绕）；只读语料左栏行点击升级为内容查看器（`.md` 伴文件全文 / json 前 50 块降级）；修复向量索引左栏行点击静默无反应（补 `_show_index_meta`）
- **审计横幅展开收起**（`eab529d`）：超过 3 条时由折叠文案改「展开全部（还有 N 条）」按钮，展开状态跨刷新保留（2026-12-19 起改为默认收成一行摘要、展开后逐条带动作且错误在前，见 3.12）
- 架构棘轮登记：`index_refinement_dialog.py` 806→842→899（方法 62→64→66）、`rag_maintenance_panel.py` 706→723→733→645（先升后随判定下沉下调）、`audit_service.py` 574、`maintenance_workspace.py` 历史下拉
- 代码规模：194 文件 / 2375 个 `test_*` 函数（新增 `test_corpus_freshness` / `test_readonly_viewer_dialog` / `test_suggest_progress_dialog` 等）

## 本轮文档校准（2026-11-21）

自基线 `1acaa76`（2026-11-20）以来共 4 个提交（至 `e7e59b0`），本模块受影响项：

- **维护台双运行器互斥**（`f27dfe3`，P1-3，见「保存→重建闭环」与 §4.4）：`rag_maintenance_panel` 与内嵌 `rule_doc_panel` 共享底部日志与执行历史快照（单一 `_active_run`），并发会让快照归属错乱——入口双向拦截：宿主注入 `RuleDocPanel(external_busy_check=lambda: self._runner.is_running())`，`_run_script()` 检查自身 + 外部；`_run_module()` 忙守卫扩为 `_runner.is_running() or _rule_doc.is_script_running()`；元规则脚本 `script_started/finished` → `_set_busy(True/False)` 联动锁页面执行入口（`set_scripts_enabled` 管外壳「刷新状态」按钮，子页签按钮由入口拦截兜底）。`RuleDocPanel` 新增 `is_script_running()` / `set_scripts_enabled()` 公共方法
- 架构棘轮：`rag_maintenance_panel.py` 645 → **652**（元规则脚本忙碌联动）、`rule_doc_panel.py` 337 → **356**（external_busy_check 入口拦截 + 两公共方法）；`src/rag/`、`src/scripts/`、`src/business/rag/` 本轮无代码变更
- 回归测试：`test_rag_maintenance_panel` 扩展互斥用例（+64 行），`test_poll_coordinator` 补探测命中拍生产路径回归断言（`f27dfe3`，P1-4）

## 本轮文档校准（2026-12-01）

自基线 `e7e59b0`（2026-11-21）以来共 8 个代码提交（11-22 至 12-01，至 `99d0d78`），本模块受影响项：

- **`suggest_controller.py` 迟到结果隔离**（`a2eee24`，见 §3.5 ③ 与 §4）：`_on_result_ready` 补与 `_on_worker_finished` 同款来源校验——取消后僵尸线程的迟到结果不计新一轮进度/失败数、不按新一轮 `is_single` 转发，改经新信号 `stray_result_ready(block, update)` 原样转交；`index_refinement_dialog.py` 接 `stray=True` 分支消费（照常落块、不进进度小窗/不回填编辑框/不弹失败框），见 §4.4
- **`corpus_freshness.py` 两步检查缝隙消除**（`32cc939`，见 §3.10 / §4 接口表）：`task_states()` 源与输出 mtime 改 `stat()` 一步取 + `FileNotFoundError` 捕获判缺失，不再 `exists()` 预判——两步之间文件被删的未捕获异常会冒泡到 Qt 槽中断整次刷新/胶囊菜单构建
- **`index_refinement_dialog.py` 范围按钮魔法索引解耦**（`195f212`，见 §4.4）：范围按钮收进 `_scope_buttons` dict 按名引用，程序切范围回写高亮不再依赖 `QButtonGroup.button(2)`
- P2 审查清理（`1d96a85`）：`rag_maintenance_panel.py` 删除生产零调用的单数版 `_refinement_focus_query()`（已被逐站导航所用复数版 `_refinement_focus_queries` 取代，-6 行）并补 `_corpus_stale_suffix` 三分支直测，生产行为不变
- 公告域消费粒度、技能拆分、公告解析等变更记录于 [`./module_data.md`](./module_data.md) / [`./module_scraper.md`](./module_scraper.md) / [`./module_ui.md`](./module_ui.md)
- `src/rag/`、`src/business/maintenance/`（RAG 三文件）、`src/scripts/` 语料构建链本轮无代码变更

## 本轮文档校准（2026-12-07）

自基线 `99d0d78`（2026-12-01）以来共 4 个代码提交（12-02 至 12-03，至 `a5eca65`），本模块受影响项：

- **`audit_service.collect_stale_curated` 改按有效技能名分流兜底**（`4a614a1`，见 §精化时效复核）：时间轴事件的技能级键不再手工从 `skills` 列表逐条提取，改消费 `hero_timeline.event_skill_names(event)`（公共函数，4a614a1 公开并修复 `skill=None` 被转字面量 `"None"` 的优先级缺陷）；分流条件由「`skills` 列表非空」改为「有效技能名列表非空」——`skills` 非空但条目全为空串/None（司马懿原异常事件、A 类快照属性调整事件）的变更事件此前两头都不落（技能级收不到可用键、武将级兜底不触发），司马懿「忍」精化过期在知识库维护页静默漏报，现正确落入武将级 `curated_stale_possible` 兜底。`audit_service.py` 行数预算 574 → 572（棘轮登记）
- **发版门禁 RAG 指纹双端校验**（`4e86393`，工具链变更记录于 [打包发版指南.md](../../打包发版指南.md) 与 [`./summary.md`](./summary.md)）：`verify_rag_index_consistency` 同步核验集合 `encoder_fingerprint` 与当前编码器一致并写入发版清单；`verify_rag_artifacts` 只读 sqlite3 复核包内 `chroma.sqlite3` 指纹与包内 `model.onnx` 匹配——拦截 `--skip-build` 路径漏放旧版缺指纹或异源索引，对齐 `3c19e7e` 建立的「语料-索引-编码器同源」契约
- 公告解析加固（`ac7ef30` / `4a614a1`）的爬虫侧正则变更记录于 [`./module_scraper.md`](./module_scraper.md)、时间轴侧 `event_skill_names` 记录于 [`./module_data.md`](./module_data.md)
- `src/rag/`、`src/business/maintenance/`（RAG 三文件）、`src/scripts/` 语料构建与元规则链路本轮无代码变更

## 本轮文档校准（2026-12-17）

自基线 `a5eca65`（2026-12-07 校准）以来（含 `90e1fba` 元规则分诊与本次语料有效性判定改动），本模块受影响项：

- **语料有效性判定**（本次新增，见 3.11 / §4.2 / §4.4 与 spec 第七节）：新增 `src/business/rag/corpus_validity_service.py`（332 行，判定数据面）与判定页四件（`corpus_validity_dialog.py` 274 行只留编排 / `validity_list_pane.py` 191 行 / `validity_detail_pane.py` 225 行 / `validity_vocab.py` 111 行）；`hero_timeline` 新增 `adjustments_after` / `guide_content_md5` / `combo_content_md5` / `bound_validity` / `block_validity` / `stamp_validity` / `stamp_combo_block`，`stamp_guide_block` 增 `prev_validity` 参数并让人工判定优先于自动过时判定；`build_guide_corpus.py` / `build_combo_corpus.py` 接线判定沿用（组合块自本次起带 `content_md5`）；`rag_prompt.reset_retriever()` 作废进程内 Retriever 单例；`audit_service` 新增 `guide_validity_pending` / `combo_validity_pending` 两类条目（预算 626 → 642）；`rag_maintenance_panel` 左栏「武将攻略」「组合语料」改开判定页并新增 `_open_validity`（预算 645 → 679），只读查看器的攻略 150 字预览提示分支移除
- 元规则分诊起草器与提案工作台（`90e1fba`）：`rule_doc_triage_service.py`（分诊基线快照、逐技能变更证据、欠账统计）与 `rule_doc/` 子包的 `proposal_confirm_dialog.py` / `proposal_evidence.py` 拆出，审计 `rule_doc_triage_backlog` 条目与横幅「去分诊」
- 测试：新增 `tests/test_corpus_validity_service.py`（12 用例）/ `tests/test_corpus_validity_dialog.py`（12 用例，含证据区贴合内容且与正文首尾相接的布局回归），`test_hero_timeline.py` +11、`test_rag_maintenance_panel.py` +3（改写 1）、`test_audit_service.py` +2

## 本轮文档校准（2026-12-19）

知识库维护交互体验修补（七项，均为 UI 局部改动，业务判定逻辑不变）：

- **审计条目与横幅动作**：`timeline_risk` 拆为 `heroes_unsynced` / `timeline_missing`（见 3.8 校验清单；`collect_timeline_risk_messages` 契约不变，`_audit_summary` 按缺失文案常量分流；同日稍后的「补反馈与闭环」批次同样没有改它的名称与返回契约，见下一节）；横幅此前无按钮的三类条目补上动作——`pending_refinement`「去精化」、`hero_corpus_stale`「重建武将语料」直接执行、两类时间轴条目分别「去更新武将数据」（`RagMaintenancePanel.hero_update_requested` → `main_window` 桥接 `AnnouncementUpdateCoordinator.open_announcement_dialog`）与「查看说明」（`_show_timeline_help`，正文 `_TIMELINE_HELP`）。预算：`audit_service` 642 → 644，`rag_maintenance_panel` 679 → 740，`main_window` 639 → 642。
- **面板内「重建语料」**：`_rebuild_buttons` 向 5 个维护对象面板操作行注入按钮（语料待重建时出现），4 个数据源面板的保存提示 13 处（12 条 toast + 专属牌编辑对话框页头说明）改为「点「重建语料」后生效」。
- **文档状态页初始态**（`rule_doc/audit_tab.py`）：首次结果前只显示中性空态 + 「开始检查」；`RuleDocPanel._run_script` 改返回是否已启动（预算 374 → 380）。
- **索引精化**：单块建议脏确认 + 在途输入快照比对；`RefinementEditorPane.set_confirm_primary` 主次切换，操作行顺序调整、「取消精化」降 GHOST（预算 962 → 976；pane 279 → 293 行）。
- **提案工作台**：`list_proposals` 增 `pending` / `merged` 字段；合入按钮态、清单标签与已合入沉底、确认框文案。
- **疑难登记**：新增 `rule_doc/pending_add_dialog.py`（59 行），取代两步 `QInputDialog`。
- 测试：`test_index_refinement_dialog.py` +5、`test_rule_doc_panel.py` +10（改写 1）、`test_rag_maintenance_panel.py` +3、`test_audit_service.py` +1、`test_rule_doc_service.py` 扩 1、`test_app_shell.py` +1；`test_architecture` 行数预算同步 5 项。
- 已知遗留（本次未改）：全局样式 `QPushButton[uiRole="primary"]` 规则排在 `QPushButton:disabled` 之后且同特异度，禁用的主按钮外观与可用态一致（新增登记弹窗的「登记」禁用时看不出置灰）。

## 本轮文档校准（2026-12-19，补反馈与闭环）

知识库维护「补反馈与闭环」批次，详见 3.12：脚本结束信号、任务状态中枢（进度 / 取消 / 跨页可见）、结果条与下一步、审阅窗口、待办角标。已定决策：结果类型载体 = 不同的结束信号；合入结局五类；语料重建失败返回非零；新增状态词「未完成」；残留标记只能靠成功重建清除；取消入口 = 日志头部「取消」且每次确认；进度读脚本现有阶段行 / 计数行；过程反馈 = 日志头部文字；跨页胶囊并入状态栏胶囊组；结果条放发起动作的页签内；审阅 = 单窗口左右分栏 + 连续审阅；「元规则母本」行角标 = 未分诊 + 提案待处理；横幅默认收起为一行摘要。业务判定逻辑不变。

- **脚本结束信号**（见 §4.5）：`maintain_rag` 增 1 有任务失败 / 2 语料成功但索引重建失败（此前恒 0，`ops.weekly` 步骤 3 与合入脚本据此才判得出失败）；`apply_rule_proposal` 增 3 回滚写入失败、4 已合入但语料重建失败，变更记录与 `.merged` 标记改在语料重建之前落盘。
- **索引构建标记**：新增 `src/rag/index_build_marker.py`（58 行）；`indexer` 建标 / 清标；`corpus_freshness.index_state` 增「未完成」态与 `building_since`（240 → 256 行）；`Retriever.collection` 残留标记时拒绝服务（305 → 313 行）；`ai_generation_workflow._rag_stale_hint` 补未构建 / 未完成提示。
- **任务状态中枢**：新增 `maintenance_task_state.py`（238 行）、`script_result_bar.py`（44 行）、`rule_doc/script_feedback.py`（146 行）；`status_chips.py` 增维护任务胶囊（88 → 121 行），`main_window` 桥接（预算 642 → 646）；`maintenance_workspace.py` 增行内角标、日志头部「取消」按钮、「未完成」状态色（379 → 416 行）。
- **待办呈现**：新增 `maintenance_todo_badges.py`（119 行）；`AuditIssue` 增 `count`，数据源不可读类条目定为 `error` 级；武将数据疑未同步、时间轴缺失两类的处置不在左栏行上，不计角标、只在审计横幅给动作，`collect_timeline_risk_messages` 名称与返回契约不变（`audit_service.py` 行数持平 644）。
- **审阅窗口**：`rule_doc/proposal_confirm_dialog.py` 重写（156 → 282 行，只读的 `ProposalDetailDialog` 并入后删除）；`proposal_evidence.py` 增差异对比与文档上下文两个 HTML 构建函数（57 → 124 行）；`proposal_tab.py` 改连续审阅、结果条、忙碌联动（411 → 359 行）；`diff_tab.py` 增结果条与忙碌联动（303 → 326 行）；`rule_doc_panel.py` 380 → 393。
- **面板瘦身**：`rag_maintenance_panel.py` 740 → 726（预算随之下调）——语料查看器、时间轴说明、执行轨迹日志、友好名、状态摘要分别下沉 `corpus_meta_viewer.py`（130 行）/ `rule_doc_ops_log.py`（43 行）/ `maintenance_task_state.py` / `maintenance_todo_badges.py`。
- 测试：新增 `test_index_build_marker`（5）/ `test_maintenance_task_state`（16）/ `test_maintenance_todo_badges`（5）/ `test_rule_doc_script_feedback`（4）/ `test_script_result_bar`（2）；`test_rag_maintenance_panel` +16、`test_rule_doc_panel` +12、`test_maintain_rag` +4、`test_audit_service` / `test_rule_proposal` / `test_corpus_freshness` 各 +2、`test_ai_generation_workflow` / `test_app_shell` / `test_indexer` / `test_retriever` 各 +1，共 +74；`test_architecture` 行数预算同步 3 项（`rule_doc_panel` 380 → 393、`main_window` 642 → 646、`rag_maintenance_panel` 740 → 726）。全量按 CI 口径（`-n auto -m "not real_process"` + 单进程 `-m real_process`）2827 通过、1 跳过（缺本地真机样本）。
- 单进程一次跑完全量不是 CI 口径（CI 分 xdist 与 real_process 两段），且存在与本次无关的既有顺序依赖：`tests/test_guide_ui.py` 之后接 `tests/test_process_watchdogs.py` 首个真实进程用例会触发 Qt 原生 abort（干净 `40aa67f` 检出可复现）。
- 上一节「已知遗留」中的全局样式主按钮禁用态问题本次未改。

## 本轮文档校准（2026-12-19，对照需求文档补遗）

对照 `docs/design/rag_maintenance_feedback_loop_requirements.md` 逐条核对后补齐七项，业务判定逻辑不变：

- **语料重建失败点名**（R11.5 / Q7）：`TaskProgress` 认 `maintain_rag` 现有的判定行（「✅ 生成与校验通过」「❌ 执行失败」「⚠️ 块数校验未通过」，子进程输出带「|」前缀不会认错），结论行写成「✘ 有语料任务失败：完成 4 项，失败 1 项（装备属性语料），其余 5 项未执行」；调度脚本自身中途崩溃时正在跑的那项记为没完成，没有计划行则退回「详见上方输出」。脚本不改。
- **任务名**（R2.4）：`friendly_label` 对 `--force`（无 `--only` / `--build-index`）给出「重建全部语料」，与顶部按钮一致。
- **状态栏胶囊**（R4.1 / R4.5）：`CHIP_KINDS` 限定长任务进行中才显示蓝胶囊，秒级的检查 / 同步 / 合入不占状态栏；任何任务失败仍变红保留，下一次任务开始即收起。
- **页面级结果条位置**（R7.1）：操作栏下方、审计横幅上方。面板行数 726 → 730 来自取消收尾如实说明「停在哪」（提示带完成 / 剩余数量与索引是否改动），位置调整本身不增行。
- **未配置 API 时分诊**（需求第七节边界表）：`ProposalTab._generate` 不再弹询问框，直接落「分诊未执行：大模型通道不可用 · [打开 API 配置]」结果条（`proposal_tab.py` 359 → 354 行）。
- **文案对齐**（需求 5.1 / 5.2 / 5.4）：需留意的结论行统一为「⚠ + 原因」——合入退出码 4 即「⚠ 已合入，但元规则语料重建失败」，主窗口提示「合入元规则提案：已合入，但元规则语料重建失败」；`sync_rule_stats --json` 的哨兵结论随之由「⚠ 执行完成：检测到差异…」改为「⚠ 检测到差异…」。无基线说明写「武将数据写前快照」、不出现文件名；检索被拒绝写「向量索引重建未完成（自 X 起中断）…」。
- **审阅窗口**（R9.5）：理由放进限高滚动区，过长可滚动、不挤压合入文本（`proposal_confirm_dialog.py` 282 → 312 行）。
- 规模与验证：`maintenance_task_state.py` 238 → 310 行、`rule_doc_panel.py` 393 → 392 行（预算随之收紧）。测试 +7（`test_maintenance_task_state` 16 → 20、`test_rag_maintenance_panel` +2、`test_rule_doc_panel` +1），并修正一条过期断言（取消后的日志头应带「停在哪」）。全量按 CI 口径 2830 通过 + `real_process` 3 通过、1 跳过（缺本地真机样本）。

## 本轮文档校准（2026-12-19，设计评审三项）

设计评审提出「精化与判定是全屏模态、五个工作台没有先后引导、有效性判定逐条处理且措辞级变更也触发」，本轮落地前两项（判定减负与 AI 预判另起一批）：

- **本周待办条**：审计提示条升格为按处理次序排列的待办（见 3.13）。新增 `weekly_todo_banner.py`（158 行，控件与条目动作文案）；`maintenance_todo_badges.py` 119 → 230 行（`issue_step` / `weekly_steps` / `blocked_by` / `unassigned_issues` / `todo_headline`，`banner_summary` 删除）；面板 `_refresh_audit_banner` / `_toggle_audit_banner` / `_add_audit_row` / `_build_audit_row` / `_ISSUE_BUTTON_TEXT` 随之移除，改为 `_refresh_todo_banner` / `_on_todo_step`。
- **页内工作区**：新增 `maintenance_workbench_host.py`（337 行）；`maintenance_workspace.py` 416 → 438 行（`show_page` / `hide_page`）；`index_refinement_dialog.py` 976 → 989 行（`_splitter`、`task_block_reason`，方法 66 → 67）；`corpus_validity_dialog.py` 274 → 287 行（`_splitter`、`show_kind`）；面板 `_ask_rebuild_index` / `_corpus_stamp` / `REFINED_CORPUS_FILES` 移除，`_sync_result` 的参数由任务名改为结果条起因。
- **与批准方案的差异**：方案假设「宽度不足时主窗口被工作台最小宽度撑宽」。实测（全局样式，离屏）精化页最小宽约 750px、判定页约 870px，而默认 1100 宽的主窗口右侧工作区只有约 680px——落地改为「放得下才页内，放不下以独立窗口最大化打开」（判断只在 `_fits` 一处），主窗口在任何情况下都不被撑大；最大化主窗口（右侧约 1500px）时两个工作区都进页内、清单区 490 : 编辑区 981。
- **实现中纠正的两处**：① 工作台布局含按宽度折行的控件，`QScrollArea` 会据 `heightForWidth` 把精化页高度顶到 1200px（可用 918px 时也出纵向滚动条）——页容器改为「滚动区 + 无布局的承载件」；② `QFileSystemWatcher.addPath` 对已在监听的路径同样返回 `False`，重挂监听前先排除，否则每次语料任务收尾都误报「监听失败」。
- **已知边界**：页内工作区常驻后，主窗口关闭时留在页内的未保存精化修改不再单独提示（原先模态弹窗必须先处理才能关窗口）；点左栏别的事项只是离开显示，内容保留在栈里的页内。
- 测试：新增 `test_maintenance_workbench_host`（14 用例：放得下 / 放不下、复用与筛选保留、Esc、放大还原、比例、监听上报含真实目录监听、快照重建与未保存保护、关闭确认、作废、禁用）；`test_maintenance_todo_badges` 5 → 8；`test_rag_maintenance_panel` 60 → 64（改写 5 条旧弹窗流程用例：入口改经承载者、关闭询问改为写盘结果条，新增放大按钮 / 任务拦截 / 禁用与作废）。`test_architecture` 预算同步 3 项（`rag_maintenance_panel` 730 → 651、`index_refinement_dialog.py` 976 → 989、方法 66 → 67）。全量按 CI 口径 2851 通过、1 跳过（缺本地真机样本）。
- 文档：`spec_rag_maintenance_ui.md` 第九节、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`call_graph_rag.md`、`summary.md` 同步。需求文档 `rag_maintenance_feedback_loop_requirements.md` 中 R10.10「审计横幅收起」与 5.4「关闭询问重建」两处表述已被设计评审决议取代，原文未改。

## 本轮文档校准（2026-12-20，判定减负）

设计评审第三项「有效性判定逐条处理且措辞级变更也触发」的落地（AI 预判另起一批）：

- **措辞级豁免**：`hero_timeline` 新增 `is_wording_only(event)` / `split_wording_only(events)`，`adjustments_after` 增 `keep_wording_only` 参数并默认滤掉措辞级调整——只认「标点 / 空白」：各技能的修改前后文本去掉标点与空白后完全相同才算，没有前后文本或含实质改动的不算，`+ − × →` 这类符号不当标点（承载数值与方向）。`stamp_guide_block` 与 `corpus_validity_service._assess` 因此同规，不会出现「没提示待判定却已被排除注入」；`ValidityUnit` 增 `exempt_changes` 留痕，条目详情横幅写明「另有 N 次只改标点 / 空白的调整，不触发判定」。实测现有数据（193 条事件、86 条调整，其中 33 条带修改前后文本）没有整条属于措辞级的调整，这条规则是给以后的公告兜底；规则上线后攻略语料要重建一次才按新规则重新盖版本戳。
- **按武将归并与整将判定**：`corpus_validity_service` 新增 `HeroGroup` / `group_units_by_hero` / `judge_units`；`judge_validity` 改为单元数为 1 的特例，写盘逻辑收口为 `_load_targets`（全部文件读完并核对块都在）+ 按文件「快照 + 原子写」；`_assess` 返回四元组（增措辞级调整一列），`_unique_events` 合并组内各块的触发与豁免事件。332 → 447 行。
- **判定页**：清单增「按武将 / 按条目」分组（`ValidityListPane.set_mode` / `mode_changed`，行类型 `ValidityRow = ValidityUnit | HeroGroup`，`visible_units` 更名 `visible_rows`）；详情区改 `QStackedWidget` 两页，新增 `validity_hero_pane.py`（181 行）与 `validity_evidence_view.py`（66 行——证据区连同「高度贴合内容」的收口逻辑自 `validity_detail_pane` 抽出，`proposal_confirm_dialog` 里的交叉引用注释同步）；条目详情增「◂ 返回武将」（`back_requested` / `set_returnable`）。`corpus_validity_dialog.py` 287 → 411 行，`validity_list_pane.py` 191 → 244 行，`validity_detail_pane.py` 225 → 193 行，`validity_vocab.py` 111 → 141 行（`evidence_html` 改收 `changes`、`banner` 增豁免说明、新增 `hero_banner` 与分组常量）。各文件都低于 500 行 tripwire、类的方法与字段低于默认预算，`test_architecture` 无需登记。
- **与批准方案的差异**：① 分组按钮放在清单区搜索那一排，而不是方案写的总览条——总览条与清单区最宽的一排共同决定工作台的最小宽度，最小宽度又决定「放得下才页内」；与状态筛选同排时实测判定页最小宽度 741 → 872，放到搜索排后两种分组都与改动前一致（真实数据下同为 776，由总览条决定）；② 按武将时状态筛选整排放进可隐藏的容器——只藏按钮的话，这一排的宽度不会立刻从清单区最小宽度里让出来（嵌套布局的最小尺寸缓存不随子控件隐藏而失效）。
- **实现中纠正的三处**：① 属性与方法同名（`_open_unit`）——属性盖住了方法，信号连到了 `None`，属性改名 `_opened_unit`；② 判定后「仍停在原武将」起初按名称是否还在清单里判断，全部判完、清单自动落回按条目时，刚判过的武将作为判定记录仍在清单里，被误判成还有待判定——改按该行是否仍待判定判断（用例去掉修复必失败）；③ 武将详情横幅标题比条目详情长一个字，就把右侧最小宽度撑大 26px——标题压到与条目详情等长。
- 测试：`test_hero_timeline` 31 → 34、`test_corpus_validity_service` 12 → 16、`test_corpus_validity_dialog` 12 → 22（原逐条类用例显式切到按条目；新增分组落点与切换、武将详情、整将判定的范围 / 取消 / 停留 / 落回按条目、写失败、单条进出与返回、武将详情证据区布局回归、豁免说明）；`test_maintenance_workbench_host` 两处按配对名选中的用例先切到按条目，并顺带断言「点过的分组不回落默认」。全量按 CI 口径跑两遍：2868 通过、1 跳过（缺本地真机样本）+ real_process 3 通过；其中一遍在并行满载下 `test_widgets::test_close_after_toast_accepts_live_dialog`（10ms 定时器 + 80ms 实际等待的时序用例）偶发失败 1 条，单独复跑与另一遍全量均通过，该用例与被测模块本批未动。
- 文档：`spec_rag_maintenance_ui.md` 第七节、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`summary.md` 同步。

## 本轮文档校准（2026-12-20，AI 预判）

设计评审第三项里「其余交给大模型预判，失效只由人工判定」的落地（判定减负见上一节）：

- **预判数据面**：新增 `src/business/rag/validity_prejudge_service.py`（275 行，纯函数无 Qt）——提示词装配（该武将的调整证据 + 名下待判定语料，单块超 1200 字截断，只认 `{"affects", "affected", "reason"}`）、结果解析 `parse_prejudgment`（不合法抛 `InvalidPrejudgment`，点名了清单外的条目也算；说是「不影响」却点名了的以点名为准）、调用 `prejudge_hero`（输出不合法原地重试一次，无响应冷却 60 秒后重试一次）、本地缓存与依据指纹（`fingerprint` 覆盖调整证据与名下条目正文，文本一变旧预判即作废）。`corpus_validity_service` 增结论模型 `Prejudgment` 与三态常量，`HeroGroup` 增 `prejudge` / `clean`（447 → 473 行）。
- **脚本**：新增 `src/scripts/prejudge_validity.py`（156 行，`--kind guide|combo|all`）——逐武将落盘（取消不丢已完成的部分），进度行 `[i/total] 武将 → 结论（耗时）`，限流后放慢到 30 秒间隔；退出码 0 / 2 没有待判定的武将 / 3 大模型通道不可用。缓存在 `.gitignore`（`data/validity_prejudge_cache.json`：只留本地，不入库也不进私有数据仓）。
- **任务通道**：`maintenance_task_state.py` 310 → 331 行——`CHIP_KINDS` 与 `TaskProgress` 增 `prejudge` 一类（进度行沿用分诊的 `[i/total] 名称 → 结论（耗时）` 格式）、`kind` 属性、取消文案（已完成的预判保留、下次只补未判的、费用收不回）、`outcome_for` 按退出码分派（3 提醒 / 2 成功）；`conclusion_text` 的兜底分支由「退出码是否为 0」改为「结局是否成功」。
- **面板与宿主**：`rag_maintenance_panel.py` 651 → 683 行——`_run_prejudge(kind)`（没有可用的大模型档案时不启动、落 `_PREJUDGE_BLOCKED` 结果条）、`_run_module` 增 prejudge 一类通道（不受精化页未保存的拦截）、`_finish_task` 增预判分支（刷新判定页、通道不可用时留「打开 API 配置」结果条）、页面级结果条的下一步由固定「立即同步」改为 `_on_result_action(key)` 按意图键分派；`maintenance_workbench_host.py` 337 → 346 行（`prejudge_requested` 转发、`refresh_validity()`）。
- **判定页**：`corpus_validity_dialog.py` 411 → 459 行（按武将时清单来源 `prejudged_groups`、`reload()`、`_on_judge_all` / `_confirm_judge_all`）、`validity_hero_pane.py` 181 → 227 行（顶部操作行「AI 预判」「全部判有效」、AI 徽标、点名条目标色）、`validity_vocab.py` 141 → 169 行（`ai_badge`、说明列文案）。各文件都低于 500 行 tripwire、类的方法与字段低于默认预算；面板行数预算 651 → 683 已在 `test_architecture.py` 登记理由（方案上限 730，仍在限内）。
- **与批准方案的差异**：① 「无待判定」的退出码用 2 而不是方案写的 1——1 是 Python 未捕获异常崩溃的默认退出码，撞了会把真崩溃当成无事可做；② 「全部判有效」只覆盖**当前清单**（筛选后的范围），按钮上的数字与确认框里的名字都来自可见行——筛出谁就判谁；③ 预判失败的武将也写进缓存并记「预判失败」，下次重跑再试（方案只写了「不合法按预判失败不伪装」）；④ 预判任务不受精化页未保存修改的拦截——预判只写本地缓存，不读不改精化页的语料，拦它没有意义。
- **实现中纠正的四处**：① `prejudge_all` 起初把「预判失败」也计入成功数，开头的调用全部失败时逃过「通道不可用」的判定、不退出码 3——改为只有拿到合法结果才算；② 结论行的兜底分支按退出码判断，「无待判定」（退出码 2、结局成功）会在日志末行写成「✘ 执行失败」——改为按结局判断；③ 「全部判有效」的计数把「预判不影响但名下全是需逐条条目」的武将也算进去，按钮显示「1 名武将 · 0 条」且可点、点了没反应——改为只数名下有可整将条目的；④ 脚本 `--kind all`（命令行默认）把同一名武将的攻略与配队待判定条目并成一组，键取第一条的类型、指纹含两种语料，而判定页按类型分别归并，指纹永远对不上——这类武将的预判在页面上读不到（面板走 `--kind guide|combo` 不受影响）；改为按类型各自归并，回归用例断言判定页两种类型都挂得上预判。
- 测试：新增 `tests/test_validity_prejudge_service.py`（13 用例：依据指纹、缓存读写与作废、预判挂载、提示词装配、解析的各种形态、调用重试与冷却、模型名与日期）/ `tests/test_prejudge_validity.py`（11 用例：退出码 2 / 3、逐武将落盘与进度行、预判失败重做、取消保留已完成、限流放慢、按类型归并与 `--kind` 过滤）；`test_corpus_validity_dialog` 22 → 28（预判行与徽标、点名标色、全部判有效的确认 / 范围 / 需逐条排除 / 跟随筛选与分组、预判上报与 `reload`）、`test_rag_maintenance_panel` +3（无档案不启动、任务通道与不触碰语料的豁免、通道不可用提醒与打开 API 配置）、`test_maintenance_workbench_host` +1（请求转发与刷新）、`test_maintenance_task_state` 20 → 22（进度行、胶囊、取消文案、按退出码分派的结局与结论行）。全量按 CI 口径：2904 通过、1 跳过（缺本地真机样本）+ real_process 3 通过。
- 文档：`spec_rag_maintenance_ui.md` 第七节、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`summary.md` 同步。

## 本轮文档校准（2026-12-20，实施质量验证修补）

对照「补反馈与闭环」需求文档、设计评审三项方案与真实数据逐项验证后的修补，业务判定逻辑不变：

- **页内工作区钉回原点**：嵌入的 `QDialog` 每次显示都会把自己居中摆放（`QDialog.showEvent`），页容器没有布局把它摆回来——此前首次进入、关闭再进、放大后还原后工作台都停在非原点（原生平台实测 (129, 74)），右侧与底部被裁掉而滚动区报无可滚动（判定页的「关闭」、精化页底部操作行看不到）。`_WorkbenchPage._fit` 每次铺开都 `move(0, 0)`，并新增 `showEvent` 再铺一次（工作区在页隐藏期间进入时，工作台的显示事件推迟到本页显示时才发）。`maintenance_workbench_host.py` 346 → 354 行。
- **AI 预判指纹与排列无关**：`fingerprint` 此前按给定次序序列化名下条目与调整，而脚本按语料文件序归并、判定页按最近调整倒序（`sort_units`）归并——名下各条的最近调整日期不同时两侧指纹不同，预判写进了缓存在页面上却读不到，脚本又报「全部武将已有预判」无从重跑（真实数据 35 组里 3 组：貂蝉 / 吕蒙 / 庞统）。改为条目与调整各自排序（`_row_key`）后再算；此前落下的缓存条目首次读出即作废，重跑一次预判即可。`validity_prejudge_service.py` 275 → 286 行。
- **本周待办条步骤序号用圈码**：收起态导语与展开态步骤行的步骤号改经 `step_mark` 输出 ①–⑥，与设计评审方案示例、规格第九节、3.13 的写法一致（此前界面输出 1–6，与摘要里的数量分不开）。`maintenance_todo_badges.py` 230 → 237 行、`weekly_todo_banner.py` 158 → 159 行。
- **文档更正**：`collect_timeline_risk_messages` 从未改名——接口表、2026-12-19 校准记录与调用图曾写成改名 `collect_timeline_risks` 并带出涉及武将数，那是被放弃的做法（两类时间轴条目处置不在左栏行上，不计角标），已按代码改正；规格第九节与 3.13 的判定页最小宽度 870 → 780（判定减负后复测）；需求文档 R6.2 与 5.1 回写两处「完成需留意」（数据段检查检测到差异；AI 预判通道不可用）。
- 测试：+3（`test_maintenance_workbench_host` 增首进 / 关闭再进 / 放大还原 / 延后显示四条路径都在原点；`test_validity_prejudge_service` 增指纹与排列无关；`test_prejudge_validity` 增脚本按文件序写、判定页按倒序读，其 `_combo_groups` 改按判定页的读法读缓存）；步骤序号相关断言同步。全量按 CI 口径跑两遍：一遍 2907 全过，另一遍 2906 通过 + 1 条与本批无关的既有偶发失败 `test_json_repository::test_snapshot_rotation_keeps_newest`（两次快照落在同一时钟刻度时备份文件名相同、后者覆盖前者），单独复跑 6 次 5 过 1 挂，本批未动该模块；real_process 3 通过、1 跳过（缺本地真机样本）。

## 本轮文档校准（2026-12-20，本周待办条与工作台窗口展示优化）

用户反馈两处展示问题——待办条展开后按钮与文字太挤、文字太多；判定窗口的大小和位置应跟主窗口。两处都只动呈现，步骤换算与业务判定不变：

- **待办条展开态**（见 3.13）：原展开是「步骤行（小标题 + 下一步按钮 + 「建议先完成第 N 步」）+ 其下逐条明细 + 末行收起」，真实数据下 11 行、高 406px，默认窗口里把页面顶部挤满（页面最小高度 846px）。改为三列清单：步骤列固定 112px（圈码 + 步骤名，只在每步第一行出现、续行留空）、说明列、右缘至多一个动作按钮；有条目的步骤第一条与步骤名同行、其余续行，步骤行不再复述一遍条目的内容；没有条目的步骤说明列是步骤概要。说明只留条目的第一分句（`brief_text`：按「：，；（(」切，完整文案悬停可见）——条目原文形如「配队语料待判定 114 对（基线后有官方调整），请确认是否仍有效」，前半句已说清是什么、多少。先做前序的提示改由标题行按首步说一次，「收起」移到标题行右端。按钮分主次：当前下一步那一行用次要样式，其余是无边框的文字按钮（一列带边框的按钮叠在一起太挤），新增 QSS `#weeklyTodoAction`（最小 84×22、小字号）定尺寸，配色仍走 `uiRole`。真实数据下 7 行、高 262px，页面最小高度 702px，默认窗口不必滚动。`blocked_by`（给每一步算「建议先完成第 N 步」）随之没有调用方，连同单测里的两条断言一并删除。
- **工作台独立窗口**（见 3.13）：`_zoom` 原来一律最大化，铺满全屏会盖住别的窗口，也比用户习惯的主窗口大一圈；现在主窗口最大化时它同样最大化，否则与主窗口同位同大小。几何要在 `show()` 之后设——`QDialog` 显示时会把自己摆到父窗口居中的位置。判定与精化两个工作台共用 `_zoom`，「放不下直接开窗」与「放大工作区」两条路径是同一规则。
- **试过又撤回的一处**：让独立窗口也按「清单区约三分之一」分配宽度。990 宽下判定页武将名被截成「临…」、搜索框只剩省略号——这个比例是给最大化窗口的右侧工作区定的，独立窗口不套用（沿用工作台自带的 520px 清单区）。
- 规模：`weekly_todo_banner.py` 159 → 221 行、`maintenance_workbench_host.py` 354 → 365 行、`maintenance_todo_badges.py` 237 → 232 行、`style.py` 1287 → 1295 行。
- 测试：`test_rag_maintenance_panel` 67 → 68（展开态用例按新结构重写：标题行提示、六行三列、按钮主次、动作路由；新增条目只显示首句且悬停有完整说明；两条收起态旧用例随行结构多一列步骤列改断言）；`test_maintenance_workbench_host`「放不下 → 最大化窗口」的用例改为「放不下 → 与宿主同位同大小」，新增「宿主最大化时放大窗口才最大化」（连同上一节的 +1，15 → 17）；`test_maintenance_todo_badges` 仍是 8 条（`blocked_by` 的两条断言随函数删除）。全量按 CI 口径 2909 通过、1 跳过（缺本地真机样本）；real_process 3 通过。
- 文档：`spec_rag_maintenance_ui.md` 第八 / 第九节、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`summary.md`、`call_graph_rag.md` 同步。

## 本轮文档校准（2026-12-20，评审遗留的四处边界）

评审在「措辞级判定」「AI 预判」「页内工作区」三处留了四条潜在问题的注释，逐条核对代码与真实数据后处理：

- **措辞级判定：看不出改了什么的不放行**（`hero_timeline.is_wording_only`）。此前只比「带修改前后文本」的技能，其余技能被跳过——构造「技能甲只改标点、技能乙只有文字说明」会整次判为措辞级而豁免，与函数自己的口径相悖。改为每个技能都得有前后文本且只差标点才算，纯技能名条目同样算看不出。真实数据（86 条调整：53 条全是文字说明、33 条全有前后文本）没有混合形态，属潜在问题。
- **措辞级判定：数字旁的符号不当标点**。`_strip_wording` 按 Unicode 标点类整体去除，`- . % /` 都在其中——「造成 1.5 倍伤害」改成「造成 15 倍伤害」、「上限-1」改成「上限1」会被判为措辞级。改为先去空白，再保留紧贴数字的 `- / %`（含全角与真减号）和夹在两个数字之间的 `. , :`；远离数字时照常当标点（「北京-上海」改「北京、上海」仍是措辞级，句末的「共2.」改「共2」也是）。真实数据里数字旁只出现过 `-`（9 处，如「装备上限-1」「总点数1-8」），分类没有变化。`hero_timeline.py` 322 → 346 行。
- **AI 预判：只看了开头的长文要告知**。`corpus_text` 对超过 `MAX_BLOCK_CHARS` 的块只取开头，结论里没有任何标记，界面无从提示，这样的武将还会按「不影响」进「全部判有效」。`Prejudgment` 增 `truncated`（截断的块数，由 `prejudged_groups` 按当前正文现算，不进缓存）；清单「说明」列写「N 条 · 长文只看了开头」，悬停说明截断了几块、上限多少；武将头徽标带同样的后缀并改用提醒色；`HeroGroup.clean` 同时要求没有截断——没看全正文的预判不进批量，武将自己的「整将全部判定有效」照旧可用。核实：攻略每个单元拆成 4–12 块，块长中位 277、最长 598，现有数据从未触发截断，这条是给以后的超长块兜底；徽标变长不撑大判定页的最小宽度（离屏实测 869 不变）。`validity_prejudge_service.py` 286 → 292 行、`corpus_validity_service.py` 473 → 474 行、`validity_vocab.py` 169 → 193 行。
- **主窗口关闭前先确认**。此前 `MainWindow.closeEvent` 不看知识库维护：有任务在跑时子进程要到退出析构才被杀（只杀主进程，退出处报「QProcess: Destroyed while process is still running」），精化页未保存的修改直接丢失（2026-12-19 登记的已知边界）。面板新增 `confirm_close()`，主窗口关闭时先问：可取消的任务进行中 → 弹「知识库维护尚未完成」，写明中止的后果（与「取消」同一份文案），确认后经 `_abort_run()` 终止（与日志头部「取消」共用一段）并用事件循环泵等进程树退出、至多 3 秒（口径同抓取服务的退出等待；不等的话还是走到析构时才杀）；不可取消的任务（写母本的合入 / 应用差异）→ 只提示「等它结束后再关闭」，不放行；精化页有未保存的修改或在途的 LLM 建议 → 同一个确认框里写明「关闭后将丢失」，确认后经 `MaintenanceWorkbenchHost.shutdown()` → `IndexRefinementDialog.release_suggestions()` 中止建议线程。真实子进程端到端验证：选否窗口不关、进程还在；选是窗口关闭时进程已退出，退出处无报错。`rag_maintenance_panel.py` 683 → 727 行、`maintenance_workbench_host.py` 365 → 371 行、`index_refinement_dialog.py` 989 → 995 行（方法 67 → 68）、`main_window.py` 646 → 651 行，预算理由已在 `test_architecture.py` 登记。
- 测试：+11——`test_hero_timeline` 34 → 36（混合技能的事件不放行、数字旁的符号保留）、`test_validity_prejudge_service` 11 → 12（截断块数与不进批量）、`test_corpus_validity_dialog` 28 → 29（清单与徽标的提示、批量范围排除）、`test_rag_maintenance_panel` 68 → 72（空闲不问、可取消任务的否 / 是、不可取消的拒绝关闭、未保存精化修改的否 / 是、中止后等进程退出与到时限放行）、`test_app_shell` 20 → 21（维护页不同意时主窗口不关）、`test_maintenance_workbench_host` 17 → 18（`shutdown` 转给精化页）、`test_index_refinement_dialog` 53 → 54（`release_suggestions` 中止在途建议且不做未保存确认）。全量按 CI 口径 2920 通过、1 跳过（缺本地真机样本）；real_process 3 通过。
- 文档：`spec_rag_maintenance_ui.md` 第七 / 第九节、本文 3.1 / 3.11 / 3.13 与接口表、`module_ui.md`、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`summary.md`、`call_graph_rag.md`、`call_graph_ui.md` 同步。

## 本轮文档校准（2026-12-20，本周待办条三处调整）

用户对本周待办条提出三处调整，均已落地：

- **索引精化只以独立窗口打开**（产品决定）。起因是两个入口看起来不一致，实测（真实数据，三种窗口宽度）找到了原因：右上角「索引精化」按钮与待办条「去精化」本就打开同一个页面；待办条「去复核」每次都为「从头定位」销毁重建实例，而且它切入的「待复核」范围比默认范围宽 100px（814 对 713，多一个「下一条待复核 ▸」按钮）——右侧宽度在 733–834px 之间时，右上角按钮嵌在右侧页内、「去复核」却弹出独立窗口。向用户确认后选定「一律独立窗口」：承载者新增 `WINDOW_ONLY_KEYS`（索引精化），其中的工作台 `_fits` 恒为假，右侧再宽也不嵌进去；`can_embed()` 供面板决定「放大 / 还原」按钮出不出现（只对有效性判定出现）。同时让「去复核」在已打开的页面里定位——`open_refinement` 不再因 `review_focus` 重建实例，复用的页面经新增的 `IndexRefinementDialog.show_review(level)` 切到「待复核」并定位到该级别第一条（有未保存内容时照旧不动它）；`_collect_zoom(keep)` 不再收回正要再次进入的那一个，否则窗口被拖到哪里、拉多大都会丢。
- **第 ⑤ 步「去处理」跳不到元规则母本**：它只调了 `RuleDocPanel.focus_proposal()`——切的是元规则面板内部的页签，没有把右侧工作区切到「元规则母本」，右侧正显示别的对象时看起来毫无反应。现在先 `_workspace.select_source("元规则母本")` 再进提案工作台，与手动点左栏是同一个面板。
- **「展开全部」与「收起」放到同一处**：原「展开全部」在收起态内容行的右端，「收起」在展开态标题行右端。改为标题行右端的一个 `toggle_button`，文案随状态切换，展开、收起前后位置不变（用例直接比对坐标）；收起态因此多占一行标题，高度 48 → 74px。
- 规模：`maintenance_workbench_host.py` 371 → 389 行、`index_refinement_dialog.py` 995 → 1003 行（方法 68 → 69）、`rag_maintenance_panel.py` 727 → 730 行、`weekly_todo_banner.py` 221 → 220 行，预算理由已在 `test_architecture.py` 登记。
- 测试：`test_maintenance_workbench_host` 18 → 20（索引精化任何宽度都开独立窗口且不出放大按钮；「去复核」在已打开的页面里定位、有未保存内容时不定位），「放大窗口还开着时再次进入」补断言窗口位置不丢；`test_rag_maintenance_panel` 72 → 73（展开 / 收起是标题行同一位置的同一个按钮），「去处理」补断言左栏选中与右侧面板。全量按 CI 口径共 2924 条，跑了四遍：前三遍每遍 2922 通过、1 跳过（缺本地真机样本）、1 条偶发失败且三遍互不相同——前两遍是既有的偶发时序用例 `test_widgets::test_close_after_toast_accepts_live_dialog`（10ms 定时器对 80ms 等待，并行满载时偶发：一遍 worker 进程中止、一遍超时断言；单独复跑 7 次全过，相关文件本批未动），第三遍（`-n 4`）是 `test_maintenance_workbench_host::test_watched_corpus_write_reports_after_debounce` 的 worker 进程中止（`Fatal Python error: Aborted`，不是断言失败，属 CI 以单进程复跑失败项兜底的 `node down` 一类）；第四遍（`-n 4 -s`，想抓中止前的 Qt 消息）2923 通过、1 跳过，全绿、未复现。中止的那条单独复跑 10 次、随文件 3 次、4 进程并行各 40 次压测全过；real_process 3 通过。
- 文档：`spec_rag_maintenance_ui.md` 第九节、本文 3.13 与接口表、`rag_maintenance_ui_layout.md`、`周更操作手册.md`、`代码规模台账.md`、`summary.md`、`call_graph_rag.md` 同步。

## 本轮文档校准（2026-12-11，RAG 生成链路加固）

`a2c3a29`（此前 12-07 校准未覆盖，本节补记）——「过时与落后语料不再注入、降级补注核心规则、索引指纹纳入新鲜度判定与审计」：

- **检索器层**（`src/rag/retriever.py`）：① `hero_blocks()` 过滤 `is_current="false"` 过时块——此前不过滤，时间轴判定的过时攻略块经此路径绕过版本过滤注入 prompt；② `search()` 新增 `exclude_kinds` 参数——向量侧进 `build_search_where` 的 `kind $nin` 条件，关键词兜底走内存索引绕过了 where，故在 `_keyword_hits` 结果上同步剔除；语义是「已由其他途径确定性拿到、注定被调用方丢弃的类型不占 top_k 槽位」，注入层 `rag_prompt` 跨类检索传 `("hero", "classification")`
- **注入层**（`src/scraper/ai/`，记录于 [`./module_ai_batch.md`](./module_ai_batch.md)）：`_drop_stale_skill_blocks` 按当前 `heroes.json` 剔除落后技能块；`_skill_lines` 完整 `[块id]` 匹配；降级补注 `load_core_rules()`
- **索引指纹纳入新鲜度判定**：`embedder.indexed_encoder_fingerprint(sqlite_path, collection="mjs_rag_v1")` 新增——只读 URI 直查 chroma.sqlite3 的 collection_metadata（PersistentClient 无只读设置会触碰 mtime 与 WAL，UI 判定与发版门禁都要求零写盘；None = 未盖章或库不可读）；`corpus_freshness.index_state` 增 `_index_fingerprint_stale`——指纹缺失或不符即「待同步」（mtime 不自曝换编码器后的全盘失真），`stale_summary` 毫秒级预检随之覆盖
- **内容级语料落后审计**：`corpus_freshness.collect_stale_hero_corpus(root)` 新增（mtime 外第二道口径）——逐技能按块 id 比对描述/结算，reason ∈ changed/missing/orphan，任一侧读取失败返回空清单不误报全缺失；消费方 `audit_service` 的 `hero_corpus_stale` 条目（target 挂清单）与 `rag_audit.audit_corpus_staleness`（第 8 项，仅提示不并入 --strict-audit 门禁——语料落后正是重建要修的状态）
- 测试：`test_corpus_freshness` +7、`test_embedder` +3、`test_retriever` +2、`test_rag_audit` +1、`test_audit_service` +1、`test_rag_integration` 扩展

## 本轮文档校准（2026-12-23，12-20 夜间至 12-22 修复批）

自「本周待办条三处调整」（`4e2146b`）之后共 11 个提交（`a9902c3` 为纯测试提交不计），本模块受影响项按域归并：

**索引重建与检索让路（`8a2bc43`）**
- 新增 `src/business/rag/retriever_lifecycle.py`（32 行，编排层）：`is_index_rebuild(module, args)`（module 以 indexer 结尾或 args 含 `--build-index`）→ 任务启动前 `suspend_retrieval_for_rebuild()`（调 `retriever.release_index_client()`：持 `_INDEX_LOCK` 置 rebuilding + epoch+1，快照清空登记客户端后逐个 close，关不掉只告警不拦重建）→ 收尾 `resume_retrieval_after_rebuild()`（`resume_index_client()` 返回「确有让路」才再调 `rag_prompt.reset_retriever()` 作废单例，内存语料/集合停在重建前）。修复缺陷：应用内检索过之后本进程占着索引连接，「重建向量索引」的 `shutil.rmtree` 必然失败。消费方 `rag_maintenance_panel._run_module` / `_finish_task`（无论成败都恢复）与 `onboarding_dialog`（启动失败就地撤回）
- `Retriever.collection` 建连三重校验补齐：`building_since()` 有构建标记 → 拒绝服务；epoch 变了先弃手里集合；rebuilding 期间抛 RuntimeError 暂停检索；`_vector_search` 与释放共用一把锁（查询跑完才关连接）
- `indexer.build_index()` 改 `mark_building()` **先于任何写入动作**（写失败抛 RuntimeError 中止重建），全量与增量路径同规

**精化链修复**
- `17744e5`：`audit_service.collect_stale_card_curated` 卡牌命中补 `level="card"` 键——「去复核」定位此前缺键打不开、`mark_reviewed` 保存写错块
- `3887f8a`：`index_refinement_dialog` 清单被筛空时不再静默清空未保存的精化修改（保留编辑器内容）
- `5a65882`：精化独立窗口关闭先确认未保存修改、再中止在途建议（顺序倒置会丢编辑）
- `f3965be`：主窗口退出前经 `release_suggestions()` 取消并等待在途建议线程结束（LLM 建议进行中关窗退出进程崩溃）
- `5bbd06f`：精化页自写盘（`mark_reviewed` 走 `apply_updates`）后不再触发整页重建（刷新按来源分流）；语料 `.md` 伴文件与入索引 json 同源写出（此前重建后伴文件可能停留在旧内容）；元规则脚本启动清空工作台旧日志
- `978616b`：`clear_curated_block` 退回 pending 时 `_total += 1`（取消精化计入进度分母，否则进度恒差一块）；「保存全部」失败保留当前块编辑；FAQ 零填充编号按整数定位（前导零串错位）；`rule_doc_snapshot.write_snapshot` 改 `atomic_write_json`；`build_combo_corpus` csv 读改 `utf-8-sig` 容 BOM 且读到数据行却无一命中武将名 `sys.exit(1)`；`rag_eval_history._embedding_meta` 读取失败告警留空不算异常

**分诊/提案工作台修复**
- `6b6f1ab`：提案工作台标题「提案工作台（N）」与下一步建议随待处理数即时更新；驳回「判定失败」条目不再把类型清成空串
- `5bbd06f`：疑难重复转提案被拒（`pending_to_proposal` 重复转换抛 ValueError）
- `8a2bc43`：提案批次下拉审阅后按路径恢复选中（此前合入器回写 `.merged` 后沉底重排致错位）

**预判与服务层修复**
- `e3ce53a`：`validity_prejudge_service.prejudge_hero` 只在第一次无响应后冷却（末次失败不再白等 60 秒，通道不可用报告从约 4.5 分钟缩到约 2.5 分钟）；结果条新增 `action_key` 按意图分类——「预判未执行 [打开 API 配置]」不再被 `refresh` 按向量索引状态冲掉，入口留到预判跑成才撤下
- `f5ca737`：`rag_curated.merge_curated` 旧语料存在但读不出/根非数组时 `_refuse_overwrite`（打印并 `sys.exit(1)`）——不再冲掉人工精化字段；`heroes.json` 结构畸形不再塌缩审计与误报未知武将（`hero_brief` / `collect_timeline_risk_messages` 逐条跳过非对象条目）；LLM 建议归类在途时关窗/退出不再崩溃
- `949a509`：任务进行中禁用本周待办条按钮；关窗确认补武将分类页；母本已写入后的收尾失败不再被报成「已回滚」（`apply_rule_proposal` 收尾失败改 exit 5 显式结局）

**执行器修复**（`e3ce53a`，跨域消费见 [`./module_business.md`](./module_business.md)）：`script_runner._on_error_occurred` 启动失败原因（errorString + 程序路径）经 `output` 信号进工作台日志


## 本轮文档校准（2026-12-23 晚，cfe06a4 + cfa4453）

自基线 `7bcaa6e`（同日早）以来 2 个提交，全部落在知识库维护域，本节做汇总收口（正文 §3.6 / §3.13 / §4.4 相关行已同步）：

**交互体验三项（`cfe06a4`）**
- **禁用态可见**：`style.py`（1286 → 1318 行）为四类角色按钮补各自 `:disabled` 配色，排在各角色 `:hover / :pressed / :checked` 之后——此前角色规则优先级高于写在之前的基础禁用态规则，置灰按钮仍按角色配色渲染（2026-12-19 校准登记的「已知遗留」根治）；左栏行随任务整体禁用时行名置灰（`maintenance_workspace.py` 438 → 445 行新增 `maintenanceItemName:disabled` 规则，状态点保留色调）且光标换回箭头（`_NavItem.changeEvent` 捕 EnabledChange）
- **数据段差异页去三处卡点**（`diff_tab.py` 326 → 420 行）：类型筛选下拉（只藏行不改勾选）+「全选/全不选」（只动筛选后可见可勾行）；详情弹窗「打开文档」（`QDesktopServices.openUrl`，无 .md 关联时提示给路径）；「刷新状态」按行身份 `_edit_key`（段+行号+类型+old 快照）保留勾选与确认值、`RuleDocPanel.refresh_all` 删除丢弃确认分支（398 行复测）；确认值校验一次报全 + 恢复筛选定位第一条出错行
- **批量建议失败可定位重试**：`RefinementSession` 行状态新增 `failed`（`note_failed` / `failed_blocks`，303 行），清单标红「✕ 建议失败」；批量行「重试失败项（N）」只重跑失败块（`_suggest_all(blocks)` 参数化）；失败汇总由模态框改为页内提示条（全部成功也提示）。`index_refinement_dialog.py` 行数预算 1015 → 1029

**提案重复合入防护与检索诊断补课（`cfa4453`）**
- **合入器**（`apply_rule_proposal.py` 396 → 442 行，§5 脚本表已更新）：条目落文档后原位记 `merged_at`（`archive_proposal(path, merged_ids)`，`atomic_write_json`）+ 另存 `.merged` 整批副本，之后的合入跳过已合入条目；追加前查重（FAQ 按裁定列 `_faq_ruling`、表格行按整行、小节按标题行），内容早已在文档里的条目记 `present`「已在文档中」不再报「找不到原行」「未产生任何修改」；全部条目都已在母本里时母本一字不动、不跑校验与语料重建，只补标记退出 0「无需写入：N 条已在文档中」（标记写失败仍 exit 1）
- **提案工作台**（`proposal_tab.py` 359 → 367 行、`script_feedback.py` 146 → 192 行，§4.4 表已更新）：已合入条目状态列显示「已合入」、汇总条追加「· 已合入 N」且不计入三态统计与「合入已确认提案（N）」；确认框说明「已合入的条目不会重复写入」；结果条新增「无需写入」结局（`_NOOP_RE`）与未重复写入附注（`_SKIPPED_RE`）；`rule_doc_service.list_proposals` 的 `approved` 计数排除已合入条目
- **检索诊断补课**（`retrieval_diagnostic_dialog.py` 880×560 → 1180×640，§3.9 已更新）：武将过滤框（`parse_heroes` 顿号/逗号/空白分隔去重保序，传 `DiagnosticWorker(heroes=…)` 硬过滤——服务层此前已支持但界面无入口；`diagnose()` 返回新增 `known_heroes`，过滤名不在语料时状态栏点明）；候选表 9 列 → 11 列——「正文」列（`Retriever._trace_append` 逐候选带 `text`，单行预览、悬停看全文）与「对照」列（`compare_runs` 对照同一条件上一次结果，基线存模块级 `_LAST_RUNS` 程序运行期间保留——重建语料/索引必然跨一次对话框开关；标出新增/丢失/保留与丢弃转变，丢失块补灰行在表尾，`summarize_comparison` 汇总「保留块 +a · −b · 去向变化 n 处」）；trace 字段契约同步加 `text`

**修正的失效描述**
- `index_refinement_dialog.py` 行数预算 1015 → 1029；`rule_doc_panel.py` 393 → 398（刷新去丢弃确认后复测）；`maintenance_workspace.py` 438 → 445
- 2026-12-19 校准登记的「全局样式主按钮禁用态」已知遗留已由 `cfe06a4` 根治
- 测试：新增禁用态规则顺序与离屏渲染、刷新保留编辑、类型筛选与全选、校验一次报全、打开文档、失败标记与重试链路、二次合入零写入、部分合入只写新条目、同文草案只落一行、已在文档条目记「已在文档中」、无需写入只补标记、武将过滤传参、正文列与悬停、对照基线与条件不同不对照、未知武将提示等守护用例；3 条刷新确认用例改写为不弹确认
