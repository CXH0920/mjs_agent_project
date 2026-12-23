# 模块：UI 界面层

> 对应目录：`src/ui/`
> 职责：PySide6 桌面用户界面，包含主窗口、武将浏览器、推荐面板、对局攻略页面和各种对话框
> 文档日期：2026-12-23（基线 `7bcaa6e`）

---

## 一、模块职责

本模块是用户与程序交互的**门户**，提供完整的桌面应用界面：

- **主窗口** — 左侧工作区导航、顶部上下文栏、兼容菜单和底部状态栏（模拟器 / OCR 轮询 / 数据新鲜度三枚常驻胶囊），协调所有业务服务的信号连接；默认尺寸为 1100×760px
- **武将浏览器** — 武将列表搜索/筛选、详情查看、攻略展示、武将/攻略编辑
- **选将推荐** — 固定 2 列 × 4 行推荐卡片、OCR 导入、相性/胜率与异常状态展示
- **对局攻略** — 42/58 阵容核对与临场攻略工作台
- **对话框体系** — 武将选择、配置编辑、后端选择、进度显示等
- **全局样式** — 集中管理视觉 Token、控件语义角色和渐进迁移兼容层

---

## 二、文件结构

```
src/ui/
├── __init__.py
├── app/                        # 应用外壳、组合根与全局轮询编排
│   ├── main_window.py          # 主窗口（菜单栏/Tab/状态栏 + 协调器信号接线）
│   ├── dialog_coordinator.py   # 主窗口对话框/采集入口编排（10 个对话框 + 3 个采集入口）
│   ├── menu_builder.py         # 菜单动作创建与菜单栏装配（纯构建函数）
│   ├── shell_widgets.py        # NavigationRail 左侧导航外壳组件
│   ├── poll_coordinator.py     # 轮询后台编排、结果过滤、闲置暂停判定与状态提交（含帧静止整拍跳过、冷却期探测路由——连续 2 拍拒识才解除冷却）
│   ├── frame_fingerprint.py    # 轮询闲置检测的整帧指纹（降采样灰度 + MAD 判等）
│   ├── app_services.py         # 协作对象组合根（可无头构造，一次挂载 QObject 父子与窗口引用）
│   ├── status_chips.py         # 模拟器 ADB / OCR 轮询常驻胶囊 + 知识库长任务胶囊（任务中才出现）
│   ├── data_freshness_chip.py  # 数据新鲜度常驻胶囊（四类数据健康度聚合，点击弹详情菜单；语料状态可点跳转行）
│   ├── progress_reporter.py    # 状态栏全局消息文本与业务进度条（统一渲染出口）
│   ├── announcement_update_coordinator.py # 公告管线与武将更新阶段机协调器（含横幅关闭状态指纹与按实际落盘武将的精确消费）
│   ├── disclaimer_dialog.py    # 免责声明对话框（637102b 合规化改造）
│   ├── app_icon.py             # 应用图标加载、缓存与窗口图标维护
│   ├── onboarding_dialog.py    # 首启向导：三段一页式体检（环境自检 → 模拟器连接 → 试识别）
│   └── onboarding_fixes.py     # doctor 修复文案 → 首启向导动作映射（frozen 语境改写）
├── library/                    # 资料库：武将浏览、编辑、卡牌与武将获取
│   ├── hero_browser.py
│   ├── hero_detail_views.py
│   ├── hero_edit_dialog.py
│   ├── hero_relation_select_dialog.py
│   ├── guide_edit_dialog.py
│   ├── synergy_edit_dialog.py
│   ├── fetch_dialog.py
│   ├── card_management_panel.py
│   ├── combo_edit_dialog.py           # 实战配队新增/编辑表单
│   └── combo_management_dialog.py     # 实战配队全量列表 + 增删改
├── recommendation/             # 选将推荐页面与推荐卡片
│   ├── recommendation_panel.py
│   ├── combo_strip.py              # 实战配队横条（chip 流/管理入口/详情；评级经信号回传宿主）
│   └── hero_card_widget.py
├── match/                      # 对局攻略页面、分析视图和阵容状态
│   ├── match_guide_panel.py
│   ├── match_analysis_view.py
│   ├── match_lineup_state.py
│   ├── peak_select_panel.py    # 巅峰赛（2v2）选将工作台：实时识别 + 候选卡片 + 实战配队
│   └── peak_hero_card.py       # 巅峰赛候选武将卡片（复用对局攻略阵容卡 objectName 样式）
├── generation/                 # AI 攻略/相性生成流程及专用对话框
│   ├── ai_generation_workflow.py   # 生成流程编排（含 RAG 语料欠账毫秒级预检与知情提示，1acaa76）
│   ├── backend_choose_dialog.py
│   ├── guide_fetch_dialog.py
│   ├── guide_progress_dialog.py    # 生成进度对话框（语料欠账常驻黄字知情提示，1acaa76）
│   ├── synergy_pair_dialog.py
│   ├── synergy_refresh_dialog.py    # 落后相性刷新配对清单勾选
│   ├── synergy_single_dialog.py
│   └── synergy_combos_dialog.py    # 实战配队批量生成配对清单筛选
├── configuration/              # 应用、势力与模拟器配置
│   ├── settings_dialog.py
│   ├── faction_color_dialog.py
│   ├── emulator_config_dialog.py
│   ├── emulator_device_page.py         # 模拟器配置·设备与连接页（信号接线与控件状态；
│   │                               #   2026-10-25 起连接类别单选「模拟器 / 官方 PC 客户端」双形态）
│   ├── emulator_recognition_page.py    # 模拟器配置·识别与自动化页（模板/ROI/轮询参数）
│   ├── emulator_config_sections.py     # 配置区块组装（品牌行五家下拉 + 特性 ⓘ 悬停提示 + ADB 区块）
│   ├── roi_selector.py
│   └── whitelist_config_dialog.py     # 白名单配置对话框（错法观察清单 + 用户层白名单维护）
├── data_admin/                 # 数据维护、官方榜单导入与公告更新
│   ├── data_management_dialog.py
│   ├── official_data_import_dialog.py
│   ├── combos_import_dialog.py         # 实战配队导入对话框（全量 / 按武将双页签）
│   ├── official_import_review_dialog.py # 官方榜单导入待复核数据审查
│   ├── hero_update_confirm_dialog.py   # 公告更新武将确认对话框（所见即所得勾选采集 + official_ok 降级提示条）
│   ├── card_sync_dialog.py             # 卡牌百科变更捕获与同步确认
│   ├── ignoreable_diff_list.py         # 两对话框共用的忽略/详情/选中联动骨架（P0-2 收口，
│   │                                      偏移语义为钩子：hero 忽略需 content_hash、无服务隐藏入口）
│   ├── baike_ignore_manager_dialog.py  # 百科忽略名单管理对话框
│   ├── announcement_dialog.py
│   └── backup_restore_dialog.py        # 备份恢复入口：data/backups 快照浏览、预览与一键恢复
├── shared/                     # 跨功能控件、展示与样式
│   ├── master_detail.py        # MasterDetailPane 主从列表骨架（列表窗格 + 滚动详情区）
│   ├── capture_lock.py         # CaptureRequestLock 截图/文件导入单飞锁 + CaptureSource 枚举
│   ├── capture_flow.py         # CaptureRequestFlow 捕获请求生命周期（锁 + 忙碌控件 + 状态记忆，G5 4.4b）
│   ├── combo_detail.py         # 实战配队详情对话框（选将推荐与巅峰赛共用）
│   ├── widgets.py              # DoubleClickLabel、PageHeader、PageActionBar、EmptyState 等共享控件
│   ├── persist.py              # run_edit_dialog 模态编辑对话框标准保存循环
│   ├── hero_dialogs.py         # HeroSkillDialog
│   ├── chinese_translator.py   # Qt 标准控件中文翻译 + QMessageBox 详情按钮过滤器（自 ui/app 下沉，破包级环）
│   ├── faction_colors.py       # 势力配色读取、兜底和缓存
│   ├── portrait.py             # 头像路径两级回退 find_portrait_path + load_portrait LRU 缓存
│   ├── hero_select_dialog.py   # 武将选择对话框基类
│   ├── checkable_combo.py      # 势力多选筛选控件
│   ├── guide_detail_dialog.py  # 攻略详情与 Markdown 阅读
│   ├── markdown_renderer.py    # 安全 Markdown 渲染
│   └── style.py                # 视觉 Token、全局 QSS 与动态语义属性
```

`src/ui/maintenance/` 整目录（知识库维护工作台、索引精化对话框、元规则面板与卡牌点数/装备属性两个数据源面板）已迁至 [`./module_rag.md`](./module_rag.md)。

### 2.1 UI 设计系统基础

`src.ui.shared.style` 集中定义颜色、字号、间距、圆角、控件高度和图标尺寸。按钮通过 `uiRole` 动态属性区分 `primary`、`secondary`、`ghost`、`danger`；展示状态通过 `tone` 区分 `neutral`、`info`、`success`、`warning`、`danger`。`set_ui_role()` 和 `set_tone()` 会在运行时刷新 QSS，适用于状态变化后的即时反馈。资料库二级页签（librarySectionTabs）与页面内分区页签（sectionTabs）共用的四条下划线页签 QSS 规则（pane / tab / :hover:!selected / :selected）由 `_section_tabs_qss(object_name)` 参数化生成（b5e8e4f），等价性由 `tests/test_style.py` 锁定。角色按钮（primary/secondary/danger/ghost）各自有 `:disabled` 配色规则，且**须排在各角色的 `:hover / :pressed / :checked` 之后**——角色规则优先级高于写在之前的基础 `:disabled`，后写的才能在置灰时压过状态规则（2026-12-23 补齐，此前禁用的主按钮外观与可用态一致；守护测试含规则顺序断言与离屏渲染）。

`src.ui.shared.widgets` 提供 `PageHeader`、`PageActionBar`、`EmptyState`、`StatusBadge`、`NoticeBanner`、`DialogFooter`、`ToastOverlay` 和 `show_toast()`；`ScriptRunner` 由 UI 层直连 `src.business.execution.script_runner` 使用（原 #A3 迁移期的 widgets 再导出已移除）。这些组件只负责稳定的布局与语义属性，不持有业务服务，也不读写数据。`DialogFooter.set_busy()` 统一提交中的按钮禁用与文案恢复；同一父窗口复用一个 Toast 并重置隐藏计时器。`PageActionBar` 已用于选将推荐和对局攻略，避免在应用外壳标题下重复页面标题。`close_after_toast()` 用于三个配置对话框（模拟器 / API / 数据管理）的保存成功路径，先弹 Toast 再延迟关闭，避免立即关闭丢失提示；延迟到点先经 `shiboken6.isValid` 判活（与 checkable_combo 弹层同款守卫），对话框在延迟窗口内被销毁时跳过关闭不触碰已亡对象。

跨功能骨架与业务循环也已收敛到 `src.ui.shared`：

- **`MasterDetailPane`** — 主从列表骨架。以 QSplitter 承载可选计数标签的左列表窗格（默认 220–360px、`sizes=(280, 720)`）与右侧 `widgetResizable` 无边框滚动详情区，所有 `objectName`、窗格宽度、分割尺寸、详情边距与滚动条策略均可参数化。子控件经 `list_pane` / `count_label` / `list` / `detail_scroll` / `detail` / `detail_layout` 六个属性解包给调用方自行接线；`with_count_label=False` 关闭计数标签供已有外部计数条的面板复用。`card_management_panel.py`、`special_cards_panel.py` 与 `hero_classification_panel.py`（经 `classification/category_tab.py`、`classification/hero_tab.py`）统一接入。
- **`CaptureRequestLock` / `CaptureSource`** — 截图/文件导入的单飞锁。`CaptureSource` 枚举合法来源（`ADB_RECOGNIZE` / `ADB_SAVE` / `FILE`），`begin(source)` 锁定新请求，已有在途时返回 False，回调侧 `finish()` 释放锁并回传刚完成的来源；无锁回调（重复触发或另一请求先释放）返回 None 由调用方直接忽略。选将推荐与对局攻略两个面板共享同一 `CaptureService`，各自持一个锁避免上一项回调覆盖下一项。
- **`run_edit_dialog()`** — 模态编辑 → 确认后保存 → 失败重试的标准循环。业务性失败（`OSError` / `ValueError` / `ValidationError`）可重试，`attempts=None` 表示维持重试；非预期异常留完整堆栈后退出循环不重试。每次失败都写日志，成功后按 `success_message` 弹 Toast。武将/攻略/相性/专属牌/分类等面板统一走此入口。

阶段六新增常驻状态与服务装配的收敛点（1f9417b 进一步拆分）：

- **`AppServices`** — `MainWindow` 的协作对象组合根。构造 `DataFacade` / 三个 Fetch 服务 / `AiGenerationWorkflow` / `CaptureService` / `OcrService` / `PollCoordinator` / `AnnouncementManager` / `AnnouncementService` / `CardRepository` / `CardSyncService` / `WinRatesProvider` / `PeakWinRatesProvider` / `PeakPickRanksProvider` / `CardPointsRepository`，并在 `attach(parent)` 中一次性挂载 QObject 父子与 `AiGenerationWorkflow.set_window(parent)`（组合根无头构造时窗口引用为 None，只 `setParent` 会漏弹窗归属）。`MainWindow.__init__` 从 `_services` 解包到 `_fetch_service` / `_guide_service` / `_capture_service` 等惯用属性，其余接线/建 UI 代码零感知；`__new__` 式测试与属性替换依赖普通实例属性，刻意不做 property 委托。
- **`StatusChips`** — 底部状态栏的常驻胶囊（模拟器 ADB / OCR 轮询），自足组件点击默认发出 `emulator_config_requested` 由主窗口连到 `_open_emulator_config`，轮询处于 `idle_paused` 时点击改为发出 `poll_resume_requested` 恢复轮询。胶囊文案/色/背景由内部 `_EMULATOR_STYLES` / `_POLL_STYLES` 常量表驱动，`set_emulator_state()` 与 `set_poll_state()` 在业务回调中渲染。第三枚是**知识库长任务胶囊**（2026-12-19）：平时隐藏不占位，`set_maintenance_state(state, text)` 由主窗口把知识库维护面板的 `task_state_changed` 桥接过来——`running` 蓝（任务名 + 计时；只有语料重建 / 重建向量索引 / 分诊起草这类长任务进行中才上报，秒级的检查 / 同步 / 合入不占胶囊）、`failed` 红（任何任务失败都上报，保留到点击或下次任务开始）、其余隐藏；点击发出 `maintenance_clicked`（主窗口连到 `_goto_rag_maintenance`）并收起失败提示。任务名与结局措辞出自 `src/ui/maintenance/maintenance_task_state.py`（归 `module_rag.md` 3.12）。
- **`ProgressReporter`** — 状态栏全局消息文本与业务进度条的统一渲染出口。业务侧只调 `show_message()` / `show_event_message()` / `show_progress()` / `set_default_message()` 等 API，不直接摸状态栏控件；`show_message()` 设置普通状态文本，`show_event_message()` 显示事件提示并 5 秒后回落到默认统计文案，`show_progress(current, total)` 设置确定进度条，`show_indeterminate_progress(text)` 设置不确定进度条，`hide_progress()` 隐藏进度条。完成/事件类消息的停留时长由 `EVENT_MESSAGE_DURATION_MS=5000` 控制。`ProgressReporter` 在 `MainWindow.__init__` 中早于信号接线创建，`_setup_status_bar()` 只负责挂载到状态栏。
- **`PollCoordinator`** — OCR 轮询管线已从 `MainWindow` 下沉为独立协调器（1f9417b）。轮询后台线程与结果过滤全部在 `PollCoordinator` 内完成，`MainWindow` 只消费三条界面出口信号：`hero_selection_matched`（选将命中 → 推荐页灌入）、`match_guide_matched`（对局命中 → 攻略页灌入）、`page_switch_requested`（自动跳转工作区）。`set_peak_recognizing_provider()` 注入巅峰赛识别会话查询，供轮询路由丢弃会话中的泄漏结果。
- **`AnnouncementUpdateCoordinator`** — 公告管线与武将更新阶段机已从 `MainWindow` 下沉为独立协调器（1f9417b）。承接公告驱动的武将更新全流程编排：公告检查、横幅三态、确认流程与多阶段采集令牌机。`attach(window, banner, update_button)` 挂载横幅控件与更新按钮作为其刷新目标与弹窗归属；`check_announcements()` / `open_announcement_dialog()` / `update_hero_data_from_announcements()` 三个公开方法分别对应菜单入口、公告记录入口和横幅更新入口。

G1 样式止血（2026-08）删除被 token 层覆盖的旧样式层，并把三色残留归一为 `PRIMARY` / `DANGER` / `WARNING`。全局 QSS 只读 `style.py` 里的 token，控件不再各自维护 `QPushButton { background-color: #... }` 硬编码；状态胶囊与卡片角标使用 `PRIMARY_SOFT` / `DANGER_SOFT` / `WARNING_SOFT` 的浅色底 + 深色文字组合，与 token 对齐。

2026-08 知识库维护优化新增两个公共组件：
- **`ScriptRunner`** — QProcess 异步执行 Python 脚本的公共封装（`output(bytes)` / `finished(int)` 信号 + `is_running()` 防并发），知识库维护、元规则维护、卡牌点数 xlsx 导入三个面板共用，消除各自维护 QProcess 生命周期的重复代码；
- **`clear_layout(layout)`** — 递归清空布局（销毁直接控件与子布局控件，含 CheckableComboBox 弹层），收敛武将分类/专属牌/对局分析等面板各自的 `_clear_layout` 副本。

阶段三由 `src.ui.app.shell_widgets` 提供 `NavigationRail` 作为左侧导航外壳；顶部基于 `PageHeader` 的 `ContextHeader` 壳（含按钮菜单）在后续重构中已移除，入口收敛至菜单栏。左侧导航只暴露资料库、选将推荐、对局攻略三个长期工作区；主 `QTabWidget` 隐藏 `TabBar` 但继续持有原页面实例，资料库内部的“武将资料 / 卡牌图鉴”二级页签保持可见。导航请求调用现有 Tab 容器切换，`currentChanged` 反向同步导航选中态与顶部标题；OCR 自动跳转仍只调用 `setCurrentWidget()`，不侵入外壳组件。小于 1040px 时导航强制折叠，回到宽屏后恢复用户在本次会话中的选择。

菜单栏经 2026-09 重排（工作树未提交），顶层结构锁定为 **文件 / 配置 / 数据 / 帮助**（`test_menubar_top_level_titles` 锁定）：

- **文件** — 重新加载数据（F5）/ 退出（Ctrl+Q）
- **配置** — API 配置 / 模拟器配置 / 势力配色 / 白名单配置
- **数据** — 公告更新检查 / 公告日志 / 卡牌百科更新检查 / 百科忽略名单管理 / 武将获取（全量/增量/指定）/ 攻略生成（全量/增量/指定）/ 武将相性（全量/指定/清单）/ 官方数据导入 / 实战配队导入 / 清空攻略/相性数据
- **帮助** — 关于

变化要点：
- 新增「文件」菜单（重新加载数据 / 退出），退出从「帮助」移入「文件」
- 原「导入」菜单取消，官方数据导入、实战配队导入并入「数据」菜单
- 「攻略获取」改名「攻略生成」
- 「数据管理」改名「清空攻略/相性数据」并入「数据」菜单
- `MainWindow._actions` 中的同一组 `QAction` 继续复用，原业务回调及快捷键保持不变
- `FILE_LINE_BUDGETS` 中 `main_window.py` 预算更新为 552 行（审计 G1 切片 4.2：对话框/采集入口拆出 dialog_coordinator.py、菜单构建拆出 menu_builder.py，方法数 49 → 33；后续接线增长棘轮上调，现 575 行，见 2026-10-11 校准）

完整规范见 [UI 设计系统规范](../spec/spec_ui_design_system.md) 和 [UI 导航与页面归属规范](../spec/spec_ui_navigation.md)；改造前几何基线位于 `docs/ui_baseline/`。

