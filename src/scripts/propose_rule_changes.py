# -*- coding: utf-8 -*-
"""元规则变更分诊与提案起草器（propose_rule_changes.py）
========================================
输入：当前 data/heroes.json 与分诊基线（data/backups/triage_baseline/heroes.json；
      分诊基线尚未建立时回落到最新写前快照）之间的全量武将变更，每条变更携带
      新旧技能全文与同武将其他技能全文作为证据（rule_doc_triage_service）
处理：逐条调用 LLM（复用 refinement_service.build_generator，当前启用的 API 档案）
     判定是否触及母本语义；有语义影响的变更起草修订草案，经前置校验后落盘
输出：docs/archive/proposals/CP-YYYY-MM-DD-NN.json + 同名单 md
      （技能原文只进不入库的 json；入库的 md 只放变更摘要）

LLM 只产提案、不直接改定稿；人工在提案工作台逐条确认后，
由 src/scripts/apply_rule_proposal.py 合入。

退出码：0 成功（含"无新变更"）；1 前置条件不满足（无基线/数据不可读）；
3 大模型通道不可用——未配置档案，或开头的判定全部失败。退出码 3 时不写提案、
不推进分诊基线：全是占位条目的提案单只会占用编号，并把未判定的变更记成"已分诊"。

用法：
    python -m src.scripts.propose_rule_changes                     # 与分诊基线对比并起草
    python -m src.scripts.propose_rule_changes --no-llm            # 不调用 LLM，条目标为"判定失败"待人工判定
    python -m src.scripts.propose_rule_changes --old-dir A --new-dir B --out-dir C
        # 回放历史周（A/B 目录下放 heroes.json）；指定目录时不推进分诊基线
"""
import argparse
import io
import json
import os
import re
import sys
import time

from src.business.rag import rule_doc_service as rds
from src.business.rag import rule_doc_triage_service as triage
from src.business.rag.rule_doc_triage_service import KIND_LABELS
from src.config.env import PROJECT_ROOT as ROOT
from src.scripts.rag_script_io import get_script_logger, install_crash_logger, setup_stdout

logger = get_script_logger("propose_rule_changes")

DEFAULT_DOC = os.path.join(ROOT, 'docs', '元规则整理-完整版.md')
DEFAULT_PROPOSAL_DIR = os.path.join(ROOT, 'docs', 'archive', 'proposals')
EXIT_LLM_UNAVAILABLE = 3
# 供应商按分钟配额限流（HTTP 429）的处置。AIBatchGenerator 内部只退避 5/10 秒，等不到配额
# 窗口翻页——回放实测免费档案连续 2~3 次调用后即持续 429。生成器重试耗尽（无响应）后
# 先冷却再由本脚本重试一次；一旦触发过限流，其余调用放慢间隔，避免每条都先撞一轮。
RATE_LIMIT_COOLDOWN_SECONDS = 60.0
THROTTLED_CALL_INTERVAL_SECONDS = 30.0

VERDICT_LABELS = {
    'none': '无需动母本', 'mechanism': '新机制', 'ruling': '新裁定',
    'term': '新术语', 'overturn': '推翻既有裁定',
}
# 数据统计段由 sync_rule_stats 自动同步，不作为表格行的可落位位置提供给 LLM；
# 6.1 数据现状、7.1 疑难登记同样不承接草案（各有专门入口）
_STATS_SECTIONS = rds.STATS_SECTIONS | {'6.1', '7.1'}

