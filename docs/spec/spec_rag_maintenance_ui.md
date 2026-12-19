# 知识库维护工作台规格（RAG 本地化维护）

> 状态：已实施
> 范围：主导航「知识库维护」页面；武将/卡牌/专属牌等数据变更后，在应用内本地重建 RAG 语料与向量索引。
> 不再依赖外部 mjs_rag_project 仓库：数据源、文档源、构建脚本、嵌入模型与向量索引均已收编到 test_project。

## 一、目标

- 武将新增/调整、卡牌注解、专属牌维护后，能直观看到哪些 RAG 语料任务已过期（待重建）。
- 一键在本地执行「重建语料 → 重建向量索引」，实时展示日志与块数校验，无需手工跑命令行或跨仓库同步。

## 二、UI 位置

- 主导航第 4 页「知识库维护」（`src/ui/maintenance/rag_maintenance_panel.py`，`MainWindow.PAGE_CONTEXTS` 与 `NavigationRail.PAGE_LABELS` 同步追加）。
- 页面为多页签结构（复用 `librarySectionTabs` 样式），五个页签：
  1. **语料状态**：PageActionBar（状态文字 + 刷新状态 / 重建武将语料 / 重建全部语料 / 重建语料+索引）+ 任务状态表（ragTableSurface 卡片，8 个语料任务 × 状态/输出块数/数据源）+ 人工维护 NoticeBanner（未归类武将、专属牌引用未知武将、点数/装备/结算回填校验等 warning；无问题时显示成功）+ 执行日志区（ragLogSurface 卡片内只读等宽 QPlainTextEdit，QProcess 实时追加）；
  2. **专属牌维护**：复用 `src/ui/maintenance/special_cards_panel.py` 的 `SpecialCardsPanel`（从资料库移入，数据源 `data/special_cards.json`；专属牌/专属战法牌条目含牌面事实字段：花色/点数/攻击范围/结算详情，由原 xlsx【专属牌】sheet 迁移回填）；
  3. **卡牌点数维护**：`src/ui/maintenance/card_points_panel.py`，维护 `data/card_points.json`（原 xlsx sheet1 + 硬编码判定规则迁移）——牌面明细 162 张（只读浏览 + 新增/编辑/删除牌行）、卜卦判定规则（12 条，增删改）；「从 xlsx 导入」按钮调用 `scripts/migrate_excel_to_json.py --only points` 基于归档 xlsx 全量覆盖点数数据；
  4. **装备属性维护**：`src/ui/maintenance/equip_attrs_panel.py`，维护 `data/equip_attrs.json`（原 xlsx sheet2 与 build_equip_attr.py 硬编码迁移）——26 件装备表格编辑（名称/备注只读，细分类型/攻击范围/距离修正可编辑，保存时校验）；
  5. **武将分类维护**：`src/ui/maintenance/hero_classification_panel.py`，维护 `data/hero_classification.json` 的三个子页签——分类管理（分类 CRUD，删除时清理归类/克制链引用）、克制链（分类 → 克制说明文本）、武将归类（全部/未归类/已归类筛选 + 分类多选 + 未归类定位）。
- 子面板保存后发 `data_changed`，知识库维护页自动刷新「语料状态」并标记待重建。
- 面板内「重建语料」（2026-12-19）：五个维护对象面板的操作行最左由宿主注入「重建语料」按钮（`RagMaintenancePanel._rebuild_buttons`），仅当对应语料「待重建」时出现（插在最左，右侧已有按钮不挪位）；点击等同左栏 ↻——`maintain_rag --force --only <该语料任务>`，不含向量索引；执行期间随页面忙状态禁用。保存成功提示统一为「…，点「重建语料」后生效」。
- 武将分类数据约束：分类 `name` 唯一；`hero_categories` 与 `counter_chain` 引用的分类必须存在；`updated_at` 保存时自动刷新为当天。

## 三、数据流与本地管线

