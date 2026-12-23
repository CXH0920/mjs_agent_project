# 元规则确认工作台设计（B2 数据段差异确认 + B3 提案确认 + 失败处理 + 日志模块）

> 适用范围：`src/ui/maintenance/rule_doc_panel.py`、`src/business/rag/rule_doc_service.py`、
> `scripts/sync_rule_stats.py`（增量改造）、`tests/test_rule_doc_panel.py`、`tests/test_rule_doc_service.py`、`tests/test_sync_rule_stats.py`。
> 定位：在既有 A 档（引导/状态建议/明细化）之上，补全「数据段差异」与「提案」的 **UI 端确认 → 脚本落地文档** 闭环。
> 状态：已实施（2026-08-16）。实施中修正一处设计：确认值校验从"禁含竖线"改为"完整表格行 + 列数与 old 一致"（diff 的 new 值本身是完整表格行，天然含竖线）。
> 第二轮改善（已实施）：① 差异表展示列（段/行号/类型/摘要）只读，仅「确认值」列可编辑；② 提案明细操作列 `[查看] [确认]` 并存，`[查看]` 打开 `ProposalDetailDialog`——复用 `rich_diff.py` 的 Git 风格 diff（红删绿增 + 字符级染色，与武将更新确认对话框同款），faq_revise/row_revise 用 `doc_target_line` 取文档当前行作 local 侧、新增类整行绿增，附「文档上下文」页签（`doc_section_context` 定位目标行 ± 附近内容）。
> 第三轮改善（已实施）：数据段差异表新增第 7 列「操作」，每行 `[查看]` 打开 `DiffDetailDialog`——local 侧现场读文档当前行（`doc_line_at`，与 `apply_confirmed` 同一行号定位）、official 侧优先取「确认值」列当前文本；文档当前行与检查时快照不一致时显示警示条（应用会失败预警）；checkpoint 行显示"无自动建议值"说明；附「文档上下文」页签（`doc_context_around` 目标行 ±3 行）。
> 第四轮（2026-12-19，补反馈与闭环，已实施）：① 提案操作列 `[查看] [确认]` 合并为一个「审阅」——`ProposalItemConfirmDialog` 重写为单窗口左右分栏（左：变更原文 / 差异对比 / 文档上下文，右：依据与决定），以回调模式连续审阅，`ProposalDetailDialog` 并入后删除；② 脚本结局不再按「退出码即状态」硬判，改为退出码 + 结局四类（成功 / 提醒 / 失败 / 取消）映射成页签内结果条（`rule_doc/script_feedback.py`），合入脚本补全退出码 3 / 4；③ 分诊起草可取消（日志头部「取消」），脚本期间页签入口置灰；④ 页签标题带「提案工作台（N）」。详见第三节与第四节。
> 第五轮（2026-12-23，交互体验修补，已实施）：数据段差异页去掉三处卡点——① 「刷新状态」不再丢弃差异表里的勾选与确认值（按行身份还原，原先的「刷新后将被丢弃」确认随之取消）；② 统计行右侧加类型筛选（全部 / 仅全自动 / 仅候选 / 仅校验点）与「全选」「全不选」；③ 确认值校验一次报全并定位到第一条出错行；详情弹窗右上角加「打开文档」（用系统默认程序打开规则母本，校验点核对后手改文档的入口）。详见 2.2 与 4.2。
> 第六轮（2026-12-23，重复合入防护，已实施）：合入器此前每次处理全部已通过条目，`.merged` 只是整批副本、合入器不读——先合 3 条、再通过几条合第二次时前 3 条会再写一遍（追加类落重复行，文档校验查不出）。现在两层防护：① 条目落文档后原位记 `merged_at`，之后的合入跳过它；② 追加前查重（FAQ 按裁定列、表格行按整行、小节按标题行），已在文档里就不再追加，原位修订的目标行已是新内容时同样视为已在文档中。界面把已合入条目标「已合入」且不计入按钮数。详见 3.3 与 4.3。

## 一、目标

