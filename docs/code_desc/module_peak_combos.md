# 模块：巅峰赛与实战配队

> 对应目录：`src/ui/match/peak_*` + `src/ui/match/match_lineup_state.py` + `src/ui/match/match_analysis_view.py` + `src/ui/match/match_guide_panel.py` + `src/business/analysis/peak_ban_advice.py` + `src/business/analysis/win_rate_ranking.py` + `src/business/analysis/match_analysis_service.py` + `src/business/recognition/peak_select_watcher.py` + `src/data/combo_*` + `src/data/peak_win_rate_repository.py` + `src/ocr/card_grid_detector.py` + `src/ui/data_admin/combos_import_dialog.py` + `src/scripts/import_combos.py`
> 职责：巅峰赛（2v2 模式）选将实时识别循环（会话世代校验、容差签名去重、标准轮询互斥持有、参考几何漂移抑制与漏检扣帧）、禁选建议象限判定、胜率名次单一事实源、卡牌网格检测、实战配队（combos）数据管理与座次解析、配队异步导入、对局攻略阵容状态与离线分析渲染、胜率榜按对局链路区分（2v2 / 巅峰赛）
> 文档日期：2026-12-23（基线 `cfa4453`）
> 测试规模：194 个含 `test_*` 函数的测试文件 / 2397 个 test_* 函数（2026-10-11 基线为 145 / 1626）

---

## 一、模块职责

巅峰赛（2v2 模式）与标准选将页共用同一套截图 OCR 基础设施，但牌面布局截然不同：标准选将是固定 8 个 ROI，而 2v2 牌面先发 14 张 → 双方同时禁选 3 名（可撞车）后剩余 8~11 张 → 卡牌按行重排（7+7 / 5+5 / 4+5 等），不能沿用固定 ROI。因此本模块在 `src/ocr/card_grid_detector.py` 中引入**内容驱动**的卡位检测：从整页截图定位剩余候选武将卡牌 bbox，再派生名条 ROI 交给通用 OcrWorker。

巅峰赛选将完整链路：`card_grid_detector`（卡位检测）→ `PeakSelectWatcher`（识别循环）→ `peak_ban_advice`（象限判定）→ `PeakHeroCard`（卡片渲染）→ `ComboManager`/`combo_seats`（配队匹配与座次）。识别循环与标准轮询并存但互斥，采用**会话制挂起**：点击「开始识别」即挂起 `hero_selection` / `match_guide` 两个标准任务（并清除二者冷却、作废在途轮询），牌面出现期间每拍幂等重挂；`hero_selection` 整个识别会话保持挂起（手动停止识别才恢复原状态），`match_guide` 牌面出现期间挂起、牌面自动退出时保持挂起并另发 `board_exited` 信号，衔接激活对局攻略轮询由主窗口转交 `PollCoordinator.handle_peak_exit` 统一负责（任务状态的写者收敛一处）。

候选面板持续刷新受三处机制治理：**牌面签名**量化步长取位置 8px / 尺寸 16px，覆盖候选阶段卡面 idle 浮动动画实测漂移（纵向 ±3~4px、剪影尺寸 ±5px）的 2 倍，避免逐拍误判新牌面；真实换牌表现为卡数变化或整排重排（位移 ≥ 一个卡位宽），远超步长不会漏。**人工确认**逐拍做内容验证（`refresh_resolutions`）而非清空：确认跟着武将走而不是槽位走，单拍闭包缺名进宽限不丢确认，读数原文指纹兜底稳定错读的牌，连续多拍验证不到才淘汰。**过场坏帧拦截**（036d0ae）：选将/禁选期真实池子单调不增，新拍卡数严格高于上一发布拍即判疑似过场坏帧（2026-10-09 场景切换期 raw 截图返回旧 9 张帧致面板候选 8→9→8 跳变），扣住待复核不发布，紧邻下一拍签名原样复现才补发布。**确认残留治理**（48b0f99）：停止识别与牌面自动退出时同步清空确认表/读数指纹/失验计数/禁将基线/牌面板引用（P0-1 起三处会话边界统一走 `_clear_session_state()`），杜绝跨牌面槽位号污染；图片导入前经 `verified_resolutions_for_import()` 校验旧确认（同一套定位语义但一次性快照不宽限，无法定位的旧确认立即丢弃）；`confirm_pending()` 增加牌面在位守卫，无在识别中的牌面时拒绝确认；面板侧同名槽位显性告警（不再静默去重），会话结束摘除待确认行防误点。

本模块同时承载**对局攻略**（2v2 标准选将后的离线分析）：`LineupState` 维护四名武将的敌我确认与主将选择状态（纯逻辑无 Qt），`MatchAnalysisView` 将已确认阵容的分析结果渲染为四个攻略页。`MatchGuidePanel` 提供胜率榜模式切换（`WIN_RATE_MODE_2V2` / `WIN_RATE_MODE_PEAK`），按对局来源区分 2v2 标准选将链路与巅峰赛选将链路的数据源——选将推荐命中进对局用 2v2 榜，巅峰赛牌面退出衔接进对局用巅峰赛榜。`ComboManager` 供巅峰赛候选池匹配与对局攻略共享使用。

禁选建议采用双维度象限判定（出场热度 × 胜率强度），仅强势象限出标签：

- **Ban 位首选** — 强势冷门（胜率 ≥ 50% 且出场排名 > 50），BPI 权重 1000
- **热门强将** — 版本热门强将（胜率 ≥ 50% 且出场排名 ≤ 50），BPI 权重 500
- 弱势象限不打标签；任一维度缺失也不打标签

实战配队数据由 `ComboManager` 管理：外部工具导出 JSON → 异步导入合并（手工记录 `manual=True` 同 key 冲突优先保留，逻辑删除记录 `deleted=True` 无条件保留并屏蔽同 key 源记录）→ 落盘按 `(-rating, hero1_id, hero2_id)` 稳定排序（物理行序与武将名解绑，消除 combos.json 名序抖动）→ 巅峰赛候选池中按 rating 匹配并显示。

---

## 二、文件结构

```
src/data/
  ├── combo_manager.py                  # ComboManager — Combo 数据 CRUD + 手工记录管理 + 逻辑删除/恢复 + 稳定排序落盘
  ├── combo_seats.py                    # parse_seats() / format_seats() — 从 note 文本解析双方武将座次
  └── peak_win_rate_repository.py       # 巅峰赛专属胜率/出场排行 CSV 读取（独立于 2v2）

src/ocr/
  └── card_grid_detector.py             # detect_selection_cards() / derive_name_rois() — 内容驱动卡位检测

src/business/
  ├── analysis/peak_ban_advice.py       # evaluate_peak_ban_advice() / derive_win_rate_ranks() — 双维度象限判定
  ├── recognition/peak_select_watcher.py # PeakSelectWatcher / parse_pool() / board_signature() — 识别循环
  └── maintenance/combo_import_service.py # run_import() — 实战配队导入合并（CLI 与 UI 共用；hero_ids 按武将导入只增改不删除）

src/ui/match/
  ├── peak_select_panel.py              # PeakSelectPanel — 巅峰赛选将工作台（is_recognizing 消费端守卫）
  ├── peak_hero_card.py                 # PeakHeroCard — 候选武将卡片
  ├── match_lineup_state.py             # LineupState — 对局攻略阵容纯状态与确认规则
  ├── match_analysis_view.py            # MatchAnalysisView — 对局攻略四页分析渲染
  └── match_guide_panel.py              # MatchGuidePanel — 对局攻略面板（胜率榜模式 WIN_RATE_MODE_2V2 / WIN_RATE_MODE_PEAK）

src/ui/data_admin/
  └── combos_import_dialog.py           # CombosImportDialog — 异步导入对话框（QThread 后台执行；全量 / 按武将双页签）

src/scripts/
  └── import_combos.py                  # main() — 实战配队导入 CLI 入口（共用 run_import）

数据（data/，仅列本模块链路上读取的）：
  ├── combos.json                       # 实战配队（ComboManager 读写，落盘稳定排序，本机同步快照 1827 条）
  ├── 巅峰赛胜率排行.csv                # 列头 排名,武将,胜率（本机同步快照 187 条）→ load_peak_win_rates()
  └── 巅峰赛出场排行.csv                # 列头 排名,武将（本机同步快照 187 条）→ load_peak_pick_ranks()
```

---

## 三、核心逻辑

### 3.1 卡位检测（card_grid_detector.py）

2v2 模式牌面在禁选前 14 张、候选期 8~11 张，且行内数量可变化。固定 ROI 不适用，改为**内容驱动**：