胜率 CSV 读取位于 `src/data/win_rate_repository.py`；推荐指数快照由 `src/data/recommendation_index_repository.py` 根据三份官方榜单生成。页面只依赖共享模块的公开名称，不再从 `recommendation_panel.py` 导入私有函数或复用其内部缓存。

`OfficialDataImportDialog` 由“数据 > 官方数据导入”打开，双页签提供图片识别与官网接口两种来源（见 §2.1）。图片导入页包含“2v2数据导入 / 巅峰赛数据导入 / 武将放逐数据导入”三个可独立选择的有序图片列表，确认后通过 `CaptureService` 把整批任务提交到唯一 `OcrWorker`，再调用 `OfficialDataImportService`：服务按各样图的表头和列比例切分榜单，再依据 OpenCV 检测到的横线或分页行锚点确定实际数据行数，逐单元格 OCR。2v2 图片左表覆盖 `data/2v2胜率排行.csv`（`排名,武将,胜率`），右表独立覆盖 `data/2v2出场排行.csv`（`排名,武将`）；放逐榜左右表合并覆盖 `data/武将放逐.csv`。名称可靠性由业务层保证：完整词表候选优先，单字才逐字补识别；同首字无法唯一确认时由业务层按需使用繁体模型，仍不能确认才进入待复核。任一异常行仍保留期望排名，并写入对应的 `*_待复核.csv` 与 `screenshot_data/official_import/` 行截图。

### 2.1 官方数据导入对话框

`OfficialDataImportDialog` 是“数据 > 官方数据导入”的唯一入口。自 `8d8bd62` 起对话框内以 `QTabWidget` 双页签切换两种来源：**「图片导入」页**（默认页，原链路不变）与**「官网接口导入」页**（一键导入三板块，说明文案标注数据来源官网武将胜率专题页与各板块榜单清单）。

**图片导入页**：2v2 / 巅峰赛 / 武将放逐三个有序图片列表均使用图片过滤器；用户可以只选择其中一种，也可以同时选择，并可调整分页顺序。点击“导入”后通过 `CaptureService.submit_official_import()` 提交整批任务，`DialogFooter` 在任务期间进入 busy 状态（页签同步禁用），避免重复提交或关闭。弹窗会先显示等待 OCR 队列和准备阶段的不定进度，检测到表格行后切换为当前榜单的精确 OCR 进度；进度总量包含胜率数字模板准备和逐行识别。成功导入后使用 Toast 汇总结果，将推荐指数快照持久化标记为“待重建”，并通知推荐页面更新按钮状态；不会自动重建。失败时恢复底栏、路径控件与页签。弹窗结束时主动断开 `CaptureService` 信号，避免带主窗口 parent 的旧弹窗在后续导入中重复接收通知。

```python
paths = {key: self._list_paths(widget) for key, widget in self._paths.items()}
self._task = self._capture_service.submit_official_import(paths)
self._capture_service.official_import_progress.connect(self._on_progress_changed)
self._capture_service.official_import_completed.connect(self._on_completed)
self._capture_service.official_import_failed.connect(self._on_failed)
```

**官网接口导入页**：一键对三板块执行官网榜单导入。对话框经构造注入应用级共享的 `OfficialApiImportService`（组合根 `AppServices` 持有，`DialogCoordinator.open_official_data_import()` 传入），并随对话框建立/销毁连接其 `progress` / `completed` / `failed` 信号（`finished` → `_disconnect_api_signals`）。点击“导入”后 `_start_api_import()` 禁用页签并显示不定进度（“正在从官网获取...”）；服务在后台线程完成拉取 → 名称门禁 → 写盘联动，本页仅消费信号。完成 Toast 显示数据期（`period_ranges`）与各板块各榜条数，并提示「推荐指数已标记为待重建」；失败弹 `QMessageBox` 展示可操作原因（接口结构异常 / 名称校验失败带同步指引 / 写盘冲突明示已更新与未更新文件），页签恢复可用、停留本页可直接重试；`reject()` 关闭拦截扩展为 `image_running or api_import_service.is_busy`——两种导入运行中均不允许关窗。

**公共交互接口：**

| 方法/状态 | 输入 | 结果 |
|---|---|---|
| `_choose_file(path_input)` | 图片路径 | 回填对应文件框 |
| `_start_import()` | 当前页签 | 按页签分流：官网页走 `_start_api_import()`；图片页校验非空后走 `submit_official_import`，无路径时弹出提示 |
| `_on_progress_changed(status, current, total)` | 图片导入工作线程进度 | 更新准备状态或当前文件的进度条 |
| `_on_api_progress(status)` | 官网导入进度文本 | 更新进度标签（拉取 → 校验 → 写盘三阶段） |
| `_on_completed(summaries)` | 图片导入服务摘要列表 | 显示导入条数与复核条数后关闭 |
| `_on_api_completed(summary)` | 官网导入摘要 dict | 发 `recommendation_indexes_stale`、Toast 显示数据期与各榜条数后关闭 |
| `_on_failed(message)` / `_on_api_failed(message)` | 错误文本 | 恢复按钮/页签并显示失败原因（官网失败不关窗可重试） |

对话框依赖 `src.business.recognition.official_data_import_service` 与 `src.business.official_api_import_service`，由 `DialogCoordinator.open_official_data_import()` 创建（`MainWindow._dialogs`）；它不直接读取图片、不直接写 CSV、不直接访问官网。

---

## 三、核心逻辑

### 3.1.1 轮询匹配后的选将推荐刷新

`PollCoordinator` 在后台线程执行截图 + OCR，把结构化 `PollResult`（`generation` / `outcome` / `task_results: dict[str, PollTaskResult]`）通过跨线程信号送回 GUI 线程；`_consume_poll_result()` 先丢弃过期 `generation`、再完成轮询状态迁移后 `poll_result_ready` 通知界面。`MainWindow._on_poll_result()` 按任务类型消费，兼容旧版字典与 `PollResult`：

- **hero_selection** — 首次命中 `MATCHED` 时：设置该任务的冷却（`mumu_hero_selection_cooldown`），清空并激活对局攻略任务（新一轮自动跳转），仅首次将 `_selection_page_active=True` 并按 `mumu_ocr_auto_switch_tab` 切换主 Tab，`RecommendationPanel.load_from_ocr()` 刷新数据。`HEALTHY_NO_MATCH` 重置 `_selection_page_active`；`TEMPLATE_MISSING` 调 `_ocr_service.deactivate_task()` 停止空转。
- **match_guide** — 命中 `MATCHED` 时立即 `deactivate_task("match_guide")` 释放对局攻略任务（避免同一轮内重复抢页），首次将 `_match_guide_page_active=True` 并按 `mumu_ocr_auto_switch_tab` 切换主 Tab，`MatchGuidePanel.update_block(0, task_result)` 提交结果。`HEALTHY_NO_MATCH` 调 `_deactivate_match_guide_if_idle()`：激活后超过 `MATCH_GUIDE_IDLE_TIMEOUT_SECONDS=90` 秒仍无命中即失活，防止非对局页面（如巅峰赛后回大厅）无限期 fallback 空转 OCR。

轮询冷却期间的重复匹配不会重复抢占用户当前页面；截图为空、图像截断等可重试结果也不会重置选将页面状态。对局攻略任务在后台线程经 `_validate_match_guide_result()` 校验：只有 `MATCHED` 且已确认角色数 `>= MATCH_GUIDE_MIN_CONFIRMED_NAMES=3` 才视作命中，不足时降级为 `HEALTHY_NO_MATCH` 并写入 detail。

**冷却期探测（d1ff679 新增；a2eee24 去抖）**：`hero_selection` 命中进入冷却后，轮询不再干等冷却到期——`OcrService.due_probe_tasks()` 返回冷却中的活跃任务，`PollCoordinator` 对其提交 `recognize=False` 的仅模板匹配探测（结果 `PollTaskResult.probe=True`，不执行 OCR、不计入 `has_match`——探测命中是冷却期常态，若计入会让 `PollResult.outcome=MATCHED`，闲置暂停计数被每拍清零而失效）。路由层对探测结果单列分支：命中（`MATCHED`）= 用户仍在选将页，只维持冷却，不重设冷却、不激活对局任务、不跳页、不灌推荐（探测每拍命中，走命中路由等于冷却失效）；拒识（`HEALTHY_NO_MATCH`）= 疑似已离开选将页，**连续 `PROBE_LEAVE_CONFIRM_TICKS = 2` 拍拒识**（a2eee24）才调 `clear_task_cooldown("hero_selection")` 提前解除冷却并复位 `_selection_page_active`，下一拍恢复全速识别——单拍拒识可能只是弹窗/动画短暂遮住了模板区域，据此解除后下一拍重新命中会走完整命中路由（自动切页、重启对局攻略跳转轮次）；取 2 = 真正离开时多等一拍（约一个轮询间隔）。连续拒识计数 `_probe_reject_count` 仅路由线程读写，探测命中或非探测结果即归零。

### 3.1.2 轮询闲置自动暂停（idle_paused）

开启 `mumu_ocr_poll_idle_pause`（默认开）后，轮询在画面长时间无变化时自动进入待机。`PollCoordinator.do_poll_work()` 每拍用 `frame_fingerprint`（32×18 灰度降采样、MAD<3 判同，阈值由 `src/scripts/calibrate_idle_threshold.py` 依据真实截图分布标定）与上一拍比较，经 `PollResult.frame_unchanged` 随结果回传；`_consume_poll_result()` 末尾的 `_track_idle_watch()` 只有 `HEALTHY_NO_MATCH` 且 `frame_unchanged` 的拍才累计 `IDLE_PAUSE_MINUTES=5` 分钟（对局长考仅数十秒，留数倍余量），MATCHED、截图失败、无到期任务等其余结果一律清零——宁漏暂停不误暂停。**设备离线例外（f9f3b53）**：`RETRYABLE_CONNECTION`（设备离线）不再清零闲置计数、按"无进展"累计——旧逻辑"非健康即清零"导致离线期间闲置暂停永不达成、轮询以约 2 秒间隔无限重连刷 ERROR（2026-09 两天 1,617 条；修复后约 12 条/小时），连接恢复后由既有恢复机制自动继续。达到阈值即调 `OcrService.pause_for_idle()`：停轮询、保留 ADB 连接、状态迁移为 `idle_paused`（独立于故障 `paused`，chip 用中性灰区分）。

恢复入口三条，均经 `resume_from_idle_pause()`（仅在闲置暂停态生效）回到 `sync_with_connection()`：点击状态栏闲置暂停胶囊（`StatusChips.poll_resume_requested`，其余状态点击仍是打开配置）、重新激活主窗口（`MainWindow.changeEvent` 的 ActivationChange）、以及既有配置保存/连接变化/导入对话框关闭触发的 `sync_with_connection()`。`sync_with_connection()` 会无条件清空指纹与计数；指纹基线只在会话边界（sync/停启/无到期任务拍）清除，结果消费路径只清计数不动基线，否则相邻比较会失去前帧。手动截图链路与本功能完全无关，不承担恢复职责。

### 3.1.3 帧静止整拍跳过（9dea904 新增）

每拍计算的整帧指纹除服务闲置暂停外，还服务**帧静止整拍跳过**——画面与上一拍一致（`frames_match` 判同）且上一拍同任务集（全速集 + 探测集合成 `poll_signature`）全部健康拒识时，同一帧对各任务的模板匹配结论必然相同，本拍整拍跳过（含 `match_guide` 兜底 OCR），直接回发 `HEALTHY_NO_MATCH`（detail「画面未变化，跳过识别」、`frame_unchanged=True`，同样计入闲置累计）。**例外（a2eee24）**：上一拍探测拒识、尚待本拍确认是否真离开了选将页时（`_last_probe_rejected=True`）不跳过——画面静止时确认拍永远等不来，去抖计数无法累积到 `PROBE_LEAVE_CONFIRM_TICKS`。跳过状态（`_last_poll_task_names` / `_last_poll_all_rejected` / `_last_probe_rejected`）仅在持 `_poll_thread_lock` 的轮询线程读写（每拍串行）；任务集变化（冷却到期、探测拒识清冷却、任务激活/失活）与任何画面变化都会让条件失效、自然全速执行。`_reset_idle_watch()` 同步清空这三个字段，恢复、停启和异常路径回到干净状态。因此指纹计算不再受 `mumu_ocr_poll_idle_pause` 开关控制——闲置暂停关闭时也照常计算（实测约 7ms/拍）。

### 3.1 主窗口信号拓扑

协作对象装配收敛到 `AppServices`：`__init__` 构造 `DataFacade` / `HeroFetchService` / `GuideFetchService` / `SynergyFetchService` / `ComboManager` / `AiGenerationWorkflow` / `CaptureService` / `OcrService` / `PollCoordinator` / `AnnouncementManager` / `AnnouncementService` / `CardRepository` / `CardSyncService` / `WinRatesProvider` / `PeakWinRatesProvider` / `PeakPickRanksProvider` / `CardPointsRepository`，`attach(self)` 一次性 `setParent` 并回填 `AiGenerationWorkflow._window`。`ProgressReporter` 在 `__init__` 中早于信号接线创建，`AnnouncementUpdateCoordinator` 紧随其后构造。`MainWindow` 直接连接武将采集、截图和 OCR 服务的信号到 `ProgressReporter`；攻略/相性服务的任务信号由 `AiGenerationWorkflow` 统一连接和处理；公告管线与阶段机由 `AnnouncementUpdateCoordinator` 协调；OCR 轮询由 `PollCoordinator` 编排，主窗口只消费三条界面出口信号：

```
MainWindow
 ├── AppServices.attach(self)          ← 组合根，构造与父子挂载一次完成
 ├── HeroFetchService ─── 武将采集（信号 → ProgressReporter）
 ├── AiGenerationWorkflow ─ 攻略/相性任务协调
 │   ├── GuideFetchService ─── 攻略子进程
 │   └── SynergyFetchService ─ 相性子进程
 ├── CaptureService ──── 截图
 ├── OcrService ──────── OCR + 轮询（信号经 PollCoordinator 编排）
 ├── PollCoordinator ─── 轮询后台线程与结果过滤
 │   ├── hero_selection_matched ──→ 选将推荐页灌入
 │   ├── match_guide_matched ─────→ 对局攻略页灌入
 │   └── page_switch_requested ───→ 工作区自动跳转
 ├── AnnouncementService ── 公告检查与 diff
 ├── AnnouncementUpdateCoordinator ── 公告管线与武将更新阶段机
 ├── ProgressReporter ── 状态栏消息文本与进度条（统一渲染出口）
 ├── StatusChips ── 模拟器 ADB / OCR 轮询常驻状态胶囊 + 知识库长任务胶囊（任务中才出现）
 └── DataFreshnessChip ── 数据新鲜度常驻胶囊（服务信号 + data/ 目录监听自足刷新）
```

工作流负责 `status_changed`、完成、错误和进度信号，创建后端选择与进度对话框；后端选择对话框同时返回 `(backend, use_rag)`（API/浏览器 + RAG 增强/经典模式），工作流将 `use_rag` 透传给攻略/相性获取服务；成功后重载对应 Manager，再发出 `guides_changed` 或 `synergies_changed`。主窗口将状态写入状态栏，并在相性变更后刷新武将浏览与选将推荐页面。

底部状态栏按职责分为三部分：`ProgressReporter` 承载普通状态文本显示数据统计及采集、生成、截图、OCR 预热等当前任务进度，以及 `QProgressBar` 用于公告检查（不确定）与武将采集子进程 `[n/N]` 阶段（确定）；`StatusChips` 常驻显示模拟器 ADB 与 OCR 轮询状态胶囊，点击默认经 `emulator_config_requested` 打开模拟器配置（唯一例外：轮询闲置暂停态点击发出 `poll_resume_requested` 恢复轮询）；`DataFreshnessChip` 常驻显示四类数据的新鲜度聚合档位，点击弹出详情与建议操作菜单（详见 3.14 节）。任务消息不会覆盖后两类连接状态与数据新鲜度胶囊。

攻略全量、增量、指定与相性指定配对计算、落后相性刷新、选定武将、实战配队批量共七个菜单入口保留在 `MainWindow`，但均只委托对应的 `AiGenerationWorkflow.request_*()` 方法。增量攻略仅向服务传递缺少攻略的武将，因此成本估算和进度对话框总数与实际任务一致。

### 3.2 对话框基类体系

所有武将选择对话框继承 `BaseHeroSelectDialog`，通过 `SelectionMode` 控制行为：

```
BaseHeroSelectDialog
 ├── SelectionMode.MULTI       → 多选 checkbox，无限制
 ├── SelectionMode.MULTI_LIMIT → 多选 checkbox，有上限（如 max=8）
 ├── SelectionMode.SINGLE      → 单选列表选中
 │
 ├── HeroFetchDialog         → MULTI + IDS
 ├── GuideFetchDialog        → MULTI + HEROES_DICT
 ├── SynergyPairDialog       → MULTI_LIMIT + HEROES_DICT (max=8)
 └── SynergySingleDialog     → SINGLE + HEROES_DICT
```

所有多选对话框使用独立的已选 ID 集合，因此搜索或切换势力只会刷新可见列表，不会丢失已勾选的武将。多选界面提供“全选当前筛选”“清空已选”、可删除的已选标签和随选择数量变化的任务确认按钮。`GuideFetchDialog` 注入 `GuideManager`，按攻略记录与武将资料更新时间判定“未生成”“待更新”“已有攻略”；默认筛选未生成，列表显示状态标签。只选已有或待更新攻略时确认按钮显示“重新生成 N 篇攻略”，混选时明确其中的重新生成数量。

`SynergyPairDialog` 允许选择 2~8 个武将，列表项标注相性状态（未生成/待更新/已有相性，纯信息展示不可筛选），并实时显示总组合数和本次待生成数；无状态筛选下拉与策略面板，固定按"缺啥补啥"（缺失的补、落后的刷、最新的不动）组装精确配对清单。工作流将清单交相性服务以 CLI `--update` 参数执行覆盖生成（清单含已存在的落后对，不带 `--update` 会被跳过）。

`SynergyRefreshDialog`（菜单"数据 → 武将相性 → 落后相性刷新"）是独立 `QDialog`（不继承 `BaseHeroSelectDialog`，列表项是配对而非武将）：构造时经 `SynergyManager.list_outdated_synergies()` 预计算所有已有但落后于武将资料的配对（跳过引用武将已删除的孤儿记录），按最后生成日期升序展示（日期无法解析的视为最旧排最前）；支持按武将名搜索（命中任一侧即显示）、全选/清空、逐行勾选。确认后 `AiGenerationWorkflow.request_synergy_refresh()` 把勾选清单经 `SynergyFetchService.fetch_pairs_list()` 恒定 `overwrite=True` 提交。落后判定与入口一共用 `synergy_manager.is_synergy_outdated()`。

四类选择界面统一使用 `CheckableComboBox` 作为势力筛选控件：输入区显示彩色可删除标签，超过 5 个势力显示剩余数量；右侧按钮用向下/向上箭头表示筛选浮动层的收起/展开状态，同一按钮再次点击会显式收起；展开后提供势力搜索、浅蓝色复选列表、全选、反选和确定操作，点击筛选区域外也会收起。

阶段七将 API、模拟器、势力配色、数据管理、编辑、选择、导入、进度、ROI、技能和攻略详情弹窗统一为 `PageHeader + 内容区 + DialogFooter`。普通保存成功使用 Toast；字段或写入失败继续使用模态提示。数据清空和字段归档使用 `danger` 角色并保留确认，其中数据清空完成仍以模态结果列出备份路径。

### 3.3 武将浏览器

```
HeroBrowser (QWidget)
 ├── HeroListPanel (左, 240–360px，默认 280px)
 │   ├── 搜索框 + 势力 ComboBox 筛选
 │   ├── 当前筛选结果计数
 │   ├── QListWidget（武将列表）
 │   ├── _last_hero_id 跟踪选中项（编辑后恢复定位）
 │   ├── signal: hero_selected(int)
 └── HeroDetailPanel (右，占据剩余宽度)
     ├── 身份头部（名称与势力/定位/体力/手牌摘要）
     │   └── 当前内容“编辑” + “更多”中的删除
     ├── Tab「武将信息」→ HeroInfoView
     ├── Tab「攻略指南」→ HeroGuideSummaryView
     └── Tab「武将相性」→ HeroSynergyView
```