1. **差异闭环**：候选/全自动差异可在 UI 勾选、修改应用值、一键写文档（`--apply-json`），不再依赖命令行；
2. **提案闭环**：提案条目可在 UI 逐条审阅（上下文 + 可编辑文本）、选状态（通过/修改后通过/驳回），写回提案 JSON，复用现有合入脚本落地；
3. **文档唯一写者原则**：UI 永不直接改 `元规则整理-完整版.md` 文本；UI 产出"确认清单 / 已确认提案 JSON"，写文档由脚本完成（old 匹配 + audit 守门 + 回滚）；
4. **失败可定位可重试**：失败逐条报告、确认状态持久化、重试不丢已确认内容；
5. **日志可回溯**：日志区结论行分级着色（脚本原始输出不变），每次脚本执行落一条 `logs/rule_doc_ops.log` 记录。

---

## 二、B2 数据段差异确认工作台

### 2.1 差异应用策略矩阵

| 类型 | 默认勾选 | 确认值可编辑 | 应用语义 |
|---|---|---|---|
| full 全自动 | ✅ | ✅（默认=脚本 `new` 值，可改） | 一键应用 |
| candidate 候选 | ❌ | ✅（默认=脚本 `new` 值，可改） | 人工勾选确认后才应用 |
| checkpoint 校验点 | ❌ 不可勾选 | ❌（置灰） | 仅提示，无 `new` 值 |

### 2.2 UI 改造（数据段差异页签）

表格 4 列 → 6 列：`应用 | 段 | 行号 | 类型 | 差异摘要 | 确认值`

- 「应用」列：每行 `QCheckBox`（`setCellWidget`；checkpoint 行 `setEnabled(False)`），勾选变化实时刷新统计；
- 「确认值」列：可编辑 `QTableWidgetItem`（默认 = diff 的 `new`；checkpoint 行去 `ItemIsEditable` 且置灰）；
- 新增 `_diff_summary_label`（`specialCardEditMeta` 样式）：`全自动 8 · 候选 17 · 校验点 1 ｜ 已勾选 9 项可应用`；
- 「应用已确认差异」按钮文案 `应用已确认差异（N）`，N=0 时禁用；
- 统计行右侧的工具（2026-12-23）：类型筛选下拉（全部类型 / 仅全自动 / 仅候选 / 仅校验点）只决定哪些行显示，**不改勾选**，统计与「应用」仍按整表计；「全选」「全不选」只动筛选后看得见、可勾选的行（校验点不参与），这类行一个都没有时相应按钮禁用；
- 刷新保留编辑（2026-12-23）：`apply_diff_result` 整表重建前记下各行的（勾选, 确认值），重建后按行身份还原——同一段同一行、同一类型、文档快照（old）未变才算同一处。没改过的确认值不算用户输入：建议值（new）变了就跟新建议走；old 变了说明文档那一行已被改写，按新差异给默认值。
- 保存本次 diffs 到 `self._diffs`（收集 payload 时取 `old/new/section/message`）。

### 2.3 确认数据流

```
[勾选 + 编辑确认值]
   │ _collect_confirmed_rows（UI 校验：空值 / 含竖线 → 拦截）
   ▼
写 scripts/.sync_confirmed_diffs.json
   │ QProcess: sync_rule_stats.py --apply-json <清单>
   ▼
脚本 apply_confirmed：预检全部行（line_no 越界 / 当前行 != old / 确认值含竖线）
   │ 任一失败 → all-or-nothing 整批拒绝，文档零改动
   ▼
全部通过 → 单次写回文档 → append_changelog → refresh_snapshot（默认文档）
   ▼
UI：refresh_diffs() 重跑 --json → 成功行从差异表消失
```

### 2.4 脚本改造（scripts/sync_rule_stats.py）

新增纯函数（可测试）：

```python
def apply_confirmed(confirmed: list[dict], doc_text: str) -> tuple[str, list[dict], list[str]]:
    """按确认清单逐行替换；返回 (新文档文本, applied, errors)。

    预检全部行后再写：任一 hard error（行号越界 / old 不匹配 / 新值含竖线）
    → 整批拒绝（返回原文本 + errors），文档零副作用。
    """
```

新增 CLI 参数 `--apply-json <path>`（读确认清单 JSON 数组，每项含 `section/line_no/old/new/message`）。

**退出码协议**（与 `--json` 哨兵 1 不混用；UI 结论由 `script_feedback.apply_json_result` 渲染为页签内结果条，2026-12-19 更新）：