- 权威源：`data/heroes.json`、`data/cards.json`、`data/card_annotations.json`、`data/special_cards.json`、`data/hero_classification.json`、`data/card_points.json`、`data/equip_attrs.json`、`docs/元规则整理-完整版.md`（原 `data/mjs卡牌点数.xlsx` 已归档至 `data/archive/`，仅由迁移脚本作为重新导入通道）。
- 语料产物：`data/rag_corpus/*.json`（build 脚本直接输出到此目录）；向量索引：`data/rag_index/chroma`。
- 执行命令：`python scripts/maintain_rag.py --force [--only 武将] [--build-index]`（工作目录为项目根）。
- 任务状态判定：任一源文件 mtime 晚于对应语料输出 → 待重建；输出缺失 → 待重建；源缺失 → 缺源。
- 审计：未归类武将（heroes 未出现在 hero_classification.hero_categories）；专属牌 hero 不在武将库且非「通用/—/众多武将/以“等”结尾」（按顿号/逗号拆分后逐项校验）；技能描述中的疑似牌名/道具名（启发式提取 + 黑名单/已知名称/排除清单过滤，非专属牌，仅作人工确认提示）；card_points.json 花色（♥♣♠♦太极）/点数（1~8）/张数（162）合法性；equip_attrs.json 件数（26）/细分类型/距离修正合法性；专属牌/战法牌结算详情回填完整性（死士为非实体牌标记，豁免）。
- 审计（人工维护 NoticeBanner）逐条带动作按钮（2026-12-19 补齐此前无按钮的三类）：有落点页签的条目跳转对应维护对象；`pending_refinement`「去精化」直接打开索引精化对话框；`hero_corpus_stale`「重建武将语料」直接重建（`--only 武将语料`）；时间轴风险拆成两种条目——`heroes_unsynced`「去更新武将数据」经 `hero_update_requested` 信号由主窗口打开公告更新对话框，`timeline_missing`「查看说明」弹出补齐说明（随私有数据仓同步 / 首次初始化）。仅 `audit_self_failed` 无动作。

## 四、验收标准

- 页面显示 8 个语料任务与真实块数；数据变更后「待重建」标记正确出现。
- 点击「重建武将语料」仅重建武将/武将分类语料；「重建全部语料」重建 8 个任务；「重建语料+索引」额外重建向量索引。
- 执行期间按钮禁用，日志实时滚动；结束后自动刷新任务状态。
- 全部过程不访问 `G:\py_savepoint\mjs_rag_project`（嵌入模型缓存 `data/rag_models/` 为本地副本）。

## 五、索引精化（2026-08 新增，UI 重设计 2026-08 实施，2026-08 扩展已精化浏览/再编辑/取消精化）

- 入口：知识库维护页 →「语料状态」操作栏「索引精化」按钮（文案带待精化数量角标，如「索引精化（5）」；无待精化时显示「索引精化 ✓」但仍可点击，进入浏览/管理已精化块）；审计横幅同步展示「索引字段待精化 N 块 [去精化]」条目（kind=pending_refinement，排第一位，点击直接打开对话框）。
- 维护对象：卡牌RAG语料.json 与 武将RAG语料.json 中无 curated 且索引字段为空的块；已精化（curated）块可在「已精化」范围浏览、再编辑与取消精化（详见 docs/design/refinement_curated_browse_edit.md）。
- 字段：timing / trigger_condition / keywords / related；支持 LLM 建议（DeepSeek）与人工填写。
- 写回：apply_curated 更新块顶层索引字段并写入 curated（method=llm/manual、updated_at），build 脚本重跑时通过 scripts/rag_curated.py 保留精化值。

### 5.1 对话框布局（1160×720，详见 docs/design/index_refinement_ui_redesign.md 与 docs/design/refinement_curated_browse_edit.md）

