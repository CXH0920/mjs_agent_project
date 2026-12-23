# -*- coding: utf-8 -*-
"""元规则 T0 文档维护服务（rule_doc_service.py）

为「知识库维护 → 元规则维护」页签提供纯函数：audit 输出解析、数据段差异解析、
提案读写、疑难登记（本地待办文件）、疑难转提案。命令执行由 UI 层用 QProcess 完成。
"""

from __future__ import annotations

import json
import re
from datetime import date
from pathlib import Path

from src.config.env import PROJECT_ROOT
from src.data.json_repository import atomic_write_json

# ---------------------------------------------------------------------------
# audit 输出解析
# ---------------------------------------------------------------------------

ISSUE_RE = re.compile(r"^\s*\[(ERROR|WARN|INFO)\]\s*(.*)$")


def parse_audit_output(text: str) -> list[dict]:
    """解析 audit_rule_doc.py 输出，返回 [{level, message}]（含汇总行）。"""
    issues = []
    for line in text.splitlines():
        m = ISSUE_RE.match(line)
        if m:
            issues.append({"level": m.group(1), "message": m.group(2).strip()})
        elif "汇总：" in line:
            issues.append({"level": "SUMMARY", "message": line.strip()})
    return issues


def audit_issue_counts(issues: list[dict]) -> dict:
    counts = {"ERROR": 0, "WARN": 0, "INFO": 0}
    for it in issues:
        if it["level"] in counts:
            counts[it["level"]] += 1
    return counts


# ---------------------------------------------------------------------------
# 数据段差异解析
# ---------------------------------------------------------------------------

def parse_sync_diff(path: Path | str) -> list[dict]:
    """解析 sync_rule_stats.py --json 输出的差异项。"""
    path = Path(path)
    if not path.exists():
        return []
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, list):
        return []
    return [
        {"section": d.get("section", ""), "line_no": d.get("line_no", 0),
         "kind": d.get("kind", ""), "old": d.get("old"), "new": d.get("new"),
         "message": d.get("message", "")}
        for d in data if isinstance(d, dict)
    ]


def sync_json_path(root: Path) -> Path:
    """差异报告路径（sync_rule_stats.py --json 的输出）。

    落在 src/scripts/（运行时隐藏文件的既有落点，.gitignore 已覆盖）；
    脚本迁移 src/scripts/ 时本路径曾被遗漏，指向从未存在的顶层 scripts/ 导致写报告崩溃。
    """
    return root / "src" / "scripts" / ".sync_rule_stats_report.json"


def confirmed_diff_path(root: Path) -> Path:
    """B2 确认清单路径（sync_rule_stats.py --apply-json 的输入）。"""
    return root / "src" / "scripts" / ".sync_confirmed_diffs.json"


# ---------------------------------------------------------------------------
# 提案读写
# ---------------------------------------------------------------------------
# 提案条目类型：可合入草案 / 指引型（既有条目需人工修订，不合入）/
# 判定失败（需人工判定）/ 无需动母本。row_revise、faq_revise 为手工提案的既有类型。
DRAFT_TYPES = ("faq_new", "term_new", "section_new")
GUIDE_TYPE = "revise_manual"
FAILED_TYPE = "triage_failed"
NONE_TYPE = "none"
# 只审阅、不落文档的条目类型：合入器跳过；其中 none 连待确认也不计
# （否则平静周会永远显示"提案 N 条待确认"），其余两类仍需人工处置
NON_MERGE_TYPES = frozenset({NONE_TYPE, GUIDE_TYPE, FAILED_TYPE})
# sync_rule_stats 自动同步的数据统计小节：表格行类草案不得落位（回放实测 LLM 会把新限次口径
# 追加到 3.5，手工加行会被同步脚本判为漂移）。5.2 仅数据类 FAQ 行受管，裁定行仍可手工追加。
STATS_SECTIONS = frozenset({"0.1", "0.2", "3.1", "3.2", "3.5"})
# 提案类型 → 中文（提案工作台的表格、详情与确认对话框共用）
PROPOSAL_TYPE_LABELS = {
    "faq_new": "新增FAQ", "faq_revise": "修订FAQ", "term_new": "新增表格行",
    "row_revise": "修订表格行", "section_new": "新增小节", GUIDE_TYPE: "需人工修订",
    FAILED_TYPE: "判定失败", NONE_TYPE: "无需动母本",
}