| 退出码 | 含义 | UI 结果条（语气 · 结论 · 下一步） |
|---|---|---|
| 0 | 全部应用成功 | 成功 · 「已更新数据段」N 处已写入母本 · [重建元规则语料] |
| 1 | 预检失败（常见为文档在检查后被改过），未修改文档 | 失败 · 「未写入：应用失败」（正文写明文档未被改动）· [刷新状态] |
| 2 | 前置失败（清单/文档不可读或格式错） | 失败 · 「未写入：确认清单或文档不可读」· [查看日志] |
| 3 | 文档已写入，但 changelog 或基线快照没写成功（收尾未完成，2026-12-22 补） | 提醒 · 「已更新数据段，但收尾未完成」（无需重新应用）· [重建元规则语料] |

---

## 三、B3 提案确认工作台

### 3.1 UI 改造（提案工作台页签）

明细表 5 列 → 6 列：`提案号 | 类型 | 目标 | 建议文本 | 状态 | 操作`

- 「状态」列中文映射：`pending→待确认 / approved→已确认 / revised→已修订 / rejected→已驳回`；
- 「操作」列每行一个「审阅」按钮（`setCellWidget`，双击行等同）→ 打开审阅窗口（见 3.2；2026-12-19 起原 `[查看] [确认]` 两按钮合并）；
- 新增 `_proposal_summary_label`：`待确认 N · 已确认 N · 已驳回 N`；
- 保存当前提案路径 `self._current_proposal_path`（对话框写回用）；
- 页签内结果条 `_result_bar`：分诊 / 合入结束后留一条结论 + 至多一个「下一步」，直到下一次操作（见 3.5）；页签标题带「提案工作台（N）」（N = 待处理条数；待处理数一变即回写——`ProposalTab.pending_count_changed` → `RuleDocPanel._on_pending_changed`，已检查过时一并重算「下一步建议」，2026-12-22 起；此前只在 `RuleDocPanel.refresh()` 里写，分诊 / 审阅后不点「刷新状态」就一直是旧数字）。

### 3.2 审阅窗口（`ProposalItemConfirmDialog`，2026-12-19 重写）

单窗口左右分栏，取代「只读查看对话框 + 确认对话框」两步：

| 区域 | 内容 |
|---|---|
| 左（证据） | 三页签：**变更原文**（分诊证据：变更类型 / 前后技能文本 / 同武将其他技能 / 属性新旧值）、**差异对比**（Git 风格字符级 diff：faq_revise / row_revise 取文档当前行为 local 侧，新增类整段绿增）、**文档上下文**（落位锚点段落黄底高亮，前后各 6 段） |
| 右（决定） | 类型与落位（目标章节标题）、来源、判定依据、理由（自动换行；过长时限高滚动，不挤压下方的合入文本）；改判区（类型下拉 + 落位输入框，仅 `none` / `revise_manual` / `triage_failed` 三类不落文档的条目显示）；草案文本（可编辑，校验提示）；底部「驳回」「修改后通过」「通过」+「关闭」（`none` 类隐藏「修改后通过」、主按钮为「确认无需变更」，`revise_manual` 类主按钮为「已按建议处理」）；位置标签「第 i / n 条」 |

- 证据页签默认跟随条目类型：需人工修订（`revise_manual`）默认停在「文档上下文」，其余停在「变更原文」；用户手动切过页签后不再自动切。
- **连续审阅**：从点开的行起，把后续仍为 `pending` 且非 `none` 的条目排成队列。`on_decide(status, edited_text, reclassified)` 由页签实现——写回成功返回下一条 `(item, change, (i, n))`、队列审完返回 `None`（关窗）、写盘失败返回 `False`（留在当前条目并可重试）。有下一条时三个决定按钮文案带「并下一条」；Ctrl+Return 触发主按钮。审完回到页签刷新清单并提示「已审阅 N 条：通过 a · 驳回 b」。
- 逐条校验规则不变（表格类文本含竖线 / 修订后通过文本非空等）；非回调模式（`choice()` / `reclassified()`）保留，单条确认可直接复用。

### 3.2 确认对话框（新类 `ProposalItemConfirmDialog`）

布局：只读上下文（提案号 / 类型中文 / 目标位置 / 来源 / 依据 / 理由）+ 可编辑「合入文本」+ 四个动作按钮。

| 按钮 | 写入 status | edited_text |
|---|---|---|
| 通过 | `approved` | 文本未改动 → `None`；改动过 → 当前文本 |
| 修改后通过 | `revised` | 当前文本（**必填非空**，空则拦截） |
| 驳回 | `rejected` | `None` |
| 取消 | 不变 | 不变 |