1. 全图 HSV 转掩码：背景为低饱和宣纸（S≈8 / V≈230），卡面立绘远超对比阈值 → `S>90 或 V<90` 掩码
2. 闭运算核 = 5~7px（1440p 基准 5px，自适应缩放，下限 `CLOSE_KERNEL_MIN=3`），避免上下两行 bbox 粘连（等待期两行间隙仅 0~3px，核 ≥9 会把两行粘成整块）
3. 连通域过滤：面积 > 0.55% 全图像素（`AREA_MIN_RATIO=0.0055`）、宽度落在 [0.086, 0.115]×图宽、高度 [0.215, 0.245]×图高、宽高比 [0.60, 0.95]、位于卡片区 [0.12, 0.88]×[0.16, 0.67] 比例范围（排除顶部序章图标、底部席位标签与进度条）
4. 行聚类 + 行内 x 排序 → 行优先返回 bbox 列表（以半卡高为聚类阈值，避免绝对桶边界受 y 方向数像素抖动影响）
5. 卡数不在 [8, 14]（`CARD_COUNT_RANGE`）内时返回 None，语义对齐轮询的 `healthy_no_match`

**名条 ROI 派生**（`derive_name_rois`）：以卡 bbox 左缘锚定，名条位置 [x+0.06w, y+0.15h, 0.30w, 0.38h]。纵向实测（多张卡标定）：阵营徽章 0~13%、名字 17%~49%（三字名起点更高）、等级数字 55~64%、费用角标 80~95%，故取 15%~53% 避开徽章与数字污染。

参数均为相对比例（基准 2560×1440 实测），分辨率变化时自适应。

**参考几何与漂移抑制**（8020da8 新增）：上述五步产出的是逐拍独立检测的结果，而候选阶段卡面有 idle 浮动动画（纵向 ±3~4px、剪影尺寸 ±5px），逐拍像素抖动会被当作布局变化，直接导致面板跳变。2026-10-23 基线在检测链路中补入参考几何归一：

- **参考几何**：以参考图为基准取中位 `ref_w` / `ref_h`，`_split_rows_by_gap()` 按垂直间距划分行（而非绝对桶边界），避免行划分受 y 方向数像素抖动影响。
- **主路径归一 `_normalize_card(mask, box, ref_w, rows)`**：把每张候选框归一到同一参考系，抑制逐拍漂移。这是消除面板跳变的核心步骤。
- **宽度修正 `_refit_card_width(min_run_ratio=0.8)`**：淡色立绘会把卡体列截短，`REFIT_TRUSTED_MIN_RATIO = 0.8` 是卡体段可信下限（占参考卡宽）；宽度越窗时仅 debug 留痕，不吞证据。
- **排布合理性校验 `layout_is_plausible(cards)` / `board_row_sizes(cards)`**：校验行列排布是否符合预期（返回 None 表示排布不成立），不合规则不发布——防止漏检被伪装成合法的小卡数牌面。

**漏检补齐**（62c5c23，`peak_select_watcher._restore_missing_cards(cards)`）：真实禁将/选走会让剩余卡整排重排（位移 ≥ 半个卡距 276/2），所以"存活卡原位对应"可判定为本拍漏检而非真变少——`_is_subset_in_place()` 成立时按上一拍已发布卡位 `self._last_cards` 补齐，补齐后本拍签名与上一拍一致，走 unchanged 短路，面板既不掉张也不多跑一次 OCR（2026-10-12 11→9 事故）。无重排的"真消失"与漏检在几何上不可区分，此处按漏检处理并留日志——游戏实测排布总会重排（8/9/10/11 卡局实测排布分别为 4+4 / 4+5 / 5+5 / 5+6）。

**转场治理**（62c5c23）：`BOARD_EXIT_TICKS` 由 2 调整为 **4**——牌面退出需连续 4 拍缺席才判定退出，与过场坏帧扣住一拍复核配合，避免场景切换期把过场帧误判为对局结束。

### 3.2 巅峰赛识别循环（PeakSelectWatcher）

`PeakSelectWatcher` 是独立 QObject，与标准轮询并存：

```
Tick（每 1.5s，POLL_INTERVAL_MS=1500）
  └─ _thread_lock 非阻塞获取失败 → 跳过本轮（上一拍截图+OCR 尚未完成）
  └─ _do_work() 后台线程（session = 会话世代快照 SessionGuard.current()）
      ├─ CaptureService.capture_for_poll() 截图
      ├─ [_state_lock] 世代过期（SessionGuard.is_current 为假）→ 停止/重启后的旧拍直接放弃（不检测、不清理、不发布）
      ├─ detect_selection_cards(frame) 卡位检测（内部经参考几何归一 + layout_is_plausible 排布校验）
       │   └─ _restore_missing_cards(cards) 漏检补齐（存活卡原位一致时按上一拍卡位补全）
       │   └─ layout_is_plausible(cards) 为假 → 按缺席处理
      │   └─ None → _handle_board_absent(session) → miss_ticks++ → BOARD_EXIT_TICKS=4 后 _clear_session_state(keep_miss_ticks=True)（缺席同时作废扣住的 _deferred_board），match_guide 保持挂起并发 board_exited（衔接激活归 PollCoordinator.handle_peak_exit）
      ├─ 检出牌面 → [_state_lock] miss_ticks 归零 + _suspend_standard_tasks()（幂等重挂）
      │   └─ 重挂发生在签名 unchanged 短路之前：签名未变的拍也会重新挂起，
      │      覆盖 ADB 重连 start_poll 等外部重新激活标准任务的场景
      ├─ board_signature(cards) 生成原始 bbox 元组签名
      │   └─ board_signature_equal(signature, self._signature) → 逐卡容差判等（位置 ±8px / 尺寸 ±16px）
      │   └─ == 上次（_state_lock 内读）→ 牌面未变化，沿用结果 return；扣住的 _deferred_board 在此复现即补发布
      ├─ 新牌面 → [_state_lock] refresh_resolutions() 逐拍验证人工确认存续
      ├─ _recognize_board(image, cards)
      │   └─ 提交 OcrTask 到 OcrWorker，模板名 peak_board（独立页名，不与选将轮询混淆）
      │   └─ OCR_WAIT_TIMEOUT_SECONDS=15 超时保护
      │   └─ 失败 → [_state_lock]（世代校验后）清签名 _signature=None，下一拍强制重试
      └─ 发布决策（_state_lock 内，与写签名同临界区）→ card_count > 上一发布拍卡数 → 扣进 _deferred_board 不发布（疑似过场坏帧）；否则 _publish_pool() → parse_pool() → PoolSnapshot → pool_updated 信号
```

**会话持有加固**（93b54ad）：`start()` 对 `hero_selection` 调用 `ocr_service.set_task_hold(True)`，会话期间任务不得被任何入口激活（ADB 重连 start_poll、手动激活等在源头即被拒）；`stop()` 先解除持有再恢复任务（顺序反了恢复激活会被自己的持有拒绝）。`match_guide` 不加持有，仅牌面出现期间挂起、自动退出时保持挂起（衔接激活归 PollCoordinator）。消费端守卫：`PeakSelectPanel.is_recognizing()` 供主窗口丢弃会话期间泄漏的选将轮询结果。

**会话世代校验**：`SessionGuard`（`src/business/recognition/session_guard.py`，P0-1 收口）在 `start()` / `stop()` 各于状态锁内 `begin()` 开新世代一次；在途识别拍在截图完成后、挂起前、OCR 失败清签名前、写签名/验证确认/发布前四处校验世代，过期旧拍直接放弃。这消除了「停止识别瞬间在途旧拍反向重新挂起标准任务」「旧签名写回新会话」「停止后面板仍被旧快照刷新」三类竞态；缺席计数自增同步移入锁内，消除非原子更新。三处会话边界（`start()` / `stop()` / 牌面退出）统一走 `_clear_session_state(*, keep_signature=False, keep_miss_ticks=False)` 清空牌面上下文（`_signature` / `_ban_names` / `_resolutions` / `_resolution_raws` / `_stale_rounds` / `_last_board` / `_deferred_board` / `_miss_ticks`），新增会话字段只改一处；keep_* 为各边界既有豁免——stop 保留签名与缺席计数（停止后无拍运行，保留无差异），牌面退出保缺席计数连续（keep_miss_ticks=True，缺席计数需继续累加以精确等于判定退出）。

**并发安全**：`_thread_lock` 仅保证识别拍单飞；`_state_lock` 串行化 GUI 线程（start / confirm_pending）、识别线程与图片导入线程对 `_session_guard` / `_miss_ticks` / `_signature` / `_ban_names` / `_resolutions` / `_resolution_raws` / `_stale_rounds` / `_last_board` / `_deferred_board` 的读写。锁内只做纯内存读写，不发 IO、不 emit 信号（`pool_updated` 在锁外发出）。