左栏与详情区均不可完全折叠；身份头部文字允许换行，内容层级固定为“当前武将身份 → 弱化内容页签 → 详情区块”。武将信息和攻略使用仅纵向滚动的 `QScrollArea`，相性表关闭横向滚动条，三档窗口下均不得产生详情区横向滚动。

武将详情刷新时会先隐藏并延迟删除旧技能卡片；这避免“重新加载数据”后立即弹出模态提示框时，延迟删除的旧控件与新控件重叠绘制。

**编辑功能：**
- 身份头部只保留一个上下文编辑按钮；随当前页签映射为“编辑武将”“编辑攻略”或“编辑相性”，对应删除入口收纳在相邻“更多”菜单中
- `HeroEditDialog` — 编辑武将信息（名称/称号/势力/定位/体力/手牌/性别/难度）
- `GuideEditDialog` — 编辑攻略内容（核心要点/新手提示/关系武将选择/攻略正文）
- `HeroRelationSelectDialog` — 关系武将多选弹窗，提供搜索、按推荐面板势力配色显示的可删除标签下拉框、全选当前筛选和清空选择
- `SynergyEditDialog` — 编辑相性评分、配合维度和说明
- 关系标签采用自适应流式布局，按标签实际宽度换行并支持点击跳转
- 修改保存后 `data_changed` 信号触发列表刷新，`_last_hero_id` 确保选中项不变

三个 Tab 的控件构造和只读渲染位于 `hero_detail_views.py`；`HeroDetailPanel` 保留当前武将/攻略状态、编辑对话框、`DataMutationService` 写入和视图刷新协调，并通过 `current_hero_id`、`refresh_synergies()` 提供公开边界。四个编辑/选择对话框仍位于独立模块；编辑器返回模型副本，服务统一创建快照和备份，写入失败时恢复原数据并重新显示保留输入的编辑弹窗。保存成功使用 Toast，删除完成使用模态结果反馈；相性说明只读窗口同样使用统一标题区和固定底栏。为兼容现有外部导入，`hero_browser.py` 继续导入并暴露这些对话框名称。

**AI 生成忙碌守卫（eebd622）**：主窗口构造 `HeroBrowser` 时注入 `busy_check` 回调（攻略生成优先于相性生成——`guide_service.is_busy` 返回 `"攻略生成"`，否则 `synergy_service.is_busy` 返回 `"相性生成"`，都闲返回 `None`），经 `_setup_ui` 透传至 `HeroDetailPanel`。`_notify_generation_busy()` 在**四个编辑/删除入口打开对话框之前**前置调用（相性编辑/删除、攻略编辑/删除）：忙碌时 `QMessageBox.warning("AI 生成进行中", ...)` 拦截。防护原理：AI 子进程按批全量覆盖写 `guides/synergies.json`，落点是它启动时读入的旧快照，期间人工修改会被下一次批量提交静默冲掉。武将信息编辑/删除不加守卫（heroes.json 并发写方特征不同，维持最小改动）。

**攻略展示布局：**
- 主浏览页保留列表与详情摘要，方便快速切换武将。
- 右侧顶部固定展示当前武将的名称、势力、定位、体力和手牌信息；内容切换使用弱化样式，避免与外层资料库导航竞争。
- 攻略 Tab 外层使用 `QScrollArea`，首屏以“核心建议”突出核心要点和面对该武将的应对。
- 新手提醒、对局关系和完整攻略入口按需出现在摘要之后。
- 点击“阅读完整攻略”打开 `GuideDetailDialog`；其中的正文预览明确标注双击方式，双击后由 `GuideMarkdownDialog` 阅读完整 Markdown 正文。两处预览均通过 `markdown_renderer.render_markdown()` 转义原始 HTML，并在超过 20,000 字时跳过解析。
- 搭配推荐和对局类型均使用自适应流式标签；搭配标签点击后通过 `hero_requested` 信号切换到对应武将。

### 3.4 推荐面板

```
RecommendationPanel (QWidget)
 ├── PageActionBar：最近识别状态 + [识别当前阵容] [更多]
 │   └── 更多菜单：[从图片导入] [保存截图] ── [重建推荐指数]
 ├── NoticeBanner「推荐指数待重建」：官方榜单导入后置 stale，附 [立即重建]
 ├── NoticeBanner「操作未完成」：截图失败/图片导入失败，附 [重试/重新选择] + [打开模拟器配置]
 ├── 实战配队横条（推荐识别后展示）：
 │   ├── 标题「⚔ 实战配队」 + [管理] + [收起/展开]
 │   └── FlowLayout 芯片：★N 武将1[座次] + 武将2[座次]
 │       └── 点击 chip → show_combo_detail()
 ├── QScrollArea → QGridLayout (2列 × 4行，仅纵向滚动)
 │    └── HeroCardWidget × 8
 │         ├── 头像区（100×129px 框架，96×129px 图像；左键双击或 [查看技能] 打开技能详情）
 │         │    ├── 顶部左：势力色徽章（faction_colors.get_faction_colors() 查询）
 │         │    ├── 顶部右：实战角标「实战 ★N」set_combo_badge()（当前 8 人中最高评级配队）
 │         │    └── 底部浮层：武将名
 │         └── 信息区
 │             ├── 定位 · StatusBadge（pending/unknown/indexStale/insufficientData/missingGuide/missingPortrait）
 │             ├── 推荐指数按钮 + 口径图标（点击弹 ToolTip 展示胜率/出场/禁用/排序四项来源）
 │             ├── [查看攻略] [确认]（仅 pending 时显示）
 │             ├── 历史单将胜率 + 78×20 固定「胜率 TOP N」徽章（深金/银灰/铜色实色边框）
 │             └── 最佳搭档 + 两条相性摘要，完整列表保留在 Tooltip
 │      └── HeroSkillDialog（来自 ui/shared/hero_dialogs.py，按技能名称分 Tab 展示描述和结算）
 └── _capture_lock = CaptureRequestLock()
      └── begin(source) 锁来源 → 服务回调 → finish() 释放并回传来源
```

`recommendation_panel.py` 保留推荐数据更新、相性加载、OCR 导入、手动重建推荐指数与截图信号协调；实战配队横条拆至 `combo_strip.py`（命中匹配与 chip 渲染，评级经 `ratings_computed` 信号回传宿主刷卡片角标），捕获请求生命周期拆至 `shared/capture_flow.py`；`RecommendationService` 一次读取胜率与推荐指数快照，前三胜率排名基于数值快照计算。卡片固定高 141px、宽 390～640px，1100×760 默认窗口的 588px 视口正好容纳四行与三段间距；宽屏余量留在网格底部，960×640 才启用纵向滚动。卡片按“定位、推荐指数、最佳搭档、相性摘要、历史单将胜率、技能/攻略操作”呈现；完整相性列表通过 Tooltip 保留。

**`ratings_computed` 信号契约（0ffed36）**：该信号负载是 `hero_id(int)→参战配队最高评级` 的 dict，必须声明为 `Signal(object)`——PySide6 将 `Signal(dict)` 编译为 QVariantMap 签名（键必须为字符串），int 键在发射时转换失败，槽只收到空 dict，"实战 ★最高评级"角标静默失效（修复前 Shiboken 打印 "Cannot copy-convert (dict) to C++"）。回归测试 `tests/test_combo_strip.py` 锁死该契约。

**截图单飞锁与错误反馈**：`_begin_capture_request(source)` 经 `CaptureRequestLock.begin(CaptureSource(source))` 抢占来源，失败（另一请求在途）直接忽略本次触发；成功则禁用所有识别/导入/重建控件并把 `PageActionBar` 状态切到“正在识别…” / “正在保存…” / “正在导入图片…”。`_on_capture_result()` / `_on_capture_failed()` 调 `finish()` 释放锁：返回 None（过期回调）直接返回；返回来源后按来源分发：`adb_save` 仅复位控件，其余进入 OCR 结果导入。`_on_capture_failed` 把错误按来源写入 `NoticeBanner` 附可操作按钮——文件导入失败显示“重新选择”，ADB 失败显示“重试”与“打开模拟器配置”，`_retry_last_action()` 按上次失败来源重放。

**实战配队横条**：`_refresh_combo_strip()` 在当前 8 人已确认时遍历 `ComboManager.list_combos()`，两条 hero_id 都在当前集合内的配队按评级降序进入横条；同一配对多座次变体逐条展示。`_update_combo_badges()` 为每个当前武将取参战配队中最高评级，通过 `HeroCardWidget.set_combo_badge("实战 ★N")` 在头像右上角显示金色徽章。点击 chip 调 `shared.combo_detail.show_combo_detail()` 展示 2×2 号位示意 + 座次要求 + note 原文；[管理] 打开 `ComboManagementDialog` 增删改后发 `combos_changed` 立即刷新横条与角标。

- `hero_card_widget.py`：`HeroCardWidget`，负责头像、势力配色、推荐指数、相性摘要、胜率奖牌、实战角标及卡片信号；`cardState` 动态属性驱动 QSS 的卡片状态样式（empty / pending / unknown / ready / indexStale / insufficientData / missingGuide / missingPortrait）。头像路径经 `shared/portrait.find_portrait_path()` 两级回退解析（运行时可写根 `IMAGES_OUTPUT_DIR` 优先、随包基线 `IMAGES_DIR` 兜底，6b21d75），但缩放保留 `KeepAspectRatio` 留白式——与共享 `load_portrait()` 的 `KeepAspectRatioByExpanding` 裁剪式是刻意视觉差异。
- `guide_detail_dialog.py`：`GuideDetailDialog` 以外层滚动区展示摘要和正文预览；双击预览会打开 `GuideMarkdownDialog` 阅读完整 Markdown 正文。**2026-09 合规化调整（637102b）**：调整了内容展示逻辑以符合合规要求。
- `markdown_renderer.py`：统一将攻略与相性 Markdown 转为安全 HTML，负责原始 HTML 转义和解析前长度限制。

`RecommendationPanel` 通过 `hero_id`、`hero_name`、`set_unrecognized_name()` / `set_pending_name()`、`set_combo_badge()`、`set_recommendation_stale()` 和 `refresh_faction_color()` 使用卡片状态，不访问卡片内部字段或重绘方法。

**数据接口：**
```python
def update_recommendations(self, data: list[dict]) -> None
# data 格式: [{"index": 1, "name": "诸葛亮", "confidence": 0.9823,
#              "candidates": [...], "resolution": "confirmed|manual|unresolved|unknown|conflict"}, ...]
```

`update_recommendations` 两遍扫描：第一遍收集所有已确认武将的 id 到 `_current_hero_ids`（保证相性过滤时 8 个 ID 齐全），第二遍按槽位填充卡片；未确认槽位走 `set_pending_name(raw_name, candidates)` 显示候选数量与候选名单 Tooltip，仅允许 `_confirm_candidate()` 从白名单 `allowed_names=candidates` 中人工选择，选择后 `resolution="manual"` 写回 `_ocr_results_by_slot` 并重跑 `update_recommendations`。

**2026-09 白名单治理集成（9ca1b91）**：未决槽位人工确认时，`_confirm_candidate()` 同步调用 `pending_stats.record_confirmation(pending_name, confirmed_name)` 记录确认答案，供白名单观察清单统计错法→正解映射频次。

### 3.4.1 胜率前三视觉锚点

`RecommendationPanel._apply_medal_rankings()` 按当前快照的历史单将胜率降序计算前三名。`HeroCardWidget.set_medal()` 只设置 `rank=1/2/3` 动态属性和固定 78×20px 的“胜率 TOP N”徽章；全局 QSS 使用深金、银灰、铜色的实色边框和浅色徽章背景。卡片尺寸与普通卡一致，窗口不足时只由外层 `QScrollArea` 纵向滚动。

### 3.4.2 势力配色配置

势力配色由 `FactionColorDialog` 以紧凑列表展示，每行只显示势力名称、颜色小方块和 Hex 代码，不在主界面长期占用调色板区域。对话框可输入势力名称并选定初始颜色新增势力；名称不能为空且不能重复，现有势力仅能调整颜色，不能删除或改名。行内 ↑/↓ 按钮调整势力在筛选界面的展示顺序（行序即保存后的筛选顺序）。点击颜色小方块后打开 `ColorPicker` 浮层，提供 HSB 调整和屏幕取色；取消时恢复打开前的颜色，点击“保存”后才写入配置文件。

配置文件 `config/faction_colors.json` 已从 dict 结构升级为数组结构 `[{faction, color}, ...]`（1398692），数组位置即筛选界面的势力展示顺序——配置方按所需展示次序排列条目，无需额外排序字段。`load_faction_colors()` 返回 dict（字典插入顺序即配置顺序），`sort_factions_by_config(factions)` 按配置顺序排序势力名列表，配置外的势力按码点序追加尾部。`save_faction_colors()` 输出 `[{faction, color}, ...]` 数组。

模拟器配置使用“设备与连接”“识别与自动化”两个左侧导航页，顶部共享 ADB 状态和底部保存栏固定显示。识别页先显示 OCR/轮询开关（含“长时间无画面变化时自动暂停轮询”，随持续轮询开关联动启用/禁用），再由 `EmulatorTemplateSection` 将武将选择、对局攻略各自的模板、阈值和 ROI 操作组织在同一任务面板中；窄窗口上下排列，宽窗口双列展示。`EmulatorDeviceSection`、`EmulatorTemplateSection` 和 `EmulatorOcrPollingSection` 只构造控件并发出用户操作信号；设备侧交互收敛在 `EmulatorDevicePage`、模板/ROI/轮询交互收敛在 `EmulatorRecognitionPage`（各自连接 Section 请求信号与协调器回执信号），`EmulatorConfigDialog` 只做页面装配、页头 ADB 总状态与保存编排，`EmulatorConfigCoordinator` 仍是唯一业务协调器。两个模板制作按钮在 ADB 已配置但尚未连接时仍可点击，后台自动建立连接并获取截图，只有未配置 ADB 或正在连接时禁用模板制作；“恢复轮询”仅在轮询暂停时显示。

保存流程如下：

```text
ColorPicker.color()
  -> FactionColorDialog._save()
  -> save_faction_colors()
  -> config/faction_colors.json
  -> ui/shared/faction_colors.reload_faction_colors()
  -> RecommendationPanel.refresh_faction_colors()
```

保存前校验每个值是否为六位 Hex 颜色，保存成功后刷新推荐卡片中的势力标签。文件不存在时使用内建兜底配色。配置文件读写均指向运行时可写根 `PROJECT_ROOT/config/faction_colors.json`（6b21d75 由 `BUNDLE_ROOT` 换根：frozen 下首启由 `main._ensure_clean_runtime` 从打包默认部署可改副本，用户自定义不随升级包丢失），`faction_color_dialog.py` 亦删除本地硬编码路径、改从 `ui.shared.faction_colors` 导入。配色页及颜色浮层的常用操作使用中文；Qt 样式统一使用 `background-color`，避免按钮刷新时出现 `Could not parse stylesheet of object QPushButton`。

### 3.5 对局攻略页面

`MatchGuidePanel` 是左侧导航中的独立工作区。`PageActionBar` 显示最近识别状态、唯一主要识别按钮和“更多”菜单；空状态保留状态与菜单，仅隐藏重复的主要按钮。结果区使用不可折叠的 42/58 水平 `QSplitter`：左栏顶部固定阵容确认区，下方独立纵向滚动四张 176～250px 宽的紧凑卡片；右栏由 `MatchAnalysisView` 展示总览、我方打法、对抗敌方和单将详情。两侧均禁用横向滚动。

卡片分离识别状态与敌我席位状态，使用互斥“我方 / 敌方 / 未定”分段控件，并稳定显示“我、队友、敌方 1、敌方 2”。蓝色仅表达我方和可执行信息，红色仅表达敌方与威胁，势力色只保留阵营归属语义。新 OCR 结果会清除旧分析并回到总览，任何调整都要求重新确认。

选将推荐与对局攻略的“识别当前阵容”均通过 `CaptureService` 截图并强制执行对应模板的 OCR；本地图片导入复用同一识别流程。OCR 结果携带原文、候选、确认状态和多路证据。选将推荐的待确认卡片不加载推荐指数、胜率或相性，只允许在当前候选集合中人工确认；其他已确认卡片照常更新。对局攻略保留未决槽位，替换窗口优先只显示该槽候选，人工替换后标记为 `manual`；任何名称未决时阵容确认按钮保持禁用。未配置 ADB 时通过 `request_emulator_config` 信号打开模拟器配置。

后台轮询命中独立模板后只刷新对应页面数据，不自动切换 Tab，避免抢占用户当前页面。

`MatchGuidePanel` 只保留截图/图片导入、四张武将卡片和信号绑定。`LineupState` 是阵容的唯一状态来源，负责 OCR 槽位导入、两名我方/两名敌方限制、主将选择、重复武将校验和显式确认；它不依赖 Qt，可独立测试。确认前的提示页和确认后的总览、我方、敌方、详情四个攻略页由 `MatchAnalysisView` 渲染；主面板只将确认后的阵容交给 `MatchAnalysisService`。

**2026-09 对局攻略修复（ec81790）**：
- **名字未决时仍按座次划分敌我**：`match_guide_panel.py` 在 OCR 候选内纠错不再清空重划——未决槽位（名字未确认）仍按座次位置划分敌我阵营，候选替换后保持阵营归属不变。修复了之前"纠正候选名字 → 清空全部阵营 → 重新划分"导致用户手动确认状态丢失的问题。
- **`LineupState` 座次划分逻辑修复**：`match_lineup_state.py` 的敌我划分改为按座次位置（而非按名字确认状态），确保 4 个槽位始终对应"我、队友、敌方 1、敌方 2"的固定布局。

**2026-09 白名单治理集成（9ca1b91）**：未决槽位人工确认时，`match_guide_panel.py` 同步调用 `pending_stats.record_confirmation(pending_name, confirmed_name)` 记录确认答案，供白名单观察清单统计错法→正解映射频次。

**2026-09 胜率榜按对局链路区分（0007fc4）**：`match_guide_panel.py` 新增 `WIN_RATE_MODE_2V2`（"2v2"）与 `WIN_RATE_MODE_PEAK`（"peak"）两个常量，胜率榜按对局链路区分数据来源。`_win_rate_mode` 默认为 `WIN_RATE_MODE_2V2`，轮询选将命中时经 `_on_poll_hero_selection_matched()` 设置为 `WIN_RATE_MODE_2V2`，巅峰赛牌面退出时经 `_on_peak_board_exited()` 切换为 `WIN_RATE_MODE_PEAK`。`MatchGuidePanel.__init__` 接收 `win_rates_provider`（2v2 胜率榜）与 `peak_win_rates_provider`（巅峰赛胜率榜）两个数据源，`_win_rate_mode` 切换时自动刷新胜率显示。`_WIN_RATE_MODE_LABELS` 将模式映射为界面显示标签（"2v2" / "巅峰赛"）。

### 3.6 后端选择 + 进度条

所有 AI 生成操作在 `MainWindow` 中的标准流程：

```
菜单操作
  ↓
BackendChooseDialog（API 方式 / 浏览器方式 双 Tab + 语料增强单选）
  ↓ 确认执行（返回 backend + use_rag）
GuideProgressDialog（实时进度条 + 中止按钮 + 完成/失败提示）
  ↓ 完成/中止
数据重载 + 状态栏更新
```

相性浏览器任务中止时，进度窗口会等待 AI 子进程及其浏览器后代清理完成；随后工作流在后台重载相性 JSON，主线程仅接收校验后的数据并刷新当前武将详情和推荐卡片，避免用户紧接着导入截图时主界面被同步解析阻塞。

