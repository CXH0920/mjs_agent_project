# -*- coding: utf-8 -*-
"""检索器：混合检索 = 元数据硬过滤 + 向量相似度 + 关键词兜底"""
import logging
import sys
import threading
import time

from src.rag import config
from src.rag.indexer import load_all_blocks

logger = logging.getLogger(__name__)

# windowed 打包双击启动时 sys.stdout 为 None（踩坑6），守卫避免 import 即崩
if sys.stdout is not None:
    sys.stdout.reconfigure(encoding='utf-8')

# 向量索引连接的登记与「重建让路」。重建由子进程整目录删除旧索引，而 Windows 上
# 有进程占着索引里的文件就删不掉：检索路径打开的客户端都登记在此，重建前统一关闭。
# 查询与释放共用一把锁——查询进行中不被关连接；释放后到恢复前不再建连。
_INDEX_LOCK = threading.RLock()
_INDEX_CLIENTS: list = []   # 检索路径打开、尚未关闭的 chroma 客户端
_INDEX_REBUILDING = False   # 重建进行中：检索暂停（rag_prompt 降级为无 RAG）
_INDEX_EPOCH = 0            # 每次释放 +1：此前拿到的集合随旧索引目录一起作废

# 规则高频状态/术语词（关键词兜底用）
KEYWORDS = [
    '封禁', '强命', '贯穿', '连环', '流血', '中毒', '重伤', '濒死', '阵亡', '登场',
    '击杀', '杀伤', '应战', '受伤', '卜卦', '出杀次数', '手牌上限', '装备上限', '体力上限',
    '转化', '削弱', '增强', '结盟', '余音', '元气', '销毁', '烧毁', '弃置', '交给',
    '获得', '打出', '添加', '复制', '摸牌阶段', '出牌阶段', '弃牌阶段', '回合开始', '回合结束',
    '距离', '攻击范围', '专属牌', '专属战法牌', '传国玉玺', '藤甲', '诸葛连弩', '八卦盾',
    '玄武盾', '银狮盔', '云锦袍', '凤羽盔', '亮银枪', '方天画戟', '青龙偃月刀', '开山斧',
    '武圣义绝', '无双飞将', '背水一战', '诈降焚舟', '乐不思蜀', '空城计', '借尸还魂',
]


def build_search_where(heroes=None, exclude_kinds=None):
    """构造 Chroma where：默认只召当前版本块（is_current），可叠加武将硬过滤
    与语料类型排除（exclude_kinds）。"""
    conds: list[dict] = [{'is_current': 'true'}]
    if heroes:
        conds.append({'hero': {'$in': list(heroes)}})
    if exclude_kinds:
        conds.append({'kind': {'$nin': list(exclude_kinds)}})
    return conds[0] if len(conds) == 1 else {'$and': conds}


def _trace_append(trace, item, dropped):
    """向 trace 追加一条候选去向记录（trace 为 None 时零开销）。"""
    if trace is None:
        return
    meta = item.get('metadata') or {}
    trace.append({
        'block_id': item.get('block_id', ''),
        'kind': meta.get('kind', ''),
        'hero': meta.get('hero', ''),
        'score': round(float(item.get('score', 0.0)), 4),
        'source': item.get('source', ''),
        'rrf': round(float(item.get('rrf', 0.0)), 5),
        'is_current': meta.get('is_current', 'true'),
        'as_of': meta.get('as_of', ''),
        'dropped': dropped,
        'text': item.get('text') or '',  # 诊断表据此显示每条候选的正文
    })


