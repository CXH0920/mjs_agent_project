# 名将杀 Agent

[![License: GPL v3](https://img.shields.io/badge/License-GPL%20v3-blue.svg)](LICENSE)
[![Python](https://img.shields.io/badge/Python-3.11-blue.svg)](environment.yml)
[![Tests](https://img.shields.io/badge/Tests-2894%20funcs-brightgreen.svg)](.github/workflows/verify.yml)
[![Code Style: Ruff](https://img.shields.io/badge/Code%20Style-Ruff-0.12.0-blue.svg)](pyproject.toml)

一个基于 **OCR + RAG** 的多模态桌面应用，以《名将杀》手游为应用场景，定位为**资料查阅与复盘学习辅助工具**。
它只读取屏幕上已呈现的画面，在本地完成识别、整理与查询，辅助选将和对局时的资料查阅。
主要依赖 PySide6、Pydantic、RapidOCR/ONNX、OpenCV、ChromaDB、httpx 与 Playwright，版本见 [environment.yml](environment.yml)。

> ⚠️ **使用须知**
>
> 本项目为**个人技术探索与作品集展示**项目，与《名将杀》游戏运营方无任何关联，仅供个人学习、研究、技术交流使用：
>
> 1. 禁止商业使用；
> 2. 禁止外挂化改造（自动点击、进程注入、内存修改、hook、反作弊绕过）；
> 3. 采集数据与屏幕截图仅限本地学习研究使用，禁止二次发布；
> 4. 武将头像默认从官网下载用于本地展示，AI 生成内容仅供参考，法律风险请自行评估；
> 5. 工具只读屏幕，不向游戏发送任何输入，也不自动执行任何游戏操作；全部决策与操作由玩家本人完成。
>
> 详见 [LICENSE](LICENSE)（附加使用条款）与 [TERMS.md](TERMS.md)。桌面应用在首次启动或条款更新后展示免责声明，确认后进入。

## 功能一览

- **选将推荐**：固定 2×4 卡片，识别选将页面或导入本地图片，展示推荐指数、相性与历史胜率。
- **对局攻略**：核对 2v2 阵容后给出总览、我方打法与对抗思路。
- **武将资料库**：武将信息、攻略指南、武将相性三个页签，支持编辑；卡牌图鉴只读浏览。
- **AI 攻略与相性生成**：API 或浏览器两种模式，默认注入 RAG 规则语料（过时与落后语料自动排除，索引不可用或语料降级时补注核心规则摘要），支持全量、增量与指定范围。
- **屏幕采集与 OCR**：轮询读取五品牌模拟器画面，识别选将页武将名，画面长时间无变化时自动暂停。
  识别存疑的名称可人工确认，纠错规则可在白名单界面维护；官方 PC 客户端的窗口采集已接入，入口暂隐藏。
- **巅峰赛选将**：实时识别牌面，给出候选池、禁选建议与实战配队。
- **实战配队**：导入或手工维护配队数据，支持全量与按武将两种导入方式（按武将只增改不删除），供选将推荐与巅峰赛共用。
- **官方数据同步**：公告更新监控、榜单导入（图片识别或官网接口）、卡牌百科变更捕获。
- **知识库维护**：语料构建、向量索引、索引精化与元规则母本的可视化工作台；语料有效性可对照官方调整逐条判定（判失效即从 AI 注入排除，AI 预判只给建议不自动判定），「本周待办」按六步串起维护流程；元规则母本支持每周分诊起草——数据变更逐条经大模型判定后起草提案，人工审阅后合入。
- **数据安全**：写入前自动快照，可按差异预览从备份恢复；状态栏芯片提示数据是否过期。

## 技术特性

- **屏幕识别管线**：OpenCV 模板匹配前置过滤，RapidOCR 双套件识别（主引擎加复核引擎），汉字特征库做名称纠错。
  详见[名称纠错算法说明](docs/design/ocr_name_correction.md)与[OCR 引擎升级评估](docs/design/ocr_engine_upgrade_eval.md)。
- **RAG 语料分层**：ODS、DWD、mart 三层加工，语料块带版本戳与人工有效性判定，检索默认只召回当前版本。
  详见[知识库模块说明](docs/code_desc/module_rag.md)。
- **编码器 ONNX 化**：bge-small-zh-v1.5 导出为 ONNX，运行期只依赖 onnxruntime 与 tokenizers。
  详见[编码器 ONNX 化设计](docs/design/embedding_onnx_migration.md)。
- **多品牌模拟器连接**：MuMu、雷电、夜神、逍遥、蓝叠的注册表探测、端口段兜底与进程反查。
  详见[多模拟器连接需求](docs/design/emulator_multi_brand_requirements.md)。
- **测试与交付**：CI 并行执行全量测试并带超时与崩溃重跑兜底，ruff 检查前移到 pre-commit；PyInstaller 精简与完整双模式打包，发版前跑烟雾测试。
  详见[打包发版指南](打包发版指南.md)与[CI 说明](docs/ci_parity.md)。

## 快速开始

### 打包版用户

双击 `mjs_agent.exe`，同意使用须知后跟着首启向导走：环境自检、连接模拟器并体检分辨率、试识别。
任一步失败，界面会指出问题并给出可点的修复动作。向导可随时跳过，跳过或完成不再打扰，之后可从「帮助 → 重看首启引导」找回。
模拟器分辨率建议设为 **2560×1440 或其等比（如 1920×1080）**。

### 开发者

```bash
conda env create -f environment.yml
conda activate myenv
playwright install msedge                      # 浏览器模式需要 Edge 内核
python -m src.scripts.fetch_recheck_models     # 预取 OCR 复核引擎模型三件套
python -m src.main
```

Windows 下也可双击仓库根的 `start.bat` 一键启动（自动切 UTF-8 代码页，默认用 myenv 解释器、缺失时回退 PATH 中的 python）。

运行测试与静态检查：`python -m pytest tests/ -v`、`python -m ruff check src tests`。
使用真实数据前需要先同步私有数据仓，见[数据与合规](#数据与合规)。

## 常用命令

| 类别 | 命令 | 说明 |
|------|------|------|
| 采集 | `python -m src.scraper.official` | 全量采集并下载头像，`--skip-images` 跳过头像 |
| 采集 | `python -m src.scraper.incremental --incremental` | 增量采集，`--hero` / `--hero-id` 指定武将 |
| 生成 | `python -m src.scraper.ai_batch --guide`（或 `--synergy`） | AI 生成攻略或相性，`--browser` 走浏览器模式，`--dry-run` 预览成本 |
| 语料 | `python -m src.scripts.maintain_rag --force --build-index` | 重建语料与向量索引 |
| 运维 | `python -m src.scripts.ops weekly` | 一条命令完成周更：拉取、比对、语料维护、测试、回推 |
| 运维 | `python -m src.scripts.doctor` | 只读自检，输出 PASS / WARN / FAIL 与修复动作，`--offline` 跳过网络检查 |

参数说明见[AI 批量生成模块](docs/code_desc/module_ai_batch.md)与[爬虫与数据采集模块](docs/code_desc/module_scraper.md)。
周更流程见[周更操作手册](docs/周更操作手册.md)。

## 架构概览

```
┌────────────────────────────────────────────────────────────┐
│ UI 层  src/ui/                                             │
│ PySide6 主窗口、推荐面板、武将资料库、对局攻略、知识库维护 │
├────────────────────────────────────────────────────────────┤
│ 业务服务层  src/business/                                  │
│ 采集与识别编排、公告与卡牌同步、分析与推荐、数据新鲜度判定 │
├────────────────────────────────────────────────────────────┤
│ 采集层  src/scraper/ + src/capture/ + src/ocr/ + src/rag/  │
│ 官网采集与 AI 生成、模拟器截图、模板匹配与 OCR、向量检索   │
│ 语料与维护脚本位于 src/scripts/                            │
├────────────────────────────────────────────────────────────┤
│ 数据层  src/data/                                          │
│ Pydantic 模型、DataFacade、JSON 持久化与写前快照           │
└────────────────────────────────────────────────────────────┘
```

四层之间通过 Qt Signal 通信，业务服务层不引用 UI。完整的分层说明见[项目总览](docs/code_desc/summary.md)。
调用关系见[调用图](docs/call_graph/)。

主要数据流：

```
武将采集   官网页面 → 解析清洗 → 校验 → 武将数据与头像
AI 生成    武将数据 + 规则语料 → LLM → JSON 提取与校验 → 攻略与相性数据
屏幕识别   模拟器截图 → 模板匹配 → OCR → 名称纠错 → 推荐面板 / 对局攻略
巅峰赛     模拟器截图 → 卡位检测 → 名条 OCR → 候选池 / 禁选建议 / 实战配队
公告监控   官方公告 → 章节过滤 → 百科逐武将 diff → 用户确认 → 精准更新
卡牌百科   官网手牌库 → 抓取 diff → 快照 → 用户确认 → 应用更新
语料维护   源数据 → 语料构建 → 向量索引 → 生成时注入
```

## 目录结构

```
test_project/
├── src/
│   ├── main.py        # 应用入口
│   ├── config/        # 配置、日志、版本与原子写等基础设施
│   ├── data/          # 数据模型与 JSON 持久化
│   ├── scraper/       # 官网采集与 AI 批量生成
│   ├── business/      # 业务服务层
│   ├── capture/       # 屏幕图像采集
│   ├── ocr/           # 模板匹配与文字识别
│   ├── rag/           # 向量索引与混合检索
│   ├── scripts/       # 语料构建、运维与数据同步脚本
│   └── ui/            # PySide6 界面
├── data/              # JSON 数据、RAG 语料与索引、榜单 CSV；源数据不入版本库
├── templates/         # OCR 模板截图
├── config/            # API 档案、模型价格、OCR ROI 与势力配色
├── tests/             # 测试用例
└── docs/              # 文档，见下方文档导航
```

顶层的 `release.py` 与 `mjs_agent.spec` 用于打包发版，`config.env.example` 是配置模板。
逐文件注释见[项目总览](docs/code_desc/summary.md)。

## 配置

`config.env` 承载运行参数，完整键位与注释见 [config.env.example](config.env.example)，打包版首次启动以它为模板生成。
AI 生成读取配置的优先级为：启用的 API 档案 > `config.env` > 环境变量 > 默认值。

- **API 档案**：`config/api_profiles.json`，支持多供应商多账号，同一时间只启用一个档案。
- **价格与配色**：模型价格在 `config/model_pricing.json`，势力配色可在「配置 → 势力配色」中可视化编辑。

## 数据与合规

本仓库只包含源代码、测试和 `data/samples/` 中的全虚构示例数据。
官网抓取内容与基于官方内容的维护数据（武将与卡牌数据及文案、头像、攻略语料、点数花色、装备属性、武将分类、调整时间轴）不随仓库分发。
这些内容依据 LICENSE 附加条款存放在独立的私有数据仓，经以下命令在本地获取：

```bash
git clone <私有数据仓地址> ../mjs_data_private   # 首次：私有仓与公开仓同级放置
python -m src.scripts.pull_data pull             # 拉取 + sha256 校验 + 原子落位工作区
python -m src.scripts.pull_data push             # 周更/采集后回推私有仓（先做数据有效性守卫）
python -m src.scripts.pull_data push --dry-run   # 只打印将发生的动作
```

- 私有仓默认位于项目同级 `mjs_data_private`，位置不同时用环境变量或 `config.env` 中的 `MJS_DATA_REPO` 指定。
- **pull 会覆盖**工作区中与私有仓不同的文件（可能是尚未 push 的本地修改），覆盖前先备份到 `data/backups/`（命名 `data__<文件名>-<时间戳>.json`），误覆盖可从备份找回。
- push 带数据有效性守卫（JSON 可解析、非空、武将条数下限）并拒绝脏工作区，校验不过不会写入私有仓。
- 数据来源与采集时间登记在 [data/SOURCES.md](data/SOURCES.md)；`guides.json` / `synergies.json` 为 AI 生成内容，不入任何仓库。
- 早期提交（2026-06-07 至 2026-10-02）曾包含此类内容，git 历史按原样保留；处置说明见 LICENSE「第三方内容与历史说明」与 TERMS.md 第 11 节。

**合规执行**

- 官网访问均为只读采集：robots.txt 连同抓取时间与哈希存档于 `logs/robots_cache/`，24 小时内不重复请求。
  每次抓取前校验目标 URL，`Disallow` 路径拒绝抓取（公告与图片域名按各自规则），robots.txt 获取失败时放行并告警。
- 采集使用如实爬虫标识 `mjs-agent/1.0`，不伪装浏览器 User-Agent；头像下载逐张限速并内置连续失败熔断。
- AI 网页模式（`--browser`）的自动化访问方式与请求间隔披露于 TERMS.md 第 7 节；条款实质修订时递增版本并要求重新确认。
- 代码**不包含**任何 ADB 输入、自动点击等自动操作能力，声明见 `src/capture/adb_screen.py`、`src/capture/pc_client.py` 等采集模块的文档字符串。
  相关功能的 Issue / PR 一律拒绝。
- 本项目与《名将杀》游戏及其运营方无任何关联，未经授权或认可；项目名称中对游戏名称的引用仅为说明适配对象（指示性使用），不使用官方 logo、美术素材等任何官方标识素材（TERMS.md 第 5 节）。

Git 历史中的三个提交署名（`chen-xianghao920` / `Chen-XH` / `CXH0920`）均为开发者本人于不同机器配置下的早期提交。
未对历史签名做统一改写；当前统一署名为 [chen-xianghao920](https://github.com/chen-xianghao920)。

## 文档导航

| 文档 | 内容 |
|------|------|
| [docs/project_doc.md](docs/project_doc.md) | 完整的业务处理逻辑与模块细节 |
| [docs/code_desc/](docs/code_desc/) | 按模块的职责、核心逻辑与接口；[项目总览](docs/code_desc/summary.md) 含完整目录结构与四层架构 |
| [docs/call_graph/](docs/call_graph/) | 各模块调用图 |
| [docs/spec/](docs/spec/) | 设计规格（UI、采集与 OCR、AI 批量生成、配置等） |
| [docs/design/](docs/design/) | 设计决策与需求文档 |
| [docs/prompts/](docs/prompts/) | AI 攻略与相性生成的 Prompt 模板 |
| [docs/周更操作手册.md](docs/周更操作手册.md) | 周更流程、检查清单与速查表 |
| [打包发版指南.md](打包发版指南.md) | PyInstaller 打包流程、spec 设计与故障排查 |
| [docs/开发历程.md](docs/开发历程.md) | 迭代阶段表（原 README「开发状态」） |
| [docs/retrospective.md](docs/retrospective.md) / [docs/待开发功能记录.md](docs/待开发功能记录.md) | 历史问题复盘与避坑指南 / 条件触发与暂不排期的功能 |
| [docs/代码规模台账.md](docs/代码规模台账.md) / [docs/ci_parity.md](docs/ci_parity.md) | 代码规模台账 / CI 与本地环境差异 |
| [docs/元规则整理-完整版.md](docs/元规则整理-完整版.md) | 规则知识库母本（机器校验） |