进度对话框运行中提供”中止”按钮；关闭窗口或按 Esc 也会请求中止，避免任务在后台无提示继续执行。中止后已分批提交的数据会重新加载并保留。相性任务使用”相性评分”文案：`START` 显示当前请求但保持原进度，冷却日志显示”冷却中”和当前已完成数量，只有单组配对得到 `OK`、`FAIL` 或确认 `SKIP` 后才推进进度条。`[重试]` 行（API 限流退避时由 `api_generator` 输出）被解析后状态栏显示”⏳ 重试中（n/N），w 秒后重试”，详情栏标注”当前进度 current / total，原因：...”，不推进进度条。

**失败弹窗**：攻略/相性生成失败时，工作流 `_on_guide_error`/`_on_synergy_error` 读取对应 FetchService 的 `failed_items`（从子进程 stdout 的 `[i/N] 名字 FAIL` 行收集），在 `QMessageBox` 的”查看详情”中列出失败武将/相性对清单与数量；无失败项时回退显示原始错误消息。该弹窗通过 `install_details_button_translator()` 安装详情按钮翻译过滤器，确保展开/收起时按钮文字保持中文。相性失败弹窗由原来的简单 `QMessageBox.warning` 升级为带详情的 Critical 弹窗，与攻略失败体验一致。

**语料增强选择**：`BackendChooseDialog` 顶部新增「语料增强：RAG 语料增强（推荐）/ 经典模式（无 RAG 注入）」单选组，默认 RAG 增强；`get_selected_rag()` 返回选择，`AiGenerationWorkflow._choose_backend()` 组合为 `(backend, use_rag)` 元组。API Tab 的成本估算在切换选择时按 `estimate_item_cost(..., use_rag=...)` 实时重算（经典模式输入 token 更少）。

**生成前语料欠账知情提示（1acaa76，P0-2）**：`AiGenerationWorkflow._rag_stale_hint(use_rag)` 在模态进度框 `exec()` **之前**毫秒级预检语料欠账（`corpus_freshness.stale_summary()` mtime-only，不解析语料 JSON）——RAG 增强且语料待重建或索引待同步时返回警示文案（`⚠ 本次 RAG 增强基于 <构建时间> 的语料（<待重建任务名>待重建，向量索引待同步），生成内容可能不含最新调整`）；经典模式（`use_rag=False`）、`RAG_ENABLED=false`（`rag_generation_enabled()` 判定，子进程本就会自动降级经典模式）、语料与索引全部最新三者均不提示。文案经构造参数 `rag_stale_hint` 传入 `GuideProgressDialog`，以**独立常驻黄字标签**呈现在进度条上方（`_status_label` / `_detail_label` 会被流式输出持续覆写，不能承载常驻信息）；全程不阻断生成。攻略四入口与相性四入口（全量/刷新/单将/配队清单）全覆盖，相性侧经 `_run_synergy_flow(..., use_rag=...)` 透传。

### 3.6.1 巅峰赛选将页面（PeakSelectPanel，2026-08 新增）

`PeakSelectPanel` 是左侧导航中新增的独立工作区（第 4 页），专用于 2v2 巅峰赛选将辅助：

```
PeakSelectPanel
  ├── PageActionBar：阶段徽标 + 候选汇总 + [开始识别/停止识别] + [⋯ 更多]
  │   └── 更多菜单：[从图片导入]
  ├── EmptyState：未识别提示
  ├── 候选武将卡片区
  │   ├── 标题 + [按胜率排序] 复选
  │   └── QScrollArea → QGridLayout（两排卡片）
  │       └── PeakHeroCard × N
  │           ├── 头像区（103×140px，复用 matchPortrait objectName 样式）
  │           ├── 阵营徽章 + 实战角标
  │           ├── 状态徽章（待确认/已确认）
  │           ├── 单将胜率标签（peakHeroWinRate objectName）
  │           └── 禁选建议徽章（Ban 位首选红底/热门强将蓝底）
  ├── 待确认交互区：逐槽位显示原文与候选按钮，点击候选即确认
  ├── 已禁区：灰底带删除线展示已禁武将名
  └── 实战配队条：
      ├── 标题 + [管理] + [展开/收起]
      └── FlowLayout 芯片：★N 武将1[座次] + 武将2[座次]
  └── 识别日志
```

**核心逻辑**：
- `PeakSelectWatcher` 驱动识别循环，`pool_updated` 信号 → `_on_pool_updated()` 刷新整页
- `stage` 徽标区分"禁选阶段"（warning）与"候选阶段"（success）
- 候选池按 `_sort_by_win_rate` 开关可选按巅峰赛胜率降序排列（无胜率沉底）
- 实时匹配实战配队：`ComboManager.list_combos()` 中 hero1/hero2 均在当前池内 → 按 rating 降序显示 chip，点击 chip 打开 `show_combo_detail`
- 禁选建议徽章通过 `evaluate_peak_ban_advice(rate, pick_rank, win_rate_rank)` 渲染，`PeakHeroCard.set_ban_advice()`
- 待确认槽位点击候选即触发 `PeakSelectWatcher.confirm_pending(slot, name)`，确认后计入候选与已禁口径；无在识别中的牌面时确认被拒绝并提示"牌面已不在识别中，确认未生效"
- OCR 模型预热（`ocr_warmup_state == "warming"`）时禁用图片导入，避免界面冻结

**2026-09 人工确认残留修复（48b0f99）**：
- **同名槽位显性告警**：`_on_pool_updated()` 检测候选池出现重复武将名时（`duplicate_count = len(names) - len(set(names))`），写日志 + 追加识别日志"⚠ 同名槽位 N 个，请复核待确认行" + 状态栏 warning 提示复核，不再静默去重隐藏"14 张牌只显示 13 个名字"
- **会话结束摘待确认行**：`_mark_stale()` 在停止识别或牌面退出时清空待确认行（`_clear_pending_rows()` + `_pending_area.hide()`），卡片保留供复盘；待确认行按钮落在旧牌面槽位号上，牌面不在就不该再点，误点兜底由 `confirm_pending()` 在位守卫承担

### 3.7 API 配置对话框

`SettingsDialog` 由菜单“配置 → API 配置”打开，内容分为两个 Tab：

- **参数配置**：左侧档案列表（名称/供应商/URL/启用/含 Key）+ 右侧编辑面板（名称、供应商、API URL、API Key、模型名称、启用状态、备注）+ 底部运行参数（每分钟请求数 / HTTP 超时 / 最大重试次数）。档案数据存 `config/api_profiles.json`（`{"version": 1, "profiles": [...]}`）；档案互斥——启用当前档案时其他自动停用；API Key 字段“留空”表示保持原值，“清空为未配置”按钮才把 Key 置空。运行参数写入 `config.env` 标量。
- **价格配置**：维护 `config/model_pricing.json` 的币种、计价单位（百万tokens）、更新时间，以及每个模型的输入、输出和可选缓存命中单价。支持新增和删除模型。

两个 Tab 共用固定底栏中的“取消/保存”。保存前会校验：档案名称唯一非空、URL 以 `http://` 或 `https://` 开头、启用档案的语义供应商必填 API Key（停用可留空）、模型名称非空不重复、单价为合法非负数字；写入期间底栏进入 busy 状态，完成后显示 Toast 并关闭。写入过程使用临时文件替换，避免配置文件被部分写入。价格未配置的模型仍不会套用默认价格，成本确认界面会显示无法自动估算。

### 3.8 数据管理对话框

`DataManagementDialog` 由菜单“数据 → 清空攻略/相性数据”打开，可勾选批量清空武将攻略和武将相性。“清空选中数据”使用危险角色，与普通“关闭”明显区分；提交前要求输入“清空”确认，服务执行期间底栏禁用。`DataManagementService` 会先将所选 JSON 复制到 `data/backups/` 的时间戳备份文件，再清空 Manager 并原子保存正式 JSON。完成结果以模态消息列出清空数量和备份路径，随后主窗口刷新攻略详情、相性表、推荐摘要和状态栏计数。

### 3.8.1 卡牌百科变更捕获（CardSyncDialog，624c8c5 新增）

`CardSyncDialog`（`src/ui/data_admin/card_sync_dialog.py`）由菜单“数据 → 卡牌百科更新”打开，检查官网手牌库与本地卡牌差异，勾选后应用官网值覆盖本地（`card_amount` 保留本地值）：

- **自动检查** — `auto_check=True` 时打开对话框后自动触发一次检查；冷却限制 60 秒（`CardSyncService.cooldown_remaining`），检查中提示“检查过于频繁”
- **候选列表** — `modified`/`added` 条目可勾选应用（默认全选），`removed` 条目仅提醒（不可勾选，删除本地卡风险不对称由人工处理）；每行显示卡牌名称 + 变更类型标签（修改/新增/官网已删除），Tooltip 展示字段级差异摘要
- **全选/清空** — 仅作用于可应用条目（`modified`/`added`），`removed` 条目不受影响
- **查看全文对比** — 双击行或点击按钮打开 `HeroDiffDetailDialog`（本地 vs 官网全文对比，Git 风格 diff）
- **应用选中** — 调用 `CardSyncService.apply_updates(modified_ids, added_ids)`，成功后从列表移除已处理项，剩余条目下次检查继续提示
- **点数提醒** — 候选卡在点数表中有配置时，摘要首位插入“该卡在点数表中有配置，记得核对花色点数”

候选构建流程：`CardSyncService.check_now()` 后台拉取官网手牌库 → `card_sync.card_field_diff_summary()` 逐字段对比本地 vs 官网 → `card_sync.format_card_full_text()` 生成全文对比文本（两函数位于 `business/card_sync.py`）→ `CardSyncCheckResult` 含 `diff`（added/modified/removed 三态）与 `official_cards`。

忽略入口 / 详情对比 / 选中联动骨架与 `HeroUpdateConfirmDialog` 共用 `data_admin/ignoreable_diff_list.py` 的 `IgnoreableDiffListMixin`（cd97677 收口）：card 版选中即可忽略、忽略入口恒显示，`_ignore_candidate()` 调 `CardSyncService.ignore_card(...)` 写忽略名单。

---

### 3.9 公告更新对话框与横幅

- 菜单“数据 > 检查公告更新 / 公告记录”；工作区顶部 `NoticeBanner`：可更新公告显示“武将数据可更新 · 百科已更新，涉及：…”（success 色调），待生效公告显示“检测到武将相关公告 · 公告已发布，官网百科数据通常滞后半天到一天”（info 色调），纯 diff 变化显示“检测到百科数据变化”（warning 色调）。横幅武将标签由 `_announcement_names()` 汇总，**已消费武将不再展示**（e435cb0：跳过 `applied_heroes` 内名字，横幅只提示剩余待更新武将）。
- `AnnouncementDialog` 展示公告列表（日期/标题/变更标签/未收录标记/状态）与全文、百科 diff 变更清单，非模态；`check_requested` / `update_requested` 两个信号分别驱动检查与更新入口。
- “更新武将数据”先由 `AnnouncementService.collect_base_candidates()` 预判候选，无候选时状态栏提示；有候选则调用 `prepare_update_candidates()` 后台拉取官网数据并计算字段级差异，结果经 `update_candidates_prepared` 信号回到 `_on_hero_update_prepared()`。**官网获取失败降级提示（4ff8d68）**：payload 的 `official_ok` 字段（此前仅赋值未读取）激活为活信号——`False` 时弹框前状态栏说明“官网数据获取失败，以下候选基于上次检查结果”，并向确认框透传 `official_ok=False`。
- `HeroUpdateConfirmDialog` 展示待更新武将（名称/类型/来源/字段级差异摘要），支持勾选、全选/清空；双击或按钮打开 `HeroDiffDetailDialog` 查看本地 vs 官网全文对比（Git 风格 diff，三页：差异对比/本地原文/官网原文）。**所见即所得勾选（e435cb0）**：勾选即采集目标——新增武将按官网 id 统一走指定采集（公告流程移除 `incremental` 阶段，副标题明确”未勾选武将下次检查仍会提示”）；`selected_candidates`（勾选候选全量）与 `selected_ids`（含新增武将的官网 id）一同输出；无采集目标的候选（官网不可用且本地未收录）**灰显禁勾**并标注原因（避免”可勾选却被静默丢弃”），`_select_all` 跳过禁勾项；与官网内容一致的候选默认不勾（`summary == [“本地与官网内容一致”]`），避免多余采集请求。**official_ok 降级提示条（4ff8d68；文案补全文对比 a2eee24）**：`official_ok=False` 时顶部 `NoticeBanner`（warning 色调）统一解释降级框中摘要缺失、全文对比与忽略禁用、无采集目标候选禁勾等异常。**副标题忽略指引按可达性给出（a2eee24）**：仅当忽略入口存在且可用（注入了忽略服务且 `official_ok=True`）时副标题才追加「不再需要提示请使用『忽略此条差异』」。**全文对比入口门控（a2eee24）**：详情按钮初始禁用（选中首个候选前没有可比对象），`_on_selection_changed` 按候选是否含官网全文（`official_full`）启用——没有官网全文（降级模式或官网查无此武将）时对比只剩本地一侧，差异页会把本地内容整篇显示成「被删除」；禁用入口避免误读，`_show_detail` 对被禁用的入口双击也不绕过（`IgnoreableDiffListMixin` 统一守卫）。**全不勾+确定改为零消费（2448bc7；提示口径统一 a2eee24）**：全不勾确认后**零消费**——公告与差异原样保留、下次检查仍会提示，不再”视为已查看”整批消费（与界面承诺一致）；toast 统一基础文案「本次未更新任何武将，下次检查仍会提示。」（候选的出现恰因百科已更新——没更新的是本地，提示不得说成「百科尚未同步更新」）+ 降级模式前缀「官网数据获取失败，」+ 正常模式且存在含 `content_hash` 的候选时追加忽略指引（候选都没有 `content_hash` 时忽略入口对每条都是禁用的，不给不可达的指引）。忽略骨架与 `CardSyncDialog` 共用 `IgnoreableDiffListMixin`（`ignore_ui_optional=True`：无 `AnnouncementService` 时整组隐藏忽略入口；忽略按钮 `official_ok` + `content_hash` 双门控——无官网哈希的候选忽略后无法匹配压制，不提供忽略；四态 summary 文案，无官网全文时「官网数据暂不可用，无法比对差异」；忽略后过滤 `_candidates` 维持基数）。
- **武将粒度精确消费（e435cb0；落盘粒度收口 78d98e2）**：修复“勾选武将级、消费批次级”粒度错配——确认框留个别武将不勾时，旧逻辑更新成功后整批公告/差异/基线仍被全量消费，跳过武将的差异永久丢失且重查公告无法找回。协调器新增勾选名单传递链：`_on_hero_update_prepared` 把 `dialog.selected_candidates` 存入 `_pending_consume`，`_pending_phases` 收敛为单阶段 `[("specific", selected_ids)]`；`_on_fetch_completed` 采集成功后**按子进程回报的实际落盘武将**精确消费（78d98e2；完成回调只消费已发起阶段——在途标记由 `_phase_gate = BusyGate()` 闸门承载，76875dd 收口）——`_split_written(candidates, written_hero_ids)` 按落盘 id 分出已更新候选（指定采集对校验未通过/官网未找到的武将只跳过不报错，按勾选集消费会吞掉这些武将的提示；**子进程未回报时一个也无法确认，全部不消费**，下次检查仍会提示）：① 已落盘候选经 `AnnouncementService.mark_applied(names, hero_ids)` 公告只记名单内武将（`applied_heroes` 消费记录，提及武将全部消费完才置 APPLIED，否则保持 READY 继续提示）；② `_filter_consumed_diff()` 从内存 diff 剔除已消费条目（id 优先、按名兜底，与忽略名单过滤同口径；`removed` 不在更新流程内保留）；③ 百科快照基线**合并式前移**（服务层 `_merge_snapshot_baseline()`，只前移已消费武将的哈希条目，跳过武将旧基线保留，下次检查 diff 仍会报告其差异）；④ 未落盘武将经日志 warning 与 toast 说明「『某某、某某』未能更新；它们和未勾选的武将下次检查仍会提示」。落盘 id 与未写入集合的产出链见 `HeroFetchService`（[`./module_business.md`](./module_business.md) §3.1）。任一阶段失败或采集忙中断整条流，不清名单不消费（横幅保留可重试）。
- **检查失败不覆盖已知差异（4ed102b）**：`_on_check_finished` 仅在 `result.baike_ok=True` 时更新 `_last_diff`——百科没取到的检查（公告或百科拉取失败）的 diff 是空占位而非「没有差异」，按空覆盖会清空内存清单（对话框差异、更新候选随之消失），并让横幅指纹记下 0——下次成功检查的差异「变多」，用户已关闭的横幅会自己弹回来。
- **横幅关闭与状态指纹（925aa25 新增）**：横幅右侧新增「×」按钮（`ROLE_GHOST`，tooltip「关闭横幅；出现新公告或差异变化时会再次提示」），点击经 `dismiss_banner()` 置 `_banner_dismissed` 并隐藏横幅。重弹判定内聚在 `_update_banner_fingerprint()`（`_refresh_banner` 三处调用点——检查完成/采集完成/更新预备——天然全覆盖）：指纹 = 已见公告 `stable_key` 集合 + 百科差异总量（added/modified/removed 之和）+ READY 公告数，先判后记；已关闭状态下任一条件满足即解除关闭——①出现从未见过的 READY/PENDING 公告、②diff 总量比上次记录增大、③READY 数比上次记录增多（pending→ready 升级走 `current_names` 兜底时 diff 可能不变，只有 READY 计数能捕捉）。判定只认"变多"：更新成功后 diff 归零、ready 被 `mark_applied` 消化属预期回落，不会把用户已关闭的横幅再顶出来；diff 5→3→5 的波动会因重新变多而重弹。指纹只取横幅实际展示的公告（READY/PENDING），无关非武将公告不触发重弹。
- 状态栏 `_progress_bar`：公告检查/更新前置拉取用不确定动画（`_show_indeterminate_progress`），武将采集子进程用确定进度（`_on_fetch_progress` 解析 `[n/N]`），完成/失败 `_hide_progress()` 隐藏。

### 3.10 实战配队维护、批量生成与分类建议

**实战配队**（`data/combos.json`）由三条 UI 路径维护，均写入同一个 `ComboService`：

- **手工维护** — `ComboManagementDialog`（选将推荐面板“实战配队”横条右上角“管理”打开）。列表用轻量 `QListWidget` 承载上千条配队（不做逐行控件渲染），支持按武将筛选（下拉框可编辑，`QCompleter` 包含匹配）与“仅看手工”；每行显示 `★rating 武将1[座次] + 武将2[座次]  🖊 手工/📥 导入  note`，双击行等同编辑。增删改后发 `combos_changed` 供面板刷新横条与卡片角标。
- **单条编辑** — `ComboEditDialog` 承载双人选择（`BaseHeroSelectDialog` `SINGLE` 模式，两个位置不能相同）+ 实战评级 1–10 + 每个武将的四号座次复选 + note 备注。保存时若两个武将均未勾选座次会提示是否按“不限座次”保存；已存在同配对时提示覆盖（编辑同配对视为直接改，不提示）。保存前把 `hero1_id < hero2_id` 规范化并把座次取并集写入 `position` 字段；标记 `manual=True` 使下次官方导入时优先保留。
- **批量生成** — `SynergyCombosDialog`（菜单“数据 → 武将相性 → 实战配队生成”）从 combos 数据集按武将（筛选行最前的“武将:”下拉框，可编辑 + `QCompleter` 包含匹配，首项哨兵“全部武将”，其余按 `hero.id` 排序）/ 评级 / 座次 / 生成状态筛选配对清单，确认后 `AiGenerationWorkflow.request_synergy_combos()` 把选中的 pairs 列表交给 `SynergyFetchService.fetch_pairs_list()`，进度对话框以“相性评分”为 item 文案，`overwrite_existing` 决定覆盖已有 AI 评分。武将筛选按 `hero_id` 精确匹配 `combo.hero1_id` / `combo.hero2_id` 两个位置（免疫重名与孤儿 id），与评级/座次/生成状态筛选叠加（1a765da）。
- **导入** — `CombosImportDialog`（菜单“数据 → 实战配队导入”）导入外部配队，成功后 `DialogCoordinator._on_combos_imported()` 刷新共享 combos 数据、相性视图与选将推荐横条。**双页签（2026-12-22）**：对话框分「全量导入」（默认；整份合并、删除同步，页内明示"本地有、源文件中没有的配队会被移除"）与「按武将导入」两页签，源文件行留在页签之外共用（切换页签不重置、不触发导入）；按武将页签经 `BaseHeroSelectDialog`（`MULTI`，`initial_selected_ids` 回显已选）从武将资料库选人，已选以"名 ×"标签展示可单独移除，至少一名才可执行（未选时按钮置灰并提示"请先选择至少一名武将"），仅任一端命中的配队参与合并且只增改不删除（`run_import(hero_ids=…)`），报告标注模式/名单/每武将命中数（0 条明示）/"未删除任何已有配队"；武将管理器由 `DialogCoordinator` 注入 `w._data.heroes`（UI 不构造数据层 Manager），导入期间页签锁定；`_on_browse` 选中文件后写回 `combos_import/last_dir`（此前只读不写，记忆从未生效）。导入结束（含写入 0 条）弹「导入完成」模态提示框（`_show_result_box`）：正文 `_build_summary` 条数摘要（源/写入条数、座次解析四计数、非空明细块一行），完整报告进 `setDetailedText` 可折叠复制，点确定 `accept()` 关闭对话框；失败路径维持 critical 弹窗且对话框不关闭，便于换文件重试。worker 引用治理（40c4666）：`_on_accept` 补连 `worker.finished → _on_worker_finished`，线程结束即置 `self._worker = None`——worker 经 `finished → _retire` 自回收（deleteLater），残留引用会让 `reject/_on_accept` 的 `isRunning()` 触已删 C++ 对象抛 RuntimeError，对话框关不掉、每次点击重复报错；写法对齐 `retrieval_diagnostic_dialog` / `hero_tab` 先例，全库同模式七处仅此一处漏清引用