JUDGEMENT_RULES = (
    "你是名将杀（三国杀类）游戏的规则维护助手，负责判断官方数据变更是否影响规则知识库"
    "母本《元规则整理-完整版.md》，并为有影响的变更起草修订草案。\n"
    "【判定口诀】是否引入母本中没有的 时机/状态/术语/资源/区域/牌型/动作，或推翻既有裁定"
    "——有一个“是”就要动母本。\n"
    "【判定规则】\n"
    "1. 纯数值调整（伤害/回复/摸牌数/体力/手牌上限）、限次口径调整（如“每个回合限1次”改为"
    "“每个回合每名角色限1次”）、纯文案改写而结算含义不变：无需动母本。\n"
    "2. “新”的判法：把这个时机词/动作动词/状态名/资源名/区域名/牌型放到母本全文里搜——搜不到，"
    "或含义与母本写的不一样，才是新机制。把母本已有的时机、动作、数值效果重新组合成一个技能效果"
    "（如“回合结束时弃1张牌并回复1点体力”“从任意位置获得”），或技能只是引用母本对某动作的"
    "通用定义（如“获得”可来自任意区域），都不算新机制。\n"
    "3. 新武将、新技能只是复用母本已有的机制：无需动母本（武将语料层另有流程覆盖，不在本任务范围）。\n"
    "4. 母本已收录同一条规则（换了个武将再说一遍，或只是给既有机制起了新名字）：无需动母本，"
    "也不要为它起草条目。\n"
    "5. 只对本次变更新增或修改的内容下结论。本次变更本身无需处理、但变更前就存在且未改的文本"
    "暴露出母本缺口时，可以只就缺口起草，但必须在 rationale 里写明“本次变更无需处理，草案针对的是"
    "未变更文本暴露的母本缺口”；本次变更本身也需处理时，只起草变更引入的内容，缺口仅在 rationale 末尾提示。\n"
    "6. 武将改名、技能删除：仅当母本“来源”列或裁定正文引用了旧名/被删技能时才需处理，类型用 revise_manual。\n"
    "7. 拿不准时判为需处理，并在 rationale 写明疑点——漏报比误报代价高。\n"
    "8. 0.1/0.2/3.1/3.2/3.5/5.2 等处的数据统计（武将数、时机频次、技能个数、体力分布）由脚本自动同步，"
    "禁止为其起草；表格行也不要落到 0.1/0.2/3.1/3.2/3.5 这几个由脚本维护的表。\n"
    "9. 草案写跨武将通用的元规则或裁定（参考母本 5.2 现有条目的写法），不要照抄单个技能的效果说明"
    "或数值细节，也不要把母本已有的裁定抄进新草案。\n"
    "10. 草案只能陈述变更技能描述/结算文本明确写出的规则，不得补充文本没有的举例、区域清单、"
    "交互或后果（如文本只写“封禁时停止计算”，不得补写“解封后继续累计”）；文本没写清的交互写进 "
    "rationale 的疑点，不写进草案。\n"
    "【草案类型】verdict 不是 none 时，drafts 至少一条：\n"
    "- faq_new：新增常见裁定。target 填 5.1（卡牌类）或 5.2（武将类）；text 为一句裁定正文，不得含竖线。\n"
    "- term_new：新增表格行（状态/动作/区域/资源/时间单位等）。target 填小节号；text 为完整表格行，"
    "必须以 | 开头、以 | 结尾，形如“| 士族 | 定义 | 武将 王弘 |”，列数与该表表头一致。\n"
    "- section_new：新增小节。target 填章号（如 4）；text 以“### 小节号 标题”开头，为小节全文。\n"
    "- revise_manual：母本既有条目需要修订。target 填 faq_编号 或小节号；text 为建议改成的完整内容，"
    "仅供参考，不会自动合入。\n"
    "source 用标准写法：“武将 武将名”“卡牌 编号”“公告 日期”“人工确认”。\n"
    "只输出一个 JSON 对象，不要解释：\n"
    '{"verdict": "none|mechanism|ruling|term|overturn", "rationale": "一句话：是否需动母本及原因",\n'
    ' "drafts": [{"type": "faq_new|term_new|section_new|revise_manual", "target": "…", "text": "…", "source": "…"}]}\n'
    "verdict 为 none 时 drafts 为空数组。"
)


class LlmUnavailable(Exception):
    """大模型通道不可用（开头的调用全部失败）；整轮中止，不落任何产物。"""