class Retriever:
    def __init__(self):
        self._client = None
        self._collection = None
        self._epoch = _INDEX_EPOCH    # 构造时的连接世代：变了说明手里的集合已随旧索引作废
        self._model = None
        self._blocks = None          # 内存块索引（关键词兜底用）
        self._id2meta = None
        self._id2text = None         # block_id -> 文本（避免线性遍历）
        self._hero_index = None      # 武将/牌名 -> 块列表（hero_blocks 倒排）
        self._keyword_index = None   # KEYWORDS 词 -> 含词块 id 列表（惰性构建）
        self._load_t = 0.0

    # ---- 懒加载 ----
    @property
    def collection(self):
        with _INDEX_LOCK:
            if self._epoch != _INDEX_EPOCH:
                # 连接被释放过（重建向量索引前）：手里的集合指向已删除的旧索引
                self._collection, self._epoch = None, _INDEX_EPOCH
            if _INDEX_REBUILDING:
                raise RuntimeError('向量索引正在重建，重建结束前暂停检索（通常 2 到 3 分钟）')
            if self._collection is None:
                # 构建标记在 = 上次写入阶段被中断，库里的条数不可信：与指纹错配同样
                # 宁可拒绝服务，由 rag_prompt 降级为无 RAG
                from src.rag.index_build_marker import building_since
                since = building_since()
                if since:
                    raise RuntimeError(
                        f'向量索引重建未完成（自 {since} 起中断），已停止检索；'
                        '请在「知识库维护」重建向量索引')
                import chromadb
                client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
                _INDEX_CLIENTS.append(client)
                coll = client.get_collection('mjs_rag_v1')
                # 建连即校验编码器指纹：索引向量与查询向量必须同源，换编码器后
                # 旧索引的相似度全盘失真且无自曝——宁可拒绝服务也不静默错配
                # （04 审查 P2；错误经诊断抽屉呈现，AI 生成路径降级为无 RAG）
                stored_fp = (coll.metadata or {}).get('encoder_fingerprint')
                if not stored_fp:
                    raise RuntimeError(
                        '索引 mjs_rag_v1 缺少编码器指纹（旧版本构建），'
                        '请运行 python -m src.rag.indexer 重建')
                from src.rag.embedder import encoder_fingerprint
                current_fp = encoder_fingerprint()
                if stored_fp != current_fp:
                    raise RuntimeError(
                        f'索引 mjs_rag_v1 编码器指纹不匹配：索引构建时 {stored_fp}，'
                        f'当前编码器 {current_fp}；请运行 python -m src.rag.indexer 重建')
                self._collection = coll
            return self._collection

    @property
    def model(self):
        if self._model is None:
            from src.rag.embedder import get_embedder
            # GUI 进程经 rag_prompt 也会加载编码器，进度走 logger 而非 print
            logger.info('编码器加载（backend=%s）...', config.EMBEDDING_BACKEND)
            t0 = time.time()
            self._model = get_embedder()
            logger.info('模型就绪，耗时 %.1fs', time.time()-t0)
        return self._model

    @property
    def blocks(self):
        if self._blocks is None:
            logger.info('语料加载内存块索引（关键词兜底）...')
            t0 = time.time()
            self._set_blocks(load_all_blocks())
            self._load_t = time.time() - t0
            logger.info('语料加载 %d 块，耗时 %.1fs', len(self._blocks), self._load_t)
        return self._blocks

    def _set_blocks(self, blocks) -> None:
        """注入语料块并重建内存索引；生产由懒加载调用，测试用它注入内存语料。"""
        self._blocks = blocks
        self._id2meta = {bid: meta for bid, _, meta in blocks}
        self._id2text = {bid: text for bid, text, _ in blocks}
        hero_index = {}
        for block in blocks:
            meta = block[2]
            for key in ('hero', 'name'):
                name = meta.get(key)
                if name:
                    hero_index.setdefault(name, []).append(block)
        self._hero_index = hero_index

    # ---- 查询 ----
    def _vector_search(self, query, where=None, n=30):
        q = self.model.encode(
            config.EMBEDDING_QUERY_INSTRUCTION + query,
            normalize_embeddings=True)
        with _INDEX_LOCK:  # 与「重建前释放连接」互斥：查询跑完才关连接，释放后不再查询
            res = self.collection.query(query_embeddings=[q.tolist()],
                                        n_results=n, where=where,
                                        include=['metadatas', 'documents', 'distances'])
        out = []
        if res and res['ids'] and res['ids'][0]:
            for bid, doc, dist, meta in zip(res['ids'][0], res['documents'][0],
                                            res['distances'][0], res['metadatas'][0], strict=False):
                out.append({'block_id': bid, 'text': doc, 'metadata': meta,
                            'score': float(1.0 - dist), 'source': 'vector'})
        return out

    def _build_keyword_index(self):
        """KEYWORDS 静态词 → 含该词的块 id 倒排（惰性构建一次，#24）。"""
        if self._keyword_index is None:
            index = {term: [] for term in KEYWORDS}
            for bid, text, _meta in self.blocks:
                for term in KEYWORDS:
                    if term in text:
                        index[term].append(bid)
            self._keyword_index = index
        return self._keyword_index

    def _keyword_hits(self, query):
        """在全部块文本中做子串命中，返回 {block_id: 命中加分}。

        静态 KEYWORDS 走倒排索引；查询相关的名称（数量少）保持线性扫描，
        避免每次查询全量遍历所有块（#24）。
        """
        q_lower = query.lower()
        terms = [t for t in KEYWORDS if t in q_lower]
        names = set()
        for bid, _, meta in self.blocks:
            for k in ('hero', 'skill', 'card', 'name', 'term'):
                v = meta.get(k)
                if v and len(v) >= 2 and v in q_lower:
                    names.add(v)
        hits = {}
        if terms:
            index = self._build_keyword_index()
            for term in terms:
                for bid in index.get(term, ()):
                    hits[bid] = hits.get(bid, 0) + 1
        if names:
            for bid, text, _meta in self.blocks:
                hit = sum(1 for name in names if name in text)
                if hit:
                    hits[bid] = hits.get(bid, 0) + hit
        if not hits:
            return hits
        return {bid: count * config.KEYWORD_BONUS for bid, count in hits.items()}

    def search(self, query, heroes=None, top_k=None, trace=None, exclude_kinds=None):
        """混合检索：向量 + 关键词经 RRF 排名融合，再按类型配额取 top_k。
        heroes: 指定武将名列表（元数据硬过滤，保证召回）。
        exclude_kinds: 不参与召回的语料类型——已由其他途径确定性拿到、注定被
        调用方丢弃的类型，留在候选里只会白占 top_k 槽位。
        trace: 传入 list 时逐条记录候选去向（dropped=None 为最终保留，
        其余为丢弃原因：below_threshold/not_current/hero_filter/
        max_keyword_only/kind_quota），供 --explain 与检索诊断抽屉使用。"""
        top_k = top_k or config.TOP_K
        where = build_search_where(heroes, exclude_kinds)
        vec = []
        for v in self._vector_search(query, where=where, n=max(top_k * 2, 30)):
            if v['score'] >= config.MIN_VECTOR_SCORE:
                vec.append(v)
            else:
                _trace_append(trace, v, 'below_threshold')
        kw = self._keyword_hits(query)
        if exclude_kinds:
            # 关键词兜底走内存索引绕过了向量侧 where，排除类型须在此同步剔除
            kw = {bid: bonus for bid, bonus in kw.items()
                  if self._meta_of(bid).get('kind') not in exclude_kinds}

        # RRF：向量与关键词各自按分数降序排名，融合分 = 1/(RRF_K + rank)
        merged = {}
        for r, item in enumerate(sorted(vec, key=lambda x: x['score'], reverse=True), start=1):
            merged[item['block_id']] = dict(item, rrf=1.0 / (config.RRF_K + r), source='vector')
        for r, (bid, bonus) in enumerate(sorted(kw.items(), key=lambda x: x[1], reverse=True), start=1):
            item = merged.get(bid)
            if item is None:
                item = {'block_id': bid, 'text': self._text_of(bid),
                        'metadata': self._meta_of(bid), 'score': bonus, 'source': 'keyword'}
                merged[bid] = item
            item['rrf'] = item.get('rrf', 0.0) + 1.0 / (config.RRF_K + r)
            if item['source'] == 'vector':
                item['source'] = 'vector+kw'

        # 关键词兜底走内存索引，绕过了向量侧 where 过滤；融合后统一补齐
        # heroes 硬过滤（与 build_search_where 的 $in 语义一致）与 is_current 剔除
        hero_filter = set(heroes) if heroes else None
        kept = {}
        for bid, item in merged.items():
            if item.get('metadata', {}).get('is_current', 'true') == 'false':
                _trace_append(trace, item, 'not_current')
            elif hero_filter is not None and item.get('metadata', {}).get('hero') not in hero_filter:
                _trace_append(trace, item, 'hero_filter')
            else:
                kept[bid] = item
        merged = kept

        # 纯关键词块数量上限（RRF 单边分天然靠后，仅防数量失控）
        kw_only = sorted((it for it in merged.values() if it['source'] == 'keyword'),
                         key=lambda x: x['rrf'], reverse=True)
        for it in kw_only[config.MAX_KEYWORD_ONLY:]:
            _trace_append(trace, it, 'max_keyword_only')
            del merged[it['block_id']]

        ranked = sorted(merged.values(), key=lambda x: x['rrf'], reverse=True)
        return self._apply_kind_quota(ranked, top_k, trace=trace)

    def _apply_kind_quota(self, items, top_k, trace=None):
        """按语料类型配额挑选：每类最多 KIND_MAX 个，总数不超过 top_k。"""
        counts = {}
        out = []
        for it in items:
            kind = it.get('metadata', {}).get('kind', 'hero')
            if counts.get(kind, 0) >= config.KIND_MAX.get(kind, 1):
                _trace_append(trace, it, 'kind_quota')
                continue
            counts[kind] = counts.get(kind, 0) + 1
            out.append(it)
            _trace_append(trace, it, None)
            if len(out) >= top_k:
                break
        return out

    def hero_blocks(self, hero):
        """返回某武将的全部当前版本语料块（攻略/相性用，保证人物召回完整）。

        is_current=false 的过时块不返回，与 search 的默认口径一致——此前不过滤，
        时间轴判定的过时攻略块会经此路径绕过版本过滤注入 prompt。"""
        self.blocks  # 确保懒加载（调用方可能先于 search 调用本方法）
        return [{'block_id': bid, 'text': text, 'metadata': meta, 'source': 'hero'}
                for bid, text, meta in (self._hero_index.get(hero) or [])
                if meta.get('is_current', 'true') != 'false']

    def _text_of(self, bid):
        self.blocks  # 确保懒加载
        return (self._id2text or {}).get(bid, '')

    def _meta_of(self, bid):
        self.blocks  # 确保懒加载
        return (self._id2meta or {}).get(bid, {})


