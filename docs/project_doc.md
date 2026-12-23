# 名将杀 Agent — 项目细节文档

> 代码基线：2026-12-23（`cfa4453`）
> 项目路径：`G:\py_savepoint\test_project`  
> 远程仓库：`gitee.com:chen-xianghao920/test_project.git`  
> 文档日期：2026-12-23
> 事件归档：[PaddleOCR 优化事件归档](ocr_optimization_event.md)

---

## 目录

- [一、爬虫与数据采集模块细节](#一爬虫与数据采集模块细节)
- [二、AI 批量生成模块细节](#二ai-批量生成模块细节)
- [三、业务服务层细节](#三业务服务层细节)
- [四、数据管理层细节](#四数据管理层细节)
- [五、UI 层细节](#五ui-层细节)
- [六、QProcess 异步通信机制](#六qprocess-异步通信机制)
- [七、JSON 提取与 ETL 细节](#七json-提取与-etl-细节)
- [八、配置加载与 env 解析细节](#八配置加载与-env-解析细节)
- [九、浏览器自动化细节](#九浏览器自动化细节)
- [十、日志系统细节](#十日志系统细节)
- [十一、屏幕采集模块细节](#十一屏幕采集模块细节)
- [十二、OCR 识别模块细节](#十二ocr-识别模块细节)
- [十三、测试体系细节](#十三测试体系细节)
- [十四、数据全流程详解](#十四数据全流程详解)
- [十五、巅峰赛选将识别与实战配队](#十五巅峰赛选将识别与实战配队)
- [十六、卡牌百科同步](#十六卡牌百科同步)
- [十七、开发状态表](#十七开发状态表)
- [十八、运维工具链与数据出库](#十八运维工具链与数据出库)
- [十九、首启向导、备份恢复与生成互斥](#十九首启向导备份恢复与生成互斥2026-10-23-基线新增)
- [二十、多模拟器连接与官方 PC 客户端直连](#二十多模拟器连接与官方-pc-客户端直连2026-10-25-基线新增)
- [二十一、OCR 轮询链路提速与选将冷却期探测](#二十一ocr-轮询链路提速与选将冷却期探测2026-11-14-基线新增)
- [二十二、公告横幅关闭指纹、配队导入完成提示与分类管理详情实名化](#二十二公告横幅关闭指纹配队导入完成提示与分类管理详情实名化2026-11-18-基线新增)
- [二十三、知识库维护台体验增强、公告武将粒度精确消费与语料欠账联动](#二十三知识库维护台体验增强公告武将粒度精确消费与语料欠账联动2026-11-20-基线新增)
- [二十四、新鲜度胶囊监测项可配置](#二十四新鲜度胶囊监测项可配置2026-11-21-基线新增)
- [二十五、公告全不勾零消费与维护台双运行器互斥](#二十五公告全不勾零消费与维护台双运行器互斥2026-11-21-基线新增)
- [二十六、公告链路收口、技能拆分语义恢复与轮询探测去抖](#二十六公告链路收口技能拆分语义恢复与轮询探测去抖2026-12-01-基线新增)
- [二十七、官网接口榜单导入、公告解析加固与发版门禁加固](#二十七官网接口榜单导入公告解析加固与发版门禁加固2026-12-07-基线新增)
- [二十八、RAG 生成链路加固、元规则分诊起草、语料有效性判定与知识库维护工作台改版](#二十八rag-生成链路加固元规则分诊起草语料有效性判定与知识库维护工作台改版2026-12-23-基线新增)
- [二十九、维护交互体验三项与提案重复合入防护、检索诊断补课](#二十九维护交互体验三项与提案重复合入防护检索诊断补课2026-12-23-基线新增)

---

## 当前代码基线与业务不变量（2026-12-07）

> 本节的粗体小节按提交时间倒序追加；2026-10-11（`2081b5b`）之前的描述对应历史基线，
> **维护交互体验三项与提案重复合入防护、检索诊断补课（cfe06a4 / cfa4453）** 为
> 2026-12-23 晚新增，**RAG 生成链路加固、元规则分诊起草、语料有效性判定与知识库维护工作台改版
>（a2c3a29 / 90e1fba / fc632f7 / b10e546 / 6d61f88 / 2caeed2 / 6257f0e / 1cad258 / 4e2146b / 7bcaa6e）** 为
> 2026-12-11 至 12-23 新增，
> **公告全不勾零消费与维护台双运行器互斥（2448bc7 / 6a9a35d / f27dfe3）** 及其后各小节为
> 2026-10-12 至 11-21 新增，**公告链路收口、技能拆分语义恢复与轮询探测去抖
>（1d96a85 / 32cc939 / 195f212 / 78d98e2 / 5747bae / 4ed102b / a2eee24 / 99d0d78）** 为
> 2026-11-22 至 12-01 新增，**官网接口榜单导入、公告解析加固与发版门禁加固
>（ac7ef30 / 4a614a1 / 4e86393 / 8d8bd62 / a5eca65）** 为 2026-12-02 至 12-07 新增，
> 与后续各章冲突时以本节为准。

本节优先于后续历史性描述，用于维护时快速确认当前代码的边界和主调用链。项目是 PySide6 桌面辅助工具：UI 负责交互与信号编排，`src/business/` 按 `fetching`、`emulator`、`recognition`、`analysis`、`maintenance`、`card_sync` 分隔 QProcess、ADB、OCR、分析和维护工作流（竞态守卫统一走 `recognition/session_guard.py` 三原语，连接域经 `emulator/capture_connection.py` 的 `CaptureConnectionManager` 承载，支持模拟器 ADB 与官方 PC 客户端双形态图像源），`src/scraper/` 负责官网与 AI 数据生成及卡牌百科手牌库抓取，`src/data/` 提供 JSON 持久化和内存模型（含 `card_sync_store` 卡牌快照与变更记录持久化），`src/business/freshness.py` 提供数据新鲜度判定核心，`src/business/rag/corpus_freshness.py` 提供语料新鲜度判定单一事实源（task_states / index_state / stale_summary，1acaa76）。

### 核心功能调用总览

| 功能 | 主入口 | 关键调用顺序 | 结果 |
|------|--------|--------------|------|
| 应用启动 | `src.main.main()` | `get_runtime_params()` -> `setup_logging()` -> `QApplication()` + `setApplicationVersion()` -> `install_chinese_qt_translator()` -> `install_app_icon()` -> `QSplashScreen` -> `MainWindow.__init__()` -> `DataFacade.load_all()` -> `start_ocr_warmup()` -> `wait_ocr_warmup(timeout_ms=120_000)` -> `window.show()` -> `should_show_state()`（首启向导）-> `app.exec()` | 初始化日志和 Qt 标准控件中文翻译，加载数据并创建主窗口；OCR 引擎在启动画面阶段**阻塞预热**（引擎初始化长时间持有 GIL，与事件循环并行会卡住界面，冷加载实测可达 90 秒以上，故超时取 120 秒覆盖全程），预热完成才显示窗口；启动期轻运维：日志初始化后回收 14 天前截图（`_prune_old_screenshots`）、主窗口显示后 2 分钟触发每日一次自动公告检查（c88bf63）；`show()` 后若 `onboarding_state.should_show_state()` 为真则弹首启向导（跳过/完成后不再打扰），`MJS_ONBOARDING_FORCE=1` 强制在预热前弹出（发版 smoke 用） |
| 武将采集 | `MainWindow._request_fetch_*()` | `HeroFetchService.fetch_*()` -> QProcess -> `official` / `incremental` CLI -> `crawler` | 更新英雄 JSON 与头像，完成后全量重载数据 |
| AI 攻略/相性 | `MainWindow._request_guide_*()` / `_request_synergy_*()` | `AiGenerationWorkflow.request_*()` -> 选择后端/进度 -> FetchService -> QProcess -> `ai_batch.main()`（`acquire_generation_lock()` 互斥 + snapshot 快照）-> `run_*_generation()` | 每 10 条校验成功结果原子提交；任务结束后重载 Manager 并通知主窗口刷新；相性指定获取自 2026-10-20 起拆为「指定配对计算」（`SynergyPairDialog`，按状态筛选 + 按策略组装精确配对清单）与「落后相性刷新」（`SynergyRefreshDialog`，仅刷已有但落后的配对）两入口；RAG 增强发起前 `_rag_stale_hint()` 毫秒级预检语料欠账——索引「未构建/未完成」提示「本次生成不使用语料增强」并指路重建，语料/索引「待同步」（含编码器指纹不符）则进度框常驻黄字提示「生成内容可能不含最新调整」（均不阻断生成，1acaa76/b10e546）；过时与落后语料经检索器过滤与 `_drop_stale_skill_blocks` 双层防线不注入，运行时降级补注核心规则摘要（a2c3a29） |
| 数据管理 | `MainWindow._open_data_management()` | `DataManagementDialog` -> 输入"清空"确认 -> `DataManagementService` 备份 -> 批量保存/失败恢复 | 清空攻略和/或相性，保留时间戳备份并刷新关联页面 |
| 备份恢复 | 「数据」菜单 → `BackupRestoreDialog` | `backup_restore_service.list_snapshots()` -> 选择快照 -> `preview_diff()`（当前文件 + 最近快照键级差异）-> `restore()`（先 `snapshot_to_backups()` 自快照 -> 原子写替换） | 浏览 `data/backups/` 自动快照，预览键级差异后一键恢复；恢复前自快照实现双向可回退；坏备份在预览与恢复两侧都拒绝；跨文件引用组默认整组恢复到同一时间点 |
| 首启向导 | `main.py` 启动流 / 「帮助」→ 重看首启引导 | `should_show_state()` -> `OnboardingDialog`（段 1 环境自检 -> 段 2 模拟器连接与分辨率体检 -> 段 3 试识别）-> 失败时 `onboarding_fixes` 提供唯一可点修复动作 -> `mark_step()` / `mark_skipped()` 落 `config/.onboarding_state.json` | 三段体检每步失败给出唯一可点修复动作；界面明示"本工具只读屏幕，不操作游戏"；跳过/完成后不再自动弹出，版本升版则重弹 |
| 官方榜单导入 | `MainWindow._open_official_data_import()` | 对话框双页签分流（8d8bd62）：**图片导入**——暂停自动轮询 -> `OfficialDataImportDialog` 有序多选 -> `CaptureService.submit_official_import()` -> `OcrWorker` 队列 -> `OfficialDataImportService.import_pages()` -> `official_board_parser` 新旧版式识别/行分割/数字模板 + 排名顺序校验 + 名称兜底；**官网接口导入**——`OfficialApiImportService.import_latest()` -> 守护线程 `fetch_latest_hero_rankings()`（actapi JSON API 三段拉取 + 结构门禁）-> `build_outputs()` -> 名称词表门禁 -> 写前快照 + 原子写 + 逐组 `notify_official_outputs_written()` | 图片链路与常规 OCR 共享同一 `OcrWorker` 的 FIFO 队列（互斥由 `OcrService._import_busy` 串行化，并非独占 worker）；官网链路不占 OCR worker，先全量校验再落盘（任一门禁不过不写任何文件）；两链路产出同一组 5 份榜单 CSV、下游零感知；2v2 各页左右表分别合并到胜率、出场排行 CSV，放逐榜按页内左右顺序合并，图片链路全部校验后覆盖并生成带来源页的待复核数据 |
| 截图与 OCR | 推荐页操作或 `OcrService.poll_tick` | `PollCoordinator` → `CaptureService` →（`CaptureConnectionManager` 按连接形态）`AdbCapture.screencap_full()`/`screencap_raw()`（模拟器 ADB）或 `PcClientCapture.screencap_full()`（官方 PC 客户端 WGC+BitBlt）→ `OcrWorker` → 模板匹配 → `GeneralRecognizer`（含 B2 复核） | 将识别结果分发到推荐页或对局攻略页；整帧指纹检测闲置（连续 5 分钟无变化自动暂停，交互恢复）并服务帧静止整拍跳过（画面未变且上一拍同任务集全部拒识时不重复识别）；冷却期以仅模板匹配探测跟踪页面状态，拒识提前解除冷却；双形态图像源对下游管线无感复用 |
| 数据浏览与编辑 | `HeroBrowser` | `HeroListPanel` -> `HeroDetailPanel` -> `DataMutationService` -> Manager 保存 | 创建备份后写入对应 JSON，并在失败时恢复 |
| 巅峰赛选将 | `PeakSelectPanel._on_toggle_watcher()` | `PeakSelectWatcher.start()`（会话制挂起 + 清冷却 + 持有锁 + 作废在途轮询）-> 每 1.5s `_do_work()` -> `CaptureService.capture_for_poll()` -> `detect_selection_cards()` -> SessionGuard 世代校验 -> `CaptureService.submit_ocr_task()` -> `parse_pool()` -> `pool_updated`；候选期卡数回升拍扣住一拍复核（过场坏帧拦截）；`_refresh_resolutions()` 逐拍内容验证人工确认（宽限淘汰）；牌面退出两拍后 `board_exited` -> 主窗口衔接激活对局攻略页；`confirm_pending` 含牌面在位守卫；图片导入前校验旧人工确认 | 实时识别 2v2 牌面，展示候选池、禁选建议、实战配队；会话期间 `hero_selection` 持续挂起，仅 `stop()` 时恢复全部标准任务；停止/牌面退出时经 `_clear_session_state` 清空确认表与牌面引用 |
| 实战配队维护 | `PeakSelectPanel._open_combo_management()` / `CombosImportDialog` | `ComboManagementDialog` / `run_import()` -> `ComboManager` 增删改查（含逻辑删除/恢复） -> 座次解析 + position 交叉校验 -> 原子写 combos.json -> 导入结束弹「导入完成」摘要弹窗（925aa25） | 手工管理 / 外部工具导入合并（全量 / 按武将双页签），幂等 |
| 卡牌百科同步 | 「数据」菜单 → `CardSyncDialog` | `CardSyncService.check_now()`（后台抓官网手牌库）→ `card_baike.fetch_cards()` → diff 快照 → `apply_updates()`（确认应用）→ `card_sync_store` 持久化 | 更新确认对话框展示变更明细，确认后原子写入 `data/cards.json`，快照和变更记录落盘 |
| 数据新鲜度 | 状态栏 `DataFreshnessChip` | 信号驱动 + 目录监听：三类采集完成 / `ai_workflow.guides/synergies_changed` / 公告检查完成 + `QFileSystemWatcher`（data/ 目录 mtime 快照 500ms 去抖）→ `compute_freshness_report()`（`src/business/freshness.py` 逐武将核对，支持 `disabled_items` 禁用项）→ 芯片取色与菜单 | 胶囊按 7/14 天档位显绿/黄/红；点击弹「内容年龄 / 数据源周期 / 建议操作 / 监测项」菜单——建议动作（增量获取/指定获取）可点直达采集入口（忙碌 toast 拦截）；菜单末尾「语料状态」可点跳转行（有语料欠账且完整版才出现）直达知识库维护页，采集完成 toast 追加欠账尾串（1acaa76）；「监测项」5 开关（武将/攻略/相性/官方榜单/语料欠账提醒，取消项完全退出判定与显示，`_toggle_item` 经 `save_env_file` 写回 `DATA_FRESHNESS_DISABLED_ITEMS` 单键 denylist，最后一项守卫 + 判定层全禁 fail-safe 回全量，e7e59b0） |

### 数据完整性与只读恢复

`DataFacade.load_all()` 的职责不仅是读取三个 JSON，还包括返回 `LoadReport` 并保存至 `last_load_report`：

```
DataFacade.load_all()
  -> HeroManager.load() / SynergyManager.load() / GuideManager.load()
  -> 每条记录 model_validate()，坏记录和重复键记录为 DataIssue 后跳过
  -> _validate_references(report)
    -> 仅记录悬空相性、攻略归属和攻略关联 ID 的问题
  -> return LoadReport
```

`ComboManager` 在应用启动时由 `MainWindow.__init__` 独立加载 `data/combos.json`（`Combo` Pydantic 模型，key 为排序后的 `(hero1_id, hero2_id)` 二元组）。巅峰赛胜率仓库在首次页面渲染时按需懒加载 `data/巅峰赛胜率排行.csv` 和 `data/巅峰赛出场排行.csv`，数据源未落地时返回空 dict。

`card_sync_store` 管理 `data/card_snapshot.json`（`CardSnapshot` 卡片快照）和 `data/card_changes.json`（`CardChangeRecord` 变更记录），持久化卡牌百科同步的历史状态和变更详情，供 `CardSyncService` 在后台检查时做 diff 比对与确认后应用。加载过程不写盘，原始 JSON 和内存数据均保持不变。主窗口会向用户展示 `missing_reference` 问题，并仅在用户确认后通过 `DataMutationService` 创建备份、修复失效关联并保存；拒绝修复时保留原始数据。

### 进程与任务提交边界

`BaseFetchService` 的 QProcess 生命周期为 `_start_process()` -> `readyReadStandardOutput` / `readyReadStandardError` -> `_on_finished()` 或 `_on_error()`。stdout 先进入字节缓冲，只对完整换行行解码并交给子类解析，进程结束时再 flush 最后一行，避免 Qt 分块读取造成进度丢失或中文乱码。取消只调用 `kill()`，由 `finished` 信号统一清理上下文和发送状态，GUI 线程不做同步等待。成功以 CLI 退出码判定，AI CLI 有失败项会 `exit(1)`，不依赖 `RESULT: FAIL=` 文本协议。`_dispatch_stdout_line` 在转发每行 stdout 时同步用正则收集 `[i/N] 名字 FAIL` 行的失败项名到 `failed_items`，工作流出错弹窗据此在"查看详情"中列出失败武将/相性对清单。`_start_process` 为所有 QProcess 子进程统一注入 `MJS_QPROCESS_CHILD=1`（含 AI 子进程），使其不直写文件、stdout/stderr 交由父进程统一记录；429/length/JSON 等失败原因由父进程 `scraper/ai_generation.log` handler 的 `keep_debug=True`（级别固定 DEBUG、不跟随用户级别）保留，即使 root level≥WARNING 也不丢。AI 生成每批校验成功结果原子提交到 `guides.json`、`synergies.json`，失败项保留对应旧数据。

OCR 工作由一个 `OcrWorker` 串行队列执行。`OcrService` 管理轮询、冷却、退避与模板生命周期，`PollCoordinator` 负责轮询任务的后台编排、过期结果过滤、帧静止整拍跳过、冷却期探测编排和状态提交；`CaptureService` 通过单一后台执行器串行执行 ADB 连接和截图，手动截图与轮询不会并发访问同一会话。`match_guide` 由 `hero_selection` 命中一次性解锁，识别成功后停用，直到下次选将命中才重新激活；每次选将命中都会重置对局攻略页的自动跳转边沿，因此每局首次命中均可跳转。

**OCR 双套件引擎（B1，2026-10 切换）**：主引擎为 RapidOCR/PP-OCRv6-small（ONNX，随 rapidocr wheel 内置）；对未决识别槽位，`GeneralRecognizer` 调用 `engine_loader.get_recheck_ocr_engine()` 惰性加载复核引擎——与主引擎互为异构（主 v6 时复核 v4-mobile，v4 三件套经 `src/scripts/fetch_recheck_models.py` 从官方清单预取），在候选闭包内做二次确认。设备固定 CPU（GPU 已否决），det 参数显式 `limit_type=max/limit_side_len=960` 与生产画布同口径，ORT 线程钉为 `MUMU_OCR_CPU_THREADS`。配置参数 `MUMU_OCR_RECHECK_ENABLED`（默认 false）控制复核开关、`MUMU_OCR_PRIMARY_ENGINE`（默认 v6，可切 v4 作回滚档）控制主引擎。paddle/paddleocr 已全量退役。设计文档：`docs/design/ocr_engine_upgrade_eval.md`。

**轮询闲置自动暂停（2026-09 新增）**：`frame_fingerprint.py` 对整帧降采样为 32×18 灰度指纹（576 字节），MAD 阈值 3.0 判定画面是否变化。`PollCoordinator` 在闲置暂停 5 分钟（`IDLE_PAUSE_MINUTES=5`）后自动暂停轮询，用户交互（点击导航、打开配置等）触发恢复。配置参数 `MUMU_OCR_POLL_IDLE_PAUSE`（默认 true）控制开关。阈值校准工具：`src/scripts/calibrate_idle_threshold.py`。

**维护交互体验三项与提案重复合入防护、检索诊断补课（2026-12-23 晚新增，cfe06a4 / cfa4453）**：① **禁用态可见**（cfe06a4）——`style.py` 为四类角色按钮（primary/secondary/danger/ghost）补各自 `:disabled` 配色且排在各角色 `:hover/:pressed/:checked` 之后（优先级相同后写的生效，置灰不被状态规则盖回角色配色；此前的「主按钮禁用态」已知遗留根治）；维护台左栏行随任务整体禁用时行名置灰（`maintenanceItemName:disabled`，状态点保留色调）且光标由手形换回箭头（`_NavItem.changeEvent` 捕 `EnabledChange`）。② **数据段差异页去三处卡点**（cfe06a4，`diff_tab.py` 326 → 420 行）——统计行加类型筛选（全部/仅全自动/仅候选/仅校验点，`_apply_kind_filter` 只藏行不改勾选，统计与应用按整表计）与「全选/全不选」（只作用于筛选后可见且可勾选的行）；差异详情弹窗加「打开文档」（`QDesktopServices.openUrl`，无 .md 关联时提示给路径）；「刷新状态」按行身份 `_edit_key`（段+行号+类型+old 快照）保留勾选与确认值、去掉「刷新后将被丢弃」确认框（`RuleDocPanel.refresh_all` 删除确认分支）；确认值校验一次报全并恢复筛选定位第一条出错行。③ **批量 LLM 建议失败可定位重试**（cfe06a4）——`RefinementSession` 行状态新增 `failed`（`note_failed`/`failed_blocks`），清单标红「✕ 建议失败」，批量行「重试失败项（N）」只重跑失败块（`_suggest_all(blocks)` 参数化），失败汇总由模态框改为页内提示条。④ **提案重复合入防护**（cfa4453，`apply_rule_proposal.py` 396 → 442 行）——`apply_proposal` 跳过带 `merged_at` 的条目、返回值扩为 `(new_text, applied, present, errors)`；追加前查重（FAQ 按裁定列/表格行按整行/小节按标题行），内容已在文档记 `present`；全部已在母本时零写入只补标记 exit 0「无需写入」；`archive_proposal(path, merged_ids)` 条目原位记 `merged_at` + `.merged` 整批副本；提案工作台状态列回显「已合入」、不计入「合入已确认提案（N）」，结果条新增「无需写入」结局。⑤ **检索诊断补课**（cfa4453）——武将过滤框（`parse_heroes` 顿号/逗号/空白分隔，`DiagnosticWorker(heroes=…)` 硬过滤；`diagnose` 返回新增 `known_heroes` 提示过滤名不在语料）；候选表 9 列 → 11 列——新增「正文」列（trace 逐候选带 `text`）与「对照」列（`compare_runs` 对照同一条件上一次结果 `_LAST_RUNS`，标出新增/丢失/保留与丢弃转变，`summarize_comparison` 汇总「保留块 +a · −b · 去向变化 n 处」）；对话框 880×560 → 1180×640。详见第二十九章。

**RAG 生成链路加固、元规则分诊起草、语料有效性判定与知识库维护工作台改版（2026-12-11 至 12-23 新增，a2c3a29 / 90e1fba / fc632f7 / b10e546 / 6d61f88 / 40aa67f / 2caeed2 / 6257f0e / 1cad258 / 4e2146b / 8a2bc43 / 7bcaa6e 及 12-21/22 修复批）**：① **RAG 生成链路加固**（a2c3a29）——检索器 `hero_blocks()` 过滤 `is_current=false` 过时块、`search()` 增 `exclude_kinds`（跨类检索不再让本将/分类块占槽位），注入层 `_drop_stale_skill_blocks` 按当前武将库剔除落后技能块、`_skill_lines` 完整 `[块id]` 匹配、运行时降级补注核心规则摘要；`embedder.indexed_encoder_fingerprint` 只读直查索引库指纹，`corpus_freshness.index_state` 指纹不符即「待同步」，`collect_stale_hero_corpus` 提供内容级语料落后审计。② **元规则周更分诊起草**（90e1fba）——`rule_doc_triage_service` 维护分诊基线快照（`data/backups/triage_baseline/heroes.json`），按「武将×技能」粒度收集变更，`propose_rule_changes` 重写为逐条大模型分诊起草器（判定口诀+母本全文进系统提示词；平静周只推进基线 exit 0；通道不可用 exit 3 不写提案不推进基线）；`validate_proposal_item` 提案校验前移到起草与确认阶段（禁落自动同步统计段）；合入前置 `audit --strict`（exit 2 拦截）与收尾失败 exit 5；新增 `start.bat`。③ **语料有效性人工判定**（fc632f7 → 6257f0e/1cad258）——`corpus_validity_service` 对照官方调整逐条确认攻略/配队语料仍有效或判失效，写回语料块 `validity` 并绑 `content_md5`（重建后文本变化判定自动作废）；失效写 `is_current=false` 排除注入、翻案即恢复；判定按被调整武将归并可整将判有效、措辞级调整（只改标点空白）自动豁免；**AI 预判**（`validity_prejudge_service` + `prejudge_validity.py`，退出码 0/2/3）预判官方调整影响、结论只写本地缓存，预判只是建议绝不自动判定；写盘后 `rag_prompt.reset_retriever()` 作废进程内 Retriever 单例。④ **知识库维护工作台改版**（b10e546/6d61f88/40aa67f/be2638f/2caeed2/3140a37/4e2146b）——脚本按结果返回退出码（`maintain_rag` 0/1/2、`apply_rule_proposal` 0~5）翻成「成功/完成需留意/失败/已取消」四类结局结果条；`index_build_marker` 中断标记 → 索引「未完成」态 → 检索拒绝服务；状态栏「知识库」任务胶囊跨页可见；审计横幅升格为**本周待办条**（六步 ①数据源维护→②重建语料→③有效性判定→④索引精化→⑤元规则母本→⑥同步向量索引，展开三列清单）；索引精化与有效性判定改**页内工作区**（放得下才页内、放不下独立窗口跟随主窗口；索引精化只开独立窗口）+ 索引精化「待复核」范围与「确认仍有效」主按钮；主窗口关闭前先问 `confirm_close()`。⑤ **索引重建让路**（8a2bc43）——`retriever_lifecycle` 在重建任务前后释放/恢复本进程索引连接（修复应用内检索过之后重建必然失败），`mark_building()` 先于任何写入动作。⑥ **实战配队导入「按武将导入」**（7bcaa6e）——`run_import(hero_ids=…)` 任一端命中才参与合并、只增改不删除。⑦ 12-21/22 修复批：预判末次失败不白等冷却、结果条按意图键不被刷新冲掉、精化页筛空/自写盘/保存全部/取消精化计入进度分母等、`snapshot_to_backups` 同名快照微秒顺延、`script_runner` 启动失败原因进界面日志、`rag_curated` 旧语料读不出拒绝覆盖、`heroes.json` 畸形逐条容错。详见第二十八章。

**官网接口榜单导入、公告解析加固与发版门禁加固（2026-12-02 至 12-07 新增，ac7ef30 / 4a614a1 / 4e86393 / 8d8bd62 / a5eca65）**：① **官方数据导入官网接口模式**（8d8bd62）——新增 `src/scraper/official_source/hero_ranking.py`（162 行，actapi.ztgame.com/v1/mjs/GeneralMode 公开 JSON API，modes → periods → rankings 三段串行均经 `crawler.fetch` 复用如实 UA/robots 校验/重试；板块按名称匹配楚汉争霸/巅峰楚汉/武将放逐而不写死 mode_id，期数取 `default_period_id` 即官网默认展示的最新一期；errCode≠0、缺板块、缺榜、空榜、排名非法或重复、武将名为空、胜率榜缺 rate 或超出 0~1 任一发生即整批中止）与 `src/business/official_api_import_service.py`（158 行，`OfficialApiImportService` 守护线程内拉取 → `build_outputs` 构造与图片导入同构产物 → 名称门禁 → 写盘联动，结果经信号回 GUI 线程；先全量校验再落盘，词表按次加载非启动快照——同一会话内公告更新武将后无需重启即可过门禁；写盘逐组调 `notify_official_outputs_written`，合并成一次通知会漏标推荐指数待重建；中途 OSError 明示已/未更新文件）；官方数据导入对话框改「图片导入 / 官网接口导入」双页签（默认图片页，原链路不变），忙碌禁页签切换与关闭，组合根 `AppServices` 新增应用级共享实例；数据新鲜度芯片榜单建议文案改「建议通过「官方数据导入」更新最新榜单」。② **公告解析三处加固**（ac7ef30 / 4a614a1）——`STANDARD_HERO_NAME_RE`（2-10 字中文/间隔号）统一常规武将名形态，活动/联动模式武将（「《三国》刘备」）不入 `matched_heroes` 且调整章节非标准块头整块跳过防技能串位（全活动公告空匹配沿用 `mark_ready_if_updated` 收口，武将新鲜度不再被本地永远无法同步的活动武将压黄）；`BOND_ADJUST_RE` 截断「（羁绊调整）」子块（先收尾上一技能再置空 current，防覆写前一名武将技能原文——269 公告祝融夫人、285 公告司马懿两起实证）；`SKILL_NAME_LINE_RE` 改首字汉字 1-10 字兼容单字技能名（司马懿「忍」）。③ **精化审计分流兜底**（4a614a1）——`hero_timeline._event_skill_names()` 公开为 `event_skill_names()` 并修复三元表达式优先级缺陷（`skill=None` 被转字面量 `"None"`），`audit_service.collect_stale_curated` 分流条件由「skills 列表非空」改为「有效技能名列表非空」：列表非空但全为空串/None 的变更事件此前两头都不落（技能级收不到键、武将级兜底不触发），司马懿「忍」精化过期静默漏报，现正确落入 `curated_stale_possible`。④ **发版脚本加固**（4e86393）——release.py `RUNTIME_ARTIFACTS` 补齐五类运行时残留、新增交付目录顶层白名单断言（仅 `mjs_agent.exe` 与 `_internal/`）并在 purity_check / smoke_test 收尾 / make_zip 前三重把关；烟雾测试预置免责声明已接受状态（`_stage_smoke_disclaimer`，非交互 22 秒 smoke 不再被模态框阻塞）；发版流程接入 RAG 编码器指纹双端校验（`verify_rag_index_consistency` 核验集合指纹写入清单、`verify_rag_artifacts` 只读 sqlite3 复核包内 chroma.sqlite3 与 model.onnx 匹配，拦截 `--skip-build` 漏放异源索引）；mjs_agent.spec 补排开发机个人状态文件与显式收集 `windows_capture`。⑤ `char_info_cache.json` 437 → **472** 字（补齐 11 名新武将 16 字并折入 19 个运行期误读字）。详见第二十七章。

**公告链路收口、技能拆分语义恢复与轮询探测去抖（2026-11-22 至 12-01 新增，1d96a85 / 32cc939 / 195f212 / 78d98e2 / 5747bae / 4ed102b / a2eee24 / 99d0d78）**：① **公告消费按实际落盘武将收口**（78d98e2）——指定采集子进程保存 `heroes.json` 后输出 `[写入武将] id,...` 回报行（父进程 `_WRITTEN_LINE_RE` 行首锚定解析——子进程日志与 print 共用 stdout，不能依赖它是最后一行；紧随保存输出，其后头像下载可能异常退出，已写盘数据不应被当作未更新），`HeroFetchService` 解析为 `written_hero_ids` 并维护 `requested_hero_ids`（`_start_process` 每轮启动清空，防残留让无关采集算出假「未更新」），协调器 `_split_written()` 只按实际写入的武将消费公告/差异/基线（未回报时全部不消费），未写入武将 toast + 日志说明；配套 `incremental.run()` 替换模式改 `replace_ids ∩ validated_ids` 只删校验通过者（解析/校验失败武将保留本地旧记录——只是没更新，不是下架）。② **公告解析与状态机收口**（99d0d78）——`NEW_HERO_LINE_RE` 新增可选括号说明组（「刘裕（战令武将）」形态取裸名，第九赛季公告战令/大将军武将不再漏采）；`mark_ready_if_updated()` 对有武将章节但 `matched_heroes` 为空的 PENDING 公告直接置 APPLIED（无可等变更与可消费对象，横幅不再常驻）。③ **检查失败不覆盖已知差异**（4ed102b）——`_on_check_finished()` 仅 `baike_ok=True` 才更新 `_last_diff`：百科没取到的检查 diff 是空占位，按空覆盖会清空内存清单并让横幅指纹记 0，下次成功检查差异「变多」会把已关闭横幅自己顶回来。④ **确认框提示口径统一**（a2eee24）——全不勾 toast 统一「本次未更新任何武将，下次检查仍会提示。」按 `official_ok` 加前缀、按候选 `content_hash` 可达性加忽略指引（候选出现恰因百科已更新，提示不得说成「百科尚未同步」）；副标题忽略指引仅在入口可用时出现；详情按钮初始禁用、按选中候选 `official_full` 启用（无官网全文时差异页只剩本地一侧会被误读为「官网删光了」，`_show_detail` 禁用入口双击不绕过）；忽略按钮 `official_ok` + `content_hash` 双门控。⑤ **技能拆分语义恢复**（5747bae）——`split_skill_desc` 正文改先攒 `current_parts`、攒到内容才写 `sections`（同名标题后者有正文才覆盖、无正文不清空），段边界切片 `_BR_SPLIT_RE` 扩为 `_BLOCK_SPLIT_RE`（`<p>` 开标签可带属性 + `<br>`，标题的 `<p>` 前夹游离文字时标题词不再粘进正文片）。⑥ **轮询探测去抖**（a2eee24）——冷却期探测拒识改连续 `PROBE_LEAVE_CONFIRM_TICKS = 2` 拍才解除冷却（单拍拒识可能只是弹窗/动画短暂遮挡），帧静止整拍跳过为确认拍让路（`_last_probe_rejected` 例外不跳过）。⑦ **维护台与判定健壮性**——`SuggestController.stray_result_ready` 迟到结果隔离（取消轮结果不计新一轮进度/不回填编辑框，a2eee24）；`corpus_freshness.task_states()` 源/输出 mtime 改 `stat()` 一步取 + `FileNotFoundError` 捕获（exists→stat 两步缝隙会撞 UI 入口，32cc939）；范围按钮魔法索引解耦 `_scope_buttons`（195f212）、单数版 `_refinement_focus_query` 死代码删除（1d96a85）；监测项守卫只数可判项（corpus 不计入「至少一项」）+ 非 UTF-8 config.env 写回单独提示（78d98e2）。详见第二十六章。

**公告全不勾零消费与维护台双运行器互斥（2026-11-21 新增，2448bc7 / 6a9a35d / f27dfe3）**：① 武将更新确认框「全不勾+确定」改为**零消费**（2448bc7）——原「全取消视为已查看」整批消费与界面"未勾选武将下次检查仍会提示"的承诺矛盾（勾了武将说会再提示、什么都不勾反而全部吞掉），根治为：`AnnouncementService.mark_applied()` / `AnnouncementManager.mark_applied()` 签名收敛为 `hero_names` **必填**、整批消费分支删除（快照一律 `_merge_snapshot_baseline()` 合并式前移），全不勾时协调器不调 `mark_applied`、公告与差异原样保留、不刷新横幅/对话框，采集成功 toast 尾串追加「未勾选的武将下次检查仍会提示」；全不勾 toast 按 `official_ok` 分流文案（6a9a35d）——正常模式引导忽略名单入口（可达），降级模式只说明「官网数据获取失败，本次未做更改」（忽略入口在降级模式下已禁——候选无 `content_hash` 写入无法匹配压制，不给不可达的指引）。② 知识库维护台**双运行器互斥**（f27dfe3，P1-3）——`rag_maintenance_panel`（语料/索引构建运行器）与内嵌 `rule_doc_panel`（元规则脚本运行器）共享底部日志与执行历史快照（单一 `_active_run`），并发会让快照归属错乱：宿主构造注入 `RuleDocPanel(external_busy_check=lambda: self._runner.is_running())`，`_run_script()` 检查自身 + 外部任一在跑即拦截；`_run_module()` 忙守卫扩为 `_runner.is_running() or _rule_doc.is_script_running()`；元规则脚本 `script_started/finished` → `_set_busy(True/False)` 联动锁页面执行入口（`set_scripts_enabled` 管外壳「刷新状态」按钮，子页签按钮由入口拦截兜底）；新增公共方法 `is_script_running()` / `set_scripts_enabled()`。③ 并补探测命中拍生产路径回归断言（P1-4，`test_poll_coordinator`）。详见第二十五章。

**知识库维护台体验增强、公告武将粒度精确消费与语料欠账联动（2026-11-19 至 11-20 新增，eab529d / 6db5355 / bd0ee62 / c0ef7a8 / dc377e6 / 4367444 / e435cb0 / 4ff8d68 / 1acaa76）**：① 知识库维护台五笔增强——左栏 10 → 11 项新增「向量索引」（`index_state()` 按段目录文件 mtime 三态判定 + 待同步 ↻ 经 `_on_rebuild_requested()` 分派 `src.rag.indexer` 全量重建 + `_run`/`_run_index` 抽出公共 `_run_module()`，eab529d）；执行日志历史回看（内存快照 10 条丢最旧 / 单次正文 10 万字符截断，历史下拉弹 `readonly_viewer_dialog` 只读查看器回看完整输出，6db5355）；只读语料行点击升级内容查看器（`.md` 伴文件全文 / json 前 50 块摘要降级）+ 修复向量索引行点击静默无反应（`_show_index_meta()`）；审计横幅超 3 条「展开全部（还有 N 条）」展开收起；审计三类时效条目 `target` 挂结构化命中清单（bd0ee62），跳转经 `_refinement_focus_queries()`（技能名优先、去重保序）传入 `IndexRefinementDialog(focus_queries=…)` 定位（自动切「全部」范围 + 立即过滤），总览条「过期复核 i/N [下一条 ▸]」环形逐站导航（c0ef7a8）；批量 LLM 建议非模态进度小窗 `suggest_progress_dialog`（进度/失败数/最新完成 + 取消善后，`SuggestController.is_single` 单块按钮「建议中…」反馈，dc377e6）。② 公告武将粒度精确消费（e435cb0）——修复"勾选武将级、消费批次级"错配：`Announcement.applied_heroes` 消费记录 + `mark_applied(hero_names, hero_ids)` 名单消费（提及武将全部消费完才 APPLIED 否则保持 READY）+ `_merge_snapshot_baseline()` 基线合并式前移（只前移已消费武将哈希，跳过武将下次检查仍提示）+ 协调器 `_pending_consume` 勾选名单传递链与 `_filter_consumed_diff()` 内存 diff 精确剔除 + 公告流程移除 `incremental` 阶段（新增武将按官网 id 统一指定采集）+ 横幅标签过滤已消费项；确认框 `official_ok` 激活为活信号（4ff8d68，官网失败降级提示条统一解释摘要缺失/忽略禁用/无目标禁勾），无采集目标候选灰显禁勾、内容一致候选默认不勾、全取消 toast 引导忽略名单。③ 语料欠账联动（1acaa76，P0-2）——新增 `src/business/rag/corpus_freshness.py` 判定单一事实源（`task_states(with_counts)` 毫秒级快速路径 / `index_state` / `stale_summary` 欠账摘要 / `rag_generation_enabled` 隔离包装），采集完成 toast 追加「N 项语料待重建」尾串、数据新鲜度芯片菜单「语料状态」可点跳转行直达维护页（`MainWindow._goto_rag_maintenance()` 桥接，预算 630→639）、AI 生成发起前毫秒级预检并以进度框常驻黄字知情提示「生成内容可能不含最新调整」（经典模式 / RAG 关闭 / 全部最新均不提示，不阻断生成）。④ 技能描述拆段纯文本标题等值判定（4367444）——`split_skill_desc` 重写为逐行混合式（按 `</p>` 切行、行内 `<br>` 切片、标题纯文本匹配词表），空正文标题段不参与认领 + prelude 兜底 + `transform` 空描述告警，存量输出逐字节一致（`hero_content_hash` 不变），实网对照 201 武将 499 技能仅 3 条差异且全部为修复。

**公告横幅关闭指纹、配队导入完成提示与分类管理详情实名化（2026-11-15 至 11-18 新增，40c4666 / 925aa25 / 5f5268c / a5fde97）**：① 公告横幅右侧新增「×」关闭按钮（`MainWindow` 装配，`ROLE_GHOST`；`main_window.py` 行数预算 626→630），`AnnouncementUpdateCoordinator.dismiss_banner()` 记录关闭标记，`_update_banner_fingerprint()` 在 `_refresh_banner()` 三个调用点（检查完成 / 采集完成 / 更新预备）统一维护状态指纹——已见公告 `stable_key` 集合 + 百科差异总量 + READY 公告数，先判后记；仅当出现未见公告、diff 总量增大或 READY 数增多（任一）才解除关闭重弹，规避"更新成功后 diff 归零误重弹"陷阱，pending→ready 升级（含 `current_names` 兜底路径 diff 不变场景）靠 READY 计数捕捉。② 实战配队导入结束（含写入 0 条）弹「导入完成」模态框——`CombosImportDialog._show_result_box()` 正文为 `_build_summary()` 条数摘要（源/写入条数、座次解析四计数、非空明细块），完整报告经 `setDetailedText` 折叠复制，点确定 `accept()` 关窗；失败路径维持 critical 弹窗且对话框不关闭。worker 引用治理：`_on_accept` 补连 `worker.finished → _on_worker_finished()`，线程结束即置 `_worker = None`——worker 经 `finished → _retire` 自回收（deleteLater），残留引用会让 `reject/_on_accept` 的 `isRunning()` 触已删 C++ 对象抛 RuntimeError（对话框关不掉、每次点击重复报错）；写法对齐 `retrieval_diagnostic_dialog` / `hero_tab` 先例，全库同模式七处仅此一处漏清引用。③ 分类管理详情实名化：`HeroClassificationRepository.heroes_in_category()` 反查内存态归类，`CategoryTab` 详情区改展示「该分类下的武将」实际名单（badge「已归类 N 名」零计数隐藏、超 8 名收起/展开、切换选中自动收起）；随后 `ClassificationCategory.typical_heroes` 字段彻底移除（`CategoryEditDialog` 撤表单行、详情页撤「（典型）」后缀与「典型（未归类）」差集提示；数据文件一次性迁移清洗，pydantic 宽松配置兜底旧格式加载；RAG 语料生成与 LLM 建议归类均不消费）；宿主 `_hero_tab.changed` 改接 `_on_hero_tab_changed()`（刷新分类管理详情 + 标记未保存）。④ 势力配色新增「刘宋」专属色 `#363636`（18 → 19 势力），`config/faction_colors.json` 统一多行缩进格式。

**帧静止整拍跳过与冷却期探测（2026-11-14 新增，9dea904 / d1ff679）**：每拍指纹判同后，画面与上一拍一致且上一拍同任务集（全速集 + 探测集合成的 `poll_signature`）全部健康拒识时，本拍整拍跳过识别（含 `match_guide` 兜底 OCR）——同一帧对各任务的模板匹配结论必然相同；指纹计算不再受 `MUMU_OCR_POLL_IDLE_PAUSE` 开关控制（实测约 7ms/拍）。`hero_selection` 命中进入冷却后，`OcrService.due_probe_tasks()` 返回冷却中的活跃任务，经 `recognize=False` 仅模板匹配的轻量探测（结果带 `probe=True`，不计入 `has_match`，避免闲置暂停计数被每拍命中清零）跟踪页面状态：探测命中只维持冷却（不重设冷却/不激活对局任务/不跳页/不灌推荐），拒识即 `clear_task_cooldown("hero_selection")` 提前解除冷却恢复全速识别。

**未决错法频次记录（2026-09 新增）**：`pending_stats.py` 记录 OCR 未决错法频次与人工确认答案，供白名单配置界面消费。双事件流（识别线程 `record_pending` + GUI `record_confirmation`）汇入同一文件 `data/ocr_name_pending_stats.json`。60 秒节流窗口防虚增，原子替换写入。

**三板块共享一次截图（2026-09）**：选将推荐、巅峰赛选将、对局攻略三个板块的识别由同一次截图驱动——`OcrService.poll_tick` 触发 `PollCoordinator._on_poll_tick()`，后台线程一次截图后并发派生三条判定路径（固定 ROI 的 `hero_selection`、对局攻略页 `match_guide`、内容驱动的巅峰赛卡位检测），**不做三张截图**。`hero_selection` 在单拍内最多被消费一次，避免同一次识别结果既刷新推荐页又重复触发自动跳转。官方榜单导入的互斥不靠独占 worker，而是由 `OcrService._import_busy` 标志串行化，与常规轮询任务共享同一 FIFO 队列。

**截图提速（2026-09）**：`adb_screen.py` 新增 `screencap_raw()` 方法，直接返回 PNG bytes 跳过 PIL 解码；`CaptureService.capture_for_poll()` 直接返回 numpy 数组，避免轮询路径的冗余 Image 转换。配置参数 `EMULATOR_SCREENSHOT_MODE`（`auto`/`raw`/`png`）控制模式（旧 `MUMU_SCREENSHOT_MODE` 回退读取），`auto` 为默认（raw 优先，失败自动回退 PNG），1440p 实测每拍省约 1.3 秒。

**竞态守卫三原语（2026-10 定稿）**：`src/business/recognition/session_guard.py` 收口全仓手抄的令牌/世代/忙碌守卫——`SessionGuard`（世代计数器，`begin()` 作废旧世代、`current()` 快照、`is_current(token)` 校验）、`BusyGate`（忙碌闸，`acquire()` 锁内检查+置位原子、忙时拒绝、`release()` 幂等）、`OneShotToken`（一次性令牌，`mark()` 置位不可复位）。全仓五处裸旗标语义不变收口：OCR 在途轮询拍 `_poll_gate`、公告更新阶段 `_phase_gate`、模拟器操作与截图服务关停 `_shutdown_token`（两处）、巅峰赛会话世代 `_session_guard`。语义单测 `tests/test_session_guard.py`。

**CaptureService 连接域出仓（118f59c）**：ADB 连接域（配置热更 / 会话状态 / 连接编排 / 两把锁）出仓为 `src/business/emulator/capture_connection.py` 的 `CaptureConnectionManager`（191 行，非 QObject 纯对象，状态经构造注入回调广播、emit 留在 QObject 宿主）；`capture_service.py` 575→479 行变一行薄委托，对外 API 与信号零改动。两把锁职责：`_session_lock` 护内存态（锁内只做纯内存操作）、`_adb_io_lock` 串行秒级 ADB IO（超时重试最坏约 45 秒），两锁不嵌套。

**数据新鲜度判定（ae92c1d）**：`src/business/freshness.py`（449 行，无 Qt 依赖）按 [0,7) 绿 / [7,14) 黄 / ≥14 红档位判定武将/攻略/相性/榜单四项数据年龄；武将项**逐事件逐武将核对**（事件落后 ⇔ 武将缺失或 `last_updated` 早于事件日期，批次按公告 ref 去重），修正旧全局 max 对比的"指定获取洗绿/混合批次只推增量"误绿漏报；建议动作按缺失→增量获取、过期→指定获取路由，混合批次双给；时间轴不健康退化为纯年龄兜底。UI 消费方为状态栏 `DataFreshnessChip`（六路服务信号 + QFileSystemWatcher mtime 快照 500ms 去抖，无轮询定时器）。配置键 `DATA_FRESHNESS_TIMELINE_STALE_DAYS`（默认 14）。

**RAG 编码器 ONNX 化（2081b5b）**：检索/建索引默认编码器从 sentence-transformers（torch）切换为 onnxruntime——`src/rag/embedder.py` 抽象层 `OnnxEmbedder`（CLS 池化 + L2 归一化，`tokenizers` 直读 tokenizer.json，三件套 `model.onnx / tokenizer.json / sha256.json` 侧车哈希构造期熔断）+ `STEmbedder` 回滚档（`RAG_EMBEDDING_BACKEND=st`），`get_embedder()` 单例派发；运行期不 import torch 栈。三件套由 `python -m src.scripts.export_embedding_onnx` 导出（opset 18 + 动态轴，与 ST 分词逐 token 对齐）；对齐门禁 fp32 逐条余弦 ≥0.999。索引重建改整目录 rmtree（清理孤立段，80.9→14.8MB）；发版四连门禁强制"语料-索引-编码器"同源（见 18.6）。

**子进程启动失败终态契约（14bffaf / 07606ce，VUL-B2-001）**：Qt6 对 `FailedToStart` 只发 `errorOccurred` 不发 `finished`，`ScriptRunner._on_error_occurred()` 因此统一收尾（停看门狗 + `deleteLater()`），并区分两种时序——Windows 上 `CreateProcess` 同步失败（`_start_pending` 标记内发生）以返回值 `False` 表达、不发 `finished`（"没启动成功"不该走"已结束"语义，否则调用方会在"启动失败"与"任务已结束"之间收到自相矛盾通知）；Linux 上 `fork` 成功而 `exec` 失败经启动管道异步回报，补发 `finished(FAILED_TO_START_EXIT_CODE=-1)` 兑现"返回 True 必收到一次终态"。状态必须在 `start()` **之前**提交（`_proc` / `_watchdog` 先就位），否则 `_on_finished` 清理全部落空，残留僵尸 QProcess 与永不停止的看门狗——后者到期会 kill 掉当前正在跑的另一个健康进程。

**看门狗树杀与延迟复查（f27d41b / f1b13f8）**：`_kill_process_tree()` 用 Windows `taskkill /PID /T /F` 树杀（子脚本拉起的浏览器/同步进程不再孤儿化），`WATCHDOG_RECHECK_MS = 2000` 后复查一次——`taskkill` 返回只代表"已派发"而非"已结束"，仍运行则直接 `proc.kill()`；复查绑定具体 proc 对象而非读 `self._proc`，避免误杀后续新任务。取消链路在 `Starting` 状态下 `kill()` 会在事件循环内原生 abort，改由 `started` 信号到达后补杀。看门狗从"30 分钟绝对超时"改为"无进度上限"（f1b13f8），长清单浏览器模式任务不再被误杀。

**主窗口退出杀抓取进程树（1d8334a，VUL-B2-002）**：`closeEvent()` 新增 `shutdown_fetch_services()`——QProcess 随父对象析构不杀子进程树，浏览器模式会孤儿化 Edge/node 并锁住 `data/edge_profile`，下次启动报 locked。

**AI 批量生成 OS 级互斥锁（9180cf0）**：`src/scraper/ai/generation_lock.py` 用 `msvcrt.locking`（Windows）/ `fcntl.flock`（POSIX）对锁文件第 0 字节加非阻塞独占锁，保证同一时刻只有一个批量生成任务运行（生成结果是"启动时快照 + 全量覆盖"分批提交，两个生成进程并发会静默抹掉对方已提交成果）；持有者 pid+时间写旁路 `*.holder` 文件（Windows 字节锁会拒绝其他句柄对锁文件的常规读取）；锁文件不可用时降级为哑锁（`fd=-1`）放行并告警，不因锁机制故障阻断生成；持有进程退出（含崩溃断电）锁由 OS 自动释放，无残留锁需人工清理。

**robots.txt 规则执行与如实爬虫标识（9180cf0 / 29ae6d6）**：robots.txt 随抓取存档到 `logs/robots_cache/`（24 小时内不重复请求），并在每次抓取前按已解析规则校验目标 URL，被 `Disallow` 的路径拒绝抓取（公告接口与图片域名按各自 robots.txt 校验；robots.txt 获取失败时放行并告警）。官网采集 User-Agent 由浏览器伪装改为如实爬虫标识 `mjs-agent/1.0`（附项目地址），`fetch_recheck_models.py` 用 `mjs-agent-fetch`。自动化访问披露写入 TERMS.md 第 7 节（Playwright 附加 `--disable-blink-features=AutomationControlled`、相邻两次生成随机休息 60~180 秒、使用者自行承担账号/访问限制风险），TERMS.md 版本 1.1 → 1.3，`DISCLAIMER_VERSION` 同步 1.1 → 1.3。

**坏文件留底与保存守卫（f206eed / cf923f4）**：`JsonRepository` 新增第四基元 `preserve_corrupt_file`——坏结构先留底再降级，不静默丢弃；`DataManager._record_issue()` 增加 `from_disk` 参数语义与 `_corrupt_preserved` 幂等标志（同一坏文件只留底一次）；`save_payload()` 新增加载完整性守卫，阻断半加载对象覆写正式数据。推荐指数 stale 判定改为纯读路径（`>=` 且不再写回状态）。

**备份恢复消费端（eead74c / 062071a）**：备份**产生方**已覆盖全部数据写入路径（编辑事务、配队导入覆盖、坏文件留底、AI 生成与官网采集覆盖前快照），`src/business/maintenance/backup_restore_service.py` + `src/ui/data_admin/backup_restore_dialog.py` 补上**消费端**。安全语义：恢复前先 `snapshot_to_backups()` 快照当前状态（恢复到更坏的状态也能再恢复回来，双向可回退）；恢复用原子写替换目标文件，失败时原文件不变、不产生半截文件；坏备份（结构损坏或含校验失败记录）在预览与恢复两侧都拒绝，禁止把坏备份覆盖到好数据上；武将/相性/攻略存在跨文件引用，单文件恢复会造成引用失配并诱导失效关联修复删数据，故确认时默认提供整组恢复到同一时间点。同批封堵三条数据全灭路径：修复清空、导入覆盖、回滚误导。

**首启向导三段体检（6962151 / 12c7efb）**：`src/config/onboarding_state.py` 持久化三段状态到 `config/.onboarding_state.json`（`ONBOARDING_VERSION="1"`，`steps` 记录 env/device/recognize 完成时刻），状态文件缺失/损坏/版本不符一律按"未完成"处理（与 `disclaimer_state` 同容错口径），`skipped=True` 后不再自动弹出；升版意味着引导内容实质变化，所有老用户都会重新看到。`src/ui/app/onboarding_dialog.py`（551 行）一页式三段，合规边界写死在模块 docstring：只做只读检查文件与依赖、通过 ADB 读屏、调用 OCR 识别，界面明示"本工具只读屏幕，不操作游戏"。`main.py` 在 `show()` 之后调用 `should_show_state()`——预热已返回、事件循环尚未接管，两者不并发抢 GIL；正常路径向导最早 90~120 秒后才构造，22 秒 smoke 窗口看不到它，故提供 `MJS_ONBOARDING_FORCE=1` 强制在预热前弹出（此时先 `splash.close()` 避免 StaysOnTop 遮挡）。

**巅峰赛卡位漂移抑制与漏检扣帧（8020da8 / 62c5c23）**：`card_grid_detector` 卡位检测参考几何（`ref_w`/`ref_h` 中位 + `_split_rows_by_gap` 行划分）+ 主路径归一 `_normalize_card` 抑制逐拍漂移 + `_refit_card_width(min_run_ratio=0.8)` 宽度修正 + 排布合理性校验 `layout_is_plausible` / `board_row_sizes`；`peak_select_watcher._restore_missing_cards` 在漏检拍补齐，`BOARD_EXIT_TICKS` 由 2 调整为 4（转场误退出治理）。

**数据新鲜度阈值可配置（1dc08d5，TD-A6-001）**：档位周期由写死 7/14 改为 `DATA_FRESHNESS_STALE_GREEN_DAYS`（默认 7）/ `DATA_FRESHNESS_STALE_RED_DAYS`（默认 14）——官方榜单约每半月更新，7/14 写死会让榜单长期停在黄/红并盖掉武将信号。同批新增新鲜度损坏留底、注解保存回滚、冷却闸门收口。

**访问冷却与并发守卫（d5cceeb）**：`src/business/access_cooldown/check_cooldown.py`（106 行）统一公告域官网访问的冷却限频与并发守卫。

**官方 PC 客户端直连（ed8b4ac，2026-10-25；入口自 `f48c9b0` 起暂隐藏）**：新增 `src/capture/pc_client.py`（577 行）——不经 ADB 的第二条图像源，枚举官方 PC 客户端窗口（进程 `mjs.exe` + 窗口类 `UnityWndClass` 双条件，标题仅展示；三态：未启动提示 / 单窗自动选定 / 多窗 UI 显式选择，不支持多开）并只读其画面。采集主路径 Windows.Graphics.Capture（`windows-capture==2.0.1`，Win10 1903+，遮挡可采集），WGC 会话**窗口句柄定向**（库的标题连接为子串匹配，"名将杀 Agent" 包含"名将杀"会命中工具自身窗口，真机事故后句柄定向根治）+ GDI BitBlt 客户区裁剪兜底（PrintWindow 真机取证稳定失败不采用）+ 黑帧双指标检测（均值 <8.0 且近黑占比 >98% 同时命中）与窗口化引导。`PcClientCapture` 接口对齐 `AdbCapture`，`CaptureConnectionManager` 按 `emulator_type=pc_client` 构建后下游 OCR 管线无感复用；设备页顶部「模拟器 / 官方 PC 客户端」单选双形态（PC 形态隐藏品牌与 ADB 区块、设备下拉复用为窗口候选列表、`EMULATOR_BRAND` 品牌记忆）。进程级 Per-Monitor-V2 DPI 声明硬前置（未声明进程在 >100% DPI 屏上坐标被系统谎报）。**模块全程只读窗口画面，不向客户端或系统发送任何输入（法律红线）**。**入口暂隐藏（`f48c9b0`，2026-10-25）**：直连画面排版与模拟器端存在界面元素位置差异（非分辨率/配色问题），模板与 ROI 均按模拟器端排版标定，直连画面下自动轮询持续空转（识别前置相似度 0.79 < 0.80 闸门阈值，读字环节从未执行）；同页多套模板/ROI 变体适配方案已评估并暂缓，决策原因与解冻步骤在代码注释留档，恢复入口仅需还原一行控件可见性，`pc_client.py` / `CaptureConnectionManager` 采集与识别链路本身零改动。设计文档：`docs/design/pc_official_client_capture_design.md` / `pc_official_client_requirements.md`。

**多模拟器五品牌连接（8f2e70a / feee42b / 514b4f8 / 4eb3445 / 282ed5b，2026-10-24/25）**：`src/capture/` 原单文件探测模块拆包为 `src/capture/emulator_discovery/`（函数式注册表 `EMULATOR_DISCOVERY_MODULES`，每品牌统一契约 `discover_devices(retries)` / `find_adb()`）——MuMu（MuMuManager JSON）/ 雷电（ldconsole list2 + 5555+2n 推导）/ 夜神（NoxConsole list 七列 + netstat 按 VM PID 精确关联端口）/ 逍遥（`.memu` 配置直读，MEmuConsole 为 GUI 无 stdout 的死路径已移除）/ 蓝叠（注册表 BstAdbPort → bluestacks.conf，国内版 5.22 适配）+ `port_scan.py` 端口段兜底（8 并发，结果标注"品牌未验证"防 5555 共用端口误标）+ `console_utils.py`（UTF-8→GBK 解码 + 进程反查）。`AdbCapture` 品牌参数化（`emulator_type` 构造参数；端口 0 时按品牌自动探测唯一实例）+ `connect(validate_capture=)` 连接后截帧校验 + `_reconcile_emulator_serial()`（雷电等 adb 主动扫描区端口双查 `emulator-<n>` 序列号）。配置键 `MUMU_*` → `EMULATOR_*` 平滑升级（`default_from` 回退旧键）+ `EMULATOR_BRAND`，env 键元表 32 → 38 键。探测提速（真机计时）：逍遥 10.5s → 0.08s、雷电/夜神 3.8s → 0.6s，五品牌全部 <1s。

**官方榜单导入提速（366303c / 28fa11b / 8c0f871，2026-10-24）**：①拼接长图兼容——`official_board_parser.split_stitched_image()` 把 20261022 拼接长图按静默带切分为补边虚拟分页（std<8、带长 ≥40px 区分旧版长图行隙 15~19px；每栏 ≥30 行结构校验拦截头部图例区伪段），导入服务切分归一化后复用既有分页链路，行截图坐标经段 y 偏移还原；②单格识别 2× 快通道——`_fast_numeric_cell`（纯排名/胜率格式）/ `_fast_name_cell`（词表精确命中）置信度 ≥0.90 才采信，未过门回退 4× 双候选原路径，精度下界不变，整板导入提速约 4.6 倍；③待复核行截图改为仅保留武将名称格（原整行画面无复核价值）。

**控制台日志队列化与杂项修复（79fc4a0 / 39ec62b / 4bd9586，2026-10-24）**：①`logging_config._QueuedConsoleHandler` 把控制台写移出调用线程——Windows 经典控制台快速编辑选中会无限期阻塞 `WriteConsoleW`（GUI 主线程在 `logger.info` 上悬死的卡死事故根治），文件 handler 仍同步落盘；②`AnnouncementService` 公告检查与获取武将变更冷却窗口分立（`_gate` / `_prepare_gate` 各自 60 秒，公告检查后首次获取武将变更不再被牵连）；③`BaseFetchService._on_finished` 完成钩子重入进程保护（钩子经直连信号同步发起下一阶段时不误释放新 QProcess，消除 0xF291 强杀）；④爬虫 robots（5s）/头像（15s）下载超时与主数据（30s）解耦。

**第 18 批命名债清偿与结构域出仓（65dff21，2026-11-06）**：`src/scripts/rag_common.py` → `rag_script_io.py`、`src/scripts/snapshot_common.py` → `rule_doc_snapshot.py`；备份预览解析缓存（`BackupRestoreDialog` 键级差异解析结果缓存，避免重复快照反复解析）；待复核会话损坏防御（`OfficialImportReviewDialog` 会话状态损坏时降级而非崩溃）；9 处测试去冗余前缀。

**相性重载对文件被删误判修复（69fe226，第一轮审查 P3-1）**：`_reload_stale` 的 OSError 分支改判「已变化」并放弃写回——原分支判「未变化」会在重载完成时把启动时旧快照（或空数据）写回内存，经 UI 保存复活已被删除的文件，消除该残留路径。

**doctor 体检下沉 + 首启向导去越层（28ce24f，第 18 批审查 P1）**：doctor 体检逻辑自 `src/scripts/doctor.py` 下沉至 `src/business/diagnostics/`（`doctor_checks.py` 各检查组纯函数 + `data_repo_status.py` 私有数据仓状态判定），`doctor.py` 仅作 CLI 入口消费业务层；首启向导解除对 `scripts` 顶层入口的越层引用（`onboarding_fixes` 改经业务层/配置层调用，符合 Import contracts 分层）。

**数据域保护对齐（a5c1a37 / b24cfbd）**：`DataManager.save` 新增 `force` 参数显式豁免保存守卫（默认仍守卫）+ 来源标记；`CardRepository` 补置位与读写锁（防止并发读看到半写入状态）；写盘模式文档化。配套守护测试覆盖守卫触发与 `force` 豁免路径。

**配置域 mumu_*→emulator_*（3615e54，第 16 批二轮命名拍板项）**：模拟器**连接域**全量更名——`src/ui/configuration/mumu_config_dialog.py` / `mumu_config_sections.py` / `mumu_device_page.py` / `mumu_recognition_page.py` → `emulator_*`；`src/business/emulator/mumu_config_coordinator.py` → `emulator_config_coordinator.py`；配置键 `MUMU_ADB_PATH` / `MUMU_ADB_PORT` / `MUMU_SCREENSHOT_MODE` → `EMULATOR_*`（`default_from` 回退旧键，持久化始终写新键）。**`MUMU_OCR_*` 系列键保留不改**（本轮仅更名连接域，OCR 域键名稳定）。

**新模块落地（9864ec4 / ba139f6 / 7319d50 / 85804ce / 977a8dc / 65dff21）**：
- `src/capture/probers/` → `src/capture/emulator_discovery/`（`9864ec4`，函数式注册表与五品牌探测器一并迁入新包名）
- `src/business/common/` 解散（`7319d50`）：`check_cooldown` 独立 `src/business/access_cooldown/`、`script_runner` 与 `task_ledger` 合组 `src/business/execution/`（新增 `process_termination.py` 看门狗树杀原语）；`task_ledger` 随后下沉 `src/config/`（`85804ce`，修复 Import contracts 越层违规）
- `src/ocr/ocr_loader.py` → `src/ocr/template_registry.py`（`ba139f6`，模板单例模块改名 + 词表候选规则收口）
- `src/business/diagnostics/`（`doctor_checks.py` / `data_repo_status.py`，doctor 体检逻辑下沉）
- `src/business/recognition/`（`official_cell_recognition.py` 官方榜单单格识别规则 / `peak_board_rules.py` 巅峰赛牌面规则，识别域纯业务规则出仓）
- `src/config/atomic_write.py`（全库原子写收敛基元）
- `src/ocr/recheck_model_assets.py`（v4 复核三件套官方清单预取，URL+SHA256 钉死）
- `src/ui/shared/dirty_guard.py`（脏数据守卫）
- `src/ui/app/chinese_translator.py` → `src/ui/shared/chinese_translator.py`（`350191b`，破除组合根包级环）
- `src/ui/maintenance/rule_doc/`（`audit_tab` / `diff_tab` / `pending_tab` / `proposal_tab` 四子页签，`977a8dc` 元规则面板 `rule_doc_panel.py` 拆分出仓，879 行瘦身）；`src/ui/library/classification/` / `hero_classification_panel.py` / `special_cards_panel.py` 自 `library` 迁入 `maintenance`（`977a8dc`）

---

## 一、爬虫与数据采集模块细节

### 1.1 文件位置与层级关系

```
src/scraper/official.py                    ← 全量采集兼容 CLI
src/scraper/incremental.py                 ← 增量/指定采集兼容 CLI
src/scraper/official_source/adapter.py     ← 官网 HTML/JS chunk 格式适配
src/scraper/official_source/crawler.py     ← 网络请求、数据清洗、校验与头像下载
src/scraper/official_source/full.py        ← 全量采集实现
src/scraper/official_source/incremental.py ← 增量/指定采集实现
src/scraper/official_source/card_baike.py  ← 官网手牌库抓取与 diff（卡牌百科同步用）
```

### 1.2 crawler.py 详细说明

#### 1.2.1 常量定义

| 常量 | 值 | 用途 |
|------|-----|------|
| `BAIKE_URL` | `https://mjs.ztgame.com/baike/` | 官网百科首页 |
| `SHOUPAIKU_URL` | `https://mjs.ztgame.com/shoupaiku/` | 官网手牌库首页（卡牌百科同步用） |
| `BASE_URL` | `https://mjs.ztgame.com` | 用于拼接相对路径 |
| `TIMEOUT` | `30` (秒) | HTTP 请求超时 |
| `MAX_RETRIES` | `3` | 请求失败重试次数 |
| `RETRY_DELAY` | `2` (秒) | 重试间隔 |
| `HEADERS` | `mjs-agent/1.0 (+项目地址)` | 可识别爬虫标识（不伪装浏览器） |
| `GENDER_MAP` | `{1: "男", 2: "女"}` | 性别编码映射 |
| `SKILL_SECTION_TITLES` | 7 个中文标题 | 技能描述段落拆分依据 |

#### 1.2.2 `fetch(url, binary=False) → str | bytes`

- 使用 `urllib.request`（无第三方依赖）
- 支持 `binary=True` 返回原始 bytes（头像下载用）
- 每次调用前先确保站点 robots.txt 已存档
- 3 次重试，间隔 2 秒，最后一次失败抛异常；HTTP 400/401/403/404 属不可重试状态，立即抛出让调用方记录该条并继续
- 不可用于异步环境，同步阻塞

#### 1.2.3 robots.txt 存档与规则执行（2026-09 合规化新增，2026-10 起执行）

每次抓取前调用 `_ensure_robots_txt_cached()` 确保站点 robots.txt 已存档（24 小时缓存，存档失败仅告警不阻断采集）。存档目录 `logs/robots_cache/`（已 gitignore），含 `robots.txt` 原文与 `robots_meta.json` 元数据（抓取时间戳）。作为遵守站点爬取规则的善意访问证据留存本地，不依赖在线访问。

2026-10-19 起存档从"证据"升级为"执行"：抓取前按已解析规则校验目标 URL，被 `Disallow` 的路径拒绝抓取（公告接口与图片域名按各自 robots.txt 校验；robots.txt 获取失败时**放行并告警**，不阻断正常采集）。同批将官网采集 User-Agent 由浏览器伪装改为如实爬虫标识 `mjs-agent/1.0`（附项目地址），使站点运营方可在访问日志中定位到本工具；自动化访问披露写入 TERMS.md 第 7 节，条款版本 1.1 → 1.3。

#### 1.2.4 `adapter.py`：JS chunk 解析适配器

官网 HTML 与 JS chunk 的格式假设集中在 `src/scraper/official_source/adapter.py`；`crawler.py` 仅负责请求编排和数据清洗。

**`find_chunk_url(html) → str`**：
- 从百科首页 HTML 中正则匹配 `/_nuxt/mjbk.[a-f0-9]+.js`
- URL 拼接：`BASE_URL + 匹配到的路径`

**`extract_js_array(js_text) → str`**：
- 查找 `const e=[` 定位数组起点
- 括号深度计数器遍历，找到匹配的 `]` 结束
- 返回括号内的 JSON-like 文本字符串

**`js_to_json(text) → list[dict]`**：
- 三步预处理：key 加引号 → `undefined` 替换为 `null` → 移除尾部多余逗号
- 最后 `json.loads()` 解析

#### 1.2.5 数据清洗函数

**`clean_html(html_text) → str`**：
1. 正则去掉所有 `<...>` 标签
2. `html.unescape()` 解码 HTML 实体（`&amp;` → `&` 等）
3. 连续空白压缩为单个空格
4. `strip()` 去除首尾空白

**`split_skill_desc(raw_desc) → dict`**：
- 按 `<p><strong>段落标题</strong></p>` 结构拆分 HTML
- 保留「技能描述」→ `description`
- 保留「结算详情/结算详解/技能详解/技能详情」→ `settlement`
- 丢弃「技能典故」「设计思路」
- 无标题段落整体作为 description

#### 1.2.6 `transform(raw) → dict | None`

字段映射流程：

```
raw["id"]             → hero["id"]              (int, 直接取)
raw["name"]           → hero["name"]            (str, clean_html)
raw["dynasty"]        → hero["faction"]         (str, clean_html)
raw["p_positioning"]  → hero["position"]        (str, clean_html)
raw["p_blood_max"]    → hero["max_hp"]          (int, str→int, 默认4)
raw["p_card_max"]     → hero["max_hand"]        (int, str→int, 默认4)
raw["gender"]         → hero["gender"]          (str, 1→男/2→女, 默认男)
raw["icon_url"]       → hero["icon_url"]        (str, 直接取)
raw["skill"] 遍历     → hero["skills"][]        (list[dict], split_skill_desc)
                       hero["title"]             (str, 固定 "")
                       hero["difficulty"]        (int, 固定 2)
                       hero["mode_viability"]    (dict, 固定 {})
                       hero["last_updated"]      (str, date.today())
```

关键逻辑：
- `id` 和 `name` 缺失时跳过整条数据（返回 None）
- `p_blood_max` / `p_card_max` 转型失败时使用默认值 4，不跳过
- skill 遍历时，`skill_name` 为空跳过该技能，不跳过整个武将

#### 1.2.7 `validate_heroes(heroes) → list[dict]`

- 逐条调用 `Hero.model_validate(h)` 进行 Pydantic 校验
- 校验失败条目标记错误日志并跳过（不中断流程）
- 成功条目标调用 `model_dump(mode="json")` 序列化

#### 1.2.8 `fetch_all_raw() → list[dict]`

快捷组合函数：
1. `fetch(BAIKE_URL)` → 首页 HTML
2. `find_chunk_url(html)` → JS chunk URL
3. `fetch(chunk_url)` → JS 文本
4. `parse_heroes_chunk(js_text)` → 全部原始武将数据（条数随官网版本变化）

另有 `fetch_all_cards_raw()`：请求 `SHOUPAIKU_URL` → `find_card_chunk_url()` → `parse_cards_chunk()`，供卡牌百科同步使用。

#### 1.2.9 头像下载

**`download_hero_images(raw_list, image_dir, skip_existing) → int`**：
- 遍历 `raw_list`，取 `icon_url` 和 `name`
- 角色名经白名单校验（`SAFE_IMAGE_NAME_PATTERN`，并排除 Windows 保留文件名）后，文件路径固定为 `images/{武将名}.png`，并做输出路径越界检查
- 仅允许 HTTPS 官方图片域名（`ALLOWED_IMAGE_HOSTS`），重定向目标逐跳复验（上限 3 跳）
- 以 64 KiB 分块写入临时文件，响应最大 5 MiB；Pillow 验证 PNG 格式与最大 4,000,000 像素
- 本地 OCR/ROI 输入仅接受实际 PNG/JPEG，ADB 内存截图仅接受实际 PNG；所有入口均将解压炸弹警告视为错误
- 验证成功后原子替换正式头像；失败时删除临时文件并保留已有头像
- 逐张请求间隔 0.5 秒（跳过项不占用）；连续 5 张下载失败触发熔断中止本次下载，避免对源站瞬时连发触发限流
- `skip_existing=True` 时检查文件存在性
- 使用 `fetch(icon_url, binary=True)` 下载二进制
- 单个失败只打 warning 不影响其他武将

### 1.3 official.py 详细说明

#### 1.3.1 `crawl(dry_run, output_path, skip_images)`

5 步流程 + 统计输出：

| 步骤 | 实现 | 输出 |
|------|------|------|
| [1/5] 定位数据源 | `fetch(BAIKE_URL)` → `find_chunk_url()` | 打印 chunk URL |
| [2/5] 下载 JS | `fetch(chunk_url)` | 打印大小 |
| [3/5] 解析数据 | `js_to_json(extract_js_array())` | 打印原始条数 |
| [4/5] 清洗映射 | `[transform(r) for r in raw_list]` | 打印清洗后条数 + 势力分布 |
| [5/5] 校验 | `validate_heroes(transformed)` | 打印通过/失败条数 |

输出阶段：
- `dry_run=True` → 仅预览前 5 条
- 否则 → 经 `save_json_atomic()`（临时文件 + 原子替换）写入 `data/heroes.json` + 下载头像

#### 1.3.2 命令行参数

```python
parser.add_argument("--dry-run", action="store_true")     # 预览
parser.add_argument("--output", "-o", type=str)            # 自定义输出
parser.add_argument("--skip-images", action="store_true")  # 跳过头像
parser.add_argument("--verbose", "-v", action="store_true") # 详细日志
```

### 1.4 incremental.py 详细说明

#### 1.4.1 三种采集模式

| 参数 | 功能 | 数据源 | 写入方式 |
|------|------|--------|----------|
| `--incremental` | 只追加本地没有的武将 | 官网全量数据 | append |
| `--hero 诸葛亮,关羽` | 按名称采集（模糊匹配） | 官网全量数据筛选 | replace（指定 ID） |
| `--hero-id 52,114` | 按 ID 采集 | 官网全量数据筛选 | replace（指定 ID） |

**增量去重逻辑**：
1. `load_existing_ids(path)` → 读取本地 JSON 的 ID 集合
2. `incremental_collect(all_raw, existing_ids)` → 差集筛选
3. 配合 `--hero` / `--hero-id` 时，先在差集中再筛选

**替换写入逻辑**：
1. `replace_ids = {r["id"] for r in target_raw}`
2. 在 `run()` 中：读取旧数据 → 过滤掉 `replace_ids` 中的 ID → 合并新数据 → 写入

#### 1.4.2 `run()` 函数（数据清洗与输出）

```python
def run(raw_list, output_path, dry_run, append=False, replace_ids=None, skip_images=False)
```

流程：
1. `[transform(r) for r in raw_list]` → 清洗
2. `validate_heroes(transformed)` → Pydantic 校验
3. `dry_run` → 预览退出
4. 确定写入策略（append / replace / 全覆盖）；读取本地旧文件失败时先备份为 `*.corrupt-*` 再以空列表继续，避免解析异常裸崩或静默覆盖丢失
5. `save_json_atomic()` 原子写入（临时文件 + 替换）
6. `download_hero_images(raw_list)`（非 dry_run 时）

### 1.5 card_baike.py：官网手牌库抓取与 diff

`card_baike.py` 为卡牌百科同步功能（第十六章）提供官网手牌库抓取清洗与逐卡 diff 基元，由 `CardSyncService` 在后台调用，不直接面向 CLI。数据源为 `/shoupaiku/` 页面引用的 `spk.<hash>.js`（内嵌 49 张基础牌），发现机制与武将 mjbk chunk 同构但页面不同。

**核心函数**：

| 函数 | 说明 |
|------|------|
| `fetch_official_cards() → list[dict] | None` | 经 `crawler.fetch_all_cards_raw()` 获取官网手牌库全部卡牌原始记录，失败返回 None（不中断检查） |
| `card_content_hash(card) → str` | 基于官网字段计算内容哈希（MD5），哈希口径为 `name / card_type / card_desc / card_detail` 四件套；`card_amount` 官网没有、本地扩展字段不入哈希 |
| `build_card_snapshot(cards) → dict[str, dict]` | 将卡牌列表转为 `{id: {name, hash}}` 快照结构（id 统一字符串，与本地对齐） |
| `diff_cards(current, baseline) → dict[str, list[dict]]` | 对比当前与基线快照，返回 `{added, modified, removed}` 卡牌清单（id 为字符串，按数值排序展示） |

**辅助函数**：`normalize_text()`（去标签/HTML 解码/去空白/全半角统一，与武将侧同口径）、`clean_card_detail()`（card_detail 块级标签转换行保留分段结构，存盘格式用）。

> `card_baike.py` 复用 `crawler.fetch_all_cards_raw()` 基础设施（3 次重试、30s 超时、反爬头），chunk 发现与解析走 `adapter.py` 的 `find_card_chunk_url()` / `parse_cards_chunk()`——与武将 chunk 同机制但页面与正则不同（`spk.` 后紧跟点号，天然排除同页引用的 `spk-legacy.*` 预取脚本）。

---

## 二、AI 批量生成模块细节

### 2.0 RAG 语料增强（攻略 / 相性，2026-08 更新）

攻略与相性生成（API/浏览器双模式）默认启用 RAG 官方规则语料注入；UI 在「生成方式确认」对话框提供 **RAG 语料增强（推荐）/ 经典模式（无 RAG 注入）** 单选，默认 RAG 增强，经典模式向子进程追加 `--no-rag`（等价于 `RAG_ENABLED=false`），输出与旧版一致。

- **攻略注入** `rag_prompt.py::build_rag_context(hero)`：`Retriever.hero_blocks()` 取该武将全部语料块，再以 `heroes=[武将名]` 元数据硬过滤补充检索；只注入目标武将自己的块。
- **相性注入** `rag_prompt.py::build_synergy_rag_context(hero_a, hero_b)`：
  1. 第一段确定性召回双方武将全部语料块（总览 + 技能/结算 + 其分类块）；
  2. 第二段跨类检索（不带武将过滤）：查询串 = 双方武将名 + 技能名 + 技能描述中命中的 `retriever.KEYWORDS` 机制词（去重、上限 20），让规则/FAQ/卡牌/装备等跨类块进入；
  3. 过滤：`metadata.hero` 存在且不属于两名目标武将的块一律丢弃，防止其他武将语料混入 prompt。
- **降级**：检索/注入异常时返回空串并记录 `rag_prompt.degraded_reason`；生成循环消费一次，在 stdout 输出 `[RAG] 语料不可用，本次已降级为经典模式（原因）`（进度窗口可见），任务不中断。
- **语料与索引**：`data/rag_corpus/`、`data/rag_index/chroma/`（随仓库入库）；嵌入模型缓存不入库，默认共享 `mjs_rag_project/rag/.cache/modelscope`（`config.env` 的 `RAG_MODEL_DIR` 可覆盖）。
- **配置**：`RAG_ENABLED`（true）、`RAG_TOP_K`（12）、`RAG_PROMPT_CHARS`（6000）、`RAG_BROWSER_PROMPT_CHARS`（3000）、`RAG_SYNERGY_PROMPT_CHARS`（6000）、`RAG_MODEL_DIR`。
- **CLI**：`--no-rag` 禁用增强；`--rebuild-rag-index` 重建向量索引后退出；dry-run 分别展示 RAG 增强与经典模式两套成本。
- **维护**：`python -m src.scripts.maintain_rag --force --build-index` 或应用内「知识库维护」页面。
- **规模（2026-09）**：`src/business/rag/task_defs.py` 定义 **10 个语料任务**，对应 `data/rag_corpus/` 下 **12 个语料 JSON**，合计 **2128 个检索块**（武将语料 647 / 组合语料 509 / 武将攻略语料 357 / 武将分类语料 186 / 特殊机制语料 85 / FAQ 裁定块 82 / 术语表 50 / 加强削弱语料 49 / 卡牌语料 49 / 卡牌点数花色语料 49 / 元规则章节块 38 / 装备属性语料 27）。
- **语料块版本戳（2026-09，`hero_timeline` 接入）**：武将变更时间轴以 `data/mjs_adjustments.json` 为事实源（`init_imported_at=2026-08-29`、`init_source_last_updated=2026-08-25`、`corpus_base_date=2026-08-28`，当前 144 条事件 = 126 条初始化 + 18 条公告追加）。`stamp_hero_block` / `stamp_guide_block` 为武将语料块打 `as_of` 版本戳、`is_current` 当前性标记与 `content_md5` 内容指纹，过时块带 `staleness_reason` / `staleness_hint` 提示；检索层**默认只召当前版本**（`is_current=true`）。首次注入用 `python -m src.scripts.import_hero_adjustments --input <json>`，后续公告检查由 `_sync_timeline()` 按 `ref` / `(date, hero)` 幂等追加。
- **检索性能（2026-08）**：`Retriever` 加载语料时构建武将/牌名倒排 `_hero_index` 与 `_id2text/_id2meta` 字典，`hero_blocks()`、`_text_of()`、`_meta_of()` 不再线性遍历全量块；静态 `KEYWORDS` 关键词倒排 `_keyword_index` 惰性构建，`_keyword_hits()` 中查询相关名称保持线性扫描（数量少），避免每次查询全量遍历。`src/rag/config.py` 不再在 import 时创建目录，改由使用点确保（#49）。
- **T0 元规则文档增量维护（2026-08-15，工作台 2026-08 落地）**：`docs/元规则整理-完整版.md` 为规则专家知识库 T0 权威文档，只增不删语义。完整工作流：① 官方更新先跑 `src/scripts/diff_source_data.py` 对比 `data/backups` 生成变更清单（含“是否新机制”启发式标记）；② `src/scripts/audit_rule_doc.py` 机器校验（解析回声/表格结构/块 ID 唯一/ID 稳定性/FAQ 编号/确认状态一致性/交叉引用/已定稿块指纹/章节结构指纹，`--strict` 可进 CI，快照 `src/.rule_doc_snapshot.json`（项目根））；③ `src/scripts/sync_rule_stats.py` 把 `data/*.json` 统计同步到文档数据快照段（0.1/0.2/3.1/3.2/3.5/5.2，full 全自动、candidate 半自动、checkpoint 校验点）；④ 新机制走提案-确认（`src/scripts/propose_rule_changes.py` 用 DeepSeek 起草结构化提案，模板 `docs/templates/元规则提案单.md`，归档 `docs/archive/proposals/`；人工把条目置 approved/revised/rejected）；⑤ `src/scripts/apply_rule_proposal.py` 合入（faq_new/faq_revise/term_new/row_revise/section_new）→ audit --strict（失败回滚）→ 重建元规则语料 → 写 `docs/changelog/元规则changelog.md` → 提案归档；⑥ 疑难先登记 `docs/rule_doc_pending.json`，可一键转 FAQ 提案；⑦ `src/scripts/eval_rule_faqs.py` 做 FAQ 裁定回归评估（向量检索命中率，零 LLM 成本，评估集 `data/rag_evals/rule_faq_eval.json`）。`maintain_rag.py` 的「元规则/术语/FAQ」任务改为 dynamic（按快照块数只增校验，任务成功自动刷新快照）。以上全部能力集成在「知识库维护 → 元规则维护」页签（`rule_doc_panel.py` + `rule_doc_service.py`），完整流程见 `docs/元规则T0文档维护方案.md`。
- **T0 源数据与可视化维护（2026-08 迁移）**：RAG 源数据已从 xlsx 拆分为 JSON——`data/card_points.json`（162 张牌花色点数，72 组合 × 数量 + 12 条牌名级判定规则）、`data/equip_attrs.json`（26 件装备属性）、`data/special_cards.json`（专属牌/专属战法牌并入并回填花色/点数/攻击范围/结算详情，当前 83 条）；xlsx 归档 `data/archive/`，「知识库维护」页提供语料状态 / 元规则维护 / 专属牌 / 卡牌点数 / 装备属性 / 武将分类六个页签，保存后自动标记待重建；`src/scripts/migrate_excel_to_json.py` 保留“从 xlsx 导入”应急通道。

- **社区侧语料接入（2026-08）**：raw_guides/（jinxia/guides 45 篇武将攻略 + jinxia/combos 4md+1csv）加工成检索块进向量库。`src/scripts/build_combo_corpus.py` 把 csv（武将对+亮点）与 combos md（强力组合表格/平阳公主强势组合盘点/巴清搭配/孟尝君+黄月英深解）切块归并为组合RAG语料（combo 类，509 块）；`src/scripts/build_guide_corpus.py` 把 guides 45 篇按 ## 章节拆为武将攻略RAG语料（guide 类，357 块）。设计点：组合块**不贴单值 hero**（避免 post-filter 丢一侧武将）**但贴 heroes 列表** `[hero_a, hero_b]`，post-filter 按武将列表过滤根治"text 提'类XX'"的跨武将噪声；攻略块贴 `hero=武将名` 保证必召回。`_norm_combo`/`_norm_guide` 在 `indexer.py` 规范化，`KIND_MAX` 加 `combo:3/guide:2` 配额。
- **RAG 注入分两段（2026-08）**：`rag_prompt._format_rag_chunks` 按 kind 分两段注入——「官方规则语料」（hero/rule/card/faq 等硬依据）与「社区实战参考」（combo/guide 启发层）；官方/社区独立预算池（core_ratio 给官方，剩余给社区，官方未用滚给社区），社区池内 combo 优先于 guide（组合信息对相性更直接，避免长攻略挤掉组合块）。社区段定位"取思路非文风"，约束 AI 借鉴联动思路但用规范语言重述，不照搬口语/网络用语。两处 post-filter（`build_rag_context` 单武将 / `build_synergy_rag_context` 双武将）按 `metadata.hero` 或 `heroes` 列表过滤，combo 块含任一目标武将才保留。
- **卡牌体系防串味兜底（2026-08）**：RAG 开启时卡牌类语料块因向量召不回，`build_guide_prompt`/`build_synergy_prompt` 在 RAG 段后兜底注入 `rule_summary.load_card_system()` 提取的「卡牌体系」段（行动/战法/装备/专属牌名清单），防止 AI 用三国杀牌名串味；RAG 关闭且无语料召回时仍注入完整 `load_core_rules()`。Prompt 底层规则补充：本游戏"杀/闪/桃"是通用说法不必回避，严禁混用三国杀特有牌名。
- **索引字段扩展（2026-08）**：`src/rag/indexer.py` 的 `_norm_hero` 在武将技能块文本中追加 `时机`（`timing` 字段）与 `触发条件`（`trigger_condition` 字段），提升技能触发时机相关查询的召回质量。

### 2.1 模块文件关系

```
ai_batch.py (兼容 CLI) -> ai/batch.py (实际入口)
 ├── 创建 AIBatchGenerator 或 PlaywrightGenerator
 ├── 委托给各 run_* 函数
 └── ai/generation.py → run_guide_generation() / run_synergy_generation()
                         / run_synergy_pair_generation() / run_synergy_single_generation()
                         / run_synergy_list_generation()
                         _save_json() 写入结果
```

### 2.2 ai_batch.py 入口流程

#### 2.2.1 命令行参数

| 参数 | 类型 | 默认 | 说明 |
|------|------|------|------|
| `--guide` | bool | False | 生成攻略 |
| `--synergy` | bool | False | 生成全量相性 |
| `--heroes-file` | str | `data/heroes.json` | 武将数据 |
| `--guides-file` | str | `data/guides.json` | 攻略输出路径 |
| `--synergies-file` | str | `data/synergies.json` | 相性输出路径 |
| `--dry-run` | bool | False | 预览成本 |
| `--score-threshold` | int | 0 | 相性评分下限 |
| `--synergy-pair` | str | None | 指定两武将配对 |
| `--synergy-single` | str | None | 选定武将 vs 全体 |
| `--synergy-list` | str | None | 实战配队清单：按显式配对列表（`[{"hero_a_id": int, "hero_b_id": int}, ...]` JSON）生成 |
| `--browser` | bool | False | Playwright 浏览器模式 |
| `--update` | bool | False | 更新模式（重新生成已有数据） |
| `--verbose` | bool | False | 详细日志 |
| `--no-rag` | bool | False | 禁用 RAG 语料增强（默认启用） |
| `--rebuild-rag-index` | bool | False | 重建 RAG 向量索引后退出 |

#### 2.2.2 生成器选择逻辑

```python
if args.browser:
    from src.scraper.ai.browser_generator import PlaywrightGenerator
    generator = PlaywrightGenerator()
else:
    _check_api_key(api_config)
    generator = AIBatchGenerator(...)
```

#### 2.2.3 断点续传 / 更新模式

**攻略**：
- `--update`（增量/指定获取）：更新模式，重新生成已有项，**不跳过已有**
- 无 `--update`（全量获取）：断点续传，跳过已存在的 `hero_id`

**相性**：
- `--synergy`（全量生成）：始终重新生成所有组合；成功配对分批覆盖，失败配对保留旧数据
- `--synergy-single`（选定武将）：断点续传，已有的相性对跳过不重复生成
- `--synergy-pair`（指定配对）：更新模式，支持 2~8 武将，用 itertools.combinations 遍历 C(N,2) 配对；成功配对按批提交
- `--synergy-list`（实战配队清单）：显式配对清单 JSON，武将按 id 从全量表解析（解析失败或同 ID 配对记为失败项）；支持断点续传与分批原子提交，协议与两两配对模式一致

武将输入先经 `HeroManager` 完整校验，任一错误都会终止生成。攻略或相性断点文件存在错误时，原文件保留为 `.corrupt-时间戳.json`，当前路径只写回对应 Manager 已验证的记录；备份失败时不覆盖原文件。

#### 2.2.4 浏览器模式的 token 处理

浏览器模式返回 `(result, None)`，不以 token 统计判断成败，避免误报失败。

### 2.3 AIBatchGenerator 详细说明（api_generator.py）

#### 2.3.1 构造函数

```python
def __init__(self, api_key, api_url=None, model=None, provider="deepseek",
             requests_per_minute=30, max_retries=3, http_timeout=300,
             max_output_tokens=MAX_OUTPUT_TOKENS)
```

- Key 校验为供应商语义：`PROVIDER_PRESETS[provider].requires_key=True`（如 deepseek）时 `api_key` 为空抛 `ValueError`；`requires_key=False`（如 ollama 本地服务）允许空 Key
- `_client = httpx.Client(timeout=http_timeout)` — 同步 HTTP 客户端（连接类异常损坏连接池时自动重建）
- `_min_interval = 60.0 / rpm` — 速率控制（秒/请求）
- `_last_request_time = 0.0` — 上次请求时间戳
- `cancel()` / `complete()`：对外提供请求中断（重试循环开头检查 `_cancelled`）与公开对话补全接口

#### 2.3.2 API 调用

```python
def _call_api(self, messages, temperature=0.7) → dict | None
```

请求体：
```json
{
  "model": "deepseek-v4-flash",
  "messages": [{"role": "system", "content": "..."}, {"role": "user", "content": "..."}],
  "temperature": 0.7,
  "max_tokens": 32768,
  "thinking": {"type": "disabled"}
}
```

`thinking` 为 DeepSeek 私有参数，仅 `provider == "deepseek"` 时附带（非 DeepSeek 端点会因未知字段返回 400）。

重试逻辑：
1. 发送前检测距上次请求是否超过 `_min_interval`，不足则 sleep 补齐
2. HTTP 请求 → 检查 `resp.raise_for_status()`
3. 成功 → 更新 `_last_request_time`，返回 content/finish_reason/usage
4. HTTP 错误 → 不可重试状态（Key 配错/参数错误）立即抛出；否则按 `_retry_wait` 退避——429 限流优先读 `Retry-After`（夹在 3~30 秒），无该头时按 5×attempt（下限 3 秒），其他状态指数退避 `2**attempt`（2s/4s/8s），并向 stdout 输出 `[重试] HTTP <状态>，第 n/N 次，w 秒后重试`（进度窗口显示"重试中"）
5. 连接类异常同样指数退避并重建 httpx client，避免后续重试级联失败
6. 3 次全部失败 → 返回 None

> 输出额度上限 `MAX_OUTPUT_TOKENS` 默认 32768（思考+正文共享额度，可按供应商上限调整），缓解长攻略正文被截断（`finish_reason=length`）；正文被"思考过程耗尽输出额度"截断时由 `_request_content()` 自动重试；每次调用后 `_log_usage()` 记录 prompt/completion 与 reasoning/content token 拆分，定位思考 token 挤占正文预算。

#### 2.3.3 `generate_guide(hero) → (dict | None, dict | None)`

```
load_prompt(hero_guide.md)    → system_prompt
build_guide_prompt(hero)      → user_prompt
_request_content(messages, temperature=0.7, label=武将名)
                              → content, usage（思考耗尽输出额度时自动重试）
extract_json(content)         → raw dict
raw["hero_id"] = hero.id
convert_ids_to_int()          → ID 字段转 int
has_required_guide_fields(raw) → 必填字段 + 占位符/过短正文预检
validate_guide(raw)           → Pydantic 校验
return (validated_dict, usage_dict)
```

`has_required_guide_fields` 在 Pydantic 校验前快速失败：检查 `key_points`/`description` 存在、`description` 为字符串且 ≥200 字（模板要求 600-1000 字，低于此必为占位符或截断）、不含模板占位符标记（`此处放入`/`放入此字段`/`保持原文不变`），拦截模型原样复制模板指令文本的情况。

#### 2.3.4 `generate_synergy(hero_a, hero_b) → (dict | None, dict | None)`

同 `generate_guide` 但：
- 使用 `synergy_score.md` prompt 模板，`temperature=0.3`，label 为 `甲名/乙名`
- 注入 `hero_a_id` + `hero_b_id`
- 兼容旧字段：`combat_synergy` → `combo_ceiling`
- 先经 `has_required_synergy_fields(raw)` 预检，再使用 `validate_synergy` 校验

### 2.4 generation.py — 五种生成循环

```python
def run_guide_generation(heroes, generator, guide_path, existing_guides, api_config, update_mode=False)
```

流程：
1. 遍历所有武将
2. `update_mode=False` 时跳过已存在；`update_mode=True` 时在工作副本中覆盖旧数据
3. 输出 `"[i/N] hero_name OK"`（被进度条正则匹配）
4. `generator.generate_guide(hero)` → `(result, usage)`
5. 累计 usage
6. 每 10 条（`GUIDE_BATCH_SAVE_INTERVAL`）校验成功后原子提交正式文件
7. 任务结束时提交尾批；失败项保留原有数据

### 2.5 run_synergy_generation() — 全量相性生成

始终重新生成所有 `N*(N-1)/2` 对组合，失败配对保留旧正式数据。
每 10 条（`SYNERGY_BATCH_SAVE_INTERVAL`）校验成功后原子提交，结束时提交尾批。
每条成功结果写入 `SynergyScore.last_updated` 当日日期；低于评分阈值而移除的结果不写入正式相性文件。

### 2.6 run_synergy_pair_generation() — 指定配对（支持 2~8 武将）

- 读取包含 2~8 个武将的 JSON 文件
- 用 `itertools.combinations(pair_heroes, 2)` 遍历所有 C(N,2) 组合
- 输出进度 `[i/total]` 与实际配对数同步
- 每 10 对校验成功结果原子提交一次，结束时提交尾批
- 任一失败时仅保留该配对旧数据

### 2.7 run_synergy_single_generation() — 选定武将 x 全体

支持断点续传：已有的相性对跳过不重复生成；新增成功项按批提交，失败项不改变旧数据。

### 2.8 run_synergy_list_generation() — 实战配队清单（显式配对列表）

- 读取配对清单 JSON（`[{"hero_a_id": int, "hero_b_id": int}, ...]`），武将由全量武将表按 id 解析，解析失败或同 ID 配对记为失败项
- `update_mode=True` 时重新生成已有相性；False 时跳过已有相性（断点续传）
- 每 10 对（`SYNERGY_BATCH_SAVE_INTERVAL`）校验成功结果原子提交一次，结束时提交尾批
- 由 `SynergyFetchService` 的实战配队清单方法传入显式 id 配对列表调用（写入临时文件后走 `--synergy-list` CLI）

---

## 三、业务服务层细节

### 3.1 服务类一览

| 类 | 文件 | 行数 | 父类 | 信号数量 |
|--------|------|------|------|----------|
| BaseFetchService | `base_fetch_service.py` | ~280 | QObject | 3（status_changed / error_occurred / cancelled） |
| HeroFetchService | `hero_fetch_service.py` | ~87 | BaseFetchService | 自身 2（fetch_completed / progress_updated）+ 基类 3 |
| GuideFetchService | `guide_fetch_service.py` | ~122 | BaseFetchService | 自身 3（progress_output / progress_value / fetch_completed）+ 基类 3 |
| SynergyFetchService | `synergy_fetch_service.py` | ~164 | BaseFetchService | 自身 5（progress_output / progress_value / fetch_completed / reload_finished / reload_failed）+ 基类 3 |
| CaptureService | `capture_service.py` | ~479 | QObject | 11（门面；官方导入 3 个经 OfficialImportGateway 转发） |
| CaptureConnectionManager | `capture_connection.py` | ~191 | 普通类（非 QObject，状态经构造注入回调广播；118f59c 出仓） | —（配置热更 / 会话状态 / 连接编排 / `_session_lock`+`_adb_io_lock` 两锁） |
| OcrTaskCoordinator | `ocr_task_coordinator.py` | ~167 | QObject | 1（warmup_state_changed；审计 G8 出仓） |
| OfficialImportGateway | `official_import_gateway.py` | ~57 | QObject | 3（progress / completed / failed；审计 G8 出仓） |
| ImageSaveScheduler | `image_save_scheduler.py` | ~57 | QObject | 2（image_saved / _save_ready；审计 G8 出仓） |
| EmulatorOperationService | `emulator_operation_service.py` | ~145 | QObject | 9 |
| EmulatorConfigCoordinator | `emulator_config_coordinator.py` | ~319 | QObject | 14 |
| OcrService | `ocr_service.py` | ~407 | QObject | 4（status_changed / template_changed / poll_tick / poll_state_changed） |
| OfficialDataImportService | `official_data_import_service.py` | ~640 | 普通类（无 Qt 信号，进度经 OcrWorker 回调转发） | —；配套 `OcrWorker(QThread)` 在 `ocr_worker.py`（task_completed / official_progress 2 个信号）；版式解析委托 `official_board_parser.py`，纠错规则在 `name_resolution.py`、引擎策略在 `official_ocr_engines.py` |
| CardSyncService | `card_sync.py` | ~322 | QObject | 5（check_started / check_finished / status_changed / progress_changed / _check_done） |
| PendingStats | `pending_stats.py` | ~120 | 普通模块 | — |
| DisclaimerState | `disclaimer_state.py` | ~53 | 普通模块 | — |

> `BaseFetchService` 提供 QProcess 管理的通用方法（`_is_busy`、`_start_process`、`_on_stdout_ready`、`_on_finished`、`_on_error`、`cancel`），三个子类继承后各自实现 `fetch_*` 方法和信号定义。

> 2026-10 补充：竞态守卫统一走 `src/business/recognition/session_guard.py` 三原语（`SessionGuard` / `BusyGate` / `OneShotToken`）——`OcrService._poll_gate`、`AnnouncementUpdateCoordinator._phase_gate`、`EmulatorOperationService` 与 `CaptureService` 的 `_shutdown_token`、`PeakSelectWatcher._session_guard` 均为其消费方（语义不变收口）。数据新鲜度判定为纯函数模块 `src/business/freshness.py`（`compute_freshness_report()`，消费方 `DataFreshnessChip`），无 Qt 信号。

### 3.2 HeroFetchService

#### 信号

```python
# 继承 BaseFetchService
status_changed = Signal(str)      # 状态文字
error_occurred = Signal(str)      # 错误信息
cancelled = Signal()              # 用户取消
# 自身定义
fetch_completed = Signal(bool)            # True=成功, False=失败
progress_updated = Signal(int, int, str)  # (当前步, 总步数, 阶段文字)
```

#### 方法

| 方法 | 调用的 CLI | 参数 |
|------|-----------|------|
| `fetch_all() → bool` | `-m src.scraper.official` | 无 |
| `fetch_incremental() → bool` | `-m src.scraper.incremental --incremental` | 无 |
| `fetch_specific(hero_ids) → bool` | `-m src.scraper.incremental --hero-id ...` | ID 列表（逗号拼接） |
| `cancel()` | `process.kill()` | 无 |

`_on_stdout_line` 解析子进程 `[n/N]` 步骤进度行（全量 [1/5]、增量/指定 [1/3]）转发为 `progress_updated`；忙碌等未启动场景返回 False 且不发完成信号。

#### 信号连接模式

```
status_changed → self._on_fetch_status (状态栏)
fetch_completed → self._on_fetch_completed (弹窗提示)
error_occurred → self._on_fetch_error (弹窗警告)
```

### 3.3 GuideFetchService

#### 信号

```python
status_changed = Signal(str)               # 状态文字
progress_output = Signal(str)              # 子进程 stdout 行
progress_value = Signal(int, int)          # 进度条 (current, total)
fetch_completed = Signal(bool, str)        # (成功/失败, 消息)
error_occurred = Signal(str)               # 错误信息
```

#### 三个 fetch 方法统一后端参数

每个方法新增 `backend` 参数（`"api"` 或 `"browser"`）与 `use_rag` 参数（默认 True），UI 层通过 `BackendChooseDialog` 完成确认后调用 `execute_with_confirmation()`。

#### `execute_with_confirmation()` 逻辑

1. 读取 `self._context` 中的 `mode`、`heroes`、`backend`、`use_rag`
2. 构建 `base_args = ["-m", "src.scraper.ai_batch", "--guide"]`
3. `use_rag=False`（经典模式）→ 追加 `--no-rag`
4. `backend == "browser"` → 追加 `--browser`
5. `mode` 为 `"incremental"` / `"specific"` → 追加 `--update`（更新模式）
6. `mode` 为 `"incremental"` / `"specific"` → 写入临时文件，追加 `--heroes-file`
7. 启动 QProcess

#### 子进程错误日志增强

- `SeparateChannels` 模式：分别读取 stdout 和 stderr
- `readyReadStandardError` → 实时输出到日志
- `_on_finished` 非零退出 → 输出完整 stdout + stderr
- `_on_error` 输出错误类型名

### 3.4 SynergyFetchService

同 GuideFetchService 模式，但 args 不同（公共提交流程 `_submit()`：payload 写临时文件 → 拼 CLI 参数 → 启动子进程）：
- `fetch_pair(heroes, backend, overwrite=False, use_rag=True)` → `--synergy-pair <tmp_file>`
- `fetch_single(hero, all_heroes, backend, use_rag=True)` → `--synergy-single <tmp_file>`
- `fetch_pairs_list(pairs, backend, overwrite=False, use_rag=True)` → `--synergy-list <tmp_file>`（实战配队清单，pairs 元素格式 `{"hero_a_id": int, "hero_b_id": int}`）
- `reload_from_disk()`：后台 `SynergyReloadWorker` 重载相性文件并原子写回共享 manager（`replace_loaded_data`），取消生成后保住已分批提交的数据；完成发 `reload_finished`，失败发 `reload_failed`
- 同样支持 `backend` 参数追加 `--browser`
- `use_rag=False`（经典模式）→ 追加 `--no-rag`；`overwrite=True` → 追加 `--update`

### 3.5 CaptureService（截图业务门面）

```python
class CaptureService(QObject):
    status_changed = Signal(str)           # 状态消息
    capture_completed = Signal(dict)       # {image, save_path, ocr_results, ocr_matched}
    capture_failed = Signal(str)           # 错误消息
```

截图操作直接在 Python 中执行（不通过 QProcess），因为需要即时获取图像数据更新 UI。
模板匹配与 OCR 引擎识别（B1 起 RapidOCR 双套件）提交到唯一的 `OcrWorker` 后台队列；结果通过信号回到 GUI 线程。

**2026-10 职责域出仓（审计 G8）**：CaptureService 缩为门面（569 行），保留截图流水线（`_pending_ocr_captures` 关联表、`_handle_capture_result`）与连接状态机；OCR worker 生命周期/预热状态机/任务组装出仓到 `OcrTaskCoordinator`（ocr_task_coordinator.py），官方导入提交/排他/分派出仓到 `OfficialImportGateway`（official_import_gateway.py），PNG 保存出仓到 `ImageSaveScheduler`（image_save_scheduler.py）。对外信号名与公共方法全部保留（UI 侧 12 处连接零改动）；worker 的 `task_completed` / `official_progress` 接线经构造注入的 `on_worker_created` 回调同步完成——回调在 `_worker_lock` 持有期间执行且先于 worker `start()`，跨线程首建同样成立（2026-10-02 修复：替代原 `worker_created` 信号，消除 Queued 投递致接线滞后、官方导入 `_pending` 永久锁死的竞态）。

**主要方法**：

| 方法 | 说明 |
|------|------|
| `update_config(config)` | 更新配置并重建 AdbCapture（路径/端口变化时重建） |
| `do_capture(hero_names, perform_ocr)` | 执行截图；选将推荐和对局攻略的截图按钮均传入 `perform_ocr=False`，仅保存到 `screenshots/` |
| `do_capture_from_file(file_path, hero_names)` | 从本地图片执行 OCR（不依赖 ADB） |
| `submit_ocr_task(...)` | 门面：`OcrTaskCoordinator.build_task()` 组装（阈值/ROI 布局）后经 `_ensure_ocr_worker()` 提交唯一队列 |
| `submit_official_import(paths)` | 门面：委托 `OfficialImportGateway.submit(worker, paths)`（排他与排队提示在网关内） |
| `connect_emulator()` | 连接模拟器 |
| `disconnect_emulator()` | 断开模拟器 |
| `capture_screenshot()` | 通过共享会话获取截图，不写文件、不执行 OCR；供模板制作后台任务使用 |
| `capture_for_poll()` | 轮询专用截图（2026-09 新增）：直接返回 numpy 数组，跳过 PIL Image 转换；根据 `EMULATOR_SCREENSHOT_MODE` 选择 raw/PNG 路径（旧 `MUMU_SCREENSHOT_MODE` 回退读取） |
| `reset_ocr_recognizer_cache()` | 清除 OCR 识别器缓存（2026-09 新增）：白名单配置写入后调用，使新白名单立即生效（委托 OcrTaskCoordinator） |

**手动截图全流程**：

```
do_capture()
  └─ [_adb_executor 单线程] capture_screenshot()
       ├─ AdbCapture 连接（未连接时自动连接）→ screencap_full() → PIL Image
       └─ future 回调 → _capture_ready 信号 → [GUI 线程] _handle_capture_result()
            ├─ 需要 OCR → _queue_capture_ocr() → submit_ocr_task() → OcrWorker.submit(OcrTask)
            │    └─ OcrWorker._execute() → 模板匹配 → GeneralRecognizer.recognize()
            │         └─ _on_ocr_task_completed() → 拼装 save_future → capture_completed
            └─ ImageSaveScheduler.schedule() → image-save 单线程 save_image()
                 └─ image_saved 信号（OCR 与保存互不等待）

do_capture_from_file()
  └─ QTimer.singleShot(0, _execute_file_ocr)
       └─ load_local_image() → _queue_capture_ocr() → 同上提交链
```

**注意**：轮询路径不走 `do_capture()`，轮询在后台执行 `capture_for_poll()`（优先 raw 帧，失败回退 PNG），随后将模板匹配与 OCR 提交给同一个 `OcrWorker`，**不保存截图文件到磁盘**，全程内存中处理。这样轮询与手动导入仍按任务顺序共用一个识别器。

### 3.6 OcrService（OCR 控制服务）

选将推荐自动跳转路由收敛在 `PollCoordinator._route_result()`（任务状态写者一处；主窗口只消费 `hero_selection_matched` / `match_guide_matched` / `page_switch_requested` 三条出口信号）。模板首次匹配成功时，如果当前尚未处于选将页面，则切换到“选将推荐”Tab；冷却期间再次匹配只更新 OCR 推荐内容，不重复切换。只有 `healthy_no_match` 明确表示模板未匹配时，才清除页面状态。截图失败、连接重试和 OCR 重试不会清除该状态。

```python
class OcrService(QObject):
    status_changed = Signal(str)           # 状态消息
    template_changed = Signal(bool)        # 模板加载/已删除
    poll_tick = Signal()                   # 轮询触发信号（由 QTimer 驱动，连接至 PollCoordinator._on_poll_tick）
```

**主要方法**：

| 方法 | 说明 |
|------|------|
| `update_config(config)` | 更新配置缓存 |
| `set_hero_names(names)` | 设置武将候选词表（名称门禁与候选解析用） |
| `create_template(image, roi)` | 制作模板 |
| `select_template(file_path)` | 从文件加载模板 |
| `is_template_loaded()` | 检查模板是否已加载 |
| `delete_template()` | 删除模板 |
| `start_poll(interval_ms)` | 启动轮询 QTimer |
| `stop_poll()` | 停止轮询并清除冷却 |
| `set_cooldown(seconds)` | 设置冷却时间（OCR 匹配成功后调用） |
| `pause_for_idle()` | 闲置暂停：由 `PollCoordinator` 调用，标记轮询因闲置而暂停 |
| `is_poll_idle_paused() → bool` | 检查轮询是否处于闲置暂停状态 |
| `begin_poll()` / `complete_poll(generation, outcome)` | 轮询世代管理（2026-09 新增）：`begin_poll()` 递增世代号，`complete_poll()` 提交结果；过期世代的结果被丢弃 |
| `due_poll_tasks()` | 查询当前到期的轮询任务列表 |
| `due_probe_tasks()` | 查询冷却中的活跃轮询任务（探测集：冷却期仅模板匹配跟踪页面状态，拒识由路由层提前解除冷却） |
| `activate_task(name)` / `deactivate_task(name)` / `set_task_cooldown(name, seconds)` / `clear_task_cooldown(name)` | 任务级激活与冷却维护（冷却彼此独立；探测拒识经 clear 提前解除） |
| `poll_cancel_event` / `poll_generation` | 取消事件与世代属性（供 `PollCoordinator` 检查） |

**异常处理**：所有 except 块记录 `logger.error` + `logger.debug(traceback.format_exc())`，不允许静默异常。

---

### 3.7 OfficialDataImportService（官方榜单导入）

该服务处理本地官方图片，独立于 ADB、页面模板匹配和 `GeneralRecognizer`，但由通用 `OcrWorker` 在同一线程中调用。图片读取、旧版长图/新版分页版式识别、面板切分、数据行恢复、单元格切分和胜率数字模板算法由 `src.ocr.official_board_parser` 提供；2026-10-22 起的**拼接长图**（整榜单张长图，纵横比 ≥ 4 时）先经 `split_stitched_image` 按全宽静默带切成补边虚拟分页再进入同一链路（variant 仍为 `paged`，头部大图/前三名立绘卡/图例区被行数门槛拒绝，不参与 OCR），旧版长图与分页截图流程不变；服务保留多页聚合、排名顺序校验、复核、进度与 CSV 输出；单格识别带**快通道**（引擎由 worker 注入时，2× 放大单候选 + 质量门早退——数字格需纯排名/胜率格式、名称格需词表精确命中且置信度 ≥ 0.90，未过门的困难格原样回退 4× 双候选路径），整板提速约 2.5-3 倍。并使用 worker 注入的 OCR 引擎（主引擎 v6 与识别管线同源；罕见字兜底只取复核引擎 v4，`chinese_cht` 兜底链已退役；策略在 `official_ocr_engines.OfficialOcrEngines`，姓名纠错与唯一性消解在 `name_resolution.HeroNameResolver`）。模型预热、常规识别和官方整批导入按 FIFO 串行，避免多个引擎线程池并发初始化或推理。

```
OfficialDataImportDialog._start_import()
  -> CaptureService.submit_official_import(paths)
    -> OfficialImportGateway.submit(worker, paths)          # 审计 G8 后经网关：排他集合、排队提示
    -> OcrWorker.submit(OfficialImportTask)
      -> emit official_progress(status, 0, 0)              # 排队、读取、版式识别与行检测阶段
      -> OfficialDataImportService.import_pages(key, paths, callback)
      -> read_image() -> [纵横比 >= 4 时 split_stitched_image() 切虚拟分页]
         -> detect_layout() -> extract_panels()
      -> find_data_boundaries() -> 旧版横线/新版排名行锚点 -> restore_missing_boundaries()
      -> prepare_rate_templates()（仅 2v2 胜率表）
      -> _recognize_row() -> 名称/胜率识别（名称歧义按需受限繁体兜底） -> _review_reasons()
      -> _validate_panel_rank_sequence()                   # 有充分 OCR 证据时阻止页面错序
      -> HeroNameResolver.resolve_batch_names() -> 榜单内部唯一性补全未决名称
      -> HeroNameResolver.validate_output_names() -> 未知名/重复名/集合不一致时阻止正式覆盖
      -> 全部校验通过 -> _write_csv() -> Path.replace() 原子覆盖
      -> notify_official_outputs_written()                 # data 层联动：标脏推荐指数 + 清胜率缓存
      -> CaptureService emit official_import_completed(summaries)
```

**版式、输出与进度：**

| 图片 | 表格 | 输出 | 工作量 |
|---|---|---|---|
| 2v2 | 左“胜率最高” | `2v2胜率排行.csv` | 胜率模板准备 + 每行识别 |
| 2v2 | 右“出场最多” | `2v2出场排行.csv` | 每行识别 |
| 武将放逐 | 左 1-80、右 81-160 | `武将放逐.csv` | 两栏视觉行序合并后逐行识别 |

Worker 先发出 `progress_changed(status, 0, 0)`，UI 显示不定进度；检测到横线后以总工作单元切换为 `current / total`。相邻横线间距超过中位行高 1.5 倍时，服务按常规行高补插边界，并将补插边界后的行写入待复核，避免横线漏检导致后续排名前移。2v2 出场榜和放逐榜的排名/武将分界为面板宽度的 45%，避免排名数字进入名称 ROI；胜率格向左扩展 4px，避免首位数字贴线时被截断。

**名称降级策略：**

1. `_recognize_cell_candidates()` 保留原图放大及增强锐化的全部 OCR 文本。候选去除非汉字后精确命中 `heroes.json` 时优先使用完整候选；若两路精确结果指向不同武将，则不按置信度强选。
2. 最高候选为单字时，`_recognize_name_glyphs()` 用亮色列切分 2-4 个字形，保留原始背景与留白逐字 OCR；拼接结果经 `CharacterSimilarityService.correct_hero_name()` 校正后必须命中词表。
3. 逐字补识别失败时，只有 OCR 原文作为词表前缀的候选唯一才补全；`夏侯`、`司马`等公共前缀对应多个武将时禁止自动补全。
4. 多个候选共享至少两个汉字前缀时，不使用编辑距离或微小视觉分差强行决胜；经 `OfficialOcrEngines` 按需加载复核引擎（B1 起 v4；`chinese_cht` 繁体兜底链已退役）继续确认。复核结果及其编辑距离纠正结果必须仍属于主引擎 OCR 产生的候选白名单，禁止从“卫青/卫玠”等候选跳转到无关武将。
5. 繁体模型仍不能确认时保留 OCR 原文。整榜识别结束后，从该行候选中排除榜单里已经确认的武将；只有剩余一个候选且没有其他未决行竞争该名称时才自动补全，并记录补全依据。

每个正式 CSV 都有对应的 `*_待复核.csv`。异常记录含 OCR 原文、置信度、原因、原图坐标及 `screenshot_data/official_import/` 下的行截图；通过榜单唯一性补全的行也保留复核记录。若最终存在未确认名称、重复名称，或同规模的 2v2 胜率/出场榜武将集合不一致，服务只更新待复核证据并报错，原正式 CSV 和推荐指数状态保持不变。名称完整性通过后，其他低置信度、排名 OCR 不一致或胜率模板异常仍按视觉行序写入正式 CSV 并留待复核。

**已知限制：** 当前字体中的罕见字或偏旁结构可能被 OCR 漏掉。候选受限繁体兜底和榜单唯一性可以恢复“卫玠”这类同前缀候选中只剩一个未占用名称的情况；若多个候选均未出现，或 OCR 直接误识别成另一个不重复的合法完整姓名，服务会因无法证明唯一映射而保留待复核或依赖同规模榜单集合校验，不做无依据改绑。

为提升兜底能力（2026-08-14）：新增混淆字对校正（`候↔侯`、`怀↔惇`，变体唯一命中词表才采用）、未知名字字形回退、跨榜单一致性消歧；校验失败时将完整批次写入 `data/official_import_pending.json`，导入对话框可打开“待复核修正”逐行选择词表内武将后重新写入，不重新 OCR；放逐榜导入支持页末右栏不满（左栏满栏且右栏不超过左栏）。

### 3.8 CardSyncService（卡牌百科同步）

卡牌百科同步服务负责**手动触发**的官网手牌库更新检查（不轮询、不自动联网）、抓取差异、确认后应用变更；网络请求在 worker 线程执行，通过 Qt 信号回到 GUI 线程收尾，与武将公告更新监控（announcement_service）零耦合。

```python
class CardSyncService(QObject):
    check_started = Signal()           # 检查开始
    check_finished = Signal(object)    # 携带 CardSyncCheckResult（diff / official_cards / error / ignored_count 等）
    status_changed = Signal(str)       # 状态消息（"正在检查卡牌百科更新..."、"发现 N 条更新"）
    progress_changed = Signal(str)     # 检查阶段进度文字
    _check_done = Signal(object)       # worker 线程内部信号；收尾（官网数据缓存 + 首跑基线落盘）统一回 GUI 线程
```

**主要方法**：

| 方法 | 说明 |
|------|------|
| `check_now() → bool` | 后台线程执行一次检查（忙碌或 60 秒冷却内返回 False）：`card_baike.fetch_official_cards()` 抓官网手牌库 → `build_card_snapshot()` 建快照 → `card_sync_store.load_card_snapshot()` 取基线（首跑用本地 `cards.json` 初始化基线，避免人工编辑误报；本地文件为空则跳过初始化）→ `diff_cards()` 生成 diff → `baike_ignore_store.filter_ignored()` 扣除被忽略条目 → GUI 线程收尾后发 `check_finished` |
| `apply_updates(modified_ids, added_ids) → dict` | 确认后应用：清洗官网四件套（`card_detail` 保留分段结构）→ `card_repository.apply_official_updates()` 写回 `cards.json`（`card_amount` 保留）→ 基线按卡增量推进（未应用的卡基线条目不动，下次检查继续提示）→ `append_card_change()` 追加变更记录；检查进行中拒绝应用 |
| `ignore_card(card_id, name, change)` | 把当前差异条目写入百科忽略名单（官网内容哈希取最近一次检查缓存） |
| `restore_cards(entry_ids=None)` | 恢复被忽略的卡牌差异（None 时全部恢复），下次检查该差异自动重现 |
| `ignored_card_count() / list_ignored_cards()` | 忽略名单查询（供 UI 显示"已忽略 N"） |

**调用流程**：

```
「数据 → 检查卡牌百科更新」/ CardSyncDialog 按钮
  └── CardSyncService.check_now()
       ├── card_baike.fetch_official_cards()    → 官网手牌库抓取（worker 线程）
       ├── build_card_snapshot(official)        → 当前快照（{id: {name, hash}}）
       ├── card_sync_store.load_card_snapshot() → 基线快照（首跑从本地 cards.json 初始化）
       ├── diff_cards(snapshot, baseline)       → 变更列表（added/modified/removed）
       ├── filter_ignored(diff, hashes, 忽略名单) → 压制已忽略条目并计数
       └── check_finished(result)               → CardSyncDialog 展示变更明细
            └── 用户勾选确认 → CardSyncService.apply_updates(modified_ids, added_ids)
                 ├── card_repository.apply_official_updates() → 更新 data/cards.json
                 ├── card_sync_store.save_card_snapshot()     → 基线按卡增量推进
                 ├── card_sync_store.append_card_change()     → 变更记录追加
                 └── audit_service 时效复核消费变更记录（卡牌 curated 精化）
```

> CardSyncService 为手动触发（「数据 → 检查卡牌百科更新」菜单或 `CardSyncDialog` 内按钮），两次检查间有 60 秒冷却（`CHECK_COOLDOWN_SECONDS`，与公告检查同款防密集请求）。变更记录持久化到 `data/card_changes.json`，快照持久化到 `data/card_snapshot.json`，忽略名单持久化到 `data/baike_ignore.json`。

### 3.9 未决错法频次记录（pending_stats.py）

`src/business/recognition/pending_stats.py`（120 行）记录 OCR 未决错法频次与人工确认答案，供白名单配置界面消费。识别线程记录无法自动确认的错法（发现），用户在界面上的人工点选记录为候选内的答案（收集）。

**双事件流设计**：

| 函数 | 调用方 | 说明 |
|------|--------|------|
| `record_pending(raw_name, candidates, slot_index)` | `OcrWorker` 工作线程 | 识别时遇到未决槽位调用，记录 OCR 原文 + 候选列表 |
| `record_confirmation(raw_name, confirmed_name, slot_index)` | GUI 线程 | 用户在 MatchGuidePanel / RecommendationPanel 人工确认时调用 |

**文件**：`data/ocr_name_pending_stats.json`（版本化 JSON），结构为 `{version, entries: {"<OCR原文>": {count, candidates, confirmations, last_seen}}}`。

**防虚增**：60 秒节流窗口（`_THROTTLE_SECONDS=60`），同一错法在该窗口内的重复识别不累计。计数语义为「节流后的记录次数」，排序有意义、绝对值无意义。

**原子写入**：`_LOCK = threading.Lock()` 串行化"读-改-原子替换"；任何 IO 失败仅告警降级，绝不影响识别主流程。

### 3.10 免责声明状态管理（disclaimer_state.py）

`src/config/disclaimer_state.py`（53 行）管理免责声明的接受状态，持久化到 `config/.disclaimer_state.json`。

- **版本化**：`DISCLAIMER_VERSION = "1.0"`，对应 `TERMS.md` 第 9 节版本号。仅在免责声明文本实质修订时递增，驱动启动弹窗重新展示。
- **`should_show()`**：检查是否需要展示免责声明——从未接受过，或接受的文本版本已过期。状态文件缺失、损坏或字段非法时一律按"未接受"处理。
- **`mark_accepted()`**：记录当前版本为已接受。
- **启动流程**：`main.py` 在 `QApplication()` 初始化后、窗口创建前检查免责声明，需要展示时弹出 `DisclaimerDialog`，用户确认后进入应用。

---

## 四、数据管理层细节

### 4.1 DataManager 泛型基类

`DataManager[V_co]`（位于 `manager.py`）定义了所有 Manager 共用的通用操作，领域键由子类通过 `_parse_models(data, key_of)` 注入：

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `load()` | — | list[DataIssue] | 逐条校验并返回该文件的问题列表 |
| `save()` | — | None | 原子写入 JSON（tmp → rename） |
| `get(key)` | 泛型 | V_co \| None | 通用字典键查询 |
| `list_all()` | — | list[V_co] | 全部数据 |
| `add(item, key)` | V_co, 泛型 | None | 新增（重复抛 ValueError） |
| `update(item, key)` | V_co, 泛型 | None | 覆盖式 upsert |
| `delete(key)` | 泛型 | None | 删除（不存在静默） |
| `clear_all()` | — | int | 清空并返回清除条数 |
| `snapshot_items()` | — | dict | 当前内存数据快照 |
| `restore_items(snapshot)` | dict | None | 按快照恢复内存（写盘失败回滚用） |

`HeroManager` / `SynergyManager` / `GuideManager` / `ComboManager` / `AnnouncementManager` 五个子类各自实现领域键（`ComboManager` 的键为排序后的 `(hero1_id, hero2_id)`）。坏记录和重复键仅跳过该项并记录 `DataIssue`，不会阻断同文件中的其他合法记录。`DataFacade.load_all()` 汇总为 `LoadReport`，再执行英雄、相性和攻略之间的引用校验。

#### 4.1.1 JsonRepository 基类（2026-08 知识库维护优化）

`src/data/json_repository.py` 统一维护仓库的数据安全基建（全库原子写收敛）：

- **`atomic_write_json(path, data, indent=2)`** — UTF-8/LF 原子写：`mkstemp` 同目录唯一临时文件 → 写入后 `flush + fsync` → `replace`；异常清理临时文件并重新抛出，原文件保持不变。`DataManager._save_unlocked`、`card_catalog._JsonRepository` 与四个维护仓库均委托此函数。
- **`JsonRepository`** — 四个维护仓库（`CardPointsRepository` / `EquipAttrsRepository` / `HeroClassificationRepository` / `SpecialCardRepository`）的公共基类：
  - `_read_root()`：`RLock` 加锁读盘，重置加载状态，文件缺失记 warning、解析失败记 error（`DataIssue`）；
  - `save_payload()`：加锁 + `atomic_write_json` 写盘；
  - `_snapshot()/_restore()/_save_or_rollback()`：CRUD 先改内存，写盘失败恢复内存快照并重新抛出，避免“看似失败、实际已变”的脏状态；UI 在保存失败后 `reload_data()` 与磁盘重新对齐。
- 校验增强：`CardPointItem`/`JudgeRuleItem` 名称 strip 与非空校验、花色点数 `model_validator` 非空拦截；`SpecialCardItem.stackable` 白名单（是/否/—）。

### 4.2 文件与数据量

| 数据文件 | 管理类 | 数据量 |
|----------|--------|--------|
| `data/heroes.json` | HeroManager(DataManager[Hero]) | 186 武将 / 461 技能 |
| `data/synergies.json` | SynergyManager(DataManager[SynergyScore]) | 55 条相性（当前数据） |
| `data/guides.json` | GuideManager(DataManager[HeroGuide]) | 162 份攻略（当前数据） |
| `data/cards.json` | — | 基础卡牌 |
| `config/faction_colors.json` | —（直接读取） | 势力配色，支持在设置中新增势力 |
| `data/card_points.json` | CardPointsRepository | 162 张牌花色点数（72 组合）+ 12 条判定规则 |
| `data/equip_attrs.json` | EquipAttrsRepository | 26 件装备属性（细分/攻击范围/距离修正） |
| `data/special_cards.json` | SpecialCardRepository | 专属牌/专属战法牌/特殊牌区/状态·标记/概念（83 条） |
| `data/hero_classification.json` | HeroClassificationRepository | 武将分类/克制链/武将归类（16 类、200 条武将归类；AI 从技能文本总结，属 DWD 中间产物，非 ODS；`a5fde97` 起分类条目不再携带 `typical_heroes` 字段，仓储提供 `heroes_in_category()` 反查） |
| `data/mjs_adjustments.json` | hero_timeline（`load_timeline` / `append_announcement_events`） | 武将变更时间轴：144 条事件（126 初始化 + 18 公告追加）；RAG 语料块 `as_of` 版本戳的事实源，不属"裁定权威 6 JSON" |
| `data/combos.json` | ComboManager | 实战配队 1570 条（座次 + position 交叉校验，落盘按 `(-rating, hero1_id, hero2_id)` 稳定排序；含逻辑删除字段 `deleted` / `deleted_at`） |
| `data/card_snapshot.json` | card_sync_store | 卡牌百科快照（`CardSnapshot`，全量卡片当前状态） |
| `data/card_changes.json` | card_sync_store | 卡牌百科变更记录（`CardChangeRecord`，未确认的官网差异列表） |
| `data/武将推荐指数状态.json` | —（`recommendation_index_repository` 写） | 推荐指数生成状态（运行时状态文件，非榜单数据） |
| `data/2v2{胜率,出场}排行.csv` `data/巅峰赛{胜率,出场}排行.csv` `data/武将放逐.csv` | —（榜单导入写） | 官方榜单，各 175 行；表头：胜率榜 `排名,武将,胜率`，出场/放逐榜 `排名,武将`；`_待复核.csv` 为同名副本 |
| `data/raw_guides/` | —（社区素材，未入库 raw） | jinxia/guides 45 篇武将攻略 + jinxia/combos 4md+1csv |
| `data/rag_corpus/*.json` | —（`build_*_corpus.py` 生成） | 12 个语料文件 / 2128 个检索块（含组合 509、攻略 357、武将分类 186） |
| `data/ocr_name_pending_stats.json` | pending_stats | OCR 未决错法频次与人工确认记录（运行时状态文件，60 秒节流，原子写入） |
| `config/.disclaimer_state.json` | disclaimer_state | 免责声明接受状态（版本化，`config/` 下） |

### 4.3 HeroManager 方法清单

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `add_hero(hero)` | Hero | None | 已存在抛 ValueError |
| `get_hero(hero_id)` | int | Hero \| None | 精确 ID 查找 |
| `get_hero_by_name(name)` | str | Hero \| None | 精确名称查找 |
| `update_hero(hero)` | Hero | None | 覆盖式 upsert |
| `delete_hero(hero_id)` | int | None | 不存在静默退出 |
| `list_heroes()` | — | list[Hero] | 全部（已排序） |
| `list_factions()` | — | list[str] | 所有势力名称 |

### 4.4 SynergyManager 方法清单

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `add_synergy(score)` | SynergyScore | None | (A,B) 或 (B,A) 已存在抛 ValueError |
| `get_synergy(a_id, b_id)` | (int, int) | SynergyScore \| None | 自动排序 key |
| `update_synergy(score)` | SynergyScore | None | 覆盖 |
| `delete_synergy(a_id, b_id)` | (int, int) | None | 自动排序 key |
| `list_synergies()` | — | list[SynergyScore] | 全部 |
| `list_synergies_for_hero(hero_id)` | int | list[SynergyScore] | 该武将涉及的所有相性 |

`SynergyScore.last_updated` 记录最后成功生成相性评分的日期，格式为 `YYYY-MM-DD`。手工编辑相性内容时保留该日期，不把编辑操作误记为重新生成。

**双向归一实现**：
```python
def _make_key(self, a_id: int, b_id: int) -> tuple[int, int]:
    return tuple(sorted([a_id, b_id]))
```
`(A=114, B=115)` 和 `(A=115, B=114)` 均映射到 `(114, 115)`。

### 4.5 GuideManager 方法清单

| 方法 | 参数 | 返回 | 说明 |
|------|------|------|------|
| `add_guide(guide)` | HeroGuide | None | 同一 hero_id 重复抛 ValueError |
| `get_guide(hero_id)` | int | HeroGuide \| None | 按武将 ID 查询 |
| `update_guide(guide)` | HeroGuide | None | 覆盖 |
| `delete_guide(hero_id)` | int | None | 不存在静默 |
| `list_guides()` | — | list[HeroGuide] | 全部 |

### 4.6 DataFacade 门面

定义于 `src/data/facade.py`（审计 F3：原与基类同居 manager.py 形成循环依赖，拆出后循环消除）：

```python
class DataFacade:
    heroes: HeroManager
    synergies: SynergyManager
    guides: GuideManager

    def load_all(self) → LoadReport # 三个 load()、引用校验和问题汇总
    def get_stats(self) → dict     # 返回 {heroes: N, synergies: N, guides: N}
```

### 4.6.1 架构分层收口（2026-09，阶段三十）

架构分层收口围绕三层防线推进，确保 UI 层不直接引用数据层内部实现、榜单数据通过 provider 回调注入、行数增长受棘轮守护：

**① UI 数据 import 白名单**：`tests/test_architecture.py` 的 `ALLOWED_DATA_CONSTANTS` / `ALLOWED_DATA_FUNCTIONS` 定义 UI 层允许从数据层导入的常量与函数白名单，未在白名单内的数据层符号导入会在架构测试中报错。新依赖需经评审后加入白名单，防止 UI 层隐式绑定数据层内部结构。

**② 榜数据 provider 注入**：对局攻略页与巅峰赛胜率/推荐指数数据不再直接 import 数据层仓库，改为经 provider 回调注入。`AppServices` 装配时注册 provider 回调，UI 面板通过回调获取胜率排行、出场排行和推荐指数快照，切断 UI → data 的直接 import 链。

**③ FILE_LINE_BUDGETS 行数棘轮守护**：`tests/test_architecture.py` 的 `FILE_LINE_BUDGETS` 字典为关键文件设定行数上限，CI 执行时检查每个文件实际行数不超过预算值，超限则测试失败。棘轮机制确保重构后文件行数可以下调，但不允许无评审地增长。

### 4.6.2 src/data 解除循环依赖（2026-09，阶段三十）

`src/data/` 模块曾存在三处循环依赖，通过拆分门面与数据问题类型消除：

| 循环 | 原状 | 拆分方案 |
|------|------|----------|
| `facade.py` ↔ `manager.py` | DataFacade 与基类 Manager 同居 `manager.py`，相互引用形成循环 | DataFacade 拆分至独立 `facade.py`，Manager 基类回归 `manager.py`，打破循环 |
| `DataIssue` / `LoadReport` ↔ Manager | 数据问题类型定义在 `manager.py`，与 Manager 基类耦合 | `DataIssue` 与 `LoadReport` 拆分至独立 `issues.py`，Manager 与 Facade 均引用 `issues.py`，问题类型不再绑定管理器 |
| `manager.py` 职责过载 | 基类同时承担"管理器基类"与"数据问题定义"与"门面聚合"三重职责 | `manager.py` 回归纯管理器基类职责，门面聚合由 `facade.py` 承担，数据问题类型由 `issues.py` 承担 |

拆分后依赖关系为：`facade.py` → `manager.py` + `issues.py`；`manager.py` → `issues.py`；`issues.py` 无上游依赖（纯数据定义）。CI 架构测试 `test_no_circular_imports` 验证 `src/data/` 模块间无循环导入。

### 4.7 增量更新

```python
# src/data/facade.py（审计 C1 自 manager.py 迁入）
def apply_incremental_update(data_dir, update)
```

支持 `IncrementalUpdate` 模型中的三类变更：

| 变更类型 | 处理方式 |
|---------|----------|
| `added_heroes` | `hero_mgr.add_hero()`，已存在则 warning 跳过 |
| `modified_heroes` | `hero_mgr.update_hero()` |
| `removed_heroes` | 删除 hero + 关联的 synergy 和 guide |

### 4.8 武将变更时间轴（hero_timeline.py）

纯数据层模块，无 UI 与 Qt 依赖，职责边界为「时间轴读写 + RAG 版本戳」（TRIGGER_OVERRIDES 映射表及相关函数已于 2026-09 拆除，模块回归纯时间轴读写与版本戳职责）。事实源 `data/mjs_adjustments.json`：

```
{
  "init_imported_at": "2026-08-29",        # 首次全量注入日期
  "init_source_last_updated": "2026-08-25", # 初始化快照对应源最后更新日
  "corpus_base_date": "2026-08-28",         # 语料块默认 as_of 基线
  "events": [ ...144 条... ]                # 126 条初始化 + 18 条公告追加
}
```

**两个写入源**

| 来源 | 入口 | 语义 |
|------|------|------|
| 首次全量初始化 | `python -m src.scripts.import_hero_adjustments --input <json>` | 一次性注入 A 类快照，写入 `init_*` 三件套 |
| 公告追加 | `announcement_service._sync_timeline()` → `build_timeline_events()` → `append_announcement_events()` | 幂等扫描全部 `hero_related` 公告，按 `ref` 与 `(date, hero)` 去重；异常吞掉不中断公告检查 |

**读写与查询接口**：`load_timeline()` / `save_timeline()` / `append_announcement_events()` / `normalize_change_type()`，以及按武将取当前与历史版本的时间轴查询。

**语料块版本戳**：`build_guide_corpus.py` / `build_rag_corpus.py` 读取时间轴后为武将语料块打 `as_of`、`is_current`、`content_md5`，过时块附 `staleness_reason` / `staleness_hint`；`rag_prompt` 检索层**默认只召当前版本**（`is_current=true`），避免旧版本语料进入 Prompt。

### 4.9 卡牌百科同步仓储（card_sync_store.py）

纯数据层模块，无 UI 与 Qt 依赖，负责卡牌百科同步的快照与变更记录持久化。

**数据模型**：

| 模型 | 文件 | 说明 |
|------|------|------|
| `CardSnapshot` | `data/card_snapshot.json` | 卡片快照：全量卡片当前状态（id / name / type / points / effect 等），用于下次 diff 的基准 |
| `CardChangeRecord` | `data/card_changes.json` | 变更记录：官网与快照的差异列表（added / modified / removed），确认后应用并清除 |

**核心函数**：

| 函数 | 说明 |
|------|------|
| `load_snapshot() → CardSnapshot \| None` | 加载上次快照 |
| `save_snapshot(cards) → None` | 保存当前快照 |
| `load_changes() → list[CardChangeRecord]` | 加载未确认的变更记录 |
| `save_changes(changes) → None` | 保存变更记录 |
| `clear_changes() → None` | 清除变更记录（应用更新后调用） |

> `card_sync_store` 使用 `JsonRepository` 基类，继承原子写、加锁和写盘失败内存回滚能力，与四个维护仓库（CardPointsRepository 等）共享同一数据安全基建。

---

## 五、UI 层细节

### 5.1 文件行数统计

| 文件 | 行数 | 组件层级 |
|------|------|----------|
| app/main_window.py | 639 | QMainWindow（顶层装配、菜单、应用外壳与界面绑定；横幅关闭按钮装配，重弹判定内聚协调器；`_goto_rag_maintenance` 语料欠账跳转桥接，1acaa76） |
| app/app_services.py | 102 | 组合根（聚合业务服务实例并注入主窗口与各面板） |
| app/shell_widgets.py | 209 | QWidget（左侧 NavigationRail 与顶部 ContextHeader） |
| app/poll_coordinator.py | 572 | QObject（轮询编排、后台任务与结果状态迁移；含闲置暂停检测、帧静止整拍跳过、冷却期探测路由） |
| app/frame_fingerprint.py | 33 | 整帧降采样指纹（32×18 灰度，MAD 阈值 3.0） |
| app/status_chips.py | 75 | 状态栏胶囊（常驻状态展示与点击打开配置） |
| app/disclaimer_dialog.py | 68 | QDialog（免责声明对话框） |
| app/app_icon.py | 59 | 应用图标（多目录回退定位） |
| generation/ai_generation_workflow.py | 439 | QObject（攻略与相性 UI 工作流；`_rag_stale_hint()` 生成前语料欠账毫秒级预检与知情提示，1acaa76） |
| generation/backend_choose_dialog.py | 207 | QDialog（后端选择 + RAG 增强/经典模式） |
| generation/guide_progress_dialog.py | 204 | QDialog（生成进度，OK/FAIL/重试分开匹配；`rag_stale_hint` 常驻黄字知情条，1acaa76） |
| generation/guide_fetch_dialog.py | 98 | QDialog（攻略范围选择） |
| generation/synergy_pair_dialog.py | 155 | QDialog（2~8 武将两两配对，固定补缺失并刷新落后） |
| generation/synergy_refresh_dialog.py | 200 | QDialog（落后相性配对勾选刷新） |
| generation/synergy_single_dialog.py | 30 | QDialog（选定武将 × 全体） |
| library/hero_browser.py | 607 | QWidget（资料左栏、身份头部、上下文操作和详情协调） |
| library/hero_detail_views.py | 534 | QWidget（信息、攻略摘要和相性 Tab 渲染） |
| maintenance/hero_classification_panel.py | 188 | QWidget（武将分类维护装配壳：页签/保存编排，审计 G6 拆分后三页签入 classification/；归类变更信号联动刷新分类详情） |
| library/card_management_panel.py | 877 | QWidget（卡牌浏览、版本调整与字段配置） |
| maintenance/special_cards_panel.py | 499 | QWidget（专属牌 / 战法牌 / 状态·标记 / 概念维护，自 library 迁入） |
| library/combo_management_dialog.py | 202 | QDialog（实战配队管理） |
| library/combo_edit_dialog.py | 231 | QDialog（实战配队编辑） |
| library/hero_edit_dialog.py | 82 | QDialog（武将编辑） |
| library/guide_edit_dialog.py | 138 | QDialog（攻略编辑） |
| library/hero_relation_select_dialog.py | 124 | QDialog（攻略关系武将多选） |
| library/synergy_edit_dialog.py | 89 | QDialog（相性编辑） |
| library/fetch_dialog.py | 31 | QDialog（继承基类） |
| match/match_guide_panel.py | 755 | QWidget（2v2 阵容核对与临场攻略工作台） |
| match/match_lineup_state.py | 361 | 阵容状态（我方/敌方/未定分组与边沿重置） |
| match/match_analysis_view.py | 325 | QWidget（总览/我方打法/对抗敌方/单将详情渲染） |
| match/peak_select_panel.py | 505 | QWidget（巅峰赛选将工作台） |
| match/peak_hero_card.py | 164 | QWidget（巅峰赛武将卡片 + 禁选建议/实战配队角标） |
| recommendation/recommendation_panel.py | 862 | QWidget（2×4 卡片 + 实战配队横条） |
| recommendation/hero_card_widget.py | — | 推荐卡片 |
| configuration/emulator_config_dialog.py | 773 | QDialog（模拟器配置状态与操作协调） |
| configuration/emulator_config_sections.py | 365 | QGroupBox（设备、模板和 OCR 参数视图） |
| configuration/whitelist_config_dialog.py | 273 | QDialog（白名单配置：错法观察清单 A+/A/B/C 分类 + 用户层白名单维护） |
| configuration/settings_dialog.py | 582 | QDialog（多 API 档案 + 运行参数 + 价格） |
| configuration/faction_color_dialog.py | — | QDialog（势力配色，数组结构 `[{faction, color}]`，位置即展示顺序） |
| configuration/roi_selector.py | 403 | QDialog（框选模板区域，不随底图原始分辨率撑高） |
| data_admin/official_data_import_dialog.py | 224 | QDialog（榜单图片选择、进度条、完成/失败提示） |
| data_admin/official_import_review_dialog.py | 145 | QDialog（待复核逐条确认） |
| data_admin/combos_import_dialog.py | 458 | QDialog（实战配队异步导入；全量 / 按武将双页签、完成摘要弹窗 + worker 引用治理） |
| data_admin/announcement_dialog.py | 176 | QDialog（公告检查与逐武将 diff） |
| data_admin/hero_update_confirm_dialog.py | 279 | QDialog（武将更新确认；所见即所得勾选采集 + `official_ok` 降级提示条，e435cb0/4ff8d68） |
| data_admin/data_management_dialog.py | 133 | QDialog（攻略/相性清空与恢复） |
| data_admin/card_sync_dialog.py | ~160 | QDialog（卡牌百科更新确认：展示变更明细 + 确认后应用更新） |
| maintenance/maintenance_workspace.py | 445 | QWidget（左栏 11 项维护对象导航 + 右侧工作区 + 底部折叠日志；头部执行历史下拉，6db5355；任务期间行禁用置灰与光标切换 changeEvent，2026-12-23） |
| maintenance/rag_maintenance_panel.py | 749 | QWidget（知识库维护工作台业务逻辑：语料与索引状态 / 本周待办条与待办角标 / 一键重建 / 执行历史快照 / 只读语料查看 / 时效定位导航站提取 / 页内工作区承载与主窗口关闭前 confirm_close；判定已下沉 corpus_freshness，1acaa76；2026-12-19~22 改版后复测） |
| maintenance/rule_doc_panel.py | 398 | QWidget（元规则维护装配壳：四子页签已拆分出仓 rule_doc/ 子包，脚本底座与跨页编排留壳；「刷新状态」不再弹丢弃确认——差异表编辑由 DiffTab 按行身份保留，2026-12-23） |
| maintenance/index_refinement_dialog.py | 1029 | QDialog（索引精化工作台；时效复核定位与逐站导航 + 批量建议进度小窗 bd0ee62/c0ef7a8/dc377e6 + 失败块标红与「重试失败项（N）」2026-12-23） |
| maintenance/readonly_viewer_dialog.py | 96 | QDialog（只读长文本查看器：元信息 + 全文 + 查找回绕续找，6db5355） |
| maintenance/suggest_progress_dialog.py | 79 | QDialog（批量 LLM 建议非模态进度小窗，dc377e6） |
| maintenance/card_points_panel.py | 481 | QWidget（卡牌点数维护） |
| maintenance/equip_attrs_panel.py | 167 | QWidget（装备属性维护） |
| shared/style.py | 1307 | 样式表常量（设计 token 唯一来源） |
| shared/widgets.py | 419 | 通用控件（对话框基类、按钮、空态等） |
| shared/master_detail.py | 103 | QWidget（主从列表骨架，资料库三面板统一接入） |
| shared/hero_select_dialog.py | 357 | QDialog（武将多选基类） |
| shared/hero_dialogs.py | 97 | 武将弹窗编排 |
| shared/guide_detail_dialog.py | 295 | QDialog（攻略详情） |
| shared/combo_detail.py | 60 | 实战配队详情片段 |
| shared/checkable_combo.py | 288 | 可勾选下拉 |
| shared/capture_lock.py | 43 | 截图单飞锁（`CaptureRequestLock`） |
| shared/rich_diff.py | 123 | 富文本 diff |
| shared/portrait.py | 34 | 头像加载 |
| shared/persist.py | 67 | UI 尺寸/几何持久化 |
| shared/faction_colors.py | 55 | 势力配色读取（`sort_factions_by_config()` 按配置数组位置排序） |
| shared/markdown_renderer.py | 17 | Markdown → HTML |
| shared/chinese_translator.py | 96 | Qt 标准控件中文翻译安装（自 ui/app 下沉） |

> 合计 81 个 UI 模块文件。行数随迭代变动，以仓库实际为准。

### 5.2 主窗口外壳与信号拓扑

阶段三应用外壳由左侧 `NavigationRail`、顶部 `ContextHeader`、工作区内容和底部状态栏组成。左侧导航固定承载**资料库、选将推荐、巅峰赛选将、对局攻略**四个长期工作区（知识库维护为第 5 个工作区）；顶部显示当前工作区标题、说明、资料库操作及全局设置。主内容继续复用原 `QTabWidget` 和页面实例，仅隐藏主 `TabBar`，由 `NavigationRail` 驱动切换；资料库内部仍使用可见的”武将资料 / 卡牌图鉴”二级页签，因此搜索、滚动、识别结果和二级页签状态不会因切换工作区而丢失。

业务服务的装配与注入收敛到组合根 `AppServices`（`src/ui/app/app_services.py`）：集中实例化采集 / OCR / 生成 / 分析等服务并完成信号接线，主窗口只消费其聚合句柄。轮询编排由 `PollCoordinator` 承接（信号 `OcrService.poll_tick` → `_on_poll_tick()` → 后台线程执行截图与 OCR → `_consume_poll_result()` 提交状态）。

**启动时免责声明（2026-09 新增）**：`main.py` 在 `QApplication()` 初始化后检查 `disclaimer_state.should_show()`，需要展示时弹出 `DisclaimerDialog`（`src/ui/app/disclaimer_dialog.py`），用户确认后写入接受状态再进入应用。版本化策略确保仅在条款实质修订时重复展示。

**白名单配置入口（2026-09 新增）**：主窗口「工具」菜单增加「白名单配置」项，打开 `WhitelistConfigDialog`（`src/ui/configuration/whitelist_config_dialog.py`）。对话框展示错法观察清单（按 A+/A/B/C 分类排序，A+ 为高频未决错法）与用户层白名单维护（`data/ocr_confusion_overrides.json`）。新增对白名单的静态冲突检查（`find_whitelist_conflicts()`），写入后调用 `CaptureService.reset_ocr_recognizer_cache()` 使新白名单立即生效。

左侧导航请求通过主 Tab 容器切换，Tab 的 `currentChanged` 再同步导航选中态和 `ContextHeader`。OCR 自动跳转保持原调用边界，只执行 `setCurrentWidget()`，无需直接访问外壳控件。窗口宽度小于 1040px 时导航强制折叠；回到宽屏后恢复用户本次会话中的展开/折叠选择。

兼容菜单栏和顶部入口共享 `MainWindow._actions` 创建的 `QAction`，不重复绑定业务回调，`Ctrl+Q` 与 `F5` 保持有效。底部状态栏由 `StatusChips`（`src/ui/app/status_chips.py`）渲染：左侧显示数据统计及采集、生成、截图、OCR 预热等当前任务消息；右侧模拟器状态常驻显示 ADB 连接；OCR 状态常驻显示轮询运行状态。任务消息不会覆盖后两者，点击常驻状态可打开模拟器配置。

资料库的卡牌图鉴、专属牌、武将分类三个主从面板统一接入 `MasterDetailPane`（`src/ui/shared/master_detail.py`，103 行）——主从列表骨架封装左侧列表 + 右侧详情 + 上下文操作栏的通用布局与状态同步，三个面板只注入数据适配与编辑入口，避免各自实现主从滚动与选中同步。资料库编辑对话框统一走 `run_edit_dialog()`（模态编辑循环），编辑成功后由面板自行刷新，不再逐处手写 `exec()` 与刷新分支。

**菜单栏重排（2026-09，阶段二十八）**：主窗口菜单栏从原来的「文件 / 配置 / 导入 / 数据管理 / 帮助」重排为四顶层：**文件、配置、数据、帮助**。变化点：① 原「导入」菜单取消，官方数据导入 / 实战配队导入等入口移入「数据」菜单；② 「攻略获取」改名为「攻略生成」；③ 原「数据管理」菜单改名为「清空攻略/相性数据」并入「数据」菜单。当前菜单栏结构：

- **文件**：重新加载数据 / 退出
- **配置**：API 配置 / 模拟器配置 / 势力配色 / 白名单配置
- **数据**：公告更新检查 / 公告日志 / 卡牌百科更新检查 / 百科忽略名单管理 / 武将获取(全量/增量/指定) / 攻略生成(全量/增量/指定) / 武将相性(选定武将/指定配对计算/落后相性刷新/实战配队生成) / 官方数据导入 / 实战配队导入 / 清空攻略/相性数据
- **帮助**：关于

测试 `test_menubar_top_level_titles` 锁定顶层标题为 `["文件", "配置", "数据", "帮助"]`。

**主窗口四阶段拆分（2026-09，阶段二十九）**：主窗口 `MainWindow` 从"全装配"收敛为组合根，四阶段渐进拆分：

| 阶段 | 组件 | 文件 | 职责 |
|------|------|------|------|
| ① | `AppServices`（组合根） | `app/app_services.py`（102 行） | 协作对象装配收敛：集中实例化采集 / OCR / 生成 / 分析等服务并完成信号接线，主窗口只消费其聚合句柄 |
| ② | `StatusChips`（自足组件） | `app/status_chips.py`（75 行） | 状态栏常驻态：数据统计、当前任务消息、模拟器 ADB 连接状态、OCR 轮询运行状态；点击常驻状态可打开模拟器配置 |
| ③ | `ProgressReporter`（进度出口） | `app/progress_reporter.py` | 进度出口统一：各服务进度信号经此统一转换为主窗口可消费格式 |
| ④ | `PollCoordinator` / `AnnouncementUpdateCoordinator`（管线下沉） | `app/poll_coordinator.py`（572 行） | OCR 轮询与公告更新两条管线下沉：轮询编排、后台任务与结果状态迁移；公告更新检查编排 |

```
MainWindow.__init__
 ├── HeroFetchService ─── 武将采集
 │   ├── status_changed → _on_fetch_status (状态栏)
 │   ├── fetch_completed → _on_fetch_completed (弹窗提示)
 │   └── error_occurred → _on_fetch_error (弹窗警告)
 ├── AiGenerationWorkflow ─── 攻略与相性 UI 编排
 │   ├── GuideFetchService
 │   │   ├── status_changed → workflow.status_changed → _on_fetch_status
 │   │   ├── progress_output/value → GuideProgressDialog
 │   │   ├── fetch_completed → GuideManager.load() → guides_changed
 │   │   └── error_occurred → _on_guide_error (QMessageBox 详情列出 failed_items 失败武将清单)
 │   ├── SynergyFetchService
 │   │   ├── status_changed → workflow.status_changed → _on_fetch_status
 │   │   ├── progress_output/value → GuideProgressDialog
 │   │   ├── fetch_completed → SynergyManager.load() → synergies_changed
 │   │   └── error_occurred → _on_synergy_error (QMessageBox 详情列出 failed_items 失败相性对清单)
 │   ├── guides_changed → _on_guides_generated → 更新统计状态栏
 │   └── synergies_changed → _on_synergies_generated → 刷新浏览器/推荐页和统计
 ├── CaptureService ─── 截图
 │   ├── status_changed → _status_label.setText
 │   ├── capture_completed → _on_capture_completed / _on_capture_result (通知推荐面板)
 │   └── capture_failed → QMessageBox.warning
 └── OcrService ─── OCR + 持续轮询
     ├── status_changed → _status_label.setText
     ├── template_changed → 更新 UI 状态
     └── poll_tick → _on_poll_capture (轮询编排：截图→模板匹配→OCR→结果填入推荐面板)
```

### 5.3 对局攻略页面（MatchGuidePanel）

对局攻略与资料库、选将推荐同属左侧导航的一级工作区。页面内部使用 `PageActionBar` 展示识别状态、唯一主要识别操作和“更多”菜单，不重复外壳标题。结果区采用不可折叠的 42/58 水平分割：左栏固定阵容确认区，并在独立纵向滚动区展示四张 176～250px 宽的紧凑卡片；右栏展示总览、我方打法、对抗敌方和单将详情。两侧禁止横向滚动，长文本自动换行。

页面可识别已连接的 MuMu 画面或从本地图片导入，结果态将图片导入、保存截图和清空阵容收纳到“更多”。两种识别入口均通过 `template_name="match_guide"` 和 `force_ocr=True` 更新卡片；保存截图不触发 OCR。卡片分别展示识别状态与敌我席位状态，并用互斥“我方 / 敌方 / 未定”分段控件调整；【楚军】/【汉军】标签只用于校验席位结果。`LineupState` 继续负责槽位、敌我人数限制、主将和显式确认；新 OCR 或人工调整会清除旧分析并要求重新确认。

**名字未决时按座次划分敌我（2026-09 修复）**：当 OCR 识别的武将名字未决（未确认）时，仍按座次位置划分敌我阵营——候选内纠错不再清空重划。`LineupState`（`match_lineup_state.py`）的敌我划分逻辑修复为按座次而非按名字确认状态，确保未决槽位也能正确显示阵营归属。

### 5.4 模拟器配置对话框（EmulatorConfigDialog）

位于 配置 → 模拟器配置，与 SettingsDialog 同级菜单入口。

`EmulatorConfigCoordinator` 持有配置草稿、设备列表、共享会话状态，以及模板和 ROI 布局截图生命周期，集中调用 `CaptureService`、`EmulatorOperationService` 与 `OcrService`。`EmulatorDeviceSection`、`EmulatorTemplateSection` 和 `EmulatorOcrPollingSection` 分别构建设备页、识别任务面板和自动化控件并发出操作信号；`EmulatorConfigDialog` 负责双页导航组装、状态协调、文件选择、ROI 框选及用户提示。关闭对话框时由协调器停止后台操作，避免迟到回调更新已销毁的控件。

**功能分区**：

```
┌────────────────────────────────────────────────────────┐
│ 模拟器配置                              ● ADB 会话状态 │
├──────────────┬─────────────────────────────────────────┤
│ 设备与连接   │ 当前设备 [MuMu 实例 ▼] [刷新]           │
│              │ 端口 / 实例运行状态                      │
│ 识别与自动化 │ ADB 路径 [只读] [浏览] [自动探测]       │
│              │                      [连接] [测试连接]    │
│              │                                         │
│              │ 识别页：OCR/轮询开关                    │
│              │ [武将选择：模板/阈值/冷却/ROI]          │
│              │ [对局攻略：模板/阈值/ROI]               │
├──────────────┴─────────────────────────────────────────┤
│                                       [取消] [保存]     │
└────────────────────────────────────────────────────────┘
```

顶部 ADB 状态与底部操作栏固定，两个内容页独立纵向滚动。识别任务在宽窗口中双列展示，在最低 760px 宽度下自动切换为上下排列，不产生横向滚动。

**连接管理**：
- **自动探测**：通过注册表、环境变量 `MUMU_HOME`、常见安装路径查找 `adb.exe`
- **多设备切换**：`QComboBox` 下拉列出所有 MuMu 实例（● 运行中 / ○ 未运行）
- **一键连接/断开**：单按钮切换，委托 `EmulatorOperationService` 在后台调用 `CaptureService` 的共享 ADB 会话，并通过信号同步状态
- **状态监控**：实例「运行中」使用绿色文字，未运行、未探测和刷新失败使用灰色；ADB 状态按灰色「未连接」→ 橙色「连接中...」→ 绿色「已连接」→ 红色「连接失败」显示

**模板管理**：
- **即时操作**：选择或制作模板后立即加载，不需要点击底部保存
- **武将识别模板**：后台获取共享会话截图 → `RoiSelectorDialog` 框选 ROI → `OcrService.create_template()` 保存到 `templates/wujiang_select.png`
- **对局攻略模板**：独立保存到 `templates/match_guide/template.png`，不会覆盖武将识别模板

**OCR 配置**：
- **启用 OCR 识别**：供显式 OCR 调用路径使用；选将推荐的截图按钮不会自动 OCR
- **持续轮询**：独立于手动截图，定时检测模拟器画面（详见第十二章 12.6 节）
- **匹配阈值**：武将选择和对局攻略分别配置；对局攻略在每次选将模板命中后只触发一次
- **轮询间隔**：1-60 秒；未勾选持续轮询时禁用
- **恢复轮询**：仅持续轮询已勾选且服务处于暂停状态时显示并可用
- **闲置暂停（2026-09 新增）**：连续 5 分钟无画面变化时自动暂停轮询，状态芯片显示"闲置暂停"。用户交互（点击导航、打开配置等）触发恢复。`MUMU_OCR_POLL_IDLE_PAUSE` 控制开关（默认 true）；指纹同时服务帧静止整拍跳过——画面未变且上一拍同任务集全部健康拒识时整拍跳过识别（2026-11-14 新增）
- **识别区域编辑**：选将推荐编辑 8 个名称区域；对局攻略编辑 5 组名称和阵营区域。可从共享 ADB 截图或本地图片打开编辑器，保存后下一次识别立即使用新布局；恢复默认只清除当前页面的本地覆盖
- **保存反馈**：保存识别参数时固定底栏进入 busy 状态，成功后显示短暂 Toast 并关闭

### 5.5 区域框选对话框（RoiSelectorDialog）

在预览图上拖拽鼠标选择矩形区域，返回 `(x, y, w, h)` 坐标给调用方。

**交互流程**：
```
鼠标按下 → 记录 drag_start
鼠标移动 → 实时更新选框 + 坐标信息
鼠标释放 → 完成拖拽
确认 → 按 pixmap/label 缩放比例计算实际 ROI
取消 → 返回 None
```

**坐标缩放**：QLabel 显示缩放后的预览图时，坐标按图片实际绘制区域映射回原图尺寸，并排除等比缩放产生的黑边。

`RoiLayoutEditorDialog` 在同一预览中覆盖全部 ROI，通过下拉选择席位后拖拽编辑；保存时以当前图片尺寸建立新的 `reference_size`。

### 5.6 后端选择对话框（BackendChooseDialog）

**布局**：
```
┌──────────────────────────────────────────────────────┐
│ 标题: 选择生成方式                                     │
│ 语料增强: (•) RAG 语料增强（推荐） ( ) 经典模式     │
│ ┌────────────────┐ ┌────────────────────────────┐    │
│ │  API 方式       │ │  浏览器方式                │    │
│ ├────────────────┤ ├────────────────────────────┤    │
│ │ 模式: 全量获取  │ │ 浏览器模式：通过           │    │
│ │ 需要生成的项数  │ │ Playwright+Edge 自动化     │    │
│ │ 预估 Token     │ │ 操作 DeepSeek 网页版       │    │
│ │ 预估费用       │ │                             │    │
│ └────────────────┘ └────────────────────────────┘    │
│              [确定执行]  [取消]                       │
└──────────────────────────────────────────────────────┘
```

**Tab 切换逻辑**：
```python
def _on_accept(self):
    idx = self._tabs.currentIndex()
    self._selected_backend = "browser" if idx == 1 else "api"
    self.accept()
```

**语料增强选择**：
- 顶部单选组「RAG 语料增强（推荐）/ 经典模式（无 RAG 注入）」，默认 RAG 增强，对 API/浏览器两种后端均生效
- `get_selected_rag() -> bool` 返回选择；`AiGenerationWorkflow._choose_backend()` 返回 `(backend, use_rag)` 元组并透传获取服务
- API Tab 成本估算随选择实时重算：`estimate_item_cost(items, estimate_kind, model, use_rag=...)`（经典模式输入 token 更少）；`estimate_kind`（"guide"/"synergy"）由工作流写入 estimation

### 5.7 攻略生成进度条（GuideProgressDialog）

**UI 组成**：
- 状态文字（"已生成 XXX 的攻略..."）
- 进度条（`current / total`）
- 详情标签（灰色，12px）
- 错误标签（红色，隐藏）
- 关闭按钮（执行中禁用，完成时启用）

**进度更新正则**（OK/FAIL/重试 分开匹配）：
```python
# OK 匹配 — 更新进度条
m = re.search(r"\[(\d+)/(\d+)\]\s*(.+?)\s+OK", text)
# FAIL 匹配 — 更新状态文字但不推进进度条
m = re.search(r"\[(\d+)/(\d+)\]\s*(.+?)\s+FAIL", text)
# 重试匹配 — 限流退避，状态栏显示"重试中"，不推进进度条
m_retry = re.search(r"\[重试\]\s*(.+?)，第\s*(\d+)/(\d+)\s*次，(\d+)\s*秒后重试", text)
```
匹配格式 `"[1/3] 诸葛亮 OK"` 时更新进度条；`"[2/3] 司马懿 FAIL"` 时仅更新状态文字为"生成失败"，不推进进度条位置；`"[重试] HTTP 429，第 1/3 次，2 秒后重试"` 时状态栏显示"⏳ 重试中"，详情栏标注当前进度与重试原因。

**语料欠账常驻知情条（1acaa76，P0-2）**：构造签名新增 `rag_stale_hint=""` 参数——`AiGenerationWorkflow._rag_stale_hint(use_rag)` 在模态 `exec()` 前毫秒级预检（`corpus_freshness.stale_summary()` mtime-only），RAG 增强且语料待重建或索引待同步时返回警示文案（`⚠ 本次 RAG 增强基于 <构建时间> 的语料（…待重建，向量索引待同步），生成内容可能不含最新调整`），以**独立常驻黄字标签**（`progressStaleHintLabel`）渲染在进度条上方——`_status_label` / `_detail_label` 会被流式输出持续覆写，不能承载常驻信息。经典模式（`use_rag=False`）、`RAG_ENABLED=false`、语料与索引全部最新三者均不提示；全程不阻断生成。

> 失败由 CLI 的非零退出码统一表达；父进程只解析 stdout 中的进度行，不再依赖失败文本协议。失败弹窗由 `AiGenerationWorkflow._on_*_error()` 读取 `failed_items` 在"查看详情"中列出失败清单，并通过 `install_details_button_translator()` 汉化详情按钮。

### 5.8 资料库内容页

#### 5.8.1 武将资料（HeroBrowser）

由两个子组件构成：

```
HeroBrowser (QWidget)
 ├── HeroListPanel（左, 240–360px，默认 280px）
 │   ├── QLineEdit（搜索框）
 │   ├── QComboBox（势力筛选）
 │   ├── QLabel（当前筛选结果计数）
 │   ├── QListWidget（武将列表）
 │   ├── Signal: hero_selected(int)
 └── HeroDetailPanel（右，占据剩余宽度）
     ├── 身份头部（名称、势力、定位、体力、手牌摘要）
     │   ├── 当前内容编辑按钮
     │   └── 更多菜单 → 当前内容删除
     ├── Tab 1「武将信息」→ HeroInfoView
     │   ├── QLabel (HTML 渲染基本信息与资料更新时间)
     │   └── QScrollArea (技能列表)
     ├── Tab 2「攻略指南」→ HeroGuideSummaryView
         ├── QScrollArea（统一滚动容器）
         ├── 核心建议（核心要点与应对）
         ├── 新手提醒与流式关系标签
         └── [阅读完整攻略] → GuideDetailDialog
     └── Tab 3「武将相性」→ HeroSynergyView
         ├── 搭档名称/评级筛选与相性表格
         ├── 双击说明列打开 Markdown 预览
         └── 修改/删除写入 SynergyManager 并通知推荐页刷新
```

**模块边界与编辑保存链路：**

```
HeroDetailPanel._on_info_edit()
  -> HeroEditDialog.get_hero()
  -> DataMutationService.update_hero() -> 创建备份 -> HeroManager.save()

HeroDetailPanel._on_guide_edit()
  -> GuideEditDialog._open_relation_selector()
     -> HeroRelationSelectDialog.exec() -> selected_ids
  -> GuideEditDialog.get_guide()
  -> DataMutationService.update_guide() -> 创建备份 -> GuideManager.save()

HeroDetailPanel._on_synergy_edit()
  -> SynergyEditDialog.get_synergy()
  -> DataMutationService.update_synergy() -> 创建备份 -> SynergyManager.save()
```

`hero_browser.py` 保留列表、当前详情状态、编辑对话框、局部刷新和 `data_changed` 通知；三个 Tab 的控件构造与只读渲染位于 `hero_detail_views.py`。编辑器从表单构造并重新校验模型副本，所有编辑、删除写入均交给 `DataMutationService` 统一创建快照、备份与保存；写入失败时重新显示同一编辑实例，因此原模型不被提前修改且输入仍可继续调整。四个对话框分别位于 `hero_edit_dialog.py`、`guide_edit_dialog.py`、`hero_relation_select_dialog.py`、`synergy_edit_dialog.py`。

相性 Tab 的刷新顺序为 `HeroDetailPanel.show_hero()` -> `HeroSynergyView.show_hero()` -> `refresh()` -> `SynergyManager.list_synergies_for_hero()`。双击非说明列或点击修改会打开 `SynergyEditDialog`；保存时通过 `DataMutationService.update_synergy()` 写入，随后触发 `synergies_changed`，由 `MainWindow._on_synergies_changed()` 刷新选将推荐数据。说明列双击使用 `PageHeader + QTextBrowser + DialogFooter` 阅读 Markdown，不修改数据。

**当前内容上下文操作**：
- 身份头部始终只显示一个直接编辑按钮；武将信息、攻略指南、武将相性分别映射为“编辑武将”“编辑攻略”“编辑相性”
- 对应的“删除武将”“删除攻略”“删除相性”收纳在相邻省略号“更多”菜单中，并继续弹出原二次确认
- 无当前武将、无攻略或未选中相性记录时，编辑和删除入口同步禁用
- 页签切换只更新操作文字、处理方法和可用状态，不改变原对话框、`DataMutationService` 或持久化契约
- 编辑保存后触发 `data_changed` 信号刷新左侧列表，选中项保持为当前武将并显示 Toast；写入失败时保留输入，删除完成使用模态结果反馈
- `GuideEditDialog` 中的劣势/优势对局类型和对抗建议通过文本输入编辑；“搭配推荐”通过 `HeroRelationSelectDialog` 选择，支持搜索、势力筛选、预选回填、全选当前筛选和清空选择；确认时按英雄 ID 的稳定顺序写回 `HeroGuide`
- 关系展示标签采用自适应流式可跳转布局；势力筛选改为复用选将推荐配色、带可删除标签、搜索、全选和反选的多选下拉框，超过 5 个势力时显示前 5 个及剩余数量
- 数据栏的武将获取、攻略生成、武将相性指定配对计算三个指定获取对话框统一复用 `CheckableComboBox`，保持相同的势力标签和浅蓝色复选列表交互；右侧上下箭头会明确显示筛选下拉框当前是展开还是收起

**Markdown 渲染**：统一通过 `src.ui.shared.markdown_renderer.render_markdown()` 调用 Mistune，并转义原始 HTML；攻略正文超过 20,000 字时不进入解析。`Skill`、`SynergyScore` 与 `HeroGuide` 的 AI 文本和列表字段均由 Pydantic 限制长度及项目数。

**攻略视觉与交互：**
- 主浏览页保留列表与详情摘要，方便快速切换武将。
- 左侧检索栏限制为 240–360px，搜索和势力筛选下方显示当前结果数量；分隔区两侧均不可完全折叠。
- 右侧身份头部展示当前武将，名称和元数据可换行；内容 Tab 使用弱化的下划线样式，避免与资料库内容页内的二级资料切换器竞争。
- 首屏“核心建议”优先展示核心要点和面对该武将的应对；新手提醒、关系标签和完整攻略入口按需呈现。
- 点击“阅读完整攻略”打开 `GuideDetailDialog`，其中保留 Markdown 正文预览。
- 正文标题明确标注“攻略正文（双击查看完整内容）”；双击预览后打开 `GuideMarkdownDialog` 阅读完整正文。
- 克制/搭配关系使用自适应流式标签，点击后通过 `HeroDetailPanel.hero_requested` 切换到对应武将。
- 武将信息、攻略和相性详情均关闭横向滚动，只允许内容区纵向滚动或文本换行。
- 武将浏览器完成列表信号连接后会主动同步首个默认选中武将，确保启动后右侧详情不会停留在“请选择一个武将”。

**知识库归类/专属牌名单同步（2026-09 新增）**：爬虫更新 `heroes.json` 后，`hero_classification_repository.py` / `hero_classification_panel.py` / `special_cards_panel.py` / `rag_maintenance_panel.py` 随刷新入口同步加载归类/专属牌名单，确保新增武将在分类和专属牌页面中即时可见。（`hero_classification_panel.py` 与 `special_cards_panel.py` 自 `977a8dc` 起由 `library/` 迁入 `maintenance/`。）

#### 5.8.2 卡牌图鉴（CardManagementPanel）

卡牌图鉴与武将资料共享资料库二级导航。顶部工具栏提供搜索、卡牌类型、调整状态、重置和省略号“更多”；左栏限制为 240–360px，显示结果计数、类型分组和卡牌摘要。右侧只用一个基础资料表面承载卡牌身份、官方只读标识、卡牌简述和规则详解，版本调整作为后续内容区，不在基础表面内嵌套卡片。详情区关闭横向滚动，切换卡牌后回到顶部。

“编辑版本调整”只打开当前卡牌的 `CardAnnotationEditDialog`，不编辑 `cards.json`；追加字段的“字段配置”仍位于顶部“更多”菜单并打开 `CardFieldSchemaDialog`。效果记录继续只允许 `active`、`pending`、`expired` 三种状态，界面分别显示“生效中”“待核实”“已失效”，并组合使用绿色、警示色、中性灰与左侧强调线。`active` 置顶，其他记录按状态和修改时间排序；创建时间和修改时间不在前端展示。

### 5.9 选将推荐面板（RecommendationPanel）

```
RecommendationPanel (QWidget)
 ├── PageActionBar：识别状态 + [识别当前阵容] + [更多]
 ├── NoticeBanner：指数过期或可恢复错误
 └── QScrollArea → QGridLayout (2列 × 4行，仅纵向滚动)
      └── HeroCardWidget × 8
           ├── 头像区 (100×129px)
           │   ├── QPixmap (从 images/name.png 加载)
           │   ├── QGridLayout 叠加
           │   │   ├── 名称浮层 (底部, rgba(0,0,0,140))
           │   │   └── 势力标签 (左上角, 色块)
           └── 信息区 (弹性)
               ├── 定位 · 推荐指数 + [技能] [查看攻略] 按钮
               ├── 定位 · 推荐指数（“辅助 · 推荐指数：92 / S”格式；悬停或点击指数查看明细，右侧口径图标始终保留，数据缺失时显示“推荐指数：-- / 数据不足”）
               ├── 分隔线
               ├── 高相性组合标题
               ├── QGridLayout (2列, 搭配+评分)
               ├── 分隔线
               └── 历史单将胜率（前三使用固定 TOP 1/2/3 徽章）
```

**势力配色**：
从 `config/faction_colors.json` 配置文件加载，启动后缓存到全局变量。文件不存在时使用内建兜底配色。2026-09 从 dict 升级为数组结构，数组位置即筛选界面展示顺序：

```json
[
  {"faction": "秦", "color": "#8B4513"},
  {"faction": "汉", "color": "#B22222"},
  {"faction": "楚", "color": "#2F4F4F"},
  {"faction": "赵", "color": "#556B2F"},
  {"faction": "魏", "color": "#800020"},
  {"faction": "燕", "color": "#6A0DAD"},
  {"faction": "齐", "color": "#1B7A3D"},
  {"faction": "韩", "color": "#CD853F"},
  {"faction": "孙吴", "color": "#4169E1"},
  {"faction": "蜀", "color": "#228B22"},
  {"faction": "曹魏", "color": "#800020"},
  {"faction": "群雄", "color": "#8B0000"},
  {"faction": "晋", "color": "#4A6741"},
  {"faction": "新朝", "color": "#B8860B"}
]
```

配色通过公开共享模块 `src/ui/shared/faction_colors.py` 管理：`load_faction_colors()` 负责读取和校验 JSON（数组结构），`sort_factions_by_config()` 按配置数组位置排序（筛选界面展示顺序），`get_faction_colors()` 提供带内建兜底色的缓存，`reload_faction_colors()` 在配置保存后清空缓存并重新加载。势力配色对话框允许新增势力并在点击“保存”后写入该文件（追加到数组末尾），但不允许删除或改名。推荐面板、对局攻略、武将浏览器和可勾选组合控件只依赖这些公开函数，未知势力使用灰色 `#888` 兜底。

**共享 UI 与胜率数据访问**：
- `src/ui/shared/widgets.py` 提供 `DoubleClickLabel`，统一头像双击信号，推荐卡片和对局攻略卡片复用同一控件。
- `src/ui/shared/hero_dialogs.py` 提供 `HeroSkillDialog`，技能描述和结算详情弹窗不再由业务页面私有实现。
- `src/data/win_rate_repository.py` 的 `load_win_rates()` 读取 `data/2v2胜率排行.csv`，默认路径结果缓存；推荐面板和对局攻略页面通过该仓库查询胜率，避免重复实现 CSV 解析。
- `src/data/recommendation_index_repository.py` 读取胜率、出场和放逐三份官方榜单，以 `heroes.json` 的 ID 作为稳定次级排序，生成 `data/武将推荐指数.csv`。低胜率英雄仍显示推荐分，但在自动推荐排序中降级；缺失、越界或重复排名的数据不参与计算。该快照仅由选将推荐页的“重建指数”按钮手动覆盖，其他页面行为只读取已有文件。`is_recommendation_index_stale()` 带自愈校验：即使状态文件被外部误标记为 stale=true，只要三份官方榜单 CSV 的修改时间均不晚于推荐指数快照（`_has_newer_source_file()` 判定），就忽略标记并自动写回 false，避免误弹“推荐指数待重建”横幅（兜底状态文件被 git 历史/命令行操作意外置 true 的场景）。

**数据接口**：
```python
def update_recommendations(self, data: list[dict]) → None
```
接收格式：
```json
[
  {"index": 1, "name": "诸葛亮", "confidence": 0.9823},
  {"index": 2, "name": "司马懿", "confidence": 0.9501}
]
```

**识别与截图流程**：
1. “识别当前阵容”调用 `CaptureService.do_capture(hero_names, force_ocr=True)`，完成后填入 8 个槽位。
2. “更多 > 从图片导入”提交本地图片到 `OcrWorker`。
3. “更多 > 保存截图”调用 `do_capture(perform_ocr=False)`，不更新推荐结果。
4. `_pending_capture_source` 防止重复提交并隔离共享服务回调；空结果和失败通过页内 `NoticeBanner` 提供恢复提示。

**人工确认记录（2026-09 新增）**：用户在推荐面板或对局攻略面板对未决槽位进行人工确认时，调用 `pending_stats.record_confirmation(raw_name, confirmed_name, slot_index)` 记录确认答案。这些数据与 `OcrWorker` 记录的 `record_pending()` 汇入同一文件 `data/ocr_name_pending_stats.json`，供白名单配置对话框的错法观察清单消费。

**`load_from_ocr(ocr_results)`**：
- 接收 OCR 结构化结果 `[{index, raw_name, name, candidates, resolution, confidence, evidence}, ...]`，并兼容旧的 `{index, name, confidence}`
- `name` 为空的待确认槽位只显示 OCR 原文与候选，不加载武将资料、推荐指数、胜率或相性；候选确认只影响当前页面
- 将 name 匹配 HeroManager 中的 Hero 对象
- 加载 `images/<name>.png` 头像
- 刷新当前版本推荐指数快照，卡片以“推荐指数：星级 + 评级”显示；悬停或点击星级查看胜率、出场排名、禁用排名及自动推荐排序，右侧口径图标在数据有效和不足时均保留
- 根据武将名从 `synergies.json` 加载高相性组合数据
- 高相性组合在 OCR 模式下**仅显示当前 8 个武将之间的相性**，不显示数据库中其他武将的相性（通过 `_current_hero_ids` 集合和 `_ocr_mode` 标志控制过滤）
- 根据武将名从 `2v2胜率排行.csv` 加载历史单将胜率，随即对 8 个槽位按胜率降序排名，前三标记固定尺寸的 TOP 1/2/3 徽章
- 未匹配到 HeroManager 的武将名仍显示名称文字供人工判断

**攻略按钮（`HeroCardWidget`）**：
每个 `HeroCardWidget` 信息区头部提供蓝色强调的 [查看攻略] 次要按钮：
- 按钮尺寸 76×26，使用 `PRIMARY_SOFT` 背景、`PRIMARY` 边框和加粗文字，悬停时反转为蓝底白字
- 点击时通过 `guide_clicked = Signal(int)` 信号发射武将 ID
- `RecommendationPanel._show_guide_popup(hero_id)` 接收信号，通过 `GuideManager.get_guide()` 获取攻略
- 弹出 `GuideDetailDialog`（QDialog，默认 720×680，最大高度 760），以外层滚动区展示摘要与正文预览；正文标题标注双击打开方式，双击后由 `GuideMarkdownDialog` 展示完整 Markdown 正文
- 无攻略数据时弹窗显示"暂无攻略数据"

推荐页面已按职责拆分：`recommendation_panel.py` 负责 8 个槽位的数据刷新、相性/胜率查询及截图/OCR 信号协调；`hero_card_widget.py` 负责卡片的展示和交互信号；`guide_detail_dialog.py` 负责攻略详情渲染与关系跳转。原面板模块继续导入并暴露两个类名，旧调用方无需改动。

### 5.10 对话框基类体系

```
BaseHeroSelectDialog (hero_select_dialog.py, ~293行)
 ├── SelectionMode 枚举: MULTI / MULTI_LIMIT / SINGLE
 ├── 搜索框 + 势力网格 + 复选框列表 + 已选计数 + 确认/取消
 │
 ├── HeroFetchDialog (fetch_dialog.py, ~31行)
 │   SelectionMode=MULTI
 │
 ├── GuideFetchDialog (guide_fetch_dialog.py, ~90行)
 │   SelectionMode=MULTI
 │   依赖 HeroManager + GuideManager，按未生成/待更新/已有攻略筛选
 │
 ├── SynergyPairDialog (synergy_pair_dialog.py, ~49行)
 │   SelectionMode=MULTI_LIMIT, max_selection=8，覆盖 _on_accept 允许选择 2~8 个武将
 │
 └── SynergySingleDialog (synergy_single_dialog.py, ~30行)
     SelectionMode=SINGLE
```

选将推荐使用独立的非继承基类弹窗：

| 类 | 文件 | 用途 |
|----|------|------|
| GuideDetailDialog | `guide_detail_dialog.py` | 选将推荐卡片按钮触发的攻略详情弹窗（默认 720×680，最大高度 760），单列分区并支持滚动 |

### 5.11 官方数据导入对话框（OfficialDataImportDialog）

该对话框为 2v2 与武将放逐各提供一个有序图片列表，可单独或同时导入。添加图片时按文件名自然排序，用户可移除或上移、下移；旧版长图使用单项列表，新版分页按列表显示顺序合并。导入期间 `DialogFooter` 进入 busy 状态并禁用列表、导入、取消和关闭操作；进度先显示当前分析/识别页，收到 Worker 的总工作量后显示该类榜单的 `current / total`。完成后通过 Toast 显示每类榜单的图片数、导入条数和待复核条数；失败时恢复控件并隐藏进度条。

```
_start_import()
  -> CaptureService.submit_official_import(paths)
  -> OfficialImportGateway.submit()                          # 审计 G8 后经网关
  -> official_import_progress -> _on_progress_changed()
  -> official_import_completed -> _on_completed() -> accept()
  -> official_import_failed -> _on_failed()
```

该窗口不读取图片、不进行 OCR、不写 CSV；这些操作全部委托给业务服务层。主窗口在弹窗打开期间停止活跃轮询，并在弹窗退出后按连接状态恢复；已入队的常规任务和官方整批任务由唯一 `OcrWorker` 顺序执行。

### 5.12 UI 设计系统（shared/style.py + shared/widgets.py）

`src.ui.shared.style` 统一提供视觉 Token、全局 QSS 和动态语义属性；`src.ui.shared.widgets` 提供页面标题、空状态、状态标签、通知条、标准弹窗底栏和非模态 Toast。`DialogFooter.set_busy()` 统一防重复提交，`show_toast()` 在同一父窗口复用反馈控件并重置隐藏计时器。配置、管理、编辑、选择、导入、进度、ROI 与详情弹窗统一使用标题区、内容区和固定底栏，不改变业务信号和数据流。

**核心颜色 Token**：

| 元素 | 颜色 |
|------|------|
| 主操作/我方 | `#2f6ea5` |
| 成功/已连接 | `#26734d` |
| 警告/待核实 | `#a15c00` |
| 危险/敌方 | `#b23a3a` |
| 页面背景 | `#f4f6f8` |
| 内容表面 | `#ffffff` |
| 主要文字 | `#1f2933` |
| 次要文字 | `#66717e` |
| 边框 | `#d7dee7` |

按钮通过 `uiRole` 使用 `primary`、`secondary`、`ghost`、`danger`；状态展示通过 `tone` 使用 `neutral`、`info`、`success`、`warning`、`danger`。完整规则见 `docs/spec/spec_ui_design_system.md` 和 `docs/spec/spec_ui_navigation.md`，三档窗口截图位于 `docs/ui_baseline/`；阶段三应用外壳使用 `after-shell-`，阶段四资料库使用 `after-library-`，阶段五、六识别工作台使用 `after-workspaces-` 前缀。

### 5.13 知识库维护工作台（RagMaintenancePanel）

主导航第 4 页，本地维护 RAG 语料与源数据。2026-09 布局重排为**左栏维护对象导航 + 右侧数据源工作区 + 底部折叠执行日志**（`MaintenanceSourceNav` / `MaintenanceWorkspace`）：左栏 11 项，上组 5 个**可编辑维护对象**（专属牌 / 卡牌点数 / 装备属性 / 武将分类 / 元规则母本），下组「语料与索引」6 项（5 个**只读语料** + **向量索引**，状态点对齐其语料任务/索引状态，仅状态展示）；点击导航项切换右侧工作区，保存后左栏状态点即时变「待重建」并可就地重建。下表按维护对象列出：

| 维护对象 | 数据源 | 能力 |
|------|--------|------|
| 语料状态 | `src/scripts/maintain_rag.py` + `rag_audit.py` | 10 个语料任务状态表（最新/待重建/缺源 + 块数）、向量索引三态（最新/待同步/未构建）、结构化人工维护待办（「本周待办」条：六个步骤按处理次序排列——数据源维护 → 重建语料 → 有效性判定 → 索引精化 → 元规则母本 → 同步向量索引，默认只留「下一步」一行、展开后逐步逐条带动作，可跳转定位，2026-12-19）、一键重建（QProcess 实时日志 + 执行历史回看） |
| 元规则母本 | `docs/元规则整理-完整版.md` | 文档状态（audit）/ 数据段差异（sync）/ 提案工作台（propose+apply）/ 疑难登记（pending）四个子页签 |
| 专属牌维护 | `data/special_cards.json` | 5 类条目 CRUD，专属牌/战法牌含花色/点数/攻击范围/结算详情字段 |
| 卡牌点数维护 | `data/card_points.json` | 72 花色点数组合 × 数量与 12 条判定规则增删改；「从 xlsx 导入」应急通道 |
| 装备属性维护 | `data/equip_attrs.json` | 26 件装备细分/攻击范围/距离修正表格编辑 + 保存校验 |
| 武将分类维护 | `data/hero_classification.json` | 分类 CRUD / 克制链 / 武将归类 |

联动机制：任一子面板保存 → `data_changed` 信号 → `refresh()` 重算任务状态并标记“待重建” → 用户点击“重建全部语料 / 重建语料+索引”调用 `maintain_rag.py`。脚本执行统一走 `ScriptRunner`（QProcess 公共封装，`output(bytes)` / `finished(int)` 信号 + `is_running()` 防并发）；语料块数读取带 `(mtime, size)` 缓存。**语料与索引新鲜度判定已下沉业务层**（1acaa76，P0-2）：`src/business/rag/corpus_freshness.py`（163 行）为 `task_states()` / `index_state()` / `stale_summary()` / `rag_generation_enabled()` 单一事实源，面板顶部 re-export 保持模块级名字兼容；三个消费方同源共用（面板 + 数据新鲜度芯片菜单 + AI 生成前预检）。**左栏「向量索引」第 11 项**（eab529d）：`index_state()` 以段目录（`chroma/<uuid>/`）文件 mtime 为构建时间（`chroma.sqlite3` 的 mtime 会被查询路径触碰，不可作判定信号）判最新/待同步/未构建；待同步时 ↻ 经 `_on_rebuild_requested()` 分派 `python -m src.rag.indexer` 全量重建（`_run` / `_run_index` 抽出公共 `_run_module()` 承载忙守卫/日志编排/启动失败复位）；状态摘要落后时追加「索引待同步/未构建」警示。**执行日志历史回看**（6db5355）：执行历史内存快照（上限 10 条丢最旧、单次正文 10 万字符截断），语料/索引重建与元规则脚本两路输出各留一条执行记录（元规则侧友好名由快照正文首行解析：文档检查/数据同步/提案生成/提案合入），底部日志头部历史下拉（最新在上、仅用户点选上报）弹 `readonly_viewer_dialog.ReadonlyViewerDialog` 回看完整输出；**只读语料左栏行点击**由 QMessageBox 升级为内容查看器（优先 `.md` 伴文件全文，缺失降级 json 前 50 块摘要，武将攻略语料如实标注「前 150 字预览（构建截断）」），**向量索引行点击**弹索引元信息与段文件清单（修复此前 `READONLY_TASK_BY_KEY` 缺 key 静默无反应）。审计由 `AuditIssue`（kind/message/severity/target_tab/target）结构化驱动，覆盖：未归类武将、**分类表引用未知武将（`orphan_category_key` 反向校验）**、special_cards 引用未知武将、卡牌点数花色/张数=162、装备件数/字段、专属牌结算回填率（死士豁免）、索引字段待精化（排第一位）；`audit_summary()` 可接收同一轮已算好的 `list_pending()` 清单避免重复读语料。每条可点「跳转」定位到对应维护页签（`HeroClassificationPanel.focus_unclassified()` / `SpecialCardsPanel.focus_item()` / 打开索引精化——**三类时效条目自 bd0ee62 起 `target` 挂结构化命中清单，跳转直接定位到具体精化块并可「过期复核 i/N」逐站环形导航（c0ef7a8）**；审计横幅超 3 条时「展开全部（还有 N 条）」按钮展开/收起、展开状态跨刷新保留（eab529d））。数据安全：四个维护仓库继承 `JsonRepository`（原子写 + 加锁 + 写盘失败内存回滚）；装备属性表格一次性分配行并恢复滚动位置；卡牌点数 xlsx 导入改异步执行；`mark_recommendation_index_stale()` 记录调用来源 traceback 日志。

语料层「索引精化」对话框（`IndexRefinementDialog`，两段式尺寸）2026-08 重设计：对卡牌/武将语料中无 curated 且索引字段为空的块补 `timing / trigger_condition / keywords / related` 四个字段；顶部总览条（进度 + 待精化/已精化/全部模式切换）、清单区（搜索与类型筛选同行、4 列表格固定列宽，行状态 ○/◉/✎/✓/○，说明列按范围显示缺失字段/来源·时间，批量行 LLM 建议（全部）/保存全部仅待精化模式可见）、工作区（左原文卡片占满高度 + 右字段状态卡片 empty/llm/saved/manual 着色 + 来源/时间徽标 + 底部条目操作行：LLM 建议（当前）/跳过当前/取消精化/保存当前 PRIMARY）、底部仅「关闭」。2026-09 下沉为业务层三层架构（F2）：纯函数服务 `refinement_service.py`（`scan_blocks` 三分类、`apply_curated`/`clear_curated` 原子读写、`suggest_one` 单块 LLM 建议、`build_generator` 构造器）+ 纯 Python 状态层 `RefinementSession`（三池清单 pending/curated/normal、磁盘/LLM 双基线、行状态；`collect_update` 与磁盘基线比对判改动并与 LLM 基线比对判定 method=llm/manual，`apply_updates` 按语料文件分组批量写回且失败文件不迁移其任何块，`sync_saved` 写回并迁移池，`skip_block`/`clear_curated_block` 跳过与取消精化）+ `SuggestController`(QObject) 线程编排（`SuggestWorker`(QThread) 逐块建议，`LIVE_WORKERS` 全局持有与 `_zombies` 列表防 dialog 销毁后线程析构，`cancel_and_shutdown` 善后，`is_single` property 供宿主区分单块/批量渲染）；`IndexRefinementDialog` 仅负责渲染与交互确认，不持清单本体。入口按钮无待办时仍可用（`索引精化 ✓`）。2026-11-19 三笔增量：**时效复核定位**（bd0ee62）——构造参数 `focus_queries` 携带审计时效命中清单的定位搜索词列表，构造时 `_apply_focus_query()` 自动切「全部」范围（回写按钮高亮防视觉错位）并立即过滤（不等 250ms 防抖），复用渲染链自动选中目标块加载右侧工作区，无匹配时保留搜索词显示空态；**过期复核逐站导航**（c0ef7a8，P1-1 ii）——总览条「过期复核 i/N [下一条 ▸]」导航组环形循环定位（循环中自动重置手动改过的搜索词与范围筛选），无导航目标整组隐藏；**批量 LLM 建议进度小窗**（dc377e6，P1-2）——新增 `suggest_progress_dialog.SuggestProgressDialog`（79 行）非模态小窗（进度条「建议中 %v/%m」+ 状态行「失败 N · 最新完成：X」失败块不冲掉成功记录 + 去掉标题栏关闭按钮只留「取消」），`_suggest_all` 先建小窗后启动（身份比对守卫防同步替身链路下已关闭小窗复活）、`_on_suggest_result` 逐块喂进度（丢弃守卫之前喂数，被丢弃块计数照走）、`_cancel_suggest` 取消后留在对话框恢复按钮（已返回建议保留在清单）、`reject` 先行关闭小窗，关闭善后三路径（任务结束/取消/宿主关闭）收口 `_close_suggest_progress()`；单块建议按钮运行中「建议中…」文字反馈与可用性统一收口 `_update_overview_buttons`。2026-12-23 三笔（cfe06a4）：**建议失败可定位重试**——行状态新增 `failed`（`RefinementSession.note_failed()` / `failed_blocks()`），批量建议没出结果的块清单标红「✕ 建议失败」且不再逐块弹窗；批量行出现「重试失败项（N）」按钮（仅在清单里有失败块时可见），`_suggest_all(blocks)` 参数化后传入失败块只重跑这些；批量结束汇总由模态框改为页内提示条（`show_toast` warning「成功 X 块，失败 N 块（清单中标「建议失败」，可点「重试失败项」）」，全部成功也提示「已为 N 块生成建议」）。

#### 5.13.1 元规则维护页签（RuleDocPanel）

维护对象为规则知识库 T0 母本（只增不删、机器校验），四个子页签与建议流程：① 刷新检查（`audit_rule_doc.py`）→ ② 应用数据段差异（`sync_rule_stats.py --json` 预览、勾选 + 确认值后 `--apply-json`）→ ③ 生成/合入提案（`propose_rule_changes.py --no-llm` / `apply_rule_proposal.py --proposal`）→ ④ 登记疑难（`docs/rule_doc_pending.json`，可转 FAQ 提案）；改动完成后回「语料状态」重建语料+索引。`rule_doc_service.py` 提供 audit 输出解析、差异解析、提案读写（含原子更新）、疑难登记等纯函数；所有脚本经 QProcess 执行，输出统一汇入底部可折叠日志区，顶部状态栏按 ERROR/全自动差异/WARN/候选/校验点/待确认提案/待消化疑难给出下一步建议。

2026-12-23 两笔交互加固（cfe06a4 / cfa4453）：**数据段差异页**——统计行加类型筛选下拉（全部/仅全自动/仅候选/仅校验点，`_apply_kind_filter` 只藏行不改勾选，统计与「应用已确认差异」仍按整表计）与「全选/全不选」（只作用于筛选后可见且可勾选的行）；差异详情弹窗加「打开文档」（`QDesktopServices.openUrl` 用系统默认程序打开母本，校验点核对后手改文档；无 .md 关联时提示给出路径）；「刷新状态」不再弹「刷新后将被丢弃」确认——`apply_diff_result()` 重建前 `_collect_edits()` 按行身份 `_edit_key`（段+行号+类型+old 快照）认回勾选与确认值（确认值仍等于旧建议值的记空串跟新建议走）；确认值校验一次报全并恢复「全部类型」筛选定位到第一条出错行（行号用文档行号与表格列一致）。**提案重复合入防护**——合入器 `apply_proposal()` 跳过带 `merged_at` 的条目、追加前查重（FAQ 按裁定列 `_faq_ruling`、表格行按整行、小节按标题行），内容早已在文档里的条目记「已在文档中」不再报错；全部条目都已在母本里时母本一字不动、不跑校验与语料重建，只补条目与整批「已合入」标记退出 0 输出「无需写入：N 条已在文档中」；`archive_proposal(proposal_path, merged_ids)` 条目原位记 `merged_at`（`atomic_write_json`）并另存 `.merged` 整批副本。提案工作台侧：已合入条目状态列显示「已合入」、汇总条追加「· 已合入 N」且不计入「合入已确认提案（N）」（`_sync_apply_button` 与合入器同口径），确认框说明「已合入的条目不会重复写入」，结果条新增「无需写入」结局、正常合入顺带写明未重复写入的条数（`script_feedback.py` 的 `_NOOP_RE` / `_SKIPPED_RE`）。

---

## 六、QProcess 异步通信机制

### 6.1 进程通信模式

```
┌─────────┐   stdout(UTF-8)   ┌──────────────┐
│ 父进程   │ ←────────────── │ 子进程       │
│ (UI)    │   stderr(UTF-8)   │ (CLI 脚本)   │
│         │ ←────────────── │              │
│         │   finished(int)   │              │
│         │ ←────────────── │              │
└─────────┘                  └──────────────┘
```

### 6.2 通道分离

三个业务服务全部使用 `SeparateChannels` 模式：

```python
self._process.setProcessChannelMode(QProcess.ProcessChannelMode.SeparateChannels)
```

### 6.3 子进程编码修复

所有 CLI 脚本入口的 Windows 编码修复：

```python
if sys.platform == "win32":
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
```

### 6.4 来源感知的错误输出链路

```
子进程 exit_code ≠ 0
     ↓
_on_finished()
     ├── stdout/stderr 已按行写入 subprocess.official.* 或 subprocess.ai.*
     ├── 业务日志仅记录服务名、退出码和归一化原因
     └── error_occurred → UI 显示明确原因

子进程 QProcess::ProcessError
     ↓
_on_error()
     ├── 错误类型映射 → "子进程启动失败" / "子进程崩溃" 等
     └── errorString() → logger.error()
```

失败时不再把完整 stdout/stderr 复制进业务日志；缓冲区只用于识别”思考过程耗尽输出额度”等明确原因。`_dispatch_stdout_line` 同时按 `[i/N] 名字 FAIL` 行收集失败项到 `failed_items`，工作流出错时据此在弹窗”查看详情”列出失败清单。AI 进度信号放行 START、OK、FAIL、SKIP、开始、冷却、`[RAG]` 降级与 `[重试]` 限流退避状态行，其他子进程日志不会显示在进度界面。

### 6.5 临时文件管理

- 指定获取（`fetch_specific` / `fetch_pair` / `fetch_single`）将武将数据写入临时 JSON 文件
- 临时文件路径存在 `self._context["tmp_path"]` 中
- `_on_finished()` 和 `_on_error()` 都会调用 `_cleanup_tmp()` 清理
- 清理失败（`OSError`）只打 warning 不阻断流程

### 6.6 结构化任务结果与分批提交

`generation.py` 的四种编排函数返回 `GenerationResult`。它统一记录 token、完成/跳过数、失败项与提交状态；`ai_batch.py` 据此决定退出码，任一失败项都会返回非零。

每累计 10 条攻略或相性校验成功，生成器即通过临时文件原子替换正式 JSON；任务结束时再提交不足一批的结果。失败项不改写其原有记录，已提交批次不会回滚。父进程仅解析 `[i/N]` 进度行，依据退出码通知 UI 成败，不再解析 `RESULT` 文本协议。

### 6.7 进度对话框 OK/FAIL 分开匹配

`GuideProgressDialog.update_status()` 不再使用 `(?:OK|FAIL)` 匹配：

```python
# 分开匹配，FAIL 不推动进度条
m_ok = re.search(r"\[(\d+)/(\d+)\]\s*(.+?)\s+OK", text)
if m_ok:
    self._status_label.setText(f"已生成 {m_ok.group(3)} 的攻略...")
    self.update_progress(int(m_ok.group(1)), int(m_ok.group(2)))
    return
m_fail = re.search(r"\[(\d+)/(\d+)\]\s*(.+?)\s+FAIL", text)
if m_fail:
    self._status_label.setText(f"生成失败: {m_fail.group(3)}")
    return  # 不更新进度条
# 重试中：API 限流退避，不推动进度条
m_retry = re.search(r"\[重试\]\s*(.+?)，第\s*(\d+)/(\d+)\s*次，(\d+)\s*秒后重试", text)
if m_retry:
    self._status_label.setText(f"⏳ 重试中（{m_retry.group(2)}/{m_retry.group(3)}），{m_retry.group(4)} 秒后重试")
    self._detail_label.setText(f"当前进度 {current} / {total}，原因：{m_retry.group(1)}")
    return
```

---

## 七、JSON 提取与 ETL 细节

### 7.1 提取流程总览

```
AI 回复文本（浏览器 inner_text 或 API response）
  │
  │ Step 1: 预处理
  │ text.strip()
  ▼
  │ Step 2: 尝试所有解析路径
  │ ├── 全文 raw_decode
  │ ├── ```json 代码块提取
  │ ├── --- 分隔线 rfind 最后一段
  │ └── { 到 } 区间截取
  │
  ▼
  │ Step 3: 字符修复
  │ _repair_strings(s)
  │ ├── 仅在字符串值内 (in_string=True)
  │ ├── 字面 \n → \\n
  │ └── 已转义序列 \\ → 原样保留
  │
  ▼
  │ Step 4: JSONDecoder.raw_decode 宽容解析
  │ （容忍尾部多余字符、注释等）
  │
  ▼
  Python dict
```

### 7.2 `_repair_strings` 状态机细节

```
输入: {"description": "Line1\nLine2\nEnd", "key": "val"}
                                                    in_string?
      {                                             False
      "                                             True  ← 进入字符串
      d e s c r i p t i o n                         True
      "                                             False ← 出字符串
      :                                             False
      "                                             True  ← 进入字符串
      L i n e 1                                     True
      \n          → 转为 \\n                        True  ← 修复换行
      L i n e 2                                     True
      \n          → 转为 \\n                        True
      E n d                                         True
      "                                             False ← 出字符串
      ,                                             False
      "                                             True
      k e y                                         True
      ...
输出: {"description": "Line1\\nLine2\\nEnd", "key": "val"}
```

---

## 八、配置加载与 env 解析细节

### 8.1 env.py 函数一览

| 函数 | 说明 |
|------|------|
| `parse_env_file(env_path)` | 解析 .env → `dict[str, str]` |
| `load_env_config(env_path)` | 遍历键元表 `_ENV_KEY_SPECS` 按 `spec.type` 统一解析转换 → `dict`；非法 int/float 告警并丢弃该键（沿用"使用默认值"语义） |
| `_config_with_defaults(config, getter)` | 按域（`runtime` / `mumu`）补默认值；`default_from` 表达级联默认（如 `mumu_hero_selection_threshold` 未配置回退 `mumu_ocr_match_threshold` 实配值） |
| `get_api_config()` | 回退链：`config.env` + 环境变量 + 默认值（仅兼容旧调用方） |
| `resolve_api_config(name=None)` | **生成链路实际入口**：优先取唯一启用档案，否则回退 `config.env` → 环境变量 → 默认值 |
| `has_available_api_profile()` | 是否存在可用档案（`enabled` + URL 非空 + 供应商 Key 语义） |
| `list_api_profiles()` / `get_api_profile(name)` | 读取全部档案 / 单个档案 |
| `save_api_profiles(data, profiles_path)` | 原子写入 `config/api_profiles.json`（启用互斥） |
| `migrate_legacy_api_config()` | 首启迁移：存在旧 `DEEPSEEK_*` 三件套时自动落成 `deepseek-main` 档案 |
| `load_pricing_config()` / `save_pricing_config()` / `get_model_pricing(model)` | `config/model_pricing.json` 读/写/按模型取价（损坏/缺失回退空表，负价格/非数字/布尔误判拒绝） |
| `get_runtime_params()` | 获取运行时参数（含 `log_to_file: bool`），一行委托 `_config_with_defaults(config, "runtime")` |
| `get_emulator_config()` | 获取模拟器（MuMu）ADB/OCR 配置，一行委托 `_config_with_defaults(config, "mumu")` |
| `save_env_file(env_path, data)` | 原子写入 .env 文件 |

路径常量集中收敛在 `env.py`：`IS_FROZEN`、`PROJECT_ROOT`（可写根）、`BUNDLE_ROOT`（打包只读根 `_internal`）、`DEFAULT_ENV_FILE`、`DEFAULT_PRICING_FILE`（`PROJECT_ROOT/config/model_pricing.json`，6b21d75 换根）、`DEFAULT_PROFILES_FILE`、`IMAGES_DIR` / `IMAGES_OUTPUT_DIR`、`SCREENSHOTS_DIR`。打包态下资源只读、数据可写，两者分离（读取侧统一运行时根，见"当前代码基线"节的读写根治理）。

### 8.2 键元表（`_ENV_KEY_SPECS`，1bfd65b 单源化）

配置键的唯一事实源是一张 NamedTuple 注册表，替代了旧的 `key_mapping` 字典 + 三张类型清单 + 两处 getter 默认值共四处手工同步（历史上截图模式键两次漏登记成"死开关"）：

```python
class _EnvKeySpec(NamedTuple):
    cfg_key: str        # 内部小写键名
    type: object        # int/bool/float/str，驱动解析期类型转换
    default: object     # getter 缺省值（透传键为 None）
    getter: str = ""    # 归属域："runtime" / "mumu" / 空（透传键）
    default_from: str = ""  # 缺省回退到另一键的实配值（级联默认）

_ENV_KEY_SPECS: dict[str, _EnvKeySpec]  # 环境变量名 → 键元，共 39 键
```

三个消费方：`load_env_config()` 按 `spec.type` 统一转换；`get_runtime_params()` / `get_emulator_config()` 经 `_config_with_defaults()` 按域补默认值。测试侧 `tests/test_env_config.py` 维护 `_SENTINELS` 全量键哨兵表（独立手抄期望值，防漏登记复发）。

39 键分域（cfg_key 摘录）：**runtime 域 6 键**（`api_key` / `api_url` / `model` 透传外的 `requests_per_minute` / `http_timeout` / `max_retries` / `max_output_tokens`——默认值单源 `DEFAULT_MAX_OUTPUT_TOKENS = 32_768`，`api_generator.MAX_OUTPUT_TOKENS` 引用同对象，另含 `log_level` / `log_to_file`）；**mumu 域 21 键**（多品牌连接键 2026-10 新增 6 个：`emulator_type`（品牌/连接方式，取值域 `src.capture.emulator_discovery.EMULATOR_TYPES` 五品牌 + `pc_client`）/ `emulator_brand`（切 PC 客户端期间记住上次模拟器品牌）/ `pc_window_title`（PC 直连目标窗口标题，默认"名将杀"）/ `emulator_adb_path` / `emulator_adb_port` / `emulator_screenshot_mode`（三键 `default_from` 回退旧 `mumu_*` 实配值，老 config.env 不改字平滑升级；持久化始终写新键）+ 既有 15 键 `mumu_adb_path` / `mumu_adb_port` / `mumu_ocr_enabled` / `mumu_ocr_poll_mode` / `mumu_ocr_poll_idle_pause` / `mumu_ocr_auto_switch_tab` / `mumu_ocr_poll_interval` / `mumu_ocr_match_threshold` / `mumu_ocr_cpu_threads` / `mumu_ocr_recheck_enabled` / `mumu_screenshot_mode`（`auto`/`raw`/`png`）/ `mumu_ocr_primary_engine`（`v6`/`v4`，B1 新增；`MUMU_OCR_USE_GPU` 已随 paddle 退役转为死键）/ `mumu_hero_selection_threshold`（default_from 级联 `mumu_ocr_match_threshold`）/ `mumu_hero_selection_cooldown` / `mumu_match_guide_threshold`）；**透传键 12 个**（不进 getter 域与 UI 配置对话框）：`api_key` / `api_url` / `model` / `mjs_data_repo`（私有数据仓位置）/ `recommendation_p_floor` / `ban_weight` / `sigmoid_k` / `low_win_rate_gap` / `data_freshness_timeline_stale_days`（ae92c1d 新增，int、默认 None→14，新鲜度时间轴阈值）/ `data_freshness_stale_green_days` / `data_freshness_stale_red_days`（1dc08d5 新增，int、默认 None→7/14，新鲜度档位绿红分界；官方榜单约每半月更新，7/14 写死会让榜单长期停在黄/红并盖掉武将信号，TD-A6-001）/ `data_freshness_disabled_items`（2026-11-21 新增，str、denylist 逗号分隔禁用监测项，缺失/空=全选，由 `business/freshness.py::load_disabled_items()` 消费，corpus 仅静音 UI 语料欠账提示）。转型失败使用默认值并打 warning。

### 8.3 优先级链

```python
api_key = config.get("api_key") or os.getenv("DEEPSEEK_API_KEY") or os.getenv("OPENAI_API_KEY")
```

config.env → 环境变量 → `""`（后续由 `_check_api_key` 拦截）

### 8.4 config.env 配置示例

```env
DEEPSEEK_API_KEY=sk-xxx
DEEPSEEK_API_URL=https://api.deepseek.com/v1/chat/completions
DEEPSEEK_MODEL=deepseek-v4-flash
REQUESTS_PER_MINUTE=30
HTTP_TIMEOUT=300
MAX_RETRIES=3
LOG_LEVEL=INFO
LOG_TO_FILE=true
EMULATOR_TYPE=mumu
EMULATOR_ADB_PATH=D:\模拟器\MuMu Player 12\nx_main\adb.exe
EMULATOR_ADB_PORT=16448
PC_WINDOW_TITLE=名将杀
MUMU_OCR_ENABLED=true
MUMU_OCR_POLL_MODE=false
MUMU_OCR_POLL_IDLE_PAUSE=true
MUMU_OCR_POLL_INTERVAL=2
MUMU_OCR_MATCH_THRESHOLD=0.8
MUMU_OCR_CPU_THREADS=6
MUMU_OCR_RECHECK_ENABLED=true
EMULATOR_SCREENSHOT_MODE=auto
RAG_ENABLED=true
RAG_TOP_K=12
RAG_PROMPT_CHARS=6000
RAG_BROWSER_PROMPT_CHARS=3000
RAG_SYNERGY_PROMPT_CHARS=6000
DATA_FRESHNESS_TIMELINE_STALE_DAYS=14
```

### 8.5 原子保存

```python
tmp_path = env_path.with_suffix(".env.tmp")
tmp_path.write_text("...", encoding="utf-8")
tmp_path.replace(env_path)
```

---

## 九、浏览器自动化细节

### 9.1 PlaywrightGenerator 与 DeepSeekBrowserSession

#### 9.1.1 生命周期

```
PlaywrightGenerator.__init__ → DeepSeekBrowserSession
  ├── generate_guide()/generate_synergy() → 提示词、JSON 提取和模型校验
  └── _send_and_wait() → DeepSeekBrowserSession.send_and_wait()
                            │
                            └──（惰性）_ensure_browser → close
                                 ├── sync_playwright.start()
                                 ├── chromium.launch_persistent_context(...)
                                 ├── page.goto("https://chat.deepseek.com/")
                                 └── _wait_for_login() → 等待 textarea 出现
```

#### 9.1.2 会话复用

`_guide_system_sent` 和 `_synergy_system_sent` 控制首次发送完整 `system_prompt + 数据`，后续只发送 `数据`（带武将 ID），让 AI 在同一会话中按已设定的规则持续生成。

**随机休息**：每次成功生成后，下一次请求发送前随机休息 60-180 秒，避免触发风控；最后一项完成后不额外等待。

#### 9.1.3 流式回复等待（`_send_and_wait`）

**Phase 1 — 检测回复开始**：
- 记录发送前 `assistant_selector` 匹配的元素数量
- 每 500ms 轮询，直到数量增加
- 超时（默认 180s）则触发 `_page_diagnostics()`

**Phase 2 — 等待内容稳定**：
- 每 2 秒取最后一条 assistant 消息的 `inner_text()` 长度
- 长度连续 3 轮（约 6 秒）不变 → 生成完毕 + 额外等待 1 秒

#### 9.1.4 默认配置

```python
DEFAULT_BROWSER_CONFIG = {
    "channel": "msedge",
    "user_data_dir": "...Edge/User Data",  # 自动推导
    "headless": False,
    "slow_mo": 50,
    "args": ["--disable-blink-features=AutomationControlled"],
}

DEFAULT_CHAT_CONFIG = {
    "url": "https://chat.deepseek.com/",
    "input_selector": "textarea[placeholder*='DeepSeek']",
    "assistant_selector": "div.ds-assistant-message-main-content",
    "content_class": "",
    "login_timeout": 120000,
    "response_timeout": 180000,
}
```

---

## 十、日志系统细节

### 10.1 日志配置中心 `src/config/logging_config.py`

统一管理全项目日志格式、输出目标和日志轮转策略。

### 10.2 日志文件结构

```
logs/
├── app.log                  # 桌面应用运行时日志（UI + 数据加载）
├── scraper/
│   ├── official.log         # 官网采集及父进程接管的采集输出
│   └── ai_generation.log    # AI 生成及父进程接管的生成输出
├── business/
│   ├── fetching.log         # QProcess 编排
│   ├── emulator.log         # 截图、ADB 与 MuMu 协调
│   ├── recognition.log      # OCR 调度与官方榜单导入
│   └── business.log         # 分析、维护及其他业务日志
├── data/
│   └── data.log
├── ocr/
│   └── ocr.log
├── capture/
│   └── capture.log
├── rag/
│   ├── rag.log              # src.rag 检索基础设施
│   └── <script>.log         # 各 CLI 脚本日志（get_script_logger，DEBUG+ 落盘、WARNING+ 镜像 stderr）
└── subprocess/
    └── unclassified.log     # 未声明工作流的子进程输出

debug.log（与 logs/ 平级）  # 跨模块全量留底（DEBUG、无前缀过滤、单独较大轮转上限）
```

### 10.3 模块过滤表

| logger name 前缀 | 目标文件 |
|-----------------|----------|
| `src.scraper` / `subprocess.official` | `scraper/official.log` |
| `src.scraper.ai` / `subprocess.ai` | `scraper/ai_generation.log` |
| `src.business.fetching` | `business/fetching.log` |
| `src.business.emulator` | `business/emulator.log` |
| `src.business.recognition` | `business/recognition.log` |
| `src.business.analysis` / `src.business.maintenance` | `business/business.log` |
| `src.data` | `data/data.log` |
| `src.capture` | `capture/capture.log` |
| `src.ocr` | `ocr/ocr.log` |
| `src.rag` | `rag/rag.log` |
| 其他 `subprocess.*` | `subprocess/unclassified.log` |
| 其他（含 `src.ui.*`、`src.config`、`src.business` 根） | `app.log` |

QProcess 子进程统一设置 `MJS_QPROCESS_CHILD=1` 后不直接打开文件 Handler（含 AI 子进程）。武将采集由父进程以 `subprocess.official.*` 接管，攻略和相性生成以 `subprocess.ai.*` 接管；两者分别进入官网和 AI 日志。**AI 日志保留失败原因**：`scraper/ai_generation.log` 承载 `src.scraper.ai` / `subprocess.ai` 流并设 `keep_debug=True`（handler 级别固定 DEBUG、不跟随用户级别），因此 root level≥WARNING 时 `api_generator` 的 429/length/JSON 失败原因仍被保留；另有 `debug.log` 跨模块全量留底（DEBUG、无前缀过滤、单独较大轮转上限）。每条记录只进入一个目标文件，历史的 `scraper.log`、`ai_batch.log`、`stdout.log` 和 `stderr.log` 不自动删除或迁移。

### 10.4 级别分配（反转策略）

`setup_logging()` 采用**根级别下限 + 项目前缀强制 DEBUG**的双段分配：

1. `root.setLevel(max(level, WARNING))` —— 第三方库（chromadb / transformers 等）是 root 的直接子且为 `NOTSET`，有效级别继承 root，其 INFO/DEBUG 在 logger 层即被拦截、不创建 `LogRecord`，等效零库名清单的高效压制；
2. `logging.getLogger("src").setLevel(DEBUG)` 与 `logging.getLogger("subprocess").setLevel(DEBUG)` —— 项目自身与子进程流恒定 DEBUG 全量创建，保证 `debug.log` 留底完整；
3. 文件 Handler 级别：`keep_debug=True` 的三处（`app.log` / `scraper/official.log` / `scraper/ai_generation.log`）固定 DEBUG，其余跟随用户级别。

### 10.5 脚本日志（CLI）

语料构建与维护脚本经 `src/scripts/rag_script_io.py` 统一取 logger：

- `get_script_logger(script_name)` —— 惰性装载，import 时不 `mkdir`、不开 `FileHandler`（避免 Windows 句柄锁住测试进程）；首次写日志时才经 `_ensure_script_logger_handlers` 幂等挂上 `logs/rag/<script>.log`（DEBUG+）与 stderr 镜像（WARNING+）；
- `install_crash_logger(script_name)` —— 替换 `sys.excepthook`，未捕获异常先 `logger.exception` 落盘，再向 stderr 打印 `❌ 执行失败，详见 logs/rag/<script>.log`，返回 `_restore()` 供收尾恢复。

### 10.6 日志轮转

- 单个日志文件最大 10MB
- 保留 5 个备份（`app.log.1` ~ `app.log.5`）
- `debug.log` 使用单独较大的轮转上限
- 超过上限自动轮转

### 10.7 异常处理规范

所有 except 块遵循以下规范：
- 使用 `logger.error("描述: %s", e)` 记录错误
- 使用 `logger.debug(traceback.format_exc())` 在 DEBUG 级别输出堆栈
- 不允许 `except: pass` 或空 except 块

AI 链路只记录任务、长度、字段名、用量（`_log_usage` 拆分 reasoning/content）、耗时和错误摘要；不得记录 Prompt、回复正文、解析后正文、页面正文、认证信息或 `reasoning_content`。进度界面只接收明确的生成进度、冷却状态与 `[重试]` 限流退避状态行。

---

## 十一、屏幕采集模块细节

### 11.1 模块文件结构

```
src/capture/
 ├── __init__.py              # 空 init
 ├── adb_screen.py           # AdbCapture — ADB 连接与截图（品牌无关）
 ├── pc_client.py            # PcClientCapture — 官方 PC 客户端窗口直连采集（2026-10-25 新增，577 行）
 │                           #   WGC 主路径 + GDI BitBlt 兜底 + 黑帧双指标检测；全程只读不发送输入
 ├── image_validation.py     # 不可信图片输入校验（格式/体积/像素）
 ├── emulator_discovery/                # 多品牌设备探测包（MuMu/雷电/夜神/逍遥/蓝叠）
 │   ├── __init__.py         # 统一入口：注册表分发 + PATH 优先的 adb 探测 + CONNECTION_TYPE_PC
 │   ├── models.py           # EmulatorDeviceInfo 值对象
 │   ├── mumu.py             # MuMu 12（MuMuManager console）
 │   ├── ldplayer.py         # 雷电 9（ldconsole list2，端口 5555+2n）
 │   ├── nox.py              # 夜神（NoxConsole list，端口 62001+24n）
 │   ├── memu.py             # 逍遥（.memu 配置直读，端口 21503+10n；console 为 GUI 无 stdout 死路径已移除）
 │   ├── bluestacks.py       # 蓝叠 5（注册表 BstAdbPort → bluestacks.conf，动态端口）
 │   ├── port_scan.py        # console 失败时的端口段兜底扫描（8 并发）
 │   └── console_utils.py    # console 工具调用与 GBK/UTF-8 解码 + 进程反查安装目录
 └── image_utils.py          # 图像工具函数（~70 行）
```

### 11.2 模拟器设备探测（emulator_discovery/ 包，多品牌）

函数式注册表设计（`EMULATOR_DISCOVERY_MODULES`），单选单连接、纯只读探测。自 2026-10
起支持五家品牌：MuMu 12 / 雷电 LDPlayer 9 / 夜神 Nox / 逍遥 MEmu / 蓝叠
BlueStacks 5；统一入口按 `emulator_type` 分发，品牌子模块实现
`discover_devices(retries)` 与 `find_adb()` 两个函数。

#### 统一入口（emulator_discovery/__init__.py）

| 函数 | 返回 | 说明 |
|------|------|------|
| `resolve_adb_path(emulator_type)` | `str` | 查找 adb.exe（PATH 优先 → 所选品牌安装目录） |
| `discover_all_devices(emulator_type)` | `list[EmulatorDeviceInfo]` | 列出所选品牌全部实例 |
| `discover_devices_with_status(emulator_type, retries=1)` | `(list[EmulatorDeviceInfo], str)` | 列出实例并区分空结果与探测失败 |
| `discover_running_devices(emulator_type)` | `list[EmulatorDeviceInfo]` | 过滤出运行中且端口有效的实例 |
| `test_adb_path(path)` | `(bool, str)` | 验证 ADB 可执行文件是否有效 |
| `normalize_emulator_type(value)` | `str` | 未知品牌值回退 mumu |

#### 数据类（emulator_discovery/models.py）

```python
@dataclass
class EmulatorDeviceInfo:
    index: str          # 品牌工具中的实例索引
    name: str           # 实例名称
    adb_port: int       # ADB 端口
    is_running: bool    # 是否正在运行
```

#### 品牌探测策略

| 品牌 | console 主路径 | 端口规则 | 兜底 |
|------|----------------|----------|------|
| MuMu 12 | `MuMuManager.exe info --vmindex all`（JSON） | 动态上报 | 16384+32n 端口段扫描 |
| 雷电 9 | `ldconsole list2`（七列不含端口） | 5555+2n（推导） | 5555+2n 端口段扫描 |
| 夜神 | `NoxConsole list`（七列：index,name,标题,句柄×2,PID,VM PID） | netstat LISTENING 按 VM PID 精确关联（自定义端口也命中），无法关联时 62001+24n 推导 | 62001+24n 端口段扫描 |
| 逍遥 | **`.memu` 配置直读**（`MEmuHyperv VMs\<实例>\<实例>.memu` 的 ADB 转发 hostport；MEmuConsole 为 GUI 无 stdout，console 调用属永远超时的死路径已移除） | 配置文件真实端口 | 21503+10n 端口段扫描 |
| 蓝叠 5 | 注册表 `BlueStacks_nxt(_cn/_x)\Guests\*\BstAdbPort`（国际版契约） | 动态 | `bluestacks.conf` 解析（国内版 5.22 注册表无 Guests 子键；`status.adb_port` 优先；ADB 未开启时给明确指引，读不到端口不再误导性提示"请先开启"） |

端口兜底扫描只做 127.0.0.1 试连并按所选品牌标注，不凭端口猜品牌（蓝叠与
雷电默认端口同为 5555）；console 输出解码统一 UTF-8 → GBK（console_utils）。
除"console 不可用/失败"外，console 执行成功但枚举为零时也会做补充扫描
（逍遥真机实测：部分版本 list 返回成功但输出为空，端口带内实例仍可发现）。
各品牌安装路径定位统一三级：环境变量（`*_HOME`）→ **运行进程反查**
（`find_process_dir()`，tasklist 门控 + PowerShell 合并查询两级实现，自定义/便携
安装无注册表时的兜底）→ 注册表 → 常见安装路径。探测性能（真机计时）：
逍遥 10.5s → 0.08s、雷电/夜神 3.8s → 0.6s（进程反查重构 + 端口扫描 8 并发 +
探测执行器同键任务去重），五品牌全部 <1s。

#### adb 来源优先级（`resolve_adb_path`）

1. **系统 PATH** — `shutil.which("adb")`（对五家品牌一致，沿用旧版决策）
2. **所选品牌安装目录** — 各品牌注册表/环境变量/常见路径下的自带 adb

### 11.3 ADB 连接与截图（adb_screen.py）

```python
class AdbCapture:
    def __init__(self, adb_path: str, adb_port: int = 0,
                 screenshot_mode: str = "auto", emulator_type: str = "mumu")
```

`adb_port=0` 表示连接时自动探测唯一运行实例；`emulator_type` 仅用于该自动
探测路径（多品牌连接 2026-10，品牌无关的连接与截图）。

**连接管理**：

| 方法 | 返回 | 说明 |
|------|------|------|
| `connect(*, validate_capture=False)` | `(bool, str)` | ADB connect + 设备检测；`validate_capture=True` 时连通后截一帧解码成功才算成功，失败回滚断开（用户触发的连接/测试路径启用；自动重连保持 False 免额外开销）。雷电等 5555+2n 端口在 adb 主动扫描区可能注册为 `emulator-<端口-1>` 序列号，直查失败时双查归并 |
| `disconnect()` | `(bool, str)` | 断开 |
| `reconnect()` | `(bool, str)` | 强制重连 |
| `check_device()` | `(bool, str)` | 设备在线检查 |
| `screencap_full()` | `(bool, Image|str)` | ADB exec-out screencap 全屏截图 |
| `screencap_raw()` | `(bool, bytes|str)` | 直接返回 PNG bytes 跳过 PIL 解码（2026-09 新增）；配置参数 `EMULATOR_SCREENSHOT_MODE`（`auto`/`raw`/`png`）控制模式（旧 `MUMU_SCREENSHOT_MODE` 回退读取），`auto` 为默认（raw 优先，失败自动回退 PNG） |

**属性**：
- `device_serial`：可读写，切换目标设备（如 `127.0.0.1:16448`）
- `connected`：只读，连接状态

**安全设计**：
- 命令注入防护：`_run_adb(*args)` 使用列表参数
- 设备序列号格式校验：`_check_device_serial_safe()` 校验 IP:端口 格式
- 超时保护：所有 `subprocess.run` 设置 `timeout`

**架构防火墙声明（2026-09 新增）**：`adb_screen.py` 和 `emulator_operation_service.py` 的模块文档字符串明确声明不包含 ADB 输入能力（不实现 `adb shell input`、`input tap` 等命令），不通过 ADB 向设备发送触摸、按键或剪贴板操作。本工具仅提供屏幕截图与 OCR 识别能力，严禁用于自动操作、反作弊绕过等违规用途（参见 LICENSE 附加使用条款）。

### 11.3b 官方 PC 客户端窗口直连（pc_client.py，2026-10-25 新增）

不经 ADB 的第二条图像源：枚举并只读官方 PC 客户端窗口画面（Unity 客户端，真机取证定稿 `0.9.3002.144`），接口对齐 `AdbCapture`（`connected` / `device_serial` / `connect` / `disconnect` / `screencap_full`），由 `CaptureConnectionManager` 按 `emulator_type=pc_client` 构建，下游 OCR 管线无感复用。选型依据与真机取证见 `docs/design/pc_official_client_capture_design.md`。

**窗口识别（双条件）**：进程名 `mjs.exe` + 窗口类 `UnityWndClass` 经 `EnumWindows` 枚举（`discover_pc_windows()`）；标题仅作展示与配置键（`PC_WINDOW_TITLE`，默认"名将杀"），不作为匹配键。三态语义：空列表 = 未启动、单窗自动选定、多窗要求 UI 显式选择（不支持多开）。进程级 `SetProcessDpiAwarenessContext(PER_MONITOR_AWARE_V2)` 幂等声明为硬前置——未声明进程的窗口坐标在 >100% DPI 屏上被系统虚拟化谎报（真机取证 125% 副屏谎报 2048×1088，真实 2560×1361），坐标裁剪会全部失准。

**采集主路径 WGC**（Windows.Graphics.Capture，经 `windows-capture==2.0.1`，要求 Win10 1903+）：`_WgcSession` 后台线程按**窗口句柄定向**连接，帧回调持续刷新最新 BGRA 帧。必须句柄而非标题连接——库的 `window_name` 是标题**子串匹配**，工具自身主窗口"名将杀 Agent"包含"名将杀"且连接时必在 Z 序顶端，实测会 attach 到工具自身窗口截出工具 UI（真机事故）；句柄定向是唯一根治。WGC 为合成器级取图，窗口被遮挡仍可采集；启动失败（依赖缺失/系统不支持/首帧 5 秒超时）静默降级 BitBlt。

**WGC 帧后处理**：整窗 BGRA 帧（含标题栏）→ 红蓝通道反转（BGRA→RGB，否则暖色调整体偏蓝紫）→ 客户区裁剪（偏移每帧实算：DWM 可见边框查询成功时帧原点即边框左上；失败时按窗口阴影左右对称自校准扣除左阴影）→ **帧尺寸对账防线**（帧与 DWM 边框偏差超 32px 即丢帧走兜底，拦截任何未知错误 attach 把别的窗口画面当成功返回）。

**兜底 BitBlt**：屏幕 DC 按客户区物理坐标直取（`SRCCOPY|CAPTUREBLT`），窗口须可见，被遮挡部分截不到。PrintWindow 经真机取证对该客户端稳定失败（调用返回 0）不采用；Pillow ImageGrab 在混合 DPI 多屏下坐标错位不采用（必须自写 GDI）。

**黑帧双指标检测（`is_black_frame`）**：独占全屏黑帧判定需灰度均值 < 8.0 **且**近黑像素占比（<16）> 98% 同时命中——取证正常画面均值 90~111、近黑占比 ≤7%，双条件避免暗色调界面误杀；命中后返回人话引导（切窗口化：游戏内设置或 Alt+Enter，工具不代为切换）。

**连接语义**：`connect(validate_capture=True)`（用户触发路径）解析目标 → 校验非最小化 → 启动 WGC → 截一帧过黑帧检测才算成功，失败回滚断开；自动重连等高频路径 `validate_capture=False` 免付一帧。客户端失焦停渲时 WGC 返回最后一帧，属画面停更而非采集缺陷，不做新鲜度特判。

**合规边界**：模块 docstring 架构防火墙声明——全程只读窗口画面，不实现任何输入发送、自动点击、进程注入、hook、反作弊绕过（法律红线）。

### 11.4 图像工具（image_utils.py）

| 函数 | 说明 |
|------|------|
| `save_image(image, path)` | 保存为 PNG，返回 `(bool, str)` |

（`pil_to_qpixmap` 展示转换已迁至 `ui/shared/image_utils.py`，供 UI 层使用。）

### 11.5 截图业务服务（capture_service.py）

见[第三章第 3.5 节](#35-captureservice截图业务门面)。**审计 G8（2026-10）**后同包新增三个协作模块：`official_import_gateway.py`（官方导入网关，3 信号）、`image_save_scheduler.py`（PNG 保存调度，1 公开信号）、`ocr_task_coordinator.py`（worker 生命周期/预热状态机/任务组装，2 信号）——均由 CaptureService 组合并以同名门面信号对外，详见 3.5 节职责表与 `module_business.md` §3.2。

### 11.6 OCR 控制服务（ocr_service.py）

见[第三章第 3.6 节](#36-ocrserviceocr-控制服务)。

---

## 十二、OCR 识别模块细节

### 12.1 模块文件结构

```
src/ocr/
 ├── __init__.py              # 包 init
 ├── template_manager.py      # TemplateManager — OpenCV 模板匹配（750 行，分层加速 + 粗扫单档探测判否）
 ├── image_preprocessor.py    # ImagePreprocessor — 纯图像预处理（含 gamma 差异视图回退证据）
 ├── official_board_parser.py # 官方榜单新旧版式、数据行锚点、单元格与数字模板算法
 ├── card_grid_detector.py    # 2v2 巅峰赛牌面内容驱动卡位检测 + 派生名条 ROI（HSV 掩码 + 连通域过滤）
 ├── roi_config.py            # Roi / RoiLayoutEditor — 巅峰赛与多布局 ROI 配置
 ├── character_feature_repository.py # CharacterFeatureRepository — 特征缓存
 ├── character_similarity.py  # CharacterSimilarityService — 名称纠错（含拼图画布按检测器工作尺度分块）
 ├── recognizer.py            # GeneralRecognizer — ROI、OCR 引擎与组件编排（含未决槽位复核、unknown_new_hero、4字拆框修复）
 ├── engine_loader.py          # OCR 引擎装载层（RapidOCR/ONNX：v6 主 + v4 复核双套件、%TEMP% 同步、指纹哨兵）
 └── template_registry.py    # 模板管理器单例
```

### 12.2 模板管理器（template_manager.py）

负责武将选择页面的模板截图的保存、加载、OpenCV 模板匹配。

```python
class TemplateManager:
    def __init__(self, template_path=None)  # 默认 templates/wujiang_select.png
    # 属性
    template_path → Path
    is_loaded → bool
    reference_size → (width, height)  # 制作模板时的截图尺寸

    # 加载
    reload()                                # 从磁盘重新加载
    set_template(image, roi)                # 从全图截取 ROI 保存为模板
    match(image, threshold=0.8) → (bool, float)  # 多尺度模板匹配
    delete_template()                       # 删除模板文件
```

**模板匹配流程**：
```
match(image, threshold=0.8)
  ├── 模板未加载 → (False, 0.0)
  ├── 输入转灰度（PIL → BGR → Gray）
  ├── 根据参考截图尺寸计算基础缩放比例
  ├── 尝试基础比例 × 0.85、0.925、1.0、1.075、1.15
  ├── 每个比例执行 cv2.matchTemplate(gray, resized_template, TM_CCOEFF_NORMED)
  ├── 选择最高置信度
  └── max_val ≥ threshold → (True, confidence)
```

模板保存时会额外写入 `templates/wujiang_select.json`，记录制作模板时的截图宽高。
旧模板没有元数据时兼容使用 2560×1440；外部替换模板会清理旧元数据，避免沿用上一份模板的参考尺寸。

**匹配算法**：`cv2.TM_CCOEFF_NORMED`（归一化相关系数匹配），输出 0~1 的置信度。

**模板匹配分层加速（2026-09 新增）**：先以低分辨率粗筛缩小搜索范围，再在粗筛区域内进行高分辨率精匹配。粗筛阶段将模板和输入图像同时缩小至 1/4 尺寸执行 `TM_CCOEFF_NORMED`，找到大致位置后扩展搜索窗口，仅在窗口内执行全分辨率匹配。避免了全图全尺度的冗余计算，对 2560×1440 截图匹配速度提升显著。

**粗扫单档探测判否（9dea904 提速）**：全图多尺度兜底的粗扫入口再前移一步——先只对基准缩放一档（`base_scale × _COARSE_SCAN_RATIO`）做单次粗扫探测，探测分低于判否线（`threshold - _COARSE_SCAN_MARGIN`）即整段判否返回（策略 `coarse_reject_probe`，未发生任何多档扫描）；仅当探测分逼近判否线（布局偏移等边界页）才展开完整多档粗扫兜底，行为与旧版一致。依据：轮询常态为完全非目标页，全部档位粗扫最大得分远低于判否线（实测 P50 0.525 / max 0.640 < 0.65）。

**模板制作流程**：
```
用户框选 ROI (x, y, w, h)
  ├── 验证 ROI 尺寸（w≥10 且 h≥10）
  ├── 验证 ROI 不超出画面边界
  ├── cv2.imwrite(template_path, roi_crop) → templates/wujiang_select.png
  └── 写入参考截图宽高 → templates/wujiang_select.json
```

### 12.3 武将名称识别组件

`GeneralRecognizer` 使用 RapidOCR 主引擎（v6）对配置布局中的名称区域进行 OCR 识别；对局攻略还读取同一布局中的阵营区域。它负责 ROI 裁剪、引擎调用、多路证据汇总、候选状态和页面唯一性消歧。图像增强由 `ImagePreprocessor` 承担，单字字形安全门槛由 `CharacterSimilarityService` 承担，汉字特征缓存由 `CharacterFeatureRepository` 承担。

#### 多路证据识别策略

```
第一段：PaddleOCR 全量字典（ch）识别
  ROI 裁剪 → 放大 3× → CLAHE → 锐化 → 灰度
  → PaddleOCR → 文字 + 置信度

第二段：仅对缺失、多候选、冲突或低于 0.8 的槽位复识别
  当前增强图逐槽 OCR + 仅放大原图逐槽 OCR

第三段：候选确认
  精确命中 → exact
  严格前缀（缺字）只保留前缀候选；唯一前缀至少识别出 2 字才确认
  等长且仅错一字：唯一候选字形分 ≥ 0.55 → unique_similarity
  等长多候选：置信度 ≥ 0.7、最高字形分 ≥ 0.35、领先 ≥ 0.15，
  且 enhanced/plain 两个独立证据族支持同一结果 → multi_similarity
  同时命中长名严格前缀与等长候选 → 合并候选，length_mode=uncertain
  其他增删字、字形不足或证据不足 → 保持未确认

第四段：多路候选闭包
  所有非空候选集合取交集
  交集为空 → conflict；精确或纠正结果也不得跨候选白名单覆盖

第五段：页面约束
  仅对原候选数大于 1 且 length_mode 为 missing/complete 的未确认槽位消歧
  不提升 uncertain，也不把未过安全门槛的单候选自动提升
  重复名称按 exact > unique_prefix > unique_similarity/multi_similarity > slot_unique 回退弱证据
  同等级重复全部标记 conflict
```

结果格式为 `{index, raw_name, name, candidates, resolution, length_mode, confidence, evidence}`；只有 `name` 非空才表示名称已经确认。`length_mode` 为 `complete/missing/uncertain/unknown`。缺字结果不参与字形评分，多个“夏侯”候选不会按字典顺序决胜，`卫` 与白名单外的 `周瑜` 证据会形成 `conflict`，`正瑜` 也不会仅凭编辑距离或页面唯一性自动绑定为周瑜。名称 ROI 的卡框和底部定位字会干扰像素字符分割，因此当前不以视觉字符数作为硬门禁。势力关联仅作为后续可选证据记录：只能过滤已有候选，不能扩展候选，本次未实现。

#### 候选内单字字形评分算法（2026-06-30 新增，2026-08-01 收紧）

常规截图仅在 OCR 原文与候选等长、且恰有一个字符不同时计算该错字的加权相似度。缺字前缀和其他增删字结果只建立候选白名单，不参与评分。

**公式**：

```
if len(text) == len(candidate) and mismatch_count == 1:
    score = four_corner * 0.4 + cangjie * 0.4 + radical * 0.2
else:
    score = None
```

其中 `four_corner` 为四个有效主码的同位置匹配率；`cangjie` 为 `1 - Levenshtein / 较长仓颉码长度`；`radical` 仅在部首相同且双方笔画有效时取 `较少笔画数 / 较多笔画数`，否则为 0。

唯一候选要求 `score >= 0.55`。多候选要求参与证据的 OCR 置信度 `>= 0.7`、第一名 `score >= 0.35`、第一名领先第二名 `>= 0.15`，且 `enhanced` 与 `plain` 两个独立证据族都选出同一第一名。`batch_enhanced` 与 `single_enhanced` 属于同一证据族，不能重复计票。这样字形评分只在候选闭包内负责排序，不会将“正瑜”跨白名单改成“周瑜”。

某一维度的特征任一侧缺失时，该维度记 0 分；四角码不足四位不补零，同部首但任一侧笔画无效时部首维度也记 0 分。

#### 汉字特征数据来源

| 维度 | 来源 | 存储位置 | 加载方式 |
|------|------|---------|----------|
| 四角号码 | unihan-etl（UNIHAN `kFourCornerCode`） | `src/data/char_info_cache.json` | 首次 OCR/纠错时按需加载 |
| 仓颉码 | unihan-etl（UNIHAN `kCangjie`） | 同上 | 首次 OCR/纠错时按需加载 |
| 部首 | cnradical；与总笔画数组合评分 | 同上 | JSON 缓存 / 运行时补齐 |
| 拼音 | pypinyin | 同上 | JSON 缓存 / 纠错时按需加载 |
| 笔画数 | UNIHAN `kTotalStrokes`（从 `Unihan_IRGSources.txt` 懒加载） | `CharacterFeatureRepository` | 通过 `unihan_etl.Options().work_dir` 解析文本文件 |

数据文件 `src/data/char_info_cache.json` 包含 424 个高频汉字（武将名 + 已知 OCR 误识字）。
`CharacterFeatureRepository` 可注入缓存路径；缓存缺失的汉字在运行时由原始库动态补齐并写入进程内存，显式 `save()` 时以 UTF-8/LF 原子写入。UNIHAN 导出 CSV 已存在时直接读取，只有目标文件不存在时才执行 `Packager.export()`，避免因重复覆盖默认 AppData 文件而使动态补齐整体降级。pypinyin 预热或查询失败时记录一次 warning 并将拼音源标记为不可用，后续查询直接降级为空值；cnradical 的单字查询失败会记录字符和异常，但不禁用整个部首源。

#### 类结构

```python
class GeneralRecognizer:
    def __init__(self, rois=None, hero_names=None, reference_size=None,
                 page_type="hero_selection", preprocessor=None, similarity_service=None,
                 layout=None)
    recognize(image) → list[dict]           # 同类 ROI 拼图识别并汇总多路证据
    _resolve_name_evidence(index, evidence) → dict
    _resolve_multi_candidate_similarity(...) → str
    _resolve_page_names(results) → list[dict]
    _extract_text(ocr_result) → (str, float) # 解析引擎返回（RapidOcrEngine 已翻译为 2.x 风格）
    save_results(results, json_path, image_path)  # 静态方法

class ImagePreprocessor:
    preprocess_roi(roi) → np.ndarray

class CharacterSimilarityService:
    correct_hero_name(text, hero_names) → str
    single_substitution_similarity(text, candidate) → float | None
    rank_single_substitution_candidates(text, candidates) → list[tuple[str, float]]
    # 白名单静态冲突检查 find_whitelist_conflicts() 已迁 business/recognition/name_resolution.py（2026-09）

class CharacterFeatureRepository:
    load() / get_feature(char) / save()
```

ROI 坐标由 `OcrRoiConfig` 从默认文件和本地覆盖文件加载，并以独立参考分辨率保存。`recognize()` 读取当前截图尺寸后分别计算宽高比例，
再将每个 ROI 的 `x/y/w/h` 换算到当前截图坐标，因此页面比例基本不变时可以适应不同分辨率：

```
scale_x = current_width / reference_width
scale_y = current_height / reference_height
当前 ROI = (x*scale_x, y*scale_y, w*scale_x, h*scale_y)
```

该换算发生在 OCR 识别之前，不改变现有的放大、CLAHE、锐化、灰度化和名称候选解析流程。

#### 识别调用链

```
GeneralRecognizer.recognize(image)
  ├── 根据 reference_size 计算 scale_x / scale_y
  ├── 换算、裁剪并预处理当前页面的同类 ROI
  ├── _recognize_prepared_batch(slots, "name")
  │    ├── _build_batch_canvas(slots)
  │    ├── _engine.ocr(canvas)
  │    └── 检测框映射回槽位，记录 batch_enhanced 证据
  ├── _resolve_name_evidence(index, evidence)
  ├── [缺失/未决/冲突/置信度 < 0.8]
  │    └── _append_single_name_evidence(...)
  │         ├── single_enhanced
  │         └── single_plain
  ├── _resolve_name_evidence(index, evidence)
  └── _resolve_page_names(results)
```

#### 关键常量

```python
_NAME_RECHECK_CONFIDENCE = 0.8
_UNIQUE_PREFIX_MIN_LENGTH = 2
_MULTI_CANDIDATE_MIN_CONFIDENCE = 0.7
_MULTI_CANDIDATE_MIN_SIMILARITY = 0.35
_MULTI_CANDIDATE_MIN_MARGIN = 0.15
_MULTI_CANDIDATE_MIN_EVIDENCE_FAMILIES = 2
CharacterSimilarityService.EDIT_DISTANCE_THRESHOLD = 1
CharacterSimilarityService.SAFE_CHARACTER_SIMILARITY = 0.55
```

#### 图像预处理流程

```
ROI 裁剪 (40×100 原始区域)
  │
  ├── 1. 放大 3× (cv2.resize, INTER_CUBIC)
  │     原因：OCR 引擎对过小的文字区域识别率低
  │
  ├── 2. CLAHE 自适应直方图均衡 (LAB 色彩空间)
  │     clipLimit=2.0, tileGridSize=(8,8)
  │     原因：增强局部对比度
  │
  ├── 3. 锐化 (3×3 核)
  │     原因：强化文字边缘
  │
  ├── 4. 灰度化 (BGR → GRAY)
  │     原因：OCR 引擎接受灰度图
  │
  └── 送 OCR 引擎识别
```

**批量预处理去增强（2026-09 修复）**：批量路径（`_recognize_prepared_batch`）的预处理已去掉 CLAHE + 锐化增强，仅保留放大 + 灰度化。原因是增强图会导致 4 字武将名在检测框中字符粘连、拆分异常。单槽路径仍保留完整增强流程作为独立证据族。

**gamma 差异视图回退证据（2026-09 新增）**：`ImagePreprocessor.preprocess_roi_grey()` 返回仅灰度化（不放大、不增强）的原始 ROI，供单槽回退证据使用。该视图与增强图构成两个独立证据族，确保候选内消歧时两个证据族独立投票。

#### OCR 引擎调用

```python
@property
def _engine(self):
    if self._ocr is False:                      # 熔断标记：此前加载失败
        raise RuntimeError("OCR 主引擎此前加载失败，已熔断（重启应用后可重试）")
    if self._ocr is None:
        try:
            from src.ocr.engine_loader import get_primary_ocr_engine
            engine = get_primary_ocr_engine()  # 套件级惰性单例 + 失败熔断
            if engine is None:
                raise RuntimeError("OCR 主引擎不可用（rapidocr/onnxruntime 或模型缺失，详见日志）")
            self._ocr = engine
        except Exception as e:
            logger.error("OCR 主引擎加载失败: %s", e)
            self._ocr = False                   # 熔断：后续识别快速失败，不再重复加载
            raise
    return self._ocr
```

- 主引擎套件由 `MUMU_OCR_PRIMARY_ENGINE`（默认 v6）决定；`MUMU_OCR_RECHECK_ENABLED` 控制复核引擎
- **推理设备**：固定 CPU（GPU 已否决）；onnxruntime 线程钉为 `MUMU_OCR_CPU_THREADS`（默认 6），防止推理吃满全部物理核心与模拟器抢核
- **加载熔断**：引擎加载失败后置 `self._ocr = False`，后续识别立即快速失败，避免对每次识别重复尝试昂贵的模型初始化
- 应用启动时由唯一 `OcrWorker` 预热模型和代表性拼图推理；预热失败或未执行时，首次实际调用才承担加载成本

#### 复核引擎（与主引擎互为异构，B1 起 v4）

对未决识别槽位，`GeneralRecognizer` 调用 `engine_loader.get_recheck_ocr_engine()` 惰性加载复核引擎——主 v6 时为 PP-OCRv4-mobile（ONNX，官方清单预取），`MUMU_OCR_PRIMARY_ENGINE=v4` 回滚档时互换为 v6。复核读数仅在候选闭包内生效，依赖 `rapidocr==3.9.2` + `onnxruntime==1.23.2`（v4 模型缺失时复核自动停用，不影响主识别）。

**engine_loader.py 接口**：

| 函数 | 说明 |
|------|------|
| `create_rapidocr_ocr(suite)` | 构造指定套件引擎（"v6"/"v4"，RapidOCR/ONNX 固定 CPU），det 参数显式 `limit_type=max/limit_side_len=960`，模型指纹与钉死基线比对（漂移告警） |
| `get_primary_ocr_engine()` | 主引擎套件级惰性单例 + 失败熔断 |
| `get_recheck_ocr_engine()` | 复核引擎（与主引擎互斥选套件）惰性单例 + 失败熔断 |
| `RapidOcrEngine` | 包装类，将 RapidOCR 输出翻译为 paddleocr 2.x 风格（`[[box, (text, conf)], ...]`） |

**调用时机**：在第三段候选确认之前，对第一/二段仍未决的槽位执行复核。复核结果仅在候选闭包内生效——不命中候选闭包一律维持原状，不扩展候选。

**设计文档**：`docs/design/ocr_engine_upgrade_eval.md`（含 v6-small/ONNX 路线实测数据与迁移决策，阶段一 B2 复核模式已实施）。

#### 词表外新武将共识保护（2026-09 新增）

当 OCR 原文与候选闭包均无法确认时，`GeneralRecognizer` 新增 `unknown_new_hero` 判定：检查候选闭包外的词表外武将名是否与 OCR 原文高度相似（单字错字相似度评分）。若相似度达到阈值（`SAFE_CHARACTER_SIMILARITY=0.55`）且候选闭包内无其他合理解，则输出 `unknown_new_hero` 信号标记该槽位为"疑似词表外新武将"，供人工确认。

该判定防止词表外新武将被误判为已有武将的错字，同时不自动扩展候选词表。

#### 4 字武将名拆框修复（2026-09 新增）

`image_preprocessor.py` 的回退证据改用 gamma 差异视图替代增强图。此前批量预处理去增强导致选将页 4 字武将名（如"夏侯惇"、"司马懿"等 3 字名及 4 字复合名）在批量与单槽路径下检测结果不一致——批量路径因增强图字符粘连导致检测框拆分，单槽路径正常。

**修复方案**：
- 批量预处理统一去增强（仅放大 + 灰度），消除增强图导致的字符粘连
- 单槽回退证据改用 gamma 差异视图（`preprocess_roi_grey`）作为独立证据族，不依赖增强图
- 识别调用链中 `_append_single_name_evidence` 增加 gamma 证据路径

#### 拼图画布按检测器工作尺度分块（2026-09 新增）

`character_similarity.py` 的拼图画布按检测器工作尺度（`limit_side_len=960`）分块，而非按整帧尺寸。此前画布按原始 ROI 尺寸拼接，导致批量 OCR 时检测框坐标与画布尺寸不匹配。修复后画布按检测器缩放后的实际工作尺度分块，确保检测结果正确映射回槽位。

#### 兼容纠正服务边界

常规截图主链路不调用 `correct_hero_name()` 做全局强选，而是使用前述字数门禁、候选交集和 `single_substitution_similarity()`。`CharacterSimilarityService.correct_hero_name("曹不", hero_names)` 仍供官方榜单受控兜底及兼容单槽接口使用，其流程为：

1. 遍历所有武将名，计算编辑距离
2. 找到最优匹配（距离最小的候选）
3. 距离 ≤ `EDIT_DISTANCE_THRESHOLD(1)` 时采纳
4. 多个候选 → 服务内的视觉相似度评分决胜；调用方仍需负责自己的候选白名单约束

**兼容服务评分算法**（以 `"王剪" → ["王异", "王翦"]` 为例）：

多维汉字特征评分通过逐字符比较，对相同字符加满分，不同字符用四角号码、仓颉码、部首加权评分替代：

```
四角(×0.4) + 仓颉(×0.4) + 部首(×0.2)

示例：
  剪 vs 翦: 四角0.75×0.4 + 仓颉0.75×0.4 + 部首0×0.2 = 0.600
  剪 vs 异: 四角0×0.4 + 仓颉0×0.4 + 部首0×0.2 = 0
```

### 12.4 模板管理器单例（template_registry.py）

`template_registry.py` 仅延迟管理配置页所需的模板管理器；识别器（`GeneralRecognizer` / RapidOCR 引擎）由 `OcrWorker` 在 worker 线程内独占创建，不再经过本模块。

- `get_template_manager()` → `TemplateManager` 单例
- `OcrWorker` 在专用线程中按 ROI、武将列表和参考尺寸缓存 `GeneralRecognizer`

任务配置变化时 worker 会在下一项任务开始前重建识别器；所有识别任务串行执行，避免 UI 路径与轮询路径直接共享全局实例。

### 12.5 业务集成流程

#### 手动截图识别

```
用户点击选将推荐面板「识别当前阵容」或「更多 > 从图片导入」
  │
  ├── ADB 未配置？→ 弹出 EmulatorConfigDialog 配置
  │
  ├── CaptureService.do_capture(hero_names, force_ocr=True)   [当前模拟器画面识别]
  │   ├── AdbCapture 连接（未连接时自动连接）
  │   ├── screencap_full() → PIL Image
  │   ├── 保存 screenshots/ 下的 PNG
  │   └── capture_completed → load_from_ocr()
  │
  └── CaptureService.do_capture_from_file()                    [「从图片导入」]
       └── _queue_capture_ocr() → OcrWorker（串行）
            └── capture_completed 信号
                 └── RecommendationPanel._on_capture_result()
                      └── load_from_ocr() → 填入 8 槽
                           ├── 匹配 Hero 对象（通过 HeroManager）
                           ├── 加载 images/<name>.png 头像
                           ├── 刷新推荐指数快照并显示“推荐指数：分数 / 评级”或数据不足状态
                           └── 加载相性数据（synergies.json）+ 胜率（2v2胜率排行.csv）
                                 └── 按历史单将胜率降序排名，前三标记固定 TOP 徽章

“更多 > 保存截图”单独调用 `do_capture(perform_ocr=False)`，完成后不更新当前推荐结果。
```

#### 持续轮询识别

OcrService 提供 QTimer 驱动，PollCoordinator 编排轮询流程：

```

用户勾选「持续轮询」→ 保存配置
  │
  └─ MainWindow._open_emulator_config() → 仅记录配置
       │
       └─ ADB 连接状态变为 connected → start_poll(interval_ms)
       │
       ▼ 每隔 N 秒触发
  OcrService.poll_tick signal
       │
       ▼
  PollCoordinator._on_poll_tick()
       │
       ├── begin_poll() → due_poll_tasks()（对局攻略仅由选将命中解锁）
       ├── ADB 未配置/未连接？→ 返回前置条件结果（服务暂停或退避）
       │
       ├── ① 后台线程 screencap_full()/screencap_raw() → numpy array（全在内存，不写磁盘；raw 帧优先，失败回退 PNG）
       │
       ├── ②' 帧静止跳过（2026-11-14 新增）：整帧指纹判同且上一拍同任务集全部健康拒识时，
       │     整拍跳过识别（含 match_guide 兜底 OCR），直接回发 HEALTHY_NO_MATCH
       │
       ├── ② 每个到期页面提交 CaptureService.submit_ocr_task()（全速集 recognize=True）
       │     └── OcrWorker._execute() → TemplateManager.match()
       │          └── 命中且需要识别 → GeneralRecognizer.recognize() → latest.json
       │
       ├── ②+ 冷却期探测（2026-11-14 新增）：冷却中的活跃任务以 recognize=False 仅模板匹配
       │     跟踪页面状态（结果带 probe 标记，不计入 has_match）；探测命中只维持冷却，
       │     拒识即提前解除 hero_selection 冷却恢复全速识别
       │
       ├── ③ PollCoordinator 接收结果并提交轮询状态
       │     ├── complete_poll(generation, outcome)
       │     ├── poll_result_ready → MainWindow._on_poll_result()
       │     ├── hero_selection 命中 → 解锁一次 match_guide → RecommendationPanel.load_from_ocr()
       │     └── match_guide 命中 → 停用任务 → MatchGuidePanel.update_block()
       │
       ├── ④ RecommendationPanel.load_from_ocr()
       │     └── 填充 8 个推荐槽位（头像/相性/胜率）
       │
       └── ⑤ hero_selection 进入计时冷却（冷却期由探测任务轻量跟踪页面状态，离开选将页即提前解除冷却）；下一次选将命中会重置 match_guide 任务和对局攻略页跳转边沿
```

**关键设计**：
- 轮询路径全程无磁盘 I/O：ADB 截图 → numpy array → OpenCV ndarray → OCR 引擎，数据一直驻留内存
- 模板匹配是前置快速过滤器（<50ms），匹配成功后才执行 OCR 推理（0.5-3 秒）
- 轮询独立于「启用 OCR 识别」复选框，勾选轮询即可独立运行
- 轮询定时器永不自杀：条件不满足时 return 等待下一次 tick
- **帧静止整拍跳过（2026-11-14 新增）**：画面未变且上一拍同任务集全部拒识时整拍跳过识别，指纹计算常开（约 7ms/拍）同时服务闲置暂停
- **闲置自动暂停（2026-09 新增）**：`frame_fingerprint.py` 对整帧降采样为 32×18 灰度指纹（576 字节），MAD 阈值 3.0 判定画面是否变化。连续 5 分钟无变化自动暂停轮询（`IDLE_PAUSE_MINUTES=5`），用户交互触发恢复。配置参数 `MUMU_OCR_POLL_IDLE_PAUSE`（默认 true）控制开关

#### 模板匹配的作用

模板匹配是整个 OCR 流程的**前置过滤**。只有匹配到武将选择页面（置信度 ≥ 阈值），才会执行 OCR 推理。阈值越高匹配越严格，避免对无关画面执行 OCR。

---

## 十三、测试体系细节

### 13.1 运行与统计

测试覆盖 AI 生成、数据管理、OCR、模拟器交互、对局攻略、巅峰赛选将与桌面 UI。用例数量以 pytest 收集结果作为唯一来源，不再维护容易漂移的按文件静态计数。

```bash
python -m ruff check src tests
python -m pytest --collect-only -q
python -m pytest tests/ -v
```

开发环境与 CI 统一使用 Ruff 0.12.0（`select = ["F", "T201", "I", "B905"]`，`per-file-ignores` 对 `src/main.py` 与 `src/rag/**`、`src/scraper/**`、`src/scripts/**`、`tests/**` 放宽 T201，因这些目录混有 CLI `print` 进度通道）。CI 执行 `python -m pytest -q -n auto --timeout=60 --timeout-method=thread`，并收集 `logs/pytest-timeout-*.log`。

当前仓库有 **215 个含 `test_*` 函数的测试文件 / 2919 个 `test_*` 函数**（grep 静态计数，未计入 `parametrize` 展开；`tests/` 下 py 文件共 219 个，其余为夹具/辅助模块）；实际收集项以 `pytest --collect-only -q` 为准（2026-12-23 基线收集 3058 项）。基线 2026-10-11（`2081b5b`）为 145 / 1626，2026-11-06（`65dff21`）为 156 / 2042，2026-11-14（`d1ff679`）为 191 / 2306，2026-11-20（`1acaa76`）为 194 / 2375，2026-11-21（`e7e59b0`）为 194 / 2397，2026-12-23（`cfa4453`）为 215 / 2919。定向修改默认只运行受影响测试文件；完整套件是否通过应以实际执行结果为准。

> 本机 `Temp` 目录访问受限，跑测试需加 `--basetemp=.tmp_test/pytest-tmp`。

### 13.2 AIBatchGenerator 测试要点

| 测试 | 验证内容 |
|------|---------|
| `test_extract_json_direct` | 直接解析合法 JSON |
| `test_extract_json_from_code_block` | 从 ```json 代码块提取 |
| `test_extract_json_from_separator` | 从 --- 分隔线后提取 |
| `test_validate_guide_success` | HeroGuide 完整数据校验通过 |
| `test_validate_guide_failure` | 缺少必填字段返回 None |
| `test_validate_synergy_success` | SynergyScore 完整数据校验通过 |
| `test_validate_synergy_failure` | score 超出范围返回 None |
| `test_combat_synergy_compatibility` | 旧字段兼容转换后通过 Pydantic |


### 13.3 测试约定

- 纯 pytest（不继承 `unittest.TestCase`）
- 文件 IO 使用 `tempfile` 避免影响真实数据
- Manager 测试使用 `_make_*` 辅助方法构造测试数据
- `sys.path.insert(0, "..")` 在测试文件内手动添加

---

## 十四、数据全流程详解

### 14.1 核心概念与分层

攻略/相性数据从生成到持久化的全流程横跨四层：

| 层级 | 文件 | 职责 |
|------|------|------|
| UI 层 | `src/ui/` | 用户操作触发、进度展示、后端选择 |
| 业务服务层 | `src/business/` | QProcess 子进程管理、参数构建、stdout/stderr 转发 |
| 子进程（采集层） | `src/scraper/` | 数据获取（API 或浏览器）、JSON 提取、校验、写入 |
| 数据管理层 | `src/data/` | JSON 文件加载、对象缓存、CRUD 接口 |

---

### 14.2 攻略数据全流程总图

```
┌──────────────────────────────────────────────────────────────────────────┐
│  UI 层（MainWindow + AiGenerationWorkflow）                              │
│  1. MainWindow 菜单入口委托 request_guide_*()                              │
│  2. 工作流读取武将、选择后端并显示 GuideProgressDialog                     │
│  3. GuideFetchService 构建子进程参数 → QProcess.start()                   │
└──────────────────────┬───────────────────────────────────────────────────┘
                       │ 子进程 stdout → UI 进度条
                       ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  GuideFetchService（主进程，QProcess 管理）                                │
│  参数: python -m src.scraper.ai_batch --guide [--update] [--browser] [--no-rag] │
│  增量/指定模式 → 写入临时 JSON → --heroes-file 传入子进程                  │
│  实时读取 stdout → 正则解析 [i/N] → 更新进度条                            │
│  finished 信号 → 检查 exit_code → 弹出完成/失败提示                        │
└──────────────────────┬───────────────────────────────────────────────────┘
                       │ 启动子进程
                       ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  ai_batch.py（子进程入口 CLI）                                             │
│  ① load_heroes() → HeroManager 完整校验武将数据                          │
│  ② _load_existing_guides() → 校验断点；错误原件备份为 .corrupt-*         │
│  ③ 选择生成器：AIBatchGenerator / PlaywrightGenerator                     │
│  ④ 委托 run_guide_generation()                                          │
└──────────────────────┬───────────────────────────────────────────────────┘
                       │ 逐个武将
                       ▼
┌──────────────────────────────────────────────────────────────────────────┐
│  run_guide_generation()（循环编排）                                       │
│                                                                          │
│  ┌──────────────────────────────────────────────────────────────────┐    │
│  │ 循环体（每武将 1 次）：                                             │    │
│  │  ① 跳过/删除已有攻略                                              │    │
│  │  ② generator.generate_guide(hero)  ─────────→  二选一            │    │
│  │     ├── AIBatchGenerator （API 方式）                              │    │
│  │     └── PlaywrightGenerator（浏览器方式）                          │    │
│  │  ③ 成功: new_guides.append(result)                                │    │
│  │     stdout → "[i/N] 诸葛亮 OK"                                    │    │
│  │  ④ 每 10 条(GUIDE_BATCH_SAVE_INTERVAL) → _save_json()             │    │
│  │  ⑤ 循环结束 → 最终 _save_json()                                   │    │
│  └──────────────────────────────────────────────────────────────────┘    │
└──────────────────────┬───────────────────────────────────────────────────┘
                       │
          ┌────────────┴────────────┐
          ▼                         ▼
┌──────────────────┐   ┌────────────────────────┐
│ API 方式          │   │ 浏览器方式               │
│ AIBatchGenerator │   │ PlaywrightGenerator    │
└────────┬─────────┘   └────────────┬───────────┘
         │                          │
         ▼                          ▼
   HTTP POST ───────────→    Edge 浏览器 ──────────→  DeepSeek 网页版
   api.deepseek.com         chat.deepseek.com
         │                          │
         ▼                          ▼
┌──────────────────────────────────────────────────────────────────────────┐
│                        共同下游（同一份代码）                                │
│                                                                          │
│  Step 1: extract_json(content) ← AI 回复原始文本                          │
│     ├── 提取策略（4 种依次尝试）：全文 → ```json 代码块 → --- 分隔线后 → {} │
│     └── _repair_strings() 状态机修复字面换行符                              │
│                                                                          │
│  Step 2: 数据补充 & 类型转换                                              │
│     ├── raw["hero_id"] = hero.id          ← 注入武将 ID                   │
│     └── convert_ids_to_int(synergizes_with)  ← 搭配武将 ID 元素转 int   │
│                                                                          │
│  Step 3: Pydantic 校验                                                    │
│     └── validate_guide(raw) → HeroGuide.model_validate() → model_dump()  │
│                                                                          │
│  Step 4: _save_json(guide_path, all_guides) → data/guides.json           │
│     └── 原子写入：先写 .tmp → rename 覆盖                                  │
└──────────────────────────────────────────────────────────────────────────┘
```

---

### 14.3 API 方式详细流程（AIBatchGenerator）

#### 14.3.1 调用链

```
AIBatchGenerator.__init__(api_key, api_url, model, rpm, ...)
  │
  ├── 内部创建 httpx.Client(timeout=300)
  ├── 限速器: _min_interval = 60.0 / rpm, _last_request_time = 0.0
  │
  ├── generate_guide(hero)
  │    ├── load_prompt("docs/prompts/hero_guide.md")        → system_prompt
  │    ├── build_guide_prompt(hero)                          → user_prompt
  │    │     字段: ID / 名称 / 势力 / 定位 / 体力 / 手牌 / 性别 / 技能
  │    ├── _call_api(messages=[system, user], temperature=0.7)
  │    │    ├── 检查距上次请求间隔（不够则 sleep 补齐）
  │    │    ├── POST {model, messages, temperature, max_tokens=32768,
  │    │    │         thinking={type: disabled}}
  │    │    ├── 成功: 仅保留 content / finish_reason / usage
  │    │    ├── _log_usage(hero.name, usage)  → 记录 prompt/completion + reasoning/content 拆分
  │    │    ├── content 为空或 finish_reason=length: 提示思考过程耗尽输出额度
  │    │    └── 失败: 指数退避重试（2s/4s/8s, 最多 3 次），stdout 输出 [重试] 行
  │    ├── _extract_json(content) → raw
  │    ├── has_required_guide_fields(raw)  → 必填字段 + 占位符/过短正文预检
  │    └── 返回 (result_dict, usage_dict)
  │
  └── close() → httpx.Client.close()
```

#### 14.3.2 API 原始报文

**请求报文**（由 `_call_api` 发出的 HTTP POST）：

```json
POST https://api.deepseek.com/v1/chat/completions
Authorization: Bearer sk-xxx
Content-Type: application/json

{
  "model": "deepseek-v4-flash",
  "messages": [
    {
      "role": "system",
      "content": "你是名将杀的攻略专家，请按指定 JSON 格式输出武将攻略..."
    },
    {
      "role": "user",
      "content": "武将ID: 52\n武将: 诸葛亮\n势力: 蜀\n定位: 辅助/控制\n体力: 4  手牌: 4\n性别: 男\n难度: 2\n\n技能:\n  - 观星: 摸牌阶段...\n  - 空城: 锁定技，你没有手牌时..."
    }
  ],
  "temperature": 0.7,
  "max_tokens": 32768,
  "thinking": {"type": "disabled"}
}
```

**响应报文**（DeepSeek API 原样返回）：

```json
{
  "id": "chatcmpl-xxx",
  "object": "chat.completion",
  "choices": [
    {
      "index": 0,
      "message": {
        "role": "assistant",
        "content": "以下是对诸葛亮的攻略分析：\n\n---\n\n```json\n{\n  \"hero_id\": 52,\n  \"key_points\": [\n    \"观星是诸葛亮的核心技能，可以在摸牌阶段前控制牌堆顶牌序，判定阶段前控制判定牌\",\n    \"空城状态下免疫杀和决斗，但惧怕AOE伤害\"\n  ],\n  \"weak_against_type\": [\"高爆发型\"],\n  \"strong_against_type\": [\"慢速防御型\"],\n  \"synergizes_with\": [15, 42],\n  \"counter_strategy\": \"优先打断观星后的关键回合\",\n  \"description\": \"诸葛亮是典型的控场型武将，利用观星调节牌序...\",\n  \"tips_for_beginners\": \"新手使用诸葛亮时，优先保证空城状态...\"\n}\n```\n\n### 总结\n诸葛亮在不同模式下皆有不错的出场率..."
      },
      "finish_reason": "stop"
    }
  ],
  "usage": {
    "prompt_tokens": 1850,
    "completion_tokens": 420,
    "total_tokens": 2270
  }
}
```

#### 14.3.3 JSON 提取细节（`extract_json`）

从 `response.choices[0].message.content` 这段**自然语言文本**中提取 JSON 的 4 种策略：

API 请求显式关闭思考；即使服务端仍返回 `reasoning_content`，程序也不读取、记录、保存或展示，后续解析链路只接收最终 `content`。

| 优先级 | 策略 | 说明 | 适用场景 |
|--------|------|------|----------|
| 1 | 全文 `raw_decode` | 直接 `json.JSONDecoder().raw_decode()` 解析全文 | AI 纯 JSON 输出 |
| 2 | ```json 代码块 | 正则 ````(?:json)?\s*\n?(.*?)``` ```` | AI 用 Markdown 包裹 JSON |
| 3 | --- 分隔线后 | `rfind("\n---")` 取最后一段 | AI 先分析再输出 JSON |
| 4 | { 到 } 区间 | `find("{")` ~ `rfind("}")` 截取 | 兜底 |

每步先尝试直接解析，失败则走 `_repair_strings()` 修复（字符串值内的字面 `\n` → `\\n`），再重试。全部失败抛 `ValueError`。

---

### 14.4 浏览器方式详细流程（PlaywrightGenerator）

#### 14.4.1 调用链

```
PlaywrightGenerator.__init__()
  │
  ├── DeepSeekBrowserSession(browser_config)                  [页面会话]
  │
  ├── DeepSeekBrowserSession._ensure_browser() ← 首次发送前惰性初始化
  │    ├── sync_playwright.start()
  │    ├── chromium.launch_persistent_context(
  │    │     channel="msedge",
  │    │     user_data_dir="...Edge/User Data",
  │    │     headless=False, slow_mo=50
  │    │   )
  │    ├── page.goto("https://chat.deepseek.com/")
  │    └── _wait_for_login() → 等待 textarea 出现（15s 超时）
  │
  ├── generate_guide(hero)
  │    ├── 首次调用: system_prompt + user_prompt 拼接 → 一次性发送
  │    │            _guide_system_sent = True
  │    ├── 后续调用: 只发 user_prompt（携带武将 ID，会话复用）
  │    ├── _send_and_wait(prompt)
  │    │    └── DeepSeekBrowserSession.send_and_wait(prompt)
  │    │         ├── page.fill(textarea, prompt)
  │    │         ├── page.keyboard.press("Enter")
  │    │         ├── Phase 1: 轮询 assistant 消息数增加（每 500ms）
  │    │         ├── Phase 2: inner_text 长度连续 3 轮不变（每 2s）
  │    │         └── 返回最后一条 assistant 的 inner_text
  │    ├── extract_json(reply) → 与 API 方式同一函数
  │    ├── convert_ids_to_int + inject hero_id
  │    ├── validate_guide(raw) → 与 API 方式同一函数
  │    └── 下一次调用前: _random_rest() → 上次成功后随机休息 60-180 秒
  │
  └── close() → context.close() → playwright.stop()
```

#### 14.4.2 浏览器原始报文

来自 DeepSeek 网页版 `div.ds-assistant-message-main-content` 的 `inner_text()`，纯文本格式：

```
以下是对诸葛亮的攻略分析：

诸葛亮在游戏中属于高操作上限的控场型武将，
观星让他在摸牌阶段前就能预判牌序...

---

{
  "hero_id": 52,
  "key_points": [
    "观星是诸葛亮的核心技能..."
  ],
  "weak_against_type": ["高爆发型", "拆迁型"],
  "strong_against_type": ["慢速防御型"],
  "synergizes_with": [15, 42],
  "counter_strategy": "优先打断观星后的关键回合",
  "description": "...",
  "tips_for_beginners": "..."
}

### 总结
诸葛亮在不同模式下皆有不错的出场率...
```

> 浏览器拿到的就是用户能在 DeepSeek 网页上看到的文本 — JSON 可能被自然语言分析文字包围，也可能直接以纯 JSON 输出。格式不稳定，这正是 `extract_json()` 设计 4 种回退策略的原因。

#### 14.4.3 会话复用机制

| 调用 | 发送内容 | 说明 |
|------|----------|------|
| 第 1 次 | `system_prompt + \n\n---\n\n + user_prompt` | 注入完整规则 |
| 第 2 次起 | `user_prompt`（带武将 ID） | AI 在上下文中记住规则 |

**意义**：避免每次重发数千字符的 system prompt，节省浏览器对话上下文长度，也减少风控触发频率。

#### 14.4.4 风控应对

- 后续每次生成后 `time.sleep(random.randint(60, 180))` — 随机休息 1~3 分钟
- 浏览器 headless=False — 可见窗口运行，降低被识别为自动化脚本的概率
- `--disable-blink-features=AutomationControlled` — 隐藏自动化特征

---

### 14.5 两条链路对比

| 环节 | API 方式 | 浏览器方式 |
|------|----------|------------|
| **生成器类** | `AIBatchGenerator` | `PlaywrightGenerator` |
| **数据源** | DeepSeek API（HTTPS） | DeepSeek 网页版（浏览器自动化） |
| **请求载体** | httpx.Client POST JSON | Playwright page.fill + Enter |
| **原始数据形式** | API 响应的 `choices[0].message.content`（JSON 字符串） | `div.inner_text()`（纯文本） |
| **system prompt 传递** | 每次独立请求都带完整 messages | 首次拼接发送，后续仅发数据（会话复用） |
| **获取回复机制** | 同步 HTTP 响应 body | Phase 1 + Phase 2 两阶段轮询等待 |
| **JSON 提取** | `extract_json()` | `extract_json()`（完全同一份代码） |
| **Pydantic 校验** | `validate_guide()` | `validate_guide()`（完全同一份代码） |
| **写入 JSON** | 每批校验成功结果原子提交 | 每批校验成功结果原子提交 |
| **Token 统计返回** | `usage` 字段（prompt/completion tokens） | `None`（不支持） |
| **断点续传** | ✅ 通过 `_load_existing_guides()` | ✅ 通过 `_load_existing_guides()` |
| **成本估算** | ✅ 支持 dry-run 显示 | ❌ 无 |
| **必备条件** | 有效的 API Key + 网络 | Edge 浏览器 + DeepSeek 已登录 |
| **风控对策** | 限速 + 指数退避重试 | 每次成功后、下一次请求前随机休息 60-180s |
| **速度** | 快（30 req/min 限速） | 慢（含休息时间） |

---

### 14.6 数据唯一出口：JSON 文件存储

无论哪种方式，最终写入 `data/guides.json` 的文件结构完全一致：

```json
[
  {
    "hero_id": 52,
    "key_points": [
      "观星是诸葛亮的核心技能...",
      "空城状态下免疫杀和决斗..."
    ],
    "weak_against_type": ["高爆发型", "拆迁型"],
    "strong_against_type": ["慢速防御型"],
    "synergizes_with": [15, 42],
    "counter_strategy": "优先打断观星后的关键回合",
    "description": "诸葛亮是典型的控场型武将...",
    "tips_for_beginners": "新手使用诸葛亮时，优先保证空城状态..."
  },
  {
    "hero_id": 1,
    "key_points": [...],
    "weak_against_type": [...],
    "strong_against_type": [...],
    "synergizes_with": [...],
    "counter_strategy": "...",
    "description": "...",
    "tips_for_beginners": "..."
  }
]
```

**写入策略**：
- 每累计 10 条攻略或相性校验成功即写入正式数据
- `json.dump()` → `tmp_path.replace(正式路径)`，单次提交保持原子性
- 任一请求失败时保留对应正式记录，已成功批次不回滚

---

### 14.7 相性评分链路的差异

攻略和相性的数据链路几乎完全一致，仅以下环节不同：

| 环节 | 攻略 | 相性 |
|------|------|------|
| CLI 参数 | `--guide` | `--synergy` / `--synergy-pair` / `--synergy-single` |
| Prompt 模板 | `docs/prompts/hero_guide.md` | `docs/prompts/synergy_score.md` |
| 循环函数 | `run_guide_generation()` | `run_synergy_generation()` / `run_synergy_pair_generation()` / `run_synergy_single_generation()` |
| 生成器方法 | `generate_guide(hero)` | `generate_synergy(hero_a, hero_b)` |
| user_prompt 构建 | `build_guide_prompt(hero)`（RAG 注入 `build_rag_context`） | `build_synergy_prompt(hero_a, hero_b)`（RAG 注入 `build_synergy_rag_context`） |
| RAG 注入范围 | 目标武将自身语料块 | 双方武将块 + 过滤后的规则/FAQ/卡牌等跨类块（机制词查询） |
| 注入字段 | `hero_id` | `hero_a_id` + `hero_b_id` |
| 旧字段兼容 | 无 | `combat_synergy` → `combo_ceiling` |
| 校验函数 | `validate_guide()` → `HeroGuide` | `validate_synergy()` → `SynergyScore` |
| 批量保存间隔 | 10 条 | 20 条 |
| 输出文件 | `data/guides.json` | `data/synergies.json` |

**相性原始数据格式**（AI 回复中的 JSON）：

```json
{
  "hero_a_id": 52,
  "hero_b_id": 114,
  "score": 8,
  "synergy_rating": "A",
  "combo_ceiling": 7,
  "combo_stability": 6,
  "adaptability": 8,
  "description": "诸葛亮与司马懿有很好的配合..."
}
```

### 14.8 数据出库与私有数据仓同步（2026-10-03 起）

自 7bdf075 / 8d23493 起，抓取数据与维护数据**不入版本库**，公开仓只含源代码、测试与 `data/samples/` 全虚构示例数据：

- **出库范围**（`pull_data.PRIVATE_PATHS` 共 14 项）：`heroes.json` / `combos.json` / `cards.json` / `card_annotations.json` / `special_cards.json` / `card_points.json` / `equip_attrs.json` / `hero_classification.json` / `mjs_adjustments.json` / `announcements.json` / `baike_snapshot.json` / `raw_guides/` / `rag_corpus/` / `images/`。`guides.json` / `synergies.json` 为 AI 生成物，不入私有仓也不入公开仓。数据来源逐项登记于 `data/SOURCES.md`（合规台账，含采集时间与权利人下架联系渠道）。
- **同步工具 `src/scripts/pull_data.py`**（pull / push / verify 三子命令 + `--dry-run`）：
  - 私有仓位置三级解析：环境变量 `MJS_DATA_REPO` > `config.env`（key_mapping 映射 `mjs_data_repo`）> 默认项目同级 `mjs_data_private`；
  - 私有仓根 `manifest.json` 记录 `{path, sha256}`（由私有仓内 `scripts/gen_manifest.py` 生成），`verify()` 逐条比对；
  - **push 守卫链**：数据有效性校验（目录非空、JSON 可解析非空、heroes 条数 ≥ `MIN_HERO_COUNT=100` 防截断）→ 脏工作区拒绝（`git status --porcelain` 非空即拒）→ 拷贝 → `git pull --ff-only` 对齐远端 → 刷新 manifest → verify → 提交推送；任一步失败不写私有仓；
  - **pull 原子落位**：先拷进项目内同盘 staging（`.tmp_test/.pull_staging-*`）再逐文件 `Path.replace` 原子替换；落位前发现本地文件与私有仓不同（可能是未 push 的本地修改）先备份到 `data/backups/`（扁平命名 `data__<名>-<时间戳>`）再覆盖（80cc75b）。
- **日常工作流**：周更步骤 0 = `pull_data pull`（出包机器必须先执行）、步骤 8 = `pull_data push`；`ops weekly` 把 0/2/3/7/8 编排为一条命令。各 Manager / Repository 读写逻辑不变——"文件从哪来"由 pull_data 解决，doctor「私有仓」「数据」检查组负责工作区一致性巡检。

---

## 十五、巅峰赛选将识别与实战配队

本章覆盖 2026-08 新增的**巅峰赛（2v2 模式）选将辅助**与**实战配队（combos）** 完整链路：`card_grid_detector`（卡位检测）→ `peak_select_watcher`（识别循环）→ `peak_select_panel`（界面）→ `peak_ban_advice`（禁选建议）→ `ComboManager` + `combo_seats`（实战配队数据）→ `combo_import_service`（导入合并）。

> 2026-10-23 基线新增的卡位漂移抑制、漏检扣帧与转场治理（`_normalize_card` 主路径归一、`_refit_card_width(min_run_ratio=0.8)`、`layout_is_plausible` / `board_row_sizes`、`_restore_missing_cards`、`BOARD_EXIT_TICKS` 2→4）见第十九章 19.5 节。

### 15.1 背景：2v2 牌面与传统 ROI 的不兼容

标准选将页（资料库侧导航第 2 页）使用固定 8 个 ROI 布局：`templates/wujiang_select.png` + `wujiang_select.json`（参考尺寸 + 坐标）。但 2v2 巅峰赛牌面：
- 禁选阶段：14 张卡（7+7 双列）
- 候选阶段：8~11 张（5+5 / 4+5 / 3+5 等）
- 每阶段卡牌按行重排，行内数量可变化

固定 ROI 完全失效，必须**内容驱动**：从整页截图定位卡牌 bbox，再派生名条 ROI 交给通用 OcrWorker。

### 15.2 卡位检测链路（card_grid_detector.py）

```
detect_selection_cards(image)
  -> cv2.cvtColor(image, BGR2HSV)
  -> 掩码: S>90 或 V<90（背景低饱和宣纸）
  -> 闭运算核 = max(3, round(h/1440*5))
  -> cv2.connectedComponentsWithStats(mask, 8)
  -> 遍历连通域:
     面积 > 0.0055 * 全图像素
     位置 ∈ [0.12w, 0.88w] × [0.16h, 0.67h]
     尺寸 ∈ [0.086w, 0.115w] × [0.215h, 0.245h]
     宽高比 ∈ [0.60, 0.95]
  -> 行聚类（半卡高阈值）+ 行内 x 排序
  -> 卡数不在 [8, 14] → return None
```

**派生名条 ROI**（`derive_name_rois(cards)`）：以卡 bbox 左缘锚定，名条相对位置 [x+0.06w, y+0.15h, 0.30w, 0.38h]，避开阵营徽章（0~13%）、等级数字（55~64%）和费用角标（80~95%）。参数均为相对比例（基准 2560×1440 实测），分辨率变化时自适应。

### 15.3 巅峰赛识别循环（PeakSelectWatcher）

识别会话以 `start()` / `stop()` 为边界，会话内对标准轮询的挂起是**会话级**而非"牌面进出"级：`hero_selection` 在整个会话保持挂起（停止识别才恢复），`match_guide` 牌面出现期间挂起、自动退出时保持挂起，衔接激活由 `PollCoordinator.handle_peak_exit` 按轮询状态统一负责（任务状态的写者收敛一处）。`start()` 时 `set_task_hold("hero_selection", True)` 持有锁，拒绝外部（如 ADB 重连）重新激活。`stop()` 和牌面退出时清空确认表、原始指纹、宽限轮次、禁将基线与牌面引用——槽位号是跨牌面不稳定键，残留确认会被图片导入按槽位号盲目套用。常量：`POLL_INTERVAL_MS=1500`、`OCR_WAIT_TIMEOUT_SECONDS=15`、`BOARD_EXIT_TICKS=2`、`SIGNATURE_POSITION_QUANTUM_PX=8`、`SIGNATURE_SIZE_QUANTUM_PX=16`、`_BAN_PHASE_MIN_CARDS=12`。

**会话世代校验（4542244 收口为 SessionGuard）**：世代语义由 `session_guard.SessionGuard` 承载（字段 `self._session_guard = SessionGuard()`，替代裸 `_session` int 自增/比对）——`start()` 与 `stop()` 各 `begin()` 一次作废旧世代；在途识别拍开始时 `current()` 取快照，在四处关键写入点前 `is_current(session)` 校验（截图后、检测/缺席前、写签名前、发布前），不符即整拍放弃，防止停止或重启后的旧拍反向挂起标准任务、把旧签名与旧快照写回新会话。三处手抄的字段重置统一收敛为 `_clear_session_state(keep_signature=False, keep_miss_ticks=False)`：清空 `_signature`（除非 keep_signature）/ `_ban_names` / `_resolutions` / `_resolution_raws` / `_stale_rounds` / `_last_board` / `_deferred_board` / `_miss_ticks`（除非 keep_miss_ticks）。边界豁免语义逐一保真——`start()` 全清；`stop()` 保留 `_signature` 与 `_miss_ticks`（停止后无拍运行）；牌面退出只保留 `_miss_ticks`（缺席计数须继续累加到 `BOARD_EXIT_TICKS` 才判退出）。start 的 `_miss_ticks` 复位同步并入状态锁内，消除状态锁外的会话字段写点。

**过场坏帧扣住一拍复核（036d0ae，2026-10-09 事故修复）**：场景切换期模拟器 raw 截图可能返回旧帧/撕裂帧（事故实例：桑弘羊已被选走后一帧旧 9 张画面使面板候选 8→9→8 跳变）。判定前提是"选将/禁选期真实池子单调不增"，规则：新拍卡数**严格高于**上一发布拍（`card_count > last_count`）即判疑似过场坏帧——扣住不发布，载荷 `(签名, OCR结果, 卡数)` 存入 `_deferred_board`；紧邻下一拍签名原样复现 → 取走并补发布（真牌面只是晚一拍确认）；下一拍签名不同（真实牌面回归）→ 扣住牌面按坏帧丢弃打 INFO 日志；若那张坏帧隔拍再现，因回升规则仍在会重新扣住，无法借过场闪烁获得确认。牌面缺席拍作废扣住状态，`_clear_session_state` 同步清 `_deferred_board` 不跨会话存活。卡数下降（禁转选 14→9 过渡）与同数重排不受影响，照常立即发布。

```
start()  会话制挂起（start 即生效，不等待首拍检出牌面）
  ├─ _state_lock: _session_guard.begin()；_clear_session_state()（全清）
  ├─ _suspend_standard_tasks()   ← 首拍之前挂起，避免固定 ROI 在巅峰页跑垃圾结果
  ├─ clear_task_cooldown("hero_selection") / ("match_guide")
  ├─ set_task_hold("hero_selection", True) ← 持有锁，拒绝外部重新激活
  ├─ invalidate_inflight_poll()  ← 作废点击开始前已发出的在途轮询
  └─ _timer.start()

stop()
  ├─ _timer.stop()
  ├─ _state_lock: _session_guard.begin()；_clear_session_state(keep_signature=True, keep_miss_ticks=True)
  │   ← 会话状态随停止清空：槽位号跨牌面不稳定，残留确认会被图片导入盲目套用
  ├─ set_task_hold("hero_selection", False) ← 先解除持有再恢复
  └─ _restore_standard_tasks()    ← 恢复全部标准任务原状态

_tick 每 1.5s → _thread_lock 非阻塞（上一拍未完则跳过）→ 后台线程 _do_work()
  ├─ 快照 session = _session_guard.current()
  ├─ capture 未连接 / capture_for_poll 失败 → status_changed，return
  ├─ 世代校验①  → detect_selection_cards(frame)
  │   └─ None → _handle_board_absent(session)
  │       ├─ 世代校验②（锁内）→ _miss_ticks += 1；每拍清签名；_deferred_board = None（作废扣住）
  │       └─ == BOARD_EXIT_TICKS=2 → _clear_session_state(keep_miss_ticks=True)
  │           → board_exited 信号 → 主窗口转交 PollCoordinator.handle_peak_exit
  │             （轮询运行中即激活 match_guide；watcher 退出路径不写任务状态）
  ├─ board_signature(cards)  ← 坐标全量量化（8px / 尺寸 16px 步长）
  ├─ 锁内：世代校验③ → _miss_ticks=0 → 每拍幂等挂起（置于 unchanged 短路之前）
  │   → 卡数回升坏帧判定（card_count > 上发布拍卡数）→ 扣入 _deferred_board，本拍不发布
  │   → 签名未变 → 取走 _deferred_board（如有则补发布）→ return（沿用上一次结果）
  │   → 签名变化 → 丢弃未复现的 _deferred_board（按坏帧）
  ├─ _recognize_board(image, cards)
  │   ├─ derive_name_rois(cards) → submit_ocr_task(template_name="peak_board", match_template=False)
  │   └─ task.completed.wait(15)；outcome != "matched" → return None
  │       → 签名清零，下一拍强制重试（仅实时循环路径；图片导入不动签名）
  ├─ 锁内：世代校验④ → 写签名 → _refresh_resolutions() 逐拍内容验证
  └─ _publish_pool()  ← 全程持 _state_lock，防跨牌面快照交错
       ├─ parse_pool(ocr_results, card_count, _ban_names, _resolutions)
       └─ stage == "ban" → 快照名单留作已禁差集基准
```

**人工确认逐拍内容验证（`_refresh_resolutions`）**：确认登记时同时记录确认槽位的读数原文指纹（`_resolution_raws`），后续每拍用原文在新候选闭包中验证确认仍有效——稳定错读的确认名可能永远不在候选闭包里，原文复现是它仍属于这张牌的验证信号。连续多拍验证不到（真换人/选走）才淘汰，宽限轮次上限 `_STALE_MISS_LIMIT`。

**兜底人工确认宽限淘汰（2026-09 优化）**：此前人工确认的兜底候选在每拍都会随新截图重新验证，导致确认内容被反复淘汰。优化后，兜底人工确认在牌面稳定期间不再随拍重置，仅在内容发生实质变化（签名变化）时才重新验证。宽限淘汰确保确认内容不会因临时波动而丢失。

**牌面在位守卫（2026-09-30 新增）**：`confirm_pending` 增加牌面在位守卫——无在识别中的牌面（退出/停止后残留的待确认行）时拒绝确认：槽位号是跨牌面不稳定键，旧确认写入会污染后续识别与图片导入。拒绝时发 `status_changed` 提示"牌面已不在识别中，确认未生效"。

**图片导入前校验旧确认（2026-09-30 新增）**：`_do_file_recognition` 在图片导入识别完成后，调用 `verified_resolutions_for_import` 按当前牌面校验旧人工确认——确认名能在新牌面唯一命中的迁移到对应槽位、无法定位的立即丢弃。状态栏报告丢弃/迁移数量。

**双锁分工**：`_thread_lock` 只保证识别拍单飞；`_state_lock` 串行化识别线程、图片导入线程与 GUI 线程（`start` / `confirm_pending`）对 `_signature` / `_ban_names` / `_resolutions` / `_last_board` 的并发读写。锁内只做纯内存读写，不发 IO、不 emit 信号。

**PoolSnapshot 字段**：`card_count / names / pending / stage / overlap / banned`
- `stage`: ≥12 张 = "ban" 禁选阶段；8~11 张 = "pick" 候选阶段
- `overlap`: 候选阶段双方撞车数 = `card_count - 8`
- `banned`: 相对禁选期已确认名单的差集

**图片导入**：`recognize_image_file()` 使用独立 `_import_lock`，不影响循环签名与标准任务挂起状态。导入识别完成后按当前牌面校验旧人工确认（确认名能唯一命中的迁移、无法定位的丢弃），并在状态栏报告丢弃/迁移数量。

**人工确认**：`confirm_pending(slot, name)` 由 `parse_pool` 校验确认名确实在该槽候选集内才生效；确认名与读数原文一并登记供后续拍验证。无在识别中的牌面（`_last_board` 为 None）时拒绝写入并提示确认未生效。确认后重发快照，待确认槽位计入候选与已禁口径。

### 15.4 巅峰赛选将工作台（PeakSelectPanel）

左侧导航第 4 页，UI 结构：

```
PeakSelectPanel
  ├── PageActionBar：阶段徽标 + 候选汇总 + [开始识别/停止] + [⋯]
  │   └── 更多：[从图片导入]
  ├── EmptyState：未识别提示
  ├── 候选武将卡片区（QScrollArea → QGridLayout 两排）
  │   ├── [按胜率排序] 复选
  │   └── PeakHeroCard × N
  │       ├── 头像 103×140px（复用 matchPortrait objectName）
  │       ├── 阵营徽章 + 实战角标 "实战 ★N"
  │       ├── 状态徽章（待确认/已确认）
  │       ├── 胜率标签 peakHeroWinRate
  │       └── 禁选建议徽章（红/Ban 位首选 / 蓝/热门强将）
  ├── 待确认交互区：逐槽位候选按钮，点击即确认
  ├── 已禁区：灰底带删除线
  ├── 实战配队条：FlowLayout chip + [管理] + [展开/收起]
  └── 识别日志（QPlainTextEdit 96px 高）
```

关键逻辑：
- `pool_updated` 信号驱动整页刷新
- `_render_cards()` 实时匹配实战配队 + 渲染禁选建议徽章
- OCR 模型预热（`ocr_warmup_state == "warming"`）时禁用图片导入，避免界面冻结
- 关闭面板时 `shutdown()` 调用 `watcher.stop()`
- 开始识别时 `_reset_view()` 重置上一局残影：候选卡片、待确认行、已禁徽章、配队条全部复位
- 停止识别或牌面退出时 `_mark_stale()` 摘除待确认行并标记过期（防误点旧槽位），卡片保留供复盘
- 候选出现同名槽位时在面板日志与状态栏显性告警（`duplicate_count > 0`），防止静默去重隐藏识别冲突

### 15.5 禁选建议象限判定（peak_ban_advice.py）

纯函数双维度象限判定：

| 象限 | 条件 | 标签 |
|------|------|------|
| Ban 位首选 | 胜率 ≥50% 且出场排名 >50 | 红底 "Ban 位首选" |
| 热门强将 | 胜率 ≥50% 且出场排名 ≤50 | 蓝底 "热门强将" |
| 弱势（任意象限） | 胜率 <50% 或任一维度缺失 | 不打标签 |

阈值常量（版本微调只改这里）：
- `HOT_PICK_RANK_MAX = 50`
- `STRONG_WIN_RATE_MIN = 50.0`

胜率排名由 `derive_win_rate_ranks(win_rates)` 按胜率降序推导（同分按名称稳定排序）。`BPI = 权重 + 出场排名 − 胜率排名` 用于卡片排序。

### 15.6 巅峰赛胜率数据（peak_win_rate_repository.py）

独立于 2v2 胜率仓库，使用独立 CSV（`data/巅峰赛胜率排行.csv` / `data/巅峰赛出场排行.csv`）。数据源未落地时返回空 dict，UI 显示"暂无数据"。

```python
load_peak_win_rates(path)   → {武将名: 百分比}     # 默认缓存
load_peak_pick_ranks(path)  → {武将名: 出场排名}    # 默认缓存
clear_peak_win_rate_cache()
```

### 15.7 实战配队数据（ComboManager + combo_seats.py）

`ComboManager(DataManager[Combo])` 管理 `data/combos.json`：

- **双向归一 key**：`_combo_key(a_id, b_id) = tuple(sorted((a_id, b_id)))`
- **Combo 模型新增字段**：`deleted`（bool，默认 False）、`deleted_at`（str|None，记录删除时间）
- **查询**：`get_combo()` / `list_combos_for_hero()` / `list_combos()`（过滤 `deleted=True` 的记录，默认不返回已删除）/ `list_all_combos()`（包含已删除）
- **逻辑删除**：`delete_combo()` 标记 `deleted=True` + `deleted_at=当前时间`，原子落盘；`restore_combo()` 恢复 `deleted=False` + `deleted_at=None`
- **`save_manual_combo(combo, previous)`**：编辑时 key 变化则迁移；`manual=True` 固定标记；导入合并时同 key 冲突手工优先
- **导入合并**：deleted 记录屏蔽同 key 源记录（被删除的手工配队不会被导入覆盖恢复）
- **combos.json 全量迁移**：加载时自动为旧数据补充 `deleted=False` / `deleted_at=None` 字段

**座次解析**（`combo_seats.parse_seats(note, hero1, hero2)`）：
- 优先级 1：匹配 "武将名+数字" 或 "数字+武将名"（含 ALIAS 别名：牢布→吕布、甄姬→甄宓、夏侯停→夏侯惇）
- 优先级 2：剥离武将名后取开头纯数字 token，按顺序对应 hero1/hero2
- "0" 表示无座次要求；两位数字 = 可选区间（如 "34"=3 或 4 号）
- 状态：`parsed / partial / none / unparsed`
- 1170 条规则可 100% 分类（1144 解析出座次 + 26 无座次要求）

**实战配队导入**（`combo_import_service.run_import`，幂等）：武将名→ID 映射，未匹配进报告；座次解析 + position 交叉校验；手工记录优先保留；非手工旧记录源中已不存在则移除。报告字段：`total / imported / unmatched / duplicates / invalid / seat_stats / seat_review / position_mismatch / manual_kept / manual_collisions / removed_stale`。按武将导入（`hero_ids`，仅 UI 页签）：仅任一端命中的记录参与合并、只增改不删除，报告另有 `matched / hero_hits`。

**导入合并保护（2026-09 新增）**：导入时增加合并保护策略——手工记录（`manual=True`）在同 key 冲突时无条件优先保留；逻辑删除记录（`deleted=True`）无条件保留并屏蔽同 key 源记录（被删除的手工配队不会被导入覆盖恢复）。非手工旧记录仅在源中已不存在时才移除。报告新增 `manual_kept` 和 `manual_collisions` 字段统计手工保留与冲突数量。

### 15.8 巅峰赛实战配队综合展示链路

```
PeakSelectPanel._on_pool_updated(snapshot)
  └─ _render_cards()
     ├─ entries = [(name, hero, rate), ...]
     ├─ derive_win_rate_ranks(win_rates)
     ├─ 遍历 entries:
     │   └─ PeakHeroCard.set_hero / set_win_rate
     │      set_ban_advice(evaluate_peak_ban_advice(...))
     │      set_combo_badge(f"实战 ★{best_ratings.get(hero.id)}")
     └─ _refresh_combo_strip(entries)
        └─ ComboManager.list_combos() → 命中 → sorted(key=-rating)
           → PeakHeroCard 角标 + chip 流
           └─ chip 点击 → show_combo_detail(self, combo)

PeakSelectPanel._open_combo_management()
  └─ ComboManagementDialog(hero_manager, ComboService(combo_manager), parent)
     └─ combos_changed → _render_cards()
```

---

## 十六、卡牌百科同步

本章覆盖 2026-09 新增的**卡牌百科变更捕获**完整链路：`card_baike.py`（官网手牌库抓取与 diff）→ `CardSyncService`（后台检查 + 应用更新）→ `card_sync_store`（快照与变更记录持久化）→ `CardSyncDialog`（更新确认对话框）→ `audit_service.collect_stale_card_curated()`（时效复核）。

### 16.1 背景：卡牌数据缺乏更新监控

武将数据通过公告监控 + 百科 diff 保持更新，但卡牌数据（手牌库）长期缺乏自动化更新渠道。官网手牌库更新时（新增卡牌、修改卡牌效果/点数等），本地 `cards.json` 无法及时感知。卡牌百科同步功能填补此缺口：后台定期检查官网手牌库，发现差异后提示用户确认，确认后应用更新并落地快照。

### 16.2 官网手牌库抓取（card_baike.py）

`card_baike.py` 位于 `src/scraper/official_source/`，提供官网手牌库抓取与差异比对能力。详见[第一章第 1.5 节](#15-card_baikepy官网手牌库抓取与-diff)。

### 16.3 卡牌百科同步服务（CardSyncService）

`CardSyncService` 位于 `src/business/card_sync.py`，负责后台定时检查官网手牌库更新、抓取差异、确认后应用变更。详见[第三章第 3.8 节](#38-cardsyncservice卡牌百科同步)。

### 16.4 快照与变更记录持久化（card_sync_store.py）

`card_sync_store.py` 位于 `src/data/`，负责卡牌百科同步的快照与变更记录持久化。详见[第四章第 4.9 节](#49-卡牌百科同步仓储cardsync_storepy)。

### 16.5 更新确认对话框（CardSyncDialog）

`CardSyncDialog` 位于 `src/ui/data_admin/card_sync_dialog.py`，展示官网手牌库与本地快照的差异明细，用户确认后调用 `CardSyncService.apply_updates()` 应用更新。

**UI 结构**：

```
CardSyncDialog
  ├── 标题区："卡牌百科更新确认"
  ├── 状态条：检查状态 / 发现 N 条更新
  ├── 变更明细列表（QTableWidget）
  │   ├── 列：类型 / 卡牌名 / 字段 / 旧值 / 新值
  │   └── 类型：新增 / 修改 / 删除
  ├── 底部操作栏
  │   ├── [全部确认并应用] (PRIMARY)
  │   └── [取消]
  └── [关闭]
```

**交互流程**：

```
用户点击「数据 → 检查卡牌百科更新」
  ├── CardSyncDialog.show()
  ├── CardSyncService.check_now()
  │   ├── card_baike.fetch_cards()
  │   ├── card_sync_store.load_snapshot()
  │   ├── diff_cards() → 变更列表
  │   └── card_sync_store.save_changes(diff)
  ├── 若有变更 → 展示变更明细表
  │   └── 用户点击「全部确认并应用」
  │       └── CardSyncService.apply_updates()
  │            ├── 更新 data/cards.json
  │            ├── card_sync_store.save_snapshot()
  │            ├── card_sync_store.clear_changes()
  │            └── audit_service.collect_stale_card_curated()
  └── 若无变更 → 提示"已是最新"
```

### 16.6 时效复核（audit_service）

`audit_service` 新增 `collect_stale_card_curated()` 方法，检查卡牌百科更新后是否有 RAG 语料块的时效标记需要刷新。该方法与已有的 `collect_stale_curated()`（技能块时效）类似，但作用于卡牌相关语料。

**新增 AuditIssue kind**：

| kind | 说明 |
|------|------|
| `curated_stale` | 技能块语料时效过时 |
| `curated_stale_possible` | 技能块语料可能过时 |
| `card_curated_stale` | 卡牌块语料时效过时 |

时效复核横幅支持「去复核」按钮，点击后跳转到索引精化对话框，定位到过时效应语料块。

### 16.7 完整调用链

```
数据菜单 → 检查卡牌百科更新
  └── CardSyncDialog.show()
       ├── CardSyncService.check_now()          [后台线程]
       │    ├── card_baike.fetch_cards()
       │    ├── card_sync_store.load_snapshot()
       │    ├── diff_cards()
       │    └── card_sync_store.save_changes()
       ├── 用户确认 → CardSyncService.apply_updates()
       │    ├── 更新 cards.json
       │    ├── card_sync_store.save_snapshot()
       │    ├── card_sync_store.clear_changes()
       │    └── audit_service.collect_stale_card_curated()
       └── 关闭对话框
```

### 16.8 新增武将数据

2026-09 新增武将数据同步更新：
- **王导**（id 182，东晋 / 辅助 / 体力3 / 手牌上限3）
- **祖逖**（id 183，东晋 / 辅助 / 体力3 / 手牌上限3）
- **魏华存**（id 184，群雄 / 辅助 / 体力3 / 手牌上限3）
- 修正**魏咎**、**公孙瓒**存量数据（技能描述 / 属性校准）

2026-09 中期更新：
- **司马睿**（id 197，东晋 / 控制 / 体力5 / 手牌上限3）
- **张角**新增呼风唤雨技能

2026-09 末次更新（74234a8）：
- **陶渊明**（id 201，东晋 / 控制 / 体力4 / 手牌上限4）
- **谢灵运**（id 202，东晋 / 控制 / 体力4 / 手牌上限4）
- `hero_classification.json` 补充两将分类（东晋 / 控制）
- `mjs_adjustments.json` 登记左思技能调整（洛阳纸贵/振衣千仞/山水清音）
- `model_pricing.json` 新增 `sensenova-6.8-flash-lite`（占位价格 0）

### 16.9 百科差异条目级忽略名单（2026-09）

卡牌百科同步新增**条目级忽略**能力：用户可逐条忽略特定差异条目（武将/卡牌），被忽略的条目不再重复提示，官网更新后该差异自动重现（哈希变化时忽略名单不压制）。

**`src/data/baike_ignore_store.py`**：
- 持久化到 `data/baike_ignore.json`
- 数据结构：`{version, entries: [{target, state, hash, name, added_at}, ...]}`
- **state+hash 定位同一差异**：`target` 为 `"hero"` 或 `"card"`，`state` 为 `"added"`/`"modified"`/`"removed"`，`hash` 为官网内容哈希——三者组合唯一标识一条差异
- 武将/卡牌两段覆盖式保存：同一 target+state+hash 只保留最新条目，避免忽略名单膨胀
- 核心函数：`filter_ignored(diff, hashes)` 过滤已忽略条目并返回被过滤数量；`ignore_entry(target, state, hash, name)` 写入忽略；`restore_entries(entry_ids)` 恢复

**`src/ui/data_admin/baike_ignore_manager_dialog.py`**：管理界面，位于「数据 → 百科忽略名单管理」菜单入口，展示已忽略条目清单（武将/卡牌分组），支持查看详情、恢复条目。

**服务层集成**：
- `CardSyncService.check_now()` 在 `diff_cards()` 产出后立即调用 `filter_ignored()` 过滤，返回 `CardSyncCheckResult` 含 `ignored_count` 字段
- `CardSyncService.ignore_card()` 供 `CardSyncDialog` 逐条忽略
- **公告 ready 判定一致压制**：公告更新检查在判断是否有待应用变更时，同样应用忽略名单过滤，确保公告检查与卡牌百科检查的 ready 判定口径一致——被忽略的差异不会触发公告横幅提示

---

## 十七、开发状态表

本项目按阶段推进，每阶段完成一个相对独立的架构或功能迭代。截至 2026-11-20 基线，共完成五十四个阶段：

| 阶段 | 名称 | 时间 | 主要内容 |
|------|------|------|----------|
| 一 | 数据采集与 AI 生成基础 | — | 官网爬虫、AI 批量生成、QProcess 编排 |
| 二 | 数据管理与持久化 | — | DataManager 泛型基类、JSON 原子写、Pydantic 校验 |
| 三 | 应用外壳与导航 | — | 左侧 NavigationRail、顶部 ContextHeader、工作区切换 |
| 四 | 资料库与卡牌图鉴 | — | 武将浏览器、卡牌管理面板、编辑对话框体系 |
| 五 | 识别工作台 | — | 选将推荐、对局攻略、巅峰赛选将三工作区 |
| 六 | OCR 识别引擎 | — | PaddleOCR 集成、模板匹配、候选消歧、字形评分 |
| 七 | RAG 语料体系 | — | 语料分层架构、向量检索、注入 Prompt |
| 八 | 知识库维护工作台 | — | 元规则母本、专属牌/卡牌点数/装备属性/武将分类维护 |
| 九 | 日志系统 | — | 分模块日志、反转级别策略、QProcess 子进程接管 |
| 十 | 配置管理 | — | 多 API 档案、模拟器配置、势力配色、白名单配置 |
| 十一 | 巅峰赛选将 | 2026-08 | 卡位检测、识别循环、禁选建议、实战配队 |
| 十二 | 实战配队 | 2026-08 | ComboManager、座次解析、导入合并 |
| 十三 | 官方榜单导入 | 2026-08 | 新旧版式识别、名称纠错、胜率数字模板 |
| 十四 | T0 元规则文档维护 | 2026-08 | 审计、同步、提案、合入、FAQ 评估 |
| 十五 | 社区语料接入 | 2026-08 | 组合语料、攻略语料、分两段注入 |
| 十六 | 卡牌体系防串味 | 2026-08 | 兜底注入、卡牌类语料块扩展 |
| 十七 | B2 复核模式 | 2026-09 | PP-OCRv6-small/ONNX 引擎、候选闭包内二次确认 |
| 十八 | 轮询闲置自动暂停 | 2026-09 | 整帧降采样指纹、MAD 阈值、交互恢复 |
| 十九 | 未决错法频次记录 | 2026-09 | 双事件流、60 秒节流、白名单配置消费 |
| 二十 | 截图提速 | 2026-09 | `screencap_raw()`、numpy 直通、`MUMU_SCREENSHOT_MODE` |
| 二十一 | 免责声明状态管理 | 2026-09 | 版本化接受状态、启动弹窗 |
| 二十二 | 卡牌百科同步 | 2026-09 | 官网手牌库抓取、diff 快照、确认应用 |
| 二十三 | 模板匹配分层加速 | 2026-09 | 低分辨率粗筛 + 高分辨率精匹配 |
| 二十四 | OCR 识别增强 | 2026-09 | 批量预处理去增强、gamma 差异视图、4 字拆框修复 |
| 二十五 | 词表外新武将共识保护 | 2026-09 | `unknown_new_hero` 判定、人工确认信号 |
| 二十六 | 巅峰赛实战配队综合展示 | 2026-09 | 胜率排序、禁选建议徽章、实战配队条 |
| 二十七 | 导入合并保护 | 2026-09 | 手工记录优先、逻辑删除屏蔽、报告扩展 |
| **二十八** | **菜单栏重排** | **2026-09** | **四顶层菜单（文件/配置/数据/帮助）；原「导入」取消、「攻略获取」改名「攻略生成」、「数据管理」并入「数据」** |
| **二十九** | **主窗口拆分** | **2026-09** | **四阶段渐进拆分：AppServices 组合根 / StatusChips 自足组件 / ProgressReporter 进度出口 / PollCoordinator + AnnouncementUpdateCoordinator 管线下沉** |
| **三十** | **架构分层收口与 src/data 解环** | **2026-09** | **UI 数据 import 白名单、榜数据 provider 注入、FILE_LINE_BUDGETS 行数棘轮；DataFacade/Issues/Manager 三拆消除循环依赖；百科差异条目级忽略名单** |
| **三十一** | **巅峰赛确认修复 + 死代码清理 + 数据同步** | **2026-09** | **巅峰赛选将人工确认残留修复（牌面在位守卫、导入前校验、停止/退出清空确认表）；死代码 D1–D9 清理（ReturnFormat/last_match_confidence/VALID_KINDS/last_match_time/_updated_at/_selected_*/RAG_PROJECT_DIR）；新增谢灵运/陶渊明武将；model_pricing 新增 sensenova-6.8-flash-lite** |
| **三十二** | **Phase 4 上帝类拆分 + G8 出仓** | **2026-10** | **业务/OCR/UI 六大目标出仓 14 个新模块；CaptureService 职责域出仓（official_import_gateway / image_save_scheduler / ocr_task_coordinator）；行数棘轮 500 行 tripwire** |
| **三十三** | **数据出库与私有数据仓** | **2026-10** | **抓取与维护数据移出版本库（14 项 PRIVATE_PATHS）；pull_data（pull/push/verify + 有效性守卫 + 原子落位 + 脏覆盖备份）；data/SOURCES.md 来源登记；免责声明 1.1** |
| **三十四** | **运维工具链** | **2026-10** | **doctor 一键自检（12 组，`check_environment` 于 2026-10-23 拆为 `check_dev_toolchain` 与 `check_runtime_env` 以适配打包态）；ops 周更编排（weekly/health/retry-failed/clean）；任务台账 task_ledger；版本单一来源 version.py；QProcess 看门狗；启动自动公告检查与截图回收** |
| **三十五** | **B1 OCR 全量切换** | **2026-10** | **RapidOCR 双套件（v6 主 + v4 复核）替代 paddle 全栈；engine_loader 替代 paddle_loader；fetch_recheck_models v4 预取；白名单 10 对基线与简繁对退役；回退触发线 0.75；打包 763→608MB** |
| **三十六** | **数据健壮性与 prompt 强化** | **2026-10** | **json_repository 三基元与全库原子写收敛；写前快照接入；Skill 空串禁令；采集四道守卫与增量硬停；httpx 超时分层；--retry-failed 定向重试；相性四层决策门/锚例、攻略 JSON 纪律、guide 温度 0.55** |
| **三十七** | **竞态守卫原语定稿与连接域出仓** | **2026-10** | **session_guard 三原语（SessionGuard/BusyGate/OneShotToken）定稿，全仓五处裸旗标语义不变收口；CaptureConnectionManager 连接域出仓（capture_service 575→479 行）；巅峰赛 _clear_session_state 统一与过场坏帧扣住一拍复核；emulator_config_coordinator shutdown 断连修复** |
| **三十八** | **数据新鲜度芯片** | **2026-10** | **freshness.py 逐武将核对判定核心（修正全局 max 误绿漏报四缺陷）；状态栏第三枚 DataFreshnessChip 胶囊（六路信号 + 目录监听去抖、三组菜单、建议动作直达采集入口）；DATA_FRESHNESS_TIMELINE_STALE_DAYS 配置键** |
| **三十九** | **RAG 编码器 ONNX 化** | **2026-10** | **embedder.py 编码器抽象层（OnnxEmbedder 默认 + STEmbedder 回滚档，三件套 sha256 熔断）；export_embedding_onnx 导出链；索引整目录重建（80.9→14.8MB）；检索 trace 可观测与检索诊断抽屉；评估历史 JSONL；doctor「RAG索引」检查组；精简包自带 RAG（658.9/764.1MB）；发版四连门禁** |
| **四十** | **巅峰赛面板稳定性与公告启动加载** | **2026-10** | **卡位逐拍漂移抑制与面板跳变治理（`card_grid_detector` 参考几何 + `_normalize_card` 主路径归一 + `_refit_card_width(min_run_ratio=0.8)` + `layout_is_plausible` / `board_row_sizes` 排布校验 + `_restore_missing_cards` 漏检补齐，`BOARD_EXIT_TICKS` 2→4）；对局攻略退出衔接收敛至 PollCoordinator（删除 watcher 侧恢复双头）；公告管理器启动即加载（已处理公告重启后不再反复提示待更新）** |
| **四十一** | **首启向导三段体检** | **2026-10** | **onboarding_state（`.onboarding_state.json`，`ONBOARDING_VERSION` 版本感知，跳过/完成后不再打扰）；onboarding_dialog（551 行一页式：环境自检 → 模拟器连接与分辨率体检 → 试识别）；onboarding_fixes 修复动作库；`show()` 后 `should_show_state()` 弹向导，`MJS_ONBOARDING_FORCE=1` 预热前强制弹（发版 smoke）；帮助菜单「重看首启引导」；docs/spec/spec_onboarding.md 规格** |
| **四十二** | **相性指定获取双入口** | **2026-10** | **原「指定获取」拆为「指定配对计算」（SynergyPairDialog，按状态筛选武将后按策略组装精确配对清单）与「落后相性刷新」（synergy_refresh_dialog，仅刷已有但落后于武将资料的配对）；菜单项拆分与重命名** |
| **四十三** | **抓取链路健壮性与退出治理** | **2026-10** | **ScriptRunner 启动失败终态契约（`errorOccurred` 统一收尾 + `FAILED_TO_START_EXIT_CODE=-1` + `_start_pending` 区分 Windows 同步 / Linux 异步，封堵面板永久忙死 VUL-B2-001）；看门狗树杀（`taskkill /T /F`）与 `WATCHDOG_RECHECK_MS=2000` 延迟复查；`Starting` 阶段 kill() 改由 `started` 补杀；看门狗无进度上限；取消链路 Starting 兜底与清理轮询上限；主窗口退出 `shutdown_fetch_services()` 杀抓取进程树（VUL-B2-002）；AI 批次中断状态与浏览器会话超时重建** |
| **四十四** | **爬虫合规加固与访问披露** | **2026-10** | **如实爬虫标识 `mjs-agent/1.0`（弃浏览器 UA 伪装）；robots.txt 24 小时缓存 + 逐 URL `Disallow` 执行（公告接口与图片域名各自校验，获取失败放行告警）；生成任务 OS 级互斥锁 `generation_lock`（msvcrt/fcntl + holder 旁路文件 + 哑锁降级）；官网字段清洗与缺 id 健壮性 `hero_fields`；抓取取消链路与空目标伪成功修复；TERMS.md 1.3 增补自动化访问披露第 7 节，免责声明版本 1.1→1.3** |
| **四十五** | **数据安全加固与备份恢复入口** | **2026-10** | **三条数据全灭路径封堵（修复清空 / 导入覆盖 / 回滚误导）；坏文件留底第四基元 `preserve_corrupt_file`（JsonRepository + DataManager 双路径，`_corrupt_preserved` 幂等）；`save_payload()` 加载完整性守卫；推荐指数 stale 判定纯读化；备份恢复消费端 `backup_restore_service` + `backup_restore_dialog`（恢复前自快照双向可回退、原子写替换、坏备份双侧拒绝、跨文件引用组整组恢复）；导入前备份与源结构校验加固；公告域官网访问冷却限频 `check_cooldown`；新鲜度损坏留底与阈值可配置（TD-A6-001）；RAG 审计容错、建议线程并发收口与语料写前快照** |
| **四十六** | **OCR 轮询链路提速** | **2026-11** | **template_manager 粗扫单档探测判否（基准缩放一档低于判否线即整段判否，策略 coarse_reject_probe，逼近判否线才展开完整多档兜底）+ poll_coordinator 帧静止整拍跳过（指纹常开约 7ms/拍 + poll_signature 任务集签名比较，跳过状态仅轮询线程读写）** |
| **四十七** | **选将冷却期探测** | **2026-11** | **ocr_service 新增 due_probe_tasks() 冷却期探测集；ocr_worker 对 recognize=False 探测任务返回显式 probe 标记（命中不进 ROI/OCR 流程，_log_timing 降 DEBUG）；poll_coordinator 探测分支——命中只维持冷却（不重设冷却/不激活对局任务/不跳页/不灌推荐），拒识提前解除 hero_selection 冷却恢复全速识别** |
| **四十八** | **公告横幅关闭指纹与配队导入完成提示** | **2026-11** | **公告横幅「×」关闭按钮 + 协调器状态指纹（已见公告 stable_key 集合 + 百科差异总量 + READY 计数，仅"变多"解除关闭重弹，规避 diff 归零误重弹）；配队导入结束弹「导入完成」摘要弹窗（写入 0 条也弹）+ worker finished 摘引用消除 deleteLater 悬空崩溃（40c4666）；势力配色新增刘宋 #363636（19 势力）** |
| **四十九** | **分类管理详情实名化与典型武将移除** | **2026-11** | **仓储新增 heroes_in_category() 反查；分类详情区展示实际归类武将名单（badge「已归类 N 名」零计数隐藏、超 8 名收起/展开、切换自动收起）；ClassificationCategory.typical_heroes 字段彻底移除（编辑表单撤行、详情撤后缀与差集提示、数据一次性迁移清洗、旧格式 JSON 兜底加载）；宿主归类变更信号联动刷新分类详情** |
| **五十** | **知识库维护台向量索引与执行回看** | **2026-11** | **左栏新增「向量索引」第 11 项（段目录 mtime 三态判定 + 待同步 ↻ 走 src.rag.indexer 全量重建 + _run/_run_index 公共编排 _run_module）；执行日志内存快照（10 条丢最旧 / 10 万字符截断）+ 历史下拉回看 + readonly_viewer_dialog 只读查看器（查找到尾回绕）；只读语料行点击升级内容查看器（.md 伴文件全文 / json 摘要降级）+ 修复索引行点击静默无反应；审计横幅超 3 条展开收起（eab529d / 6db5355）** |
| **五十一** | **审计时效复核定位与逐站导航** | **2026-11** | **audit_service 三类时效条目 target 挂结构化命中清单；跳转链 _refinement_focus_queries（技能名优先去重保序）传 focus_queries 定位（自动切「全部」范围 + 立即过滤 + 无匹配空态）；总览条「过期复核 i/N [下一条]」环形逐站导航（bd0ee62 / c0ef7a8）** |
| **五十二** | **批量 LLM 建议进度小窗** | **2026-11** | **suggest_progress_dialog 非模态进度小窗（进度条 / 失败数 / 最新完成 + 取消善后三路径收口 _close_suggest_progress）；取消后留在对话框、已返回建议保留；单块建议按钮「建议中…」文字反馈（SuggestController.is_single）（dc377e6）** |
| **五十三** | **公告更新武将粒度精确消费与官网失败降级** | **2026-11** | **Announcement.applied_heroes 消费记录 + mark_applied 按勾选名单消费（全部消费完才 APPLIED）+ 百科基线合并式前移 _merge_snapshot_baseline；确认框所见即所得（勾选即采集目标，新增武将按官网 id 统一指定采集，incremental 阶段移除；无目标候选灰显禁勾、内容一致默认不勾）；official_ok 激活为活信号（降级提示条）；全取消 toast 引导忽略名单；横幅标签过滤已消费项（e435cb0 / 4ff8d68）** |
| **五十四** | **语料欠账联动与生成前知情提示 + 技能描述拆段修复** | **2026-11** | **corpus_freshness.py 判定下沉单一事实源（with_counts 毫秒级预检 / stale_summary 欠账摘要 / rag_generation_enabled 隔离包装）；采集完成 toast 追加「N 项语料待重建」尾串；数据新鲜度芯片菜单「语料状态」跳转行直达维护页；AI 生成前毫秒级预检 + 进度框常驻黄字知情提示（不阻断）；split_skill_desc 重写纯文本标题等值判定（同段 br 换行空描述与典故污染根治，存量输出逐字节一致）（1acaa76 / 4367444）** |
| **五十五** | **新鲜度胶囊监测项可配置** | **2026-11** | **胶囊菜单末尾「监测项」5 开关（武将/攻略/相性/榜单/语料欠账提醒，精简版裁剪至武将+榜单）；取消项完全退出判定与显示（不参与聚合、清单/警示行/建议一并消失，硬伤信号随开关静音）；单键 denylist `DATA_FRESHNESS_DISABLED_ITEMS` 持久化（缺失/空=全选）；判定层 compute 增参分流 + 全禁 fail-safe 回全量；最后一项守卫 + 写失败 toast** |

> 阶段编号沿用项目内部迭代记录；部分早期阶段因时间久远未保留精确日期。


---

## 十八、运维工具链与数据出库

2026-10-03 至 10-06 的运维批次（b3327f1 / 1426686 / c88bf63 / 31f59be / 80cc75b）与数据出库（7bdf075 / 8d23493 / 9958c79，详见 14.8 节）构成项目的日常运维面。数据出库链路见 14.8，本章覆盖工具链。

### 18.1 doctor 一键自检（CLI：`src/scripts/doctor.py`；检查逻辑：`src/business/diagnostics/doctor_checks.py`）

检查逻辑自 2026-11-05 起下沉 business/diagnostics/（首启向导与 CLI 共用，scripts 顶层入口不再被 ui import），doctor.py 只剩 argparse/报告打印/退出码装配。只读体检，无 FAIL 即环境健康。用法：`python -m src.scripts.doctor [--offline] [--json]`；有 FAIL 退出码 1（可接周更门禁）。12 组检查：**环境**（ruff 版本三处一致、onnxruntime/rapidocr 钉版、v6/v4 模型就位）、**设备**（ADB 路径与在线设备）、**私有仓**（仓存在、manifest 预检、sha256 校验、工作区逐文件同步三态）、**数据**（data/*.json 可解析、关键三件非空数组、备份基线年龄、Manager load_issues 出口）、**RAG索引**（2081b5b 新增：索引目录存在性、体积 ≤25MB、集合段目录唯一性、ONNX 三件套哈希——st 回滚档 SKIP；只读不打开 chroma 数据库）、**配置**（死键检测 `DEAD_CONFIG_KEYS=("RAG_PROJECT_DIR","MUMU_MATCH_GUIDE_COOLDOWN","MUMU_OCR_USE_GPU")`、可选键提示、本地与 example 默认相反键、模型计价核对）、**白名单**（`whitelist_conflicts_with_roster` 武将库冲突重检）、**AI 链路**（近 7 天日志故障模式统计，`"HTTP 401"` 精确匹配防 token 统计行误计）、**日志**（超时转储位置、rag 日志钩子）、**磁盘**（大目录 ≥500MB、截图回收）、**合规**（GitHub fork/star 升级触发器）、**安全**（config.env / api_profiles.json 不被 git 跟踪）。单组失败转 FAIL 条目不拖垮整份报告（`except (Exception, SystemExit)`，80cc75b 收紧防 `sys.exit` 穿透）。

### 18.2 ops 周更运维统一入口（`src/scripts/ops.py`）

argparse 子命令编排，只做转发：**weekly**（`--skip-tests` 可选）按序执行 pull（300s 超时）→ diff_source_data → maintain_rag（3600s）→ `pytest -q`（900s，可跳）→ push（600s）；**前置失败不 push**（数据不固化到私有仓）；人工步骤（获取新数据/LLM 精化/人工审阅/changelog）打印提醒；终局写 `ops_weekly` 台账并输出失败摘要与耗时。**health** 转调 doctor；**retry-failed** 转调 `ai_batch --retry-failed --guide`；**clean** 清理 `.tmp_test/` 下 mtime 超 7 天条目（`--dry` 预览）。release/backup 不在此收口（备份轮转由 `snapshot_to_backups` 内建，发布仍直接用 release.py）。

### 18.3 任务台账（`src/business/src/config/task_ledger.py`）

JSONL 逐行追加 `logs/task_results.jsonl`：`record_task(task, *, ok, exit_code, total, failed, duration_s, reason, path)` 每条 `{ts, task, ok, exit_code, total, failed, duration_s(1位), reason(截断200字)}`，写后 `fsync`；`read_entries(task=, only_failures=)` 供排查。设计动机：日志按 10MB×5 轮转（65~78 天窗口），失败痕迹会随轮转消失，台账是唯一跨窗口留痕。写入点：`base_fetch_service._on_finished`、`rag_indexer`、`maintain_rag`（逐任务+总控）、`pull_data`（三子命令）、`ops weekly`。写失败仅 warning 不抛出（台账不得影响任务本身）。

### 18.4 版本单一来源（`src/config/version.py`）

`app_version()`（lru_cache）：`PROJECT_ROOT/VERSION` → frozen `BUNDLE_ROOT/VERSION` → 回退 `"0.0.0-dev"`；VERSION 文件当前 `1.2.1`。消费方：启动日志（版本/Python/Qt/运行时根/frozen）、`setApplicationVersion`、关于对话框（原硬编码 v0.1.0）、release.py 发版校验——zip 名 `dist/mjs_agent-{version}.zip`、发版清单 `logs/release-{version}.json`、`.zip.sha256`，终结 exe/zip/git describe 三源并存的局面。

### 18.5 其余可观测性收口

- **QProcess 看门狗**（b3327f1）：`script_runner.DEFAULT_WATCHDOG_MS=30min`，超时 kill + ERROR——消除 AI 生成卡网络时 `_is_busy` 永久挂死
- **异常钩子**（R2 + 80cc75b）：`threading.excepthook` + 链式 `sys.excepthook`（QThread 逃逸异常实测走后者），未捕获异常记带堆栈 ERROR；`KeyboardInterrupt` 透传
- **启动自动公告检查**（c88bf63）：启动 2 分钟后 `auto_check_if_due()`，每日最多一次（标记先写）、忙碌/冷却静默跳过、只提示不自动应用
- **启动截图回收**：`_prune_old_screenshots(keep_days=14)`（顶层 png，子目录标注样本不动）
- **日志降噪**：adb_screen 瞬时态告警去重（5 分钟窗口同类失败降 debug，连续 30 次升级 ERROR）；base_fetch stderr tqdm 行降 DEBUG
- **AI 定向重试**：`--retry-failed` 读 `logs/ai_last_failures.json` 只重跑上次失败项（成功项字节不动）
- **conftest basetemp 兜底**（ac79157）：`--basetemp=.tmp_test/pytest-tmp` 已入 pyproject，conftest 兜底建父目录，修复 CI 全新 checkout 的 xdist INTERNALERROR
- **conftest 模态守卫**（2026-10-09 Actions #178/#179 修复）：autouse fixture `_fail_on_real_modal` 把 `QMessageBox` 五个静态便捷方法（warning/critical/information/question/about）替换为立即 AssertionError——无头环境真实模态 `exec()` 永久阻塞会令 xdist worker 被 pytest-timeout 强杀、失败记在无关用例；用例内 monkeypatch 替身不受影响（LIFO 撤销）

### 18.6 发版流程与 RAG 四连门禁（release.py，2081b5b）

release.py 在打包前新增四道串行门禁（任一不过即终止）：

1. **ONNX 就位检查** `ensure_onnx_encoder()`：`check_onnx()` 不过则自动子进程跑 `python -m src.scripts.export_embedding_onnx` 再复检；要求 `RAG_EMBEDDING_BACKEND` 环境变量已清除（防环境残留改变打包语义）
2. **同源索引重建** `rebuild_rag_index_for_release()`：`EMBEDDING_BACKEND != "onnx"` 直接 die；build 前强制按 onnx backend 重建索引并 `verify_rag_index_consistency()` 断言库中块数==语料块数（"语料-索引-编码器"同源保障），返回 `{"index_blocks": stored}`
3. **包内产物校验** `verify_rag_artifacts()`：包内 `_internal/data/rag_models/onnx` 三件套哈希 + `chroma.sqlite3` 存在；**发现 `model.int8.onnx` 即 die**（spec excludes 未生效的反向断言）
4. **包内 eval 检索门禁** `eval_gate(skip=False)`：包内 `eval_rule_faqs --limit 3` 检索必须命中；`--skip-eval-gate` 人工 override

发版清单 manifest 新增 `encoder_backend / onnx_model_sha256 / index_blocks / unpacked_mb / eval_gate` 五字段；精简/完整版体积发版断言 670/800MB（fp32 实测 658.9/764.1MB + 余量）。打包 spec 侧对应变化：chromadb / rag_index / rag_models/onnx 收集移出 `if FULL`（精简版自带完整 RAG），excludes 移除 `tokenizers`、新增 `scipy/sklearn/pandas/matplotlib/hf_xet`（chromadb collect_all 静态牵入、运行期不经过），FULL 块只剩 playwright。

---

## 十九、首启向导、备份恢复与生成互斥（2026-10-23 基线新增）

本章覆盖 2026-10-12 至 10-23 之间的四类新增业务逻辑：首启向导三段体检、备份恢复消费端、AI 批量生成互斥与中断收尾、巅峰赛卡位漂移抑制。前文各章的历史描述以 2026-10-11 基线为准，与本章冲突时以本章为准。

### 19.1 首启向导三段体检

**职责**：新用户从零环境到"能识别出武将"的最短路径，每步失败都指出哪一环断了并给出可点修复动作。

**状态持久化** `src/config/onboarding_state.py`（96 行）：

| 函数 | 语义 |
|------|------|
| `should_show_state() -> bool` | 状态文件缺失 / 损坏 / 版本不符 → `True`（与 `disclaimer_state` 同容错口径：坏状态按未完成处理，而不是静默跳过） |
| `mark_step(step, done=True)` | 记录单步完成时刻到 `steps`（键：`env` / `device` / `recognize`） |
| `mark_skipped()` | 置 `skipped=True`，此后不再自动弹出 |
| `reset()` | 删除状态文件，用于"重看首启引导"与测试 |

状态文件 `config/.onboarding_state.json` 形如 `{"version": "1", "skipped": false, "steps": {"env": "...", "device": "...", "recognize": "..."}}`。`ONBOARDING_VERSION` 升版意味着引导内容实质变化，**所有老用户（含已跳过的）都会重新看到向导**——这是有意的产品决策：跳过状态不能被内容变更悄悄绕过。

**三段流程** `src/ui/app/onboarding_dialog.py`（551 行）：

```
段 1 环境自检        段 2 模拟器连接与分辨率体检      段 3 试识别
  EnvCheckWorker        懒构造 EmulatorConfigCoordinator    预热门禁（OCR 就绪）
  （后台线程 + LIVE_      -> 深链端口探测                -> CaptureService.capture_for_poll()
    WORKERS 防 GC）       -> 分辨率体检（2560x1440 等比） -> OcrWorker 识别
  -> doctor 修复映射     -> 首启体检槽位占用              -> parse_pool() -> 结果展示
```

- 段 1 后台线程在 `LIVE_WORKERS` 集合中持强引用，防止 dialog 析构时 QThread 仍在运行（与本仓其他 worker 同惯例）；检查结果映射到 `doctor` 的修复建议文案。
- 段 2 的端口/分辨率体检占用"首启体检"槽位，避免与用户自己的截图轮询互踩；槽位生命周期在 `closeEvent()` 中显式释放（漏释放会导致后续截图永不恢复）。
- 段 3 在 OCR 预热完成前进入会卡死（`start_ocr_warmup()` 与事件循环并行会抢 GIL），故有预热门禁 + 悬挂复位。
- `onboarding_fixes.py`（45 行）的 `OnboardingFix` / `OnboardingFixResult` 是修复动作的数据结构：每条失败结果绑定一个可点修复动作（如"打开模拟器配置"），而不是给用户一段无法执行的文字。

**启动接线** `src/main.py`：向导在 `show()` **之后**构造——`start_ocr_warmup()` / `wait_ocr_warmup(timeout_ms=120_000)` 已返回，事件循环尚未接管，两者不并发抢 GIL。正常路径下向导最早要等 90~120 秒预热后才出现，22 秒发版 smoke 窗口根本看不到它，故提供 `MJS_ONBOARDING_FORCE=1` 强制在预热**前**弹出；强制路径先 `splash.close()`，否则 StaysOnTop 的 splash 会遮挡向导。

**合规边界**：模块 docstring 写死"只读检查文件与依赖、通过 ADB 读屏、调用 OCR 识别；不做任何输入注入、点击游戏、进程访问、内存读取、hook 或反作弊相关动作"，界面明示"本工具只读屏幕，不操作游戏"。规格见 `docs/spec/spec_onboarding.md`（446 行）。

### 19.2 备份恢复消费端

**背景**：备份**产生方**早已覆盖全部数据写入路径（编辑事务、配队导入覆盖、坏文件留底、AI 生成与官网采集覆盖前快照），但此前没有任何**消费端**——只有会手工翻 `data/backups/` 目录的用户够得着救命快照，而 keep=10 轮转会在使用过程中把救命快照挤出窗口。

**调用链**：

```
「数据」菜单 →「从备份恢复」
  -> DialogCoordinator.open_backup_restore()
    -> BackupRestoreDialog（410 行）
      -> backup_restore_service.list_snapshots()      # 列出扁平命名快照
      -> preview_diff()                                # 当前文件 + 最近快照键级差异
      -> restore()                                     # 三步顺序，见下
    -> restored 信号 -> 主窗口重载数据与页面刷新
```

`src/business/maintenance/backup_restore_service.py`（247 行）的安全语义：

1. **恢复前先自快照**：`snapshot_to_backups()` 先把当前文件快照一份。目的是"双向可回退"——如果恢复到更坏的状态，还能再恢复回来。这是本设计最关键的不变量。
2. **原子写替换**：恢复用临时文件 + `os.replace` 替换目标，失败时原文件保持不变，不产生半截文件。
3. **坏备份双侧拒绝**：结构损坏或含校验失败记录的备份，在**预览**与**恢复**两侧都拒绝——不允许把一个坏备份覆盖到好数据上（否则留底机制反而变成数据污染源）。
4. **整组恢复**：武将/相性/攻略存在跨文件引用，单文件恢复会造成引用失配，进而诱导失效关联修复删除数据。故确认时默认提供整组恢复到同一时间点。

同批封堵三条数据全灭路径：**修复清空**（修复流程误走清空分支）、**导入覆盖**（导入覆盖未备份人工修改）、**回滚误导**（回滚提示与实际行为不一致）。

### 19.3 AI 批量生成互斥与中断收尾

**互斥锁** `src/scraper/ai/generation_lock.py`（104 行）：

- 生成结果是"启动时快照 + 全量覆盖"分批提交（每 10 条一次原子提交）。两个生成进程并发写同一 `guides.json` / `synergies.json`，后提交者会**静默抹掉**对方已提交的成果——这是纯数据竞争，不报错。
- `acquire_generation_lock()` 对锁文件第 0 字节加非阻塞独占锁（Windows `msvcrt.locking(LK_NBLCK)` / POSIX `fcntl.flock(LOCK_EX|LOCK_NB)`）。
- 持有者 pid + 时间写入旁路 `*.holder` 文件而非锁文件本体——Windows 字节锁会拒绝其他句柄对同一文件的常规读取，旁路文件无锁可随时读。holder 只是"最近持有记录"（进程崩溃后可能残留旧记录），互斥判定以 OS 锁为准。
- 锁文件不可用时降级为**哑锁**（`fd=-1`）放行并告警，不因锁机制故障阻断生成。
- 持有进程退出（含崩溃断电）锁由 OS 自动释放，不产生需要人工清理的残留锁。

第二章描述的五种生成循环与批量提交流程在 2026-10-23 基线下被本章的互斥锁与中断收尾包裹，第二章的 `main()` 流程描述以本章为准。

**中断收尾**（`src/scraper/ai/batch.py`）：

```
main()
  -> _load_retry_items()                 # --retry-failed 读 logs/ai_last_failures.json
  -> acquire_generation_lock()           # 被占用 -> 退出码 2
  -> snapshot()                          # 生成前快照
  -> run_*_generation()
  except Exception -> fatal_error 统一收尾
  finally  -> close() + lock.release()
  -> _save_interrupted_state()           # 中断 -> interrupted:true + failed_items:[]
```

- `fatal_error` 统一收尾保证任何异常路径都释放锁并清理 httpx 客户端。
- 中断状态语义：`interrupted: true` 配合 `failed_items: []` 表示"任务没跑完，别把成功项当最终结果"。`--retry-failed` 读到该标记时拒绝执行（避免把中断态当失败清单重试）。
- 退出码协议：**0** 成功 / **1** 失败 / **2** 参数错误或锁被占用。
- 浏览器模式会话超时后重建上下文（`browser_session.py` 三段拆分：`_wait_for_new_message` / `_wait_until_stable` / `_extract_last_reply`，六处 `_invalidate_page` 失效点统一重建）。

### 19.4 子进程启动失败终态契约（VUL-B2-001）

Qt6 对 `FailedToStart` 只发 `errorOccurred`、**不发** `finished`。`ScriptRunner` 的处理：

- `_on_error_occurred()` 统一收尾：停看门狗 + `proc.deleteLater()`，并用 `notify=False` 区分是否补发 `finished`。
- **状态必须先于 `start()` 提交**（`_proc` / `_watchdog` 先就位）：`FailedToStart` 在 Windows 上于 `start()` 内部同步发出，若状态未就位，`_on_finished` 的清理会全部落空，留下僵尸 QProcess 和一个永不停止的看门狗——后者到期时会 kill 掉**当前正在跑的另一个健康进程**，且日志谎称它"超过 30 分钟未结束"。
- **两种时序的差异化处理**：
  - Windows `CreateProcess` 同步失败（`_start_pending` 标记内发生）→ 以返回值 `False` 表达，**不发** `finished`。理由："没启动成功"本该由返回值表达，不该走"已结束"语义；若发信号，调用方会在"启动失败"与"任务已结束"之间收到自相矛盾的通知（首启向导实证）。
  - Linux `fork` 成功而 `exec` 失败，经启动管道**异步**回报 → 补发 `finished(FAILED_TO_START_EXIT_CODE=-1)`，兑现"`run()` 返回 True 必收到一次终态"。
- `run()` 的契约：`True` 表示已受理并启动成功，此后**必**收到一次 `finished(code)`；`False` 表示本次未启动（已有任务在跑，或启动失败），此时**不会**发 `finished`，调用方应据此自行复位忙碌状态。
- 取值 `-1` 落入各面板"✘ 执行失败（退出码 N）"的异常分支，不与业务哨兵码冲突。

**看门狗树杀与复查**：`_kill_process_tree()` 用 Windows `taskkill /PID /T /F` 树杀——子脚本拉起的浏览器/同步进程此前会被孤儿化；`WATCHDOG_RECHECK_MS = 2000` 后复查一次，因为 `taskkill` 返回只代表"已派发"而非"已结束"，无复查就会出现"日志说终止了、进程还在跑"的假成功。仍运行则直接 `proc.kill()`。复查绑定具体 proc 对象而非读 `self._proc`，避免误杀后续新任务。`Starting` 状态下 `kill()` 会在事件循环内原生 abort，改由 `started` 信号到达后补杀。看门狗另改为"无进度上限"（原 30 分钟绝对超时会误杀长清单浏览器模式任务）。

**退出杀进程树（VUL-B2-002）**：`MainWindow.closeEvent()` 新增 `shutdown_fetch_services()`。QProcess 随父对象析构**不杀**子进程树，浏览器模式会孤儿化 Edge/node 并锁住 `data/edge_profile`，下次启动报 locked。

### 19.5 巅峰赛卡位漂移抑制与漏检扣帧

`src/ocr/card_grid_detector.py` 卡位检测链路（`detect_selection_cards` → `_restore_missing_cards` → `layout_is_plausible` → `board_signature` → `_publish_pool`）：

- **参考几何**：以参考图的中位 `ref_w` / `ref_h` 为基准，`_split_rows_by_gap` 按垂直间距划分行，避免逐拍像素抖动被当作布局变化。
- **主路径归一 `_normalize_card()`**：把候选框归一到同一参考系，抑制逐拍漂移（此前每拍独立检测导致面板跳变）。
- **宽度修正 `_refit_card_width(min_run_ratio=0.8)`**：`REFIT_TRUSTED_MIN_RATIO = 0.8`，宽度越窗时 debug 留痕（不吞证据）。
- **排布合理性校验**：`layout_is_plausible()` / `board_row_sizes()` 校验行列排布是否符合预期，不合规则不发布。
- **漏检补齐**：`peak_select_watcher._restore_missing_cards()` 在漏检拍按上一拍已知卡位补齐，防止漏检导致面板突然少牌。
- **转场治理**：`BOARD_EXIT_TICKS` 由 2 调整为 4——牌面退出需连续 4 拍缺席才判定退出，配合过场坏帧扣住一拍复核，避免场景切换期误判为对局结束。

### 19.6 本轮基线数字口径（2026-10-11 → 2026-10-23）

| 项 | 2026-10-11 | 2026-10-23 |
|---|---|---|
| 提交数 | 基线 | +40（含文档提交 50681fd） |
| 新增文件 | — | 11 |
| `src` py 文件 | — | 274 |
| `src` 代码行 | — | 56123 |
| 测试文件（含 `test_*`） | 145 | 153（`tests/` py 文件 157） |
| `test_*` 函数 | 1626 | 1936 |
| `_ENV_KEY_SPECS` 键 | 30 | 32（+`DATA_FRESHNESS_STALE_GREEN_DAYS` / `_RED_DAYS`） |
| `DISCLAIMER_VERSION` | 1.1 | 1.3（TERMS.md 1.3，新增第 7 节自动化访问披露） |
| `rule_doc_panel.py` 行数预算 | 927 | 935 |
| doctor 检查组 | 12 | 12（`check_environment` 内部拆为 dev toolchain / runtime env 两组检查函数） |
| `BOARD_EXIT_TICKS` | 2 | 4 |
| 随包字符特征缓存 | 437 字 | 437 字（不变） |

当前私有数据仓同步快照（2026-11-18）：heroes 200 / combos 2204 / cards 49 / special_cards 85 / equip_attrs 26 / hero_classification（categories 16 + hero_categories 200，分类条目已移除 typical_heroes 字段）/ mjs_adjustments 161 事件。

---

## 二十、多模拟器连接与官方 PC 客户端直连（2026-10-25 基线新增）

本节覆盖 2026-10-24 至 10-25（`a63bc3c` → `ed8b4ac`，12 个提交）的连接域两大改造与官方榜单导入提速。设计文档：`docs/design/emulator_multi_brand_requirements.md` / `pc_official_client_requirements.md` / `pc_official_client_capture_design.md`。

### 20.1 多模拟器五品牌连接

**需求边界**：项目分发给多人使用，每人偏好模拟器不同，工具需跑通主流五品牌（MuMu / 雷电 / 夜神 / 逍遥 / 蓝叠）。品牌为单选模型，不存在同时连接多台模拟器的场景；由此明确不做每品牌独立配置档案、多会话并行连接等"设备隔离"方案（按"简洁优先"判定为过度设计）。连接正确性由画面自证，风险收敛点在**显示诚实**。

**架构**：原单文件探测模块拆包为 `emulator_discovery/`——函数式注册表 `EMULATOR_DISCOVERY_MODULES`（每品牌统一契约 `discover_devices(retries) -> (list[EmulatorDeviceInfo], error)` 与 `find_adb()`，不引入 Protocol），`models.py` 品牌无关值对象、`port_scan.py` 端口段兜底（8 并发 socket 试连，`PORT_RULES` 品牌端口带，结果标注"品牌未验证"）、`console_utils.py`（console 工具 UTF-8→GBK 解码 + `find_process_dir()` 进程反查两级实现：tasklist 门控 ~0.25s → PowerShell 合并查询，退出码不作判据）。五品牌探测策略与端口规则见 11.2 节。

**关键真机适配**（2026-10-24/25 实测）：逍遥 MEmuConsole 为 GUI 程序无 stdout（PE 子系统 2），console 调用属永远超时的死路径——改 `.memu` 配置直读（`MEmuHyperv VMs\<实例>\<实例>.memu` 的 ADB 转发 hostport）；蓝叠国内版 5.22 注册表无 Guests 子键——实例配置在 `bluestacks.conf`（`status.adb_port` 优先于配置值，`bst.enable_adb_access=0` 时给明确指引）；雷电注册表键实为 `leidian\ldplayer9`；夜神 list 七列无运行标志列，运行态由 PID/VM PID 推断、端口经 netstat 与 VM PID 精确关联；PowerShell 部分成功（部分请求进程不在场 → rc=1 但输出有效）不可按退出码丢弃。

**性能**（真机计时）：逍遥 10.5s → 0.08s（console 死路径移除 + 探测执行器同键任务去重防连点累积）；雷电/夜神 3.8s → 0.6s（进程反查重构 + 端口扫描 8 并发，防御回环被防火墙静默丢弃的环境）；五品牌全部 <1s。

### 20.2 官方 PC 客户端直连

> **入口暂隐藏（`f48c9b0`，2026-10-25）**：本节描述的能力已实现并保留在代码中，但设备页「连接类别」单选的桌面窗口直连选项已隐藏。直连画面排版与模拟器端存在界面元素位置差异（非分辨率/配色问题），模板与 ROI 均按模拟器端排版标定，直连画面下自动轮询持续空转（识别前置相似度 0.79 < 0.80 闸门阈值，读字环节从未执行）；同页多套模板/ROI 变体适配方案已评估并暂缓，决策原因与解冻步骤在 `emulator_config_sections.py` 代码注释留档，恢复入口仅需还原一行控件可见性，`pc_client.py` / `CaptureConnectionManager` 采集与识别链路本身零改动。以下技术描述对应代码现状，供解冻时参考。

**需求边界**：官方 PC 客户端（Unity）与模拟器并存，部分用户无模拟器环境。支持**单一图像源**（客户端窗口）直连，全程只读（不发送任何输入，法律红线）、下游复用（`PcClientCapture` 接口对齐 `AdbCapture`，OCR 管线无感）、显示诚实（错误消息按形态分立，PC 形态不出现"ADB"字样）、不支持多开（多窗要求用户显式选择）。

**技术选型（真机取证定稿）**：窗口识别 = 进程名 `mjs.exe` + 窗口类 `UnityWndClass` 双条件（标题仅展示——可被同名进程伪造）；采集 = WGC 主路径（`windows-capture==2.0.1`，Win10 1903+，合成器级取图遮挡可采集，会话按**窗口句柄**定向）+ GDI BitBlt 客户区裁剪兜底（窗口须可见）；PrintWindow 对该客户端稳定失败不采用；Pillow ImageGrab 混合 DPI 坐标错位不采用；进程级 Per-Monitor-V2 DPI 声明硬前置。黑帧（独占全屏）双指标检测（均值 <8.0 且近黑占比 >98% 同时命中）出人话引导；帧尺寸对账防线拦截错误 attach（帧与 DWM 边框偏差 >32px 丢帧走兜底）。

**UI 双形态**：设备页顶部「模拟器 / 官方 PC 客户端」单选（用户点击才触发）；PC 形态隐藏品牌行与 ADB 区块、设备下拉复用为窗口候选列表（三态填充、唯一窗口自动选定、720p/900p 低分辨率档位放行附非阻断提示）；切到 PC 前品牌存 `emulator_brand`、切回恢复（无记录回退 mumu），重复切换判无操作。配置键集 12 → 14（新增 `emulator_brand` / `pc_window_title`）。

### 20.3 官方榜单导入提速

- **拼接长图**：官方 2026-10-22 起发布"头部大图 + N 段分页表格整页拼接"长图。`split_stitched_image()` 按静默带（std<8、带长 ≥40px，旧版长图行隙 15~19px 不命中）切内容块，补边（顶 170px / 底 100px，复现真实分页几何防幻影行）后按分页结构校验（每栏 ≥30 行，拦截头部图例区伪段），有效段 ≥2 才判定拼接图；导入服务组装 `page_units` 虚拟分页复用原链路，坐标经段偏移还原。
- **单格快通道**：2× 放大单候选识别（原 4× 双候选，det 输入面积主导耗时，单次调用约 1/4）——数字格需单行 + 置信度 ≥0.90 + 纯排名/胜率格式；名称格需单行 + 置信度达标 + 词表精确命中；未过门回退原路径（七种版式语料 ×120 格逐格比对零不一致后启用），整板导入提速约 4.6 倍。
- **待复核行截图**：从整行改为仅保留武将名称格（排名/胜率已有 OCR 值可对照，名称格聚焦人工比对目标）。

### 20.4 本轮基线数字口径（2026-10-23 → 2026-10-25）

| 项 | 2026-10-23 | 2026-10-25 |
|---|---|---|
| 提交数 | 基线 | +12 |
| 新增文件 | — | `pc_client.py`（577 行）+ `emulator_discovery/` 包（9 文件，`mumu.py` 自原单文件探测模块平移）+ 3 份设计/需求文档 |
| 测试文件（含 `test_*`） | 153 | 156 |
| `test_*` 函数 | 1936 | 2042 |
| `_ENV_KEY_SPECS` 键 | 32 | 38（+`EMULATOR_TYPE` / `EMULATOR_BRAND` / `PC_WINDOW_TITLE` / `EMULATOR_ADB_*` ×3） |
| 屏幕采集形态 | 模拟器 ADB 单形态 | 模拟器 ADB（五品牌）+ 官方 PC 客户端窗口直连 |
| 环境依赖 | — | +`windows-capture==2.0.1`（PC 客户端 WGC） |

---

## 二十一、OCR 轮询链路提速与选将冷却期探测（2026-11-14 基线新增）

本节记录基线 `65dff21`（2026-11-06）→ `d1ff679`（2026-11-14）的两项轮询链路改造，与前文冲突时以本节为准。

### 21.1 OCR 轮询链路提速（9dea904）

两项独立提速叠加，消解轮询常态下的重复计算：

**A1 帧静止整拍跳过（`poll_coordinator.py`）**：`do_poll_work()` 每拍计算的整帧指纹（`frame_fingerprint.compute_fingerprint()`，32×18 灰度 576 字节）不再只服务闲置暂停——画面与上一拍一致（`frames_match` MAD<3 判同）且上一拍同任务集（全速集 + 探测集合成的 `poll_signature = tuple(task_names) + tuple(probe_names)`）全部健康拒识时，同一帧对各任务的模板匹配结论必然相同，本拍整拍跳过（含 `match_guide` 兜底 OCR），直接回发 `HEALTHY_NO_MATCH`（detail「画面未变化，跳过识别」、`frame_unchanged=True`，同样计入闲置累计）。跳过状态（`_last_poll_task_names` / `_last_poll_all_rejected`）仅在持 `_poll_thread_lock` 的轮询线程读写（每拍串行）；任务集变化（冷却到期、探测拒识清冷却、任务激活/失活）与任何画面变化都会让条件失效、自然全速执行；`_reset_idle_watch()` 同步清空两字段，恢复、停启、异常路径回到干净状态。因此**指纹计算常开**（不再受 `MUMU_OCR_POLL_IDLE_PAUSE` 开关控制，实测约 7ms/拍），以约 7ms 的固定开销换取"完全静止画面每拍零 OCR 提交"。

**A2 粗扫单档探测判否（`ocr/template_manager.py`）**：全图多尺度兜底的粗扫入口前移——先只对基准缩放一档（`base_scale × _COARSE_SCAN_RATIO`）做单次粗扫探测，探测分低于判否线（`threshold - _COARSE_SCAN_MARGIN`）即整段判否返回（策略 `coarse_reject_probe`，未发生任何多档扫描）；仅当探测分逼近判否线（布局偏移等边界页）才展开完整多档粗扫兜底，行为与旧版一致。依据：轮询常态为完全非目标页，全部档位粗扫最大得分远低于判否线（实测 P50 0.525 / max 0.640 < 0.65）。探测档结果并入最优粗扫记录，多档循环不重复跑基准档。

### 21.2 选将冷却期探测（d1ff679）

`hero_selection` 命中进入冷却后，轮询不再干等冷却到期，改为冷却期轻量跟踪页面状态：

1. **探测集生成**：`OcrService.due_probe_tasks()` 返回冷却中的活跃任务名（与 `due_poll_tasks()` 的"未冷却到期集"互补）；两者均空时按原约定清零闲置计数并结束本拍。
2. **轻量探测**：`PollCoordinator` 对探测集提交 `submit_ocr_task(..., recognize=False)`，`OcrWorker` 仅做模板匹配——命中短路返回 `{..., "probe": True}`（不进 ROI/OCR 流程），拒识同样带显式 `probe` 标记；`PollTaskResult.from_raw()` 消费该标记。探测结果**不计入 `has_match`**（探测命中是冷却期常态，计入会让 `PollResult.outcome=MATCHED`、闲置暂停计数被每拍清零失效）；探测任务的 `_log_timing` 命中降 DEBUG 避免刷屏。
3. **路由分支**：`PollCoordinator._route_result()` 对 `hero_result.probe` 单列分支（优先级高于 `TEMPLATE_MISSING` 失活与普通 `HEALTHY_NO_MATCH` 分支）——探测**命中**=用户仍在选将页，什么都不做（只维持冷却；不重设冷却、不激活对局任务、不跳页、不灌推荐——探测每拍命中，走命中路由等于冷却失效）；探测**拒识**=已离开选将页，`_selection_page_active = False` + `clear_task_cooldown("hero_selection")` 提前解除冷却（日志「选将页已离开，识别冷却提前解除」），下一拍恢复全速识别。

设计意图：冷却窗口内用户可能已离开选将页，旧逻辑必须等满 180 秒冷却才恢复识别，期间真实页面变化无法感知；探测以"每拍一次仅模板匹配"（约几十毫秒）的代价换取离开即恢复，冷却语义不变（命中仍受冷却保护，不会重复抢页）。

### 21.3 本轮基线数字口径（2026-11-06 → 2026-11-14）

| 项 | 2026-11-06 | 2026-11-14 |
|---|---|---|
| 提交数 | 基线 | +11（`3c19e7e`…`d1ff679`） |
| `src` 变更 | — | 28 文件 +447/-90（两项特性 + 审查急修 + capture 域表面债），无新增/删除文件 |
| `poll_coordinator.py` | 511 行 | 572 行 |
| `template_manager.py` | 734 行 | 750 行 |
| `ocr_service.py` | 366 行 | 375 行 |
| `ocr_worker.py` | 564 行 | 572 行 |
| 测试文件（含 `test_*`） | 156 | 191（D5 同名锚点迁移 + 五个零覆盖模块冒烟） |
| `test_*` 函数 | 2042 | 2306 |
| 新增对外方法 | — | `OcrService.due_probe_tasks()` |
| 新增数据字段 | — | `PollTaskResult.probe` |
| 新增匹配策略 | — | `coarse_reject_probe`（粗扫单档探测判否） |
| RAG 索引校验 | — | 建索引盖编码器指纹章、建连与增量同步前双端比对（`3c19e7e`） |

---

## 二十二、公告横幅关闭指纹、配队导入完成提示与分类管理详情实名化（2026-11-18 基线新增）

本节记录基线 `d1ff679`（2026-11-14）→ `a5fde97`（2026-11-18）共 4 个提交的 UI 交互与数据模型改造，与前文冲突时以本节为准。

### 22.1 公告横幅关闭按钮与状态指纹（925aa25）

横幅此前一经提示就常驻（只能点「更新武将数据」消化），本轮补齐关闭出口并解决"何时允许重弹"：

- **关闭入口**：`MainWindow` 在 `NoticeBanner` 右侧装配「×」按钮（`ROLE_GHOST`，tooltip「关闭横幅；出现新公告或差异变化时会再次提示」），`clicked -> AnnouncementUpdateCoordinator.dismiss_banner()`——置 `_banner_dismissed = True` 并 `banner.hide()`。`main_window.py` 行数预算 626→630（`test_architecture.py` 棘轮同步上调并附注理由：重弹判定全部内聚协调器，主窗口只加 4 行控件装配）。
- **状态指纹**：`_update_banner_fingerprint(ready, pending, diff)` 在 `_refresh_banner()` 内统一执行（检查完成 / 采集完成 / 更新预备三个调用点天然全覆盖）。指纹三元组：已见公告 `stable_key` 集合、百科差异总量（`added/modified/removed` 长度之和）、READY 公告数——**先判后记**。
- **重弹三条件**（已关闭状态下任一满足即解除关闭标记）：① 出现从未见过的 READY/PENDING 公告（`keys - seen_keys` 非空）；② diff 总量比上次记录增大；③ READY 数比上次记录增多——pending→ready 升级走 `current_names` 兜底路径时 diff 可能不变，只有 READY 计数能捕捉。
- **只认"变多"**：更新成功后 diff 归零、ready 被 `mark_applied` 消化属预期回落，不解除关闭（规避"更新成功后 diff 归零误重弹"陷阱）；diff 5→3→5 的波动会因重新变多而重弹。指纹只取横幅实际展示的公告（READY/PENDING），无关非武将公告不触发重弹。

### 22.2 配队导入完成提示与 worker 引用治理（925aa25 / 40c4666）

- **完成提示框**：`CombosImportDialog._on_import_finished()` 在报告写入界面浏览器、发出 `combos_imported` 之后调用 `_show_result_box(report)`——模态 `QMessageBox("导入完成")`，正文 `_build_summary(report)` 条数摘要（主句「源 N 条 → 写入 M 条」+ 座次解析四计数「成功 + 无要求 + 部分 + 失败」+ 非空明细块一行「明细：未匹配 x · 重复 y · …（详见详细信息）」），完整报告经 `setDetailedText` 折叠展开且文本可选中复制；**写入 0 条同样弹**（静默完成会让用户误以为无反应）。点确定 `accept()` 关闭对话框（报告已同步写入界面浏览器，重开可再看）。失败路径不走此处：`_on_import_failed` 弹 critical 且保持对话框打开，便于换文件重试。
- **worker 引用治理**：`_ImportWorker` 经 `finished -> _retire` 自回收（`deleteLater` 销毁 C++ 对象）。此前 `_on_accept` 未连 `finished`，`self._worker` 残留指向已删对象——导入完成后关窗或再次导入时 `reject/_on_accept` 调 `isRunning()` 触已删 C++ 对象抛 `RuntimeError`，且异常发生在 `super().reject()` 之前导致**对话框关不掉、每次点击重复报错**。修复：补连 `worker.finished -> _on_worker_finished()`，线程结束即置 `self._worker = None`。写法对齐 `retrieval_diagnostic_dialog` 与 `hero_tab` 先例，全库同模式七处仅此一处漏清引用。测试盲区注记：既有用例以 `SimpleNamespace` 桩替代真 worker，恰好绕开 C++ 生命周期——测试全绿而生产必现；新增 `test_reject_and_restart_after_real_import` 走真实 worker 全链路（start→finished→deleteLater→DeferredDelete 两轮 `processEvents` 泵事件）覆盖两个崩溃场景。

### 22.3 分类管理详情实名化与典型武将移除（5f5268c / a5fde97）

- **反查仓储方法**：`HeroClassificationRepository.heroes_in_category(category)` 按名称排序返回实际归类到该分类的武将名单，与 `list_classified` 同口径不过滤已移除武将的脏数据（`sorted(hero for hero, cats in self._hero_categories.items() if category in cats)`）。
- **详情区实名化**（`5f5268c`）：`CategoryTab._show_category_detail()` 撤下原「典型武将」区块，改为「该分类下的武将」——反查**内存态**归类（与「武将归类」页签同源，未保存修改即时反映）。标题 badge 由「N 名典型武将」改「已归类 N 名」，与名单同源；计数为 0 时整枚隐藏（与名单区空态「该分类下暂无已归类武将」的反误导口径一致）。名单超 `_MEMBER_PREVIEW_COUNT = 8` 名默认收起仅列前 8，「展开全部（共 N 名）/收起」往返（`_expanded_category` 记录展开中的分类，切换选中自动收起；`_toggle_member_list()` 重渲染详情区，按钮随重建自回收）。
- **典型武将字段移除**（`a5fde97`）：`5f5268c` 曾以「（典型）」后缀保留字段语义，终审裁定举例字段冗余——`ClassificationCategory` 删除 `typical_heroes` 字段（docstring 同步为「机制分类：核心特征 / 占比仅供参考展示」），`CategoryEditDialog` 撤下「典型武将」表单行，详情页移除「（典型）」后缀与「典型（未归类）」差集提示。数据文件 `hero_classification.json` 已按一次性迁移清洗（16 分类 / 归类 / 克制链内容零 diff）；pydantic 宽松配置兜底使未迁移机器的旧格式 JSON 仍可加载、保存后该键消失。该字段 RAG 语料生成（`build_classification_corpus.py` 只读 `name`/`core_features`）与 LLM 建议归类（`classification_suggest.suggest_hero_categories` 只传分类名与核心特征）均不消费，删除无下游影响。
- **跨页签联动**（`5f5268c`）：宿主 `HeroClassificationPanel` 将 `_hero_tab.changed` 由直连 `_mark_dirty` 改接 `_on_hero_tab_changed()` = `_category_tab.refresh()` + `_mark_dirty()`——归类变更后分类管理详情的名单反查内存态即时刷新（所见即所得），并保持标记未保存的原有语义。

### 22.4 势力配色补充（925aa25）

`config/faction_colors.json` 新增「刘宋」专属色 `#363636`（18 → 19 势力，数组尾部追加即筛选界面展示顺序尾部），配置文件统一为多行缩进 JSON 格式（键集与数组顺序语义不变）。读取链路 `ui/shared/faction_colors.py` 无变更。

### 22.5 本轮基线数字口径（2026-11-14 → 2026-11-18）

| 项 | 2026-11-14 | 2026-11-18 |
|---|---|---|
| 提交数 | 基线 | +4（`40c4666`…`a5fde97`） |
| `src`+`config` 变更 | — | 7 文件 +216/-43，无新增/删除文件 |
| `src` 规模 | 299 文件 / 63201 行 | 299 文件 / 63316 行 |
| `main_window.py` | 626 行（预算 626） | 630 行（预算 630） |
| `announcement_update_coordinator.py` | 365 行 | 403 行 |
| `combos_import_dialog.py` | 253 行 | 296 行 |
| `category_tab.py` | 343 行 | 364 行 |
| `hero_classification_repository.py` | 230 行 | 233 行 |
| 测试文件（含 `test_*`） | 191 | 191 |
| `test_*` 函数 | 2306 | 2316 |
| 新增对外方法 | — | `HeroClassificationRepository.heroes_in_category()` |
| 删除模型字段 | — | `ClassificationCategory.typical_heroes`（含 UI 表单/展示残留） |
| 势力配色 | 18 势力（单行 JSON） | 19 势力（`+刘宋 #363636`，多行 JSON） |
| 数据快照（私有仓同步） | heroes 192 / hero_categories 192 / combos 1827 / adjustments 150 事件 | heroes 200 / hero_categories 200 / combos 2204 / adjustments 161 事件 |


---

## 二十三、知识库维护台体验增强、公告武将粒度精确消费与语料欠账联动（2026-11-20 基线新增）

本节记录基线 `a5fde97`（2026-11-18）→ `1acaa76`（2026-11-20）共 9 个提交的改造，新增 3 个源码文件（`src/business/rag/corpus_freshness.py` 163 行 / `src/ui/maintenance/readonly_viewer_dialog.py` 96 行 / `src/ui/maintenance/suggest_progress_dialog.py` 79 行），与前文冲突时以本节为准。

### 23.1 知识库维护台向量索引状态与执行回看（eab529d / 6db5355）

- **左栏「向量索引」第 11 项**：左栏从「5 可编辑 + 5 只读」扩为「5 + 6（语料与索引）」。`corpus_freshness.index_state(root)` 以段目录（`data/rag_index/chroma/<uuid>/`）二进制文件 mtime 最大值为构建时间判三态——`chroma.sqlite3` 的 mtime 会被查询路径的 `PersistentClient` 触碰（实测查询后即变），不能作判定信号；段文件 mtime 与构建台账（`task_results.jsonl`）精确吻合。容差 +1 秒与 `task_states` 同口径防同秒写入抖动误报。「待同步」与「待重建」同亮 ↻ 单项按钮，`rebuild_requested` 经具名槽 `_on_rebuild_requested(task)` 按任务名分派：向量索引走 `_run_index()` -> `_run_module("src.rag.indexer", [])` 全量重建（分钟级），语料任务仍走 `_run(["--force", "--only", task])`。`_run` / `_run_index` 抽出公共 `_run_module(module, extra_args)` 承载忙守卫 / 日志编排 / 启动失败复位；左栏重建入口由 lambda 改具名槽。状态摘要（顶部操作栏）落后时追加「索引待同步/未构建」警示。`maintenance_workspace._STATUS_TONE` 扩充 `待同步`=warning / `未构建`=danger。
- **执行日志历史回看**：执行历史内存快照 `_log_runs`（上限 `_MAX_LOG_RUNS=10` 丢最旧，单次正文 `_MAX_RUN_TEXT_CHARS=100_000` 字符截断防长会话膨胀）。两条进路：路① `_run_module()` 起步即 `_begin_log_run(_friendly_label(...))`（`重建向量索引` / `重建语料+索引` / `重建<任务名>` / `语料维护`），快照首行写命令行；路② 元规则脚本经 `rule_doc_panel` 的 `script_started/output/finished` 转发槽喂同一快照（`_begin_log_run("元规则脚本")` 占位，封口时 `_rule_doc_script_label()` 从正文首行正则解析脚本名映射四条友好名：文档检查/数据同步/提案生成/提案合入）。收尾 `_finish_log_run(code, elapsed)` 追加 ✔/✘ 与耗时并 `_sync_history_combo()` 倒序喂入底部日志头部历史下拉（`history_selected = Signal(int)` 仅用户点选上报，程序重建 `blockSignals` 防误弹）；选中弹 `ReadonlyViewerDialog` 回看完整输出（命令行、开始时间、退出码与耗时），解决执行前清屏导致的历史不可回溯。
- **`readonly_viewer_dialog.py`**：只读长文本查看对话框（96 行，纯展示组件不读文件）——头部元信息可选中复制、可选 ⚠ 警示行、正文只读 `QPlainTextEdit`（语料正文实测 408KB/6471 行，惰性布局适合长文档，且不走 `render_markdown` 的 2 万字符渲染上限）、简易查找框到尾回绕续找（`find()` 失败光标回开头再找一次，仍无提示「无匹配」），供语料内容查看与执行历史弹窗共用。
- **只读语料内容查看器**：只读语料左栏行点击由 QMessageBox 元信息升级为 `ReadonlyViewerDialog`——`_load_corpus_text()` 优先读与 json 同批生成的 `.md` 伴文件全文（附正文字符数），缺失降级 `_summarize_corpus_json()` json 前 50 块 `block_id` 摘要不显示空白；武将攻略语料如实标注「前 150 字预览（构建截断）」（`build_guide_corpus.py` 构建时截断，不冒充全量）。连带修复：向量索引左栏行点击此前静默无反应（`READONLY_TASK_BY_KEY` 缺该 key 致 `_show_corpus_meta` 早退断链）——现分流 `_show_index_meta()` 弹索引元信息（状态 / 上次构建时间 / 目录总大小）与段文件清单。
- **审计横幅展开收起**（eab529d）：超过 3 条时由不可点击的折叠文案改为「展开全部（还有 N 条）」按钮，展开后逐条展示全部提示且各带跳转按钮；展开状态 `_banner_expanded` 跨刷新保留（处理中不被折叠回去），一键收起往返。
- 架构棘轮登记：`rag_maintenance_panel.py` 首次入册 548 行 → 706 → 723 → 733，`index_refinement_dialog.py` 806 → 842 → 899（方法 62→64→66），`maintenance_workspace.py` 随历史下拉上调。

### 23.2 审计时效复核定位与逐站导航（bd0ee62 / c0ef7a8，P1-1）

- **audit_service 结构化命中清单**：三类时效审计条目（`curated_stale` / `curated_stale_possible` / `card_curated_stale`）补挂 `target` 字段为结构化命中清单（hero/skill/card 与精化、调整日期的 dict 列表）——此前目标只存在于 message 拼接文本，跳转定位无从取数。
- **跳转链**：`_jump_to_issue` 时效分支把 `issue.target` 传入 `_open_refinement()`，经 `RagMaintenancePanel._refinement_focus_queries(focus)` 提取定位搜索词列表——`skill` 名优先精确到块，武将级回退 `hero` 名、卡牌级取 `card` 名，`dict.fromkeys` 去重保序（同武将多块只留一站防重复建站），空或异形结构降级为普通打开不定位。
- **弹窗定位**：`IndexRefinementDialog` 构造参数 `focus_query` 升级为 `focus_queries` 列表——`_apply_focus_query()` 自动切换「全部」范围（过期块均为已精化块，默认「待精化」范围不可见）并回写范围按钮高亮防视觉错位，预填搜索词立即过滤（不等 250ms 防抖），复用既有渲染链自动选中目标块并加载右侧工作区；无匹配时保留搜索词显示空态提示而非静默清空。
- **逐站导航**：总览条新增「过期复核 i/N [下一条 ▸]」导航组——携带完整命中清单时 `_goto_next_focus()` 逐站环形循环定位（`(i+1) % len` 回绕，支持回头复查跳过的条目），循环中自动重置用户手动改过的搜索词与范围筛选（导航不被手动浏览打断）；无导航目标时整组隐藏，普通打开不出现。

### 23.3 批量 LLM 建议进度小窗（dc377e6，P1-2）

- `suggest_progress_dialog.SuggestProgressDialog(total, parent)`：非模态进度小窗（380×150 固定尺寸）——进度条「建议中 %v/%m」、状态行「失败 N · 最新完成：X」（失败块传 `latest_name=None` 只累计失败，不冲掉最近成功条目）、**去掉标题栏关闭按钮只留「取消」**——小窗的退出只有「取消任务」（善后在宿主）与任务正常完成（宿主关闭）两条路径，点 X 关窗会绕开取消善后。
- 接线：`_suggest_all` 先建小窗后启动（同步替身在 `start()` 内跑完全程并经 `_on_suggest_finished` 关窗，`self._suggest_progress_dialog is progress` 身份比对防已关闭小窗复活）；`_on_suggest_result` 逐块喂进度（先于丢弃守卫喂数——被丢弃块 controller.done 照样前进，计数不因个别块被丢弃而停滞）；`_cancel_suggest()` 取消后留在对话框恢复按钮（区别于 reject 整窗关闭），已返回建议保留在清单（取消后 worker 末块迟到结果仍会正常应用）；`reject` 先行关闭小窗。关闭善后三路径（任务结束 / 取消 / 宿主关闭）收口 `_close_suggest_progress()`。
- 单块建议按钮运行中文字反馈「建议中…」与可用性统一收口 `_update_overview_buttons`（finished / 取消两路径都经 `_update_overview` 到此恢复）；`SuggestController` 透出 `is_single` property 供宿主区分单块/批量渲染。

### 23.4 公告更新武将粒度精确消费（e435cb0）与官网失败降级（4ff8d68）

修复"勾选武将级、消费批次级"粒度错配：确认框留个别武将不勾（如萧思话），旧逻辑更新成功后整批公告/差异/基线仍被全量消费，跳过武将的差异永久丢失且重查公告无法找回。三个消费点全部对齐到用户实际勾选的武将名单：

- **数据层**：`Announcement` 新增 `applied_heroes` 消费记录字段；`AnnouncementManager.mark_applied(hero_names=None)` 支持按武将名单消费——公告提及武将全部消费完才置 APPLIED，否则保持 READY 继续提示；无参调用保留原整批语义（全取消"视为已查看"）；无提及武将的 READY 公告无可跳过对象直接整条消费。（**2026-11-21 修正（2448bc7）**：`hero_names=None` 整批语义已删除，签名收敛为 `mark_applied(hero_names)` 必填——见第二十五章。）
- **服务层**：`AnnouncementService.mark_applied(hero_names, hero_ids)` 百科快照基线从覆盖式改为**合并式前移**——`_merge_snapshot_baseline()` 只把已消费武将的哈希条目从最近快照合入当前基线（id 不在最近快照记警告跳过；基线为空整体跳过防"只剩这些武将"的残缺基线），跳过武将旧基线保留，下次检查 diff 仍会报告其差异。
- **协调器**：新增勾选名单传递链（对话框 → `_pending_consume` → 完成回调），采集成功后 `mark_applied(names, hero_ids)` 精确消费公告、`_filter_consumed_diff()` 精确消费内存 diff（id 优先按名兜底，与忽略名单过滤同口径；`removed` 不在更新流程内保留）与快照基线；**公告流程移除 `incremental` 阶段**（`_pending_phases` 收敛单阶段 `[("specific", selected_ids)]`）；横幅 `_announcement_names()` 过滤已消费项，只提示剩余待更新武将。
- **确认框所见即所得**：勾选即采集目标——新增武将按官网 id 统一走指定采集（`build_update_candidates()` 对公告来源的本地未收录候选在官网可用时补官网 id）；副标题明确"未勾选武将下次检查仍会提示"；官网数据不可用且本地未收录的候选**灰显禁勾**并标注原因（不再"可勾选却被静默丢弃"）；内容一致候选默认不勾（避免多余采集请求）；全取消 toast 改为引导使用忽略名单。（**2026-11-21 修正（2448bc7 / 6a9a35d）**：「全取消视为已查看」整批消费已删除，全不勾+确定改为零消费、toast 按 `official_ok` 分流——见第二十五章。）
- **official_ok 激活为活信号**（4ff8d68）：确认框新增 `official_ok` 参数（默认 True 兼容旧 payload），官网拉取失败时顶部 `NoticeBanner` 警告提示条说明降级原因（差异摘要与忽略功能暂不可用，建议稍后重试），统一解释降级框中摘要缺失、忽略禁用、无采集目标候选禁勾三项异常；协调器消费此前仅赋值未读取的 `official_ok` 字段，弹框前经状态栏说明原因并透传。
- `announcement.py` 行数预算 742 → 750。

### 23.5 语料欠账采集联动提醒与生成前知情提示（1acaa76，P0-2）

- **判定下沉**：新增 `src/business/rag/corpus_freshness.py`（163 行）语料新鲜度判定单一事实源——`task_states` / `index_state` 与块数缓存自维护面板平移，`task_states(with_counts=False)` 跳过 JSON 解析毫秒级预检；`stale_summary()` 返回 `CorpusStaleSummary(stale_tasks, index_status, corpus_built_at)` 欠账摘要（**「缺源」不算欠账**——首装缺源≠过期；附最近构建时间）；`rag_generation_enabled()` 隔离包装 `src/rag/config.RAG_ENABLED`（import 有副作用，延迟导入直达 UI）。模块刻意不 import `audit_service`（其经 refinement_service 拉入 src.scraper 重依赖链）。维护面板判定逻辑下沉后行数预算 733 → 645，顶部 re-export `INDEX_TASK_NAME` / `index_state` / `task_states` 保持模块级名字兼容，生产调用零改动。
- **采集完成 toast 联动**：`AnnouncementUpdateCoordinator._corpus_stale_suffix()`（模块级函数，无实例状态——测试以 SimpleNamespace 假协调器直调 `_on_fetch_completed`）按欠账拼 toast 尾串「\nN 项语料待重建（前 3 个任务名等）」，公告多阶段与普通采集两条成功路径全覆盖，无欠账保持原文案。
- **芯片菜单跳转行**：`DataFreshnessChip` 新增 `rag_maintenance_requested = Signal()` 与菜单末尾「语料状态」section——有待重建任务**且**主窗口有维护页（`hasattr(window, "_rag_maintenance")`；精简版无维护页提示无操作出口，不显示）才出现，菜单打开时现算摘要（mtime-only 毫秒级）；维护是本地页内操作非采集任务，无忙碌守卫。`MainWindow._goto_rag_maintenance()`（630→639 行预算）切 Tab 到维护页，切页回调 `_on_workspace_page_changed` 自动触发面板 `refresh()`；精简版静默忽略。
- **生成前知情提示**：`AiGenerationWorkflow._rag_stale_hint(use_rag)` 在模态 `exec()` 之前毫秒级预检——RAG 增强且语料待重建或索引待同步时返回警示文案，攻略/相性进度框常驻黄字提示「⚠ 本次 RAG 增强基于 <构建时间> 的语料（…），生成内容可能不含最新调整」；经典模式、`RAG_ENABLED=false`（子进程会自动降级经典模式）、语料与索引全部最新时均不提示，全程不阻断生成。`GuideProgressDialog` 构造签名新增 `rag_stale_hint=""`，以独立常驻黄字标签渲染（`_status_label` / `_detail_label` 会被流式输出持续覆写，不能承载常驻信息）。

### 23.6 技能描述拆段纯文本标题等值判定（4367444）

- `split_skill_desc` 重写为**逐行混合式**：按 `</p>` 切行、行内 `<br>`（含大写 `<BR>`）切片，标题以**纯文本等值匹配词表**——识别不再依赖标签结构，`<b>` 包裹 / 漏包加粗 / 标题与正文同段 `<br />` 换行（官网「萧思话·松石间意」事故形态）均免疫；行内无标题片时整行清洗，**存量输出逐字节一致**（`hero_content_hash` 纳入 description/settlement，文本差异会误报「武将资料更新」公告并使忽略名单失配）。
- **空正文标题段不参与认领**：「技能描述」标题下无正文时认领链继续落到「技能详情」，不再截断为空描述导致增量采集中止；**首个标题前的正文攒入 prelude**，描述认领全落空时兜底（官网漏写首标题不再静默丢正文）；`transform` 新增空描述告警——原文有正文但解析为空时带武将名/技能名打 warning，官网新排版形态日志直接可见。
- 实网对照 201 武将 499 技能仅 3 条差异且全部为修复（id=217 空描述、id=190/id=177 典故正文混入结算字段的存量污染）。

### 23.7 本轮基线数字口径（2026-11-18 → 2026-11-20）

| 项 | 2026-11-18 | 2026-11-20 |
|---|---|---|
| 提交数 | 基线 | +9（`eab529d`…`1acaa76`） |
| 新增文件 | — | `business/rag/corpus_freshness.py`（163）/ `ui/maintenance/readonly_viewer_dialog.py`（96）/ `ui/maintenance/suggest_progress_dialog.py`（79） |
| `src` 规模 | 299 文件 / 63316 行 | 302 文件 / 64226 行 |
| `main_window.py` | 630 行（预算 630） | 639 行（预算 639） |
| `announcement_update_coordinator.py` | 403 行 | 472 行 |
| `announcement_service.py` | 414 行 | 469 行 |
| `hero_update_confirm_dialog.py` | 213 行 | 279 行 |
| `ai_generation_workflow.py` | 400 行 | 439 行 |
| `guide_progress_dialog.py` | 194 行 | 204 行 |
| `rag_maintenance_panel.py` | 548 行（棘轮 548） | 645 行（棘轮 645：706→723→733 升后随判定下沉下调） |
| `index_refinement_dialog.py` | 790 行（方法 62） | 899 行（方法 66） |
| `announcement.py` | 742 行（预算 742） | 748 行（预算 750） |
| `hero_fields.py` | 169 行 | 255 行 |
| `audit_service.py` | 571 行（预算 571） | 574 行（预算 574） |
| 测试文件（含 `test_*`） | 191 | 194（新增 corpus_freshness / readonly_viewer / suggest_progress 三个测试文件） |
| `test_*` 函数 | 2316 | 2375 |
| 新增对外方法/信号 | — | `SuggestController.is_single` / `DataFreshnessChip.rag_maintenance_requested` / `MaintenanceWorkspace.history_selected` / `MaintenanceWorkspace.set_log_history` / `HeroUpdateConfirmDialog.selected_candidates` |
| 新增模型字段 | — | `Announcement.applied_heroes` |
| 移除 | — | `HeroUpdateConfirmDialog.update_new`（被 `selected_candidates` 取代） |

## 二十四、新鲜度胶囊监测项可配置（2026-11-21 基线新增）

用户可在胶囊菜单勾选关注的监测对象，**取消项完全退出判定与显示**——不参与胶囊颜色/headline 聚合、菜单不显示其清单行与警示行、其衍生的建议操作一并消失（硬伤信号如「榜单文件缺失」同样随开关静音，胶囊与菜单不提示「已隐藏 N 项」）。默认全选，无配置时行为与现状完全一致（等值断言 `compute(**kwargs) == compute(**kwargs, disabled_items=frozenset())` 守护）。

### 24.1 持久化与语义

- **单键 denylist** `DATA_FRESHNESS_DISABLED_ITEMS`（透传 str 键，键元表 38→39、透传 11→12）：逗号分隔 key，缺失/空 = 全选；未来新增监测类别默认参与。写回是单键内集合运算（读当前集合 → toggle → `",".join(sorted(...))` 原子写回），精简版不可见项的禁用标记天然保留。真相源 = config.env（`load_env_config` 无缓存现读，判定与菜单构建天然同步，手改 env 下次刷新即生效——与阈值键行为一致）。
- **5 开关**：武将 `heroes`（所有版本）/ 攻略 `guides`、相性 `synergies`（仅完整版）/ 官方榜单 `rankings`（所有版本）/ 语料欠账提醒 `corpus`（仅完整版且主窗口有维护页，开关行常驻——无欠账也可提前静音）。**取消武将 ≠ 不加载基准**：`hero_entries` 照常加载供 guides/synergies 判定，只是不产出武将项；时间轴警示行与增量/指定建议均产自武将判定，随之消失。
- **corpus 纯 UI 静音**：不进判定层参数（判定层不认识它），只叠加在 `_add_corpus_section` 显示条件上；取消后即使有待重建任务也不出「语料状态」section，`rag_maintenance_requested` 无从触发，知识库维护页本身仍可查。

### 24.2 三层改动

- **判定层** `business/freshness.py`（503→543 行预算）：新增 `DISABLED_ITEM_KEYS` 常量与 `load_disabled_items()` 解析函数（strip/合法 key 过滤/未知 debug 忽略）；`compute_freshness_report` 增第 9 参 `disabled_items: frozenset[str] | None = None`（None 时现读 env，与 `thresholds` 注入模式同构，chip 不传参）；禁用项跳过 item 生成与建议产出。**fail-safe**：disabled 覆盖当前构建全部可判项（精简版 = heroes+rankings）→ `logger.warning` + 按未禁用处理（回全量），杜绝 `_aggregate` 空集 ValueError——UI 守卫正常路径到不了这里，兜底手改 env 场景。
- **UI 层** `ui/app/data_freshness_chip.py`：菜单末尾新增「监测项」section（5 个 checkable QAction 按可见性裁剪，勾选态每次打开菜单现读 env）；`_toggle_item`：最后一项守卫（可见项仅剩一项启用时勾不掉 + toast「至少保留一项监测」；corpus 计入可见项计数）→ 单键集合增删 → `save_env_file` 原子写回 → 成功 `_refresh()` 立即更新胶囊；写失败（OSError）toast「保存失败，改动将不保留」，env 未变、重开菜单自然显示真实态（无 pending 态、无回滚逻辑）。开关可见性独立判定（`is_full_build()` + `hasattr(window, "_rag_maintenance")`），**不随 report.items 派生**——禁用后 item 消失但开关常驻才能重新勾回。
- **配置层** `config/env.py`（423→426 行预算）：键元表登记透传键；`config.env.example`「数据新鲜度」段追加注释样例。

### 24.3 测试与验收

判定层 7 例（禁用排除/等值现状/基准不受影响/warning 与建议随 heroes 消失/fail-safe 三组合含「4 可判项全禁 + corpus」/解析健壮性）+ UI 层 9 例（toggle 写回与刷新/完整版与精简版守卫/写失败/精简版裁剪/corpus 常驻与静音/勾选态现读/精简版写回保留不可见项），`test_env_config.py` 哨兵表与透传键集合断言同步 +1 键。验收口径：无配置等值现状、取消榜单删 CSV 不变红、取消武将攻略相性判定不变、取消语料欠账不出 section、重启保持、最后一项守卫、精简版两开关、手改 env 全禁回全量 + warning 不崩溃、写失败 toast 不保留。

## 二十五、公告全不勾零消费与维护台双运行器互斥（2026-11-21 基线新增）

本节记录基线 `1acaa76`（2026-11-20）→ `e7e59b0`（2026-11-21）共 4 个提交中尚未随文入档的三笔修复（`e7e59b0` 监测项可配置见第二十四章），与前文冲突时以本节为准。

### 25.1 武将更新确认框「全不勾+确定」零消费（2448bc7）

- **问题**：确认框副标题承诺"未勾选武将下次检查仍会提示"，但什么都不勾点确定会走"全取消视为已查看"路径——`mark_applied()` 无参整批消费公告、快照全量前移，**勾了武将说会再提示、什么都不勾反而全部吞掉**，与界面承诺矛盾。
- **修复**：全不勾+确定改为**零消费**——协调器 `_on_hero_update_prepared()` 检测 `selected_ids` 为空时不调 `mark_applied()`、不清 `_last_diff`、不刷新横幅/对话框，公告与差异原样保留，下次检查仍会提示。
- **签名收敛**：`AnnouncementService.mark_applied(hero_names, hero_ids=None)` 与 `AnnouncementManager.mark_applied(hero_names)` 的 `hero_names` 变更**必填参数**，`None` 整批消费分支删除，快照一律走 `_merge_snapshot_baseline()` 合并式前移——批次级消费入口彻底消失，"所见即所得"语义在数据层不可绕过。
- **文案对齐**：采集成功 toast 尾串追加「未勾选的武将下次检查仍会提示」；行数变化 `announcement_service.py` 469 → 466、`announcement_update_coordinator.py` 472 → 479。

### 25.2 降级模式全不勾 toast 分流（6a9a35d）

- 全不勾 toast 按 `official_ok` 分流：正常模式「百科尚未同步更新，下次检查仍会提示；若不再需要提示，选中相应条目点击『忽略此条差异』」；降级模式「官网数据获取失败，本次未做更改，下次检查仍会提示」。
- 分流原因：降级模式下忽略入口已禁（候选无 `content_hash`，写入忽略名单后无法与后续 diff 匹配压制），旧文案会指引一个不可达的入口——不给做不到的指引。

### 25.3 维护台双运行器互斥（f27dfe3，P1-3）

- **问题**：`rag_maintenance_panel`（语料/索引构建运行器）与内嵌 `rule_doc_panel`（元规则脚本运行器）共享底部日志与执行历史快照（单一 `_active_run`），并发执行会让快照归属错乱——元规则输出灌进语料重建的记录、退出码封错条目。
- **修复**：入口**双向拦截**——
  - 宿主构造注入：`RuleDocPanel(self._root, external_busy_check=lambda: self._runner.is_running())`；
  - `_run_script()` 起手检查 `self._runner.is_running() or external_busy_check()`，任一在跑即弹「正在执行」拦截；
  - 反向 `_run_module()` 忙守卫扩为 `self._runner.is_running() or self._rule_doc.is_script_running()`。
- **联动锁**：元规则脚本 `script_started` → `_set_busy(True)`（锁页面执行入口：刷新/语料/索引/精化四按钮 + workspace 交互 + `rule_doc.set_scripts_enabled(False)` 管外壳「刷新状态」按钮——子页签脚本按钮启用随勾选数实时重算，外壳强禁会被覆盖，由 `_run_script` 入口拦截兜底）、`script_finished` → `_set_busy(False)`。
- **新增公共方法**：`RuleDocPanel.is_script_running()`（供宿主互斥检查）/ `set_scripts_enabled(enabled)`；`external_busy_check=None` 时本面板独立复用（仅自身 runner 互斥，语义不变）。
- **架构棘轮**：`rag_maintenance_panel.py` 645 → 652、`rule_doc_panel.py` 337 → 356。
- **P1-4 同笔**：补探测命中拍生产路径回归断言（`test_poll_coordinator` +35 行），锁定冷却期探测的命中维持/拒识解除链路。

### 25.4 本轮基线数字口径（2026-11-20 → 2026-11-21）

| 项 | 2026-11-20 | 2026-11-21 |
|---|---|---|
| 提交数 | 基线 | +4（`2448bc7` / `6a9a35d` / `f27dfe3` / `e7e59b0`） |
| `announcement_service.py` | 469 行 | 466 行（预算 466） |
| `announcement_update_coordinator.py` | 472 行 | 479 行 |
| `announcement_manager.py` | 236 行 | 232 行 |
| `freshness.py` | 503 行（预算 503） | 543 行（预算 543） |
| `data_freshness_chip.py` | 201 行 | 295 行 |
| `rag_maintenance_panel.py` | 645 行（预算 645） | 652 行（预算 652） |
| `rule_doc_panel.py` | 337 行（预算 337） | 356 行（预算 356） |
| `config/env.py` | 423 行（预算 423） | 426 行（预算 426） |
| env 键元表 | 38 键 | 39 键（新增透传键 `DATA_FRESHNESS_DISABLED_ITEMS`） |
| 测试文件 / `test_*` 函数 | 194 / 2375 | 194 / 2397（净增 22 例，无新增文件） |
| 移除 | — | `mark_applied` 的 `hero_names=None` 整批消费分支（服务层 + 数据层） |

## 二十六、公告链路收口、技能拆分语义恢复与轮询探测去抖（2026-12-01 基线新增）

本节记录基线 `e7e59b0`（2026-11-21）→ `99d0d78`（2026-12-01）共 8 个代码提交（`1d96a85` / `195f212` / `32cc939` / `78d98e2` / `5747bae` / `4ed102b` / `a2eee24` / `99d0d78`；另有 1 个测试预算提交 `c721ba9` 与 2 个纯文档提交不入档）的增量，与前文冲突时以本节为准。

### 26.1 指定采集按实际落盘武将消费公告（78d98e2）

**问题**：指定采集对官网找不到或解析/校验未通过的武将只跳过不报错（退出码仍为 0），而 `replace_ids` 取自官网找得到的原始数据（早于校验）——按它直接删旧会让校验失败武将连本地旧记录一起被删（只是没更新，不是下架）；父进程若按勾选集消费公告，这些武将的待更新提示被静默吞掉。

**修复三层**：
- **子进程** `incremental.run()`：替换模式改 `replaced_ids = replace_ids & {h["id"] for h in validated}`，只删新数据校验通过的武将；保存后紧随输出 `[写入武将] id,...`（`flush=True`）——紧随保存是因为其后的头像下载可能异常退出，已写盘数据不应被当作未更新。
- **父进程** `HeroFetchService`：`_on_stdout_line()` 以 `_WRITTEN_LINE_RE`（行首锚定——子进程日志与 print 共用 stdout，不能依赖它是最后一行）解析回报行进 `written_hero_ids`；`fetch_specific()` 在 `_start_process()` **之后**记录 `requested_hero_ids`（`_start_process` 被子类覆写为每轮启动先清空两集合——残留会让无关采集的完成事件算出假「未更新」）；新增 `unwritten_hero_ids` property（未回报 `written_hero_ids is None` 时无从判定，视为无）。
- **消费侧** `AnnouncementUpdateCoordinator._split_written(candidates, written_hero_ids)`：按落盘 id 分出已更新候选——`landed` 经既有链路消费（`mark_applied` / `_filter_consumed_diff` / 基线合并式前移 / 横幅对话框刷新）；`written_hero_ids is None` 时 `landed=[]`、全部不消费（「无法确认哪些武将已更新，本次未标记为已处理」）；`missed` 非空时 logger.warning + toast「『某某、某某』未能更新；它们和未勾选的武将下次检查仍会提示」，采集成功 toast 时长 4000→6000ms。普通指定采集（非公告流程）成功 toast 同样附「其中 N 个所选武将未能更新（ID …），详见日志」。

### 26.2 公告解析与状态机收口（99d0d78）

- **带括号说明的新增武将行**：`NEW_HERO_LINE_RE` 增加可选括号说明组 `^(裸名)(?:[（(][^（）()]*[）)])?$`，捕获组 1 为裸名——「刘裕（战令武将）」「周处（10月15日05:00更新）」等行正常识别；`classify_hero_related()` 与 `extract_hero_changes()` 共用同一条正则。修复第九赛季公告解析期起战令/大将军武将全部漏采、公告 `matched_heroes` 为空、时间轴缺「新增」事件的问题。库内 34 条公告回归仅 2 条解析结果变化，`hero_related` 判定全部不变。
- **空匹配公告收口**：`mark_ready_if_updated()` 对有武将章节但 `matched_heroes` 为空的 PENDING 公告直接置 APPLIED——此类公告没有可等的百科变更、也没有可消费的武将对象，此前永远停在 pending，武将数据全部更新完成后「检测到武将相关公告」横幅仍不关闭。
- `announcement_manager.py` 231 → 237 行（+6）。

### 26.3 检查失败不覆盖已知差异（4ed102b）

`_on_check_finished()` 仅 `result.baike_ok=True` 时更新 `_last_diff`。百科没取到的检查（公告或百科拉取失败）的 diff 是空占位而非「没有差异」：按空覆盖会①清空内存清单（对话框差异、更新候选随之消失）；②让横幅指纹记下 0——下次成功检查的差异「变多」，用户已关闭的横幅自己弹回来。

### 26.4 确认框提示口径统一（a2eee24）

- **全不勾 toast**：统一基础文案「本次未更新任何武将，下次检查仍会提示。」——候选的出现恰因百科已更新（没更新的是本地），提示不得说成「百科尚未同步更新」；`official_ok=False` 时前缀「官网数据获取失败，」；`official_ok=True` 且存在含 `content_hash` 的候选时才追加忽略指引（候选都没有 `content_hash` 时忽略入口对每条都是禁用的，不给不可达的指引）。
- **副标题**：「不再需要提示请使用『忽略此条差异』」仅在忽略入口存在且可用（注入忽略服务且 `official_ok`）时追加。
- **全文对比门控**：详情按钮初始禁用（选中首个候选前没有可比对象）；`_on_selection_changed` 按选中候选是否含官网全文（`official_full`）启用——降级模式或官网查无此武将时对比只剩本地一侧，差异页会把本地内容整篇显示成「被删除」；`IgnoreableDiffListMixin._show_detail()` 对被禁用入口双击不绕过。
- **忽略按钮**：`official_ok` + `content_hash` 双门控（降级模式提示条已声明忽略功能暂不可用）。
- **summary 四态**：摘要列表 / 新增且未知「以官网公告为准」/ 无官网全文「官网数据暂不可用，无法比对差异」（新增）/ 其余「可点击查看全文对比核对」；降级横幅文案补「全文对比」。

### 26.5 技能描述拆分恢复同名标题覆盖语义（5747bae）

- **问题**：4367444 重写版对同名标题无条件清空当前段——「技能描述」标题重复出现且后者无正文时，先前正文被清掉、整段兜底把标题词混进描述，或把后续详情段正文顶成描述并丢失结算；结算丢失使该技能过不了校验，武将采不进来并触发写入守卫中止全量采集。
- **修复**：正文片先攒在当前标题本次出现名下（`current_parts`），攒到内容才写入 `sections`——同名标题后者**有正文才覆盖**先前的，无正文不清空也不参与认领；切换标题或收尾时统一落盘。
- **段边界切片扩展**：`_BR_SPLIT_RE` 扩为 `_BLOCK_SPLIT_RE`（`<p>` 开标签可带属性 + `<br>`，大小写不敏感）——标题的 `<p>` 前夹游离文字（上一段漏写 `</p>`、闭合标签写成大写 `</P>` 致切行失效）时标题词不再粘进正文片；`<pre>`/`<param>` 等以 p 开头的标签、实体编码的 `&lt;p&gt;`、注释中的 `<p>` 均不误切。
- **核验**：规范排版与旧版逐字节一致（随机 5000 例零差异）；「旧版能处理 + 标题可重复」类随机排版不合规数从 234/5000 降至 0（另 8 个随机种子共 80 万例全部合规）。

### 26.6 冷却期探测去抖与帧静止跳过例外（a2eee24）

- **探测去抖**：探测拒识改连续 `PROBE_LEAVE_CONFIRM_TICKS = 2` 拍才提前解除冷却——单拍拒识可能只是弹窗/动画短暂遮住模板区域，据此解除后下一拍重新命中会走完整命中路由（自动切页、重启对局攻略跳转轮次）；`_probe_reject_count` 仅路由线程读写，探测命中或非探测结果即归零。
- **帧静止跳过例外**：上一拍探测拒识、尚待本拍确认时（`_last_probe_rejected=True`）不整拍跳过——画面静止时确认拍永远等不来，去抖计数无法累积；`_last_probe_rejected` 与 `_last_poll_task_names` / `_last_poll_all_rejected` 同属帧静止跳过状态、同线程读写，`_reset_idle_watch()` 一并清空。

### 26.7 维护台与判定健壮性（a2eee24 / 32cc939 / 195f212 / 1d96a85）

- **批量建议迟到结果隔离**（a2eee24）：`SuggestController._on_result_ready()` 补来源校验（与 `_on_worker_finished` 同款 `sender()` 比对）——取消后僵尸线程的迟到结果不计新一轮 `_done`/`_failed`、不按新一轮 `is_single` 转发，改经新信号 `stray_result_ready(block, update)` 原样转交；`IndexRefinementDialog` 接 `stray=True` 分支消费（照常落块——已完成的建议不浪费，但不进新一轮进度小窗、不按单块建议回填编辑框或弹失败框）。
- **语料新鲜度两步检查缝隙**（32cc939）：`corpus_freshness.task_states()` 源与输出 mtime 改 `stat()` 一步取 + `FileNotFoundError` 捕获判缺失——`exists()` 预判与 `stat()` 之间文件被删会抛未捕获异常，冒泡到 Qt 槽中断整次刷新/胶囊菜单构建（本函数有多个 UI 入口）。
- **范围按钮解耦**（195f212）：`index_refinement_dialog` 范围按钮收进 `_scope_buttons` dict 按名引用，`_apply_focus_query()` 回写高亮不再依赖 `QButtonGroup.button(2)` 魔法索引。
- **死代码清理**（1d96a85）：`rag_maintenance_panel` 删除生产零调用的单数版 `_refinement_focus_query()`（复数版 `_refinement_focus_queries` 为逐站导航在用）；补 `_corpus_stale_suffix` 三分支直测。

### 26.8 监测项守卫口径与写回编码（78d98e2）

- **守卫只数可判项**：`DataFreshnessChip._toggle_item()` 最后一项守卫改 `judgeable = visible - {"corpus"}`——corpus 仅静音提示，不计入「至少一项」也不受其限制；计入它会让四个可判项经菜单依次全关（判定层随即 fail-safe 回全量，菜单显示与实际监测不一致）。
- **非 UTF-8 config.env**：写回遇 `UnicodeDecodeError`（记事本「ANSI」保存后读不出旧内容，写侧为保留注释拒绝覆盖）单独 toast「保存失败：config.env 需为 UTF-8 编码，请另存为 UTF-8 后重试」，与 OSError「保存失败，改动将不保留」分立。

### 26.9 本轮基线数字口径（2026-11-21 → 2026-12-01）

| 项 | 2026-11-21 | 2026-12-01 |
|---|---|---|
| 提交数 | 基线 | +8（`1d96a85` / `195f212` / `32cc939` / `78d98e2` / `5747bae` / `4ed102b` / `a2eee24` / `99d0d78`） |
| `poll_coordinator.py` | — | 599 行 |
| `announcement_update_coordinator.py` | 479 行 | 499 行 |
| `index_refinement_dialog.py` | — | 908 行 |
| `hero_fetch_service.py` | 96 行 | 129 行 |
| `announcement_manager.py` | 231 行 | 237 行（+6，25.4 表中 2026-11-21 列 232 为当年台账口径，git 实测 231） |
| `announcement.py` | 748 行 | 750 行 |
| `hero_fields.py` / `incremental.py` | 255 / 340 行 | 257 / 347 行 |
| 测试文件 / `test_*` 函数 | 194 / 2397 | 194 / 2431（净增 56 例，无新增文件） |

---

## 二十七、官网接口榜单导入、公告解析加固与发版门禁加固（2026-12-07 基线新增）

本节记录基线 `99d0d78`（2026-12-01）→ `a5eca65`（2026-12-07）共 4 个代码提交（`ac7ef30` / `4a614a1` / `4e86393` / `8d8bd62`；`a5eca65` 为纯测试提交，一并计入基线）的增量，与前文冲突时以本节为准。

### 27.1 官网榜单接口采集（hero_ranking.py，8d8bd62）

官网「武将胜率」专题页（`mjs.ztgame.com/act/wjsl/`）的数据源是 actapi.ztgame.com 的公开 JSON API（`/v1/mjs/GeneralMode`，无鉴权、响应信封 `{errCode, errMsg, data}`，`errCode==0` 视为成功）。`hero_ranking.py`（162 行）替代「截图 + OCR」拿到结构化榜单：

```
fetch_latest_hero_rankings()
  -> _api_get("modes") -> parse_mode_ids()      # 板块列表 → {名称: mode_id}，缺任一目标板块报错
  -> [每板块] _api_get("periods", mode_id) -> parse_default_period()   # → (default_period_id, 起止日期)
  ->         _api_get("rankings", mode_id, period_id) -> parse_boards() → _parse_entries()
  -> [{mode_name, period_id, period_range, boards: {榜单标题: 条目}}]
```

设计要点：**板块按名称匹配**（楚汉争霸/巅峰楚汉/武将放逐，不写死 mode_id——板块列表可能增删）；**期数取 `default_period_id`**（官网默认展示的最新一期，不在期数列表内即报错）；**字段不齐是常态**（dynasty/image_url 仅前三名有，只取 rank/general_name/rate）；**整批中止纪律**（errCode≠0、缺板块、缺榜、空榜、排名 <1 或重复、武将名为空、胜率榜缺 rate 或超出 0~1 任一发生即抛 `HeroRankingFetchError`，文案自带「未写入任何数据」承诺）。三段请求均经 `crawler.fetch`，复用如实 UA、robots.txt 逐 URL 校验与重试；`_field()` 类型校验单独排除 bool（int 子类）。

### 27.2 官网榜单接口导入编排（OfficialApiImportService，8d8bd62）

`src/business/official_api_import_service.py`（158 行）编排「拉取 → 名称校验 → 覆盖正式 CSV → 跨仓储联动」，与图片导入（`OfficialDataImportService`）产出**同一组 5 份正式榜单 CSV**（文件名与列头复用 `LAYOUTS`），下游零感知：

- **线程边界**：`import_latest()` 起守护线程 `_run_import`，`is_busy` 供对话框忙碌判定与关窗拦截；结果只经 `progress` / `completed` / `failed` 信号回 GUI 线程。`ValueError` / `RuntimeError` 自带可操作文案直接透出，其余未预期错误只给兜底提示。
- **先全量校验再落盘**：`build_outputs()` 把官网榜单转为与图片导入同构的 `{文件名: {columns, records}}`（胜率格式化为 xx.xx%；榜单标题与 `LAYOUTS` 输出文件按面板下标配对——面板 0 为胜率/放逐榜、面板 1 为出场榜，放逐榜两栏合写同一文件 zip 随短侧结束），随后 `HeroNameResolver.validate_output_names()` 名称门禁；任一失败不写任何文件。名称门禁错误含「存在未确认武将」时追加「请先通过『检查公告更新』同步武将数据后重试」指引。
- **词表按次加载**：`HeroNameResolver` 按次构造而非启动时快照——同一会话内经「检查公告更新」新增武将后无需重启即可过门禁。
- **逐组联动**：写盘按 2v2/巅峰赛/放逐三组逐组调 `notify_official_outputs_written(group)`——该通知以「本次输出不含巅峰赛胜率榜」判定是否标记推荐指数待重建，五份文件合并成一次调用会漏标。
- **写盘纪律与失败明示**：`_write_official_csv()` 写前快照（`snapshot_to_backups`）+ 整体序列化 + `atomic_write_text` 原子覆盖，与图片导入同纪律（图片导入侧方法为私有且该文件行数预算已满，故此处自带而非抽共享函数）；各文件即写即生效，中途 OSError 报错明示已更新与未更新文件（`PermissionError` 附加「文件可能正被其他程序占用」），重试即可补齐。

**UI 接线**：官方数据导入对话框改「图片导入 / 官网接口导入」双页签（`QTabWidget`，`_API_TAB_INDEX=1`），默认停在图片导入、原图片链路不变；官网页说明文案标注数据来源与三板块榜单清单。`_start_import()` 按页签分流：官网页 `_start_api_import()` 禁用页签 + 不定进度，完成 Toast `_format_api_summary()` 显示数据期与各板块各榜条数（单榜板块不重复榜单标题）并提示推荐指数待重建；失败弹可操作原因、页签恢复、停留本页可直接重试。忙碌时禁用页签切换，`reject()` 拦截扩展为 `image_running or api_import_service.is_busy`。服务为应用级共享单例：`AppServices.__init__` 构造并纳入 `setParent` 清单，`DialogCoordinator.open_official_data_import()` 注入对话框；信号随对话框建立/销毁连接（`finished → _disconnect_api_signals`）。数据新鲜度芯片榜单过期建议同步改「建议通过「官方数据导入」更新最新榜单」。

### 27.3 公告解析三处加固（ac7ef30 / 4a614a1）

- **常规武将名形态统一**（ac7ef30）：`STANDARD_HERO_NAME_RE = ^[\u3400-\u4dbf\u4e00-\u9fff·]{2,10}$` 统一「2-10 字中文/间隔号」口径，`NEW_HERO_LINE_RE` 同源派生并自 2-8 放宽至 2-10，新增与调整两章节共用。背景：活动/联动限定武将（「《三国》刘备」「《三国》曹操」）不在官网百科中，本地永远无法同步——`classify_hero_related()` 不再把它们计入 `matched_heroes`（避免公告常驻待更新、武将新鲜度被压黄）；`_extract_adjust_events()` 保持 `CHANGE_RE` 宽泛匹配识别**块头边界**（先收尾上一武将），名称经 `STANDARD_HERO_NAME_RE` 放行才开启武将块，非标准名块头显式置空 `current` 整块跳过——避免活动武将的技能名与修改前后描述**串位**挂到前一名常规武将名下（真实公告 269 的串位已用内存模拟实证）。全活动武将公告 matched 为空时沿用 `mark_ready_if_updated` 收口为已处理。
- **羁绊调整子块截断**（4a614a1）：官方在【武将调整】章节夹带羁绊变更时固定以「（羁绊调整）」等括号标注（兼容全/半角括号），羁绊不属于单武将技能——`BOND_ADJUST_RE` 命中时先收尾上一技能再显式置空 `current` 跳过整块，解决羁绊修改前后描述直接覆写前一名武将技能原文的问题（269 公告祝融夫人「赤黎飞刃」、285 公告司马懿被「卧龙冢虎（羁绊调整）」覆盖）。
- **单字技能名兼容**（4a614a1）：调整章节独立技能名行正则 `SKILL_NAME_LINE_RE` 改为首字须为汉字的 1-10 字中文/间隔号（排除孤立间隔号误匹配），兼容全库唯一单字技能名（司马懿「忍」），此前漏识并退化为 `skill=""` 条目。

### 27.4 精化审计分流兜底（4a614a1）

- **`hero_timeline.event_skill_names()` 公开**：原私有 `_event_skill_names()` 公开为公共函数并修复三元表达式优先级缺陷——`entry={"skill": None}` 时 `entry or ""` 恒为 dict（绕过 `or ""`），`str(None)` 被转成字面量 `"None"`；改写为 `raw = entry.get("skill") if isinstance(entry, dict) else entry` 后再 `str(raw or "").strip()`。`stamp_guide_block()` 内部调用同步改名（防误命中 "None" 的用例同步补充）。
- **`audit_service.collect_stale_curated` 分流**：技能级键不再手工从 `skills` 列表逐条提取，改消费 `event_skill_names(event)`；武将级兜底触发条件由「`skills` 列表为空」收紧为「有效技能名列表为空」。修复背景：`skills` 非空但条目全为空串/None（司马懿「忍」的原始异常事件、A 类快照属性调整事件）的变更事件此前**两头都不落**——技能级收不到可用键、武将级兜底又不触发，司马懿「忍」精化过期在知识库维护页静默漏报；现正确落入 `curated_stale_possible` 触发整将复核提示。`audit_service.py` 574 → 572 行。

### 27.5 发版脚本与打包规格加固（4e86393）

- **运行时残留清理与纯净度门禁**（release.py）：`RUNTIME_ARTIFACTS` 补齐 debug.log / mjs_rapidocr_models / screenshot_data / .rag_state.json / .rule_doc_snapshot.json 五类；新增交付目录顶层白名单断言（仅允许 `mjs_agent.exe` 与 `_internal/`），未知残留硬拦截，在 `purity_check`、`smoke_test` 收尾与 `make_zip` 前三重把关；`_internal/config` 与 `_internal/data` 的禁含状态文件建立硬拦截。
- **烟雾免责预置**：`_stage_smoke_disclaimer()` 在烟雾测试启动前预置当前版本免责声明已接受状态——src/main.py 免责声明模态框先于 MainWindow 与 `MJS_ONBOARDING_FORCE=1` 执行，非交互 22 秒 smoke 必被阻塞失败；预置纳入 try/finally 全程保护，结束后连同进程树与 `config/` 一并清理并断言顶层纯净，不在生产代码留跳过后门。
- **RAG 指纹双端校验**（对齐 3c19e7e 契约）：`verify_rag_index_consistency` 同步核验集合 `encoder_fingerprint` 与当前编码器一致并写入发版清单；`verify_rag_artifacts` 经只读 sqlite3 复核包内 `chroma.sqlite3` 指纹与包内 `model.onnx` 匹配——拦截 `--skip-build` 路径漏放旧版缺指纹或异源索引。
- **mjs_agent.spec**：config excludes 补排 `.disclaimer_state.json` / `.onboarding_state.json` / `*.tmp`；DATA_NAMES 补排 `ocr_name_pending_stats.json` / `ocr_confusion_overrides.json` / `baike_ignore.json` / `official_import_pending.json`——开发机个人状态不再随首启部署污染新用户初始环境；hiddenimports 显式声明 `windows_capture`（函数内延迟导入的原生 .pyd 必被收集）。
- **eval_gate staging**：临时 staging 补入 `data/rag_corpus` 消除 `eval_rule_faqs` 读取 retriever.blocks 时的缺语料告警；finally 清理可能新生成的 `logs/` 与变空的 `data/` 目录，`--no-smoke` 路径不再残留进 zip。

### 27.6 本轮基线数字口径（2026-12-01 → 2026-12-07）

| 项 | 2026-12-01 | 2026-12-07 |
|---|---|---|
| 提交数 | 基线 | +5（`ac7ef30` / `4a614a1` / `4e86393` / `8d8bd62` / `a5eca65`） |
| `announcement.py` | 750 行 | 764（ac7ef30）→ 772 行 |
| `audit_service.py` | 574 行 | 572 行 |
| `official_data_import_dialog.py` | — | +100 行（双页签） |
| 新增文件 | — | `hero_ranking.py`（162 行）/ `official_api_import_service.py`（158 行） |
| `char_info_cache.json` | 437 字 | 472 字 |
| 测试文件 / `test_*` 函数 | 194 / 2431 | 196 / 2469（新增 `test_hero_ranking` / `test_official_api_import_service`，扩展对话框与服务用例） |

---

## 二十八、RAG 生成链路加固、元规则分诊起草、语料有效性判定与知识库维护工作台改版（2026-12-23 基线新增）

本节记录基线 `a5eca65`（2026-12-07）→ `7bcaa6e`（2026-12-23）共 30 个提交（12-07 至 12-23，含 `f5e3779` README 与 `8ff72f2` 版本号两个非代码提交）的增量，与前文冲突时以本节为准。主调用链细节另见 `docs/call_graph/`（`call_graph_rag.md` 第七章/第十章与 2026-12-11 至 12-23 校准节）。

### 28.1 RAG 生成链路加固（a2c3a29，2026-12-11）

此前 12-07 校准未覆盖本提交，本节补记。修复「时间轴判定的过时攻略块经确定性召回路径绕过版本过滤注入 prompt」「换编码器后旧索引 mtime 不自曝」两类缺口：

- **检索器层**（`src/rag/retriever.py`）：`hero_blocks()` 过滤 `is_current="false"` 过时块（与 `search()` 默认口径一致）；`search()` 新增 `exclude_kinds` 参数——向量侧进 `build_search_where()` 的 `kind $nin`，关键词兜底走内存索引绕过了 where，故在 `_keyword_hits()` 结果上同步剔除。语义是「已由其他途径确定性拿到、注定被调用方丢弃的类型不占 top_k 槽位」。
- **注入层**（`src/scraper/ai/`）：`rag_prompt._drop_stale_skill_blocks(blocks, hero)` 注入前按当前 `heroes.json` 剔除落后技能块（块 id `hero_{id}_skill_{名}` 对不上当前技能（被删/改名）、或文本不含当前「描述/结算」，剔除记 warning）；`prompt_utils._skill_lines` 指针化判定改按**完整 `[块id]`** 精确匹配（防「忍/忍2」互为前缀时裸 id 子串误判已注入）；跨类检索传 `exclude_kinds=("hero", "classification")`；降级补注——`is_rag_enabled() and rag` 非空补卡牌体系段，`rag` 为空串（含运行时降级）补 `load_core_rules()` 核心规则摘要（卡牌体系段是它的子集，只给反而弱于无 RAG 路径）。
- **索引指纹纳入新鲜度判定**：`embedder.indexed_encoder_fingerprint(sqlite_path, collection="mjs_rag_v1")` 以只读 URI 直查 chroma.sqlite3 的 collection_metadata（PersistentClient 无只读设置，会触碰 mtime 与 WAL——UI 判定与发版门禁都要求零写盘）；`corpus_freshness.index_state` 增 `_index_fingerprint_stale`：指纹缺失（未盖章/库不可读）或不符即「待同步」，`stale_summary` 毫秒级生成前预检随之覆盖。
- **内容级语料落后审计**：`corpus_freshness.collect_stale_hero_corpus(root)` 逐技能按块 id 比对描述/结算（reason ∈ changed/missing/orphan，任一侧读取失败返回空清单不误报全缺失）；消费方为审计 `hero_corpus_stale` 条目（target 挂清单）与 `rag_audit.audit_corpus_staleness`（第 8 项，仅提示不并入 `--strict-audit` 门禁——语料落后正是重建要修的状态）。

### 28.2 元规则母本周更分诊起草（90e1fba，2026-12-16/17）

以「数据变更逐条大模型判定，仅对触及语义的变更起草」替代旧「差异行整批起草」：

```
ProposalTab._generate()（「分诊并起草」；未配 API 直接落结果条不弹询问框）
  -> RuleDocPanel._run_script(["propose_rule_changes.py"])
    ──────────────────────────────
    [子进程] propose_rule_changes.main()                     [退出码 0=成功（含平静周）/ 1=基线或数据不可读 /
                                                              3=大模型通道不可用（不写提案、不推进基线）]
      -> rule_doc_triage_service.load_baseline()             [基线优先 data/backups/triage_baseline/heroes.json，
                                                              未建立回落最新写前快照 heroes-*.json]
      -> collect_hero_changes(old, new)                      [「武将×技能」粒度：技能增删改/武将增删改名/属性调整；
                                                              evidence 携带新旧技能全文+同武将其他技能全文+属性旧值新值；
                                                              仅 last_updated 变化不计为变更]
      -> [无变更] save_baseline() -> exit 0                  [平静周不写提案、基线照常推进]
      -> build_generator() -> [无档案] exit 3
      -> draft_proposals(...)
         -> [每条] triage_change() -> generator.complete()  [判定口诀+判定规则+可落位位置+母本全文进系统提示词；
                                                              结构不合法原地重试 1 次；无响应冷却 60s 重试+放慢 30s]
         -> validate_proposal_item(item, doc_path, hero_names)  [起草期前置校验：目标章节/FAQ 存在性、重复裁定、
                                                                  表格行完整性与列数、术语重名、来源可追溯、
                                                                  禁落自动同步统计段（与 sync_rule_stats 同源漂移守护）]
         -> [单条失败] type=triage_failed 占位，绝不伪装成 none
      -> write_proposal() -> CP-*.json（含 triage 汇总段）+ CP-*.md
      -> save_baseline()                                     [仅默认模式推进；回放/自定义输出目录不推进]
    ──────────────────────────────
```

配套：`apply_rule_proposal` 合入前先跑 `audit --strict`（母本存在既有问题如数据段漂移时 exit 2 拦截，指引先在「数据段差异」页签同步）；`NON_MERGE_TYPES`（none/revise_manual/triage_failed）条目即使误标通过也不落文档；收尾失败 exit 5（文档已合入、批次不可再合入，不崩防被误报「已回滚」）；`list_proposals` 增 `pending`（按条目精确计数，修复「待处理 -1」）与 `merged`（`.json.merged` 标记沉底）字段；审计增 `rule_doc_triage_backlog` 条目置于横幅首位（「N 条武将数据变更未分诊（M 条疑似机制）」+「去分诊」直达提案工作台）；仓库根新增 `start.bat`（`chcp 65001` 切 UTF-8 代码页、myenv 解释器缺失回退 PATH、入口仍 `python -m src.main`）。`src/business/rag/source_data_lexicon.py` 沉淀机制关键词与字段中文标签供 `diff_source_data` 与分诊链路共用同一口径。

### 28.3 语料有效性人工判定（fc632f7，2026-12-17/18）

武将攻略/配队语料对照官方调整逐条确认仍有效或判失效——**失效块从 RAG 注入排除、语料正文原地保留可随时翻案**：

- **数据面**（`src/business/rag/corpus_validity_service.py`，纯函数无 Qt，`_VALIDITY_LOCK` 进程内互斥）：`load_validity()` 运行时推导待判定（不落盘）/已确认有效/已失效三态并装配判定证据（逐次官方调整的日期·类型·公告标题与技能前后文本）；`judge_units()` 读-改-写全程持锁、`_load_targets` 全部文件读完并核对块都在才写（判定页打开期间语料被重建则整体中止绝不写一半）、写前快照、原子落盘，返回检索版本戳变化数——仅失效/翻案才触发索引重建询问，写盘后 `_reset_retriever_cache() -> rag_prompt.reset_retriever()` 作废进程内 Retriever 单例。
- **时间轴判定原语**（`src/data/hero_timeline.py`，见第二十七章后新增 §13.5）：`adjustments_after`（排除登场「新增」与措辞级）、`is_wording_only` / `split_wording_only`（每个技能都有前后文本且只差标点空白才算；数字旁 `-` `%` 保留）、`guide_content_md5` / `combo_content_md5` / `bound_validity` / `block_validity`（判定绑 `content_md5`，文本变化自动作废）、`stamp_validity`（invalid → `is_current="false"` 失效终态）、`stamp_combo_block`（组合判定沿用）；`stamp_guide_block` 增 `prev_validity`——**人工判定优先于自动过时**（基线取 `max(as_of, reviewed_at)`），`build_guide_corpus` / `build_combo_corpus` 接线沿用。
- **判定页**（`corpus_validity_dialog` + `validity_list_pane` / `validity_detail_pane` / `validity_hero_pane` / `validity_evidence_view` + `validity_vocab`）：清单搜索/武将/状态筛选、按武将归并（一名武将一行、调整证据只看一次，可整将判有效）、详情区官方调整前后字符级差异、判失效二次确认、判定后自动跳下一条待判定；左栏「武将攻略」「组合语料」与审计「去判定」共用入口。
- **审计条目**：`guide_validity_pending` / `combo_validity_pending` 两类待判定条目，统计走 `pending_validity` 纯函数——审计只装配不推导。

### 28.4 知识库维护「补反馈与闭环」（b10e546 / be2638f，2026-12-19）

- **脚本结束信号**：`maintain_rag.main()` 改返回退出码（0 成功 / 1 有任务失败或 `--strict-audit` 中止 / 2 语料成功但索引重建失败——此前失败也返回 0，合入与周更脚本据此才判得出失败）；`apply_rule_proposal` 补 3=回滚写入失败、4=已合入但语料重建失败（变更记录与 `.merged` 标记改在语料重建之前落盘）；UI 侧 `MaintenanceTaskState.outcome_for(code)` 把退出码翻成「成功 ✔ / 完成需留意 ⚠ / 失败 ✘ / 已取消 ⊘」四类结局——「取消」不占退出码，由 UI 的 `cancel_requested` 推导。
- **索引「未完成」保护**：新增 `src/rag/index_build_marker.py`——`mark_building()` 先于任何写入动作（全量与增量同规），中断残留标记让 `corpus_freshness.index_state()` 判「未完成」、`Retriever.collection` 经 `building_since()` 拒绝服务、生成路径降级为无 RAG；残留标记只能靠成功重建清除。
- **任务状态中枢与跨页反馈**：`maintenance_task_state.py`（进度认脚本现有阶段行/计数行、日志头部进度与已用时、取消确认与善后如实说明「停在哪」）+ 状态栏「知识库」任务胶囊（`status_chips.set_maintenance_state`，只给长任务，秒级检查/同步/合入不占）+ 页面级结果条 `script_result_bar.py`（`action_key` 按意图分类，「立即同步」/「打开 API 配置」等下一步按钮直达；预判没跑成的配置入口不被 `refresh` 冲掉，e3ce53a）。
- **提案审阅窗口**：`proposal_confirm_dialog` 重写为单窗口左右分栏（证据三页签 / 决定区含改判与理由滚动区），连续审阅后续待确认条目；`proposal_evidence.py` 增差异对比与文档上下文构建。
- **待办角标**：`maintenance_todo_badges.py` 换算左栏 11 项角标与状态摘要；数据源不可读类条目定 error 级标红。

### 28.5 本周待办条、页内工作区与索引精化交互（6d61f88 / 40aa67f / 2caeed2 / 3140a37 / 4e2146b / 77182f2，2026-12-14 至 12-20）

- **本周待办条**（`weekly_todo_banner.py`）：审计横幅升格为按处理次序排列的六步待办——① 数据源维护 → ② 重建语料 → ③ 有效性判定 → ④ 索引精化 → ⑤ 元规则母本 → ⑥ 同步向量索引；默认收成一行只说下一步（`todo_headline`），展开为三列清单（步骤列固定 112px、说明列只留条目首分句、右缘至多一个动作按钮），「展开全部 / 收起」是标题行右端同一个按钮；任务期间整条禁用；路由见 `call_graph_ui.md` 2026-12-23 校准节。
- **页内工作区**（`maintenance_workbench_host.py`）：索引精化与有效性判定不再是全屏模态——懒加载单例承载进右侧工作区，**放得下才页内（`_fits`），放不下以独立窗口打开且与主窗口同位同大小**（最大化跟随），两形态同一实例筛选不丢；**索引精化自 4e2146b 起只开独立窗口**（`WINDOW_ONLY_KEYS`），放大/还原按钮只对有效性判定出现；页容器「滚动区 + 无布局承载件」防 `heightForWidth` 顶高、`_fit` 每次铺开 `move(0,0)` 钉回原点；语料目录监听（QFileSystemWatcher + 300ms 去抖 + mtime 快照）取代关闭时一次性重建询问——写盘即触发「立即同步」结果条。
- **索引精化交互**：新增「待复核」范围（`RefinementSession.set_review_hits` / `is_stale` / `review_blocks`，77182f2；`show_review(level)` 供「去复核」在已打开页面定位）；单块建议脏确认 + `_suggest_start_texts` 在途输入快照保护；「确认仍有效」主次切换（`RefinementEditorPane.set_confirm_primary`，最右即下一步）；面板内「重建语料」按钮注入五个维护对象操作行；文档状态页中性初始态；疑难登记单表单 `PendingAddDialog`。

### 28.6 主窗口关闭前确认与 12-21/22 修复批（cc5f1ee / 8a2bc43 / 949a509 / f5ca737 / f3965be / 5a65882 / 6b6f1ab / 5bbd06f / 978616b / e3ce53a / 3887f8a / 17744e5）

- **主窗口关闭确认链**：`MainWindow.closeEvent` → `RagMaintenancePanel.confirm_close()`——不可取消的任务（写母本合入/应用差异）拒绝关闭；可取消任务确认后 `_abort_run()` 并泵事件循环等进程树退出至多 3 秒；精化页未保存修改/在途建议确认后经 `MaintenanceWorkbenchHost.shutdown() -> release_suggestions()` 中止线程（f3965be：建议线程随窗口销毁会进程崩溃）；武将分类页未保存/归类在途同样先问（12-22 补）。
- **索引重建让路**（8a2bc43）：新增 `src/business/rag/retriever_lifecycle.py`——重建类任务启动前 `suspend_retrieval_for_rebuild()`（`retriever.release_index_client()` 置 rebuilding + epoch+1 并关闭登记客户端），收尾无论成败 `resume_retrieval_after_rebuild()`（确有让路才 `rag_prompt.reset_retriever()`）；修复「应用内检索过之后重建向量索引必然失败」（本进程占着索引连接，子进程 `shutil.rmtree` 删不掉）。`Retriever.collection` 建连三重校验（构建标记拒绝服务 / epoch 变更弃旧集合 / rebuilding 抛 RuntimeError 暂停检索）；`indexer.build_index` 的 `mark_building()` 改为先于任何写入动作。
- **其余修复**：预判末次失败不白等冷却（e3ce53a，通道不可用报告约 4.5 分钟 → 约 2.5 分钟）；写前快照同名不再覆盖（e3ce53a，`snapshot_to_backups` 撞名微秒顺延——Windows 时钟粒度约 1ms，同毫秒连拍此前会静默覆盖丢前一份）；精化页清单被筛空不清空未保存修改（3887f8a）、自写盘不整页重建（5bbd06f）、保存全部失败保留当前块编辑（978616b）、取消精化计入进度分母（978616b）、卡牌时效命中补 `level` 键（17744e5，「去复核」打不开与保存写错块修复）、独立窗口先确认未保存修改再中止在途建议（5a65882）、主窗口退出前取消并等待在途建议线程（f3965be）；`rag_curated` 旧语料读不出拒绝覆盖（f5ca737）；`heroes.json` 畸形逐条容错不塌缩审计（f5ca737）；`script_runner` 启动失败原因进界面日志（e3ce53a）；元规则快照原子写（978616b）；提案工作台待处理数即时更新、驳回判定失败条目不再清空类型（6b6f1ab）；母本已写入后的收尾失败 exit 5 不再被报成「已回滚」（949a509）。

### 28.7 实战配队导入「按武将导入」页签（7bcaa6e，2026-12-23）

`CombosImportDialog` 分「全量导入」（默认，本地有源中无会被移除）/「按武将导入」（不删除任何已有配队）双页签，源文件行在页签外共用；按武将页签复用 `BaseHeroSelectDialog` 选人、已选标签可移除、未选置灰禁用「执行导入」。业务语义（`combo_import_service.run_import(..., hero_ids=...)`）：命中判定在别名归一后按 `hero_set ∩ (id1, id2)`，任一端命中才参与校验与合并（未命中既不合并也不进报告）；**只增改不删除**——`removed_stale` 清理仅在全量导入执行，未参与合并的既有导入记录经 `get_combo` 原样放回（含指定武将本地有、源中已不存在的配队）；报告增 `matched` / `hero_hits`（每武将命中数）；空列表与未知 ID 抛 ValueError（防静默判成未命中）；写盘前快照与加载 error 完整性守卫延续。UI 链与报告渲染见 `call_graph_ui.md` / `call_graph_business.md` 2026-12-23 校准节。

### 28.8 本轮基线数字口径（2026-12-07 → 2026-12-23）

| 项 | 2026-12-07 | 2026-12-23 |
|---|---|---|
| 提交数 | 基线 | +30（含 `f5e3779` README、`8ff72f2` 版本号两个非代码提交） |
| 测试文件 / `test_*` 函数 | 196 / 2469 | 226 / 2894 |
| `src` 规模 | 302 py / 64226 行 | 328 py / 约 71639 行 |
| `VERSION` | 1.2.1 | 1.3.0（`8ff72f2`） |
| 新增源码文件 | — | `rule_doc_triage_service.py`（282 行）/ `corpus_validity_service.py`（474）/ `validity_prejudge_service.py`（293）/ `source_data_lexicon.py`（35）/ `retriever_lifecycle.py`（32）/ `index_build_marker.py`（58）/ `prejudge_validity.py`（156）/ `maintenance_task_state.py` / `maintenance_todo_badges.py` / `maintenance_workbench_host.py`（389）/ `maintenance_workspace.py` / `weekly_todo_banner.py`（220）/ `script_result_bar.py` / `corpus_meta_viewer.py` / `corpus_validity_dialog.py` 与判定 pane 四件 / `refinement_list_pane` / `refinement_editor_pane` / `refinement_vocab` / `rule_doc/`（`proposal_confirm_dialog` / `proposal_evidence` / `pending_add_dialog` / `script_feedback`）；仓库根 `start.bat` |
| 架构棘轮要点 | `rag_maintenance_panel` 645 | `rag_maintenance_panel` 749、`index_refinement_dialog` 1003、`main_window` 651、`audit_service` 650、`rule_doc_panel` 392（详见 `tests/test_architecture.py` `FILE_LINE_BUDGETS` 与 `docs/代码规模台账.md`） |

---

## 二十九、维护交互体验三项与提案重复合入防护、检索诊断补课（2026-12-23 基线新增）

自 `7bcaa6e`（2026-12-23 早）以来共 2 个提交（`cfe06a4` 18:52 与 `cfa4453` 19:56），全部落在知识库维护（RAG）域；无新增源码文件。

### 29.1 禁用态可见（cfe06a4）

- **角色按钮禁用态配色**（`src/ui/shared/style.py` 1286 → 1318 行）：带 `uiRole`（primary/secondary/danger/ghost）的按钮此前置灰后仍按角色配色渲染——角色规则优先级高于写在之前的基础 `:disabled` 规则，与可用态无从区分（`module_rag.md` 上一版「已知遗留」问题）。新增四类角色各自的 `:disabled` 规则：实心角色（primary/secondary/danger）沿用基础禁用态三项配色，ghost 保持无边框只把文字调淡；**规则须排在各角色 `:hover / :pressed / :checked` 之后**（优先级相同、后写的生效），否则置灰后被状态规则盖回角色配色。守护测试：`test_style.py` 新增禁用态规则顺序断言与离屏渲染用例。
- **左栏行禁用置灰与光标**（`src/ui/maintenance/maintenance_workspace.py` 438 → 445 行）：维护任务进行中左栏整体 `setEnabled(False)` 时，行名（`QLabel#maintenanceItemName`）新增 `:disabled` 规则置灰（选中行的主色与加粗一并让位；状态点与状态词保留色调——任务期间仍要靠它们看语料状态）；`_NavItem.changeEvent()` 捕 `QEvent.Type.EnabledChange`，禁用时手形光标换回箭头（父级整体禁用时子控件同收 EnabledChange，配色随样式表自动刷新）。

### 29.2 数据段差异页去三处卡点（cfe06a4，`rule_doc/diff_tab.py` 326 → 420 行）

- **类型筛选与全选/全不选**：统计行加类型下拉（`_KIND_FILTERS`：全部类型 / 仅全自动 / 仅候选 / 仅校验点），`_apply_kind_filter()` 只藏行（`setRowHidden`）不改勾选——统计与「应用已确认差异（N）」仍按整表计；「全选 / 全不选」（`_set_all_checked`）只作用于筛选后可见且可勾选的行（checkpoint 行勾选天然不可改），无可操作的行时相应按钮置灰（`_refresh_summary` 统计可见可勾行的 on/off）。
- **详情弹窗「打开文档」**：`DiffDetailDialog._open_doc()` 用 `QDesktopServices.openUrl(QUrl.fromLocalFile(...))` 以系统默认程序打开规则母本——校验点没有建议值，核对后只能手改文档；系统未关联 .md 时 `openUrl` 返回 False，提示里给出文档路径。按钮仅在文档文件存在时可用。
- **刷新保留编辑**：`apply_diff_result()` 重建前 `_collect_edits()` 按行身份 `_edit_key` =（段, 行号, 类型, old 快照）记下各行的（勾选, 确认值），重建后认回——「刷新状态」不再丢弃用户输入，`RuleDocPanel.refresh_all()` 相应删除「刷新后将被丢弃」确认框分支（398 行复测）。两个语义细节：确认值仍等于建议值的记空串（重建时取新建议值，而不是把旧建议当成用户输入还原）；old 变了说明文档那一行已被改写，旧确认值对不上，按新差异给默认值。
- **校验一次报全**：`_collect_confirmed_rows()` 此前遇第一条校验失败就 `QMessageBox.warning` 中断（改一处才发现下一处），现收集全部出错行一次报出；报错前恢复「全部类型」筛选并 `selectRow` + `scrollToItem` 定位到第一条出错行；行号改用文档行号（`d["line_no"] + 1`）与表格「行号」列一致（此前用表格行号）。

### 29.3 批量 LLM 建议失败可定位重试（cfe06a4）

- `RefinementSession`（303 行）行状态新增 `failed`：`note_failed(block)` 把批量建议没出结果的块置 failed，`failed_blocks()` 按清单顺序取回建议失败、仍在待精化池的块；行状态文案与颜色映射（`refinement_vocab.py`）增 `failed` →「✕ 建议失败」红色。
- `index_refinement_dialog.py`（行数预算 1015 → 1029 带理由上调）：`_on_suggest_result` 批量失败分支不再 `QMessageBox.warning` 逐块弹窗，改 `note_failed` 记账 + 刷新行状态；`_suggest_all(blocks=None)` 参数化——省略时覆盖全部待精化块，「重试失败项」传 `self._session.failed_blocks()` 只重跑失败块；批量行新增「重试失败项（N）」按钮（`refinement_list_pane.py`，仅在清单里有失败块时出现，批量运行中禁用），按钮文案与显隐统一在 `_update_overview_buttons` 按 `failed_blocks()` 刷新。
- `_finish_suggest_all` 失败汇总由模态框改为页内提示条（`show_toast` warning 4000ms：「成功 X 块，失败 N 块（清单中标「建议失败」，可点「重试失败项」）」），全部成功也提示「已为 N 块生成建议」——失败块已在清单标出，不用对着弹窗里的名字逐个找。

### 29.4 提案重复合入防护（cfa4453，`apply_rule_proposal.py` 396 → 442 行）

- **缺陷形态**：此前合入留痕只有整批 `.merged` 副本而合入器不读它——先合 3 条、再通过几条合第二次时，前 3 条会再写一遍（追加类再写就是重复行，文档校验查不出来）。
- **三层防护**：① `apply_proposal()` 跳过带 `merged_at` 的条目，返回值扩为 `(new_text, applied, present, errors)`——applied 是本次写入文档的条目，present 是内容早已在文档里、无需再写的条目；② 追加前查重：FAQ 按裁定列（`_faq_ruling()` 解析表格第 2 列比对裁定文本）、表格行按整行、小节按标题行，同文已在文档里记 `present` 不再追加；原位修订的目标行已是新内容时同样记 `present`，不再报「找不到原行」「未产生任何修改」；③ 全部条目都已在母本里时（同文草案、标记机制上线前合入过的批次）母本一字不动、不跑校验与语料重建，只补条目与整批「已合入」标记，退出 0 并输出「无需写入：N 条已在文档中」——标记写失败仍 exit 1（母本未动如实报因）。
- `archive_proposal(proposal_path, merged_ids)`：条目原位记 `merged_at`（`atomic_write_json`）并另存 `.merged` 整批副本；正常合入时 `applied + present` 一并标记。退出码 0 语义扩为「已合入（含无需写入）」。
- **提案工作台**（`proposal_tab.py` 359 → 367 行）：条目状态列按 `merged_at` 回显「已合入」、汇总条追加「· 已合入 N」且已合入不计入待确认/已确认/已驳回三态统计；`_sync_apply_button()` 与合入器同口径（approved/revised、非 `NON_MERGE_TYPES`、且未合入过）计数——合入完成后按钮回到（0）并禁用；合入确认框说明改「已合入的条目不会重复写入，本次只合入新通过的条目」。结果条（`script_feedback.py` 146 → 192 行）新增「无需写入」结局（`_NOOP_RE`）与正常合入附注「另有 N 条已在文档中，未重复写入」（`_SKIPPED_RE`）。
- `rule_doc_service.list_proposals()` 的 `approved` 计数排除已合入条目（下拉与待办角标口径一致）。

### 29.5 检索诊断补课（cfa4453，`retrieval_diagnostic_dialog.py` 880×560 → 1180×640）

- **武将过滤框**：`parse_heroes()`（模块级函数）把过滤框文本按顿号/逗号/空白分隔、去重保序，`_run_query()` 传 `DiagnosticWorker(heroes=…)` 走检索的 heroes 硬过滤——服务层此前已支持但界面无入口；`diagnose()` 返回新增 `known_heroes`（语料全部武将名，从已加载语料块收集，不额外读盘），按语料里没有的武将名过滤时状态栏点明「按这些名字过滤不会命中任何块」。
- **候选表 9 列 → 11 列**：新增「正文」列——`Retriever._trace_append()` 逐候选带 `text` 语料正文（trace 字段契约同步加 `text`），表格单行预览、悬停 tooltip 看保留换行的全文；新增「对照」列——`compare_runs()` 对照同一条件（查询+top_k+武将过滤）的上一次结果，标出新增 / 丢失 / 保留与丢弃之间的转变（着色：变成保留绿、不再保留红、丢弃原因之间变化黄），上次保留而本次没有的块补灰色「丢失」行在表尾（否则「保留块变少」在表里无从看到），`summarize_comparison()` 状态栏汇总「保留块 +a · −b · 去向变化 n 处」。基线存模块级 `_LAST_RUNS`（dict，程序运行期间保留、关对话框不丢——重建语料/索引要几分钟且期间诊断不可用，「重建前后各跑一次」必然跨一次对话框开关）；条件不同不对照。调用链更新见 `call_graph_rag.md` §12.1 与第十一章函数表。

### 29.6 本轮基线数字口径（2026-12-23 早 → 2026-12-23 晚）

| 项 | 2026-12-23 早（`7bcaa6e`） | 2026-12-23 晚（`cfa4453`） |
|---|---|---|
| 提交数 | 基线 | +2（`cfe06a4` / `cfa4453`） |
| 测试文件 / `test_*` 函数 | 216 / 2894（旧文件数口径未注明） | 215 / 2919（可复现口径：`find tests -name 'test_*.py'` + `grep -c 'def test_'`；净增 25 例，3 条刷新确认用例改写为不弹确认） |
| `src` 规模 | 328 py / 约 71639 行 | 328 py / 71972 行 |
| 架构棘轮要点 | `index_refinement_dialog` 1003、`rule_doc_panel` 392 | `index_refinement_dialog` 1029（带理由上调）、`rule_doc_panel` 398、`maintenance_workspace` 445、`refinement_session` 303、`diff_tab` 420、`proposal_tab` 367、`script_feedback` 192、`apply_rule_proposal` 442、`retrieval_diagnostic_dialog` 267 |
| 新增配置键 / env 键元表 | 39 键 | 无变化 |