class InvalidOutput(ValueError):
    """LLM 有响应但结构不合法（JSON 破损、字段缺失、判定需处理却无草案）：内容问题
    而非通道故障，只降级本条为"判定失败"，不计入通道中止判定。
    verdict/rationale 保留已解析出的模型判断：模型"认为需处理但没写出草案"时，
    这个判断本身对人工有用，要带进占位条目而不是随异常丢掉。"""

    def __init__(self, reason, verdict='', rationale=''):
        super().__init__(reason)
        self.verdict, self.rationale = verdict, rationale


def next_proposal_id(out_dir):
    """CP-YYYY-MM-DD-NN：当日已有则序号 +1。"""
    today = __import__('datetime').date.today().isoformat()
    prefix = 'CP-%s-' % today
    mx = 0
    if os.path.isdir(out_dir):
        for fn in os.listdir(out_dir):
            m = re.match(re.escape(prefix) + r'(\d+)\.json$', fn)
            if m:
                mx = max(mx, int(m.group(1)))
    return '%s%02d' % (prefix, mx + 1)


# ---------------------------------------------------------------------------
# 提示词
# ---------------------------------------------------------------------------

def build_system_prompt(doc_text, catalog):
    """判定规则 + 可落位位置 + 母本全文。母本放 system 消息且不截断：整轮逐条调用
    共用同一段稳定前缀，命中供应商的上下文缓存；截断会让 LLM 看不到要修订的既有条目。"""
    rows = []
    for no, section in catalog.items():
        columns = section.get('columns')
        if '.' in no and columns and no not in _STATS_SECTIONS:
            rows.append('%s %s｜列：%s' % (no, section['title'], ' | '.join(columns)))
    faq = [no for no, section in catalog.items()
           if (section.get('columns') or [''])[0] == '#']
    if faq:
        rows.insert(0, '%s 常见裁定表｜列：%s（faq_new 的 text 只填“裁定”一列）'
                   % (' / '.join(faq), ' | '.join(catalog[faq[0]]['columns'])))
    chapters = [no for no in catalog if '.' not in no]
    rows.append('section_new 可追加小节的章：%s' % '、'.join(chapters))
    return '%s\n【可落位位置】\n%s\n【母本全文】\n%s' % (JUDGEMENT_RULES, '\n'.join(rows), doc_text)


def _skill_block(skill):
    return '◆ %s\n描述：%s\n结算：%s' % (
        skill['name'], skill['description'] or '（无）', skill['settlement'] or '（无）')


def build_change_prompt(change):
    """单条变更的判定输入：变更技能新旧全文 + 同武将其他技能全文 + 属性旧值→新值。"""
    ev = change['evidence']
    kind = change['kind']
    hero = ev['hero']
    parts = ['【数据变更】%s｜%s｜%s' % (KIND_LABELS.get(kind, kind), change['name'], change['summary']),
             '【武将】%s｜阵营：%s｜体力：%s｜手牌上限：%s｜定位：%s｜数据更新日期：%s' % (
                 hero['name'], hero['faction'] or '—', hero['max_hp'], hero['max_hand'],
                 hero['position'] or '—', hero['last_updated'] or '—')]
    if kind == 'new_hero':
        parts.append('【全部技能（均为新增）】')
        parts += [_skill_block(s) for s in ev['skills']]
    else:
        if ev.get('old') is not None:
            parts.append('【变更技能·修改前】\n' + _skill_block(ev['old']))
        if ev.get('new') is not None:
            parts.append('【变更技能·修改后】\n' + _skill_block(ev['new']))
        if kind == 'skill_removed':
            parts.append('（该技能已被删除，没有修改后文本）')
        if ev.get('old_name'):
            parts.append('【改名前】%s' % ev['old_name'])
        if ev.get('scalars'):
            parts.append('【属性变更】' + '；'.join(
                '%s：%s → %s' % (s['label'], s['old'], s['new']) for s in ev['scalars']))
        if ev.get('siblings'):
            parts.append('【同武将其他技能（当前文本，仅供识别技能间联动）】')
            parts += [_skill_block(s) for s in ev['siblings']]
    return '\n'.join(parts)


