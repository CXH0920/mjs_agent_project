# -*- coding: utf-8 -*-
"""索引器：读取 docs/*.json 语料 → 规范化文本块 → 本地 bge 向量化 → 写入 ChromaDB（项目内持久化）

带分阶段进度与耗时摘要，便于观察执行情况。
"""
import json
import logging
import shutil
import sys
import time

from src.data.hero_timeline import CORPUS_BASE_DATE
from src.rag import config, index_build_marker
from tqdm import tqdm

logger = logging.getLogger(__name__)

# Windows CLI 重定向输出默认 GBK，统一为 UTF-8；windowed 打包下 stdout 为 None，
# 而 GUI 进程经 retriever → load_all_blocks 也会导入本模块，须守卫避免导入即崩
if sys.stdout is not None:
    sys.stdout.reconfigure(encoding='utf-8')

DOCS_DIR = config.CORPUS_DIR


# ---------------------------------------------------------------
# 各语料 json 的规范化函数：返回 list[(block_id, text, metadata)]
# ---------------------------------------------------------------

def _norm_hero(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        kind = b.get('block_type', 'skill')
        hero = b.get('hero', '')
        meta = {'block_id': bid, 'kind': 'hero', 'hero': hero,
                'faction': b.get('faction', ''), 'position': b.get('position', ''),
                'gender': str(b.get('gender', '')), 'max_hp': str(b.get('max_hp', ''))}
        if kind == 'overview':
            text = f'【武将总览】{b.get("description", "")}'
        else:
            text = (f'【武将技能】{hero}｜{b.get("faction", "")}｜{b.get("position", "")}\n'
                    f'技能：{b.get("skill", "")}\n'
                    f'时机：{"、".join(b.get("timing", []))}\n'
                    f'触发条件：{"；".join(b.get("trigger_condition", []))}\n'
                    f'影响对象：{"、".join(b.get("target", []))}\n'
                    f'描述：{b.get("description", "")}\n'
                    f'结算：{b.get("settlement", "")}\n'
                    f'结算边界：{"；".join(b.get("special_rules", []))}')
            meta['skill'] = b.get('skill', '')
        out.append((bid, text.strip(), meta))
    return out


def _norm_card(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        name = bid.split('_', 2)[-1] if '_' in bid else ''
        text = (f'【卡牌】{name}（{b.get("card_type", "")}）x{b.get("card_amount", "")}\n'
                f'时机：{"、".join(b.get("timing", []))}\n'
                f'触发条件：{"；".join(b.get("trigger_condition", []))}\n'
                f'效果：{b.get("effect", "")}\n'
                f'细则：{b.get("effect_detail", "")}')
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'card', 'card': name,
                                        'card_type': b.get('card_type', '')}))
    return out


def _norm_rule(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = f'【规则】{b.get("title", "")}\n{b.get("content", "")}'
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'rule'}))
    return out


def _norm_term(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = f'【术语】{b.get("term", "")}\n{b.get("definition", "")}'
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'term', 'term': b.get('term', '')}))
    return out


def _norm_faq(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = f'【FAQ裁定】{b.get("ruling", "")}\n来源：{b.get("source", "")}'
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'faq', 'faq_no': b.get('faq_no', '')}))
    return out


def _norm_special(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        cat = b.get('category', '')
        name = b.get('name', '')
        parts = [f'【特殊机制】{cat}：{name}']
        for key in ('card_type', 'effect', 'function', 'description', 'stackable'):
            if b.get(key):
                parts.append(f'{key}：{b[key]}')
        out.append((bid, '\n'.join(parts).strip(),
                    {'block_id': bid, 'kind': 'special', 'category': cat, 'name': name}))
    return out


def _norm_cardpt(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = (f'【点数花色】{b.get("card", "")} x{b.get("count", "")}\n'
                f'花色：{b.get("suits", "")}  点数：{b.get("points", "")}\n'
                f'{b.get("attribute_judge", "")}')
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'cardpt', 'card': b.get('card', '')}))
    return out