def list_proposals(root: Path) -> list[dict]:
    """列出 docs/archive/proposals 下 CP-*.json（按编号倒序）。"""
    d = root / "docs" / "archive" / "proposals"
    if not d.exists():
        return []
    out = []
    for p in sorted(d.glob("CP-*.json"), reverse=True):
        try:
            data = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError):
            continue
        items = data.get("items", [])
        out.append({
            "path": str(p),
            "proposal_id": data.get("proposal_id", p.stem),
            "created_at": data.get("created_at", ""),
            "total": len(items),
            "none": sum(1 for i in items if i.get("type") == NONE_TYPE),
            "approved": sum(1 for i in items if i.get("status") in ("approved", "revised") and not i.get("merged_at")),
            "rejected": sum(1 for i in items if i.get("status") == "rejected"),
            # 待处理按条目计数：无需动母本的判定记录不算待办，但也不再从总数里扣一次——
            # 旧公式「总数 − none − approved − rejected」遇 none 且已驳回的条目会重复扣减成 -1
            "pending": sum(1 for i in items if i.get("type") != NONE_TYPE and i.get("status") == "pending"),
            "merged": p.with_suffix(p.suffix + ".merged").is_file(),  # 合入器回写的标记文件
        })
    return out


def parse_proposal(path: Path | str) -> dict:
    with open(path, encoding="utf-8") as f:
        return json.load(f)


# 文档行缓存：path -> (mtime, lines)；文档未变化时不重复整文件读取
_DOC_LINES_CACHE: dict[str, tuple[float, list[str]]] = {}


def _doc_lines(doc_path: Path) -> list[str] | None:
    """读取文档行列表（带 mtime 缓存）；文件缺失/不可读返回 None。

    缓存键在读取之后再取 stat：原 stat→read 两步间文件被改会把新内容
    配旧 mtime 落缓存，读到一半被改时重读一次并重取键，保证「键-内容」
    同源（第 9 批审查 P3-4）。
    """
    try:
        stat_before = doc_path.stat().st_mtime
    except OSError:
        return None
    cached = _DOC_LINES_CACHE.get(str(doc_path))
    if cached is not None and cached[0] == stat_before:
        return cached[1]
    try:
        lines = doc_path.read_text(encoding="utf-8").splitlines()
        stat_after = doc_path.stat().st_mtime
    except (OSError, ValueError):
        return None
    if stat_after != stat_before:
        # 读取期间文件被改：本次内容可能撕裂，重读一遍再取键
        try:
            lines = doc_path.read_text(encoding="utf-8").splitlines()
            stat_after = doc_path.stat().st_mtime
        except (OSError, ValueError):
            return None
    _DOC_LINES_CACHE[str(doc_path)] = (stat_after, lines)
    return lines


def build_faq_revise_row(line: str, text: str) -> str:
    """FAQ 行原位修订的替换规则：仅替换裁定列（cells[2]），保留行结构。

    apply_rule_proposal 的实合入与 UI 差异预览共用本函数（#A7）——
    此前预览端逐字复刻脚本内部规则（含 cells[2] 魔法下标），脚本一改预览即失真。
    """
    cells = line.split("|")
    if len(cells) < 3:
        return line
    cells[2] = f" {text} "
    return "|".join(cells)


def doc_target_line(doc_path: Path | str, item: dict) -> str | None:
    """返回提案项在文档中的当前目标行（用于 diff 的 local 侧）。

    faq_revise → target=faq_编号 定位 `| N |` 行；row_revise → old_text 精确匹配。
    找不到返回 None。
    """
    doc_path = Path(doc_path)
    lines = _doc_lines(doc_path)
    if lines is None:
        return None
    m = re.match(r"faq_(\d+)", str(item.get("target", "")))
    if m:
        no = int(m.group(1))  # 与校验、合入同口径按整数找：faq_017 与 faq_17 是同一行
        for ln in lines:
            if re.match(r"^\|\s*%d\s*\|" % no, ln):
                return ln
        return None
    if item.get("type") == "row_revise":
        old = str(item.get("old_text") or "").strip()
        for ln in lines:
            if ln.strip() == old:
                return ln
    return None