# ---------------------------------------------------------------------------
# LLM 输出解析与条目构造
# ---------------------------------------------------------------------------

def _as_table_row(text: str) -> str:
    """term_new 的 text 须为完整表格行。模型常写出全部单元格分隔符却漏掉首尾竖线
    （回放实测），属机械可补的格式偏差：补齐后仍要走列数校验，不放过真正的错列。"""
    text = text.strip()
    if text and "|" in text:
        if not text.startswith("|"):
            text = "| " + text
        if not text.endswith("|"):
            text = text + " |"
    return text


def _parse_result(response, change):
    """一次 LLM 返回 → 该变更的条目列表（不含 id）；结构不合法抛 InvalidOutput。"""
    from src.scraper.ai.json_extract import extract_json
    try:
        data = extract_json(response.get('content', ''))
    except ValueError as exc:
        # extract_json 抛的是原生 ValueError：不转成 InvalidOutput 就会被当成通道故障
        raise InvalidOutput(str(exc)) from exc
    if not isinstance(data, dict):
        raise InvalidOutput('输出不是 JSON 对象')
    verdict = str(data.get('verdict') or '').strip().lower()
    if verdict not in VERDICT_LABELS:
        raise InvalidOutput('verdict 非法：%r' % verdict)
    drafts = data.get('drafts') or []
    if not isinstance(drafts, list):
        raise InvalidOutput('drafts 不是数组')
    if verdict != rds.NONE_TYPE and not drafts:
        raise InvalidOutput('判定为需处理却没有给出草案', verdict,
                            str(data.get('rationale') or '').strip())
    common = {'target': '-', 'suggested_text': '', 'source': '',
              'basis': '%s：%s' % (change['name'], change['summary']),
              'suggested_status': '待确认', 'rationale': str(data.get('rationale') or '').strip(),
              'change_id': change['cid'], 'verdict': verdict}
    if not drafts:
        # verdict=none：只留一条判定记录供人工复核，不起草
        return [dict(common, type=rds.NONE_TYPE)]
    items = []
    for draft in drafts:
        if not isinstance(draft, dict):
            raise InvalidOutput('drafts 元素不是对象')
        draft_type = str(draft.get('type') or '').strip()
        text = str(draft.get('text') or '').strip()
        items.append(dict(common,
                          type=draft_type,
                          target=str(draft.get('target') or '').strip(),
                          suggested_text=_as_table_row(text) if draft_type == 'term_new' else text,
                          source=str(draft.get('source') or '').strip()))
    return items


def triage_change(generator, system_prompt, change):
    """对单条变更调用 LLM 判定并起草，返回 (条目列表, 是否触发过限流冷却)。

    结构不合法时原地重试一次：弱模型偶发输出破损 JSON，一次重试就能救回大部分；
    仍失败才降级为"判定失败"交人工。调用或解析失败抛异常（调用方降级）。
    """
    messages = [{'role': 'system', 'content': system_prompt},
                {'role': 'user', 'content': build_change_prompt(change)}]
    last_error = None
    throttled = False
    for attempt in range(2):
        try:
            response = generator.complete(
                messages, temperature=0.2, label='triage:%s/%s' % (change['name'], change['skill'] or 'hero'))
            if not response:
                raise TimeoutError('大模型无响应')  # 生成器内部重试已耗尽（多为 429 限流），与内容不合法区分
            return _parse_result(response, change), throttled
        except Exception as exc:  # noqa: BLE001 -- 任何失败都按"本条重试一次"处理
            last_error = exc
            logger.warning("LLM 判定失败（第 %d 次）%s %s: %s",
                           attempt + 1, change['cid'], change['name'], exc)
            if isinstance(exc, InvalidOutput):
                # 内容问题要看模型到底返回了什么才能定位（解析缺口还是模型违约）
                logger.warning("LLM 原始返回（截断）：%s", str(response.get('content', ''))[:1500])
            if isinstance(exc, TimeoutError):
                throttled = True
                print('  ⚠ 大模型无响应（疑似限流），冷却 %d 秒后重试本条'
                      % RATE_LIMIT_COOLDOWN_SECONDS, flush=True)
                time.sleep(RATE_LIMIT_COOLDOWN_SECONDS)
    raise last_error


