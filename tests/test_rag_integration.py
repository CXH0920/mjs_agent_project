"""RAG 攻略语料注入集成测试。

模型/向量检索通过 FakeRetriever 隔离，避免测试加载 bge 模型；
语料加载（load_all_blocks）走真实 data/rag_corpus 数据。
"""

import pytest
from src.rag import config as rag_config
from src.scraper.ai import rag_prompt
from src.scraper.ai.prompt_utils import build_guide_prompt, build_synergy_prompt


class FakeRetriever:
    def __init__(self):
        self.hero_blocks_calls = []
        self.search_calls = []
        self.exclude_calls = []

    def hero_blocks(self, name):
        self.hero_blocks_calls.append(name)
        return [{"block_id": f"hero_{name}_skill_1", "text": f"{name} 技能描述内容", "metadata": {"kind": "hero"}}]

    def search(self, query, heroes=None, top_k=None, exclude_kinds=None):
        self.search_calls.append((query, heroes))
        self.exclude_calls.append(exclude_kinds)
        return [
            {"block_id": "faq_1", "text": "FAQ 裁定内容", "metadata": {"kind": "faq"}},
            {"block_id": "rule_1", "text": "规则内容", "metadata": {"kind": "rule"}},
        ]


@pytest.fixture
def fake_retriever(monkeypatch):
    fake = FakeRetriever()
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: fake)
    monkeypatch.setattr(rag_config, "TOP_K", 12)
    monkeypatch.setattr(rag_config, "RAG_PROMPT_CHARS", 6000)
    return fake


def test_rag_disabled_via_env(monkeypatch):
    monkeypatch.setenv("RAG_ENABLED", "false")
    assert rag_prompt.is_rag_enabled() is False
    hero = {"id": 1, "name": "测试英雄", "skills": []}
    prompt = build_guide_prompt(hero)
    assert "RAG 官方规则语料" not in prompt


def test_rag_context_injected(fake_retriever):
    hero = {"id": 1, "name": "测试英雄", "faction": "测试", "skills": []}
    ctx = rag_prompt.build_rag_context(hero)
    assert "RAG 官方规则语料" in ctx
    assert "[hero_测试英雄_skill_1]" in ctx
    assert "[faq_1]" in ctx
    assert "技能描述内容" in ctx


def test_rag_context_budget_truncation(fake_retriever, monkeypatch):
    monkeypatch.setattr(rag_config, "RAG_PROMPT_CHARS", 30)
    hero = {"id": 1, "name": "测试英雄", "skills": []}
    ctx = rag_prompt.build_rag_context(hero)
    assert len(ctx) <= 80  # 标题 + 预算截断后的正文（允许块前缀开销）


def test_build_guide_prompt_contains_rag(fake_retriever):
    hero = {"id": 1, "name": "测试英雄", "faction": "测试", "position": "攻击",
            "max_hp": 4, "max_hand": 4, "skills": [{"name": "技能", "description": "描述"}]}
    prompt = build_guide_prompt(hero)
    assert "测试英雄" in prompt
    assert "RAG 官方规则语料" in prompt
    assert "[hero_测试英雄_skill_1]" in prompt