`PoolSnapshot` 数据类：
- `card_count`: 当前牌面卡牌数
- `names`: 已确认武将名
- `pending`: 待确认槽位
- `stage`: "ban"（≥12 张，`_BAN_PHASE_MIN_CARDS=12`）或 "pick"（8~11 张）
- `overlap`: 候选阶段双方撞车数（池大小 − 8）
- `banned`: 相对禁选期已确认名单的差集

**人工确认**：`confirm_pending(slot, name)` 把确认名与该槽读数原文指纹一并写入 `_resolutions` / `_resolution_raws` 后立即用 `_last_board` 重发快照。**牌面在位守卫**（48b0f99）：无在识别中的牌面（`_last_board is None`）时拒绝确认并提示"牌面已不在识别中，确认未生效"——槽位号是跨牌面不稳定键（选将板与禁将板同槽位并非同一张牌），退出/停止后残留的待确认行被误点会污染后续识别与图片导入。`parse_pool` 中人工确认优先于一切自动结论：确认落定后即使本拍候选闭包缺名（读数抖动）或自动决胜出别的猜测结论（`multi_similarity` 等），也按人工结果展示，杜绝「用户选完被自动结果顶掉/拍一更新又弹回待确认」。确认的过期由 `refresh_resolutions()` 逐拍内容验证负责：确认名仍在本槽候选闭包、或确认时的读数原文在本槽复现（稳定错读的确认名可能永远不在候选闭包，原文指纹是其内容锚点）、或确认名/读数在其它槽位唯一命中（牌面重排迁移），三者满足其一即视为仍是同一张牌；闭包同时命中多个已确认名的歧义槽不猜测归属。验证不过的确认原槽保留进宽限（`_stale_rounds` 计数），宽限期内展示回退为该槽识别结果，连续 `_STALE_MISS_LIMIT=3` 拍仍未验证才丢弃——浮动动画导致的单拍闭包缺名不再把确认打回待确认。

**过场坏帧扣住复核（036d0ae 新增）**：`_deferred_board`（元组 `(签名, OCR 结果, 卡数)`）记录扣住待复核的牌面，发布决策在写签名/验证确认的同一状态锁临界区内完成：新拍卡数严格高于上一发布拍（`card_count > self._last_board[1]`）即扣住不发布——选将/禁选期真实池子单调不增，回升只可能是过场坏帧（模拟器 raw 截图在场景切换期返回旧帧/撕裂帧，2026-10-09 桑弘羊事故：已被选走后一帧旧 9 张画面使面板候选 8→9→8 跳变）。紧邻下一拍签名原样复现（unchanged 短路）即确认非单拍坏帧并补发布；签名不同（真实牌面回归）则丢弃扣住牌面并记 INFO 日志；牌面缺席拍即作废扣住状态（复核窗口只认紧邻下一拍，坏帧隔拍重现必须重新扣住，无法借过场闪烁获得确认）；`_clear_session_state()` 同步清理该字段，扣住状态不跨会话存活。卡数下降路径（含禁选→候选 14→9 过渡）与同数重排照常立即发布，行为不变。

**白名单确认（9ca1b91 新增）**：`peak_select_watcher` 集成白名单确认机制——未决错法经 `pending_stats.record_pending()` 频次记录，人工确认答案经 `record_confirmation()` 收集，用户层白名单（`data/ocr_confusion_overrides.json`）在确认优先于自动结论的验证链路中作为候选来源，避免已知错法反复弹回待确认。

**图片导入**：`recognize_image_file()` 在独立锁（`_import_lock`）下执行，不影响循环签名与标准任务挂起状态（不写 `_signature`、不校验会话世代）。**导入前校验旧确认**（48b0f99）：`verified_resolutions_for_import()` 与实时循环的逐拍验证共用定位语义（名在闭包 / 原文复现 / 唯一迁移），但导入是一次性快照、没有后续拍可宽限——无法定位的旧确认立即丢弃，并提示"图片识别完成（N 条旧人工确认与该牌面不符，已丢弃）"或"图片识别完成（N 条旧人工确认已按牌面重新定位）"。这修复了槽位号跨牌面不稳定导致的旧确认污染（2026-09-30 卓文君事故：选将板确认的孙尚香被禁将板的卓文君顶掉）。

**与三板块流程的衔接**（选将推荐 / 巅峰赛 / 对局攻略共用统一 OCR 队列与标准轮询任务）：标准轮询在提速后由「单次触发 + 完成后重排」改为常驻重复定时器，周期收敛为 max(间隔, 处理耗时)，失败退避改为动态调整定时器间隔；不再有排程空档，也就无法依赖「进入牌面挂一次」维持互斥，这是每拍幂等重挂的直接原因。巅峰赛自身拍节奏不变：QTimer 1.5s 触发 + `_thread_lock` 非阻塞单飞，单拍 OCR 等待上限 15s。标准轮询另有一套页面指纹去重（名条 ROI 缩放后取 16×16 灰度块容差比较，仅标准轮询显式开启）用于复用 OCR 结果，与本模块的 `board_signature`（决定是否重新识别整牌面）是两套独立机制。牌面自动退出后经 `board_exited` 衔接激活对局攻略轮询，并受主窗口 90 秒空闲守护约束——超时仍未命中即失活，兜住巅峰赛后回大厅的 fallback 空转。

**标准任务协调**（会话制 + 持有加固）：
- `start()` 挂起即时生效而非等首拍检测到牌面——首拍之前标准轮询用固定 ROI 在巅峰页只会跑出垃圾结果，还可能误触冷却与自动跳页。挂起后依次对 `hero_selection` 调用 `set_task_hold(True)`（持有期间该任务不得被任何入口激活，保证「持有 ⇒ 不活跃」在调用返回后即成立）、清除 `hero_selection` / `match_guide` 双任务冷却、调用 `invalidate_inflight_poll()` 作废点击开始前已发出的在途轮询（其冷却/激活/跳转副作用会对抗刚建立的挂起状态），最后启动定时器。
- `_suspend_standard_tasks()` 幂等：仅首次调用记录原状态快照（`_saved_task_states`），随后只挂起当前活跃任务，可随每拍重复调用。
- `stop()` 先 `SessionGuard.begin()` 作废在途旧拍，再于状态锁内 `_clear_session_state(keep_signature=True, keep_miss_ticks=True)` 清空会话上下文（确认表/读数指纹/失验计数/禁将基线/牌面板引用/扣住牌面；48b0f99：槽位号跨牌面不稳定，残留确认会被后续图片导入按槽位号盲目套用。P0-1 起与 `start()`、牌面退出共用同一清空方法，新增会话字段只改一处；keep_* 为本边界既有豁免——停止后无拍运行，保留签名与缺席计数无差异），再解除持有 `set_task_hold(False)`，再 `_restore_standard_tasks()` 恢复全部标准任务原状态（活跃→activate、非活跃→deactivate），并清空快照。
- 牌面自动退出（连续 `BOARD_EXIT_TICKS=4` 拍未检出）不写任务状态——`hero_selection` 留待停止识别恢复，`match_guide` 保持挂起；同时发 `board_exited` 信号，对局攻略轮询的激活与跳页由主窗口转交 `PollCoordinator.handle_peak_exit` 统一衔接（轮询运行中即激活 match_guide 并记 90 秒空闲守护起点，写者唯一）。

### 3.3 禁选建议（peak_ban_advice.py）

纯函数，无状态。阈值常量：`HOT_PICK_RANK_MAX=50`、`STRONG_WIN_RATE_MIN=50.0`。

```python
def evaluate_peak_ban_advice(
    win_rate: float | None, pick_rank: int | None, win_rate_rank: int | None,
) -> PeakBanAdvice | None:
    if win_rate is None or pick_rank is None or win_rate_rank is None:
        return None
    if win_rate < STRONG_WIN_RATE_MIN:
        return None
    if pick_rank > HOT_PICK_RANK_MAX:
        return PeakBanAdvice(key="ban_first", label="Ban 位首选",
                             weight=1000, bpi=1000 + pick_rank - win_rate_rank, ...)
    return PeakBanAdvice(key="hot_pick", label="热门强将",
                         weight=500, bpi=500 + pick_rank - win_rate_rank, ...)
```

`derive_win_rate_ranks(win_rates)` 按胜率降序推导 1-based 排名（同分按名称稳定排序）。BPI = 权重 + 出场排名 − 胜率排名，用于卡片 tooltip 排序依据。`PeakBanAdvice` 为 frozen dataclass，含 `key`（供配色）、`label`、`detail`（tooltip 文案）、`weight`、`bpi`。