- 类型中文：`faq_new→新增FAQ / faq_revise→修订FAQ / term_new→新增术语 / row_revise→修订表格行 / section_new→新增小节 / none→无需动文档`；
- 表格类型（faq_new/faq_revise/term_new/row_revise）文本含 `|` → 拦截提示（破坏表格行）。

### 3.3 数据流

```
[确认对话框：审阅 + 改文本 + 选状态]
   │ rds.update_proposal_item(path, item_id, status, edited_text)（原子写）
   ▼
提案 JSON 原位更新（status/edited_text 永久留痕）→ 刷新明细表与统计
   │ [合入已确认提案]（现有按钮，复用 apply_rule_proposal.py）
   ▼
脚本合入 approved/revised（edited_text 优先）→ audit --strict 失败回滚
→ 重建元规则语料 → changelog → 归档 → UI 刷新列表
```

「合入已确认提案」按钮态与清单标签（2026-12-19 增补）：

- 按钮文案带可合入条数「合入已确认提案（N）」，N=0 时禁用（点下去只会空跑一次脚本）；只计 `status=approved/revised` 且会落到文档的条目，`none` / `revise_manual` / `triage_failed` 即使通过也不计（与合入器同口径）；提案为空或损坏降级空态时同样禁用。已合入的条目（`merged_at`，2026-12-23）同样不计——合入完成后按钮回到（0）并禁用。
- 清单（下拉）标签：`CP-…（T 条，已确认 A） · 待处理 N · 已合入`。「待处理」= 总数 − 无需动母本 − 已确认 − 已驳回，为 0 时不显示；「已确认 A」不含已合入的条目（与按钮同口径）；「已合入」取合入器回写的 `.merged` 标记（`rds.list_proposals` 的 `merged` 字段），已合入批次沉底，默认选中位留给未合入批次。
- 确认框写明批次号与条数、「写入前后都会做文档校验，校验不通过会回滚、不改动文档」；所选批次此前合入过时追加说明「已合入的条目不会重复写入，本次只合入新通过的条目」（部分合入后再合入属正常操作，故不禁用）。
- 已合入条目（2026-12-23）：状态列显示「已合入」，汇总条追加「· 已合入 M」。已合入的条目不再参与合入；要改已落文档的内容，另起修订条目（`update_proposal_item` 改状态时保留 `merged_at`）。

疑难登记「新增登记」（2026-12-19 增补）：由两步 `QInputDialog` 串联改为单表单弹窗 `rule_doc/pending_add_dialog.py`（`PendingAddDialog`：疑难描述必填多行 + 涉及技能/卡牌可空）；Esc、关闭、「取消」均为整体取消，描述为空时「登记」禁用。此前第二步点「取消」只取消「涉及」一项，描述照样落盘。

### 3.4 rds 服务层

```python
_VALID_PROPOSAL_STATUSES = {"pending", "approved", "revised", "rejected"}

def update_proposal_item(root, proposal_path, item_id, status, edited_text=None) -> dict:
    """原位更新提案 JSON 中指定条目的 status/edited_text（临时文件 + os.replace 原子写）。

    非法 status / 未知 item_id → ValueError；OSError 由调用方处理（原文件不变）。
    """

def confirmed_diff_path(root: Path) -> Path:
    """B2 确认清单路径（scripts/.sync_confirmed_diffs.json）。"""
```

### 3.5 脚本结局 → 结果条与下一步（2026-12-19 增补）

脚本结束后，结论与至多一个「下一步」留在**发起动作的页签内**（`ScriptResultBar`，`proposal_tab` / `diff_tab` 各一条），直到下一次操作；不再让用户自己去日志里找退出码。映射是纯函数（`rule_doc/script_feedback.py`），口径为「退出码 + 结局四类」：