def test_rag_context_fallback_on_exception(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("index missing")

    monkeypatch.setattr(rag_prompt, "_get_retriever", boom)
    hero = {"id": 1, "name": "测试英雄", "skills": []}
    ctx = rag_prompt.build_rag_context(hero)
    assert ctx == ""


def test_rag_corpus_loaded():
    """真实语料可加载（无需模型）。"""
    from src.rag.indexer import load_all_blocks
    if not any(rag_config.CORPUS_DIR.glob("*.json")):
        pytest.skip("rag_corpus 语料未入库（CI），跳过真实语料加载回归")
    blocks = load_all_blocks()
    # 生成态语料（武将分类/加强削弱等 10 个）按设计不入库（e31e7ec），仅本地由
    # 构建脚本从源数据重建；CI 只跟踪 curated 武将/卡牌语料，故仅有生成态语料
    # 的本地环境才断言全量量级与 classification/modify 块类型
    if not (rag_config.CORPUS_DIR / "武将分类语料.json").exists():
        assert len(blocks) > 500
        return
    assert len(blocks) > 1000
    kinds = {meta["kind"] for _, _, meta in blocks}
    assert "classification" in kinds
    assert "modify" in kinds


def test_rag_config_defaults():
    assert rag_config.RAG_ENABLED is True
    assert rag_config.CORPUS_DIR.name == "rag_corpus"
    assert rag_config.CHROMA_DIR.name == "chroma"
    assert rag_config.RAG_SYNERGY_PROMPT_CHARS == 6000


def test_synergy_rag_context_injected(fake_retriever):
    ha = {"id": 1, "name": "甲", "skills": [{"name": "技能A"}]}
    hb = {"id": 2, "name": "乙", "skills": [{"name": "技能B"}]}
    ctx = rag_prompt.build_synergy_rag_context(ha, hb)
    assert "RAG 官方规则语料" in ctx
    assert "[hero_甲_skill_1]" in ctx
    assert "[hero_乙_skill_1]" in ctx
    assert "[faq_1]" in ctx
    assert "[rule_1]" in ctx


def test_synergy_rag_disabled_via_env(monkeypatch):
    monkeypatch.setenv("RAG_ENABLED", "false")
    ha = {"id": 1, "name": "甲", "skills": []}
    hb = {"id": 2, "name": "乙", "skills": []}
    assert rag_prompt.build_synergy_rag_context(ha, hb) == ""
    prompt = build_synergy_prompt(ha, hb)
    assert "RAG 官方规则语料" not in prompt


def test_synergy_rag_budget_truncation(fake_retriever, monkeypatch):
    monkeypatch.setattr(rag_config, "RAG_SYNERGY_PROMPT_CHARS", 30)
    ha = {"id": 1, "name": "甲", "skills": []}
    hb = {"id": 2, "name": "乙", "skills": []}
    ctx = rag_prompt.build_synergy_rag_context(ha, hb)
    assert len(ctx) <= 80  # 标题 + 预算截断后的正文（允许块前缀开销）


def test_synergy_rag_fallback_on_exception(monkeypatch):
    def boom(*args, **kwargs):
        raise RuntimeError("index missing")

    rag_prompt.degraded_reason = None
    monkeypatch.setattr(rag_prompt, "_get_retriever", boom)
    ha = {"id": 1, "name": "甲", "skills": []}
    hb = {"id": 2, "name": "乙", "skills": []}
    ctx = rag_prompt.build_synergy_rag_context(ha, hb)
    assert ctx == ""
    assert rag_prompt.take_degraded_reason() == "RuntimeError"
    assert rag_prompt.take_degraded_reason() is None


def test_build_synergy_prompt_contains_rag(fake_retriever):
    ha = {"id": 1, "name": "甲", "faction": "魏", "position": "攻击",
          "max_hp": 4, "max_hand": 4, "skills": [{"name": "技能A", "description": "描述A"}]}
    hb = {"id": 2, "name": "乙", "faction": "蜀", "position": "防御",
          "max_hp": 5, "max_hand": 4, "skills": [{"name": "技能B", "description": "描述B"}]}
    prompt = build_synergy_prompt(ha, hb)
    assert "甲" in prompt and "乙" in prompt
    assert "RAG 官方规则语料" in prompt
    assert "[hero_甲_skill_1]" in prompt
    assert "[hero_乙_skill_1]" in prompt

def test_synergy_rag_excludes_unrelated_hero_blocks(monkeypatch):
    """跨类检索结果中的其他武将块（hero/分类）不得注入相性 prompt。"""

    class _PollutedRetriever:
        def hero_blocks(self, name):
            return [{"block_id": f"hero_{name}_skill_1", "text": f"{name} 技能描述内容", "metadata": {"kind": "hero"}}]

        def search(self, query, heroes=None, top_k=None, exclude_kinds=None):
            return [
                {"block_id": "faq_1", "text": "FAQ 裁定内容", "metadata": {"kind": "faq"}},
                {"block_id": "rule_1", "text": "规则内容", "metadata": {"kind": "rule"}},
                {"block_id": "hero_丙_skill_1", "text": "丙技能描述", "metadata": {"kind": "hero", "hero": "丙"}},
                {"block_id": "classification_丙", "text": "丙分类", "metadata": {"kind": "classification", "hero": "丙"}},
            ]

    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _PollutedRetriever())
    ha = {"id": 1, "name": "甲", "skills": [{"name": "技能A"}]}
    hb = {"id": 2, "name": "乙", "skills": [{"name": "技能B"}]}
    ctx = rag_prompt.build_synergy_rag_context(ha, hb)
    assert "[faq_1]" in ctx
    assert "[rule_1]" in ctx
    assert "[hero_丙_skill_1]" not in ctx
    assert "[classification_丙]" not in ctx