### 3.4 实战配队数据（ComboManager + combo_seats.py）

`Combo` 模型（`src/data/models.py`）新增两个字段：

- `deleted: bool = False` — 逻辑删除标记，默认 False（活跃）
- `deleted_at: str | None = None` — 删除时间（ISO 本地时间），恢复时清空

`ComboManager` 继承 `DataManager[Combo]`，key = 排序后的 `(hero1_id, hero2_id)`（`_combo_key` 取 `sorted((a_id, b_id))`，确保 (A,B) 与 (B,A) 一致）：

- `get_combo(hero_a_id, hero_b_id)` — 按配对查询，**含逻辑删除记录**（编辑覆盖检查与导入合并依赖）
- `list_combos_for_hero(hero_id)` — 按武将查询，**过滤 deleted 记录**（不含逻辑删除）
- `list_combos()` — 获取全部实战配队，**过滤 deleted 记录**（展示查询）
- `list_all_combos()` — 获取全部记录（含逻辑删除），供导入合并等需要看到已删除记录的场景
- `save_manual_combo(combo, previous=None)`: 编辑时若 key 变化则迁移（删除旧 key）；`combo.manual = True` 固定标记；导入合并时同 key 冲突优先保留手工记录
- `delete_combo(combo)`: 逻辑删除——标记 `deleted=True` + `deleted_at=当前时间`，不物理移除，原子落盘
- `restore_combo(combo)`: 恢复——标记 `deleted=False` + `deleted_at=None`，原子落盘

**逻辑删除与恢复**：删除后展示查询不可见（`list_combos` / `list_combos_for_hero` 过滤），且导入合并时屏蔽同 key 源记录（永久，直至恢复）。恢复后记录重新进入展示查询，导入合并不再屏蔽。逻辑删除不物理移除记录，保留了历史数据供追溯。

**稳定排序落盘**（`_save_unlocked`）：按 `(-c.rating, c.hero1_id, c.hero2_id)` 排序后写入。物理行序与武将名解绑——新增武将（id 较大）自然落到各 rating 段末尾，避免按名排序时新名字插入中段、其后条目整体平移造成的 diff 噪音。

`combo_seats.parse_seats(note, hero1, hero2) -> (status, hero1_seats, hero2_seats)` 从 note 自由文本解析座次：

1. 优先匹配 "武将名+数字" 或 "数字+武将名" 两种写法（含 ALIAS 别名：牢布→吕布、甄姬→甄宓、夏侯停→夏侯惇），两位数字 = 可选区间（如 "34"=3 或 4 号）
2. 回退：剥离武将名后取开头的纯数字 token（最多 2 个），按顺序对应 hero1/hero2
3. "0" 表示无座次要求（返回空列表 `[]`）
4. 状态：`STATUS_PARSED`（parsed）/ `STATUS_PARTIAL`（partial）/ `STATUS_NONE`（none，note 无任何数字）/ `STATUS_UNPARSED`（unparsed，有数字但无法归类）
5. 号位范围校验 1~4，越界返回 None

`format_seats(seats)` 将号位列表转为展示文本，空列表显示 "任意"。规则全量验证：1170 条可 100% 分类（1144 解析出座次 + 26 无座次要求，0 失败）。2026-09 起匹配范围扩展为 hero1/hero2 的全名 + ALIAS 别名 + 去首/尾简称片段（两将共享片段剔除；单字片段仅限座次词句式），句式覆盖 坐N/坐N号/坐前(面)=先手12号/坐后(面)=后手34号/不坐N·别坐N=取补/N号位+名/先手·后手。

### 3.5 实战配队导入（combo_import_service.py + combos_import_dialog.py）

**业务层** `run_import(source_path, heroes_path, output_path, *, hero_ids=None) -> dict`（幂等合并）：

1. 读取 heroes.json 建立武将名→ID 映射（含 hero 字段手录简称，如 临海→临海公主），未匹配项进 `report["unmatched"]`
2. 现有记录通过 `list_all_combos()` 分为三组：`manual_by_key`（手工活跃）、`deleted_by_key`（逻辑删除）、`imported_keys`（导入活跃）
3. 逐条源记录：重复 key 进 `duplicates`；同 key 存在**逻辑删除记录**则跳过进 `deleted_skipped`（逻辑删除永久屏蔽，源内容更新也不复活）；同 key 存在手工记录则跳过进 `manual_collisions`
4. `parse_seats` 解析座次，解析失败（unparsed）进 `seat_review`（单边座次 partial 视为正常结果直接入库）；与 `position` 字段交叉校验（`_check_position_mismatch`：seat 全座 vs 单一 14/23；`position=="both"` 不校验），不一致进 `position_mismatch`
5. 合并：源导出 upsert → 手工记录原样保留（进 `manual_kept`）→ 逻辑删除记录无条件保留（进 `merged`，直至界面恢复）→ 非手工旧记录若源中已不存在则移除（进 `removed_stale`）
6. `manager.clear_all()` + 逐条 `update` + `save()` 原子落盘
7. `hero_ids`（按武将导入，2026-12，仅 UI 页签使用）：步骤 3 之前先按 ID 判定——任一端命中指定武将的记录才继续（未命中不参与、不进报告；判定在名称→ID 映射之后，别名已归一），命中记录的步骤 3–6 与全量逐行相同；第 5 步的 stale 移除只在全量模式执行，按武将模式把未参与合并的既有导入记录原样放回（只增改不删除）；空名单或含资料库外 ID 抛 `ValueError` 不写盘

报告 dict 含 12 个区块：`total` / `imported` / `unmatched` / `duplicates` / `invalid` / `seat_stats`（parsed/none/partial/unparsed 计数）/ `seat_review` / `position_mismatch` / `manual_kept` / `manual_collisions` / `deleted_skipped` / `removed_stale`；另有 `matched`（参与合并的源记录数，全量等于 `total`）与 `hero_hits`（按武将导入：武将名 → 命中数，未命中记 0；全量为空）。保留判据是「手工记录未进入 merged」而非「不在源导出中」，因此同 key 发生手工冲突的条目会同时出现在 `manual_collisions` 与 `manual_kept`（保留的正是手工版本）；逻辑删除记录同理，同 key 源记录进 `deleted_skipped`，删除记录无条件保留。

**UI 层** `CombosImportDialog`（异步化）：通过 `_ImportWorker(QThread)` 后台执行 `run_import`，主线程不冻结。对话框分「全量导入」（默认）与「按武将导入」双页签，源文件行在页签之外共用；按武将页签复用 `BaseHeroSelectDialog`（`MULTI`，回显已选）选人、已选标签可移除、未选时导入按钮置灰，`_on_accept` 按当前页签决定是否传 `hero_ids`，导入期间页签锁定；报告经 `_count_line` / `_hero_lines` 在主句加"命中"计数并追加名单、每武将命中数与未删除声明（全量报告文本不变，2026-12）。导入完成后 `combos_imported(int)` 信号通知调用方（main_window 侧栏刷新），随后弹「导入完成」模态提示框（`_show_result_box`，925aa25）——正文 `_build_summary(report)` 条数摘要（源/写入条数、座次解析 parsed/none/partial/unparsed 四计数、非空明细块计数一行「明细：…（详见详细信息）」），完整报告经 `setDetailedText` 折叠展开且文本可选中复制；无论写入条数是否为 0 都弹（静默完成会让用户误以为无反应），点确定 `accept()` 关闭对话框（报告已同步写入界面浏览器，重开可再看）；失败路径不走此处（`_on_import_failed` 弹 critical 且保持对话框打开以便换文件重试）。worker 引用治理（40c4666）：`_on_accept` 补连 `worker.finished → _on_worker_finished`，线程结束即置 `self._worker = None`——worker 经 `finished → _retire` 自回收（deleteLater 销毁 C++ 对象），残留引用会让 `reject/_on_accept` 的 `isRunning()` 触已删对象抛 RuntimeError，且异常发生在 `super().reject()` 之前导致对话框关不掉、每次点击重复报错；写法对齐 `retrieval_diagnostic_dialog` 与 `hero_tab` 先例，全库同模式七处仅此一处漏清引用。`_LIVE_WORKERS` 集合持有运行中 worker，防止对话框销毁后 QThread 被 GC 析构。报告渲染到 QTextBrowser，预览上限 50 条，超限省略剩余。

### 3.6 对局攻略阵容状态（match_lineup_state.py）

纯逻辑无 Qt，供 UI 层调用。四个 dataclass：