**分类建议 worker**（`classification/hero_tab.py`，原 `hero_classification_panel.py`）— 武将分类维护面板的“LLM 建议分类”按钮把当前武将的技能文本、定位、现有分类清单交给 `_HeroCategoryWorker(QThread)` 后台线程执行 `suggest_hero_categories()`。生命周期与面板解耦：worker `parent=None`，`_LIVE_WORKERS` 集合持有运行中的线程防止 Python 引用丢失导致 QThread 被 GC 析构，`run()` 结束时 `_LIVE_WORKERS.discard(self)` + 释放 generator；`finished` 连接 `deleteLater()` 让页签销毁后线程也能自回收。建议返回时若 `hero != self._current_hero` 则只弹 Toast 提示“已切换武将，X 的建议未应用”；否则 `set_checked(suggested)` 写回勾选（`set_checked` 不发信号，手动走归类变更路径写 repo 并经 `changed` 信号让宿主联动）。宿主 `_on_hero_tab_changed`（5f5268c）= `_category_tab.refresh()` + `_mark_dirty()`——归类变更后分类管理详情页的武将名单反查内存态即时刷新（所见即所得），并保持标记未保存的原有语义（面板细节见 [`./module_rag.md`](./module_rag.md)）。**关闭善后**（2026-12-22）：主窗口关闭时 `RagMaintenancePanel.confirm_close` 经 `HeroClassificationPanel.is_suggesting` 得知建议在途并先问，确认后 `release_suggestion()` 置取消（`_cancelled`，迟到的结果不再回填）；取消不打断进行中的请求，故模块级 `atexit` 钩子 `_drain_live_workers()` 在进程退出前等在途线程结束（至多 15 秒，仍未结束则 `logging.shutdown()` + `os._exit(0)`，同 `ocr_worker` 的退役收口）——此前运行中的 QThread 随进程销毁，退出时报「QThread: Destroyed while thread is still running」并崩溃（Windows 退出码 `0xC0000409`）

### 3.11 白名单配置对话框（whitelist_config_dialog.py，9ca1b91 新增）

`WhitelistConfigDialog` 由菜单"配置 → 白名单配置"打开（`main_window.py` 新增入口），提供 OCR 错法白名单治理的两层界面：

**错法观察清单**（只读，数据来自 `pending_stats.get_sorted_pending_records()`）：

按频次降序展示未决错法，按频次与确认状态自动分为 A+ / A / B / C 四级分类：
- **A+** — 出现 ≥5 次且有人工确认答案的高频错法，建议优先加入白名单；
- **A** — 出现 ≥3 次的中频错法，可作为观察候选；
- **B** — 出现 2 次的一般错法；
- **C** — 仅出现 1 次的低频错法。

每行显示错法名、候选列表、出现次数、确认答案及 Tooltip 详情。

**用户层白名单维护**（读写 `data/ocr_confusion_overrides.json`）：

以 `QListWidget` 承载用户自定义的错法→正解映射，支持：
- **新增** — 输入错法名 + 正确武将名，保存后自动写入 overrides 文件；
- **删除** — 选中条目删除；
- **静态冲突检查** — 新增时调 `find_whitelist_conflicts()` 检测与内置白名单是否冲突（如错法名已存在于内置映射中），冲突时弹出警告但允许强制保存；
- **即时生效** — 保存后调 `CaptureService.reset_ocr_recognizer_cache()` 清除 OCR 引擎分片缓存，下一轮识别即按新白名单执行。

### 3.12 免责声明对话框（disclaimer_dialog.py，637102b 新增）

`DisclaimerDialog` 在应用启动时由 `main.py` 检查免责声明状态后弹出。状态管理由 `src.config.disclaimer_state` 负责：

- **版本控制** — `DISCLAIMER_VERSION = "1.0"`，仅当文本版本变化时要求重新确认；
- **状态文件** — `config/.disclaimer_state.json` 记录已确认的版本与时间；
- **对话框内容** — 展示完整的免责声明文本（工具为辅助识别工具，不包含自动化操作能力，禁止违反游戏条款使用），底部"我已阅读并同意"按钮确认；
- **首次启动** — 全新安装时状态文件不存在，强制弹出确认；
- **版本更新** — 已确认但版本不匹配时重新弹出。

### 3.12b 百科忽略名单管理（BaikeIgnoreManagerDialog，0007fc4 新增）

`BaikeIgnoreManagerDialog`（`src/ui/data_admin/baike_ignore_manager_dialog.py`）由菜单"数据 → 百科忽略名单管理"打开，作为全局兜底入口管理百科差异条目级忽略名单：

- **设计动机** — 武将侧全部差异被忽略后，公告检查不再标记 ready、确认对话框不再弹出；管理能力必须独立于 diff 对话框可达
- **名单来源** — 经两个业务服务聚合：`AnnouncementService.list_ignored_heroes()`（武将侧）与 `CardSyncService.list_ignored_cards()`（卡牌侧），UI 不直接触数据层
- **列表展示** — `QListWidget` 扩展选择模式，每行格式 `{类型} · {名称}（{变更类型}）· 忽略于 {时间}`；`KIND_LABELS` 映射 heroes→武将 / cards→卡牌，`STATE_LABELS` 映射 added→新增 / modified→修改 / removed→官网已删除
- **恢复选中** — 按 kind 分流调用 `AnnouncementService.restore_heroes(ids)` / `CardSyncService.restore_cards(ids)`，恢复后刷新列表
- **全部恢复** — 不限数量清空两个服务的全部忽略名单
- **入口** — `MainWindow._open_baike_ignore_manager()` 创建对话框并 `exec()`，参数注入 `announcement_service` 与 `card_sync_service`

### 3.13 知识库归类/专属牌名单同步（241e965 新增）

爬虫更新 `heroes.json` 后，武将分类与专属牌名单需同步刷新。三个面板在刷新入口新增同步加载逻辑：

- **`hero_classification_panel.py`** — 武将分类维护面板刷新时同步加载 `heroes.json` 最新武将列表，确保新增武将可被分类。
- **`special_cards_panel.py`** — 专属牌维护面板同上。
- **`rag_maintenance_panel.py`** — RAG 维护工作台同上。

三者通过 `HeroClassificationRepository.reload()` / `SpecialCardsRepository.reload()` 接口触发，在面板的"刷新"按钮或爬虫采集完成回调中调用，避免数据源更新后名单不同步。

### 3.14 数据新鲜度芯片（DataFreshnessChip，ae92c1d 新增）

`DataFreshnessChip`（`src/ui/app/data_freshness_chip.py`，295 行）是底部状态栏第三枚常驻胶囊（`StatusChips` 之后 `addPermanentWidget`），以 `QLabel` 承载武将 / 攻略 / 相性 / 官方榜单四类数据的健康度聚合档位（green / yellow / red，前景/背景色值与 `status_chips` 同值：#176b36/#e4f5e8、#8a5a00/#fff3cd、#a12622/#fde8e8），文案为 `report.headline`（“数据：N天前”）。判定逻辑位于 `src/business/freshness.py`（543 行，归 module_business.md；档位周期写死 7 天一档，时间轴不健康阈值经 config.env 透传键 `DATA_FRESHNESS_TIMELINE_STALE_DAYS` 调节，见 module_config.md）。

- **刷新自足，无轮询定时器** — 双路驱动：①六路服务信号订阅（hero/guide/synergy 三类 `fetch_completed`，lambda 归一 `Signal(bool)` 与 `Signal(bool, str)` 签名差异；`ai_workflow.guides_changed` / `synergies_changed`；`announcement_service.check_finished`）；②`QFileSystemWatcher` 监听 `data/` 目录（`WATCH_DIR`），`directoryChanged` 触发 500ms 单发 `QTimer` 去抖，超时回调做 mtime 快照比对——仅 `WATCHED_FILE_NAMES` 10 个目标文件（核心 json 与五份榜单 csv）变化才刷新，覆盖终端 `pull_data` 同步的原子落盘。
- **点击 / 键盘菜单** — 点击或 Space / Return / Enter / Down（`StrongFocus`）在芯片下方弹 `QMenu` 三组：内容年龄（四项 detail 禁用行 + 时间轴警示行）、数据源周期（`SOURCE_CYCLE_ROWS` 三条静态文案）、建议操作（可点动作与禁用建议行并存；非武将项黄/红档给禁用建议行）。
- **语料状态可点跳转行（1acaa76，P0-2）** — 菜单末尾新增「语料状态」section（`_add_corpus_section()`）：有 `stale_summary().stale_tasks` 欠账**且**主窗口有维护页（`hasattr(window, "_rag_maintenance")`，精简版无维护页不显示——提示无操作出口不如不显示）时出现，文案「语料 N 项待重建（前 3 个任务名等→ 前往知识库维护）」，点击发 `rag_maintenance_requested = Signal()`。菜单打开时现算摘要（`stale_summary` mtime-only 毫秒级，无需随 `_refresh` 缓存）；维护是本地页内操作而非采集任务，无忙碌守卫；监测项开关取消 `corpus` 后整段静音（勾选状态本身即痕迹，不另出「已隐藏」提示）。
- **监测项开关（e7e59b0；守卫口径与写回编码 78d98e2）** — 菜单末尾「监测项」section（`_add_monitor_section()`）：5 个 checkable QAction（`_ITEM_LABELS` 武将/攻略/相性/官方榜单/语料欠账提醒，按显示序），**取消项完全退出判定与显示**——不参与胶囊颜色/headline 聚合、菜单不显示其清单行、其建议操作一并消失。可见性按构建形态裁剪（`_visible_item_keys()`）：武将/榜单恒见，攻略/相性仅完整版，语料仅完整版且有维护页；开关行常驻（禁用后判定 item 消失，但开关仍在才能重新勾回），可见性独立判定不随 `report.items` 派生。勾选态每次打开菜单现读 `load_disabled_items()`（菜单本就全量重建，UI 零缓存）。`_toggle_item(key)`：最后一项守卫**只数参与判定的项**（78d98e2——`judgeable = visible - {"corpus"}`；corpus 仅静音提示，不计入「至少一项」也不受其限制，计入它会让四个可判项经菜单依次全关、判定层随即 fail-safe 回全量，菜单显示与实际监测不一致；四个可判项仅剩一项启用时勾不掉 + toast「至少保留一项监测」）→ 单键集合增删 → `save_env_file` 原子写回 `DATA_FRESHNESS_DISABLED_ITEMS` → 成功 `_refresh()` 立即更新胶囊；写失败 env 未变、重开菜单自然显示真实态（无 pending 态、无回滚）——OSError toast「保存失败，改动将不保留」，**config.env 非 UTF-8**（记事本「ANSI」保存后读不出旧内容，写侧为保留注释拒绝覆盖）`UnicodeDecodeError` 单独提示「保存失败：config.env 需为 UTF-8 编码，请另存为 UTF-8 后重试」（78d98e2）。QMenu triggered 后默认关闭，重开见新勾选态。
- **建议动作路由与忙碌守卫** — 武将落后事件按模式能力路由：`SUGGEST_INCREMENTAL` → “增量获取武将数据（拉取新增武将）”、`SUGGEST_SPECIFIC` → “指定获取武将数据（替换模式，刷新过期武将）…”，混合批次两者并给。`_request_incremental()` / `_request_specific()` 先查 `hero_fetch_service.is_busy`，忙则 `show_toast` 拦截不发信号。
- **接线** — 构造签名 `__init__(hero_fetch_service, guide_fetch_service, synergy_fetch_service, ai_workflow, announcement_service, parent=None)`；`main_window.py` 完成构造与三条信号 `fetch_incremental_requested` / `fetch_specific_requested` / `rag_maintenance_requested` 回接 `DialogCoordinator.request_fetch_incremental` / `request_fetch_specific` / `_goto_rag_maintenance`，动作不注册菜单栏。`_goto_rag_maintenance()`（主窗口新增，639 行预算）切 `QTabWidget` 到维护页——切页回调 `_on_workspace_page_changed` 会自动触发维护面板 `refresh()`，精简版无该页静默忽略。测试 `tests/test_data_freshness_chip.py`。

### 3.15 首启向导（OnboardingDialog，6962151 / 12c7efb 新增）

`OnboardingDialog`（`src/ui/app/onboarding_dialog.py`，551 行）是首启引导的单页体检式三段布局，每段独立可跳过。入口：菜单「帮助 → 重看首启引导」（`DialogCoordinator.open_onboarding()`），首次启动由 `main.py` 检查 `should_show_state()` 后自动弹出。

**合规边界**（文档注释写死）：向导只做三件事——只读检查文件与依赖、通过 ADB 读屏、调用 OCR 识别；不做任何输入注入、点击游戏、进程访问、内存读取、hook 或反作弊相关动作。本工具只读屏幕，不操作游戏。

**段 1 运行环境**（`_start_env_check`）：

- `EnvCheckWorker(QThread)` 后台执行 `run_checks(offline=True, checks=ONBOARDING_CHECKS)` 四项（`check_runtime_env` / `check_config` / `check_whitelist` / `check_rag_index`，位于 `src/business/diagnostics/doctor_checks.py`，2026-11-05 自 `src/scripts/doctor.py` 迁入）；`result_ready = Signal(object)` 回传 `list[Finding]`，`failed = Signal(str)` 回传异常文本。
- `LIVE_WORKERS: set` 全程引用集合：`__init__` 即入集合，`finished` 后 `deleteLater()` 安全退场——若等 `run()` 内才 add，`start()` 与 `run()` 之间的窗口期 GC 会析构 running `QThread`（Qt6 qFatal，实测闪退）。
- 每项 Finding 渲染为 `StatusBadge` + `QLabel` + 可选修复按钮；`fix_action(fix, IS_FROZEN)`（`onboarding_fixes.py`）将 doctor 的开发者口吻 fix 文案映射为中文动作名 + `-m` 模块名：可一键执行的（`fetch_recheck_models` / `rag.indexer` / `export_embedding_onnx`）经 `ScriptRunner.run(sys.executable, None, ["-m", module], PROJECT_ROOT)` 走 exe 的 `-m` 分发通道异步执行；frozen 下无意义的安装类命令（含 `pip|conda|python -m`）不渲染修复按钮、原文仅作详情；开发态保留原文按钮。
- 末尾追加数据三态行：优先读 `DialogCoordinator._data_error` 标记（`MainWindow._load_data` 失败时外移至 `note_load_failed()` 写入），有则 FAIL 态；其次读 `last_load_report.issues` 有则 WARN 态；无则 PASS 态。`last_load_report` 在 `load_all()` 抛异常时不会被覆盖（存在假阴性），故失败态以 `_data_error` 为准。

**段 2 模拟器与画面**（`_start_device_check`）：

- 懒构造 `EmulatorConfigCoordinator(config=get_emulator_config(), capture_service, ocr_service, parent=self)`，连接 `adb_detected` / `devices_changed` / `device_refresh_failed` / `connection_finished` / `roi_layout_screenshot_ready` / `roi_layout_screenshot_failed` 六个信号。
- 未配置 ADB → `coordinator.detect_adb()`；已配置 → `coordinator.refresh_devices()`。单实例自动连接；多实例弹下拉选择（`_device_combo` + `_device_connect_button`）；无实例提示启动 MuMu。
- 连接成功后 `mark_step("device")`（`src/config/onboarding_state.py`），再 `coordinator.start_roi_layout_capture("hero_selection")` 截取选将页截图，经 `compare_resolution()`（`src/business/emulator/layout_resolution.py`）体检分辨率并返回 `(status, detail, hint)` 三态。截图即用即弃：`finally` 块调 `coordinator.finish_roi_layout_capture(page_type)` 释放槽位——不释放会让该页永久留在 in-progress 集合、之后每次"连接并体检"都静默失效。
- 深链模拟器配置（`_open_emulator_config`）：嵌套 `self._window._dialogs.open_emulator_config()` 返回后重建协调器——旧草稿已过期（含端口变更），`update_adb_path` 式半刷新只同步路径键、残留旧端口草稿会把共享会话倒退回旧端口。

**段 3 试识别**（`_start_recognize`）：

- 预热门禁：连接 `service.ocr_warmup_state_changed` 与初始状态到 `_update_engine_state()`，仅 `warming` 态禁用识别按钮（先例 `peak_select_panel`）；`failed` 态 `warmup_ocr_model()` 会重新入队、重试真实有效。
- 悬挂复位：`WARMUP_HANG_MS = 150_000` 超时后 `_on_warmup_hang()` 置 `_warmup_timed_out=True`，按钮改「重新初始化」并重新使能；点击时经 `service._ocr_coordinator.reset_warmup()` 复位状态机再重新入队（warming 对 `warmup_ocr_model` 是 no-op，重试无效——必须先复位）。
- 识别发起：`service.do_capture(hero_names=self._hero_names(), force_ocr=True)`；`_on_capture_completed` 按 `ocr_results` 有无 / 预热态分派 `pass|warn|fail`；`pass` 时 `mark_step("recognize")` + 状态栏 `show_event_message("首次识别成功")`。
- `closeEvent` 顺序不可颠倒：先置 `_closing=True` 停止发起新请求，再 `coordinator.shutdown()`——shutdown 后 `_submit/_complete` 静默吞请求（OneShotToken 守卫），且 `connection_changed` 中继若不断开会撞 `Signal source has been deleted`。

**收尾与保护**：`DialogCoordinator.open_onboarding()` 外层保护——向导自身异常记日志 + 告警后照常收尾（`sync_with_connection`），不演变为应用启动失败或菜单回调崩溃；`_on_skipped()` 调 `mark_skipped()` 持久化跳过状态。

### 3.16 备份恢复对话框（BackupRestoreDialog，eead74c 新增）

`BackupRestoreDialog`（`src/ui/data_admin/backup_restore_dialog.py`，410 行）是 `data/backups/` 自动快照的浏览、预览与一键恢复入口。入口：菜单「数据 → 从备份恢复」（`DialogCoordinator.open_backup_restore()`）。

**恢复目标**（`restore_targets()` / `default_targets()`）：横跨四类核心数据文件——武将（`heroes.json`）、相性（`synergies.json`）、攻略（`guides.json`）、实战配队（`combos.json`），每文件对应 `RestoreTarget(key, label, file_path, backup_source, unit)`。顶部 `QComboBox` 切换目标文件。