| 脚本 | 退出码 | 结局 | 结果条（结论 · 下一步） |
|---|---|---|---|
| 分诊起草 `propose_rule_changes` | 0 | 成功 | 不出条（汇总条与提示已在页签内） |
| | 1 | 失败 | 「分诊未执行：没有可用的基线」· 无（先更新一次武将数据） |
| | 3 | 失败 | 「分诊未执行：大模型通道不可用」· [打开 API 配置] |
| | 其他非 0 | 失败 | 「分诊失败」· [查看日志] |
| | 用户取消 | 取消 | 「分诊已取消」（已完成的判定未保留） |
| 合入 `apply_rule_proposal` | 0 | 成功 | 「合入完成」N 项已写入母本 · 无（索引同步由知识库维护页的结果条承接） |
| | 1 | 失败 | 「未合入：条目有误，或合入后校验未过」（正文写明文档未被改动、已回滚）· [查看日志] |
| | 2 | 失败 | 「未合入：前置校验未过」· [去数据段差异] |
| | 3 | 失败 | 「合入后校验未过，且回滚失败」（文档停在已合入状态，须人工核对）· [查看日志] |
| | 4 | 提醒 | 「已合入，但元规则语料重建失败」（无需重新合入）· [重建元规则语料] |
| | 5 | 提醒 | 「已合入，但收尾未完成」（changelog / 「已合入」标记没写成功；本批次请勿再次合入）· [查看日志] |
| 应用差异 `sync_rule_stats --apply-json` | 0 | 成功 | 「已更新数据段」· [重建元规则语料] |
| | 1 | 失败 | 「未写入：应用失败」（正文写明文档未被改动）· [刷新状态] |
| | 2 | 失败 | 「未写入：确认清单或文档不可读」· [查看日志] |
| | 3 | 提醒 | 「已更新数据段，但收尾未完成」（无需重新应用；重建元规则语料会一并刷新基线快照）· [重建元规则语料] |

- 「提醒」只用于「主体完成、留一处要人跟进」（已合入 / 已写入，但语料没建成或 changelog、归档标记、基线快照没写成功）；没合入 / 没写入 / 没生成都按失败渲染，正文写明「文档未被改动」。结果条语气与结局词表（日志结论行、主窗口提示、状态栏胶囊）同口径，同一退出码两处都在：失败码文案表 `GENERATE_FAILURE_NOTES` / `APPLY_FAILURE_NOTES` / `APPLY_JSON_FAILURE_NOTES` 供日志结论行使用；提醒类的日志结论行是「⚠ + 原因」，原因与结果条结论是同一句（合入 `APPLY_NOTICE_NOTES` 按码取句、应用差异 `APPLY_JSON_NOTICE_NOTE`）。
- 脚本未捕获异常崩溃时退出码恒为 1，与「无基线」「未合入已回滚」「未写入」等业务码撞码：界面按输出里的崩溃标记行（`CRASH_MARK`，与 `rag_script_io.install_crash_logger` 打出的那一行对账）识别，一律按失败收尾并提示先按执行日志确认母本状态，不套业务码的文案——分诊崩溃不报「没有可用的基线」，同步崩溃不按「检测到差异」去解析上一轮的旧报告（2026-12-22 起）。
- 没有可用的 API 档案时点「分诊并起草」：不启动脚本、不弹询问框，页签内直接落与退出码 3 相同的结果条「分诊未执行：大模型通道不可用 · [打开 API 配置]」（2026-12-19 起；此前是询问框问是否打开配置）。
- 下一步分两类执行：页签内能做的（打开 API 配置、切到数据段差异、刷新状态）自己处理；需要知识库维护页能力的（同步向量索引、重建元规则语料、展开日志）经 `RuleDocPanel.host_action_requested(str)` 交宿主执行。
- 启动失败（`FAILED_TO_START_EXIT_CODE`）一律「✘ 任务启动失败，请查看日志」。
- 脚本执行期间两个页签 `set_busy(True)` 置灰脚本入口（应用差异在跑时应用按钮显示「应用中…」），结束后恢复。

---

## 四、失败处理细节

### 4.1 总原则

1. **文档绝不半更新**：批量改文档先全量预检，任一硬错误整批拒绝（all-or-nothing），与提案合入"errors 非空则不写回"一致；
2. **失败可定位可重试**：逐条报告（段/行号/原因），确认状态持久化（提案 JSON / 确认清单），修复后重试不丢内容；
3. **退出码是结果类型的载体**（2026-12-19 修订）：脚本按结局返回不同的退出码，UI 再结合「是否点了取消」判成四种结局（成功 / 提醒 / 失败 / 取消）渲染结论；退出码本身不面向用户展示，只留在执行记录与 `rule_doc_ops.log`。各脚本取值见 2.4 / 3.5 / 4.3；
4. **UI 校验前置**：能在 UI 拦住的（空值、竖线）不进脚本。