def test_synergy_rag_query_uses_mechanism_keywords(fake_retriever):
    """双 query 融合：query1 含武将名，query2 含技能名+机制词；不含泛分析词。"""
    ha = {"id": 1, "name": "甲", "skills": [{"name": "技能A", "description": "出牌阶段限1次，弃置1张牌然后摸1张牌"}]}
    hb = {"id": 2, "name": "乙", "skills": [{"name": "技能B", "description": "当你获得牌时，你可以打出1张杀"}]}
    rag_prompt.build_synergy_rag_context(ha, hb)
    assert len(fake_retriever.search_calls) == 2            # 确认是双 query
    all_calls = " ".join(q for q, _ in fake_retriever.search_calls)
    assert "甲" in all_calls and "乙" in all_calls         # query1 武将名
    assert "技能A" in all_calls and "技能B" in all_calls   # query2 技能名
    assert "弃置" in all_calls and "获得" in all_calls      # query2 机制词
    assert "联动" not in all_calls


def test_build_guide_prompt_includes_settlement(monkeypatch):
    """技能含 settlement 时应注入到攻略 prompt（结算规则是关键细节分析的唯一直接来源）。"""
    monkeypatch.setenv("RAG_ENABLED", "false")  # 隔离 RAG，只测 settlement 直接注入
    hero = {"id": 1, "name": "甲",
            "skills": [{"name": "观星", "description": "控制牌堆",
                        "settlement": "结算时机：摸牌阶段开始时"}]}
    prompt = build_guide_prompt(hero)
    assert "结算时机：摸牌阶段开始时" in prompt


def test_build_guide_prompt_omits_empty_settlement(monkeypatch):
    """技能无 settlement 时不输出结算占位，避免噪声。"""
    monkeypatch.setenv("RAG_ENABLED", "false")  # 隔离 RAG，避免语料块含"结算："干扰
    hero = {"id": 1, "name": "甲",
            "skills": [{"name": "观星", "description": "控制牌堆"}]}
    prompt = build_guide_prompt(hero)
    assert "结算：" not in prompt


def test_guide_rag_search_uses_unfiltered_rich_query(fake_retriever):
    """攻略跨类检索不带 heroes 过滤，query 含武将名+技能名+机制词。"""
    hero = {"id": 1, "name": "甲",
            "skills": [{"name": "技能A", "description": "出牌阶段限1次，弃置1张牌然后摸1张牌"}]}
    rag_prompt.build_rag_context(hero)
    query, heroes = fake_retriever.search_calls[-1]
    assert heroes is None                 # 不带 hero 过滤 → 允许跨类召回
    assert "甲" in query and "技能A" in query
    assert "弃置" in query               # 机制词来自技能描述


def test_guide_rag_excludes_unrelated_hero_blocks(monkeypatch):
    """攻略跨类检索结果中的其他武将块（hero/分类）不得注入 prompt。"""
    class _PollutedRetriever:
        def hero_blocks(self, name):
            return [{"block_id": f"hero_{name}_skill_1", "text": f"{name} 技能",
                     "metadata": {"kind": "hero", "hero": name}}]

        def search(self, query, heroes=None, top_k=None, exclude_kinds=None):
            return [
                {"block_id": "faq_1", "text": "FAQ", "metadata": {"kind": "faq"}},
                {"block_id": "card_藤甲", "text": "藤甲效果", "metadata": {"kind": "card"}},
                {"block_id": "hero_丙_skill_1", "text": "丙技能",
                 "metadata": {"kind": "hero", "hero": "丙"}},
                {"block_id": "classification_丙", "text": "丙分类",
                 "metadata": {"kind": "classification", "hero": "丙"}},
            ]

    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _PollutedRetriever())
    hero = {"id": 1, "name": "甲", "skills": []}
    ctx = rag_prompt.build_rag_context(hero)
    assert "[faq_1]" in ctx
    assert "[card_藤甲]" in ctx          # 跨类卡牌块保留
    assert "[hero_丙_skill_1]" not in ctx
    assert "[classification_丙]" not in ctx