**列表与预览**（三步交互）：

- 表格首列为「← 当前」伪行（仅供对照、不可恢复，`entry=None`），其后为快照（新→旧，`list_backups(target)` 默认 limit=10，`_relative_time()` 描述相对时间如"（9 天前）"）。
- 选中当前伪行 → `inspect_current(target)` 返回 `(count, invalid)` 或 None；选中快照 → `preview_backup(target, entry)` 返回 `BackupPreview(valid, record_count, added, removed, changed, invalid_count)`。
- 预览文案：无效时「⚠ 该备份含 N 条坏记录 / 文件已损坏，无法恢复」；有效且无差异时「与当前完全一致」；有差异时「与当前相比 +N / -M / 改 K 条」。仅有效备份使恢复按钮可用。

**恢复**（`_on_restore`）：

- 前置守卫：`is_generation_busy()` 为真时拦截（攻略/相性生成任务进行中）。
- `_confirm_restore(target, entry)` 返回 `("group"|"single"|None, group_entries)`：
  - `GROUP_KEYS = ("heroes", "synergies", "guides")` 内的文件（跨文件引用）→ 弹三按钮确认框：「整组恢复（推荐）」/「仅恢复该文件」/「取消」。整组恢复经 `select_group_entries()` 按锚点时间在各文件备份中取同一时间点的最近快照；仅恢复单文件时文案警示「引用关系失配，恢复后若按"失效关联修复"提示操作，将删除引用缺失武将的攻略与相性记录」。
  - 非 GROUP_KEYS 文件（`combos`）→ 简单 Yes/No 确认。
- 单文件恢复：`restore_backup(target, entry)` → 原子写入，失败不落盘 → `QMessageBox.information` 显示 `_summary_text()` 变更摘要（`_change_line`：`N → M 条（新增 / 移除 / 变更）` + 快照路径）。
- 整组恢复（`_restore_group`）：逐文件恢复，每文件恢复前各自快照（双向可回退），单文件失败不回滚其余文件；部分失败时在摘要中如实列出成功与失败清单。
- 恢复完成后发射 `restored = Signal(str)`（目标 key），`DialogCoordinator._on_backup_restored()` 按数据类型走与导入/清空一致的刷新链：`combos` → `ComboManager.load()` + `HeroBrowser.refresh_synergies()`；其余 → `_reload_data()`（全量重载会顺带重新校验失效关联）+ `_update_status()`。

**备份服务依赖**：`src/business/maintenance/backup_restore_service.py` 提供 `BackupEntry` / `RestoreTarget` / `BackupPreview` / `RestoreResult` 数据模型与 `default_targets` / `restore_targets` / `list_backups` / `inspect_current` / `preview_backup` / `restore_backup` / `select_group_entries` 七个函数。

### 3.17 设备配置页连接类别双形态（EmulatorDevicePage，8f2e70a → ed8b4ac；PC 单选项自 f48c9b0 起暂隐藏）

模拟器配置对话框的设备与连接页在 2026-10-24/25 两轮改造后支持**连接类别单选双形态**——「模拟器」（五品牌 ADB）与「官方 PC 客户端」（窗口直连）。**注：自 `f48c9b0`（2026-10-25）起，「官方 PC 客户端」单选项在设备页隐藏**——直连画面排版与模拟器端存在界面元素位置差异（非分辨率/配色问题），模板与 ROI 均按模拟器端排版标定，直连画面下自动轮询持续空转（识别前置相似度 0.79 < 0.80 闸门）；同页多套模板/ROI 变体适配方案已评估并暂缓，决策原因与解冻步骤在 `emulator_config_sections.py` 代码注释留档，恢复入口仅需还原一行控件可见性，`pc_client.py` / `CaptureConnectionManager` 采集与识别链路零改动。下方双形态控件描述保留以备恢复后参考：

- **顶层单选**：页顶新增「模拟器 / 官方 PC 客户端」单选组，**用户点击才触发**形态切换（程序装载配置时只同步选中态，不产生副作用）。切到 PC 客户端前把当前模拟器品牌存入 `emulator_brand`，切回模拟器时恢复记忆品牌（无记录回退 `mumu`）；重复切换到当前类别判为无操作，不触发设备列表作废重建。
- **模拟器形态**：品牌下拉仅列五家（`emulator_discovery.EMULATOR_BRANDS`，展示名不带版本号：MuMu/雷电/夜神/逍遥/蓝叠），品牌行 ⓘ 图标悬停展示该品牌连接特性提示（`EMULATOR_HINTS`，如"默认端口 16384（多开 +32 递增）"；原生悬停驻留路径在部分环境不出 tooltip，改为 enter/click 主动 `QToolTip.showText` 即时显示）；ADB 区块（路径/端口/探测/测试按钮）正常展示。
- **PC 客户端形态**：隐藏品牌行与 ADB 区块并切换说明文案（仅支持窗口化模式，游戏内设置或 Alt+Enter 切换，工具不会代为切换）；跳过 ADB 自动探测；**设备下拉复用为窗口候选列表**——同步枚举 `discover_pc_windows()` 窗口三态填充（空列表提示未启动 / 唯一窗口自动选定 / 多窗列出候选供选择），候选 label 为"标题（客户区分辨率）"，720p/900p 低分辨率档位放行并附非阻断提示，状态行展示窗口分辨率。
- **连接状态标签按形态展示**：「● ADB：…」或「● PC 客户端：…」，与连接层事件文案（`CaptureConnectionManager`）同口径。

配置经 `EmulatorConfigCoordinator` 持久化，键集 12 → 14（新增 `emulator_brand` / `pc_window_title`）；连接方式取值域为 `emulator_discovery.EMULATOR_TYPES`（五品牌 + `pc_client`），非法值由 `normalize_emulator_type()` 回退默认品牌。

---

## 四、关键代码片段

### 4.1 当前内容上下文操作

```python
def _update_context_actions(self, _index=None) -> None:
    labels = (
        ("编辑武将", "删除武将"),
        ("编辑攻略", "删除攻略"),
        ("编辑相性", "删除相性"),
    )
    edit_label, delete_label = labels[self._detail_tabs.currentIndex()]
    self._context_edit_btn.setText(edit_label)
    self._context_delete_action.setText(delete_label)
```

> **设计思路：** 身份头部始终只显示一个当前内容编辑入口，删除作为危险低频命令进入“更多”菜单。切换页签只更新操作文字、处理方法和可用状态，不改变原编辑、删除回调及二次确认。

### 4.2 推荐面板 OCR 导入（两遍扫描）

```python
def update_recommendations(self, data: list[dict]) -> None:
    self._ocr_mode = True
    self._current_hero_ids.clear()
    recommendation_data = self._load_recommendation_data()   # 一次性读取快照

    # 第一遍：收集所有已确认武将 ID（保证相性过滤时 8 个 ID 齐全）
    hero_by_slot: dict[int, str] = {}
    for item in data:
        idx = item.get("index", 0)
        name = str(item.get("name", "")).strip() if self._is_confirmed_result(item) else ""
        hero = self._hero_mgr.get_hero_by_name(name)
        if hero:
            self._current_hero_ids.add(hero.id)
            hero_by_slot[idx] = name

    # 第二遍：按槽位填充卡片（未确认 → pending；未匹配 → unknown；已确认 → 数据）
    for item in data:
        idx = item.get("index", 0)
        name = str(item.get("name", "")).strip() if self._is_confirmed_result(item) else ""
        card = self._cards[idx - 1]
        if not name:
            card.set_pending_name(str(item.get("raw_name") or ""), list(item.get("candidates") or []))
            continue
        hero = self._hero_mgr.get_hero_by_name(name)
        if not hero:
            card.set_unrecognized_name(name)
            continue
        card.set_hero(hero)
        self._load_card_stats(idx - 1, name, recommendation_data)
        self._load_card_guide_state(idx - 1, hero.id)

    # 第三遍：所有 ID 齐全后统一加载相性
    for idx, name in hero_by_slot.items():
        hero = self._hero_mgr.get_hero_by_name(name)
        if hero:
            self._load_real_synergies(idx - 1, hero.id)

    self._refresh_combo_strip()         # 实战配队横条 + 卡片角标
    self._apply_medal_rankings()        # 胜率 TOP 1/2/3
```

> **设计思路：** OCR 置信度不参与推荐指数。页面按当前版本三份官方榜单生成快照，卡片以“推荐指数：分数 / 评级”显示，例如“推荐指数：92 / S”；右侧圆形感叹号悬停说明计算口径。胜率、出场或禁用数据缺失时显示“推荐指数：-- / 数据不足”。高相性组合在 OCR 模式下仅显示当前 8 人之间的相性，通过 `_current_hero_ids` 集合和 `_ocr_mode` 标志过滤。未确认槽位走 `set_pending_name()` 显示候选数量与候选名单 Tooltip，仅允许 `_confirm_candidate()` 从白名单 `allowed_names=candidates` 中人工选择，选择后 `resolution="manual"` 写回 `_ocr_results_by_slot` 并重跑 `update_recommendations()`。

---

## 五、接口说明

### 主窗口公共方法

| 方法 | 说明 |
|------|------|
| `reload_data()` | 重新加载所有数据并刷新 UI |

`_load_data()` 由启动与「重载数据」触发：调用 `DataFacade.load_all()` 后检查返回报告中的 `missing_reference` 问题，有则弹「发现数据关联问题」Yes/No 确认；选 Yes 即经 `DataMutationService.repair_missing_references()` 修复失效相性/攻略关联并重载、最后弹信息汇总（删除相性/攻略数、清理攻略关联数），选 No 弹警告保留原始数据；加载异常统一兜底为 `DialogCoordinator.note_load_failed()`（写入 `_data_error` 标记 + 弹告警，弹窗与标记同源，首启向导段 1 读该标记作数据行"加载失败"态）。

### HeroBrowser 公共方法

| 方法 | 说明 |
|------|------|
| `reload_data()` | 重新加载武将列表 |

`HeroBrowser` 在连接 `HeroListPanel.hero_selected` 信号后，会主动读取并展示列表初始选中的首个武将，避免列表构造阶段发出的首项选择信号丢失。

### 3.3.1 卡牌图鉴

主级“资料库”内容页以“资料库”标题建立页面归属，再用浅色下划线式二级切换器提供“武将资料”和“卡牌图鉴”。`CardManagementPanel` 保持紧凑的左侧列表/右侧详情布局：顶部单行工具栏提供搜索、类型、调整状态、重置和更多操作；左栏限制为 240–360px，类型分组显示数量，卡牌行显示名称、ID、牌堆数量及生效中/待核实摘要。卡牌项的默认显示角色保持为空，名称只由自定义行绘制，并通过无障碍文本角色保留语义，避免透明行控件与列表默认委托重复绘制造成文字残影。右侧以单一白色基础资料表面展示名称、类型、牌堆数量、简述和规则详解，版本调整位于其下方；“编辑版本调整”只打开当前卡牌的追加内容编辑，“字段配置”仍位于右上角省略号菜单。切换卡牌后滚动位置回到顶部，回顶回调以详情滚动区作为生命周期上下文，页面销毁时由 Qt 自动取消；详情不产生横向滚动。搜索覆盖基础字段和追加内容，支持类型及加强/削弱、生效中、待核实状态筛选。

追加内容仅由 `CardAnnotationEditDialog` 保存：效果记录可通过“新增效果记录”加入列表，也可点击“编辑”修正已保存记录；修改时保留创建时间并更新修改时间，两个时间字段仅写入数据文件、不在界面展示。底部“保存”会一并收集尚未点击新增按钮的已填写效果表单；效果说明未填时显示中文提示，保存失败时对话框保持草稿。`active`、`pending`、`expired` 分别显示“生效中”“待核实”“已失效”，同时使用成功色、警示色、中性灰和对应左侧强调线；`active` 置顶，其余记录按状态和修改时间排序。`CardFieldSchemaDialog` 支持新增、修改显示属性、停用和归档字段，已有值的字段禁止改类型。归档字段及已失去定义的历史字段在详情页只读保留。卡牌切换时，详情区会递归释放控件和嵌套布局，避免旧卡片的操作栏残留。

### HeroDetailPanel 公共方法/信号

| 方法/信号 | 说明 |
|-----------|------|
| `show_hero(hero_id)` | 显示指定武将详情 |
| `data_changed()` | 数据修改后发射，通知列表刷新 |

### RecommendationPanel 公共方法

| 方法 | 说明 |
|------|------|
| `update_recommendations(data)` | 更新推荐武将数据 |
| `load_from_ocr(ocr_results)` | OCR 识别结果导入 |

### 对话框列表

| 对话框 | 用途 |
|--------|------|
| `SettingsDialog` | API 档案列表 + 运行参数 + 价格配置编辑 |
| `DataManagementDialog` | 备份后批量清空攻略或相性数据 |
| `EmulatorConfigDialog` | 页面装配（导航/双页/页脚）、页头 ADB 总状态与保存编排 |
| `EmulatorDevicePage` | 设备与连接页：ADB 探测/设备列表/连接管理/连通性测试的接线与控件状态 |
| `EmulatorRecognitionPage` | 识别与自动化页：模板选择制作/ROI 识别区域/轮询参数的接线与控件状态 |
| `EmulatorDeviceSection` / `EmulatorTemplateSection` / `EmulatorOcrPollingSection` | 设备、模板和 OCR 参数控件及用户操作信号，不调用业务服务 |
| `BackendChooseDialog` | AI 后端选择（API/浏览器）+ 语料增强（RAG/经典），返回 `(backend, use_rag)` |
| `GuideProgressDialog` | 攻略/相性生成进度显示 |
| `HeroEditDialog` | 武将信息编辑 |
| `GuideEditDialog` | 攻略内容编辑 |
| `HeroRelationSelectDialog` | 搭配推荐武将的搜索多选 |
| `SynergyEditDialog` | 相性评分/维度/说明编辑 |
| `RoiSelectorDialog` | 模板 ROI 区域框选 |
| `BaseHeroSelectDialog`（及其子类 `HeroFetchDialog` / `GuideFetchDialog` / `SynergyPairDialog` / `SynergySingleDialog`） | 武将选择 |
| `SynergyCombosDialog` | 实战配队批量生成配对清单筛选（武将/评级/座次/生成状态），返回 `selected_pairs` |
| `ComboManagementDialog` | 实战配队全量列表 + 增删改，`combos_changed` 通知面板刷新 |
| `ComboEditDialog` | 实战配队新增/编辑表单（双人选择 + 评级 + 座次 + note） |
| `CardAnnotationEditDialog` / `CardFieldSchemaDialog` / `CardFieldEditDialog` | 卡牌追加字段编辑与字段定义管理 |
| `HeroUpdateConfirmDialog` / `HeroDiffDetailDialog` | 公告更新武将确认与本地 vs 官网 diff 详情 |
| `AnnouncementDialog` | 公告列表、全文与百科 diff 只读查看（非模态） |
| `OfficialImportReviewDialog` | 官方榜单导入待复核数据审查 |
| `IndexRefinementDialog` | 索引精化：LLM 建议/人工补全卡牌与武将语料索引字段（curated，重建不覆盖）；审计时效跳转定位 + 过期复核逐站导航 + 批量建议进度小窗（详见 [`./module_rag.md`](./module_rag.md) §4.4） |
| `SuggestProgressDialog` | 批量 LLM 建议非模态进度小窗（进度/失败数/最新完成 + 取消善后，归 `module_rag.md`） |
| `ReadonlyViewerDialog` | 只读长文本查看器（语料内容查看与执行历史回看共用，归 `module_rag.md`） |
| `ProposalItemConfirmDialog` | 元规则提案项审阅窗口（2026-12-19 重写）：左侧证据三页签（变更原文 / 差异对比 / 文档上下文）+ 右侧依据与决定（approved/revised/rejected + 可编辑文本 + 改判），从点开的行起连续审阅；只读的 `ProposalDetailDialog` 并入后删除（详见 [`./module_rag.md`](./module_rag.md) §4.4） |
| `DiffDetailDialog` | 数据段差异详情（行号定位 + Git 风格 diff + 文档过期警示） |
| `CardSyncDialog` | 卡牌百科变更捕获与同步确认（官网手牌库 diff 检查 + 勾选应用） |
| `BaikeIgnoreManagerDialog` | 百科忽略名单管理：查看/恢复被压制的武将与卡牌差异条目 |
| `WhitelistConfigDialog` | 白名单配置：错法观察清单（A+/A/B/C 分类）+ 用户层白名单维护 |
| `DisclaimerDialog` | 免责声明对话框（启动时检查版本并确认） |
| `OnboardingDialog` | 首启向导：三段一页式体检（环境自检 → 模拟器连接 → 试识别），每段独立可跳过 |
| `BackupRestoreDialog` | 备份恢复入口：data/backups 快照浏览、预览差异与一键恢复（整组/单文件），`restored` 信号通知刷新 |
| `SynergyRefreshDialog` | 落后相性刷新：列出已有但落后于武将资料的配对，勾选后返回 `selected_pairs` |

---

## 六、模块间关系

| 方向 | 模块 | 说明 |
|------|------|------|
| 依赖 | `src.data.manager` | 通过 DataFacade 读取/写入数据 |
| 依赖 | `src.data.combo_manager` | 实战配队 CRUD，选将推荐与巅峰赛匹配共用 |
| 依赖 | `src.data.recommendation_index_repository` | 推荐指数快照（胜率/出场/禁用/排序） |
| 依赖 | `src.data.peak_win_rate_repository` | 巅峰赛胜率/出场排行数据 |
| 依赖 | `src.data.hero_classification_repository` | 武将分类（知识库维护页签） |
| 依赖 | `src.business.*` | 连接业务服务的 Signal，触发 fetch_*() |
| 依赖 | `src.business.analysis.recommendation_service` | 推荐指数加载与手动重建 |
| 依赖 | `src.business.analysis.peak_ban_advice` | 巅峰赛禁选建议 |
| 依赖 | `src.business.recognition.peak_select_watcher` | 巅峰赛识别循环驱动 |
| 依赖 | `src.business.recognition.pending_stats` | OCR 未决错法频次记录与人工确认答案收集（白名单治理） |
| 依赖 | `src.business.emulator.emulator_config_coordinator` | 模拟器配置对话框委托配置草稿、设备和模板协调 |
| 依赖 | `src.business.maintenance.data_management_service` | 武将/攻略/相性变更的快照与备份写入 |
| 依赖 | `src.business.maintenance.backup_restore_service` | 备份恢复服务（`BackupRestoreDialog` 消费 `default_targets` / `list_backups` / `preview_backup` / `restore_backup` / `select_group_entries` 等） |
| 依赖 | `src.business.maintenance.corpus_services` | 实战配队/专属牌/分类写路径服务 |
| 依赖 | `src.business.maintenance.classification_suggest` | 武将分类 LLM 建议（后台 worker 调用） |
| 依赖 | `src.business.card_catalog` | 卡牌目录服务（`CardManagementPanel`） |
| 依赖 | `src.business.card_sync` | 卡牌百科变更检查与同步（`CardSyncDialog`） |
| 依赖 | `src.business.announcement` | 公告与百科 diff 检查 |
| 依赖 | `src.business.freshness` | 数据新鲜度判定（`DataFreshnessChip` 消费 `compute_freshness_report()` / `FreshnessReport` / 档位与菜单常量） |
| 依赖 | `src.business.rag.corpus_freshness` | 语料欠账判定（1acaa76：`DataFreshnessChip` 语料状态行、`AiGenerationWorkflow._rag_stale_hint()` 生成前预检、`AnnouncementUpdateCoordinator._corpus_stale_suffix()` 采集 toast 尾串共用 `stale_summary()`） |
| 依赖 | `src.config.env` | 配置文件读取 |
| 依赖 | `src.config.disclaimer_state` | 免责声明状态管理（版本控制与确认记录） |
| 依赖 | `src.config.onboarding_state` | 首启向导状态管理（`mark_step` / `mark_skipped` / `should_show_state`） |
| 依赖 | `src.ocr.*` | 模板管理 + OCR 识别 + 卡位检测 |
| 依赖 | `src.business.recognition.name_resolution` | 白名单静态冲突检查（`find_whitelist_conflicts()` 与 `SAFE_SUBSTITUTION_WHITELIST` 基线表） |
| 依赖 | `src.ui.shared.persist.run_edit_dialog` | 模态编辑对话框的标准保存循环 |
| 被调用方 | `src.main.py` | 应用入口创建 MainWindow 实例 |
| 知识库维护 | [`./module_rag.md`](./module_rag.md) | 知识库维护工作台与索引精化对话框的依赖与被调用方 |