- `LineupSlot`: 单个槽位状态（hero / recognized_name / raw_name / candidates / resolution / evidence / confidence / team / side）
- `LineupMutationResult`: 编辑结果（accepted + reason）
- `LineupValidationResult`: 阵容可用性判定（is_valid + reason + message）
- `LineupState`: 四名武将阵容状态机

**槽位索引约定**：`SLOT_COUNT=4`、`PLAYER_SLOT_INDEX=5`（OCR 排序键，非槽位索引）、`ENEMY_SLOT_INDICES={1,2}`、`TEAMMATE_SLOT_INDICES={3,4}`。

**敌我判定**（`_side_from_position`）：需先识别出 player slot（名字未决的槽位同样按座次先归边，名称由用户稍后补齐）。player slot → 我方；enemy slots → 敌方；唯一 teammate → 我方。阵营标签校验（`_check_team_labels`）：楚军/汉军标签必须与固定席位规则一致，标签缺失返回 None（不阻断流程）。

**确认链**：`validate()` 依次检查待确认名称、四人齐备、无重复武将、敌我均确认、双方各 2 名；`can_confirm()` = `validate().is_valid`；`confirm()` 置 `_analysis_confirmed=True`。任何 `set_side` / `replace_hero` / `clear` 操作都会重置 `_analysis_confirmed`，要求重新确认。

`set_side(index, side)` 限制每方最多 2 名（返回 `side_full` 拒绝），主将 slot 随敌我变更自动重选。`replace_hero` 清除全部敌我状态并重置主将与确认标记；候选内纠正错读时面板传 `keep_sides=True`——只换名，卡面与座次未变，敌我、阵营标签与主将保留。

### 3.7 对局攻略分析渲染（match_analysis_view.py）

`MatchAnalysisView` 为 QWidget，含 QTabWidget 四个标签页：总览 / 我方打法 / 对抗敌方 / 单将详情。

`render_unconfirmed(heroes, win_rates, lineup_ready)` — 确认前提示页：显示待确认通知（`NoticeBanner`）+ 已识别单将速览（名字/定位/历史胜率）；其他三页显示 "请先完成阵容核对并生成攻略" 占位文本。

`render_analysis(analysis: MatchAnalysis)` — 已确认阵容的四页渲染：

- **总览**：数据缺失提示（可折叠展开）→ 本局行动优先级（编号卡片）→ 敌方威胁卡片 → 我方速览卡片
- **我方打法**：逐个我方武将攻略卡片（`key_points` 前 3 条 + 新手提示）
- **对抗敌方**：逐个敌方武将攻略卡片（克制类型 + 应对建议）
- **单将详情**：逐个武将详情行（名字/阵营/定位/胜率 + "完整攻略" 按钮 → `GuideDetailDialog`）

---

## 四、关键代码片段

### 4.1 卡位检测核心

```python
def detect_selection_cards(image: np.ndarray) -> list[Roi] | None:
    height, width = image.shape[:2]
    hsv = cv2.cvtColor(image, cv2.COLOR_BGR2HSV)
    mask = (
        np.logical_or(hsv[:, :, 1] > MASK_SATURATION_MIN, hsv[:, :, 2] < MASK_VALUE_MAX)
        .astype(np.uint8) * 255
    )
    kernel_size = max(CLOSE_KERNEL_MIN, round(height / 1440 * CLOSE_KERNEL_BASE))
    kernel = np.ones((kernel_size, kernel_size), np.uint8)
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
    count, _, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    # 面积/宽高比/卡片区过滤 → 行聚类 → 行内 x 排序
    # 卡数不在 CARD_COUNT_RANGE=(8,14) 内时返回 None
```

> 参数均为相对比例，基准 2560×1440 实测；分辨率变化时自适应。

### 4.2 牌面签名去重与确认沿用

```python
SIGNATURE_POSITION_TOLERANCE_PX = 8
SIGNATURE_SIZE_TOLERANCE_PX = 16

def board_signature(cards: list[Roi]) -> tuple:
    """生成原始 bbox 元组签名（不做量化）。"""
    return tuple(cards)

def board_signature_equal(left: tuple | None, right: tuple | None) -> bool:
    """逐卡容差判等：漂移在容差内判同板，卡数变化或真实位移判新板。"""
    if left is None or right is None or len(left) != len(right):
        return False
    return all(
        abs(a[0] - b[0]) <= SIGNATURE_POSITION_TOLERANCE_PX
        and abs(a[1] - b[1]) <= SIGNATURE_POSITION_TOLERANCE_PX
        and abs(a[2] - b[2]) <= SIGNATURE_SIZE_TOLERANCE_PX
        and abs(a[3] - b[3]) <= SIGNATURE_SIZE_TOLERANCE_PX
        for a, b in zip(left, right, strict=True)
    )

def refresh_resolutions(resolutions, raws, ocr_results) -> tuple[dict, dict, set]:
    """逐拍验证人工确认的内容存续，返回 (沿用映射, 读数指纹, 未验证槽位)。"""
    slots = [
        (str(item.get("raw_name") or "").strip(),
         {str(c) for c in (item.get("candidates") or [])})
        for item in ocr_results
    ]
    # locate(old_slot, name, raw) 验证判据（满足其一即仍是同一张牌）：
    #   1. 确认名仍在本槽候选闭包
    #   2. 确认时的读数原文在本槽复现（≥2 字才作指纹，稳定错读的兜底锚点）
    #   3. 确认名/读数在其它槽位唯一命中（牌面重排后迁移；闭包同时命中
    #      多个已确认名的歧义槽不猜测归属）
    # 未验证 → 原槽保留并计入 unverified，由调用方按连续失验拍数淘汰
    ...

def verified_resolutions_for_import(resolutions, raws, ocr_results) -> tuple[dict, dict, int]:
    """导入快照前校验人工确认，返回 (确认, 读数指纹, 丢弃数)。
    与实时循环同一套定位语义（名在闭包 / 原文复现 / 唯一迁移），但导入是
    一次性快照、没有后续拍可宽限：无法定位的确认立即丢弃。
    槽位号是跨牌面不稳定键——选将板与禁将板同槽位并非同一张牌，不校验
    直接套用会把旧确认顶到别的武将头上（2026-09-30 卓文君事故）。
    """
    carried, carried_raws, unverified = refresh_resolutions(resolutions, raws, ocr_results)
    for slot in unverified:
        carried.pop(slot, None)
        carried_raws.pop(slot, None)
    return carried, carried_raws, len(resolutions) - len(carried)
```

> **容差判等替代量化**（a01836d）：原 `board_signature` 用 `round(x / 8)` / `round(w / 16)` 分桶量化，基点贴近量化边界时签名逐拍翻转（2026-09-21 实测 x=1179↔1180 跨 round 量化 147.5 边界，54 秒内同一牌面被全量重识别约 15 次），触发全量 OCR。改为逐卡 `abs() <=` 容差比较，漂移在容差内即判同板，无量化边界翻转。容差取卡面 idle 浮动动画实测漂移 2 倍（纵向 ±3~4px、尺寸 ±5px → 8/16）；真实换牌表现为卡数变化或整排重排（位移 ≥ 一个卡位宽），远超容差不会漏。

### 4.3 会话世代校验与每拍幂等重挂