- A 顶部总览条：进度条（待精化「已完成 x/总数」、待复核「已复核 x/总数」，全部完成变绿；已精化/全部模式隐藏）+ 统计文字（按模式：待精化 N 块·已处理 D 块 / 已精化 M 块（人工 X·LLM Y）/ 共 T 块三分类 / 待复核 N 块（确证 a·存疑 b·卡牌 c）·已复核 M 块）+ 模式切换（待精化/已精化/全部，右对齐；当前范围按钮选中态高亮，ghost 角色 `:checked` 规则）。存在待复核块时追加「待复核 (N)」模式按钮与「下一条待复核 ▸」（仅该范围且仍有待复核块时显示，在可见清单内自当前行之后环形定位）。
- B 清单区：搜索框（名称/武将/block_id 子串过滤，250ms 防抖）与类型筛选（全部/卡牌/武将）同行；4 列表格（语料/名称/说明/状态，固定列宽；名称列技能块显示「武将 · 技能」，tooltip 为全称 + block_id；说明列：待复核块=调整 MM-DD · 精化 MM-DD、待精化=缺失字段、已精化=来源·时间、普通块=—；待复核块在任一范围的状态列均标 ⚠ 待复核）；空状态（EmptyState）；批量操作行（LLM 建议（全部）/ 保存全部，**仅待精化模式可见**）。
- C 工作区：条目头（名称+类型徽标+来源/时间徽标（已精化块）+缺字段徽标+block_id）→ 当前块待复核时的**复核依据**（分栏上方原因横幅：官方调整过此技能 / 该武将近期有调整（存疑） / 官网更新过此卡，附调整日期·类型·公告标题·当前精化日期；左栏原文上方显示技能修改前后文本的字符级差异，仅有文字说明时显示说明行，武将级/卡牌级无技能明细）→ 横向分栏（左原文卡片**占满高度持续展示**、不可折叠；右 4 个字段状态卡片纵向均分，fieldState=empty/llm/saved/manual 左边框 BORDER/PRIMARY/BORDER_STRONG/SUCCESS 着色 + 徽标；字段提示词在编辑器 placeholder，不占常驻行）→ **条目操作行**（横跨分栏底部：LLM 建议（当前）/ 跳过当前（仅待精化）/ 取消精化（仅已精化/全部，且当前块有 curated；GHOST 文字按钮）/ 保存当前 / 确认仍有效（仅待复核块，见 5.2；出现时在最右））。最右位置留给当前块的下一步：默认「保存当前」是唯一 PRIMARY；「确认仍有效」出现时它成为 PRIMARY、「保存当前」降为 SECONDARY（2026-12-19，主次切换在 `RefinementEditorPane.set_confirm_primary`）。
- D 底部操作条：仅「关闭」（右对齐，GHOST）。

### 5.2 交互规则

- 清单行状态：○ 未处理 / ◉ 已建议 / ✎ 已修改 / ✓ 已精化 / ○ 已生成（后两者用于已精化与普通块）。
- 按钮按模式**显隐**（隐藏而非禁用）：批量行与跳过仅待精化模式；取消精化仅已精化/全部模式；保存当前/LLM 建议（当前）全模式可用，未选中条目时禁用。
- LLM 建议（全部）事件循环化（QTimer 队列逐块处理），窗口不冻结；结束汇总成功/失败块数；已精化/全部范围仅提供「LLM 建议（当前）」。
- 未保存修改保护：切换条目/关闭/批量建议前弹确认，拒绝则保持原条目。单块建议（LLM 建议（当前））同样先确认（2026-12-19）：它会整体替换编辑器内容；确认后请求在途期间编辑器又有新输入的，结果到达时不覆盖，只提示「建议已记入该块，稍后可切回查看」（启动时记编辑器快照，到达时比对）。
- 保存当前：与磁盘基线（_saved_baseline）一致时提示「无修改，未保存」不写文件；有改动才写回（method 与本次 LLM 建议完全一致为 llm，否则 manual；已精化块再编辑保存后 method=manual、updated_at=今天）。
- 保存全部：当前选中块用编辑器内容，其余块用已生成的 LLM 建议（baseline）；无任何内容的块跳过并保持待精化。
- 取消精化：删除 curated 字段后，字段有空缺的块退回待精化池，字段全满的块转为普通块。
- 切回已建议条目时还原 LLM 建议内容（存于 _llm_baseline），不因切换丢失。
- 待复核范围（2026-12-14 新增，取代原「搜索词预填 + 过期复核 i/N 逐站导航」）：清单取最近一次审计的三类时效命中（`curated_stale` 技能级确证 / `curated_stale_possible` 武将级存疑 / `card_curated_stale` 卡牌），无命中时不出现该模式；审计横幅这三类条目的「去复核」进入该范围并定位同类首条。判定与审计同规：官方调整日期 `changed_at` 晚于 `curated.updated_at`。清单为登记的全部待复核块（已处理的留在清单可回看，进度分母不随处理缩小），其中仍命中的标 ⚠ 待复核。
- 复核处置：①「保存当前」按新描述重新精化；②「确认仍有效」——官方调整不影响索引字段时内容不变、只把精化日期记为今天（method 保留）。二者在待复核范围内处理后均自动跳到下一条待复核，全部处理完提示「待复核项已全部处理」，重新审计后横幅条目消除。「确认仍有效」仅在无未保存修改、也无未保存的 LLM 建议时显示；编辑后改回原样的块仍标待复核（以磁盘上的精化日期为准）。