def doc_section_context(doc_path: Path | str, target: str, radius: int = 3) -> str | None:
    """返回目标位置附近的文档上下文。

    faq_编号 → 该行 ±radius；小节号（如 5.2）→ 标题后若干行；找不到返回 None。
    """
    doc_path = Path(doc_path)
    lines = _doc_lines(doc_path)
    if lines is None:
        return None
    m = re.match(r"faq_(\d+)", str(target))
    if m:
        no = int(m.group(1))
        idx = next((i for i, ln in enumerate(lines) if re.match(r"^\|\s*%d\s*\|" % no, ln)), None)
        if idx is None:
            return None
        start, end = max(0, idx - radius), min(len(lines), idx + radius + 1)
        return "\n".join(lines[start:end])
    for prefix in ("### " + str(target), "## " + str(target)):
        idx = next((i for i, ln in enumerate(lines) if ln.startswith(prefix)), None)
        if idx is not None:
            end = min(len(lines), idx + 1 + radius * 4)
            return "\n".join(lines[idx:end])
    return None


def doc_line_at(doc_path: Path | str, line_no: int) -> str | None:
    """按 0 基行号读文档行；越界/文件缺失返回 None（差异查看用）。"""
    doc_path = Path(doc_path)
    lines = _doc_lines(doc_path)
    if lines is None:
        return None
    if not isinstance(line_no, int) or line_no < 0 or line_no >= len(lines):
        return None
    return lines[line_no]


def doc_context_around(doc_path: Path | str, line_no: int, radius: int = 3) -> str | None:
    """目标行 ±radius 的上下文文本（越界自动裁剪）；文件缺失返回 None。"""
    doc_path = Path(doc_path)
    lines = _doc_lines(doc_path)
    if lines is None:
        return None
    if not isinstance(line_no, int) or line_no < 0 or line_no >= len(lines):
        return None
    start, end = max(0, line_no - radius), min(len(lines), line_no + radius + 1)
    return "\n".join(lines[start:end])


# ---------------------------------------------------------------------------
# 母本落位位置与提案项校验（起草前置校验与确认对话框共用同一口径）
# ---------------------------------------------------------------------------
# 与 scripts/rag_script_io 的 HEADING_RE / SEPARATOR_RE 同口径（业务层不得 import scripts）
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.*)$")
_SEPARATOR_RE = re.compile(r"^\|\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|$")
_SECTION_NO_RE = re.compile(r"^(\d+(?:\.\d+)*)\.?\s")
_FAQ_ROW_RE = re.compile(r"^\|\s*(\d+)\s*\|")
# 与 audit_rule_doc 交叉引用校验同口径：来源列"武将 X"的 X 须是真实武将/技能名
_HERO_REF_RE = re.compile(r"武将\s+([^，,、+（(/等]+)")


def _split_cells(line: str) -> list[str]:
    return [cell.strip() for cell in line.strip().strip("|").split("|")]


def _doc_lines_of(doc_path: Path | str) -> list[str]:
    return _doc_lines(Path(doc_path)) or []


def _doc_sections(lines: list[str]) -> list[tuple[str, int, int]]:
    """按标题切出带编号的章节：[(章节号, 标题行号, 结束行号(不含))]。

    结束于下一个级别不高于自身的标题（含无编号标题）；章节正文含下级小节。
    """
    heads = []
    for i, ln in enumerate(lines):
        m = _HEADING_RE.match(ln)
        if m:
            no = _SECTION_NO_RE.match(m.group(2).strip())
            heads.append((i, len(m.group(1)), no.group(1) if no else None))
    return [
        (no, start, next((h[0] for h in heads[idx + 1:] if h[1] <= level), len(lines)))
        for idx, (start, level, no) in enumerate(heads) if no is not None
    ]


def _last_table_columns(lines: list[str], start: int, end: int) -> list[str] | None:
    """章节范围内最后一张表的表头单元格——追加表格行（term_new）的实际落位表。"""
    columns = None
    in_table = False
    for ln in lines[start + 1:end]:
        if not ln.startswith("|"):
            in_table = False
        elif not in_table:
            in_table = True
            if not _SEPARATOR_RE.match(ln):
                columns = _split_cells(ln)
    return columns


def doc_target_catalog(doc_path: Path | str) -> dict[str, dict]:
    """母本可落位位置：章节号 → {"title": 标题, "columns": 表头单元格或 None}。

    键为 "N"（章）与 "N.M"（小节）；columns 取章节范围内最后一张表的表头
    （无表格为 None），columns[0] == "#" 即 FAQ 表（5.1 / 5.2）。
    """
    lines = _doc_lines_of(doc_path)
    return {no: {"title": lines[start].lstrip("#").strip(), "columns": _last_table_columns(lines, start, end)}
            for no, start, end in _doc_sections(lines)}