```python
def start(self) -> None:
    with self._state_lock:
        self._session_guard.begin()  # 作废上一会话的在途旧拍
        self._clear_session_state()  # 三处会话边界统一清空（P0-1 收口）
    self._suspend_standard_tasks()  # 挂起即时生效
    # 持有加固：持有期间 hero_selection 不得被任何入口激活（ADB 重连 start_poll 等）
    self._ocr_service.set_task_hold("hero_selection", True)
    self._ocr_service.clear_task_cooldown("hero_selection")
    self._ocr_service.clear_task_cooldown("match_guide")
    self._ocr_service.invalidate_inflight_poll()
    self._timer.start()

def stop(self) -> None:
    self._timer.stop()
    # 先作废在途旧拍再恢复任务：未执行到挂起点的旧拍会因世代过期放弃，
    # 已挂起的由本次恢复收回，消除"停止后被旧拍重新挂起"的竞态
    with self._state_lock:
        self._session_guard.begin()
        # keep_* 为本边界既有豁免：停止后无拍运行，保留签名与缺席计数无差异
        self._clear_session_state(keep_signature=True, keep_miss_ticks=True)
    # 先解除持有再恢复：顺序反了恢复激活会被自己的持有拒绝
    self._ocr_service.set_task_hold("hero_selection", False)
    self._restore_standard_tasks()

def _do_work(self) -> None:
    session = self._session_guard.current()  # 本拍所属会话世代；start/stop 后旧拍即过期
    ...
    with self._state_lock:
        if not self._session_guard.is_current(session):
            return  # 停止/重启后的旧拍：不检测、不清理、不发布
    ...
    with self._state_lock:
        if not self._session_guard.is_current(session):
            return
        self._miss_ticks = 0
        # 每拍确认牌面存在即幂等挂起（含签名未变的拍）：外部如 ADB 重连
        # start_poll 会重新激活标准任务，若只在签名变化时挂起，unchanged
        # 短路会让垃圾轮询在巅峰页常驻
        self._suspend_standard_tasks()
        unchanged = board_signature_equal(signature, self._signature)
    if unchanged:
        with self._state_lock:
            confirmed = self._deferred_board
            self._deferred_board = None
        if confirmed is not None:
            # 回升牌面在紧邻下一拍原样复现：非单拍坏帧，补发布
            self._publish_pool(confirmed[1], confirmed[2])
        return  # 牌面未变化，沿用上一次结果
    ...
    with self._state_lock:
        if not self._session_guard.is_current(session):
            return  # 不写签名、不验证确认、不发布
        self._signature = signature
        self._refresh_resolutions(ocr_results)  # 逐拍验证人工确认存续
        card_count = len(cards)
        unconfirmed = self._deferred_board
        self._deferred_board = None
        last_count = self._last_board[1] if self._last_board else None
        held = last_count is not None and card_count > last_count
        if held:
            # 选将/禁选期真实池子单调不增，卡数回升只可能是过场坏帧：
            # 扣住待复核不发布（2026-10-09 桑弘羊 8→9→8 跳变事故）
            self._deferred_board = (signature, ocr_results, card_count)
    if unconfirmed is not None:
        logger.info("巅峰赛扣住复核的 %d 张牌面未复现，按过场坏帧丢弃", unconfirmed[2])
    if held:
        return
    self._publish_pool(ocr_results, card_count)
```

> 四处世代校验（截图后、挂起前、失败清签名前、写签名/发布前）加锁内缺席计数，保证停止或重启后的在途旧拍不会反向挂起标准任务、写回旧签名或刷新面板。持有加固（`set_task_hold`）在启动/停止时对称设置，与 `_suspend_standard_tasks` 的挂起/恢复形成双保险：持有拒绝外部激活入口，挂起处理当前活跃任务。发布决策与签名写入同临界区：卡数回升拍扣进 `_deferred_board`，下一拍 unchanged 复现即补发布、签名不同即丢弃（036d0ae）；牌面退出路径 `keep_miss_ticks=True` 保缺席计数连续，`_clear_session_state` 同步作废扣住状态。

### 4.4 象限判定

```python
def evaluate_peak_ban_advice(
    win_rate: float | None, pick_rank: int | None, win_rate_rank: int | None,
) -> PeakBanAdvice | None:
    if win_rate is None or pick_rank is None or win_rate_rank is None:
        return None
    if win_rate < STRONG_WIN_RATE_MIN:          # 50.0
        return None
    if pick_rank > HOT_PICK_RANK_MAX:            # 50
        return PeakBanAdvice(key="ban_first", label="Ban 位首选",
                             weight=1000, bpi=1000 + pick_rank - win_rate_rank, ...)
    return PeakBanAdvice(key="hot_pick", label="热门强将",
                         weight=500, bpi=500 + pick_rank - win_rate_rank, ...)
```

### 4.5 座次解析

```python
def parse_seats(note: str, hero1: str, hero2: str) -> tuple[str, list[int], list[int]]:
    # 规则 1：武将名+数字 / 数字+武将名（含 ALIAS）
    for name in candidates:  # {hero1, hero2} ∪ ALIAS
        for pattern in (name + r"\s*([0-9]{1,2})", r"([0-9]{1,2})\s*" + name):
            ...
    # 规则 2：剥离武将名后取开头纯数字 token
    stripped = note
    for name in candidates:
        stripped = stripped.replace(name, " ")
    tokens = [...]
    if len(tokens) == 1 and tokens[0] == "0": return STATUS_PARSED, [], []
    if len(tokens) == 2: return STATUS_PARSED, seats1, seats2
```

### 4.6 配队稳定排序落盘

```python
def _save_unlocked(self) -> None:
    """落盘前按 rating 降序、hero1_id/hero2_id 升序稳定排序。
    物理行序与武将名解绑：新增武将（id 较大）自然落到各 rating 段末尾，
    避免按名排序时新名字插入中段、其后条目整体平移造成的 diff 噪音。
    """
    ordered = sorted(
        self._items.values(),
        key=lambda c: (-c.rating, c.hero1_id, c.hero2_id),
    )
    data = [v.model_dump(mode="json") for v in ordered]
    atomic_write_json(self.file_path, data, indent=2)
```

### 4.7 异步导入 Worker

```python
class _ImportWorker(QThread):
    """后台执行组合导入：数据量大时避免主线程冻结。"""
    finished_ok = Signal(dict)
    failed = Signal(str)

    def run(self) -> None:
        _LIVE_WORKERS.add(self)
        try:
            report = run_import(self._source, self._heroes_path, self._output_path)
        except Exception as error:
            self.failed.emit(str(error))
        else:
            self.finished_ok.emit(report)
        finally:
            _LIVE_WORKERS.discard(self)
```

---

## 五、接口说明

| 类/函数 | 说明 |
|---------|------|
| `detect_selection_cards(image) -> list[Roi] \| None` | 返回行优先 2v2 牌面 bbox 列表或 None |
| `derive_name_rois(cards) -> list[Roi]` | 按卡内相对比例生成名条 ROI |
| `evaluate_peak_ban_advice(win_rate, pick_rank, win_rate_rank) -> PeakBanAdvice \| None` | 象限判定，返回建议或 None |
| `derive_win_rate_ranks(win_rates) -> dict[str, int]` | 按胜率降序推导 1-based 排名 |
| `PeakSelectWatcher.start() / stop()` | 识别循环启停；各于状态锁内 `SessionGuard.begin()` 开新世代，start 另经 `_clear_session_state()` 清空会话上下文，并即时挂起标准任务 + set_task_hold(True) + 清冷却/作废在途轮询，stop 经 `_clear_session_state(keep_signature=True, keep_miss_ticks=True)` 清空确认表/读数指纹/失验计数/禁将基线/牌面板引用/扣住牌面（保留签名与缺席计数）后解除持有并恢复原状态 |
| `PeakSelectWatcher.is_running() -> bool` | 识别循环是否在运行 |
| `PeakSelectPanel.is_recognizing() -> bool` | 巅峰赛识别会话是否运行中；主窗口据此丢弃泄漏的选将轮询结果 |
| `PeakSelectWatcher.recognize_image_file(path)` | 手动图片导入（独立锁，不影响循环签名与挂起状态；导入前经 verified_resolutions_for_import 校验旧确认） |
| `PeakSelectWatcher.confirm_pending(slot, name)` | 人工确认待确认槽位，立即重发快照；无在识别中的牌面时拒绝确认并提示"牌面已不在识别中，确认未生效" |
| `PeakSelectWatcher.shutdown()` | 由主窗口关闭时调用，停止识别循环 |
| `PeakSelectWatcher.pool_updated` | PoolSnapshot 信号 |
| `PeakSelectWatcher.status_changed` | 状态文本信号 |
| `PeakSelectWatcher.board_exited` | 牌面自动退出信号（经面板透出），供主窗口衔接对局攻略轮询 |
| `parse_pool(ocr_results, card_count, ban_names, resolutions) -> PoolSnapshot` | OCR 槽位结果整理为候选池快照 |
| `refresh_resolutions(resolutions, raws, ocr_results) -> tuple[dict, dict, set]` | 逐拍验证人工确认的内容存续（闭包/读数指纹/重排迁移），返回未验证槽位 |
| `verified_resolutions_for_import(resolutions, raws, ocr_results) -> tuple[dict, dict, int]` | 导入快照前校验旧确认（同一套定位语义但一次性快照不宽限，无法定位立即丢弃），返回 (沿用确认, 读数指纹, 丢弃数) |
| `board_signature(cards) -> tuple` | 牌面布局签名（原始 bbox 元组，判等必须用 board_signature_equal） |
| `board_signature_equal(left, right) -> bool` | 逐卡容差判等（位置 ±8px / 尺寸 ±16px），消除量化边界翻转致同板反复全量 OCR |
| `ComboManager.get_combo(a_id, b_id) -> Combo \| None` | 按配对查询（含逻辑删除记录，供编辑覆盖检查与导入合并） |
| `ComboManager.list_combos_for_hero(hero_id) -> list[Combo]` | 按武将查询（过滤 deleted 记录） |
| `ComboManager.list_combos() -> list[Combo]` | 获取全部（过滤 deleted 记录，展示查询） |
| `ComboManager.list_all_combos() -> list[Combo]` | 获取全部记录（含逻辑删除，供导入合并等场景） |
| `ComboManager.save_manual_combo(combo, previous) -> None` | 手工配队保存（含 key 迁移，固定 manual=True） |
| `ComboManager.delete_combo(combo) -> None` | 逻辑删除（标记 deleted=True + deleted_at，不物理移除） |
| `ComboManager.restore_combo(combo) -> None` | 恢复逻辑删除（标记 deleted=False + deleted_at=None） |
| `parse_seats(note, hero1, hero2) -> tuple[str, list[int], list[int]]` | note 座次解析 |
| `format_seats(seats) -> str` | 号位列表→展示文本 |
| `run_import(source_path, heroes_path, output_path, *, hero_ids=None) -> dict` | 实战配队导入合并（幂等，CLI 与 UI 共用；hero_ids 按武将导入只增改不删除） |
| `CombosImportDialog.combos_imported` | 导入成功信号（携带导入条数） |
| `LineupState.load_from_ocr(ocr_results, hero_by_name, recognized_at) -> bool` | OCR 导入阵容 |
| `LineupState.set_side(index, side) -> LineupMutationResult` | 设置敌我（限制每方 ≤2） |
| `LineupState.set_ally_leader(index) -> bool` | 设置我方主将 |
| `LineupState.replace_hero(index, hero, keep_sides=False) -> None` | 替换槽位（默认重置全部敌我状态；候选内纠错传 keep_sides=True 保留敌我与主将） |
| `LineupState.validate() -> LineupValidationResult` | 阵容可用性判定 |
| `LineupState.confirm() -> bool` | 确认阵容，允许生成攻略 |
| `LineupState.clear() -> None` | 清空全部状态 |
| `MatchAnalysisView.render_unconfirmed(heroes, win_rates, lineup_ready)` | 确认前提示页渲染 |
| `MatchAnalysisView.render_analysis(analysis)` | 四页分析结果渲染 |
| `MatchGuidePanel.set_win_rate_mode(mode)` | 切换胜率榜来源（2v2 / 巅峰赛），已有阵容时按新榜重取数据重渲染 |
| `MatchGuidePanel._current_win_rates()` | 按当前模式返回胜率数据（WIN_RATE_MODE_PEAK → 巅峰赛榜，否则 → 2v2 榜） |
| `WIN_RATE_MODE_2V2 = "2v2"` | 2v2 标准选将链路胜率榜模式 |
| `WIN_RATE_MODE_PEAK = "peak"` | 巅峰赛选将链路胜率榜模式 |