### 4.2 B2 失败场景全表

**阶段 0 UI 校验**（不启动进程）：

| 场景 | 检测 | 处理 |
|---|---|---|
| 未勾选任何行 | 按钮禁用 | 无法触发 |
| 确认值为空 | 收集时校验 | `QMessageBox` 一次列出全部出错行（文档行号 + 原因），中止；恢复「全部类型」筛选并选中、滚到第一条出错行（2026-12-23，此前遇第一条就停、行号还是表格序号） |
| 确认值含 `\|` | 收集时校验 | 同上，提示"将破坏表格行"，中止 |
| 勾选 checkpoint | checkbox 置灰 | 无法触发 |

**阶段 1 清单写入**：

| 场景 | 检测 | 处理 |
|---|---|---|
| 路径不可写/磁盘满 | UI 捕获 OSError | `QMessageBox.critical` + 日志 ✘，不启动进程 |
| 清单损坏/缺失 | 脚本读失败 | 退出码 2，stderr 打印 → UI ✘ 前置失败 |

**阶段 2 脚本预检与应用**（all-or-nothing）：

| 场景 | 检测 | 处理 |
|---|---|---|
| line_no 越界/行不存在 | 定位失败 | errors（附请求行号），整批拒绝 |
| 当前行 ≠ old（文档被其他途径改过） | old 精确匹配 | errors（附当前行前 40 字符），整批拒绝——防错位替换 |
| 确认值含 `\|` | 应用前校验 | errors，整批拒绝 |
| 文档读取失败/编码错 | 顶层异常 | 整批拒绝，退出码 2 |
| 预检全通过 | — | 内存构建新文档 → 单次 write |

**幂等与重试**：失败后文档未变 → 刷新差异表（失败行仍在，勾选与确认值按行身份保留，不必重勾——2026-12-23）→ 核对 old 提示 → 改值后重试。成功行应用后从表消失，不会重复应用。

### 4.3 B3 失败场景全表

**确认对话框**：

| 场景 | 检测 | 处理 |
|---|---|---|
| 修改后通过但文本为空 | 对话框内校验 | 弹提示，拦截提交 |
| 表格类型文本含 `\|` | 对话框内校验 | 弹提示，拦截 |
| 写回 JSON 失败 | update_proposal_item 抛 OSError | `QMessageBox.critical` + 日志 ✘，对话框不关闭可重试 |

**写回（rds.update_proposal_item）**：原子写（临时文件 + os.replace），异常时原 JSON 不变；合入进程运行中确认按钮禁用（复用"正在执行"），不做文件锁。

**合入阶段**（复用现有 apply_rule_proposal.py；2026-12-19 补全退出码 2 / 3 / 4，2026-12-22 补 5）：

| 场景 | 脚本行为 | UI 反馈 | 恢复路径 |
|---|---|---|---|
| 无 approved/revised 项 | 退出 0，"无可合入" | ✔ 无可合入的已确认项 | 去审阅 |
| 前置校验未过（母本有与提案无关的既有问题，常见为数据段漂移） | 不写入，退出 2 | ✘ 未合入：前置校验未过 · [去数据段差异] | 先处理既有问题再合入 |
| 单项合入错误 | errors → 退出 1，未写回 | ✘ 未合入：条目有误 · [查看日志] | 提案未动，改后重试 |
| 写入后 audit --strict 失败，文档自动回滚 | 退出 1 | ✘ 未合入：合入后校验未过（文档未被改动） | 修文档/提案后重试 |
| 回滚本身写入失败 | 退出 3，文档停在已合入状态 | ✘ 合入后校验未过，且回滚失败 · [查看日志] | **立即人工核对母本** |
| 文档已合入，元规则语料重建失败 | 变更记录与 `.merged` 标记已落盘，退出 4 | ⚠ 已合入，但元规则语料重建失败 · [重建元规则语料] | 重建元规则语料后同步向量索引；**不要重新合入** |
| 文档已合入，但 changelog 或 `.merged` 标记写失败 | 退出 5（语料重建同时失败也按 5，两处原因都写进输出） | ⚠ 已合入，但收尾未完成 · [查看日志] | **本批次请勿再次合入**（条目标记没落盘；再点一次不会落重复行——查重兜底，只会把标记补齐）；明细见执行日志 |
| 全部条目的内容早已在母本里（同文草案 / 条目标记机制上线前合入过的批次） | 母本未动，不跑校验与语料重建，只补条目与整批的「已合入」标记，退出 0 | ✔ 无需写入（N 条已在文档中，已标记为已合入） | 无 |
| 成功 | 退出 0 → changelog + 归档 | ✔ 合入完成 N 项（另有已在文档中的条目时写明「未重复写入」） | 同步向量索引（维护页结果条） |