def _failed_items(change, error):
    """判定失败的占位条目：类型 triage_failed（计入待确认），绝不记成 none——
    未判定的变更若伪装成"无需动母本"，就是一次静默漏报。"""
    reason = '未调用 LLM（--no-llm）' if error is None else str(error)
    if isinstance(error, InvalidOutput) and error.verdict in VERDICT_LABELS:
        reason = '模型认为属「%s」但没有给出草案（%s）' % (
            VERDICT_LABELS[error.verdict], error.rationale or '未说明理由')
    return [{'type': rds.FAILED_TYPE, 'target': '-', 'suggested_text': '', 'source': '',
             'basis': '%s：%s' % (change['name'], change['summary']),
             'suggested_status': '待确认', 'rationale': 'LLM 判定失败：%s，需人工判定' % reason,
             'change_id': change['cid']}]


def draft_proposals(generator, changes, system_prompt, doc_path, hero_names):
    """逐条判定并起草，返回 (全部条目, 成功判定数)。generator 为 None 时全部标为判定失败。"""
    items, succeeded, channel_failures = [], 0, 0
    interval = 0.0
    total = len(changes)
    for index, change in enumerate(changes, 1):
        if interval:
            time.sleep(interval)  # 触发过限流：放慢后续调用
        label = change['name'] if change['kind'] == 'new_hero' else '%s·%s' % (
            change['name'], change['skill'] or KIND_LABELS[change['kind']])
        started = time.monotonic()
        error = None
        try:
            group, throttled = triage_change(generator, system_prompt, change) if generator else (None, False)
        except Exception as exc:  # noqa: BLE001 -- 单条失败只降级本条，不拖垮整轮
            group, throttled, error = None, isinstance(exc, TimeoutError), exc
        if throttled:
            # 撞过一次限流（哪怕冷却后重试成功）：其余调用放慢，不再每条先撞一轮
            interval = THROTTLED_CALL_INTERVAL_SECONDS
        if error is not None and not isinstance(error, InvalidOutput):
            # 调用异常/无响应属于通道故障：开头连续两条都失败说明通道不可用
            # （Key 失效/端点不通），不再空耗后续调用。内容不合法不计入——
            # 一周只有一条变更时，一次格式错误不应把整轮判成通道故障
            channel_failures += 1
            if succeeded == 0 and channel_failures >= min(2, total):
                raise LlmUnavailable(str(error)) from error
        if group is None:
            group = _failed_items(change, error)
            outcome = '判定失败（需人工）'
        else:
            succeeded += 1
            kinds = {it['type'] for it in group}
            outcome = ('无需动母本' if kinds == {rds.NONE_TYPE}
                       else '修订指引' if kinds == {rds.GUIDE_TYPE} else '建议处理（%d 条草案）' % len(group))
        for item in group:
            item['status'], item['edited_text'], item['id'] = 'pending', None, 'P-%02d' % (len(items) + 1)
            if item['type'] not in (rds.NONE_TYPE, rds.FAILED_TYPE):
                problem = rds.validate_proposal_item(item, doc_path, hero_names)
                if problem:
                    # 幻觉目标/破损表格行在生成时即标出，不流到人工审阅甚至合入时才暴露
                    item['validation_error'] = problem
            items.append(item)
        print('[%d/%d] %s → %s（%.1fs）' % (index, total, label, outcome, time.monotonic() - started), flush=True)
    return items, succeeded