def test_format_rag_chunks_core_before_extra():
    """两段式预算：核心块优先于补充块，预算充足时两者都进。"""
    core = [{"block_id": "c1", "text": "核心块内容"}]
    extra = [{"block_id": "e1", "text": "补充块内容"}]
    ctx = rag_prompt._format_rag_chunks(core, extra, 10000)
    assert "[c1]" in ctx and "[e1]" in ctx
    assert ctx.index("[c1]") < ctx.index("[e1]")  # core 排在 extra 前


def test_guide_prompt_injects_core_rules_when_rag_disabled(monkeypatch):
    """无 RAG 时攻略 prompt 应注入基础规则参考区块。"""
    monkeypatch.setenv("RAG_ENABLED", "false")
    monkeypatch.setattr("src.scraper.ai.prompt_utils.load_core_rules",
                        lambda: "## 基础规则参考\n测试规则内容")
    hero = {"id": 1, "name": "甲", "skills": []}
    prompt = build_guide_prompt(hero)
    assert "基础规则参考" in prompt
    assert "测试规则内容" in prompt


def test_synergy_prompt_injects_core_rules_when_rag_disabled(monkeypatch):
    """无 RAG 时相性 prompt 应注入基础规则参考区块。"""
    monkeypatch.setenv("RAG_ENABLED", "false")
    monkeypatch.setattr("src.scraper.ai.prompt_utils.load_core_rules",
                        lambda: "## 基础规则参考\n测试规则内容")
    ha = {"id": 1, "name": "甲", "skills": []}
    hb = {"id": 2, "name": "乙", "skills": []}
    prompt = build_synergy_prompt(ha, hb)
    assert "基础规则参考" in prompt
    assert "测试规则内容" in prompt


def test_has_required_guide_fields():
    """攻略必填字段预检：key_points / description 缺一即失败，描述须达到最小长度。"""
    from src.scraper.ai.utils import has_required_guide_fields
    assert has_required_guide_fields({"key_points": [], "description": "测试描述" * 100}) is True
    assert has_required_guide_fields({"description": "测试描述" * 100}) is False
    assert has_required_guide_fields({"key_points": []}) is False
    assert has_required_guide_fields({"key_points": [], "description": "太短"}) is False


def test_has_required_synergy_fields():
    """相性必填字段预检：score / description 缺一即失败，描述须达到最小长度。"""
    from src.scraper.ai.utils import has_required_synergy_fields
    assert has_required_synergy_fields({"score": 5, "description": "测试描述" * 100}) is True
    assert has_required_synergy_fields({"description": "测试描述" * 100}) is False
    assert has_required_synergy_fields({"score": 5}) is False
    assert has_required_synergy_fields({"score": 5, "description": "太短"}) is False


# ---------------------------------------------------------------
# RAG 运行时降级：规则兜底不得弱于无 RAG 路径
# ---------------------------------------------------------------


def _stub_rule_sections(monkeypatch) -> None:
    monkeypatch.setenv("RAG_ENABLED", "true")
    monkeypatch.setattr("src.scraper.ai.prompt_utils.load_core_rules",
                        lambda: "## 基础规则参考\n测试规则内容")
    monkeypatch.setattr("src.scraper.ai.prompt_utils.load_card_system",
                        lambda: "## 卡牌体系参考\n牌名清单")


def _boom(*args, **kwargs):
    raise RuntimeError("index missing")


def test_guide_prompt_injects_core_rules_when_rag_degraded(fake_retriever, monkeypatch):
    """RAG 开启但运行时降级（检索异常，上下文为空）：注入核心规则摘要。

    卡牌体系段是核心规则摘要的子集——降级时只给卡牌体系段，模型拿到的规则
    反而比直接关掉 RAG 还少。
    """
    _stub_rule_sections(monkeypatch)
    monkeypatch.setattr(rag_prompt, "_get_retriever", _boom)
    prompt = build_guide_prompt({"id": 1, "name": "甲", "skills": []})
    assert "测试规则内容" in prompt
    assert "牌名清单" not in prompt


