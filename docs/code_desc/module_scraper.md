# 模块：爬虫与数据采集

> 对应目录：`src/scraper/official_source/` + 根 CLI 入口
> 职责：从官网解析武将数据、数据清洗与校验（**技能描述拆段纯文本标题等值判定**）、头像下载、**写入前守卫（全量五道规模守卫 + 增量损坏硬停）**、**爬虫合规（如实标识 / robots.txt 规则执行 / 自动化访问披露）**、**本地扩展字段保护**、**公告更新候选武将粒度过滤**、**官网榜单接口采集 `hero_ranking`（最新一期三板块榜单）**
> 文档日期：2026-12-23（基线 `cfa4453`；官网采集域自 `a5eca65` 2026-12-07 起无代码变更）

---

## 一、模块职责

本模块负责从[名将杀官网百科](https://mjs.ztgame.com/baike/)获取武将原始数据。官网不提供 REST API，数据通过 Nuxt.js 打包在 JS chunk 中。模块的核心工作是从 JS 文本中提取数据、清洗字段、映射到 Pydantic 模型并输出为 JSON。

功能包括：
- **全量采集** — 从官网下载全部武将数据（写入前五道规模守卫，拦截官网改版导致的空数据/截断数据/解析丢失覆盖）
- **增量采集** — 只采集本地没有的新武将（损坏本地文件硬停，堵死"损坏 → 空集 → 全量覆盖"静默销毁链）
- **指定采集** — 按武将名或 ID 采集特定武将
- **头像下载** — 从官网下载武将头像到 `images/` 目录
- **公告监控** — 拉取官方公告 API，仅对 `【新增武将】/【武将调整】` 章节相关公告提醒；百科逐武将哈希 diff 确认"什么真的变了"
- **爬虫合规** — 如实声明本项目 User-Agent、存档并执行站点 robots.txt 规则、按访问频率上限控制请求节奏（详见 3.10 节与 `TERMS.md`）
- **本地扩展字段保护** — `title` / `difficulty` / `mode_viability` 为用户手工维护的本地数据，采集不覆盖（由 `carry_over_local_fields()` 回填）

---

## 二、文件结构

```
src/scraper/
├── __init__.py
├── official.py              # 全量采集 CLI 兼容入口（委托 official_source.full.main）
├── incremental.py           # 增量采集 CLI 兼容入口（委托 official_source.incremental.main）
└── official_source/
    ├── __init__.py          # 空
    ├── adapter.py           # 官网页面与 JS chunk 解析适配器（状态机核心）
    ├── crawler.py           # 网络请求（如实 User-Agent + robots.txt 存档与规则执行）、数据清洗委托、校验与头像下载（save_json_atomic 委托 atomic_write_json）
    ├── hero_fields.py       # 字段清洗纯函数（clean_html 多层实体解码）+ 本地扩展字段保护（carry_over_local_fields）
    ├── full.py              # 全量采集实现（CLI main + refuse_write_reason 五道写入守卫 + 本地字段回填 + 写前快照）
    ├── incremental.py       # 增量/指定采集实现（CLI main + 损坏/缺 id 硬停 + 空目标退出码失败 + 本地字段回填 + 写前快照）
    ├── announcement.py      # 公告 API/回退解析、武将相关判定、百科逐武将 diff
    ├── hero_ranking.py      # 官网武将胜率专题页榜单接口采集（最新一期三板块，8d8bd62 新增）
    └── card_baike.py        # 官网手牌库卡牌抓取、diff 与快照
```

根目录的 `official.py` 与 `incremental.py` 是薄薄的兼容入口（仅 6 行，导入子包 `main`），真正的业务逻辑都在 `official_source/` 下；`official_source/__init__.py` 为空文件。

`crawler.py` 不再自持字段清洗实现，改为从 `hero_fields.py` 导入并 `__all__` 重新导出 `clean_html` / `carry_over_local_fields` / `LOCAL_EXTENSION_FIELDS`——既有 caller 继续经 `crawler.clean_html` 等路径调用，签名与语义不变。

---

## 三、核心逻辑

### 3.1 JS chunk 解析管道

官网武将数据经过 5 步转换才能成为可用的 JSON：

```
官网首页 HTML
  ① fetch(BAIKE_URL)  → HTML
  ② adapter.find_chunk_url(html)  → JS chunk URL
  ③ fetch(chunk_url)  → JS 文本（约 300 KB）
  ④ adapter.extract_js_array(js_text)  → 外层 [ ... ] 字符串
  ⑤ adapter.js_to_json(array_str)  → Python list[dict]
  ⑥ 等价调用：adapter.parse_heroes_chunk(js_text)  → 同上
```

**适配器边界：** `official_source/adapter.py` 集中承载官网页面与 chunk 的格式假设；官网改版时只需修改该文件。两个关键函数——`find_chunk_url`（从首页定位 `/_nuxt/mjbk.<hash>.js`）与 `extract_js_array`（定位 `const e=[...]` 变量）——在找不到预期模式时都会把现场信息（页面/JS 前 300 字符 + 已发现的其他 `_nuxt` 脚本列表）写入错误日志和异常消息，改版当天即可定位。

**robots.txt 存档与规则执行（637102b 存档 / 9180cf0 规则执行）**：`crawler.py` 在每次抓取前先将目标站点的 robots.txt 存档到 `logs/robots_cache/robots.txt`（附带 `robots_meta.json` 记录抓取时间与 sha256，24 小时 TTL），并解析其规则在请求前校验目标 URL——被 `Disallow` 的路径抛 `RobotsDisallowedError` 拒绝请求；存档或规则不可得时降级放行并告警。存档失败不影响抓取流程。详见 3.10 节。

**字符级状态机（`js_to_json`）：** JS 对象数组（无引号键、`undefined`、尾逗号）不是合法 JSON。旧实现使用三步正则预处理，会被技能描述里的 `效果{x:1}`、`,变化:无` 等内容误改写。当前改为**字符级状态机**，单遍扫描，仅在字符串字面量之外执行改写：

- **状态维度**：仅一个 `quote: str | None` 变量——记录当前是否在 `"'/` 引号内，以及是哪种引号。
- **字符串内**：原样抄入输出；`\` 后跟任意字符算作转义（跳过两位），引号闭合同种字符时退出字符串状态。
- **字符串外**：遇到 `:` 时用 `_UNDEFINED_VALUE_RE` 探测 `undefined` → `null`；遇到 `,` 后用 `_TRAILING_COMMA_RE` 判断是否为 `]`/`}` 前的尾逗号，是则丢弃；遇到 `{` 或 `,` 后处于**对象键位置**，用 `_KEY_POSITION_RE` 匹配标识符并补双引号（`a:` → `"a":`），键后再补一次 `undefined` → `null` 处理。

关键实现节选（`src/scraper/official_source/adapter.py`，`_to_json_text`）：

```python
def _to_json_text(text: str) -> str:
    out: list[str] = []
    i = 0
    n = len(text)
    quote = ""
    while i < n:
        ch = text[i]
        if quote:
            out.append(ch)
            if ch == "\\" and i + 1 < n:
                out.append(text[i + 1])
                i += 2; continue
            if ch == quote:
                quote = ""
            i += 1; continue
        if ch == '"' or ch == "'":
            quote = ch; out.append(ch); i += 1; continue
        if ch == ":":
            out.append(ch); i += 1
            m = _UNDEFINED_VALUE_RE.match(text, i)
            if m: out.append("null"); i = m.end()
            continue
        if ch == ",":
            if _TRAILING_COMMA_RE.match(text, i + 1):
                i += 1; continue
            out.append(ch); i += 1
        else:
            out.append(ch); i += 1
        if ch in (",", "{"):
            m = _KEY_POSITION_RE.match(text, i)
            if m:
                out.append(text[i:m.start(1)])
                out.append('"') + out.append(m.group(1)) + out.append('"')
                out.append(text[m.end(1):m.end()]); i = m.end()
                m2 = _UNDEFINED_VALUE_RE.match(text, i)
                if m2: out.append("null"); i = m2.end()
    return "".join(out)
```

**括号深度计数器提取 JS 数组（`extract_js_array`）：** 不使用正则 `r"\[.*\]"`，因为 JS 数组嵌套对象，内部方括号字符会让正则过早闭合。当前同样使用字符级状态机，与 `js_to_json` 共享"在字符串内跳过"思路——遇到 `"'/` 引号即进入字符串态，期间方括号、花括号原样计数但不增深度；这样技能描述里 `if (x<y)` 之类的字符串内容不会干扰。

```python
def extract_js_array(js_text: str) -> str:
    start_marker = "const e=["
    start = js_text.find(start_marker)
    # 失败时带出 JS 前 300 字符日志，便于改版诊断
    if start < 0:
        raise RuntimeError("官网 JS 中未找到 ... 起始标记（可能已改版）")
    start += len(start_marker) - 1
    depth = 0
    quote: str | None = None
    escaped = False
    for index in range(start, len(js_text)):
        char = js_text[index]
        if quote:
            if escaped:
                escaped = False
            elif char == "\\":
                escaped = True
            elif char == quote:
                quote = None
            continue
        if char in ('"', "'", '`'):
            quote = char
        elif char == "[":
            depth += 1
        elif char == "]":
            depth -= 1
            if depth == 0:
                return js_text[start : index + 1]
    raise RuntimeError("JS 数组未闭合")
```

> **设计思路：** `extract_js_array` 与 `_to_json_text` 都坚持"在字符串字面量内不做任何结构化改写"——旧版简单深度计数器 + 全局正则会被技能文本里的 `变化:无`、`效果{x:1}` 误伤导致整批解析失败。

### 3.2 数据清洗（transform）

每条原始数据经过 `transform()` 映射为模型字段：

| 原始字段 | 目标字段 | 处理方式 |
|----------|----------|----------|
| `id` | `hero.id` | 直接取，缺失则跳过整条 |
| `name` | `hero.name` | `clean_html()` 去标签解码，缺失则跳过整条 |
| `dynasty` | `hero.faction` | `clean_html()` |
| `p_positioning` | `hero.position` | `clean_html()` |
| `p_blood_max` | `hero.max_hp` | int()，失败默认 4 |
| `p_card_max` | `hero.max_hand` | int()，失败默认 4 |
| `gender` | `hero.gender` | `GENDER_MAP = {1:"男", 2:"女"}`，默认男 |
| `skill`（遍历） | `hero.skills[]` | `split_skill_desc()` 拆分 |
| `icon_url` | `hero.icon_url` | 直接取 |
| _(固定值)_ | `hero.last_updated` | 当日 `date.today().isoformat()` |
| _(回填)_ | `hero.title` / `hero.difficulty` / `hero.mode_viability` | 官网不提供，`transform()` 不再输出；由 `carry_over_local_fields()` 从旧 `heroes.json` 按 id 回填（详见 3.10 节） |

**技能拆分逻辑（`split_skill_desc`，4367444 重写为逐行混合式；5747bae 恢复同名标题覆盖语义）：**
判定不再依赖标签结构——按 `</p>` 切行、行内 `<p>` 开标签与 `<br>`（含大写 `<P>`/`<BR>`，`_BLOCK_SPLIT_RE` 大小写不敏感，`<p>` 可带属性）切片，标题以**纯文本等值匹配词表** `SKILL_SECTION_TITLES`（`技能描述/技能详情/技能详解/结算详情/结算详解/技能典故/设计思路` 等）：`<b>` 包裹 / 漏包加粗 / 标题与正文同段以 `<br />` 换行（官网「萧思话·松石间意」事故形态——旧正则把整段判为非标题段，空描述且典故污染结算）/ 标题的 `<p>` 前夹游离文字（上一段漏写 `</p>`、闭合标签大写致切行失效——标题词粘进正文片而认不出标题）均免疫：
- 行内无标题片时整行清洗（与历史行为逐字节一致——正文段内 `<br>` 切片不加空格拼接，`hero_content_hash` 纳入 description/settlement，文本差异会误报「武将资料更新」公告并使忽略名单失配）；首个标题前的正文攒入 `prelude`
- 描述按「技能描述」→「技能详情」→「技能详解」顺序认领首个命中（官网标题措辞不统一）→ `description`
- 保留「结算详情/结算详解/技能详解/技能详情」→ `settlement`（取第一个**未被描述认领**的命中，避免同一段文字两处重复）
- 丢弃「技能典故」「设计思路」（lore 文本，对游戏策略无帮助）
- **空正文标题段不参与认领**：「技能描述」标题下无正文时认领链继续落到「技能详情」，不再截断为空描述导致增量采集中止
- **同名标题后者有正文才覆盖**（5747bae）：正文片先攒进 `current_parts`、攒到内容才写入 `sections`——同名标题再次出现时沿用历史语义「本次出现攒到正文才覆盖先前的」；无正文（如多敲了一个空标题段）不清空先前的内容，也不参与认领。切换标题或收尾时统一落盘
- **prelude 兜底**：描述认领全落空时用首个标题前攒下的正文兜底（官网漏写首标题不再静默丢正文）
- `transform()` 新增空描述告警：原文有正文但解析为空时带武将名/技能名打 warning（疑似官网新排版，日志直接可见，不必等 Pydantic 校验报错倒查）
- 存量输出逐字节一致（实网对照 201 武将 499 技能仅 3 条差异且全部为修复：id=217 空描述、id=190/id=177 典故正文混入结算字段的存量污染）

### 3.2.1 全量采集写入前守卫（full.py，1fbfce4 新增 / a78e801 第五道）

纯函数 `refuse_write_reason(validated: list[dict], out_path: Path, raw_ids: set | None = None) -> str | None`，五道规模守卫任一触发即返回拒绝原因，`crawl()` 写入分支据此打印 `[中止] 写入守卫触发` 并 `sys.exit(1)`（UI 经退出码显示失败而非"完成"）：

1. **校验通过 0 条**——官网改版产出空数据；
2. **技能总数为 0**——全部武将 `skills` 之和为空；
3. **空技能描述占比超 20%**（`MAX_EMPTY_DESC_RATIO = 0.2`）——按 `description.strip()` 为空计数，拦截"官网返回壳子数据"；
4. **本地已有但官网也存在、却没进校验结果的武将**（a78e801）——当 `raw_ids` 非空时，对旧文件中「id ∈ raw_ids 且 id ∉ validated」的条目计数并拒绝，报错如「本地 N 个武将在官网存在但校验未通过（id 预览，最多 10 个），疑似解析丢失」；官网原始数据里本就没有的（真下架）不拦；
5. **较现存条数跌幅超 30%**（`MAX_COUNT_DROP_RATIO = 0.3`）——仅当 `out_path` 存在且可解析为非空 list 时比较 `len(validated) < len(old) * 0.7`；**旧文件损坏时第 4/5 道跳过直接放行**——全量重爬正是恢复手段，保持"官网正常时重爬可修复损坏文件"的路径畅通。

通过守卫后先 `carry_over_local_fields(validated, _load_previous_heroes(out_path))` 回填本地扩展字段，再 `snapshot_to_backups(out_path)` 写前快照，最后 `save_json_atomic` 落盘。测试 `tests/test_crawler.py` 共 53 例。

> **设计思路：** 与模型层 `Skill` 字段 `min_length=1` 约束互补——模型层拦截"显式空串"，守卫层拦截"字段整体缺失/占比异常"的整批坏数据；第 4 道进一步区分"官网真下架"与"解析/校验环节丢数据"，防止单点解析失败静默删库。三层共同保证"官网改版不会静默覆盖本地好数据"。

### 3.3 增量采集

`src/scraper/official_source/incremental.py` 三种模式：

```bash
python -m src.scraper.incremental --incremental        # 只追加本地没有的新武将
python -m src.scraper.incremental --hero 诸葛亮,关羽    # 按名称采集（模糊匹配）
python -m src.scraper.incremental --hero-id 52,114      # 按 ID 采集
```

内部流程：
1. `fetch_all_raw()` 拿全量原始数据；
2. `load_existing_ids()` / `filter_by_names()` / `filter_by_ids()` 筛出目标子集；
3. `run()` 分三种写入策略：
   - **增量（`append=True`）**：追加本地缺失的武将；
   - **指定（`replace_ids`）**：**只替换新数据校验通过的武将**（78d98e2）——`replace_ids` 取自官网找得到的原始数据（早于校验），按它直接删旧会让解析/校验失败的武将连本地旧记录一起被删（它们只是没更新，不是下架）；现取 `replace_ids & validated_ids` 先删旧再写入，校验未通过者保留本地旧记录；
   - **皆否**：全量覆盖。
   替换与追加两种模式在合并前统一 `carry_over_local_fields(validated, existing)` 回填本地扩展字段（详见 3.10 节）。
4. 写入模式最后统一 `snapshot_to_backups(output_path)` 写前快照再 `save_json_atomic`（b181e13）。
5. **落盘回报行**（78d98e2）：保存后紧随输出 `[写入武将] id,id,id`（`flush=True`）——父进程 `HeroFetchService` 据此只消费实际写入的武将（见 [`./module_business.md`](./module_business.md) §3.1）；须紧随保存输出，其后的头像下载可能异常退出，届时已写入的数据不应被当作未更新。

**空结果退出码全部改失败（b181e13 / 1d8334a）**：`run()` 清洗后 0 条不再打印"无新数据需要处理"以退出码 0 结束（会被 UI 读作完成），改为打印 `[中止] 目标武将清洗后 0 条（疑似官网结构变更）` 并 `sys.exit(1)`；校验全部失败同样 `sys.exit(1)`。`main()` 中"空目标"（筛选后 `target_raw` 为空，如所选武将已下架或 ID 无效）自 1d8334a 起也从退出码 0 改为 `sys.exit(1)`——父进程 QProcess 以退出码判定成败，0 会让"一条都没采"显示成成功，公告更新随后 `mark_applied` 把待更新武将静默丢弃。

**损坏/缺 id 本地文件硬停（b181e13 / 8a46a43 / 74ad9b9）**：`_load_heroes_file()` 对解析失败、**顶层非数组**（如整个 dict）、或**存在条目缺 id / id 非正整数**的文件（`_hero_id_is_valid()` 校验，报错列出下标前 10 个）先 `_backup_corrupt_file()` 改名 `heroes.corrupt-<时间戳>.json` 留存再返回 `None`。逐条校验 id 而非只在遍历时下标访问：合法 JSON 数组中某条缺 id（手工编辑/外部工具写入/旧版本残留）时，替换与追加模式会在**已完成全量抓取之后**抛 `KeyError`，用户看到的是堆栈而非"数据文件已损坏"的结论。`load_existing_ids()` 损坏时返回 `None` 而非空集——增量入口与替换/追加两个写入分支收到 `None` 均打印中止信息并 `sys.exit(1)`，堵死"损坏改名 → 空集 → 把整个 heroes.json 覆盖成只剩指定 1~2 个武将"的静默销毁链路。

**默认数据路径归运行时可写根（6b21d75）**：`full.py DEFAULT_OUTPUT = PROJECT_ROOT/"data"/"heroes.json"`、`incremental.py DEFAULT_DATA_DIR = PROJECT_ROOT/"data"`（原均为 BUNDLE_ROOT）。背景：打包 frozen 下 BUNDLE_ROOT（`<exe>/_internal`）只读、PROJECT_ROOT（exe 同级）可写，原"写入可写根、读取钉死只读根"的分裂不暴露于开发态（两根相等），打包态则致抓取结果落只读 `_internal`、UI 与数据芯片不可见；归位运行时根后与首启部署的基线副本、UI 读取链路同根。同批治理另有 `ai/batch.py DEFAULT_DATA_DIR` 与 `rule_summary._CORE_RULES_FILE`（见 module_ai_batch.md），常量落点由 `tests/test_ranking_csv_runtime_root.py` 以双根分裂模拟锁死。

### 3.4 头像下载

`download_hero_images()` 遍历官网原始数据，取 `icon_url` 和 `name`：
- 文件路径固定为 `images/{武将名}.png`；角色名经 NFC 规范化后仅允许中文、字母、数字、`_`、`-`（`SAFE_IMAGE_NAME_PATTERN`），并拒绝 Windows 保留名；
- 仅允许从 `https://siteres.ztgame.com` 下载，通过自定义 `_NoRedirectHandler` 逐跳校验重定向目标（至多 3 次），非官方域名即时拒绝；
- 图片域与主站不同源，`_open_image_response()` 入口先经 `_ensure_robots_allowed()` 按该主机独立获取的 robots 规则校验（获取一次并进程内缓存），被禁止则不发起请求；
- 响应以 64 KiB 分块下载，最大 5 MiB；`content-type` 非 `image/png` 直接拒绝；
- 临时文件经 Pillow 双重解码验证：格式必须是 PNG、像素数不超过 4,000,000、`verify()` 通过，`load()` 后再原子替换正式头像；失败临时文件由 `finally` 清理；
- 逐张请求间隔 0.5 s；连续失败 5 张熔断中止本次下载，避免对源站瞬时连发触发限流；
- `skip_existing=True` 时跳过已存在的文件。

### 3.5 公告监控

公告列表页是 Nuxt 对公开 JSON API 的 SSR 展示，接口为 `https://ucmsv2api.ztgame.com/api/news/list`（`site=mjs&type=notice&page=1&per_page=5`），单次返回 5 条公告全文。

- `fetch_latest_announcements()` — 请求公告 API；失败回退解析 `notice-1.html` 的 `<li>`（仅 title/date/url，`content_missing=True`，无真实 id 使用负数合成 id，避免与 API 正数 id 混同；去重主键是 URL）。API 与 HTML 回退均失败时抛 `AnnouncementFetchError`（带两次失败原因）。
- `classify_hero_related(title, content_html, hero_names)` — 仅按 `【新增武将】/【武将调整】/【武将加强】/【武将削弱】/【武将修改】` 章节标题判定相关；新增章节内独立成行的 2-10 字中文/间隔号（`STANDARD_HERO_NAME_RE` 同源定义）视为新武将名，可带单个括号说明（「刘裕（战令武将）」「周处（10月15日05:00更新）」），取裸名；调整章节内按 `名称（增强|削弱|调整|加强|修改|新增）` 且名称符合 `STANDARD_HERO_NAME_RE`（2-10 字中文/间隔号，过滤活动/联动模式前缀如「《三国》刘备」「《三国》曹操」），或已知武将名单字面命中；正文其他位置提及武将名不判相关；不在本地名单的名字标 `known=False`。
- `extract_hero_changes(title, content_html)` — 从公告正文提取武将变更事件（`hero` + `change_type` + `skills`），供 `build_timeline_events` 组装后写入 `data/mjs_adjustments.json`。新增章节内独立短名称行（`NEW_HERO_LINE_RE` 的可选括号说明组取裸名，与 `classify_hero_related` 同一条正则）开启武将块，后续 `技能名：描述` 收集登场技能名列表（属性行以 `——`/`--` 开头跳过）；调整章节按 `ADJUST_SECTION_NAMES` 逐章节名扫一遍，`CHANGE_RE` 识别块头边界（先收尾上一武将），名称经 `STANDARD_HERO_NAME_RE`（2-10 字中文/间隔号）放行后开启武将块且 `change_type` 经 `normalize_change_type` 归一（"加强"→"增强"、"修改"→"调整"），非标准名块头（如活动武将「《三国》曹操」）与 `BOND_ADJUST_RE` 命中的「（羁绊调整）」子块均先收尾上一技能再显式置空 `current` 整块跳过以防技能串位或覆写；`修改前/修改后：` 两行配对捕获同一技能的前后描述，独立短名称行（`SKILL_NAME_LINE_RE`，首字汉字 1-10 字，兼容单字技能名如司马懿「忍」）开启技能块，`技能名：描述` 视为变更摘要（全/半角冒号均可）；解析不出技能明细时保留 hero 级事件（`skills` 为空）不丢变更。
- `build_timeline_events(announcements, cutoff_date=None)` — 遍历 `hero_related=True` 的公告，经 `extract_hero_changes` 拆出事件并补上 `date`/`source="announcement"`/`ref`（公告 URL 或 `id:<id>`）/`announcement_title`；`cutoff_date` 缺省取时间轴 `init_source_last_updated`，过滤 A 类全量快照已覆盖的旧公告；时间轴未初始化时缺省回退空串（全新安装全量收录）。
- `hero_content_hash(hero)` — 官网字段（name/faction/position/max_hp/max_hand/gender/skills/icon_url）NFKC+去标签规范化后 md5，不含本地扩展字段。
- `build_hero_snapshot()` / `diff_heroes()` — 与 `data/baike_snapshot.json` 逐武将比对，输出 `{added, modified, removed}`。
- `fetch_baike_heroes()` — 复用 `fetch_all_raw() → transform() → validate_heroes()` 获取清洗后百科武将，失败返回 `None` 不中断。
- `hero_field_diff_summary(local, official)` — 字段级差异摘要（势力/定位/性别/体力/手牌/技能描述与结算，含新增/移除技能），中文、每行限长截断。
- `format_hero_full_text(hero)` — 武将只读全文（用于确认对话框的本地 vs 官网对比）。
- `build_update_candidates(announcements, local_heroes, official_heroes, diff)` — 组装"更新武将数据"确认候选：ready 公告解析武将与 diff `added`/`modified` 并集、按名称去重（后续来源补充缺失 ID）、附带摘要与本地/官网全文；`official_heroes=None` 时跳过摘要计算（降级）。**武将粒度过滤（e435cb0）**：ready 公告已消费的武将（`applied_heroes` 消费记录）不再作为候选提示；**公告来源候选补官网 id**——本地未收录的公告来源武将在官网可用时补 `hero_id = int(official["id"])` 作指定采集目标（所见即所得，配合确认框统一走指定采集）

**公告状态机修复（避免本地已采集武将误报新增 + 滞后窗口期公告被永久吞掉）：**

- `AnnouncementManager.merge_new()`（`src/data/announcement_manager.py`）：`baseline=True` 首次运行时只记录不提醒（状态置 `APPLIED`）；非武将相关公告同样置 `APPLIED`，避免长期滞留 `PENDING`。
- `AnnouncementManager.mark_ready_if_updated(diff, current_names)`：`PENDING` → `READY` 的推进条件收紧为两个之一——① 公告提及的武将名命中 `diff.added|modified|removed` 的 changed 集合；② 公告新增武将（`change=="新增"`）的名字**已全部**出现在当前百科 `current_names` 中（即 `new_names <= current_names`）。兜底场景：基线快照若用本地已手动采集的数据初始化，`diff` 检测不到该"新增"，此时用百科全量名集兜底推进。`matched_heroes` 为空的 PENDING 公告（有武将章节但一个名字都没解析出）无可等变更、无可消费对象，直接置 APPLIED，否则永远停在待生效、横幅常驻。
- `AnnouncementManager.mark_applied()`：只推进 `READY` → `APPLIED`；`PENDING` 公告保留。采集子进程成功不代表数据已落地百科（滞后窗口期），此时推进为终态会**永久吞掉公告**，故仅在百科已确认（`READY`）时才推进终态。
- `build_update_candidates()` 对 `diff.added` 武将先**回查本地数据**（先按 ID、再按名称兜底）：若本地已收录且与官网内容一致（`hero_field_diff_summary` 为空），直接剔除，不报"新增"，避免本地已采集武将被误报为新增。

**公告 → 时间轴 → 语料版本戳（`data/mjs_adjustments.json`）：**

- `AnnouncementService._sync_timeline()`（`src/business/announcement/announcement_service.py`）在每次 `_do_check` 末尾调用，扫描全部 `hero_related` 公告而非仅本批新增——`append_announcement_events` 按 `ref` 或 `(date, hero)` 幂等去重，重复检查与此前写盘失败的公告都能在下次检查补齐；失败仅记录日志，不中断检查。
- `append_announcement_events` 落到 `data/mjs_adjustments.json`（由 `src/data/hero_timeline.py` 统一管理），与 `src/scripts/import_hero_adjustments.py` 一次性初始化的 A 类全量快照（`source="init"`，回填 `init_source_last_updated`）并存——快照基线之前的公告经 `build_timeline_events` 的 `cutoff_date` 过滤，避免重复收录；另有 `source="manual"` 的人工重建事件（登场公告已不可得，如 S1 赛季武将）。
- 时间轴事件字段：`date`/`hero`/`change_type`（新增/增强/削弱/调整/重做）/`skills`/`source`（`init` 或 `announcement`）/`ref`/`announcement_title`；`change_type` 词汇归一由 `normalize_change_type` 完成（"加强"→"增强"、"修改"→"调整"，未知类型兜底"调整"）。
- 时间轴是 RAG 语料版本戳的事实源：`build_*_corpus.py` 依此给武将/攻略语料块打 `as_of`/`is_current`，检索层默认只召当前版本块；同时供 `rag_audit` 检查 `heroes.json` 疑未同步武将。

### 3.6 卡牌百科抓取（`card_baike.py`）

官网手牌库 `/shoupaiku/` 页面将卡牌数据打包在 `spk.<hash>.js` 文件中。`card_baike.py` 从该页面引用的 JS 提取卡牌原始数据，提供与武将百科同构的 diff / 快照工具，供 `CardSyncService` 使用。

**数据提取流程**：

```
/shoupaiku/ 页面 HTML
  ① fetch(OFFICIAL_CARD_BAIKE_URL)  → HTML
  ② 正则提取 spk.<hash>.js 引用     → JS chunk URL
  ③ fetch(chunk_url)               → JS 文本
  ④ adapter.parse_heroes_chunk(js_text)  → Python list[dict]
```

**核心函数**：

| 函数 | 说明 |
|------|------|
| `fetch_official_cards()` | 从官网手牌库获取全部卡牌原始数据；复用 `adapter.parse_heroes_chunk` 解析 JS 数组，与武将百科同一套字符级状态机 |
| `normalize_text(text)` | NFKC 统一化 + 去标签解码，用于卡牌名称 / 类型等字段标准化 |
| `clean_card_detail(detail)` | card_detail 去 HTML 保留分段结构（`\n` 分段），供哈希与全文展示 |
| `card_content_hash(card)` | MD5 哈希（`name` / `card_type` / `card_desc` / `card_detail` 四件套），不含本地扩展字段（如 `card_amount`） |
| `build_card_snapshot(cards)` | 构建 `{id: {name, hash}}` 快照结构，与 `build_hero_snapshot` 同构 |
| `diff_cards(current, baseline)` | 三态对比：`{added, modified, removed}`，与 `diff_heroes` 同构 |

（`card_field_diff_summary` / `format_card_full_text` 两个展示辅助函数已迁至 `business/card_sync.py`，复用本模块的 `CARD_HASH_FIELDS` / `CARD_FIELD_LABELS` / `normalize_text` 口径。）

**与武将百科的差异**：卡牌哈希取四件套（`name` / `card_type` / `card_desc` / `card_detail`）而非官网字段全集，因为 `card_amount` 是本地维护的数量字段，不反映官网内容变化。`build_card_snapshot` 的 id 键同样为卡牌 ID 整数。

### 3.7 实战配队导入（`src/scripts/import_combos.py`，2026-08 新增）

`src/business/maintenance/combo_import_service.run_import()` 是 CLI 与 UI 导入对话框共用的业务层入口（按武将导入 `hero_ids` 仅 UI 页签使用，CLI 保持全量）：

1. 武将名 → 角色 ID 映射（heroes.json），未匹配项进报告，不静默丢弃
2. note 座次解析（`combo_seats.parse_seats`），解析失败/部分成功的条目照常导入（座次留空）并列入报告供人工复核
3. 解析结果与 `position` 字段交叉校验（以 note 为准），不一致清单进报告
4. **合并语义**：源导出记录 upsert；`manual=True` 手工记录保留（同 key 冲突时手工优先）；非手工记录若源中已不存在则移除并计数
5. 重复执行输出稳定（幂等）

报告字段：`total` / `imported` / `unmatched` / `duplicates` / `invalid` / `seat_stats` / `seat_review` / `position_mismatch` / `manual_kept` / `manual_collisions` / `removed_stale`

### 3.8 官方榜单导入服务按职责域拆分（2026-09-29 新增）

`src/business/recognition/official_data_import_service.py` 从原先的单文件实现拆分为三个职责域，commit 55e3587 落地：

| 模块 | 文件 | 职责 | 依赖边界 |
|------|------|------|----------|
| 纠错规则 | `name_resolution.py` | 武将名纠错与词表消解（`HeroNameResolver`）：精确匹配、前缀歧义、编辑距离纠错、混淆字对变体、批次唯一性补全、跨榜一致性消解、名称校验与复核候选生成 | 零 cv2/numpy/OCR 引擎依赖，仅依赖 `data/heroes.json` 与 `CharacterSimilarityService` |
| 引擎策略 | `official_ocr_engines.py` | 双 OCR 引擎生命周期（`OfficialOcrEngines`）：主引擎懒加载（`get_primary_ocr_engine()`，v6，与识别管线同源）、罕见字兜底引擎按需加载（复核引擎 v4，`chinese_cht` 繁体回退已退役）、兜底引擎失败标记（`rare_char_failed`）、跨任务移交（`ocr`/`rare_char_ocr` 原始值属性） | 仅依赖 `engine_loader.get_primary_ocr_engine` / `get_recheck_ocr_engine` |
| 数据联动 | `official_data_import_service.py` | OCR 识别编排（表格线切分、逐行识别、排名序列校验、复核原因生成、CSV 写入、待复核会话持久化、人工修正应用） | 持有 `HeroNameResolver` 与 `OfficialOcrEngines` 两个协作者；只认 `main`/`rare_char` 两个识别入口 |

**拆分收益：**
- 导入服务只认 `main`/`rare_char` 两个识别入口，不再关心引擎加载策略
- 纠错规则零 cv2/numpy/OCR 依赖，可独立单元测试
- 导入服务与复核对话框共用同一 `HeroNameResolver` 实例，词表只加载一次（`OfficialDataImportService` 构造不再隐式读 `heroes.json`）
- `ocr_worker` 经 `ocr`/`rare_char_ocr` 原始值属性在任务前后移交引擎，避免跨任务重复加载模型

### 3.9 知识库归类/专属牌名单同步（2026-09-29 新增）

爬虫与公告检查更新 `data/heroes.json` 后，知识库归类面板（`hero_classification_panel.py`）与专属牌面板（`special_cards_panel.py`）随刷新入口同步加载武将名单，commit 241e965 落地：

- **hero_classification_panel.py** — `reload_data()` → `refresh_roster()` → `load_hero_briefs(root, repo.hero_names)` → `repo.update_hero_names(names)` → `_refresh_heroes()`。同步 heroes.json 的名单/定位/技能，不触碰归类编辑数据；读取失败时保留现有名单（fallback 语义）。
- **special_cards_panel.py** — `reload_data()` → `_refresh_roster()` → `load_hero_briefs(root, _hero_names)` → 更新 `_hero_names` 集合。新增武将可关联专属牌。
- **hero_classification_repository.py** — `update_hero_names(names)` 仅更新武将名单环境（不触碰归类数据），heroes.json 更新后由面板刷新入口调用。

> **设计思路：** heroes.json 是官方榜单导入服务（词表消解）与知识库面板（归类/专属牌）的共同事实源。爬虫更新 heroes.json 后，各面板的 `reload_data` 入口统一调用 `load_hero_briefs` 刷新武将名单，确保新增武将可被归类或关联专属牌。

### 3.10 爬虫合规与本地字段保护（9180cf0 / 29ae6d6，2026-10-23）

本模块自 2026-10-11 基线起完成一次合规与完整性加固，涉及 `crawler.py` 与新增的 `hero_fields.py`。合规条款与访问频率控制的完整披露见 `TERMS.md`「自动化访问与访问频率」，抓取数据自 2026-10-03 起不入版本库（经 `src/scripts/pull_data.py` 从私有仓同步，`data/SOURCES.md` 登记来源）。

**如实爬虫标识（29ae6d6）**：`HEADERS["User-Agent"]` 由伪装浏览器 UA（`Mozilla/5.0 ... Chrome/131.0.0.0`）改为如实声明的本项目标识：

```python
HEADERS = {
    "User-Agent": "mjs-agent/1.0 (+https://github.com/CXH0920/mjs_agent_project)"
}
```

站点 robots.txt 为「`User-agent: *` / `Allow: /`」全站放行，如实标识既满足许可前提，也让运营方能在访问日志里定位到本项目；同一 UA 字符串也被传入 `RobotFileParser.can_fetch()` 做规则匹配。

**robots.txt 规则执行（9180cf0）**：在既有存档（合规证据）之外新增规则解析与执行链路，按 URL 源（`scheme://host[:port]`）进程内缓存规则：

| 函数 | 职责 |
|------|------|
| `_robots_origin(url)` | 提取 URL 源；非 http(s) 或非默认端口才带端口；非 http(s) 返回 `None` |
| `_parse_robots_rules(content)` | `urllib.robotparser.RobotFileParser.parse()` 解析规则文本 |
| `_load_archived_rules()` | 主站规则直接读本地存档（`fetch` 入口已先刷新存档，不重复请求网络） |
| `_fetch_host_rules(origin)` | 次级主机（公告 API / 图片域）独立请求该站 robots.txt 并缓存；自带请求而不复用 `fetch()`（复用会递归），获取失败（含 404）按 RFC 9309 不可得语义降级为允许且进程内不重试 |
| `_rules_for_url(url)` | 按源取规则；未命中缓存时按主站/次级主机分流 |
| `_ensure_robots_allowed(url)` | 规则不可得（`None`）放行；明确 `Disallow` 抛 `RobotsDisallowedError` |

接入点：`fetch()` 在 `_ensure_robots_txt_cached()` 之后、发起 `urlopen` 之前调用 `_ensure_robots_allowed(url)`；`_open_image_response()` 入口同样先校验。`cache_robots_txt()` 新存档落地后会失效主站的规则缓存，保证长进程下一次校验读到新规则。

> **降级语义：** robots 存档与规则获取失败只降级为"放行 + 告警"，不阻断采集——robots 是合规护栏而非功能依赖，网络不可达时不应让全量采集失败；只有站点**明确** `Disallow` 才硬拒绝。

**本地扩展字段保护（29ae6d6）**：官网只提供基础资料，`title` / `difficulty` / `mode_viability` 是用户在界面上手工维护的本地数据。此前 `transform()` 会输出固定占位值（`title=""`、`difficulty=2`、`mode_viability={}`），全量重爬会把用户手工填写的内容覆盖回默认值。本次改为：

- `transform()` 不再输出这三个字段（官网没有的字段不由爬虫发明默认值）；
- 新增纯函数 `carry_over_local_fields(new_heroes, existing)` 按 id 从旧 `heroes.json` 回填这三个字段，字段在旧数据中不存在时保留模型默认值；
- 调用点三处：`full.crawl()`（守卫通过后、快照前）、`incremental.run()` 的替换分支、`incremental.run()` 的追加分支；
- 常量 `LOCAL_EXTENSION_FIELDS = ("title", "difficulty", "mode_viability")` 与 `announcement.py` 的 `hero_content_hash()` 排除口径必须一致——哈希只算官网字段，本地扩展字段不计入变更判定，否则本地手工编辑会被误报为官网变更。

**官网异常标题与多层实体清洗（a78e801 / 74ad9b9）**：`clean_html()` 从 `crawler.py` 迁入 `hero_fields.py` 并改写为「多轮实体解码 + 像标签识别」：

```python
# 「像标签」序列：< 后必须是字母、/字母、!-- 或 !；`<5`、`->` 不匹配故保留为正文。
_TAG_LIKE_RE = re.compile(r"<(?:/?[a-zA-Z][^>]*|!--.*?--|![^>]*)>", re.DOTALL)


def _unescape_and_strip_tags(text: str, rounds: int = 3) -> str:
    """解码实体并剥离随之显形的标签，交替多轮以覆盖 `&amp;lt;` 多层编码。"""
    for _ in range(rounds):
        previous = text
        text = _TAG_LIKE_RE.sub("", html_module.unescape(text))
        if text == previous:
            break
    return text
```

旧实现 `re.sub(r"<[^>]+>", "", text)` + `unescape()` 两步单向，`&lt;` 解码成字面 `<` 后再无机会剥离（`&amp;lt;img ...&amp;gt;` 双层编码同理）。新实现交替"解码 → 剥像标签"最多 3 轮直至收敛，且第二轮只认「像标签」的序列，因此 `手牌上限&lt;5`、`伤害->暴击` 这类正文比较符不会被当标签吞掉（实测 192 名武将有 11 条描述含此类符号）。`split_skill_desc()` 的标题正则将 `<strong>` 改为可选（`(?:<strong>\s*)?(...)(?:\s*</strong>)?`），兼容官网漏包加粗的裸 `<p>标题</p>` 段落标题。

---

### 3.11 官网榜单接口采集（`hero_ranking.py`，8d8bd62 新增）

官网「武将胜率」专题页（`mjs.ztgame.com/act/wjsl/`）的数据源是 actapi.ztgame.com 的公开 JSON API（`/v1/mjs/GeneralMode`，无鉴权），`hero_ranking.py` 用它替代「截图 + OCR」拿到结构化榜单，是官方数据导入对话框「官网接口导入」页签的后端。

**三段串行链路**（每段都经 `crawler.fetch`，复用如实 UA、robots.txt 校验与 3 次重试）：

```
fetch_latest_hero_rankings()
  -> parse_mode_ids(_api_get("modes"))            # 板块列表 → {名称: mode_id}
  -> [每个目标板块] parse_default_period(_api_get("periods", mode_id=…))   # → (default_period_id, 起止日期)
  ->            parse_boards(_api_get("rankings", mode_id=…, period_id=…), mode_name)
  -> 返回 [{"mode_name", "period_id", "period_range", "boards": {榜单标题: 条目}}]
```

**设计要点：**

- **板块按名称匹配而非写死 mode_id**：`BOARD_TITLES_BY_MODE` 以中文名（楚汉争霸 / 巅峰楚汉 / 武将放逐）为锚，板块列表增删不影响匹配；`period_id` 全局递增，传参永远用 `period_id`；期数取 `default_period_id`——官网默认展示的最新一期，本期数不在期数列表内即报错
- **字段不齐是常态**：dynasty/image_url 仅各榜前三名有，本模块只取榜单导入需要的 `rank` / `general_name` / `rate`，其余结构异常一律按「与预期不符」报错
- **整批中止纪律**：errCode≠0、缺目标板块、缺榜、空榜、排名非法（<1）或重复、武将名为空、胜率榜缺 rate 或超出 0~1——任一发生即抛 `HeroRankingFetchError` 中止，不产出半批数据；错误文案统一带「未写入任何数据」承诺（此时确实没写任何文件，承诺由调用链的先校验后落盘顺序兑现）
- **榜单标题即面板配对依据**：胜率榜/出场榜/放逐榜标题与 `official_board_parser.LAYOUTS` 的输出文件按下标配对（面板 0 为胜率/放逐榜、面板 1 为出场榜），见 `src/business/official_api_import_service.py` 的 `build_outputs`

**公共函数：**

| 函数 | 说明 |
|------|------|
| `fetch_latest_hero_rankings()` | 端到端拉取各目标板块官网默认期榜单，返回 `[{mode_name, period_id, period_range, boards}]`；条目 `{"rank", "name", "rate"}`，rate 保持接口原值（0~1 小数）仅胜率榜有 |
| `parse_mode_ids(data)` | modes 响应 → `{名称: mode_id}`，缺任一目标板块即报错 |
| `parse_default_period(data)` | periods 响应 → `(default_period_id, "起 ~ 止")`，默认期不在列表内即报错 |
| `parse_boards(data, mode_name)` | rankings 响应 → `{榜单标题: 条目列表}`，条目按排名升序；逐条门禁校验 |
| `_api_get(endpoint, **params)` | GET 单端点并返回信封 `data`；请求失败、非 JSON、errCode≠0 一律抛 `HeroRankingFetchError` |
| `_field(entry, key, types, where)` | 取条目字段并校验类型；bool 是 int 子类需单独排除 |

## 四、字段清洗与默认值代码节选

```python
# src/scraper/official_source/crawler.py :: transform()
def transform(raw: dict) -> dict | None:
    hero_id = raw.get("id")
    if hero_id is None:
        logger.warning("跳过: 缺少 id 字段 — %s", raw.get("name", "?"))
        return None

    name = clean_html(raw.get("name", ""))
    if not name:
        logger.warning("跳过 id=%s: 名称字段为空", hero_id)
        return None

    # 性别映射
    gender_raw = raw.get("gender")
    gender = GENDER_MAP.get(gender_raw, "男")

    # 体力/手牌上限
    try:
        max_hp = int(raw.get("p_blood_max", 4))
    except (ValueError, TypeError):
        max_hp = 4

    try:
        max_hand = int(raw.get("p_card_max", 4))
    except (ValueError, TypeError):
        max_hand = 4

    # ...技能清洗略（遍历 raw["skill"]，clean_html + split_skill_desc）...

    hero = {
        "id": hero_id,
        "name": name,
        "faction": clean_html(raw.get("dynasty", "")),
        "position": clean_html(raw.get("p_positioning", "")),
        "max_hp": max_hp,
        "max_hand": max_hand,
        "gender": gender,
        "skills": skills,
        "icon_url": str(raw.get("icon_url", "")),
        "last_updated": date.today().isoformat(),
    }
    return hero
```

> **设计思路：** `id` 和 `name` 缺失时拒绝整条数据（因为后续所有关联操作都依赖于它们）。`max_hp` / `max_hand` 转型失败使用默认值 4（绝大多数武将的体力和手牌就是 4），容忍偶发的格式不一致。`title` / `difficulty` / `mode_viability` 三个本地扩展字段**不再输出固定占位值**——它们只在 `carry_over_local_fields()` 回填出现，避免全量重爬把用户手工维护的数据覆盖回默认值（详见 3.10 节）。

---

## 五、接口说明

本模块主要供内部业务层（抓取服务、公告服务、UI 主窗口）调用，也通过 `-m` 提供 CLI 入口：

| CLI 命令 | 功能 | 主要参数 |
|----------|------|----------|
| `python -m src.scraper.official` | 全量采集 | `--dry-run` 预览，`--output/-o` 指定路径，`--skip-images` 跳过头像，`--verbose/-v` 详细日志 |
| `python -m src.scraper.incremental` | 增量/指定采集 | `--incremental` / `--hero/-n` / `--hero-id` / `--output/-o` / `--dry-run` / `--skip-images` / `--verbose/-v` |

公共函数：

| 函数 | 文件 | 说明 |
|------|------|------|
| `fetch(url, binary=False)` | `crawler.py` | HTTP 请求，最多 3 次重试、`RETRY_DELAY=2s`；400/401/403/404 立即抛出；每次调用前先刷新 robots 存档并按规则校验，被 `Disallow` 抛 `RobotsDisallowedError` |
| `RobotsDisallowedError` | `crawler.py` | `RuntimeError` 子类：目标 URL 被站点 robots.txt 规则禁止抓取（`_ensure_robots_allowed` 抛出，规则不可得时不抛） |
| `save_json_atomic(path, data)` | `crawler.py` | 委托 `src.data.json_repository.atomic_write_json`（mkstemp 唯一临时名 + fsync + 原子替换） |
| `clean_html(html_text)` | `hero_fields.py`（经 `crawler.py` 重导出） | 去 HTML 标签、多轮实体解码（`&amp;lt;` 覆盖）、归一化空白；只剥「像标签」序列，保留 `<5` / `->` 等正文比较符 |
| `carry_over_local_fields(new_heroes, existing)` | `hero_fields.py`（经 `crawler.py` 重导出） | 按 id 把旧数据里的 `LOCAL_EXTENSION_FIELDS` 回填到本次采集结果，返回同一列表（原地修改）；`existing` 为 None/空时原样返回 |
| `LOCAL_EXTENSION_FIELDS` | `hero_fields.py` | 常量 `("title", "difficulty", "mode_viability")`：官网不提供、用户手工维护、采集不得覆盖的字段；与 `hero_content_hash` 排除口径一致 |
| `split_skill_desc(raw_desc)` | `crawler.py` | 按 `</p>` 切行、行内 `<p>`/`<br>` 切片后以纯文本等值匹配词表认标题（判定不依赖标签形式），描述按 技能描述→技能详情→技能详解 认领，结算取未被认领的命中，同名标题后者有正文才覆盖（见 §3.2） |
| `transform(raw)` | `crawler.py` | 字段清洗与映射，返回 dict 或 None；不再输出本地扩展字段 |
| `validate_heroes(heroes)` | `crawler.py` | Pydantic `Hero` 模型校验 |
| `fetch_all_raw()` | `crawler.py` | 端到端：HTML → chunk → JS 文本 → 原始 list |
| `download_hero_images(raw_list, image_dir=None, skip_existing=True)` | `crawler.py` | 头像下载，返回成功张数 |
| `refuse_write_reason(validated, out_path, raw_ids=None)` | `full.py` | 全量写入前五道规模守卫纯函数，返回拒绝原因或 None（详见 3.2.1 节） |
| `find_chunk_url(html)` | `adapter.py` | 从 HTML 定位 JS chunk URL，失败带现场诊断 |
| `extract_js_array(js_text)` | `adapter.py` | 字符级状态机提取 `const e=[...]` 数组，忽略字符串内方括号 |
| `js_to_json(text)` | `adapter.py` | JS → JSON 字符级状态机（补引号键 / undefined→null / 去尾逗号） |
| `parse_heroes_chunk(js_text)` | `adapter.py` | 组合 `extract_js_array` + `js_to_json` |
| `fetch_latest_announcements()` | `announcement.py` | 公告 API，失败回退 HTML 解析 |
| `classify_hero_related(title, content_html, hero_names)` | `announcement.py` | 章节标题判定武将相关，返回 `(bool, list[dict])` |
| `extract_hero_changes(title, content_html)` | `announcement.py` | 从公告正文提取武将变更事件（新增/调整章节分扫，供 `build_timeline_events` 组装） |
| `build_timeline_events(announcements, cutoff_date=None)` | `announcement.py` | hero_related 公告 → 时间轴事件；`cutoff_date` 缺省取时间轴 `init_source_last_updated` |
| `hero_content_hash(hero)` | `announcement.py` | 官网字段内容哈希 |
| `build_hero_snapshot(heroes)` | `announcement.py` | `{id: {name, hash}}` 快照 |
| `diff_heroes(current, baseline)` | `announcement.py` | `{added, modified, removed}` 清单 |
| `fetch_baike_heroes()` | `announcement.py` | 获取并清洗百科武将，失败返回 None |
| `hero_field_diff_summary(local, official)` | `announcement.py` | 字段级差异中文摘要 |
| `format_hero_full_text(hero)` | `announcement.py` | 只读全文（用于确认对话框对比） |
| `build_update_candidates(announcements, local_heroes, official_heroes, diff)` | `announcement.py` | 组装"更新武将数据"确认候选；跳过 `applied_heroes` 已消费武将，公告来源候选补官网 id（e435cb0） |
| `fetch_latest_hero_rankings()` | `hero_ranking.py` | 拉取各目标板块官网默认期（最新一期）榜单，返回 `[{mode_name, period_id, period_range, boards}]`；任一结构门禁不过即整批中止（见 §3.11） |
| `parse_mode_ids(data)` / `parse_default_period(data)` / `parse_boards(data, mode_name)` | `hero_ranking.py` | 三段响应各自的结构解析与校验纯函数 |
| `fetch_official_cards()` | `card_baike.py` | 从官网手牌库获取全部卡牌原始数据（复用 `adapter.parse_heroes_chunk`） |
| `normalize_text(text)` | `card_baike.py` | NFKC 统一化 + 去标签解码 |
| `clean_card_detail(detail)` | `card_baike.py` | card_detail 去 HTML 保留分段结构 |
| `card_content_hash(card)` | `card_baike.py` | MD5 哈希（name/card_type/card_desc/card_detail 四件套） |
| `build_card_snapshot(cards)` | `card_baike.py` | `{id: {name, hash}}` 卡牌快照 |
| `diff_cards(current, baseline)` | `card_baike.py` | `{added, modified, removed}` 三态对比 |

---

## 六、模块间关系

| 方向 | 模块 | 说明 |
|------|------|------|
| 依赖 | `src.data.models.Hero` | Pydantic 模型，用于 `validate_heroes` 校验 |
| 依赖 | `src.data.json_repository` | `atomic_write_json`（`save_json_atomic` 委托）、`snapshot_to_backups`（写前快照） |
| 依赖 | `src.config.env` | 读取 `PROJECT_ROOT` / `BUNDLE_ROOT`、`IMAGES_OUTPUT_DIR` 与日志配置 |
| 依赖 | `src.config.logging_config` | 设置日志级别与输出 |
| 依赖 | `src.scraper.official_source.hero_fields` | 字段清洗纯函数（`clean_html`）与本地扩展字段保护（`carry_over_local_fields` / `LOCAL_EXTENSION_FIELDS`），经 `crawler.py` 重导出 |
| 依赖 | `src.data.announcement_manager` | 公告持久化与 `AnnouncementStatus` 状态机 |
| 依赖 | `src.data.hero_timeline` | 时间轴事件追加（`append_announcement_events`）、变更类型归一（`normalize_change_type`）与时间轴读取（`load_timeline`，用于 `build_timeline_events` 的 `cutoff_date` 缺省值） |
| 被调用方 | `src.business.fetching.hero_fetch_service` | 通过 QProcess 启动爬虫 CLI |
| 被调用方 | `src.business.announcement.announcement_service` | 公告检查 / 更新候选准备；`_sync_timeline()` 在每次检查末尾落地 `data/mjs_adjustments.json` |
| 被调用方 | `src.ui.app.main_window` | 菜单"数据 → 武将获取"触发爬虫 |
| 被调用方 | `src.business.card_sync` | CardSyncService 调用 `fetch_official_cards` / `build_card_snapshot` / `diff_cards` 与 `CARD_HASH_FIELDS` / `CARD_FIELD_LABELS` / `normalize_text` 口径进行卡牌百科变更捕获（diff 摘要与全文格式化已迁 card_sync 本模块） |
| 被调用方 | `src.business.official_api_import_service` | `OfficialApiImportService` 调用 `fetch_latest_hero_rankings` 与 `BOARD_TITLES_BY_MODE`（官网接口导入链路，见 §3.11） |

---

## 七、代码规模（2026-12-07）

- `src/scraper/official_source/` 共 9 文件 2601 行（`announcement.py` 772 / `crawler.py` 532 / `incremental.py` 347 / `hero_fields.py` 257 / `full.py` 220 / `adapter.py` 201 / `hero_ranking.py` 162 / `card_baike.py` 109 / `__init__.py` 1）
- `tests/test_crawler.py` 共 79 个 `test_*` 函数（覆盖状态机解析、写入守卫、robots 规则执行、本地字段保护、HTML 清洗、增量健壮性、技能拆分同名标题语义）；`tests/test_announcement.py` 共 101 个（覆盖章节分类（含括号说明裸名、2-10 字活动武将过滤）、候选构建、武将粒度消费、降级过滤等）；`tests/test_hero_ranking.py` 共 9 个（17 例，覆盖三段解析结构门禁与整批中止）
- 测试模块数：196 文件（`tests/` 含 `test_*` 函数的 py 文件）
- 测试用例数：2469 个 `test_*` 函数

---

## 八、本轮文档校准（2026-10-06）

自基线 `885ea96`（2026-10-02 校准）以来的变更：

- **全量采集写入前守卫**（1fbfce4）：`refuse_write_reason()` 四道规模守卫（校验 0 条 / 技能总数 0 / 空技能描述占比 >20% / 条数跌幅 >30%，旧文件损坏时第 4 道放行），触发即 `sys.exit(1)`；通过后先 `snapshot_to_backups` 再落盘（详见 3.2.1 节）
- **增量采集守卫**（b181e13 / 8a46a43）：空结果退出码改失败（0 条 → `sys.exit(1)`，"真无更新"仍为 0）；损坏/顶层非数组的本地 heroes.json 先 `_backup_corrupt_file` 留存再返回 `None`，各写入分支收到 `None` 硬停——堵死"损坏 → 空集 → 整个 heroes.json 被覆盖成 1~2 个武将"静默销毁链
- **原子写收敛**（9737d52）：`crawler.save_json_atomic` 实现委托 `json_repository.atomic_write_json`，删除自建固定名 `.tmp` 实现（详见 `module_data.md` 3.11 节）
- 测试规模台账：129 文件 / 1481 个 `test_*` 函数（原 112 / 1350）

---

## 九、本轮文档校准（2026-10-11）

自基线 `0ffed36`（2026-10-06 校准）以来的变更：

- **抓取输出默认路径归运行时可写根**（6b21d75）：`official_source/full.py DEFAULT_OUTPUT = PROJECT_ROOT/"data"/"heroes.json"`、`incremental.py DEFAULT_DATA_DIR = PROJECT_ROOT/"data"`（原均为 BUNDLE_ROOT）——修复打包 frozen 下 BUNDLE_ROOT（`<exe>/_internal`）只读、PROJECT_ROOT（exe 同级）可写，原"写入可写根、读取钉死只读根"致抓取结果 UI 不可见；开发态两根相等无差异（详见 3.3 节末）。同批治理 `ai/batch.py DEFAULT_DATA_DIR` 与 `rule_summary._CORE_RULES_FILE`（AI 侧，见 module_ai_batch.md）；常量落点由 `tests/test_ranking_csv_runtime_root.py` 双根分裂模拟锁死
- 测试规模台账：145 文件 / 1626 个 `test_*` 函数（原 129 / 1481）

---

## 十、本轮文档校准（2026-10-23）

自基线 `2081b5b`（2026-10-11 校准）以来的变更（HEAD `a63bc3c`）：

- **如实爬虫标识**（29ae6d6）：`HEADERS["User-Agent"]` 由伪装浏览器 UA 改为 `mjs-agent/1.0 (+https://github.com/CXH0920/mjs_agent_project)`——满足 robots.txt 许可前提、让运营方可在日志中定位本项目；同一 UA 传入 `can_fetch()` 做规则匹配（详见 3.10 节）
- **robots.txt 规则执行**（9180cf0）：在既有存档（合规证据）之外新增规则解析与执行链路——`_robots_origin` / `_parse_robots_rules` / `_load_archived_rules` / `_fetch_host_rules` / `_rules_for_url` / `_ensure_robots_allowed` 按源进程内缓存规则；`fetch()` 与 `_open_image_response()` 请求前校验，被 `Disallow` 抛 `RobotsDisallowedError`；规则/存档不可得时降级放行；次级主机（公告 API、图片域）独立请求该站 robots.txt；`cache_robots_txt()` 落地新存档后失效主站规则缓存
- **本地扩展字段保护**（29ae6d6）：`transform()` 不再输出 `title` / `difficulty` / `mode_viability` 占位值；新增 `hero_fields.carry_over_local_fields()` 按 id 从旧数据回填（`full.crawl()` 守卫通过后、`incremental.run()` 替换/追加分支三处接入）；`LOCAL_EXTENSION_FIELDS` 与 `hero_content_hash` 排除口径对齐，本地手工编辑不被误报为官网变更
- **技能描述解析兼容官网异常标题格式 + 写入守卫拦截解析丢失覆盖**（a78e801）：`split_skill_desc()` 标题正则 `<strong>` 改可选（兼容裸 `<p>标题</p>`），描述认领顺序改为 技能描述→技能详情→技能详解 且结算跳过已认领标题；`refuse_write_reason()` 新增第 4 道守卫（`raw_ids` 参数）——本地已有且官网也存在但校验未通过的武将拒绝整库覆盖
- **官网清洗 / 缺 id 健壮性**（74ad9b9）：`clean_html()` 迁入 `hero_fields.py` 并改写为「多轮实体解码 + 像标签识别」（`_TAG_LIKE_RE` + `_unescape_and_strip_tags`，覆盖 `&amp;lt;` 双层编码，同时保留 `<5` / `->` 等正文比较符）；`_load_heroes_file()` 逐条校验 id（新增 `_hero_id_is_valid()`），缺 id 条目的本地文件按损坏语义备份并返回 `None`，避免替换/追加模式在全量抓取后抛 `KeyError`
- **空目标伪成功丢数据修复**（1d8334a）：`incremental.main()` 筛选后 `target_raw` 为空时由 `return`（退出码 0）改为 `[错误] 无目标武将...` + `sys.exit(1)`——防 QProcess 读作成功、公告 `mark_applied` 静默吞掉待更新武将
- **抓取素材清理**（29ae6d6）：`images/*.png` 抓取产物移出版本库（抓取数据自 2026-10-03 起经 `src/scripts/pull_data.py` 从私有仓同步，`data/SOURCES.md` 登记来源）；合规条款与访问频率控制披露同步更新至 `TERMS.md`
- 测试规模台账：191 文件 / 2306 个 `test_*` 函数（原 153 / 1936）；`tests/test_crawler.py` 10 → 53 例

---

## 十一、本轮文档校准（2026-10-25）

自基线 `a63bc3c`（2026-10-23 校准）以来的变更（仅 79fc4a0 涉及本模块，+11 行）：

- **robots 与头像下载超时解耦**（79fc4a0）：`crawler.py` 新增 `ROBOTS_FETCH_TIMEOUT = 5` 与 `IMAGE_DOWNLOAD_TIMEOUT = 15` 两个独立超时——robots.txt 是百字节小文件，复用主数据 `TIMEOUT = 30` 过于保守，站点异常时每个采集子进程都要等满额才降级放行，短超时快速失败即降级（`_fetch_host_rules()` / `cache_robots_txt()` 两处接入）；头像 PNG 仅数百 KB，短于主数据的超时使 CDN 握手挂起时单张等待上限减半（`_open_image_response()` 接入）。主数据 `TIMEOUT = 30` 不变
- 本轮其余爬虫域文件无代码变更；`base_fetch_service` 的完成钩子重入进程保护（4bd9586）虽影响爬虫父进程侧，实现位于 `src/business/fetching/`，记录于 [`./module_business.md`](./module_business.md)

## 本轮文档校准（2026-11-06）

自基线 `ed8b4ac`（2026-10-25）以来共 13 个提交（至 `65dff21`），`src/scraper/official_source/` 域本轮无函数级签名变更：如实爬虫 UA `mjs-agent/1.0`、robots.txt 24 小时缓存与逐 URL `Disallow` 执行、`hero_fields.py` 官网字段清洗守卫、写入前守卫（全量五道规模守卫 + 增量损坏硬停）、抓取输出默认路径归运行时可写根等链路口径延续。基线标记对齐 `65dff21`。

## 本轮文档校准（2026-11-14）

自基线 `65dff21`（2026-11-06）以来共 11 个提交（至 `d1ff679`），官网采集域（`src/scraper/` 顶层与 `official_source/`）无代码变更——爬虫链路、robots 校验、`hero_fields` 清洗守卫、卡牌百科抓取口径延续。`src/scraper/ai/` 子域三笔变更（`766dc0f` / `25bbd08` / `d1392e6`）记录于 [`./module_ai_batch.md`](./module_ai_batch.md)。

## 本轮文档校准（2026-11-18）

自基线 `d1ff679`（2026-11-14）以来共 4 个提交（至 `a5fde97`），官网采集域（`src/scraper/official_source/` 与根 CLI）无代码变更——爬虫链路、robots 校验与写入前守卫口径延续。

## 本轮文档校准（2026-11-20）

自基线 `a5fde97`（2026-11-18）以来共 9 个提交（11-19 至 11-20，至 `1acaa76`），本模块受影响项：

- **技能描述拆段重写为逐行混合式**（`4367444`）：`split_skill_desc()` 判定不再依赖标签结构——按 `</p>` 切行、行内 `<br>`（含大写 `<BR>`）切片、标题纯文本等值匹配词表，`<b>` 包裹/漏包加粗/标题与正文同段换行均免疫；空正文标题段不参与认领、prelude 兜底、`transform()` 空描述告警（见 §3.2）。存量输出逐字节一致（`hero_content_hash` 不变，避免公告「武将资料更新」误报与忽略名单失配）；实网对照 201 武将 499 技能仅 3 条差异且全部为修复
- **公告更新候选武将粒度过滤**（`e435cb0`）：`build_update_candidates()` 跳过 ready 公告 `applied_heroes` 已消费武将；公告来源的本地未收录候选在官网可用时补官网 `hero_id` 作指定采集目标（见 §3.5）
- `announcement.py` 行数预算 742 → 750（棘轮登记）；代码规模 8 文件 2406 行
- `src/scraper/ai/` 子域本轮无代码变更（生成前语料知情提示为 UI 层变更，见 [`./module_ui.md`](./module_ui.md) §3.6）

## 本轮文档校准（2026-11-21）

自基线 `1acaa76`（2026-11-20）以来共 4 个提交（至 `e7e59b0`），爬虫域（`src/scraper/official_source/`）无代码变更——解析、清洗守卫、写入守卫与合规口径延续；测试规模口径刷新为 2397 个 `test_*` 函数。

## 本轮文档校准（2026-12-01）

自基线 `e7e59b0`（2026-11-21）以来共 8 个代码提交（11-22 至 12-01，至 `99d0d78`），本模块受影响项：

- **技能描述拆分恢复「同名标题后者有正文才覆盖」语义**（`5747bae`，见 §3.2）：段边界切片改 `_BLOCK_SPLIT_RE`（`<p>` 开标签 + `<br>`，大小写不敏感、`<p>` 可带属性）——标题的 `<p>` 前夹游离文字（上一段漏写 `</p>`、闭合标签大写致切行失效）时标题词会粘进正文片而认不出标题，不按 `<p>` 切开则描述丢失；正文片攒进 `current_parts`、攒到内容才写 `sections`，同名标题再次出现时后者有正文才覆盖先前的、无正文不清空（恢复历史语义，修复 4367444 重写时误改为「后者总是覆盖」的回归）
- **指定采集只替换校验通过的武将**（`78d98e2`，见 §3.3）：`run()` 替换模式改 `replace_ids & validated_ids` 先删旧再写入，解析/校验失败的武将保留本地旧记录（它们只是没更新，不是下架）；保存后输出 `[写入武将]` 回报行供父进程 `HeroFetchService` 按实际落盘武将消费公告（父进程侧见 [`./module_business.md`](./module_business.md)，消费侧见 [`./module_ui.md`](./module_ui.md)）
- **新增武将行带括号说明解析为裸名**（`99d0d78`，见 §3.5）：`NEW_HERO_LINE_RE` 增加可选括号说明组（「刘裕（战令武将）」「周处（10月15日05:00更新）」等），捕获组 1 为裸名，`classify_hero_related` 与登场事件提取共用同一条正则；第九赛季公告起战令/大将军武将不再漏采
- 公告空匹配收口（`99d0d78`）为 `src/data/announcement_manager.py` 变更，记录于 [`./module_data.md`](./module_data.md)
- `announcement.py` 行数预算随括号说明组微调；`src/scraper/ai/` 子域本轮无代码变更

## 本轮文档校准（2026-12-07）

自基线 `99d0d78`（2026-12-01）以来共 4 个代码提交（12-02 至 12-03，至 `a5eca65`），本模块受影响项：

- **新增官网榜单接口采集 `hero_ranking.py`**（`8d8bd62`，见 §3.11）：官网武将胜率专题页（actapi 公开 JSON API）采集——modes → periods → rankings 三段串行（每段经 `crawler.fetch` 复用如实 UA、robots 校验与重试），板块按名称匹配楚汉争霸/巅峰楚汉/武将放逐而不写死 mode_id，期数取官网默认展示的最新一期；errCode≠0、缺板块、缺榜、空榜、排名非法或重复、武将名为空、胜率榜缺 rate 或超出 0~1 任一发生即整批中止（`HeroRankingFetchError`）。消费方为新增的 `src/business/official_api_import_service.py`（记录于 [`./module_business.md`](./module_business.md)）
- **公告调整章节按 2-10 字常规武将名过滤活动武将**（`ac7ef30`，见 §3.5）：`STANDARD_HERO_NAME_RE` 统一常规武将名形态（2-10 字中文/间隔号，`NEW_HERO_LINE_RE` 同源派生并自 2-8 放宽至 2-10）——`classify_hero_related` 不再把「《三国》刘备」「《三国》曹操」等活动/联动模式武将计入 `matched_heroes`（此类武将不在官网百科中，本地永远无法同步）；`_extract_adjust_events` 保持 `CHANGE_RE` 宽泛识别块头边界、先收尾上一武将，非标准名块头显式置空 `current` 整块跳过，避免活动武将的技能名与修改前后描述串位挂到前一名常规武将名下（真实公告 269 串位已内存模拟实证）；全活动武将公告 matched 为空时沿用 `mark_ready_if_updated` 收口为已处理，横幅不再常驻
- **羁绊调整子块截断**（`4a614a1`，见 §3.5）：`BOND_ADJUST_RE` 匹配官方「（羁绊调整）」等带羁绊前缀的括号标注（兼容全/半角括号），命中时先收尾上一技能再显式置空 `current` 跳过整块——此前羁绊修改前后描述直接覆写前一名武将技能原文（269 公告祝融夫人「赤黎飞刃」、285 公告司马懿被「卧龙冢虎（羁绊调整）」覆盖）
- **单字技能名兼容**（`4a614a1`，见 §3.5）：调整章节独立技能名正则 `SKILL_NAME_LINE_RE` 改为首字须为汉字的 1-10 字中文/间隔号（排除孤立间隔号误匹配），兼容全库唯一单字技能名（司马懿「忍」），不再退化为 `skill=""` 条目
- `announcement.py` 行数预算 750 → 764（ac7ef30）→ 772（4a614a1）（棘轮登记）；`src/scraper/ai/` 子域本轮无代码变更

## 本轮文档校准（2026-12-23）

自基线 `a5eca65`（2026-12-07）以来至 `7bcaa6e`（2026-12-23），官网采集域（`src/scraper/official_source/`）**无代码变更**——榜单/公告/百科抓取、清洗守卫与 robots 合规口径全部延续。`src/scraper/ai/` 子域在 `a2c3a29`（2026-12-11 RAG 生成链路加固）与 `fc632f7`（2026-12-18 `reset_retriever`）有变化，属 AI 批量生成模块职责，记录于 [`./module_ai_batch.md`](./module_ai_batch.md)。