def release_index_client() -> None:
    """重建向量索引前调用：关闭本进程打开的全部索引连接（Windows 上占着文件，子进程
    才删得掉目录），并暂停检索直到 resume_index_client()。进行中的查询先跑完再关。"""
    global _INDEX_REBUILDING, _INDEX_EPOCH
    with _INDEX_LOCK:
        _INDEX_REBUILDING = True
        _INDEX_EPOCH += 1
        clients = _INDEX_CLIENTS[:]
        _INDEX_CLIENTS.clear()
    for client in clients:
        try:
            client.close()
        except Exception as error:  # noqa: BLE001 — 关不掉不拦重建，索引器删目录失败会如实报原因
            logger.warning("关闭向量索引连接失败: %s", error)


def resume_index_client() -> bool:
    """重建任务收尾（无论成败）调用：撤销让路，下次检索重新打开（成功后即新索引）。
    返回是否确有让路被撤回——没让过路就不必作废检索器实例。"""
    global _INDEX_REBUILDING
    with _INDEX_LOCK:
        resumed, _INDEX_REBUILDING = _INDEX_REBUILDING, False
    return resumed


if __name__ == '__main__':
    import argparse
    p = argparse.ArgumentParser(description='检索测试（不调用 LLM）')
    p.add_argument('--query', required=True)
    p.add_argument('--hero', action='append', default=None)
    p.add_argument('--top-k', type=int, default=config.TOP_K)
    p.add_argument('--explain', action='store_true',
                   help='输出每条候选的丢弃原因（检索诊断）')
    args = p.parse_args()
    t0 = time.time()
    print(f'[检索] {args.query}  过滤: {args.hero}   top_k={args.top_k}')
    r = Retriever()
    trace = [] if args.explain else None
    res = r.search(args.query, heroes=args.hero, top_k=args.top_k, trace=trace)
    print(f'[结果] 召回 {len(res)} 块，耗时 {time.time()-t0:.1f}s')
    print('-' * 60)
    for it in res:
        print(f'[{it["score"]:.3f}] {it["block_id"]} ({it["source"]})')
        print('   ', it['text'][:120].replace('\n', ' / '))
    print('-' * 60)
    if trace is not None:
        print(f'[候选去向] 共 {len(trace)} 条（含丢弃）')
        for t in trace:
            reason = t['dropped'] if t['dropped'] else '保留'
            print(f'  {t["block_id"]:44s} {t["kind"]:14s} score={t["score"]:.3f} '
                  f'rrf={t["rrf"]:.5f} {t["source"]:11s} → {reason}')
        kept = sum(1 for t in trace if t['dropped'] is None)
        print(f'[说明] 保留 {kept} 条，丢弃 {len(trace) - kept} 条')
    print(f'[完成] 总耗时 {time.time()-t0:.1f}s')