def load_hero_names():
    """当前数据中的武将名与技能名（来源列交叉引用校验，与 audit 严格校验同口径）。"""
    heroes = triage.load_current_heroes(ROOT) or []
    names = {str(h.get('name') or '') for h in heroes}
    for hero in heroes:
        names.update(str(s.get('name') or '') for s in hero.get('skills', []) if isinstance(s, dict))
    return {name for name in names if name}


# ---------------------------------------------------------------------------
# 落盘
# ---------------------------------------------------------------------------

def render_md(proposal, rows):
    """提案单 md（入库件）：只放变更摘要与草案文本，不放技能原文——抓取数据不入版本库。"""
    summary = triage.summarize_text(proposal)
    lines = ['# 元规则变更提案单', '',
             '> 编号：%s' % proposal['proposal_id'],
             '> 生成：%s（propose_rule_changes.py）' % proposal['created_at'],
             '> 生成方式：数据变更分诊 + LLM 起草；未经验证前全部视为草案。']
    if summary:
        lines.append('> 分诊汇总：%s' % summary)
    lines += ['', '## 0. 数据变更清单', '',
              '| 类型 | 文件 | 对象 | 名称 | 变更摘要 | 是否新机制 |', '|---|---|---|---|---|---|']
    for r in rows:
        lines.append('| %s | %s | %s | %s | %s | %s |' % tuple(str(r[k]) for k in
                     ('type', 'file', 'object', 'name', 'summary', 'mechanism')))
    lines += ['', '## 1. 提案条目', '']
    for item in proposal['items']:
        lines += ['### %s ｜[%s] %s' % (item['id'], item['type'], item['rationale']),
                  '- **目标位置**：`%s`' % item['target'],
                  '- **建议文本**：%s' % (item['suggested_text'] or '（空，需人工填写）'),
                  '- **依据**：%s' % item['basis'],
                  '- **建议确认状态**：%s' % item['suggested_status']]
        if item.get('validation_error'):
            lines.append('- **前置校验未通过**：%s' % item['validation_error'])
        lines += ['- **确认结果**：□ 通过 / □ 驳回 / □ 改写', '']
    lines += ['', '## 2. 审阅总览（人工填写）', '',
              '| 提案号 | 结果 | 备注 |', '|---|---|---|']
    for item in proposal['items']:
        lines.append('| %s | | |' % item['id'])
    lines += ['', '## 3. 合入（人工确认后运行）', '',
              '```', 'python -m src.scripts.apply_rule_proposal --proposal docs/archive/proposals/%s.json' % proposal['proposal_id'],
              '```', '']
    return '\n'.join(lines)