def test_synergy_prompt_injects_core_rules_when_rag_degraded(fake_retriever, monkeypatch):
    """相性链路同口径：RAG 降级时注入核心规则摘要而非仅卡牌体系段。"""
    _stub_rule_sections(monkeypatch)
    monkeypatch.setattr(rag_prompt, "_get_retriever", _boom)
    prompt = build_synergy_prompt({"id": 1, "name": "甲", "skills": []},
                                  {"id": 2, "name": "乙", "skills": []})
    assert "测试规则内容" in prompt
    assert "牌名清单" not in prompt


def test_guide_prompt_keeps_card_system_when_rag_context_present(fake_retriever, monkeypatch):
    """RAG 正常注入时口径不变：只给卡牌体系段，不叠加核心规则摘要。"""
    _stub_rule_sections(monkeypatch)
    prompt = build_guide_prompt({"id": 1, "name": "甲", "skills": []})
    assert "牌名清单" in prompt
    assert "测试规则内容" not in prompt


def test_synergy_prompt_keeps_card_system_when_rag_context_present(fake_retriever, monkeypatch):
    """相性链路同口径：RAG 正常注入时只给卡牌体系段。"""
    _stub_rule_sections(monkeypatch)
    prompt = build_synergy_prompt({"id": 1, "name": "甲", "skills": []},
                                  {"id": 2, "name": "乙", "skills": []})
    assert "牌名清单" in prompt
    assert "测试规则内容" not in prompt


# ---------------------------------------------------------------
# 跨类检索排除 hero/classification（本将块已由 hero_blocks 确定性提供）
# ---------------------------------------------------------------


def test_guide_rag_search_excludes_hero_scoped_kinds(fake_retriever):
    """其他武将的技能块/分类块必被归属过滤丢弃，留在候选里只会白占 top_k 槽位。"""
    hero = {"id": 1, "name": "甲", "skills": [{"name": "技能A"}]}
    rag_prompt.build_rag_context(hero)
    assert fake_retriever.exclude_calls == [("hero", "classification")]


def test_synergy_rag_search_excludes_hero_scoped_kinds(fake_retriever):
    ha = {"id": 1, "name": "甲", "skills": [{"name": "技能A"}]}
    hb = {"id": 2, "name": "乙", "skills": [{"name": "技能B"}]}
    rag_prompt.build_synergy_rag_context(ha, hb)
    assert fake_retriever.exclude_calls == [("hero", "classification")] * 2


# ---------------------------------------------------------------
# 语料落后于 heroes.json：旧文本技能块不得盖住最新技能
# ---------------------------------------------------------------


def _skill_block(hero: dict, skill: str, description: str, settlement: str = "") -> dict:
    """用生产归一化函数生成语料技能块——锁定 rag_prompt 对技能块文本行格式的依赖。"""
    from src.rag.indexer import _norm_hero
    raw = {"block_id": f"hero_{hero['id']}_skill_{skill}", "hero": hero["name"],
           "faction": "魏", "position": "攻击", "max_hp": 4, "max_hand": 4, "skill": skill,
           "timing": ["出牌阶段"], "trigger_condition": [], "target": ["自己"],
           "description": description, "settlement": settlement}
    bid, text, meta = _norm_hero([raw])[0]
    return {"block_id": bid, "text": text, "metadata": meta}


class _BlockRetriever:
    """hero_blocks 返回预置语料块；跨类检索无结果。"""

    def __init__(self, blocks: list[dict]):
        self._blocks = blocks

    def hero_blocks(self, name):
        return list(self._blocks)

    def search(self, query, heroes=None, top_k=None, exclude_kinds=None):
        return []


_SIMA = {"id": 48, "name": "司马懿",
         "skills": [{"name": "忍", "description": "每1点伤害摸1张牌", "settlement": "结算新"}]}