def doc_faq_rulings(doc_path: Path | str) -> dict[int, str]:
    """FAQ 表全部裁定 {编号: 裁定正文}；扫描口径与合入器 max_faq_no 一致（首列为数字的表行）。"""
    rows = [_split_cells(ln) for ln in _doc_lines_of(doc_path) if _FAQ_ROW_RE.match(ln)]
    return {int(cells[0]): cells[1] if len(cells) > 1 else "" for cells in rows}


def doc_table_first_cells(doc_path: Path | str, section_no: str) -> list[str]:
    """指定章节各表的数据行首列（表头与分隔线除外），用于新增行重名检查。"""
    lines = _doc_lines_of(doc_path)
    for no, start, end in _doc_sections(lines):
        if no == str(section_no):
            return [_split_cells(ln)[0] for ln in lines[start + 1:end]
                    if ln.startswith("|") and not _SEPARATOR_RE.match(ln)][1:]
    return []


def validate_proposal_item(item: dict, doc_path: Path | str | None = None,
                           hero_names: set[str] | None = None) -> str | None:
    """校验一条提案项能否合入；返回错误信息，None 表示通过。

    约束与合入器、audit --strict 同口径，把会在合入时才暴露的问题前移到起草与确认：
    目标章节/FAQ 必须存在；FAQ 正文不得含竖线、不得与既有裁定重复；表格行须完整
    且列数与落位表一致、术语不得重名、不得落到自动同步的统计段；来源引用的武将/技能
    须真实存在（母本来源列规范）。doc_path 为 None 时只做不依赖文档的文本检查。
    """
    ptype = str(item.get("type") or "")
    text = (item.get("edited_text") or item.get("suggested_text") or "").strip()
    if ptype == NONE_TYPE:
        return None
    if not ptype:
        return "请先选择改判类型"
    if ptype == FAILED_TYPE:
        return "判定失败的条目需先改判类型，或直接驳回"
    if ptype not in (*DRAFT_TYPES, GUIDE_TYPE, "faq_revise", "row_revise"):
        return "未知类型：%s" % ptype
    if not text:
        return "缺少合入文本"
    if ptype in ("faq_new", "faq_revise") and "|" in text:
        return "裁定文本含竖线会破坏表格行"
    if doc_path is None:
        return None
    target = str(item.get("target") or "").strip()
    catalog = doc_target_catalog(doc_path)
    rulings = doc_faq_rulings(doc_path)
    if ptype == "faq_new":
        if (catalog.get(target, {}).get("columns") or [""])[0] != "#":
            return "目标位置 %s 不是 FAQ 表（应为 5.1 或 5.2）" % (target or "空")
        if any(ruling.strip() == text for ruling in rulings.values()):
            return "与既有 FAQ 裁定重复"
    elif ptype == "faq_revise":
        no = re.match(r"faq_(\d+)", target)
        if not no or int(no.group(1)) not in rulings:
            return "目标 %s 不是既有 FAQ（应为 faq_编号）" % (target or "空")
    elif ptype in ("term_new", "row_revise"):
        columns = catalog.get(target, {}).get("columns")
        if not columns:
            return "找不到目标章节 %s，或该章节没有可追加的表格" % (target or "空")
        if target in STATS_SECTIONS:
            return "%s 是 sync_rule_stats 自动同步的数据统计段，不能手工追加表格行" % target
        if not (text.startswith("|") and text.endswith("|")):
            return "需为完整表格行（以 | 开头和结尾）"
        cells = _split_cells(text)
        if len(cells) != len(columns):
            return "列数 %d 与目标表不一致（该表 %d 列：%s）" % (
                len(cells), len(columns), " | ".join(columns))
        if ptype == "term_new" and cells[0] in doc_table_first_cells(doc_path, target):
            return "「%s」在 %s 已存在，应走修订流程" % (cells[0], target)
    elif ptype == "section_new":
        if target not in catalog:
            return "找不到目标章 %s" % (target or "空")
    elif ptype == GUIDE_TYPE:
        no = re.match(r"faq_(\d+)", target)
        if not ((no and int(no.group(1)) in rulings) or target in catalog):
            return "目标 %s 不存在（需为 faq_编号 或小节号）" % (target or "空")
    if hero_names and item.get("source"):
        for m in _HERO_REF_RE.finditer(str(item["source"])):
            chunk = m.group(1).strip()
            if chunk and not chunk[0].isdigit() and "|" not in chunk \
                    and not any(chunk.startswith(name) for name in hero_names):
                return "来源引用未知武将/技能「%s」（母本要求来源可追溯到现有武将/技能）" % chunk
    return None