## 六、检索诊断抽屉（2026-10-11 新增，ONNX 迁移 S5）

- 入口：知识库维护页 → 操作栏「检索诊断」按钮（查看类，位于「索引精化」右侧）；对话框 880×560。
- 用途：只读工具——输入查询观察每条候选的得分与**丢弃原因**，定位语料/索引变动前后的
  召回差异（同一 query 在重建前后各跑一次，对照保留块与被剔除块的变化）。
- 结构：顶部查询行（查询输入框回车触发 + top_k 下拉 5/8/12/20 + 「检索」按钮）→
  中部候选去向表（9 列：block_id / 类型 / 武将 / 得分 / 来源 / rrf / 当前版 / as_of /
  剔除原因；数值列按数值排序，block_id 列拉伸）→ 底部状态栏（backend / 耗时 / 保留 N 条 / 丢弃 M 条）。
- 剔除原因枚举（与 `retriever._trace_append` 插桩一一对应）：保留 / 向量分低于阈值 /
  非当前版本 / 武将过滤 / 纯关键词超限 / 类型配额。
- 线程模型：检索在 `DiagnosticWorker`（QThread）执行——首次检索要加载编码器与语料
  （秒级），不占 GUI 线程；失败原因经信号回状态栏呈现。
- 分层：`src/business/rag/retrieval_diagnostic.py`（纯 dict 输出 + worker）、
  `src/ui/maintenance/retrieval_diagnostic_dialog.py`（渲染）；UI 不直连 `src/rag`
  （importlinter ui-not-infra 分层收口方向）。

## 七、语料有效性判定（2026-12-17 新增）

- **背景**：武将攻略（357 块 / 45 武将）与配队（组合语料 509 块 / 505 武将对）按历史版本撰写，
  官方调整后是否仍有效此前无人确认。武将语料技能块与卡牌语料已有「索引精化·待复核」判定流，
  本节补齐攻略 / 配队的人工确认层。
- **入口**：知识库维护左栏「语料与索引」下的「武将攻略」「组合语料」两项（原只读内容查看器
  弹窗取消），以及审计横幅 `guide_validity_pending`（攻略语料待判定 N 个武将）/
  `combo_validity_pending`（配队语料待判定 N 对）的「去判定」。三类入口打开同一个判定页，
  入口只决定初始语料类型；其余只读语料与向量索引的内容查看器不变。
- **判定单元与口径**：攻略按武将组（该武将全部块）、配队按武将对（含按曲拆的 `_1..4` 块）。
  **待判定为运行时推导、不落盘**——单元内任一非失效块的相关武将在「基线日期」之后出现官方
  调整即待判定；基线 = 内容基线（攻略块 `as_of` / 配对 `pub_date`，无发布日期取
  `CORPUS_BASE_DATE`=2026-08-28）与最近一次人工判定日期的较晚者。登场「新增」事件不触发
  （与攻略自动过时口径一致，`hero_timeline.adjustments_after`）。判「失效」为终态，之后的调整
  不再触发，只能人工翻案。