@pytest.mark.parametrize("old_desc, old_settle", [
    ("每2点伤害摸1张牌", "结算新"),   # 描述过期
    ("每1点伤害摸1张牌", "结算旧"),   # 结算过期
])
def test_stale_skill_block_dropped_and_full_description_kept(monkeypatch, old_desc, old_settle):
    """语料落后于 heroes.json：旧文本技能块不得注入，技能行回退完整描述。

    RAG 开启且语料块在上下文时技能行被指针化，模型只能看到语料里的旧描述；
    模板又规定语料优先——不剔除就会按旧版技能生成攻略。
    """
    monkeypatch.setenv("RAG_ENABLED", "true")
    stale = _skill_block(_SIMA, "忍", old_desc, old_settle)
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _BlockRetriever([stale]))
    assert "[hero_48_skill_忍]" not in rag_prompt.build_rag_context(_SIMA)
    prompt = build_guide_prompt(_SIMA)
    assert "- 忍: 每1点伤害摸1张牌 ｜结算：结算新" in prompt
    assert "完整描述见" not in prompt


def test_current_skill_block_kept_and_pointered(monkeypatch):
    """语料与 heroes.json 一致：技能块照常注入，技能行保持指针化省 token。"""
    monkeypatch.setenv("RAG_ENABLED", "true")
    current = _skill_block(_SIMA, "忍", "每1点伤害摸1张牌", "结算新")
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _BlockRetriever([current]))
    assert "[hero_48_skill_忍]" in rag_prompt.build_rag_context(_SIMA)
    prompt = build_guide_prompt(_SIMA)
    assert "- 忍:（完整描述见 [hero_48_skill_忍] 语料块）" in prompt


def test_removed_skill_block_dropped(monkeypatch):
    """heroes.json 已无此技能（被删/改名）时，语料残留的技能块同样不得注入。"""
    monkeypatch.setenv("RAG_ENABLED", "true")
    orphan = _skill_block(_SIMA, "旧技能", "旧技能描述")
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _BlockRetriever([orphan]))
    assert "[hero_48_skill_旧技能]" not in rag_prompt.build_rag_context(_SIMA)


def test_non_skill_blocks_not_affected_by_stale_check(monkeypatch):
    """落后判定只针对本将技能块：总览块、攻略块等不做文本比对，照常注入。"""
    monkeypatch.setenv("RAG_ENABLED", "true")
    blocks = [
        {"block_id": "hero_48_overview", "text": "【武将总览】司马懿",
         "metadata": {"kind": "hero", "hero": "司马懿"}},
        {"block_id": "guide_司马懿_1", "text": "【武将攻略】司马懿｜定位",
         "metadata": {"kind": "guide", "hero": "司马懿"}},
    ]
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _BlockRetriever(blocks))
    ctx = rag_prompt.build_rag_context(_SIMA)
    assert "[hero_48_overview]" in ctx and "[guide_司马懿_1]" in ctx


def test_synergy_rag_drops_stale_skill_block_of_either_hero(monkeypatch):
    """相性链路同口径：任一方技能块落后即剔除，另一方当前块照常注入。"""
    monkeypatch.setenv("RAG_ENABLED", "true")
    wang = {"id": 179, "name": "王元姬",
            "skills": [{"name": "躬执纺绩", "description": "当前描述"}]}
    blocks = [_skill_block(_SIMA, "忍", "旧描述"),
              _skill_block(wang, "躬执纺绩", "当前描述")]
    monkeypatch.setattr(rag_prompt, "_get_retriever", lambda: _BlockRetriever(blocks))
    ctx = rag_prompt.build_synergy_rag_context(_SIMA, wang)
    assert "[hero_48_skill_忍]" not in ctx
    assert "[hero_179_skill_躬执纺绩]" in ctx


def test_skill_lines_pointer_requires_exact_block_id():
    """指针判定按完整的 [块id] 匹配：技能名是另一技能名前缀时不得误判为已注入。"""
    from src.scraper.ai.prompt_utils import _skill_lines
    skills = [{"name": "忍", "description": "甲描述"}, {"name": "忍2", "description": "乙描述"}]
    rag = "## RAG 官方规则语料\n[hero_1_skill_忍2] 乙语料块"
    assert _skill_lines(skills, 1, rag, "  ") == [
        "  - 忍: 甲描述",
        "  - 忍2:（完整描述见 [hero_1_skill_忍2] 语料块）",
    ]