## 七、代码规模（2026-12-07 基线）

- **测试模块数**：196 个含 `test_*` 函数的测试文件（`tests/` 下 py 文件共 200 个）
- **测试用例数**：2469 个 `test_*` 函数（2026-10-11 基线为 145 / 1626，2026-11-21 基线为 194 / 2375，2026-12-01 基线为 194 / 2431）
- **`main_window.py` 行数预算**：639 行（1acaa76 随 `_goto_rag_maintenance` 语料欠账跳转桥接自 630 上调并附注理由）（`FILE_LINE_BUDGETS` 棘轮；审计 G1 切片 4.2a/4.2b 将对话框开启器与菜单构建拆出 `dialog_coordinator.py` / `menu_builder.py`，方法数 49 → 33，原 819 行预算已随拆分收缩；后续忙碌守卫、自动公告检查、数据新鲜度芯片接线、备份恢复/首启向导/相性刷新入口、横幅关闭按钮棘轮上调）

## 八、知识库维护界面（已迁出）

知识库维护工作台、索引精化对话框、元规则面板、以及专属牌 / 卡牌点数 / 装备属性 / 武将分类四个数据源页签已整体迁至 [`./module_rag.md`](./module_rag.md)，此处不再重复。

---

## 九、本轮文档校准（2026-10-06）

自基线 `885ea96`（2026-10-02 校准）以来的变更：

**功能与修复**
- **ComboStrip 信号契约修复**（0ffed36）：`ratings_computed` 由 `Signal(dict)` 改 `Signal(object)`——int 键 dict 打穿 QVariantMap 编译致槽只收到空 dict、"实战 ★评级"角标静默失效；回归测试 `tests/test_combo_strip.py`（详见 3.4 节）
- **资料库编辑 AI 生成忙碌守卫**（eebd622）：主窗口注入 `busy_check` → `HeroDetailPanel._notify_generation_busy()` 在相性/攻略四个编辑删除入口打开对话框前拦截（详见 3.3 节）
- **设备离线计入闲置暂停**（f9f3b53）：`_track_idle_watch()` 对 `RETRYABLE_CONNECTION` 不再清零、按"无进展"累计——消除离线期间闲置暂停永不达成、无限重连刷 ERROR（约 1800 条/小时 → 约 12 条/小时）（详见 3.1.2 节）
- **启动自动公告检查**（c88bf63）：`AnnouncementUpdateCoordinator.auto_check_if_due()` 每日最多一次（`AUTO_CHECK_MARKER = logs/.last_auto_check.json` 标记先写），忙碌/冷却静默跳过，与手动入口同 `check_now` 管线只提示不自动应用；主窗口启动 2 分钟后 `QTimer.singleShot(120_000, ...)` 接线
- **关于对话框版本**（80cc75b）：`dialog_coordinator` 由硬编码 v0.1.0 改读 `app_version()`（`src/config/version.py` 单一来源，当前 1.2.1）
- **截图未落盘提示**（80cc75b）：`peak_select_panel` 截图保存路径为 None 时状态栏改"截图未落盘（保存中或失败，详见日志）"（TONE_WARNING）

**数字口径**
- 测试规模：129 文件 / 1481 个 `test_*` 函数（原 112 / 1350）

---

## 十、本轮文档校准（2026-10-11）

自基线 `0ffed36`（2026-10-06 校准）以来的变更：

**新功能**
- **数据新鲜度芯片**（ae92c1d）：状态栏第三枚常驻胶囊 `DataFreshnessChip`（`src/ui/app/data_freshness_chip.py`，201 行），六路服务信号 + `QFileSystemWatcher` 双路刷新自足、点击弹三组菜单、建议动作经忙碌守卫回接 `DialogCoordinator` 采集入口（详见 3.14 节）；数据来源 `src/business/freshness.py`（449 行，归 module_business.md），测试 `tests/test_data_freshness_chip.py`（279 行 13 用例）
- **实战配队批量生成按配队武将筛选**（1a765da）：`SynergyCombosDialog` 构造签名破坏性变更——新增必选首位 `hero_manager`（对齐同族 `SynergyPairDialog` / `SynergySingleDialog` 传参惯例），`ai_generation_workflow.request_synergy_combos()` 补传；筛选行最前新增“武将:”可编辑下拉（哨兵“全部武将” + `QCompleter` 包含匹配），`_filtered_combos()` 按 `hero_id` 精确匹配两个位置（详见 3.10 节）；新测试 `test_synergy_combos_dialog.py`（109 行 5 用例）

**重构收口（行为不变）**
- **IgnoreableDiffListMixin 骨架收口**（cd97677）：新文件 `src/ui/data_admin/ignoreable_diff_list.py`（108 行），收口 `CardSyncDialog` 与 `HeroUpdateConfirmDialog` 逐字复制且已偏移的忽略入口/详情对比/选中联动骨架；偏移语义提升为钩子（`_detail_dialog_class` / `_ignore_candidate` / `_after_ignore_removed` / `_exec_ignore_manager` / `_ignored_count` 必须实现，`_update_ignore_button_state` / `_summary_text_for` 可覆盖；详情对话框类经钩子取宿主命名空间避免循环导入）。card 版选中即可忽略、入口恒显；hero 版 `ignore_ui_optional=True`（无服务整组隐藏入口）、保留 content_hash 门控与三态 summary（详见 3.8.1 / 3.9 节）；13 项既有用例原样通过
- **公告更新阶段令牌 BusyGate**（76875dd）：`announcement_update_coordinator._phase_in_flight` 裸 bool → `_phase_gate = BusyGate()`（来自 `src/business/recognition/session_guard.py`），完成回调只消费已发起阶段的语义不变（详见 3.9 节）；测试桩同步改 BusyGate
- **页签 QSS 参数化**（b5e8e4f）：`style.py` 新增 `_section_tabs_qss(object_name)`，资料库二级页签与页面内分区页签共用的四条 QSS 规则参数化提取；刻意选参数化而非逗号合并以保留 sectionTabs 在级联中的原有位置，`GLOBAL_STYLE` 渲染逐字节一致；守护测试 `tests/test_style.py`
- **OCR 注释措辞清理**（683fca6）：`main_window.py` 预热注释“Paddle 初始化…”→“OCR 引擎初始化…”，`peak_select_panel.py` L136 同改（纯文档，无行为变化）

**打包态资源归位**（6b21d75）
- **头像两级回退**：`shared/portrait.py` 新增 `find_portrait_path(hero_name)`——运行时可写根 `IMAGES_OUTPUT_DIR`（crawler 新下载头像）优先、随包基线 `IMAGES_DIR` 兜底，扩展序 .png/.jpg/.webp；`load_portrait`（lru_cache 128，`KeepAspectRatioByExpanding` 裁剪式）改复用它；`hero_card_widget._load_portrait` 删自持单根循环改调它但保留 `KeepAspectRatio` 留白式（刻意视觉差异）。动机：frozen 下新下载头像立即可显示；images 不纳入首启部署避免安装体积翻倍
- **faction_colors 换根**：`FACTION_COLORS_FILE` 由 `BUNDLE_ROOT/config` 改 `PROJECT_ROOT/config`（读写均在运行时可写根，frozen 首启部署可改副本），`faction_color_dialog.py` 删本地硬编码改导入（详见 3.4.2 节）

**数字口径**
- 测试规模：145 文件 / 1626 个 `test_*` 函数（原 129 / 1481）
- `main_window.py` 预算 561 → 575（ae92c1d 芯片接线 +14 行；2026-10-06 校准误记 552，基线时实际已因忙碌守卫/自动公告检查接线升至 561）

---

## 十一、本轮文档校准（2026-10-23）

自基线 `a63bc3c`（2026-10-11 校准）以来的变更：

**新功能**
- **首启向导三段体检**（6962151 / 12c7efb）：新文件 `src/ui/app/onboarding_dialog.py`（551 行）+ `onboarding_fixes.py`（45 行）。单页三段布局——① 运行环境（`EnvCheckWorker` 后台跑 doctor 四项离线检查 + 数据三态行，`LIVE_WORKERS` 防 GC 析构 running QThread，`fix_action()` 将开发者 fix 文案映射为中文一键修复按钮，frozen 下安装类命令降级为详情）；② 模拟器连接（懒构造 `EmulatorConfigCoordinator`，多实例下拉选择，`compare_resolution()` 体检分辨率，深链配置返回后整只重建协调器防端口倒退）；③ 试识别（预热门禁 + `WARMUP_HANG_MS=150s` 悬挂复位经 `reset_warmup()`，结果按 `ocr_results` 有无/预热态分派 pass/warn/fail）。`closeEvent` 顺序保护：先置 `_closing` 停新请求再 shutdown 协调器。`DialogCoordinator.open_onboarding()` 外层异常保护（记日志 + 告警后照常收尾，不演变为启动失败）；菜单「帮助 → 重看首启引导」入口（详见 3.15 节）。新测试 `test_onboarding_dialog.py`（664 行）
- **备份恢复入口**（eead74c）：新文件 `src/ui/data_admin/backup_restore_dialog.py`（410 行）。`data/backups/` 自动快照的浏览、预览与一键恢复——顶部 `QComboBox` 切换四类核心数据文件（武将/相性/攻略/实战配队），表格首列「← 当前」伪行 + 其后快照（新→旧，`_relative_time()` 相对描述），选中即预览键级差异（`+N / -M / 改 K 条`）；恢复前自动快照当前状态（双向可回退），`GROUP_KEYS=("heroes","synergies","guides")` 内文件默认整组恢复到同一时间点（跨文件引用一致），非组文件简单单文件恢复；整组恢复逐文件恢复、单文件失败不回滚其余文件，部分失败如实列出成功与失败清单。恢复完成发射 `restored(Signal(str))` 经 `DialogCoordinator._on_backup_restored()` 按数据类型走与导入/清空一致的刷新链（详见 3.16 节）。新测试 `test_backup_restore_dialog.py`（190 行 10 用例）
- **相性指定获取入口拆分**（c4d547a / 2f4a966）：`SynergyPairDialog` 移除策略面板（`_skip_existing_radio` / `_overwrite_existing_radio`）改为状态标注 + 自动组装——新增 `SynergyStatus(Enum)` 枚举（`MISSING`/`OUTDATED`/`CURRENT`），`_build_status_map()` 逐武将汇总名下相性记录状态（无记录=未生成、任一落后=待更新、否则最新），`_list_item_text()` 在列表项标注状态（纯信息展示不可筛选）；`_build_selected_pairs()` 按"缺啥补啥"策略组装精确配对清单（缺失的补、落后的刷、最新的不动），`selected_pairs` 取代 `selected_heroes` 作为输出；`_pair_breakdown()` 返回 `(总组数, 将生成数)` 实时统计。新增 `SynergyRefreshDialog`（200 行，独立 `QDialog` 不继承 `BaseHeroSelectDialog`，列表项是配对而非武将）：构造时经 `SynergyManager.list_outdated_synergies()` 预计算所有已有但落后于武将资料的配对（跳过引用武将已删除的孤儿记录），按最后生成日期升序展示（日期无法解析视为最旧排最前），支持按武将名搜索（命中任一侧即显示）、全选/清空、逐行勾选。`AiGenerationWorkflow.request_synergy_pair()` 改为消费 `selected_pairs` 经 `fetch_pairs_list()` 恒定 `overwrite=True` 提交；新增 `request_synergy_refresh()` 同链路。菜单文案：`synergy_pair` 由「指定获取」改「指定配对计算」，新增 `synergy_refresh`「落后相性刷新」（详见 3.2 / 3.10 节）
- **公告管理器启动加载**（788e297）：`AppServices.__init__` 新增 `announcement_manager.load()`——此前漏加载让磁盘上的已处理状态不可见，已 applied 的公告每次检查都被当新公告重新入库、反复提示待更新
- **公告检查忙碌/冷却提示**（0fff5e2 配套）：`AnnouncementUpdateCoordinator.check_announcements()` 新增 `is_busy` 拦截（"公告检查正在进行中"）与 `cooldown_remaining` 拦截（"检查过于频繁，请 N 秒后再试"）；`AnnouncementDialog.check_requested` 由直连 `service.check_now()` 改经 `check_announcements()`——直连会在冷却期静默无反馈
- **公告更新作废阶段令牌修复**（0fff5e2 配套）：`_abort_pending_phases()` 中 `_phase_gate.release()` 改 `reset()`——作废的是在途阶段的占用、非持有者释放
- **抓取子进程退出保护**（VUL-B2-002）：`AppServices` 新增 `shutdown_fetch_services(timeout_ms=2000)`——`cancel()` 三个抓取服务后，经 `QCoreApplication.instance().processEvents()` 事件循环泵最多等待 `timeout_ms` 让进程树真正退出（QProcess 随父对象析构不杀子进程树：browser 模式下 Playwright 的 Edge/node 会孤儿化并锁住 `data/edge_profile`，下次浏览器模式启动报 locked）；`MainWindow.closeEvent` 调用
- **知识库维护的关闭前确认**（2026-12-20）：`MainWindow.closeEvent` 开头先问 `_rag_maintenance.confirm_close()`（精简版没有这一页，静略）——维护任务进行中或精化页有未保存的修改时弹「知识库维护尚未完成」，用户选否则 `event.ignore()` 留在窗口、退出收尾都不做；选是则由面板中止任务，并像抓取服务一样用事件循环泵等进程树退出（至多 3 秒）再放行。确认文案与善后都在面板，主窗口只多一次询问。2026-12-22 起确认范围补上武将分类页的未保存修改与在途的 LLM 建议归类（后者确认后取消，线程在进程退出前等它结束，见「分类建议 worker」）
- **数据加载失败标记外移**（配套首启向导）：`DialogCoordinator` 新增 `_data_error` 属性 + `note_load_failed()` / `clear_data_error()`；`MainWindow._load_data()` 失败时经 `note_load_failed()` 写入标记并弹告警（弹窗与标记同源）；首启向导段 1 读该标记作数据行"加载失败"态（详见 3.15 节）
- **武将编辑/删除忙碌守卫补全**（配套）：`HeroDetailPanel._on_info_edit()` / `_on_info_delete()` 新增 `_notify_generation_busy()` 前置调用——与攻略/相性编辑一致，生成中禁止编辑避免数据覆盖（原仅攻略/相性四个入口有守卫）
- **相性忙碌态扩展**：`MainWindow` 构造 `HeroBrowser` 时 `busy_check` 回调新增 `synergy_service.reloading` 分支——相性数据重载期间同样拦截编辑，文案"相性数据重载"

**修复（第一梯队，0fff5e2 配套）**
- **攻略/相性失败后内存重载**（VUL-B4-001）：`_on_guide_error()` 新增 `guide_manager.load()` + `guides_changed.emit()`；`_on_synergy_error()` 新增 `synergy_service.reload_from_disk()`——失败或看门狗超时前可能已有分批提交的数据落盘，重载保持内存与磁盘一致、避免后续保存以旧盖新
- **卡牌告警累积**：`CardSyncDialog._on_check_finished()` 新增 `_append_warning(result)` 方法——收尾阶段的非致命问题（如基线落盘失败）追加到结果行末尾（`⚠ {warning}`），不覆盖 diff 文案
- **推荐指数读取降级**：`RecommendationData` 新增 `load_error` 字段；`RecommendationPanel._load_recommendation_data()` 失败时返回带 `load_error` 的快照而非空数据；`_report_load_error()` 在 `init` 与 `rebuild` 后调用 `_show_error_notice("推荐指数读取失败", load_error, "rebuild")`，避免与"确实没数据"混淆
- **推荐指数重建后状态回读**：`_on_rebuild_completed()` 不再硬编码 `set_index_stale_notice(False)`，改以重建后回读的真实 `recommendation_data.indexes_stale` 为准（数据层只在写入规范快照路径时才清标记）；`mark_recommendation_indexes_stale()` 构造新 `RecommendationData` 时补传 `load_error`
- **胜率字段名修正**：`recommendation_panel.py` 将 `recommendation_data.win_rates` 改 `recommendation_data.win_rate_percent`（字段名与业务层对齐）
- **奖牌计算修正**：`_apply_medal_rankings()` 改为只在本局已识别武将之间比较（`derive_win_rate_ranks()` 按武将名排序），同分不随 OCR 槽位序漂移；新增 `MEDAL_LIMIT = 3` 常量
- **轮询弃单（VUL-B3-002 配套）**：`PollCoordinator._wait_for_ocr_task()` 超时后调 `ocr_task.abandon()` 置取消并释放整帧引用，滞留队列的任务不再执行过期识别、不写 `latest.json`/错法频次
- **轮询异常兜底**：`do_poll_work()` 新增 `except Exception` 分支——未预期异常必须回写 `complete_poll(generation, RETRYABLE_CAPTURE, "轮询内部异常，详见运行日志")`，否则 `OcrService` 的在途忙碌闸永久占用、`begin_poll` 永远被拒、轮询静默卡死
- **免责声明补条**（637102b 配套）：`disclaimer_dialog.py` 新增第 8 条——程序化自动访问外部网站（AI 网页模式、官网采集）的合规风险说明；`_DISCLAIMER_ITEMS` 由 7 条增至 8 条
- **DataManagementDialog 忙碌守卫传递**：`DataManagementService` 构造新增 `is_busy=is_generation_busy` 参数，与对话框层的 `is_generation_busy` 回调一致传递到服务层

**数字口径**
- 测试规模：191 个含 `test_*` 函数的测试文件 / 2306 个 `test_*` 函数（原 145 / 1626；`tests/` 下 py 文件共 195 个）
- `main_window.py` 预算 575 → 575（本轮新增入口（备份恢复/首启向导/相性刷新）经 `DialogCoordinator` / `AiGenerationWorkflow` 委托，主窗口新增 3 个 `_actions` 键映射 + 1 行 busy_check 回调扩展，预算维持）

---

## 十二、本轮文档校准（2026-10-25）

自基线 `a63bc3c`（2026-10-23 校准）以来的变更（覆盖 366303c / 8c0f871 / 8f2e70a / feee42b / 514b4f8 / 4eb3445 / ed8b4ac 中涉及 UI 的部分）：

**设备配置页双形态（8f2e70a / feee42b / 514b4f8 / 4eb3445 / ed8b4ac）**——新增 §3.17
- `ui/configuration/emulator_device_page.py`（+166 行）：页顶「模拟器 / 官方 PC 客户端」连接类别单选（用户点击才触发，程序装载不产生副作用）；PC 形态隐藏品牌行与 ADB 区块、跳过 ADB 自动探测、连接状态标签按形态展示；设备下拉复用为 PC 窗口候选列表（枚举三态填充、唯一窗口自动选定、720p/900p 档位放行附非阻断提示）；品牌切换记忆（`emulator_brand`）与重复切换判无操作
- `ui/configuration/emulator_config_sections.py`（+129 行）：品牌行五家下拉（`EMULATOR_BRANDS`，展示名不带版本号）+ 特性 ⓘ 悬停提示（`EMULATOR_HINTS`，enter/click 主动 `QToolTip.showText`——原生悬停驻留在真机不出 tooltip）+ 按所选方式联动
- `ui/configuration/emulator_config_dialog.py`：配置持久化链路 12 键 → 14 键（`emulator_brand` / `pc_window_title`）
- `ui/app/onboarding_dialog.py`：首启向导第二步补充官方 PC 客户端直连说明（需先安装客户端并以窗口化模式运行）
- 连接域业务侧变更（`CaptureConnectionManager` 双形态、事件文案分立）记录于 [`./module_business.md`](./module_business.md)；探测层与 `pc_client.py` 记录于 [`./module_capture_ocr.md`](./module_capture_ocr.md)