- **状态与筛选**：待判定 / 已确认有效（= 非待判定且非失效，含基线后无调整、未经人工确认的
  条目）/ 已失效。默认筛选「全部」，排序待判定在前（最近调整越新越靠前）、其余按名称。
  任意条目（不限于待判定）都可判定。
- **对话框布局**（最小 1160×720，打开时按主窗口大小预置；objectName 复用 `indexRefine*`
  样式钩子，零新增 QSS）：
  - A 总览条：进度条「已判定 x/y」（两份语料合计，无待判定变绿）+ 统计文字
    「待判定 N（攻略 x 个武将 · 配队 y 对）· 已判定 Z」+「下一条待判定 ▸」（可见清单内有
    待判定才显示，环形定位）+ 语料类型切换（武将攻略 / 组合语料，右对齐）。
  - B 清单区（`ValidityListPane`）：搜索框（名称 / 正文关键词，250ms 防抖）+ 武将下拉
    （配队按武将名匹配任一武将）+ 状态筛选（全部 / 待判定 / 已确认有效 / 已失效）；
    3 列表格（名称 / 说明 / 状态），列宽固定。说明列：待判定=「基线 MM-DD · 调整 MM-DD」、
    已判定=「确认|失效 MM-DD」、其余=「基线内无调整」。
  - C 详情区（`ValidityDetailPane`）：条目头（名称 + 状态徽标 + 块数 + 首个 block_id）→
    基线横幅（待判定=基线与最近调整、调整次数；已失效=判定日期与备注；已确认有效=确认日期；
    无调整=基线）→ 判定证据（逐次官方调整：日期·类型·公告标题 + 各技能修改前后的字符级
    差异，复用 `rich_diff`；仅有文字说明时出说明行；限高可滚动）→ 语料正文（攻略逐块
    「章节 + 正文」、配队「来源 / 曲名 + 亮点 / 深解」，附块级判定与自动过时提示）→
    操作行（备注输入（可选）+ 判定有效（唯一 PRIMARY）+ 判定失效（DANGER））。
  - D 底部：仅「关闭」。
- **判定写回**（`corpus_validity_service.judge_validity`）：写单元内全部块的
  `validity={verdict, reviewed_at, note, content_md5}`；失效另写 `is_current="false"` +
  `staleness_reason="人工判定失效(日期)[：备注]"`，有效写 `is_current="true"` 并清除自动过时的
  `staleness_reason` / `staleness_hint`。写前 `snapshot_to_backups`（`data/rag_corpus/backups/`），
  `atomic_write_json(indent=1)`；失败不改内存、弹「判定未写入」。判失效需二次确认；成功后
  重载快照、toast、自动跳到下一条待判定（判定前先记下，重载后定位）。
- **下游效果**：`is_current` 变化的块（失效排除 / 翻案恢复）写盘后即作废进程内 Retriever
  单例（`rag_prompt.reset_retriever`）——按武将召回与关键词兜底路径下次生成即生效；向量检索
  读的是索引内版本戳，需重建向量索引——关闭判定页时若本次有版本戳变化，询问「是否现在重建
  向量索引」，选是走现有重建流程（底部日志实时输出），选否则左栏「向量索引」仍显示待同步。
  仅确认有效而块本就在注入中时，不询问、不作废缓存。
- **重建存活**：`build_guide_corpus.py` 把旧块 `validity` 传入 `stamp_guide_block`（正文指纹
  相同才沿用；沿用后比较基线取 `max(as_of, reviewed_at)`，人工确认过有效的块不再被旧调整自动
  打回过时）；`build_combo_corpus.py` 经 `stamp_combo_block` 给组合块记 `content_md5`（内容
  字段 md5）并沿用旧块判定。正文变化的块判定作废，回到按日期推导的状态。
- **不覆盖**：武将语料技能块与卡牌语料的既有精化流；不联动重新抓取 / 重写；不做批量判定。
- **配套测试**：`tests/test_corpus_validity_service.py` / `tests/test_corpus_validity_dialog.py` /
  `tests/test_hero_timeline.py`（判定绑定与优先级）/ `tests/test_rag_maintenance_panel.py`
  （入口与重建询问）/ `tests/test_audit_service.py`（两类条目）。