def write_proposal(out_dir, changes, items, triage_info):
    proposal_id = next_proposal_id(out_dir)
    proposal = {
        'proposal_id': proposal_id,
        'created_at': __import__('datetime').datetime.now().strftime('%Y-%m-%d %H:%M:%S'),
        'source': '数据变更分诊 + LLM 起草',
        'triage': triage_info,
        'changes': changes,
        'items': items,
    }
    os.makedirs(out_dir, exist_ok=True)
    json_path = os.path.join(out_dir, proposal_id + '.json')
    md_path = os.path.join(out_dir, proposal_id + '.md')
    with open(json_path, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(proposal, f, ensure_ascii=False, indent=2)
    with open(md_path, 'w', encoding='utf-8', newline='\n') as f:
        f.write(render_md(proposal, [triage.change_row(c) for c in changes]))
    return proposal, json_path


def main():
    setup_stdout()
    install_crash_logger("propose_rule_changes")
    parser = argparse.ArgumentParser(description='元规则变更分诊与提案起草器')
    parser.add_argument('--no-llm', action='store_true', help='不调用 LLM，条目标为判定失败待人工判定')
    parser.add_argument('--out-dir', default=DEFAULT_PROPOSAL_DIR, help='提案输出目录')
    parser.add_argument('--doc', default=DEFAULT_DOC, help='文档路径')
    parser.add_argument('--old-dir', default=None, help='回放用：基线目录（其下 heroes.json）')
    parser.add_argument('--new-dir', default=None, help='回放用：对照数据目录（其下 heroes.json）')
    args = parser.parse_args()

    with open(args.doc, encoding='utf-8') as f:
        doc_text = f.read()

    # 回放/演练（显式指定目录）时不动真实分诊基线；默认模式下才在成功后推进
    advance_baseline = not (args.old_dir or args.new_dir) and args.out_dir == DEFAULT_PROPOSAL_DIR
    if args.old_dir:
        with open(os.path.join(args.old_dir, triage.HEROES_FILE), encoding='utf-8') as f:
            old, baseline_label = json.load(f), '回放基线 %s' % args.old_dir
    else:
        baseline = triage.load_baseline(ROOT)
        old = baseline['heroes']
        baseline_label = ('分诊基线' if baseline['source'] == 'triage_baseline' else '最新写前快照（分诊基线尚未建立）')
        if baseline['path'] is not None:
            baseline_label += ' %s' % os.path.basename(str(baseline['path']))
    current = None
    if args.new_dir:
        with open(os.path.join(args.new_dir, triage.HEROES_FILE), encoding='utf-8') as f:
            current = json.load(f)
    else:
        current = triage.load_current_heroes(ROOT)
    if not isinstance(old, list) or not isinstance(current, list):
        print('❌ 无可用基线或当前武将数据不可读，无法界定变更范围（不构成"无变更"结论）。')
        sys.exit(1)

    changes = triage.collect_hero_changes(old, current)
    print('分诊基线：%s' % baseline_label)
    print('分诊范围：仅 heroes.json（其余数据源无基线快照，未纳入分诊）')
    if not changes:
        print('✔ 自上次分诊以来无武将数据变更，无需分诊。')
        if advance_baseline:
            triage.save_baseline(ROOT)
        return

    generator = None
    if not args.no_llm:
        try:
            from src.business.rag.refinement_service import build_generator
            generator = build_generator()
        except Exception as exc:  # noqa: BLE001 -- 通道初始化失败按"未配置"引导，不裸奔 traceback
            logger.warning("LLM 通道初始化失败", exc_info=True)
            print('LLM 通道初始化失败：%s' % exc)
        if generator is None:
            print('❌ 未配置可用的大模型 API 档案：请在应用「配置 → API 配置」中新增并启用档案后重试'
                  '（或加 --no-llm 生成待人工判定的提案）。')
            sys.exit(EXIT_LLM_UNAVAILABLE)

    try:
        items, succeeded = draft_proposals(
            generator, changes, build_system_prompt(doc_text, rds.doc_target_catalog(args.doc)),
            args.doc, load_hero_names())
    except LlmUnavailable as exc:
        print('❌ 大模型通道不可用（%s）：未生成提案，分诊基线未推进。'
              '请检查「配置 → API 配置」中启用档案的地址与 Key；若为限流（HTTP 429），请稍后重试或更换档案。' % exc)
        sys.exit(EXIT_LLM_UNAVAILABLE)
    summary = triage.summarize_proposal({'changes': changes, 'items': items})
    proposal, json_path = write_proposal(args.out_dir, changes, items, {
        'baseline': baseline_label, 'scope': triage.HEROES_FILE, 'llm': generator is not None,
        'model': generator.model if generator is not None else '',
        'changes': summary['changes'], 'none': summary['none'],
        'actionable': summary['actionable'], 'failed': summary['failed'],
        'invalid': len(summary['invalid_ids']),
    })
    if advance_baseline:
        triage.save_baseline(ROOT)
    print('✔ 已生成提案：%s' % json_path)
    print('分诊汇总：%s' % triage.summarize_text(proposal))


if __name__ == '__main__':
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
    main()