**本轮其余 UI 文件**（主窗口、推荐面板、浏览器、巅峰赛面板等）无代码变更。

## 十三、本轮文档校准（2026-11-06）

自基线 `ed8b4ac`（2026-10-25）以来共 13 个提交（至 `65dff21`），本模块受影响项：

- **`mumu_config_*` → `emulator_config_*`**（`3615e54`）：`ui/configuration/mumu_config_dialog.py` / `mumu_config_sections.py` / `mumu_device_page.py` / `mumu_recognition_page.py` 全量改名为 `emulator_*`——本文档已使用新名，无残留旧路径
- **`chinese_translator.py` 下沉 `ui/shared`**（`350191b`）：自 `ui/app/` 迁入 `ui/shared/`，破除组合根包级环；`CheckableComboBox` 弹层关闭改为仅隐藏不释放
- **武将分类与专属牌面板自 `library` 迁入 `maintenance`**（`977a8dc`）：`library/classification/` → `maintenance/classification/`、`library/hero_classification_panel.py` → `maintenance/`、`library/special_cards_panel.py` → `maintenance/`
- **元规则面板四页签拆分出仓**（`977a8dc`）：`rule_doc_panel.py`（原 879 行）拆出 `ui/maintenance/rule_doc/`（`audit_tab.py` / `diff_tab.py` / `pending_tab.py` / `proposal_tab.py` 四子页签），面板本体瘦身
- **新增 `ui/shared/dirty_guard.py`**：脏数据守卫
- **PC 客户端直连入口暂隐藏**（`f48c9b0`）：`EmulatorDevicePage` 顶部「官方 PC 客户端」单选项隐藏，详见 §3.17；采集与识别链路零改动
- 主窗口、推荐面板、武将浏览器、巅峰赛面板、对话框体系等其余 UI 延续 2026-10-25 基线，无行为变更

## 十四、本轮文档校准（2026-11-14）

自基线 `65dff21`（2026-11-06）以来共 11 个提交（至 `d1ff679`），本模块受影响项：

- **帧静止整拍跳过**（`9dea904`）：`poll_coordinator.py` 每拍指纹判同且上一拍同任务集全部健康拒识时整拍跳过识别（含 `match_guide` 兜底 OCR），见 §3.1.3；指纹计算不再受 `mumu_ocr_poll_idle_pause` 开关控制（同时服务闲置暂停与本跳过）
- **选将冷却期探测**（`d1ff679`）：冷却中的活跃任务经 `OcrService.due_probe_tasks()` 进入仅模板匹配的轻量探测，拒识即提前解除冷却，见 §3.1.1 冷却期探测段；`PollTaskResult` 新增 `probe` 字段，探测命中只维持冷却不走命中路由
- 其余 UI 文件无代码变更；`df113e0`（capture 域表面债）与测试域两笔迁移（`38fee32` / `3dea9b3`）均不触及 `src/ui/`

## 十五、本轮文档校准（2026-11-18）

自基线 `d1ff679`（2026-11-14）以来共 4 个提交（至 `a5fde97`），本模块受影响项：

- **公告横幅关闭按钮与状态指纹**（`925aa25`）：`main_window.py` 横幅装配新增「×」关闭按钮（`ROLE_GHOST`；行数预算 626→630，重弹判定全部内聚协调器）；`announcement_update_coordinator.py` 新增 `dismiss_banner()` 与 `_update_banner_fingerprint()` 状态指纹（已见 stable_key 集合 + 百科差异总量 + READY 计数，先判后记），重弹三条件与"只认变多"口径见 §3.9；`test_architecture.py` 预算棘轮同步上调
- **配队导入完成提示框与 worker 引用治理**（`925aa25` / `40c4666`）：`combos_import_dialog.py` 新增 `_show_result_box()` / `_build_summary()` 完成弹窗（含写入 0 条也弹），`_on_accept` 补连 `worker.finished → _on_worker_finished` 摘除 deleteLater 悬空引用（消除关窗与二次导入崩溃），见 §3.10
- **武将归类变更跨页签联动**（`5f5268c`）：`hero_classification_panel.py` 的 `_hero_tab.changed` 改接 `_on_hero_tab_changed()`（刷新分类管理详情 + 标记未保存），见 §3.10 分类建议 worker 段
- **文件树勘正**：`hero_classification_panel.py` 与 `classification/` 三页签自 `977a8dc` 起已迁 `src/ui/maintenance/`（文档归 [`./module_rag.md`](./module_rag.md)），§二文件树 library/ 块残留条目本轮移除
- 其余 UI 文件无代码变更；本轮新增测试（横幅指纹回归 / 导入完成弹窗 / 分类面板与仓储用例）随对应模块入档

## 本轮文档校准（2026-11-20）

自基线 `a5fde97`（2026-11-18）以来共 9 个提交（11-19 至 11-20，至 `1acaa76`），本模块受影响项：

**公告更新武将粒度精确消费**（`e435cb0`）——见 §3.9
- `HeroUpdateConfirmDialog`：`update_new` 字段移除，`selected_candidates`（勾选候选全量）与 `selected_ids`（含新增武将官网 id）一同输出——所见即所得，勾选即采集目标；副标题改"未勾选的保留本地内容，下次检查仍会提示"；无采集目标候选灰显禁勾（官网不可用且本地未收录，tooltip 标注原因），`_select_all` 跳过禁勾项；与官网内容一致候选默认不勾
- `AnnouncementUpdateCoordinator`：新增 `_pending_consume` 勾选名单传递链（对话框 → 阶段机 → 完成回调），`_pending_phases` 收敛为单阶段 `[("specific", ids)]`（`incremental` 阶段移除）；采集成功后 `_filter_consumed_diff()` 按名单精确消费内存 diff（id 优先按名兜底）；`_announcement_names()` 横幅标签过滤已消费武将；全取消 toast 引导使用忽略名单
- **官网获取失败降级提示**（`4ff8d68`）：确认框新增 `official_ok` 参数（默认 True 兼容旧 payload），`False` 时顶部 `NoticeBanner` 警告提示条统一解释降级三项异常（摘要缺失/忽略禁用/无采集目标禁勾）；协调器消费此前仅赋值未读取的 `official_ok` 字段，弹框前状态栏说明原因并透传

**语料欠账采集联动提醒与生成前知情提示**（`1acaa76`，P0-2）——判定核心 `corpus_freshness.py` 见 [`./module_rag.md`](./module_rag.md)
- `AiGenerationWorkflow._rag_stale_hint(use_rag)`：生成前毫秒级预检语料欠账，攻略/相性进度框常驻黄字知情提示「生成内容可能不含最新调整」；经典模式、RAG 关闭、语料与索引全部最新均不提示，全程不阻断生成（见 §3.6）
- `GuideProgressDialog` 构造签名新增 `rag_stale_hint=""` 参数，独立黄字常驻标签（不被流式输出覆写）
- `AnnouncementUpdateCoordinator._corpus_stale_suffix()`：采集成功 toast 按语料欠账追加「N 项语料待重建（前 3 个任务名等）」尾串，公告多阶段与普通采集两条成功路径全覆盖，无欠账保持原文案
- `DataFreshnessChip` 新增 `rag_maintenance_requested` 信号与菜单「语料状态」可点跳转行（见 §3.14）；`MainWindow._goto_rag_maintenance()` 桥接（行数预算 630→639，切页回调自动刷新面板状态）
- 维护台本体（向量索引左栏项 / 执行历史回看 / 只读查看器 / 索引精化定位导航 / 建议进度小窗）记录于 [`./module_rag.md`](./module_rag.md) §3.10 / §4.4
- 架构棘轮：`main_window.py` 630→639；代码规模 194 文件 / 2375 个 `test_*` 函数（新增 `test_hero_update_confirm_dialog` 扩展 / `test_ai_generation_workflow` 预检用例 / `test_data_freshness_chip` 跳转行三态 / `test_announcement` 部分消费与降级用例等）

## 本轮文档校准（2026-11-21）

自基线 `1acaa76`（2026-11-20）以来共 4 个提交（至 `e7e59b0`），本模块受影响项：

- **`DataFreshnessChip` 菜单「监测项」开关**（`e7e59b0`，见 §3.14）：5 个 checkable 开关按可见性裁剪，取消项完全退出判定与显示；`_toggle_item` 最后一项守卫 → 单键集合增删 → `save_env_file` 原子写回 `DATA_FRESHNESS_DISABLED_ITEMS` → 成功 `_refresh()`；写失败 toast 不保留（无 pending 态无回滚）；`_add_corpus_section` 叠加 corpus 静音条件。行数 201 → 295（架构棘轮同步）
- **`AnnouncementUpdateCoordinator._on_hero_update_prepared()` 全不勾零消费**（`2448bc7`，见 §3.9）：全不勾+确定不再调 `mark_applied()` 整批消费（该分支已从服务/数据层删除），公告与差异原样保留、零消费故无需刷新横幅/对话框；采集成功 toast 尾串追加「未勾选的武将下次检查仍会提示」与界面承诺对齐
- **降级模式 toast 分流**（`6a9a35d`）：全不勾 toast 按 `official_ok` 分流文案——正常模式引导忽略名单入口（可达），降级模式只说明「官网数据获取失败，本次未做更改，下次检查仍会提示」（忽略入口在降级模式下已禁，不给不可达的指引）
- **修正的失效描述**：§3.9 与上文 2026-11-20 校准节中「全取消 toast 引导使用忽略名单（已保留本地武将内容…）」为 `e435cb0/4ff8d68` 时的行为，已被 `2448bc7/6a9a35d` 取代——现行行为以本节与 §3.9 为准
- `MainWindow` / 对话框体系其余链路无变更；维护台双运行器互斥（`f27dfe3`）记录于 [`./module_rag.md`](./module_rag.md)

## 十六、本轮文档校准（2026-12-01）

自基线 `e7e59b0`（2026-11-21）以来共 8 个代码提交（11-22 至 12-01，至 `99d0d78`），本模块受影响项：

- **冷却期探测去抖**（`a2eee24`，见 §3.1.1）：连续 `PROBE_LEAVE_CONFIRM_TICKS = 2` 拍探测拒识才提前解除冷却——单拍拒识可能只是弹窗/动画短暂遮挡模板区域，据此解除后下一拍重新命中会走完整命中路由；`_probe_reject_count` 仅路由线程读写，探测命中或非探测结果即归零。配套**帧静止整拍跳过例外**（见 §3.1.3）：上一拍探测拒识尚待确认时（`_last_probe_rejected`）不跳过，否则画面静止时确认拍永远等不来；`_reset_idle_watch()` 同步清空该字段
- **公告检查失败不覆盖已知差异**（`4ed102b`，见 §3.9）：`_on_check_finished` 仅 `baike_ok=True` 才更新 `_last_diff`——百科没取到的检查（公告或百科拉取失败）的 diff 是空占位而非「没有差异」，按空覆盖会清空内存清单并让横幅指纹记 0，下次成功检查的差异「变多」会把用户已关闭的横幅自己顶回来
- **公告消费按实际落盘武将收口**（`78d98e2`，见 §3.9）：`_split_written()` 以 `HeroFetchService.written_hero_ids` 分出已更新候选（子进程未回报时全部不消费），未落盘武将经日志 warning 与 toast 说明；普通指定采集成功 toast 同样附「N 个所选武将未能更新」提示（落盘回报行产出链见 [`./module_business.md`](./module_business.md) §3.1）
- **确认框提示口径统一**（`a2eee24`，见 §3.9）：全不勾 toast 基础文案「本次未更新任何武将，下次检查仍会提示。」按 `official_ok` 加前缀、按候选 `content_hash` 可达性加忽略指引；副标题忽略指引仅在忽略入口存在且可用时给出；详情按钮初始禁用、按选中候选是否含官网全文启用；忽略按钮 `official_ok` + `content_hash` 双门控；`_show_detail` 对被禁用入口双击不绕过（`ignoreable_diff_list.py` 统一守卫）
- **监测项守卫只数可判项**（`78d98e2`，见 §3.14）：`_toggle_item` 最后一项守卫排除 corpus（仅静音提示，不计入「至少一项」也不受其限制）；监测项开关写回兼容非 UTF-8 `config.env`（`UnicodeDecodeError` 单独提示另存为 UTF-8）
- **索引精化范围按钮魔法索引解耦**（`195f212`）与**批量建议迟到结果隔离消费**（`a2eee24`）记录于 [`./module_rag.md`](./module_rag.md) §4.4
- 行数棘轮：`poll_coordinator.py` → 599（去抖状态）、`announcement_update_coordinator.py` → 499（`_split_written` 与检查失败守卫）、`index_refinement_dialog.py` → 908（stray 结果分支）；`main_window.py` 639 不变
- 代码规模：194 文件 / 2431 个 `test_*` 函数（新增公告括号名/空匹配收口/落盘回报行/探测去抖/迟到结果隔离/确认框口径等用例）
- 其余 UI 文件（主窗口拓扑、推荐面板、浏览器、对话框基类、首启向导、备份恢复）本轮无行为变更

## 十七、本轮文档校准（2026-12-07）

自基线 `99d0d78`（2026-12-01）以来共 4 个代码提交（12-02 至 12-03，至 `a5eca65`），本模块受影响项：

- **官方数据导入对话框双页签**（`8d8bd62`，见 §2.1）：`OfficialDataImportDialog` 改为「图片导入 / 官网接口导入」双页签（`QTabWidget`，`_API_TAB_INDEX = 1`），默认停在图片导入、原图片链路不变；`_start_import()` 按页签分流——官网页走 `_start_api_import()`（禁用页签 + 不定进度「正在从官网获取...」），图片页维持原路径；新增 `_on_api_progress` / `_on_api_completed` / `_on_api_failed` 三槽消费 `OfficialApiImportService` 信号，完成 Toast `_format_api_summary` 显示数据期与各板块各榜条数（单榜板块不重复榜单标题），失败弹可操作原因并停留本页可直接重试；忙碌时禁用页签切换，`reject()` 关闭拦截扩展为 `image_running or api_import_service.is_busy`；信号随对话框建立/销毁连接（`finished → _disconnect_api_signals`，应用级共享服务不随对话框析构）
- **组合根接线**（`8d8bd62`）：`AppServices` 新增 `official_api_import_service = OfficialApiImportService()`（应用级共享单例）并纳入 `setParent` 清单；`DialogCoordinator.open_official_data_import()` 构造对话框时注入该服务（`OfficialDataImportDialog(capture_service, api_import_service, parent)`）
- **数据新鲜度芯片建议文案**（`8d8bd62`）：榜单过期建议由「建议通过 OCR 导入」改为「建议通过「官方数据导入」更新最新榜单」（`_ADVICE_ROWS["rankings"]`，不再只指 OCR 图片路径）
- 公告解析加固（`ac7ef30` / `4a614a1`，`announcement.py` 正则与 `audit_service` 分流）记录于 [`./module_scraper.md`](./module_scraper.md) / [`./module_rag.md`](./module_rag.md)；`char_info_cache.json` 重建记录于 [`./module_data.md`](./module_data.md)
- 测试同步：`test_official_data_import_dialog` 扩展 5 例（双页签分流 / 忙碌拦截 / API 完成 Toast / 失败恢复），`test_main` / `test_dialog_shell` 构造参数接线同步

## 本轮文档校准（2026-12-23，12-08 至 12-23 汇总）

自基线 `a5eca65`（2026-12-07）以来至 `7bcaa6e`（2026-12-23）。知识库维护页的大改版（语料有效性判定工作台、本周待办条、页内工作区宿主、任务状态中枢与结果条、提案工作台改造、索引精化「待复核」范围与 pane 三件套）属 `src/ui/maintenance/`，按 §二约定整体记录于 [`./module_rag.md`](./module_rag.md)（3.11/3.12/3.13 与 2026-12-17 至 12-20 各校准记录），本节只登记本模块直属文件的变化：

- **主窗口关闭前确认**（`cc5f1ee` / 12-22 补武将分类页，见 §3.1）：`MainWindow.closeEvent` 开头先问 `RagMaintenancePanel.confirm_close()`——不可取消的任务（写母本的合入/应用差异）拒绝关闭；可取消任务确认后 `_abort_run()` 并泵事件循环等进程树退出至多 3 秒（口径同抓取服务退出等待）；精化页未保存修改或在途 LLM 建议确认后经 `MaintenanceWorkbenchHost.shutdown() -> IndexRefinementDialog.release_suggestions()` 中止建议线程（`f3965be`：建议线程随窗口销毁会进程崩溃）；武将分类页未保存修改/归类在途同样先问、确认后取消。返回 False 即 `event.ignore()`，退出收尾不做
- **`hero_update_requested` 桥接**（`40aa67f`）：维护面板本周待办条「去更新武将数据」经 `RagMaintenancePanel.hero_update_requested -> MainWindow -> AnnouncementUpdateCoordinator.open_announcement_dialog` 直达公告更新对话框——更新入口只在主窗口，面板不自持公告协调器
- **状态栏知识库任务胶囊**（`b10e546`，见 §2.1 `StatusChips` 段已更新）：`StatusChips` 新增第三枚动态胶囊——`set_maintenance_state(state, text)`（running 蓝=任务名+计时、failed 红=保留到点击或下次任务开始、其余隐藏），状态源 `RagMaintenancePanel.task_state_changed`，点击 `maintenance_clicked -> _goto_rag_maintenance`；只有长任务（语料/索引/分诊/预判）进行中才上报，秒级检查/同步/合入不占胶囊（`be2638f` 收口）
- **AI 生成前欠账预检补强**（`b10e546`，见 §3.6.1 预检段按新口径理解）：`AiGenerationWorkflow._rag_stale_hint()` 在原「语料待重建 / 索引待同步」黄字知情分支前新增**索引不可用分支**——`corpus_freshness.stale_summary().index_status ∈ {未构建, 未完成}` 时提示「本次生成不使用语料增强」并指路「知识库维护 → 重建语料+索引」（这两种状态检索拒绝服务，性质是「不可用」而非「可能过时」）；其余分支（待同步含编码器指纹不符 → 黄字知情提示，不阻断生成）口径延续
- **实战配队导入「按武将导入」页签**（`7bcaa6e`，见 §3.10）：`CombosImportDialog` 分「全量导入」（默认，本地有源中无会被移除）/「按武将导入」（不删除任何已有配队）双页签，源文件行在页签外共用；按武将页签复用 `BaseHeroSelectDialog` 选人、已选标签可移除、未选置灰禁用「执行导入」；导入在 `_ImportWorker(QThread)` 后台执行（`_LIVE_WORKERS` 防 GC 析构），启动时定下模式并锁页签；`_on_browse` 补写 QSettings `combos_import/last_dir`（此前只读不写、目录记忆从未生效）；完成摘要框含「按指定武将导入（N 名）」+ 每武将命中数 +「本次导入未删除任何已有配队」。服务层合并语义见 [`./module_business.md`](./module_business.md)
- 其余直属文件（推荐面板、武将浏览器、对话框基类、首启向导、备份恢复、公告确认框、数据新鲜度芯片）本轮无行为变更；行数与测试规模口径见代码规模台账


## 本轮文档校准（2026-12-23 晚）

`cfe06a4` + `cfa4453` 全部落在知识库维护域（交互细节记录于 [`./module_rag.md`](./module_rag.md) 2026-12-23 晚校准节），本模块直属文件仅一处行为相关变化：

- **角色按钮禁用态配色**（`cfe06a4`，见 §2.1 已更新）：`style.py`（1286 → 1318 行）为四类角色按钮补各自 `:disabled` 配色（实心角色沿用基础禁用态三项配色、ghost 保持无边框只把文字调淡），规则排在各角色 `:hover / :pressed / :checked` 之后防被盖回角色配色——2026-12-19 校准登记的「主按钮禁用态」已知遗留根治；`test_style.py` 新增规则顺序与离屏渲染守护用例。知识库维护台左栏行禁用置灰与光标切换（`maintenance_workspace.py` 445 行）属 `src/ui/maintenance/`，见 module_rag.md