> 条目「已合入」标记、变更记录与整批归档先于语料重建落盘：语料失败后本次落文档的条目已标
> `merged_at`，再次合入只写新通过的条目（2026-12-23 起；此前 `.merged` 只是整批副本、合入器不读）。
> 这两步写失败不再让脚本崩掉：崩溃的退出码 1 会被界面报成「已回滚」，故改为退出 5。

---

## 五、日志模块设计

### 5.1 现状与痛点

| 现状 | 痛点 |
|---|---|
| 日志区纯文本混排 | 一眼分不清成功失败 |
| UI 生成行无时间戳 | 无法回溯 |
| 日志只在内存 | 排查无据可查 |
| `_last_output()` 依赖日志区全文 | 改造必须保持纯文本可读 |

### 5.2 行分类标记（`_append_marked`）

| 标记 | 含义 | 色 |
|---|---|---|
| `$ python …` | 命令回显 | 默认 |
| （无前缀） | 脚本 stdout/stderr 原样 | 默认 |
| `✔ …` | 成功结论 | 绿 |
| `⚠ …` | 完成但需留意 / 哨兵 / 警告 | 橙 |
| `✘ …` | 失败结论 | 红 |
| `⊘ …` | 已取消（2026-12-19） | 灰蓝 |

- 结论行文案由 `maintenance_task_state.MaintenanceTaskState.conclusion_text` / `RuleDocPanel._on_finished` 统一给出（2026-12-19），不再出现「退出码 N」；
- 实现：`QPlainTextEdit.appendHtml` + `html.escape`（防脚本输出注入），脚本原始输出仍走 `appendPlainText`；
- `toPlainText()` 不受影响 → `_last_output()` 解析兼容零破坏；
- 追加后 `ensureCursorVisible()` 自动滚底；
- 失败明细（`·` 前缀）由脚本输出原样呈现，不做二次提取。

### 5.3 执行记录持久化（logs/rule_doc_ops.log）

每次脚本执行落一条（命令 / 退出码 / 结论）：

```
2026-08-16 09:18:17 [INFO] sync_rule_stats.py --json → exit=1 ⚠ 执行完成（哨兵：检测到差异）
2026-08-16 09:18:40 [INFO] sync_rule_stats.py --apply-json → exit=0 ✔ 执行完成
```

- 模块级 logger `logging.getLogger("rule_doc_ops")`（`propagate=False`，独立文件不混入 app.log）；
- `RotatingFileHandler`（10MB × 5 备份，仿 `logging_config.py` 的 `_MANAGED_HANDLER_ATTR` 防重复注册），路径 `root/logs/rule_doc_ops.log`（root 变化时换 handler）；
- `_on_finished` 统一出口写记录（记录 `self._last_command`），不散落；handler 注册与落笔两个函数 2026-12-19 下沉 `src/ui/maintenance/rule_doc_ops_log.py`（`ensure_ops_handler` / `log_operation`），`rule_doc_panel` 行数预算内只留调用；
- UI 内部异常仍走现有 `logging`（app.log）——职责分离：**rule_doc_ops = 用户操作轨迹，app.log = 内部异常**。

### 5.4 不做的事

- 不做日志级别过滤器 UI / 搜索 / 错误面板（当前量级不需要）；
- 不给脚本输出加时间戳（破坏现有 `parse_audit_output` 等解析）；
- 不做执行超时强杀（脚本秒级完成）；例外是分诊起草（逐条调用大模型，可达数分钟）——不设 UI 超时，改为可取消：知识库维护页日志头部「取消」按钮，每次确认后终止进程树（2026-12-19）。

---

## 六、测试计划（失败路径优先）