VALID_PROPOSAL_STATUSES = {"pending", "approved", "revised", "rejected"}


def update_proposal_item(root: Path, proposal_path: str, item_id: str,
                         status: str, edited_text: str | None = None,
                         new_type: str | None = None, new_target: str | None = None) -> dict:
    """原位更新提案 JSON 中指定条目的 status/edited_text（临时文件 + os.replace 原子写）。

    new_type/new_target：确认时改判类型与目标位置（大模型判"无需动母本"或判定失败、
    人工改判为具体草案时写入）。非法 status / 未知 item_id → ValueError；
    写失败抛 OSError（原文件不变）。
    """
    if status not in VALID_PROPOSAL_STATUSES:
        raise ValueError("非法提案状态：%s（可选 %s）" % (status, "、".join(sorted(VALID_PROPOSAL_STATUSES))))
    path = Path(proposal_path)
    data = json.loads(path.read_text(encoding="utf-8"))
    for item in data.get("items", []):
        if item.get("id") == item_id:
            item["status"] = status
            if edited_text is not None:
                item["edited_text"] = edited_text
            if new_type is not None:
                item["type"] = new_type
            if new_target is not None:
                item["target"] = new_target
            break
    else:
        raise ValueError("找不到提案项 %s（%s）" % (item_id, path.name))
    atomic_write_json(path, data)
    return data


# ---------------------------------------------------------------------------
# 疑难登记（本地待办文件 docs/rule_doc_pending.json）
# ---------------------------------------------------------------------------

def load_pending(root: Path = PROJECT_ROOT) -> list[dict]:
    path = root / "docs" / "rule_doc_pending.json"
    if not path.exists():
        return []
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return []
    return data.get("items", []) if isinstance(data, dict) else []


def add_pending(root: Path, description: str, involved: str = "",
                source: str = "实战/测试") -> list[dict]:
    """登记一条疑难（追加到本地待办文件），返回最新清单。"""
    items = load_pending(root)
    next_id = max((i.get("id", 0) for i in items), default=0) + 1
    items.append({
        "id": next_id,
        "date": date.today().isoformat(),
        "description": description.strip(),
        "involved": involved.strip(),
        "source": source.strip() or "实战/测试",
        "status": "open",
    })
    path = root / "docs" / "rule_doc_pending.json"
    atomic_write_json(path, {"items": items})
    return items


def pending_to_proposal(root: Path, pending_id: int) -> Path:
    """把一条 open 疑难转成 FAQ 新增提案（status=pending），返回提案 JSON 路径；不存在或已转过的抛 ValueError。"""
    items = load_pending(root)
    item = next((i for i in items if i.get("id") == pending_id), None)
    if item is None or item.get("status") != "open":
        raise ValueError("疑难登记 id=%d 不存在或已转提案，不能转换（重复转换会覆盖原提案与审阅结论）"
                         % pending_id)
    proposal_id = "CP-%s-P%03d" % (date.today().isoformat(), pending_id)
    proposal = {
        "proposal_id": proposal_id,
        "created_at": date.today().isoformat(),
        "source": "疑难登记转提案",
        "items": [{
            "id": "P-01",
            "type": "faq_new",
            "target": "5.2",
            "suggested_text": item["description"],
            "source": item.get("source", "实战/测试"),
            "basis": "疑难登记 #%d（%s，涉及 %s）" % (item["id"], item["date"], item.get("involved", "")),
            "suggested_status": "待确认",
            "rationale": "组合结算盲点消化为 FAQ",
            "status": "pending",
            "edited_text": None,
        }],
    }
    out = (root / "docs" / "archive" / "proposals") / (proposal_id + ".json")
    atomic_write_json(out, proposal)
    # 标记疑难为已转提案
    for i in items:
        if i.get("id") == pending_id:
            i["status"] = "proposed"
    atomic_write_json(
        root / "docs" / "rule_doc_pending.json",
        {"items": items},
    )
    return out