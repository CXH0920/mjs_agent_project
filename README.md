# 名将杀 Agent

[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](environment.yml)
[![Tests](https://img.shields.io/badge/Tests-2431%20funcs-brightgreen.svg)](.github/workflows/verify.yml)
[![Code Style: Ruff](https://img.shields.io/badge/Code%20Style-Ruff-261230.svg)](pyproject.toml)

一个基于 **OCR + RAG** 的多模态桌面应用，以《名将杀》手游为应用场景，定位为**资料查阅与复盘学习辅助工具**。项目重点探索：

- **多模态屏幕识别**：模板匹配前置过滤 + RapidOCR 识别 + 汉字特征库名称纠错
- **RAG 语料分层架构**：ODS/DWD/mart 三层数仓分层，语料任务单一事实源调度与版本戳
- **多供应商 LLM 集成**：API（多供应商档案）+ 浏览器自动化双后端，RAG 语料增强生成
- **桌面应用工程化**：PySide6 + PyInstaller 双模式打包，CI 集成与发版烟雾测试流水线

> ⚠️ **使用须知**
>
> 本项目为**个人技术探索与作品集展示**项目，与《名将杀》游戏运营方无任何关联，仅供个人学习、研究、技术交流使用：
>
> 1. 禁止商业使用；
> 2. 禁止外挂化改造（自动点击、进程注入、内存修改、hook、反作弊绕过）；
> 3. 采集数据仅限本地使用，禁止二次发布；
> 4. 武将头像默认从官网下载用于本地展示，AI 生成内容仅供参考，法律风险请自行评估。
> 5. 屏幕截图数据（模拟器与官方 PC 客户端）仅供个人学习研究使用，禁止二次发布。
> 6. 功能定位为**资料查阅与复盘学习辅助**：仅读取屏幕上已完整呈现的画面信息做本地识别、整理与查询，不向游戏发送任何输入、不自动执行任何游戏操作；游戏中的全部决策与操作均由玩家本人完成，工具不代为决策、不代为操作。
>
> 详见 [LICENSE](LICENSE)（附加使用条款）与 [TERMS.md](TERMS.md)。桌面应用将在首次启动或条款更新后展示免责声明，确认后进入。

---

## 技术亮点

1. **多模态屏幕识别** — OpenCV 模板匹配作前置过滤（<50ms，粗扫单档探测判否：基准缩放一档低于判否线即整段判否，逼近判否线才展开多档兜底），命中后才执行 RapidOCR 全屏识别；基于四角号码、部首、笔画、拼音的汉字特征库做 OCR 名称纠错；轮询全程内存处理不写磁盘，多板块共享一次截图。
2. **双形态图像源** — 模拟器 ADB 截图（五品牌：MuMu/雷电/夜神/逍遥/蓝叠，`emulator_discovery/` 函数式注册表探测 + 端口段兜底 + 进程反查，五品牌探测全部 <1s）或桌面窗口画面只读采集（面向窗口化运行的本地应用；**该入口暂隐藏**，自动识别暂缓适配，恢复一行可见性）；两种采集会话接口对齐，下游 OCR 管线无感复用。
3. **RAG 语料分层架构** — ODS（官网原始 JSON / 官方榜单）→ DWD（10 种语料任务加工，`task_defs.py` 单一事实源）→ mart（生成注入语料与检索索引）三层数仓分层；语料块携带 `as_of`/`is_current` 版本戳，检索层默认只召当前版本，过时块带失效原因；语料/索引新鲜度判定下沉 `corpus_freshness.py` 单一事实源（维护台左栏状态、数据新鲜度芯片「语料状态」行、生成前毫秒级预检三消费方同源）。
4. **多供应商 LLM 集成** — API 模式（httpx + 多供应商档案：deepseek / openai / ollama / openai-compatible）与浏览器自动化模式（Playwright + Edge）双后端，输出格式一致；429 限流退避、token 拆分统计与费用预估。
5. **测试与交付工程化** — 194 个测试模块 / 2431 个测试函数；CI 以 pytest-xdist 并行执行 + 60 秒单测超时兜底，xdist worker 原生崩溃类失败（SIGSEGV）按日志签名串行重跑一次兜底；ruff 静态检查前移至 pre-commit 本地门禁；PyInstaller 精简/完整双模式打包配发版烟雾测试（精简包自带 RAG，torch/transformers 已整体退出打包链）。
6. **RAG 编码器 ONNX 化** — bge-small-zh-v1.5 经 torch 导出为 ONNX（opset 18），运行期仅依赖 onnxruntime + tokenizers（torch/transformers 退出打包链）；侧车哈希自校验、缺件熔断，索引建库盖编码器指纹章、建连与增量同步前双端比对（缺章/失配拒绝服务并指引重建），对齐门禁（fp32 逐条余弦 ≥0.999 / top-30 重合 ≥29/30）保证与 ST 语义等价，发版流程强制「语料-索引-编码器」同源。
7. **B1 RapidOCR 双套件** — paddle 全栈退役，PP-OCRv6-small 主引擎 + PP-OCRv4-mobile 复核引擎（均 ONNX/CPU，rapidocr 3.9.2）；对未决识别槽位由复核引擎做候选内确认；惰性加载+失败熔断，模型缺失不联网下载（v4 三件套经 `fetch_recheck_models.py` 官方清单预取）。
8. **白名单治理** — OCR 未决错法频次记录（60 秒节流窗口）+ 人工确认答案收集，用户层白名单维护界面含静态冲突检查与即时生效。
9. **轮询闲置自动暂停与帧静止跳过** — 整帧降采样指纹（32×18 灰度，576 字节）MAD 阈值判闲，连续 5 分钟无画面变化自动暂停，三路交互恢复；画面未变且上一拍同任务集全部拒识时整拍跳过识别（同一帧结论必然相同）；选将冷却期以仅模板匹配的轻量探测跟踪页面状态，连续 2 拍拒识才提前解除冷却恢复全速识别（单拍拒识可能只是弹窗/动画短暂遮挡）。
10. **首启向导三段体检** — 环境自检 → 模拟器连接与分辨率体检 → 试识别，一页式对话框；任一步失败给出唯一可点修复动作，界面明示「本工具只读屏幕，不操作游戏」；状态持久化到 `config/.onboarding_state.json` 且版本感知，跳过或完成不再打扰，可从「帮助 → 重看首启引导」找回。
11. **数据可靠性与备份恢复** — 写前快照 + 原子写 + 坏文件留底 + 导入前备份与源结构校验构成完整写保护链；`data/backups/` 自动快照可在「数据 → 从备份恢复」按「当前文件 + 最近快照」对照预览键级差异并一键恢复，恢复前先快照当前状态（双向可回退），坏备份在预览与恢复两侧都拒绝。
12. **合规执行与访问披露** — robots.txt 24 小时缓存 + 抓取前逐 URL 按已解析规则校验（Disallow 路径拒绝抓取，获取失败放行并告警）；官网采集改用如实爬虫标识 `mjs-agent/1.0`（不伪装浏览器 UA）；Playwright 生成附加 `--disable-blink-features=AutomationControlled` 且相邻两次生成间随机休息 60~180 秒，条款集中登记于 [TERMS.md](TERMS.md) 第 7 节。

---

## 快速开始

### 打包版用户

双击 `mjs_agent.exe`，同意使用须知后**跟着首启向导走**即可：① 运行环境自检 → ② 连接模拟器并体检分辨率（默认 MuMu，支持雷电/夜神/逍遥/蓝叠，配置页可切换品牌） → ③ 在游戏里打开【选将】页面试识别。任一步失败时界面会指出哪一环断了并给出可点的修复按钮；不想引导可随时「跳过」（之后可从 帮助 → 重看首启引导 找回）。

向导只读屏幕、不操作游戏；模拟器分辨率建议设为 **2560×1440 或其等比（如 1920×1080）**。

日常使用中最容易误操作的两处都留了后路：**「数据 → 从备份恢复」**可浏览 `data/backups/` 里的自动快照、预览键级差异后一键恢复；**「帮助 → 重看首启引导」**可重新走一遍首启向导。

### 开发者说明

#### 1. 环境准备

```bash
conda env create -f environment.yml
conda activate myenv

# 浏览器模式需额外安装 Edge 浏览器内核（playwright 包已在 environment.yml 中）
playwright install msedge

# v4 复核引擎模型三件套预取（rapidocr/models 内，哈希校验，幂等）
python -m src.scripts.fetch_recheck_models
```

#### 2. 运行测试

```bash
python -m ruff check src tests          # Ruff 0.12.0，规则 F / T201 / I / B905
python -m pytest --collect-only -q      # 查看用例数（以实际输出为准）
python -m pytest tests/ -v
```

> `--basetemp=.tmp_test/pytest-tmp` 已写入 `pyproject.toml` 默认参数（conftest 兜底创建父目录）。
> CI 执行 `pytest -q -n auto --timeout=60 --timeout-method=thread`，超时转储收集 `.tmp_test/timeout_dumps/pytest-timeout-*.log`（本地保留 7 天自动清理）。

#### 3. 启动桌面应用

```bash
python -m src.main
```

首次启动或免责声明条款更新后会先展示使用须知，确认后进入；启动画面期间阻塞预热 OCR 模型（上限 120 秒），预热完成后才显示主窗口。

主窗口显示后，首启向导会在状态文件缺失或引导版本升版时自动弹出（跳过/完成后不再打扰）；环境变量 `MJS_ONBOARDING_FORCE=1` 可强制在预热前弹出（发版 smoke 用）。

#### 4. 数据采集

```bash
python -m src.scraper.official              # 全量采集（自动下载头像）
python -m src.scraper.official --skip-images            # 跳过头像
python -m src.scraper.incremental --incremental         # 增量采集
python -m src.scraper.incremental --hero 诸葛亮,关羽        # 按名称采集
python -m src.scraper.incremental --hero-id 52,114          # 按 ID 采集
```

> 公告更新检查无 CLI，在应用内「数据 > 检查公告更新」手动触发。

#### 5. AI 批量生成

```bash
# API 模式（需配置 API Key）
python -m src.scraper.ai_batch --guide                      # 生成攻略
python -m src.scraper.ai_batch --synergy                    # 全量相性
python -m src.scraper.ai_batch --guide --update             # 仅重新生成已有攻略

# 指定范围
python -m src.scraper.ai_batch --synergy-pair 诸葛亮,关羽   # 指定一对
python -m src.scraper.ai_batch --synergy-single 诸葛亮      # 该武将 × 全体
python -m src.scraper.ai_batch --synergy-list 诸葛亮,关羽,张飞  # 名单两两配对

# 浏览器模式
python -m src.scraper.ai_batch --guide --browser
python -m src.scraper.ai_batch --synergy --browser

# 预览成本（仅 API 模式）与阈值过滤
python -m src.scraper.ai_batch --dry-run --guide
python -m src.scraper.ai_batch --synergy --score-threshold 60
```

#### 6. RAG 语料维护

```bash
python -m src.scraper.ai_batch --guide --no-rag             # 禁用 RAG 增强
python -m src.scraper.ai_batch --rebuild-rag-index          # 重建向量索引
python -m src.scripts.maintain_rag --force --build-index    # 一键重建语料+索引
python -m src.scripts.rag_audit                             # 查看人工补充清单
python -m src.scripts.import_hero_adjustments --input <json>  # 首次注入武将变更时间轴
```

维护脚本（`maintain_rag.py` / `rag_audit.py` / `build_*_corpus.py`）已收编到 `src/scripts/`，以 `python -m src.scripts.<脚本名>` 运行，全部本地执行。语料与维护脚本统一接入 `install_crash_logger` / `get_script_logger`，日志落 `logs/rag/<脚本名>.log`。元规则 T0 文档维护脚本：`audit_rule_doc.py` / `sync_rule_stats.py` / `propose_rule_changes.py` / `apply_rule_proposal.py` / `eval_rule_faqs.py`，均可在应用内「知识库维护 → 元规则母本」可视化操作。

#### 7. 周更运维入口

```bash
python -m src.scripts.ops weekly            # 一条命令串完周更（pull → diff → 语料维护 → pytest → push）
python -m src.scripts.ops health            # 等效 doctor，只读体检
python -m src.scripts.ops retry-failed      # 只重跑上次 AI 生成失败的条目
python -m src.scripts.ops clean --dry       # 预览可清理的测试残留（.tmp_test）
python -m src.scripts.doctor                # 10 秒只读自检：环境/设备/私有仓/数据/配置/白名单/AI 链路/合规等
python -m src.scripts.doctor --offline      # 跳过网络检查
```

doctor 输出一页 PASS/WARN/FAIL（含修复动作），有 FAIL 时退出码非 0，可直接接入
周更前的例行检查；任务台账统一落 `logs/task_results.jsonl`（周更各步成败可回溯）。
完整周更步骤见 [docs/周更操作手册.md](docs/周更操作手册.md)。

---

## 数据与合规

本仓库仅包含源代码、测试与 `data/samples/` 中的**全虚构示例数据**。官网抓取内容与基于
官方内容的维护数据（武将/卡牌数据与文案、头像、攻略语料、点数花色/装备属性/武将分类/
调整时间轴）依据 [LICENSE](LICENSE) 附加条款不随仓库分发，存放于独立私有数据仓，
经以下命令在本地获取：

```bash
git clone <私有数据仓地址> ../mjs_data_private   # 首次：私有仓与公开仓同级放置
python -m src.scripts.pull_data pull             # 拉取 + sha256 校验 + 原子落位工作区
python -m src.scripts.pull_data push             # 周更/采集后回推私有仓（先做数据有效性守卫）
python -m src.scripts.pull_data push --dry-run   # 只打印将发生的动作
```

私有仓位置默认为项目同级 `mjs_data_private`；位置不同时设置环境变量 `MJS_DATA_REPO`
或在 `config.env` 配置 `MJS_DATA_REPO`（见 `config.env.example`）。push 内置数据有效性
守卫（JSON 可解析、非空、heroes 条数下限）与脏工作区拒绝，校验不过不会写入私有仓。
**pull 方向注意**：落位会覆盖工作区中与私有仓不同的文件（可能是尚未 push 的本地修改）；
覆盖前会先把这类文件备份到 `data/backups/`（扁平化命名 `data__<文件名>-<时间戳>.json`），
误覆盖可从那里找回。

- 来源与采集时间登记：[data/SOURCES.md](data/SOURCES.md)
- 项目早期提交（2026-06-07 ~ 2026-10-02）中曾包含过此类内容，完整 git 历史按原样
  保留以如实记录开发过程；处置说明见 LICENSE「第三方内容说明」与 [TERMS.md](TERMS.md) 第 11 节。
- `guides.json` / `synergies.json` 为 AI 生成内容，不入任何仓库，可随时重新生成。

**合规执行（2026-10-19 起，TERMS.md 1.3）**：robots.txt 随抓取存档于
`logs/robots_cache/` 且 **24 小时内不重复请求**，每次抓取前按已解析规则校验目标 URL，
被 `Disallow` 的路径拒绝抓取（公告接口与图片域名按各自 robots.txt 校验；robots.txt
获取失败时放行并告警）。官网采集改用**如实爬虫标识** `mjs-agent/1.0`（附项目地址，
不再伪装浏览器 UA）；AI 网页模式（`--browser`）的自动化访问方式与 60~180 秒请求间隔
披露见 [TERMS.md](TERMS.md) 第 7 节。免责声明版本 **1.3**，条款文本实质修订时递增版本，
桌面应用将在下一次启动时重新展示并要求确认。

---

## 目录结构

```
test_project/
├── src/
│   ├── main.py                 # 应用入口（免责声明 + 启动画面 + OCR 阻塞预热 + 首启向导）
│   ├── config/                 # 配置（env.py / logging_config.py / version.py 版本单一来源）
│   │                           #   + disclaimer_state.py（免责声明状态，版本 1.3）
│   │                           #   + onboarding_state.py（首启向导状态，版本感知）
│   │                           #   + task_ledger.py（任务结果台账，底层横切设施，business/rag/scripts 共用）
│   ├── data/                   # 数据模型 + DataFacade（facade/manager/issues 解环拆分）+ JSON 持久化
│   │                           #   + hero_timeline（武将变更时间轴）+ card_sync_store（卡牌快照/变更记录）
│   │                           #   + baike_ignore_store（百科差异忽略名单）
│   ├── scraper/                # 官网爬虫（official_source/，含 hero_fields 技能描述解析）
│   │                           #   + AI 批量生成（ai/，含 generation_lock 生成任务互斥锁）
│   │                           #   + card_baike（官网手牌库抓取与 diff）
│   ├── business/               # 业务服务（QProcess/ADB/OCR 编排 + 分析 + 维护 + RAG 业务）
│   │                           #   + capture_connection（ADB 连接域：配置热更/会话状态/连接编排）
│   │                           #   + recognition/session_guard（SessionGuard/BusyGate/OneShotToken 竞态守卫三原语）
│   │                           #   + freshness（数据新鲜度判定核心，逐武将核对）
│   │                           #   + rag/corpus_freshness（语料新鲜度判定单一事实源：task_states/index_state/stale_summary）
│   │                           #   + card_sync（CardSyncService：后台检查 + 应用更新）
│   │                           #   + pending_stats（OCR 未决错法频次与人工确认记录）
│   │                           #   + maintenance/backup_restore_service（备份快照浏览/预览/恢复）
│   │                           #   + access_cooldown/check_cooldown（访问冷却与并发守卫）
│   │                           #   + execution/script_runner（QProcess 脚本执行，含看门狗树杀）
│   │                           #   + emulator/layout_resolution + analysis/win_rate_ranking
│   ├── capture/                # 双形态图像源：ADB 截图（emulator_discovery/ 五品牌探测）+ 桌面窗口画面只读采集（仅屏幕读取，无输入能力）
│   ├── ocr/                    # 模板匹配 + RapidOCR 双套件（v6 主 + v4 复核）+ 名称纠错 + 卡位检测 + engine_loader
│   ├── rag/                    # 知识库：向量索引与混合检索基础设施（embedder.py 双后端编码器抽象，onnx 默认）
│   ├── scripts/                # 语料构建与维护脚本（build_*_corpus / maintain_rag / 元规则 CLI）
│   │                           #   + doctor（一键自检，checks 可选子集）/ ops（周更编排）/ pull_data（私有数据仓同步）
│   │                           #   + fetch_recheck_models（v4 模型预取）/ ocr_baseline / calibrate_idle_threshold
│   │                           #   + export_embedding_onnx（ONNX 编码器导出）/ rag_eval_history（评估历史）
│   └── ui/                     # PySide6 界面（app / configuration / data_admin / generation /
│                               #   library / match / maintenance / recommendation / shared）
│                               #   + 主窗口协调器与自足组件（app_services / status_chips /
│                               #     data_freshness_chip 数据新鲜度芯片 / progress_reporter /
│                               #     poll_coordinator / announcement_update_coordinator）
│                               #   + onboarding_dialog（首启向导三段体检）+ onboarding_fixes
│                               #   + backup_restore_dialog（备份恢复）/ card_sync_dialog（更新确认）
│                               #   + synergy_refresh_dialog（落后相性刷新）
│                               #   + maintenance/readonly_viewer_dialog（只读文本查看器）/ suggest_progress_dialog（批量 LLM 建议进度小窗）
│                               #   + whitelist_config_dialog（白名单配置界面）
│                               #   + baike_ignore_manager_dialog（百科忽略名单）
│                               #   + frame_fingerprint（闲置指纹）/ disclaimer_dialog（免责声明对话框）
├── data/                       # JSON 数据 + RAG 语料/索引 + 官方榜单 CSV
│                               #   源数据自 2026-10-03 起不入版本库，经私有数据仓同步（SOURCES.md 登记来源）
│                               #   + backups/（写前快照自动备份，扁平命名，keep=10 轮转）
│                               #   + card_snapshot.json / card_changes.json（卡牌百科同步）
│                               #   + baike_ignore.json（百科差异忽略名单）
├── images/                     # 武将头像（从官网下载，不入版本库）
├── templates/                  # OCR 模板截图
├── config/                     # api_profiles.json / model_pricing.json / ocr_rois.json / faction_colors.json
├── tests/                      # 测试用例（194 个测试模块 / 2431 个测试函数）
├── docs/                       # 文档（见下方文档导航）
├── config.env                  # 用户配置（已 gitignore）
├── environment.yml             # Conda 环境定义
├── LICENSE / TERMS.md          # GPL v3 + 附加使用条款
└── README.md
```

> 逐文件注释与完整结构见 [docs/code_desc/summary.md](docs/code_desc/summary.md)。

---

## 架构

### 四层架构

```
┌────────────────────────────────────────────────────────────┐
│  UI 层 (src/ui/)                                            │
│  PySide6 主窗口（AppServices 组合根 + StatusChips +           │
│  DataFreshnessChip 新鲜度芯片 + ProgressReporter /           │
│  PollCoordinator / AnnouncementUpdateCoordinator 协调器）     │
│  对话框、推荐面板、武将浏览器、巅峰赛选将、知识库维护工作台     │
│  首启向导（onboarding_dialog 三段体检）/ 备份恢复对话框        │
│  公共骨架 MasterDetailPane / run_edit_dialog / CaptureLock   │
│  信号连接 → 业务服务 → 子进程 → 数据刷新                     │
├────────────────────────────────────────────────────────────┤
│  业务服务层 (src/business/)                                 │
│  QProcess 子进程管理、ADB 截图编排（连接域                    │
│  CaptureConnectionManager）、OCR 轮询控制                    │
│  竞态守卫三原语 session_guard（SessionGuard/BusyGate/        │
│  OneShotToken）；数据新鲜度判定核心 freshness.py             │
│  分析（推荐/对局/巅峰赛禁选）、维护（含备份恢复服务）、        │
│  RAG 业务编排；访问冷却与并发守卫 check_cooldown              │
│  卡牌百科同步（CardSyncService：手动检查 + 应用更新）         │
│  无 UI 引用，通过 Qt Signal 通信                             │
├────────────────────────────────────────────────────────────┤
│  采集层 (src/scraper/ + src/capture/ + src/ocr/)           │
│  官网爬虫 / AI 生成 / ADB 截图（五品牌）+ PC 客户端直连 /      │
│  模板匹配 / 卡位检测 / OCR                                  │
│  RAG 检索基础设施 (src/rag/，embedder.py ONNX 编码器)        │
│  + 语料与维护脚本 (src/scripts/)                             │
├────────────────────────────────────────────────────────────┤
│  数据层 (src/data/)                                         │
│  Pydantic 模型 + DataFacade（facade/manager/issues 解环拆分）│
│  JSON 持久化 + 维护仓储 + 武将变更时间轴 (hero_timeline)      │
│  + 榜单/推荐指数仓储 + 百科忽略名单 (baike_ignore_store)      │
└────────────────────────────────────────────────────────────┘
```

### 数据流

```
武将采集   官网 JS chunk → 字符级状态机解析 → 清洗 → Pydantic 校验 → data/heroes.json + 头像
AI 生成    武将数据 + Prompt(+RAG语料) → LLM → JSON 提取 → 校验 → data/guides.json / synergies.json
屏幕识别   ADB 截图（五品牌模拟器）或 PC 客户端窗口直连 → 模板匹配过滤 → RapidOCR →
           名称纠错 → 推荐面板/对局攻略
巅峰赛     ADB 截图 → 卡位检测 → 名条 OCR → 候选池/禁选建议/实战配队
公告监控   官方公告 → 章节过滤 → 百科逐武将 diff → 确认 → 精准更新 + 时间轴追加
卡牌百科   官网手牌库 → card_baike 抓取 diff → 快照 → 确认 → 应用更新 + 变更记录
语料维护   data/*.json 源数据 → build_*_corpus → rag_corpus → chroma 索引 → 生成时注入
```

### 运行时边界

- QProcess stdout 以字节缓冲保留未完成行，只对完整换行做 UTF-8 解码与进度解析；`_dispatch_stdout_line` 同步按 `[i/N] 名字 FAIL` 收集失败项到 `failed_items`，出错弹窗据此列出失败清单。
- AI 子进程（`subprocess.ai`）同样只设 `MJS_QPROCESS_CHILD=1` 走 stdout/stderr 转发，不做子进程直写；失败原因由父进程 `scraper/ai_generation.log` handler 的 `keep_debug=True` 保留（级别固定 DEBUG、不跟随用户级别）——即使 root level≥WARNING 时 429/length/JSON 失败原因也不丢；API 限流退避时输出 `[重试]` 行，进度窗口显示"重试中"。
- AI 生成每累计 10 条已校验成功结果原子提交正式 JSON，失败项保留对应旧数据。
- AI 批量生成额外持有 OS 级文件互斥锁（`src/scraper/ai/generation_lock.py`，Windows `msvcrt` / POSIX `fcntl`）：两个生成进程并发"全量覆盖"会静默抹掉对方成果，故同一时刻只允许一个批量任务运行；持有进程退出（含崩溃断电）锁由 OS 自动释放，无残留锁需人工清理。锁文件不可用时降级为哑锁放行并告警，不因锁机制故障阻断生成。
- OCR 全部任务（预热 / 常规识别 / 官方整批导入 / 巅峰赛识别）共享唯一 `OcrWorker` 的 FIFO 队列，互斥由 `OcrService._import_busy` 串行化；轮询全程内存处理不写磁盘。
- 启动阶段 OCR 模型在启动画面期间阻塞预热（`wait_ocr_warmup(timeout_ms=120_000)`），避免 OCR 引擎初始化持有 GIL 时卡住事件循环。
- QProcess 子进程统一带 30 分钟看门狗（时限单源：`business/execution/process_termination.DEFAULT_WATCHDOG_MS`，两套编排共用；fetch 侧为"无进度窗口"语义——进度行持续喂狗，正常任务超 30 分钟也放行），超时**树杀**整棵进程树（Windows `taskkill /T /F`，子脚本拉起的浏览器/同步进程不会被孤儿化）并延迟 2 秒复查，仍在运行则直接终止主进程；Starting 状态下 `kill()` 会在事件循环内原生 abort，改由 `started` 信号到达后补杀。各任务成败写任务台账 `logs/task_results.jsonl`（跨日志轮转窗口可回溯）。
- 启动失败有明确契约：Qt6 对 `FailedToStart` 只发 `errorOccurred` 不发 `finished`，`ScriptRunner` 统一在错误通道收尾（停看门狗、`deleteLater`），Linux 上异步失败补发 `finished(FAILED_TO_START_EXIT_CODE=-1)` 兑现"返回 True 必收到一次终态"，Windows 同步失败则以返回值 `False` 表达——调用方不会永久卡在忙碌态（VUL-B2-001）。
- 主窗口关闭时 `shutdown_fetch_services()` 一并中止抓取子进程树：QProcess 随父对象析构不杀子进程，浏览器模式会孤儿化 Edge/node 并锁住 `data/edge_profile`，下次启动报 locked（VUL-B2-002）。

### 多模式 AI 生成

```
API 模式 (默认)     → AIBatchGenerator → httpx → 多供应商档案（deepseek / openai / ollama / openai-compatible）
浏览器模式 (--browser) → PlaywrightGenerator → Playwright + Edge → chat.deepseek.com
```

- **API 模式**：速度快、支持 Token 统计与费用估算、需要付费 API Key。输出上限默认 32768 token（思考+正文共享额度，可按供应商上限经 `MAX_OUTPUT_TOKENS` 调整）；正文被"思考过程耗尽输出额度"截断时自动重试；每次调用记录 reasoning/content token 拆分用于定位思考挤占正文预算导致的截断；429 按 `Retry-After` 钳到 3–30 秒退避；连接类异常先 `close()` 再重建 client（超时分层保持 connect/pool=5s 快速失败）；限流退避重试时进度窗口显示"重试中"；生成失败清单落 `logs/ai_last_failures.json`，`ai_batch --retry-failed` 可只重跑上次失败项。
- **浏览器模式**：免费、无需 API Key、速度较慢、不支持 Token 统计。
- 两种模式 JSON 输出格式一致，差异仅在后端传输方式。`thinking` 参数仅 `provider=deepseek` 注入。

### 配置加载优先级

```
启用 API 档案（api_profiles.json） > config.env > 环境变量 > 默认值
```

生成链路经 `resolve_api_config()` 解析：取唯一启用档案三件套；无启用档案时回退 `config.env` → 环境变量 → 默认值。环境变量作为脚本/CI 注入 Key 的最后兜底长期保留。可用档案与启用档案是两个概念——`_usable_profile_config` 只判断"可用"（`enabled` + URL 非空 + 供应商 Key 语义），启用互斥在保存时收敛。价格配置独立存于 `config/model_pricing.json`。

---

## 核心功能

- **选将推荐**：固定 2×4 卡片，支持识别模拟器画面或从本地图片导入；卡片展示头像、推荐指数、最佳搭档与相性摘要、历史单将胜率（前三 TOP 徽章）。OCR 待确认名称可在候选白名单内人工确认。轮询模式定时检测武将选择页自动填充。
- **对局攻略**：42/58 分割的 2v2 阵容核对与临场攻略工作台；OCR 导入后按"我方/敌方/未定"分组，确认阵容后展示总览、我方打法、对抗敌方与单将详情；胜率榜按对局链路区分 2v2 / 巅峰赛（`WIN_RATE_MODE_2V2` / `WIN_RATE_MODE_PEAK`）。
- **武将资料库**：左侧列表搜索+势力筛选，右侧三 Tab（武将信息/攻略指南/武将相性）；支持武将、攻略、相性的编辑与删除（备份+原子写入，失败恢复原数据）；卡牌图鉴只读浏览与版本调整维护。
- **AI 攻略/相性生成**：全量/增量/指定三种范围；攻略指定获取支持按"未生成/待更新/已有攻略"筛选；相性支持选定武将×全体，以及两个独立入口——「指定配对计算」（按状态筛选武将后按策略组装精确配对清单）与「落后相性刷新」（列出已有但落后于武将资料的配对，按最后生成日期升序，勾选后只刷这批）。生成失败时弹窗详情列出失败武将/相性对清单；RAG 增强发起前毫秒级预检语料欠账，语料/索引落后时进度框常驻黄字提示「生成内容可能不含最新调整」（不阻断生成）。
- **屏幕采集与 OCR**：双形态图像源——模拟器 ADB 截图（MuMu/雷电/夜神/逍遥/蓝叠五品牌，配置页品牌下拉切换）或官方 PC 客户端窗口直连（WGC 主路径 + BitBlt 兜底，仅支持窗口化模式，全程只读不发送输入；**该入口暂隐藏**——直连画面排版与模拟器端存在位置差异致自动识别暂缓适配，恢复仅需还原一行控件可见性）；模板匹配作前置过滤（<50ms），命中后执行 RapidOCR/ONNX 双套件（v6 主 + v4 复核，未决槽位候选闭包内确认）；轮询全程内存处理不写磁盘。模板与 ROI 按参考分辨率自适应缩放。
- **知识库维护**：语料状态（10 任务 / 12 语料文件 / 2128 块 + 审计跳转，超 3 条可展开全部）、向量索引新鲜度（左栏第 11 项按段目录 mtime 判最新/待同步/未构建，待同步 ↻ 单项全量重建）、元规则 T0 母本维护（audit/差异/提案/疑难）、专属牌/卡牌点数/装备属性/武将分类数据源维护（分类详情页展示实际归类武将名单，badge 实际计数、超 8 名收起/展开）、索引精化（LLM 建议+人工补全 timing/trigger_condition/target/special_rules；批量建议接入非模态进度小窗，审计时效跳转定位到具体精化块并支持「过期复核 i/N」逐站导航）、检索诊断只读抽屉（候选去向表：得分/RRF/剔除原因中文映射）、执行日志历史回看与只读语料内容查看器（最近 10 次执行经历史下拉回看完整输出）；语料/索引构建与元规则脚本双运行器互斥（共享日志快照，入口双向拦截）。布局为重排后的「左栏 11 项维护对象导航 + 右侧数据源工作区 + 底部折叠执行日志」。
- **语料版本戳**：公告 diff 落地 `data/mjs_adjustments.json` 武将变更时间轴，RAG 语料块打 `as_of` / `is_current` 戳，检索层默认只召当前版本，过时块带 `staleness_reason` 提示。
- **官方榜单导入**：对话框内按页签切换两种来源。图片导入：2v2 / 巅峰赛胜率与出场及武将放逐榜图片，按视觉行 OCR 并原子覆盖 CSV，名称歧义时按词表候选+逐字+复核引擎候选闭包兜底，未确认写入待复核。官网接口导入：一键拉取官网武将胜率专题页最新一期的楚汉争霸（2v2）/ 巅峰楚汉（巅峰赛）/ 武将放逐榜单，先全量校验（接口结构、名称词表门禁）再原子覆盖同一组 CSV，产物与图片导入同构、下游零感知。
- **公告监控**：仅 `【新增武将】/【武将调整】` 章节相关公告提醒（新增武将行可带括号说明如「刘裕（战令武将）」，解析取裸名）；百科逐武将 diff 确认后才提示"可更新"；更新确认框所见即所得——勾选即采集目标（新增武将按官网 id 统一走指定采集），采集成功后按子进程回报的**实际落盘武将精确消费**（校验未通过/官网未找到的未写入武将与跳过武将下次检查仍会提示，不再被整批消费吞掉）；**全不勾+确定零消费**——公告与差异原样保留、下次检查仍会提示（不再"视为已查看"整批消费），toast 统一「本次未更新任何武将」基础文案并按 `official_ok` 与忽略入口可达性分流指引；官网获取失败时确认框顶部降级提示条说明摘要缺失/全文对比与忽略禁用/无目标禁勾，无官网全文的候选禁用「查看全文对比」（避免本地内容被误读为「官网删光了」）；检查失败（百科没取到）时沿用上次已知差异，已关闭横幅不再因此重弹；有武将章节但解析不出武将的公告直接收口为已处理，横幅不再常驻；差异条目可条目级加入忽略名单（`baike_ignore.json`），主窗口提供「百科忽略名单管理」入口；横幅可经右侧「×」关闭，协调器维护状态指纹（已见公告 stable_key 集合 + 百科差异总量 + READY 计数），仅出现未见公告、差异增大或 READY 增多时重新弹出，规避"更新成功后 diff 归零误重弹"。
- **巅峰赛选将**：2v2 牌面实时识别（内容驱动卡位检测，非固定 ROI），会话制互斥 + SessionGuard 会话世代校验，候选期卡数回升拍扣住一拍复核（拦截场景切换期过场坏帧致面板跳变），候选池、禁选建议（出场热度 × 胜率强度象限）与实战配队横条联动。人工确认残留修复：图片导入前按当前牌面校验旧确认（可定位则迁移槽位，不可定位则丢弃），停止识别/牌面退出后经 `_clear_session_state` 清空确认表与禁将基线，牌面在位守卫防止跨板污染，同名槽位显性告警。
- **实战配队**：外部导出 JSON 或 UI 手工维护配队（当前私有仓同步 2204 条），座次解析 + position 交叉校验，落盘稳定排序；导入结束弹「导入完成」摘要提示框（源/写入条数 + 座次解析 + 明细计数，完整报告可折叠复制，失败路径保持对话框重试）；选将推荐横条与巅峰赛卡片角标共用同一数据源。
- **卡牌百科变更捕获**：`CardSyncService` 手动检查官网手牌库更新（60 秒冷却防密集请求），快照与变更记录持久化（`data/card_snapshot.json` / `data/card_changes.json`），`CardSyncDialog` 确认后应用更新，支持差异条目级忽略名单（`baike_ignore.json`），audit_service 复核时效。
- **白名单配置**：未决错法观察清单（A+/A/B/C 分类排序）+ 用户层白名单维护（`ocr_confusion_overrides.json`），静态冲突检查与即时生效（`reset_ocr_recognizer_cache()`）。
- **轮询闲置自动暂停**：整帧降采样指纹判闲，连续 5 分钟无画面变化自动暂停轮询，用户交互（点击/键盘/鼠标移动）恢复；闲置暂停状态芯片实时显示。画面未变且上一拍同任务集全部拒识时整拍跳过识别（探测拒识待确认拍例外不跳过）；选将冷却期以仅模板匹配的轻量探测跟踪页面状态，连续 2 拍拒识（已离开选将页）才提前解除冷却。
- **数据新鲜度芯片**：状态栏常驻胶囊按档位判定武将/攻略/相性/榜单四项数据年龄（默认 7/14 天，经 `DATA_FRESHNESS_STALE_GREEN_DAYS` / `DATA_FRESHNESS_STALE_RED_DAYS` 可配，榜单类数据周期较长时可调宽避免长期黄/红盖掉武将信号），武将项逐事件逐武将核对，杜绝"指定获取洗绿"与"混合批次只推增量"漏报；点击弹「内容年龄 / 数据源周期 / 建议操作 / 监测项」菜单，建议动作（增量获取/指定获取）可点直达采集入口，菜单末尾「语料状态」可点行直达知识库维护页；**「监测项」5 开关可配置**（武将/攻略/相性/官方榜单/语料欠账提醒，取消项完全退出判定与显示，`DATA_FRESHNESS_DISABLED_ITEMS` 单键 denylist 持久化，最后一项守卫只数可判项（语料提醒仅静音不计入）+ 判定层全禁 fail-safe 回全量）；采集完成 toast 追加「N 项语料待重建」尾串；刷新由服务信号 + data/ 目录监听驱动，无轮询定时器。
- **首启向导三段体检**：双击启动后依次完成环境自检 → 模拟器连接与分辨率体检 → 试识别；任一步失败给出唯一的下一步动作文案，且该动作在当前构建形态下可执行；界面明示"本工具只读屏幕，不操作游戏"。状态落 `config/.onboarding_state.json`（版本感知，跳过或完成后不再自动弹出），可从「帮助 → 重看首启引导」重新打开。设计规格见 [docs/spec/spec_onboarding.md](docs/spec/spec_onboarding.md)。
- **备份与恢复**：全部数据写入路径（编辑事务、配队导入覆盖、坏文件留底、AI 生成与官网采集覆盖前快照）都先写快照到 `data/backups/`（扁平命名，keep=10 轮转）；「数据 → 从备份恢复」按"当前文件 + 最近快照"对照预览键级差异，恢复前先快照当前状态（双向可回退），恢复用原子写替换、失败不留半截文件，坏备份在预览与恢复两侧都拒绝；武将/相性/攻略存在跨文件引用，确认时默认提供整组恢复到同一时间点。
- **合规化改造**：免责声明弹窗（版本感知，当前 1.3，仅条款更新时重新确认）+ 附加法律条款（LICENSE 第 8 条授权终止）+ robots.txt 存档与逐 URL 规则执行（24 小时缓存、Disallow 拒绝抓取、获取失败放行告警）+ 如实爬虫标识 `mjs-agent/1.0` + 自动化访问方式披露（TERMS.md 第 7 节）+ 架构防火墙声明（代码不含 ADB 输入能力）。

---

## 配置

`config.env`（已 gitignore）管理标量运行参数：

```env
# AI 运行参数
REQUESTS_PER_MINUTE=30
HTTP_TIMEOUT=300
MAX_RETRIES=3
MAX_OUTPUT_TOKENS=32768
LOG_LEVEL=INFO
LOG_TO_FILE=true

# 官方 PC 客户端直连（EMULATOR_TYPE=pc_client 时生效）
PC_WINDOW_TITLE=名将杀

# 模拟器（多品牌：mumu/ldplayer/nox/memu/bluestacks；官方 PC 客户端用 pc_client）
EMULATOR_TYPE=mumu
EMULATOR_BRAND=mumu
EMULATOR_ADB_PATH=D:\模拟器\MuMu Player 12\nx_main\adb.exe
EMULATOR_ADB_PORT=16448
EMULATOR_SCREENSHOT_MODE=auto
MUMU_OCR_ENABLED=true
MUMU_OCR_POLL_MODE=true
MUMU_OCR_AUTO_SWITCH_TAB=true
MUMU_OCR_POLL_INTERVAL=2
MUMU_OCR_MATCH_THRESHOLD=0.8
MUMU_OCR_PRIMARY_ENGINE=v6
MUMU_OCR_CPU_THREADS=6
MUMU_OCR_RECHECK_ENABLED=false
MUMU_OCR_POLL_IDLE_PAUSE=true
MUMU_HERO_SELECTION_THRESHOLD=0.8
MUMU_HERO_SELECTION_COOLDOWN=180
MUMU_MATCH_GUIDE_THRESHOLD=0.6

# RAG
RAG_ENABLED=true
RAG_TOP_K=12
RAG_PROMPT_CHARS=6000
RAG_EMBEDDING_BACKEND=onnx
RAG_EMBED_THREADS=4
RAG_MODEL_DIR=

# 数据新鲜度（状态栏芯片）
DATA_FRESHNESS_TIMELINE_STALE_DAYS=14
DATA_FRESHNESS_STALE_GREEN_DAYS=7
DATA_FRESHNESS_STALE_RED_DAYS=14
```

**多 API 档案**（`config/api_profiles.json`，已 gitignore）：支持多供应商/多账号（`deepseek` / `openai` / `ollama` / `openai-compatible`），同时只允许一个启用档案；首次启动若存在旧 `DEEPSEEK_*` 三件套自动迁移为 `deepseek-main` 档案。生成链路经 `resolve_api_config()` 解析（启用档案优先，否则回退 `config.env` → 环境变量 → 默认值）。价格参考来自 `config/model_pricing.json`，势力配色经「配置 → 势力配色」可视化编辑（`faction_colors.json` 为数组结构 `[{faction, color}, ...]`，数组位置即筛选界面展示顺序；现 19 势力，`925aa25` 新增刘宋专属色并统一多行缩进格式）。

定价参考：输入 CNY 3/百万 tokens，输出 CNY 6/百万 tokens（deepseek-v4-flash，缓存未命中）。

---

## 外部依赖

| 依赖 | 用途 |
|------|------|
| PySide6 6.11.1 | 桌面 UI 框架 |
| pydantic 2.13.4 | 数据模型与校验 |
| httpx 0.28.1 | 多供应商 LLM API 请求（API 模式） |
| playwright 1.60.0 | 浏览器自动化（浏览器模式） |
| mistune 3.3.0 | Markdown → HTML 渲染 |
| rapidocr 3.9.2 / onnxruntime 1.23.2 | OCR 识别引擎（PP-OCRv6 主 + PP-OCRv4 复核，均 ONNX 形态；paddle 已退役） |
| opencv-python 4.11.0.86 | 模板匹配 + 卡位检测 + 图像预处理 |
| pillow 12.3.0 / numpy 1.26.4 | 图像处理 |
| windows-capture 2.0.1 | 官方 PC 客户端 WGC 采集主路径（Win10 1903+，失败自动退 BitBlt） |
| chromadb 1.5.9 / onnxruntime 1.23.2 / tokenizers 0.22.2 | RAG 向量检索（bge-small-zh-v1.5，ONNX 编码器运行期栈） |
| sentence-transformers 5.7.0 | RAG 编码器回滚档（`RAG_EMBEDDING_BACKEND=st`）与 ONNX 导出源，非运行期依赖 |
| unihan_etl / cnradical / pypinyin | 汉字特征库（OCR 名称纠错：四角号码、部首、笔画、拼音） |
| pytest 9.0.3 / ruff 0.12.0 | 测试框架与静态检查 |

---

## 日志系统

统一配置在 `src/config/logging_config.py`，按模块分文件 + 10MB 轮转保留 5 份。由桌面应用启动的 QProcess 子进程统一设 `MJS_QPROCESS_CHILD=1` 后只通过 stdout/stderr 交给主进程统一记录（避免多进程轮转竞争）；AI 生成日志由 `scraper/ai_generation.log` 承载（`keep_debug=True`，handler 级别固定 DEBUG），另有 `debug.log` 跨模块全量留底。AI 日志只记录任务、长度、字段、用量与错误摘要，不记录 Prompt、回复正文或认证信息。

**级别分配为反转策略**：`root` 下限 WARNING（高效压制 chromadb / transformers 等第三方库的 INFO/DEBUG），同时 `src` 与 `subprocess` 前缀恒定 DEBUG 全量创建，保证 `debug.log` 留底完整。语料与维护脚本另经 `get_script_logger()` 惰性写入 `logs/rag/<脚本名>.log`。

```
logs/
├── app.log                  # UI 与数据加载
├── scraper/{official,ai_generation}.log
├── business/{fetching,emulator,recognition,business}.log
├── data/ ocr/ capture/      # 各模块同名日志
├── rag/rag.log              # 检索基础设施
├── rag/<script>.log         # 各语料/维护脚本
├── robots_cache/            # 站点 robots.txt 存档（善意访问证据）
└── subprocess/unclassified.log
debug.log（与 logs/ 平级）   # 跨模块全量留底
```

---

## 文档导航

| 文档 | 内容 |
|------|------|
| [docs/project_doc.md](docs/project_doc.md) | 完整项目细节与业务处理逻辑（基线 2026-12-01，第二十一至二十六章按轮次入档增量改造） |
| [docs/code_desc/](docs/code_desc/) | 按模块的职责/核心逻辑/接口/关键代码（9 模块 + [总览](docs/code_desc/summary.md)，知识库 RAG 为独立模块） |
| [docs/spec/](docs/spec/) | 设计规格文档 |
| [docs/design/](docs/design/) | 设计决策记录 |
| [docs/prompts/](docs/prompts/) | AI 攻略/相性生成 Prompt 模板 |
| [docs/元规则整理-完整版.md](docs/元规则整理-完整版.md) | 规则知识库 T0 母本（机器校验） |
| [docs/周更操作手册.md](docs/周更操作手册.md) / [docs/待开发功能记录.md](docs/待开发功能记录.md) | 周更流程 / 条件触发与暂不排期功能 |

---

## 开发状态

| 阶段 | 内容 | 状态 |
|------|------|------|
| 一 | 项目脚手架与数据模型 | ✅ 已完成 |
| 二 | 数据采集（官网爬虫 + AI 批量生成） | ✅ 已完成 |
| 三 | PySide6 桌面应用 UI | ✅ 已完成 |
| 四 | 武将相性交互获取 | ✅ 已完成 |
| 五 | 武将头像下载 | ✅ 已完成 |
| 六 | 选将推荐（2×4 卡片 + OCR 导入） | ✅ 已完成 |
| 七 | 浏览器自动化双模式 AI 生成 | ✅ 已完成 |
| 八 | 屏幕采集（ADB + 模板匹配 + RapidOCR + 轮询） | ✅ 已完成 |
| 九 | 推荐引擎（相性/胜率/OCR 导入） | ✅ 已完成 |
| 十 | 武将与攻略编辑 | ✅ 已完成 |
| 十一 | 相性配对多武将组合（最多 8 武将） | ✅ 已完成 |
| 十二 | 公告监控（百科 diff + 精准更新） | ✅ 已完成 |
| 十三 | 对局攻略工作台（2v2 阵容核对 + 临场攻略） | ✅ 已完成 |
| 十四 | 巅峰赛选将实时识别（卡位检测 + 候选池） | ✅ 已完成 |
| 十五 | 实战配队数据管理（combos + 座次解析 + 导入） | ✅ 已完成 |
| 十六 | RAG 语料知识库（分层语料 + 混合检索 + 注入） | ✅ 已完成 |
| 十七 | 元规则 T0 文档维护工作流（audit/sync/propose/apply） | ✅ 已完成 |
| 十八 | 官方榜单图片导入（双版式 + 复核 + 待复核） | ✅ 已完成 |
| 十九 | 知识库维护工作台（四数据源 + 索引精化三层架构） | ✅ 已完成 |
| 二十 | 多 API 档案（多供应商 + 启用互斥 + 首启迁移） | ✅ 已完成 |
| 二十一 | 武将变更时间轴与语料版本戳（默认只召当前版本） | ✅ 已完成 |
| 二十二 | 巅峰赛识别会话治理与三板块共享一次截图 | ✅ 已完成 |
| 二十三 | 卡牌百科变更捕获（快照 + diff + 应用更新 + 时效复核） | ✅ 已完成 |
| 二十四 | 合规化改造（LICENSE 附加条款 + 免责声明弹窗 + robots.txt 存档 + 架构防火墙） | ✅ 已完成 |
| 二十五 | 复核引擎（RapidOCR/ONNX 未决槽位候选确认；B1 起为 v4 与主引擎异构） | ✅ 已完成 |
| 二十六 | 白名单治理与错法半自动补对闭环（频次记录 + 人工确认 + 配置界面） | ✅ 已完成 |
| 二十七 | 轮询闲置自动暂停（整帧指纹 + 三路恢复 + 阈值校准工具） | ✅ 已完成 |
| 二十八 | 架构分层收口与主窗口拆分（UI 数据 import 白名单 + 协调器下沉 + src/data 解环） | ✅ 已完成 |
| 二十九 | 百科差异条目级忽略名单（state+hash 定位 + 服务层过滤 + 管理界面） | ✅ 已完成 |
| 三十 | 菜单栏重排（文件/配置/数据/帮助 + 生成子菜单整合） | ✅ 已完成 |
| 三十一 | 上帝类拆分与架构收口（业务/OCR/UI 六大目标出仓 14 个新模块） | ✅ 已完成 |
| 三十二 | 巅峰赛选将人工确认残留修复（导入前校验/停止清空/牌面守卫/同名告警） | ✅ 已完成 |
| 三十三 | CaptureService 职责域出仓（官方导入网关/图像保存调度/OCR 任务协调器三模块 + page_type 参数化 + 行数棘轮 tripwire） | ✅ 已完成 |
| 三十四 | B1 OCR 全量切换（RapidOCR 双套件 v6 主 + v4 复核替代 paddle 全栈 + 白名单简繁对退役） | ✅ 已完成 |
| 三十五 | 数据出库与私有数据仓同步（pull_data 守卫链 + 原子落位 + SOURCES.md 来源登记） | ✅ 已完成 |
| 三十六 | 运维工具链（doctor 自检 + ops 周更编排 + 任务台账 + 版本单一来源 + QProcess 看门狗） | ✅ 已完成 |
| 三十七 | 数据健壮性与 prompt 强化（原子写收敛 + 写前快照 + 采集守卫 + 四层决策门/锚例校准/JSON 纪律） | ✅ 已完成 |
| 三十八 | 竞态守卫原语定稿与连接域出仓（SessionGuard/BusyGate/OneShotToken + CaptureConnectionManager + 巅峰赛坏帧拦截） | ✅ 已完成 |
| 三十九 | 数据新鲜度芯片（逐武将核对判定核心 + 状态栏胶囊 + 建议动作直达采集入口） | ✅ 已完成 |
| 四十 | RAG 编码器 ONNX 化（embedder 抽象层 + 导出链 + 检索诊断 + 精简包自带 RAG + 发版四连门禁） | ✅ 已完成 |
| 四十一 | 首启向导三段体检（环境自检/模拟器连接/试识别 + 状态版本感知 + 帮助入口重看 + smoke 强制通道） | ✅ 已完成 |
| 四十二 | 爬虫合规加固与访问披露（如实爬虫 UA + robots.txt 逐 URL 执行 + 生成任务互斥锁 + TERMS 1.3 自动化访问披露） | ✅ 已完成 |
| 四十三 | 抓取链路健壮性（ScriptRunner 启动失败终态契约 + 看门狗树杀与延迟复查 + 退出杀进程树 + 取消 Starting 兜底） | ✅ 已完成 |
| 四十四 | 数据安全与备份恢复（三条数据全灭路径封堵 + 备份恢复服务与对话框 + 导入前备份与源结构校验） | ✅ 已完成 |
| 四十五 | 相性指定获取双入口拆分（指定配对计算 + 落后相性刷新，按状态筛选按策略组装配对清单） | ✅ 已完成 |
| 四十六 | 多模拟器五品牌连接（MuMu/雷电/夜神/逍遥/蓝叠 emulator_discovery 注册表探测 + 端口段兜底 + 进程反查 + EMULATOR_* 配置键平滑升级；五品牌探测全部 <1s，适配见 docs/design/emulator_multi_brand_requirements.md） | ✅ 已完成 |
| 四十七 | 桌面窗口图像源接入（只读窗口画面采集 + 连接方式/设备页双形态） | ✅ 已完成 |
| 四十八 | OCR 轮询链路提速（模板匹配粗扫单档探测判否 + 帧静止整拍跳过，指纹常开约 7ms/拍） | ✅ 已完成 |
| 四十九 | 选将冷却期探测（冷却期仅模板匹配轻量跟踪页面状态，离开选将页提前解除冷却恢复全速识别） | ✅ 已完成 |
| 五十 | 公告横幅关闭指纹与配队导入完成提示（横幅可关闭 + 状态指纹决定重弹；导入结束摘要弹窗 + worker 引用治理；势力配色补刘宋） | ✅ 已完成 |
| 五十一 | 分类管理详情实名化（仓储反查 heroes_in_category + 实际归类名单展示/收起展开；typical_heroes 字段彻底移除与数据迁移清洗） | ✅ 已完成 |
| 五十二 | 知识库维护台向量索引与执行回看（左栏第 11 项向量索引三态 + ↻ 单项重建；执行日志历史快照与下拉回看 + 只读文本查看器；只读语料内容查看；审计横幅展开收起） | ✅ 已完成 |
| 五十三 | 审计时效复核定位与逐站导航（audit target 结构化命中清单 + 精化弹窗 focus 定位 + 「过期复核 i/N」环形下一条） | ✅ 已完成 |
| 五十四 | 批量 LLM 建议进度小窗（非模态进度/失败数/最新完成 + 取消善后三路径收口；单块建议按钮「建议中…」反馈） | ✅ 已完成 |
| 五十五 | 公告更新武将粒度精确消费（applied_heroes 消费记录 + 基线合并式前移 + 确认框所见即所得勾选采集；official_ok 官网失败降级提示条） | ✅ 已完成 |
| 五十六 | 语料欠账采集联动与生成前知情提示（corpus_freshness 判定下沉单一事实源 + 采集 toast 尾串 + 芯片「语料状态」跳转行 + 生成进度框常驻黄字知情提示）；技能描述拆段纯文本标题等值判定修复（同段 br 换行空描述与典故污染根治） | ✅ 已完成 |
| 五十七 | 公告全不勾零消费（mark_applied hero_names 必填、整批消费分支删除，公告与差异原样保留下次仍提示）+ 降级模式 toast 按 official_ok 分流 | ✅ 已完成 |
| 五十八 | 维护台双运行器互斥（语料构建与元规则脚本共享日志快照，external_busy_check 双向拦截 + 忙碌联动锁）+ 探测命中拍生产路径回归断言 | ✅ 已完成 |
| 五十九 | 新鲜度胶囊监测项可配置（菜单 5 开关 + DATA_FRESHNESS_DISABLED_ITEMS 单键 denylist 持久化 + 判定层全禁 fail-safe 回全量） | ✅ 已完成 |
| 六十 | 公告链路收口与轮询探测去抖（消费按实际落盘武将 `[写入武将]` 回报行 + 带括号新增武将行解析裸名 + 空匹配公告收口 + 检查失败不覆盖已知差异 + 确认框提示口径统一；技能拆分同名标题后者有正文才覆盖语义恢复；探测连续 2 拍拒识去抖 + 批量建议迟到结果隔离 + 语料新鲜度两步检查缝隙消除） | ✅ 已完成 |

> 文档基线：2026-12-01（`99d0d78`）。测试 194 个测试模块 / 2431 个测试函数（grep 统计），Ruff 0.12.0 全通过。

---

## 合规说明

- 本项目对官网的访问为只读采集，遵守该站 robots.txt 规则：robots.txt 连同抓取时间与内容哈希存档到 `logs/robots_cache/`（24 小时内不重复请求），并在每次抓取前按已解析规则校验目标 URL，被 `Disallow` 的路径拒绝抓取（获取失败时放行并告警）；
- 官网采集使用**如实爬虫标识** `mjs-agent/1.0`（附项目地址）而非伪装成浏览器 User-Agent，头像下载逐张限速并内置连续失败熔断；AI 网页模式（`--browser`）的自动化访问方式、请求间隔与风险承担见 [TERMS.md](TERMS.md) 第 7 节（当前条款版本 1.3）；
- 代码**不包含**任何 ADB 输入、自动点击等自动操作能力（见 `src/capture/adb_screen.py`、`src/capture/pc_client.py` 与 `src/business/emulator/emulator_operation_service.py` 模块文档字符串，及 CLAUDE.md / AGENTS.md 的「法律红线」节；PC 客户端采集同样全程只读窗口画面，不发送任何输入），相关功能的 Issue / PR 一律拒绝；
- 本项目与《名将杀》游戏及其运营方无任何关联，未经授权或认可；项目名称中对游戏名称的引用仅为说明适配对象（指示性使用），不使用官方 logo、美术素材等任何官方标识素材（TERMS.md 第 5 节）；
- 采集数据与头像仅限本地使用，禁止二次发布；AI 生成内容仅供参考。完整条款见 [LICENSE](LICENSE)（附加使用条款）与 [TERMS.md](TERMS.md)。

## 项目历史说明

本项目 Git 历史中存在三个提交署名（`chen-xianghao920` / `Chen-XH` / `CXH0920`），均为开发者本人于不同机器配置下的早期提交。为保证提交记录真实完整，未对历史签名做统一改写；当前统一署名为 [chen-xianghao920](https://github.com/chen-xianghao920)。