**脚本层（tests/test_sync_rule_stats.py）**
- `apply_confirmed`：全部成功 / 单行 old 不匹配整批拒绝且文档不变 / line_no 越界 / 确认值含 `|` / 部分失败计数；
- CLI `--apply-json`：清单缺失 → 退出 2；混合结果 → 退出 1；成功 → 0 且 changelog 追加（subprocess 或 main 注入）；母本写入后 changelog / 基线快照写失败 → 退出 3，且 changelog 失败不挡快照刷新。

**服务层（tests/test_rule_doc_service.py）**
- `update_proposal_item`：四状态写回 / 原子写（异常时原文件不变）/ 非法 status、未知 item_id 拒绝；
- `confirmed_diff_path` 路径正确。

**UI 层（tests/test_rule_doc_panel.py）**
- diff 表 6 列渲染（full 默认勾选、checkpoint 置灰不可勾、确认值默认 new）；
- `_collect_confirmed_rows`：payload 字段正确 / 空值、竖线拦截（返回 None）；
- 重复合入防护（2026-12-23）：同一批次再合一次零写入、部分合入后只写新通过的条目、同文草案只落一行、内容早已在文档里的条目（含原位修订类）记为已在文档中而不报错、全部已在文档中时母本不动只补标记；界面把已合入条目标「已合入」且不计入按钮数。
- 差异页交互（2026-12-23）：刷新整表重建后勾选与确认值按行身份保留（未改值跟新建议、快照变了回默认）、带着编辑刷新不弹确认；类型筛选只藏行不改勾选、全选 / 全不选只动可见可勾选的行；校验一次报全并定位出错行；详情弹窗「打开文档」走系统默认程序、无关联程序时提示里给出路径。
- proposal 表 6 列 + 状态中文 + 统计标签；
- 确认流程：直接调 `rds.update_proposal_item` + 刷新断言 JSON 变化；
- `_append_marked` 后 `toPlainText()` 仍含纯文本（兼容 `_last_output`）；
- `_on_finished` 落 rule_doc_ops 记录（tmp root 注入验证文件存在且含结论）。

**结局反馈与审阅窗口（2026-12-19 增补）**
- `tests/test_rule_doc_script_feedback.py`：分诊失败码文案表、下一步建议优先级、合入五类结局各自的结果条、提醒码不按失败；
- `tests/test_script_result_bar.py`：结果条显隐与「下一步」意图键上报；
- `tests/test_rule_doc_panel.py` 扩展：结果条下一步在页签内处理或经 `host_action_requested` 上行、合入五类结局、页签忙碌态、审阅窗口三页签与默认页、连续审阅推进到队列末尾、Ctrl+Return 触发主按钮、审阅会话写回与汇总提示。

---

## 七、实施顺序

1. **脚本层**：`sync_rule_stats.py` 新增 `apply_confirmed` + `--apply-json` + 脚本测试（无 UI 依赖，风险最低）；
2. **服务层**：`rds.confirmed_diff_path` + `rds.update_proposal_item` + 服务测试；
3. **UI 层 diff tab**：6 列表格 / 勾选统计 / 应用按钮 / payload 构造 / 退出码结论映射（`failure_codes`）；
4. **UI 层 proposal tab**：6 列表格 / 状态中文 / 统计 / `ProposalItemConfirmDialog`；
5. **日志模块**：`_append_marked` 着色 + rule_doc_ops 记录；
6. **集成冒烟**：临时项目勾选差异应用 → 文档实际变化；提案确认 → 合入链路走通。

## 八、相关文件

- `src/ui/maintenance/rule_doc_panel.py`
- `src/ui/maintenance/rule_doc/pending_add_dialog.py`（疑难登记新增表单，2026-12-19）
- `src/ui/maintenance/rule_doc/proposal_confirm_dialog.py` / `proposal_evidence.py`（审阅窗口与证据渲染，2026-12-19 重写）
- `src/ui/maintenance/rule_doc/script_feedback.py`（脚本结局 → 结果条映射，2026-12-19）
- `src/ui/maintenance/script_result_bar.py` / `maintenance_task_state.py` / `rule_doc_ops_log.py`（结果条控件、任务状态中枢、执行轨迹日志）
- `src/business/rag/rule_doc_service.py`
- `scripts/sync_rule_stats.py`
- `tests/test_sync_rule_stats.py`、`tests/test_rule_doc_service.py`、`tests/test_rule_doc_panel.py`
- `docs/design/rag_maintenance_ui_layout.md`（前置：A 档 + B1 已实施）