def _norm_equip(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = (f'【装备】{b.get("card", "")}（{b.get("equip_subtype", "")}）\n'
                f'效果：{b.get("effect", "")}')
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'equip', 'card': b.get('card', '')}))
    return out


def _norm_modify(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        text = (f'【加强削弱】{b.get("card_name", "")}（{b.get("card_type", "")}）\n'
                f'基础：{b.get("base_effect", "")}\n'
                f'加强：{b.get("strengthen_effect", "")}\n'
                f'削弱：{b.get("weaken_effect", "")}\n'
                f'结算：{b.get("settlement_detail", "")}')
        out.append((bid, text.strip(), {'block_id': bid, 'kind': 'modify', 'card': b.get('card_name', '')}))
    return out




def _norm_classification(blocks):
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        hero = b.get('hero', '')
        text = ('【武将分类】' + hero + '：' + b.get('categories_text', '') + '\n'
                '官方定位：' + b.get('position', '') + '\n' + b.get('reason', ''))
        out.append((bid, text.strip(),
                    {'block_id': bid, 'kind': 'classification', 'hero': hero}))
    return out


def _norm_combo(blocks):
    """组合语料：不贴单值 hero（设计点A，避免 post-filter 丢一侧武将），但贴 heroes 列表
    [hero_a, hero_b] 供 post-filter 按武将过滤（根治 text 提'类XX'的跨武将噪声）。武将名入 text 供向量召回。"""
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        parts = [f'【组合】{b.get("hero_a", "")} + {b.get("hero_b", "")}']
        if b.get('highlight'):
            parts.append(f'亮点：{b["highlight"]}')
        if b.get('mechanism'):
            parts.append(b['mechanism'])
        if b.get('song'):
            parts.append(f'（{b["song"]}）')
        text = '\n'.join(parts)
        meta = {'block_id': bid, 'kind': 'combo',
                'heroes': [b.get('hero_a', ''), b.get('hero_b', '')]}
        if b.get('bv'):
            meta['bv'] = b['bv']
        if b.get('source_md'):
            meta['source_md'] = b['source_md']
        out.append((bid, text.strip(), meta))
    return out


def _norm_guide(blocks):
    """武将攻略语料：贴 hero（设计点A，保证生成该武将时必召回）。"""
    out = []
    for b in blocks:
        bid = b.get('block_id', '')
        hero = b.get('hero', '')
        text = f'【武将攻略】{hero}｜{b.get("section", "")}\n{b.get("text", "")}'
        meta = {'block_id': bid, 'kind': 'guide', 'hero': hero}
        out.append((bid, text.strip(), meta))
    return out

CORPUS_FILES = [
    ('武将RAG语料.json', _norm_hero),
    ('卡牌RAG语料.json', _norm_card),
    ('元规则RAG语料-章节块.json', _norm_rule),
    ('术语表.json', _norm_term),
    ('FAQ裁定块.json', _norm_faq),
    ('特殊机制语料.json', _norm_special),
    ('卡牌点数花色语料.json', _norm_cardpt),
    ('装备属性语料.json', _norm_equip),
        ('加强削弱语料.json', _norm_modify),
    ('武将分类语料.json', _norm_classification),
    ('组合RAG语料.json', _norm_combo),
    ('武将攻略RAG语料.json', _norm_guide),
]


def load_all_blocks():
    """读取全部语料 json，返回 list[(block_id, text, metadata)]。

    统一注入版本元数据 is_current/as_of（检索层默认只召当前版本）：
    各 _norm_* 与源数据 1:1 保序，zip 后按源块字段回填，缺失回退默认值。
    """
    all_blocks = []
    for fname, norm in CORPUS_FILES:
        path = DOCS_DIR / fname
        if not path.exists():
            # GUI 检索路径经 retriever 也会调用本函数，缺语料须进日志系统
            logger.warning('缺少语料文件 %s，跳过', fname)
            continue
        data = json.loads(path.read_text(encoding='utf-8'))
        blocks = norm(data)
        if len(blocks) != len(data):
            raise ValueError(f'{fname} 规范化块数与源数据不一致: {len(blocks)} != {len(data)}')
        for (bid, text, meta), raw in zip(blocks, data, strict=False):
            meta.setdefault('is_current', str(raw.get('is_current', 'true')))
            meta.setdefault('as_of', str(raw.get('as_of', CORPUS_BASE_DATE)))
            all_blocks.append((bid, text, meta))
    return all_blocks


def build_index(rebuild=True):
    """全量/增量写入 ChromaDB。返回 (总块数, 集合名)。"""
    t0 = time.time()
    print('=' * 60)
    print('构建 RAG 向量索引')
    print('=' * 60)

    # 1/4 加载语料
    t1 = time.time()
    print('[1/4] 加载语料 ...')
    all_blocks = load_all_blocks()
    if not all_blocks:
        print('❌ 无语料可索引'); return 0, ''
    print(f'      ✅ 加载 {len(all_blocks)} 块，耗时 {time.time()-t1:.1f}s')

    # 语料块 id 唯一性校验（重复会导致 Chroma 覆盖/写入失败）
    seen_ids = set()
    dup = set()
    for bid, _, _ in all_blocks:
        if bid in seen_ids:
            dup.add(bid)
        seen_ids.add(bid)
    if dup:
        raise ValueError(f'语料块 id 重复：{sorted(dup)[:10]}')

    # 2/4 加载编码器（onnx 默认 / st 回滚档，统一经 embedder 抽象）
    t2 = time.time()
    print(f'[2/4] 加载向量编码器：backend={config.EMBEDDING_BACKEND}')
    from src.rag.embedder import get_embedder
    model = get_embedder()
    print(f'      ✅ 模型就绪，耗时 {time.time()-t2:.1f}s')
    logger.info('模型就绪，耗时 %.1fs', time.time()-t2)

    # 3/4 向量化
    t3 = time.time()
    print(f'[3/4] 向量化 {len(all_blocks)} 块（batch=32）...')
    docs = [b[1] for b in all_blocks]
    embs = model.encode(docs, batch_size=32, normalize_embeddings=True,
                        show_progress_bar=True)
    print(f'      ✅ 向量化完成，耗时 {time.time()-t3:.1f}s')

    # 4/4 写入 Chroma
    print(f'[4/4] 写入向量库 → {config.CHROMA_DIR}')
    import chromadb
    from src.rag.embedder import encoder_fingerprint
    coll_name = 'mjs_rag_v1'
    fingerprint = encoder_fingerprint()
    if rebuild:
        # 标记先于任何写入动作：此后直到条数核对通过，中断（失败/取消/被杀）
        # 都会留下不完整索引，新鲜度与检索据标记报「未完成」并拒绝服务
        index_build_marker.mark_building()
        # 索引完全可由语料重建；整目录删除顺带清掉历次 delete_collection 留下的
        # 孤立段目录（实测 21 组 / 80.9MB 里绝大部分是残留）。删不掉（文件被
        # 占用/锁）会让重建建立在残留旧向量上，必须中止而不是静默继续
        if config.CHROMA_DIR.exists():
            try:
                shutil.rmtree(config.CHROMA_DIR)
            except OSError as error:
                raise RuntimeError(
                    f'旧索引目录 {config.CHROMA_DIR} 删除失败，'
                    f'请关闭占用该目录的程序后重试: {error}'
                ) from error
    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    coll = client.get_or_create_collection(
        coll_name, metadata={'hnsw:space': 'cosine', 'description': '名将杀 RAG 语料',
                             'encoder_fingerprint': fingerprint})
    if not rebuild:
        # 增量同步前校验集合指纹：跨编码器的 add/update 只会把异源向量越混越深，
        # 缺章的旧库同样不可增量——两者都必须先全量重建（04 审查 P2）
        stored_fp = (coll.metadata or {}).get('encoder_fingerprint')
        if not stored_fp:
            raise RuntimeError(
                f'索引 {coll_name} 缺少编码器指纹（旧版本构建），不能增量同步；'
                f'请去掉 --no-rebuild 全量重建（python -m src.rag.indexer）')
        if stored_fp != fingerprint:
            raise RuntimeError(
                f'索引 {coll_name} 编码器指纹不匹配：索引为 {stored_fp}，'
                f'当前为 {fingerprint}；跨编码器不能增量同步，'
                f'请全量重建（python -m src.rag.indexer）')
        index_build_marker.mark_building()  # 增量同步同样分批写入，中断即不完整
    ids = [b[0] for b in all_blocks]
    metas = [b[2] for b in all_blocks]
    BATCH = 200
    if not rebuild:
        # 增量：集合同步（新增 add / 交集 update / 过期 delete），保留 collection 结构与 HNSW 索引
        existing = set(coll.get(include=[])['ids'])
        new_ids = set(ids)
        stale = sorted(existing - new_ids)
        if stale:
            coll.delete(ids=stale)
            print(f'      [删除过期块 {len(stale)} 个]')
        to_add = [i for i, b in enumerate(ids) if b not in existing]
        if to_add:
            for i in tqdm(range(0, len(to_add), BATCH), desc='新增', unit='批', file=sys.stdout):
                idx = to_add[i:i+BATCH]
                coll.add(ids=[ids[j] for j in idx], documents=[docs[j] for j in idx],
                         metadatas=[metas[j] for j in idx], embeddings=[embs[j].tolist() for j in idx])
            print(f'      [新增 {len(to_add)} 块]')
        to_update = [i for i, b in enumerate(ids) if b in existing]
        if to_update:
            for i in tqdm(range(0, len(to_update), BATCH), desc='更新', unit='批', file=sys.stdout):
                idx = to_update[i:i+BATCH]
                coll.update(ids=[ids[j] for j in idx], documents=[docs[j] for j in idx],
                            metadatas=[metas[j] for j in idx], embeddings=[embs[j].tolist() for j in idx])
            print(f'      [更新 {len(to_update)} 块]')
    else:
        # 整目录删除后新建的库必为空，无需再清残留向量
        for i in tqdm(range(0, len(ids), BATCH), desc='写入', unit='批', file=sys.stdout):
            coll.add(ids=ids[i:i+BATCH], documents=docs[i:i+BATCH],
                     metadatas=metas[i:i+BATCH], embeddings=embs[i:i+BATCH].tolist())

    total = time.time() - t0
    # 写后条数一致性校验：逐批 add/update 中途崩溃会留下"能查但少一半"的索引，
    # 检索层照常服务、正确性不自曝——总数核对通过才算构建成功
    stored = coll.count()
    if stored != len(ids):
        raise RuntimeError(
            f'索引 {coll_name} 条数不一致：语料 {len(ids)} 块，库中 {stored} 块（疑似写入中断）'
        )
    index_build_marker.clear_building()
    print('-' * 60)
    print(f'✅ 索引构建完成：集合 {coll_name}，{stored} 块，总耗时 {total:.1f}s')
    print(f'   编码器指纹：{fingerprint}')
    logger.info('索引构建完成：%s %d 块，指纹 %s，总耗时 %.1fs',
                coll_name, stored, fingerprint, total)
    print(f'   向量库位置：{config.CHROMA_DIR}')
    print('=' * 60)
    return stored, coll_name


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser(description='构建 RAG 向量索引')
    p.add_argument('--no-rebuild', action='store_true', help='增量同步（默认全量重建）')
    args = p.parse_args()
    from src.config.logging_config import setup_logging
    setup_logging()
    from src.config.task_ledger import record_task
    started = time.monotonic()
    try:
        n, name = build_index(rebuild=not args.no_rebuild)
    except Exception:
        logger.error('索引构建失败', exc_info=True)
        record_task('rag_index', ok=False, exit_code=1,
                    duration_s=time.monotonic() - started, reason='构建异常')
        sys.exit(1)
    record_task('rag_index', ok=n > 0, exit_code=0 if n else 1, total=n,
                duration_s=time.monotonic() - started,
                reason='' if n else '索引块数为 0')
    if n == 0:
        sys.exit(1)