---

## 六、模块间关系

| 方向 | 模块 | 说明 |
|------|------|------|
| 依赖 | `src/ocr/official_board_parser` | 卡位检测复用 HSV 掩码思路 |
| 依赖 | `src/capture/adb_screen` | 巅峰赛截图 |
| 依赖 | `src/business/emulator/capture_service` | capture_for_poll 截图、submit_ocr_task 提交 OCR、do_capture 保存截图、OCR 预热状态 |
| 依赖 | `src/business/recognition/ocr_service` | 任务状态查询与挂起/恢复（get_task_state / activate_task / deactivate_task / clear_task_cooldown / invalidate_inflight_poll / set_task_hold 持有加固） |
| 依赖 | `src/business/recognition/ocr_worker` | OCR 队列提交（统一队列，模板名 hero_selection） |
| 依赖 | `src/capture/image_validation` | 图片导入加载（load_local_image） |
| 依赖 | `src/data/combo_manager` | 实战配队查询与匹配 |
| 依赖 | `src/data/combo_seats` | 座次解析与格式化 |
| 依赖 | `src/data/peak_win_rate_repository` | 巅峰赛专属胜率/出场排行 |
| 依赖 | `src/config/env` | SCREENSHOTS_DIR 截图与导入起始目录 |
| 依赖 | `src/business/analysis/match_analysis_service` | MatchAnalysis 对象供分析渲染 |
| 依赖 | `src/ui/shared/guide_detail_dialog` | 完整攻略弹窗 |
| 依赖 | `src/ui/shared/combo_detail` | 实战配队详情弹窗（show_combo_detail） |
| 依赖 | `src/ui/shared/capture_lock` | 截图保存互斥（CaptureRequestLock / CaptureSource） |
| 依赖 | `src/ui/shared/portrait` | 武将头像加载（load_portrait） |
| 依赖 | `src/ui/shared/faction_colors` | 阵营徽章配色 |
| 依赖 | `src/ui/shared/style` | 统一样式（set_ui_role / set_tone / set_style_property） |
| 依赖 | `src/ui/shared/widgets` | EmptyState / FlowLayout / PageActionBar / StatusBadge / NoticeBanner |
| 依赖 | `src/business/maintenance/corpus_services` | ComboService 供 ComboManagementDialog 使用 |
| 依赖 | `src/business/maintenance/combo_import_service` | 异步导入 Worker 调用 run_import |
| 依赖 | `src/ui/library/combo_management_dialog` | 实战配队全量管理对话框 |
| 协作方 | `src/ui/match/match_guide_panel` | match_guide 轮询结果宿主；与巅峰赛识别会话互斥（牌面出现期间挂起、自动退出时保持挂起，衔接激活归 PollCoordinator） |
| 被调用方 | `src/ui/app/main_window` | 侧导航第 4 页 + 实战配队导入菜单项；board_exited → `_on_peak_board_exited` 切换胜率榜模式（WIN_RATE_MODE_PEAK）并衔接激活 match_guide，另设 MATCH_GUIDE_IDLE_TIMEOUT_SECONDS=90 空闲守护停止非对局页空转 |
| 被调用方 | `src/ui/match/peak_select_panel` | 巅峰赛选将页面入口 |
| 被调用方 | `src/scripts/import_combos.py` | CLI 入口共用 run_import |
| 被调用方 | `src/ui/recommendation/recommendation_panel` | 推荐页共享 ComboManager / combo_seats |
| 被调用方 | `src/ui/library/hero_detail_views` | 武将详情页展示配队 |
| 被调用方 | `src/ui/generation/synergy_combos_dialog` | 攻略生成页共享配队数据 |

---

## 七、本轮文档校准（2026-10-06）

自基线 `885ea96`（2026-10-02 校准）以来的变更：

- **截图失败可观测**（80cc75b）：`peak_select_panel.py` 截图保存路径为 `None` 时，状态栏由"截图已保存："空路径改为"截图未落盘（保存中或失败，详见日志）"（TONE_WARNING）；`capture_service` 存盘失败同步补 warning 日志
- ComboStrip 信号契约修复（0ffed36）属选将推荐板块（见 `module_ui.md`），巅峰赛卡片角标同源数据走独立直调路径、不受该问题影响
- 测试规模台账：129 文件 / 1481 个 `test_*` 函数（原 112 / 1350）

---

## 八、本轮文档校准（2026-10-11）

自基线 `0ffed36`（2026-10-06 校准）以来的变更：

- **会话世代守卫收口 SessionGuard（4542244，P0-1，纯重构）**：`peak_select_watcher.py` 字段 `self._session = 0` → `self._session_guard = SessionGuard()`（`src/business/recognition/session_guard.py`），9 处裸 `_session` 自增与比对全部改接守卫（`begin()` / `current()` 快照 / `is_current(token)` 校验）；`start()` / `stop()` / 牌面退出三处手抄重置清单统一为 `_clear_session_state(keep_signature=False, keep_miss_ticks=False)`（清空 `_signature` / `_ban_names` / `_resolutions` / `_resolution_raws` / `_stale_rounds` / `_last_board`；stop 保留签名与 miss_ticks，牌面退出 keep_miss_ticks=True 保缺席计数连续，逐一保真各边界既有豁免语义），`start()` 的 miss_ticks 复位并入状态锁内（消除锁外写点）；4 处写入点校验 `not is_current(session)`。背景：槽位号是跨牌面不稳定键，残留确认会被后续拍或图片导入按槽位号盲目套用（2026-09-30 卓文君被顶成孙尚香事故）。补世代校验对称缺口回归两条（start 重启作废上一会话在途旧拍、重启后过期缺席拍不得累计缺席/清空新会话确认/反向恢复 match_guide/补发 board_exited）。§3.2 会话世代校验与并发安全字段清单当时已同步；本轮补齐该提交未同步的 §4.3 `stop()` / `_do_work()` 示例代码
- **过场坏帧扣住一拍复核（036d0ae，行为修复）**：`peak_select_watcher.py` 新增 `_deferred_board` 会话字段（元组 `(签名, OCR 结果, 卡数)`）。规则：选将/禁选期真实池子单调不增前提下，新拍卡数严格高于上一发布拍（`card_count > last_count`）即判疑似过场坏帧（事故：2026-10-09 16:35 巅峰赛桑弘羊已被选走后，场景切换期 raw 截图返回旧 9 张帧使面板候选 8→9→8 跳变），扣住待复核不发布；紧邻下一拍签名原样复现（unchanged 短路）→ 补发布；下一拍签名不同（真实牌面回归）→ 扣住牌面按坏帧丢弃并记 INFO；隔拍再现因回升规则仍在会重新扣住（复核窗口只认紧邻下一拍，无法借过场闪烁获得确认）；牌面缺席拍作废扣住状态；`_clear_session_state()` 同步清 `_deferred_board` 不跨会话；卡数下降（禁转选 14→9）与同数重排不受影响照常立即发布。测试 3 用例（回升拍扣住且下一拍复现后补发布并断言 14→9 禁转选立即发布不受影响、坏帧未复现被丢弃面板不跳变的事故场景直测、缺席作废复核窗口后坏帧隔拍重现重新扣住），扩展停止清理回归锁住 `_deferred_board` 随会话清空
- 文件规模：`peak_select_watcher.py` 现 585 行（行数棘轮 566 → 593 → 585；036d0ae 放宽理由为桑弘羊跳变事故修复；后删除 `_restore_match_guide` 退出恢复双头、match_guide 衔接激活收敛至 PollCoordinator，降至 585）；§3.2 / §4.3 中 `_session` 字段表述已全部改接 SessionGuard 用法
- 测试规模台账：145 文件 / 1626 个 `test_*` 函数（原 129 / 1481）

## 九、本轮文档校准（2026-10-23）

自基线 `2081b5b`（2026-10-11 校准）以来的变更：

- **卡位检测漂移抑制（8020da8，行为修复）**：`card_grid_detector.py` 新增参考几何归一路径，消除逐拍像素抖动被当作布局变化导致的面板跳变——见 §3.1「参考几何与漂移抑制」。核心是 `_normalize_card(mask, box, ref_w, rows)`（主路径归一）、`_refit_card_width(min_run_ratio=0.8)` 宽度修正与 `REFIT_TRUSTED_MIN_RATIO = 0.8` 卡体段可信下限（淡色立绘会把卡体列截短，宽度越窗仅 debug 留痕不吞证据）、`_split_rows_by_gap()` 按垂直间距划分行、`board_row_sizes(cards)` / `layout_is_plausible(cards)` 排布合理性校验
- **牌面漏检扣帧与转场治理（62c5c23，行为修复）**：`peak_select_watcher._restore_missing_cards(cards)` 在"存活卡逐张原位"（`_is_subset_in_place()`，真实禁将/选走会让剩余卡整排重排、位移 ≥ 半个卡距 276/2）成立时按上一拍已发布卡位补齐，补齐后本拍签名与上一拍一致走 unchanged 短路，面板既不掉张也不多跑一次 OCR（2026-10-12 11→9 事故）；无重排的"真消失"与漏检几何上不可区分，按漏检处理并留日志（游戏实测排布总会重排，8/9/10/11 卡局实测排布分别为 4+4 / 4+5 / 5+5 / 5+6）。`BOARD_EXIT_TICKS` 由 **2 调整为 4**——牌面退出需连续 4 拍缺席才判定，与过场坏帧扣住一拍复核配合，避免场景切换期把过场帧误判为对局结束。§3.2 流程块与缺席阈值已同步
- **胜率名次单一事实源（c4a8cf4，重构）**：`src/business/analysis/win_rate_ranking.py`（31 行，纯函数）`derive_win_rate_ranks(win_rates, names=None)` 从 `peak_ban_advice.py` 抽出，选将推荐与巅峰赛禁选建议共用同一名次推导，杜绝两处口径漂移；`peak_ban_advice.py` 相应收缩为象限判定（52 行）
- **match_guide 退出衔接收敛（67a67ef，行为修复）**：巅峰赛牌面退出后对局攻略轮询的激活与跳页统一归 `PollCoordinator.handle_peak_exit`（写者唯一），删除 watcher 侧退出恢复双头——原先两处都可能激活 match_guide，会造成冷却与跳页副作用互相抵消
- **对局攻略读取降级与截断（0fff5e2）**：`match_analysis_service.py` 单将攻略不可用时只降级该将、不整体失败（异常上抛会在 Qt 槽内被吞致界面滞留上一帧）；要点截断处理
- **OCR worker 轮询异常兜底（4e0cafe）**：轮询拍异常不再中断后续调度
- 文件规模：`peak_select_watcher.py` 现 **669 行**、`card_grid_detector.py` 现 **318 行**、`peak_ban_advice.py` **70 行**、`win_rate_ranking.py` **31 行**
- 测试规模台账：**191 个含 `test_*` 函数的测试文件 / 2306 个 `test_*` 函数**（原 145 / 1626；`tests/` 下 py 文件共 195 个）
- 本机私有数据仓同步快照（不入版本库，仅为当前工作区实测值）：`combos.json` **1827 条**（原 1570）、`巅峰赛胜率排行.csv` **187 条**（原 183）、`巅峰赛出场排行.csv` **187 条**（原 131）

## 本轮文档校准（2026-11-06）

自基线 `ed8b4ac`（2026-10-25）以来共 13 个提交（至 `65dff21`），本模块受影响项：

- **`business/recognition/peak_board_rules.py` 出仓**：巅峰赛板面识别纯业务规则自原识别链路下沉为独立模块，`peak_select_watcher` 调用路径同步；函数签名无对外变更。
- **`business/recognition/official_cell_recognition.py` 出仓**：官方榜单单格识别规则出仓，与本调用链主链路（巅峰赛实时识别循环）无直接耦合，仅作交叉引用登记。
- **`win_rate_ranking.py`** 仍位于 `src/business/analysis/`，本轮无变更。

本模块其余链路（会话制互斥 + 世代校验、容差签名去重、卡位逐拍漂移抑制与漏检扣帧、人工确认残留修复、禁选建议象限判定、实战配队数据管理与座次解析、胜率榜按对局链路区分）函数签名本轮无变更。

## 本轮文档校准（2026-11-14）

自基线 `65dff21`（2026-11-06）以来共 11 个提交（至 `d1ff679`），巅峰赛识别域无代码变更——`PeakSelectWatcher` 会话制挂起、卡位检测（`card_grid_detector`）、`peak_board_rules` 纯规则、实战配队链路口径延续。

## 本轮文档校准（2026-11-18）

自基线 `d1ff679`（2026-11-14）以来共 4 个提交（至 `a5fde97`），巅峰赛识别域无代码变更——会话制互斥、卡位检测、禁选建议象限判定与实战配队数据管理链路口径延续。实战配队导入对话框两笔变更（`925aa25` 导入完成提示框 / `40c4666` worker 引用治理）见 §3.5 UI 层段。

## 本轮文档校准（2026-11-20）

自基线 `a5fde97`（2026-11-18）以来共 9 个提交（至 `1acaa76`），巅峰赛识别域无代码变更——会话制互斥、卡位检测、禁选建议象限判定与实战配队数据管理链路口径延续。

## 本轮文档校准（2026-11-21）

自基线 `1acaa76`（2026-11-20）以来共 4 个提交（至 `e7e59b0`），巅峰赛识别域无代码变更——会话制互斥、卡位检测、禁选建议象限判定与实战配队数据管理链路口径延续；测试规模口径刷新为 2397 个 `test_*` 函数。

## 本轮文档校准（2026-12-23）

自基线 `e7e59b0`（2026-11-21）以来至 `7bcaa6e`（2026-12-23），巅峰赛识别域（选将实时识别循环、卡位检测、禁选建议、跳变治理）无代码变更——口径全部延续。实战配队域受「按武将导入」页签（`7bcaa6e`）影响：`CombosImportDialog` 改「全量导入 / 按武将导入」双页签（源文件行页签外共用；按武将复用 `BaseHeroSelectDialog` 选人、已选标签可移除、未选置灰），`run_import(hero_ids=…)` 仅命中配队参与合并、只增改不删除（未命中的既有记录原样放回），报告标注模式/名单/每武将命中数/未删除声明，武将管理器经 `DialogCoordinator` 注入 `w._data.heroes`；导入结束弹「导入完成」摘要框（`_show_result_box`，写 0 条也弹）与 QSettings 目录记忆（`combos_import/last_dir` 此前只读不写已修复）。服务层合并语义见 [`./module_business.md`](./module_business.md)；调用链见 `call_graph_peak_combos.md` / `call_graph_ui.md` / `call_graph_business.md`。
