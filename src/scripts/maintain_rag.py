# -*- coding: utf-8 -*-
"""
RAG 语料维护调度主脚本（maintain_rag.py）
==========================================
用途：修改完 T0 级权威文档（data/ 源数据 + docs/元规则整理-完整版.md）后，
      一键按依赖顺序重跑相关 build 脚本，维护 docs/ 下全部 RAG 语料。

用法：
    python -m src.scripts.maintain_rag            # 增量：只重跑源文件有变更的语料
    python -m src.scripts.maintain_rag --force    # 强制重跑全部语料
    python -m src.scripts.maintain_rag --check    # 只检测变更，不执行
    python -m src.scripts.maintain_rag --only 武将 # 只跑名称包含"武将"的任务
    python -m src.scripts.maintain_rag --keep-going # 单个失败后继续执行其余任务

结束信号（调用方据此区分结局：合入脚本、周更脚本、知识库维护页）：
    0 成功；1 有任务失败（或 --strict-audit 中止）；2 语料成功但索引重建失败。

依赖：仅 Python 标准库；需在项目根目录运行（与 data/ docs/ src/ 同级）。
"""
import argparse
import hashlib
import json
import os
import subprocess
import sys
import time

from src.business.rag.task_defs import TASKS
from src.config.env import PROJECT_ROOT as ROOT
from src.scripts import audit_rule_doc, rag_audit
from src.scripts.rag_script_io import get_script_logger, install_crash_logger

logger = get_script_logger("maintain_rag")

STATE_FILE = os.path.join(ROOT, '.rag_state.json')
DOCS_DIR = os.path.join(ROOT, 'data', 'rag_corpus')

# ---------------------------------------------------------------------------
# 工具函数
# ---------------------------------------------------------------------------

def file_fingerprint(path):
    """返回 (md5, size, mtime) 作为文件变更指纹；目录源则聚合内部全部文件指纹。"""
    full = os.path.join(ROOT, path)
    if not os.path.exists(full):
        return None
    if os.path.isdir(full):
        # 目录源（如 raw_guides/jinxia/guides/）：不能直接 open()，Windows 上会
        # PermissionError；改为聚合内部全部文件的相对路径+内容 md5，任一文件增删改都会变。
        h = hashlib.md5()
        rels = sorted(
            os.path.relpath(os.path.join(dp, fn), full)
            for dp, _dirs, fns in os.walk(full)
            for fn in fns
        )
        for rel in rels:
            path = os.path.join(full, rel)
            try:
                with open(path, 'rb') as f:
                    data = f.read()
            except OSError as error:
                # 竞态消失/断链/文件锁等只跳过该文件，不让整个维护流程终止；
                # 指纹因此改变，下次增量会重跑该任务，方向安全
                print(f'  ⚠️ 指纹计算跳过不可读文件 {path}: {error}')
                continue
            h.update(rel.replace('\\', '/').encode('utf-8'))
            h.update(hashlib.md5(data).digest())
        return {'dir_md5': h.hexdigest()}
    with open(full, 'rb') as f:
        digest = hashlib.md5(f.read()).hexdigest()
    st = os.stat(full)
    return {'md5': digest, 'size': st.st_size, 'mtime': st.st_mtime}


def load_state():
    if os.path.exists(STATE_FILE):
        try:
            with open(STATE_FILE, encoding='utf-8') as f:
                return json.load(f)
        except Exception as error:
            logger.warning("状态文件 %s 读取失败，已按空状态重跑全部任务: %s",
                           STATE_FILE, error, exc_info=True)
            print('  ⚠️ 状态文件损坏，已按空状态重跑全部任务（详情见 logs/rag/maintain_rag.log）')
            return {}
    return {}


def save_state(state):
    with open(STATE_FILE, 'w', encoding='utf-8', newline='\n') as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def task_changed(task, state):
    """判断任务是否需要执行：任一依赖源或脚本自身发生变化。"""
    check_paths = list(task['sources']) + ['src/scripts/' + task['script']]
    for p in check_paths:
        fp = file_fingerprint(p)
        old = state.get('files', {}).get(p)
        if fp != old:
            return True, p
    return False, None


def update_state_fingerprints(plan, failed, force, state):
    """执行后更新 state 指纹：失败任务及其依赖路径一律保持旧指纹。

    成功任务不得覆盖失败任务依赖的共享源指纹，否则失败任务的变更被"洗掉"后
    会被增量永久跳过，坏语料一直驻留。--force 视为已处理，失败任务也记录。
    """
    failed_paths = set()
    for task, _ in plan:
        if task['name'] in failed and not force:
            failed_paths.update(task['sources'])
            failed_paths.add('src/scripts/' + task['script'])
    for task, _ in plan:
        if task['name'] in failed and not force:
            continue
        for p in task['sources'] + ['src/scripts/' + task['script']]:
            if p in failed_paths:
                continue
            fp = file_fingerprint(p)
            if fp is not None:
                state['files'][p] = fp


def run_script(script_name, timeout=180):
    """运行 build 脚本，返回 (ok, output)。"""
    module = script_name.removesuffix('.py')
    try:
        proc = subprocess.run(
            [sys.executable, '-m', f'src.scripts.{module}'],
            cwd=ROOT,
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            timeout=timeout,
        )
        out = (proc.stdout or '') + (proc.stderr or '')
        return proc.returncode == 0, out.strip()
    except subprocess.TimeoutExpired:
        return False, f'[超时] {script_name} 超过 {timeout}s'
    except Exception as e:
        return False, f'[异常] {e}'


def verify_outputs(task):
    """校验生成的 json 块数，返回 (ok, 详情列表)。"""
    results = []
    all_ok = True
    expected_mode = task.get('expected')
    snap_counts = audit_rule_doc.snapshot_counts() if expected_mode == 'snapshot' else None
    for fname in task['outputs']:
        path = os.path.join(DOCS_DIR, fname)
        if not os.path.exists(path):
            all_ok = False
            results.append(f'缺少文件 {fname}')
            continue
        try:
            with open(path, encoding='utf-8') as f:
                data = json.load(f)
            n = len(data)
            if expected_mode == 'snapshot':
                exp = snap_counts.get(fname) if snap_counts else None
                if exp is None:
                    results.append(f'{fname}: {n} 块（首次，快照未建立）')
                    continue
                if n >= exp:
                    results.append(f'{fname}: {n} 块 OK（快照基线 {exp}，只增允许）')
                else:
                    all_ok = False
                    results.append(f'{fname}: {n} 块 不符（低于快照基线 {exp}，疑似丢块）')
                continue
            expected = task.get('expected')
            if expected is None:
                results.append(f'{fname}: {n} 块（动态数量）')
                continue
            status = 'OK' if n == expected else f'不符(实际{n}/期望{expected})'
            if n != expected:
                all_ok = False
            results.append(f'{fname}: {n} 块 {status}')
        except Exception as e:
            all_ok = False
            results.append(f'{fname}: 解析失败 {e}')
    return all_ok, results


def _record_corpus_baseline(task):
    """snapshot 任务成功后，把各 output 实际块数写入快照 corpus_counts 段。

    元规则三件的 counts 段由 audit 重建维护，两段互不覆盖；本函数失败只告警，
    不改变任务的成功状态（下次成功运行会重建基线）。
    """
    snap_path = audit_rule_doc.DEFAULT_SNAPSHOT
    snap = audit_rule_doc.load_snapshot(snap_path) or {}
    corpus = dict(snap.get('corpus_counts') or {})
    for fname in task['outputs']:
        try:
            with open(os.path.join(DOCS_DIR, fname), encoding='utf-8') as f:
                corpus[fname] = len(json.load(f))
        except (OSError, json.JSONDecodeError) as error:
            logger.warning("语料基线更新失败（%s）: %s", fname, error)
            print(f'  [快照] {fname} 基线更新失败: {error}')
            return
    snap['corpus_counts'] = corpus
    audit_rule_doc.write_snapshot(snap, snap_path)


def summarize_counts():
    """打印当前各语料 json 的块数概览。"""
    print('\n当前语料块数概览：')
    snap_counts = audit_rule_doc.snapshot_counts()
    for task in TASKS:
        for fname in task['outputs']:
            path = os.path.join(DOCS_DIR, fname)
            if os.path.exists(path):
                try:
                    with open(path, encoding='utf-8') as f:
                        n = len(json.load(f))
                    if task.get('expected') == 'snapshot':
                        exp = snap_counts.get(fname) if snap_counts else None
                        mark = '✅' if (exp is None or n >= exp) else '⚠️'
                    else:
                        expected = task.get('expected')
                        mark = '✅' if (expected is None or n == expected) else '⚠️'
                    print(f'  {mark} {fname}: {n} 块')
                except Exception:
                    print(f'  ❌ {fname}: 解析失败')
            else:
                print(f'  ❌ {fname}: 缺失')


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------

def main():
    """执行一轮维护，返回结束信号（见模块说明；不再以 sys.exit 表达任务结局）。"""
    install_crash_logger("maintain_rag")
    main_started = time.monotonic()
    parser = argparse.ArgumentParser(description='RAG 语料维护调度脚本')
    parser.add_argument('--force', action='store_true', help='强制重跑全部任务')
    parser.add_argument('--check', action='store_true', help='只检测变更，不执行')
    parser.add_argument('--only', metavar='关键词', help='只运行名称包含关键词的任务')
    parser.add_argument('--keep-going', action='store_true', help='单个任务失败后继续执行')
    parser.add_argument('--build-index', action='store_true', help='语料更新后重建向量索引（默认仅提示）')

    parser.add_argument('--strict-audit', action='store_true',
                        help='审计未覆盖项时视为失败')
    args = parser.parse_args()

    issues = rag_audit.audit_hero_coverage(ROOT) + rag_audit.audit_version_timeline(ROOT)
    if issues:
        print("=" * 60)
        print('[audit] 人工补充清单（--strict-audit 时视为失败）:')
        for it in issues:
            print("  - " + it)
        print("=" * 60)
        if args.strict_audit:
            return 1

    rule_issues = audit_rule_doc.audit(doc_path=audit_rule_doc.DEFAULT_DOC,
                                       snapshot_path=audit_rule_doc.DEFAULT_SNAPSHOT,
                                       root=ROOT,
                                       update_snapshot=False, print_report=True)
    if args.strict_audit and any(i['level'] in ('ERROR', 'WARN') for i in rule_issues):
        print('[audit] 元规则文档校验未通过（--strict-audit），中止。')
        return 1

    state = load_state()
    state.setdefault('files', {})
    now = time.strftime('%Y-%m-%d %H:%M:%S')

    print('=' * 64)
    print(f'RAG 语料维护调度  开始时间：{now}')
    print('=' * 64)

    if args.force:
        print('[模式] 强制重跑全部任务')
    elif args.check:
        print('[模式] 只检测变更（不执行）')
    else:
        print('[模式] 增量更新（仅重跑有变更的任务）')

    plan = []
    succeeded = []
    for task in TASKS:
        if args.only and args.only not in task['name']:
            continue
        changed, reason = task_changed(task, state)
        if args.force or changed:
            plan.append((task, reason))
        else:
            print(f'[跳过] {task["name"]}：无变更')

    if not plan:
        print('\n没有需要执行的任务。')
        if not args.check:
            print('提示：若源文件未变但语料疑似过期，可加 --force 强制重跑。')
        summarize_counts()
        return 0

    print(f'\n计划执行 {len(plan)} 个任务：' + '、'.join(t['name'] for t, _ in plan))
    for task, reason in plan:
        print(f'  - {task["name"]}  <- {task["script"]}' + (f'  （变更源：{reason}）' if reason else ''))

    if args.check:
        print('\n[--check] 检测完成，未执行任何脚本。')
        summarize_counts()
        return 0

    failed = []
    from src.config.task_ledger import record_task
    for task, reason in plan:
        print('\n' + '-' * 64)
        print(f'[执行] {task["name"]}  <-  {task["script"]}')
        if reason:
            print(f'  （变更源：{reason}）')
        task_started = time.monotonic()
        ok, output = run_script(task['script'])
        if output:
            # 只显示前 15 行，避免刷屏
            lines = output.splitlines()
            shown = lines[:15]
            for ln in shown:
                print('  | ' + ln)
            if len(lines) > 15:
                print(f'  | ...（共 {len(lines)} 行输出，已截断）')
        if not ok:
            failed.append(task['name'])
            record_task(f'maintain_rag:{task["name"]}', ok=False, failed=1,
                        duration_s=time.monotonic() - task_started,
                        reason=f'脚本退出异常: {task["script"]}')
            print(f'  ❌ 执行失败：{task["script"]}')
            if not args.keep_going:
                print('终止后续任务（可加 --keep-going 继续）。')
                break
        else:
            v_ok, details = verify_outputs(task)
            for d in details:
                print('  校验: ' + d)
            if v_ok:
                succeeded.append(task['name'])
                record_task(f'maintain_rag:{task["name"]}', ok=True,
                            duration_s=time.monotonic() - task_started)
                print('  ✅ 生成与校验通过')
                if task.get('expected') == 'snapshot':
                    audit_rule_doc.audit(doc_path=audit_rule_doc.DEFAULT_DOC,
                                         snapshot_path=audit_rule_doc.DEFAULT_SNAPSHOT,
                                         root=ROOT, update_snapshot=True, print_report=False)
                    _record_corpus_baseline(task)
                    print('  [快照] 基线快照已刷新')
            else:
                failed.append(task['name'])
                record_task(f'maintain_rag:{task["name"]}', ok=False, failed=1,
                            duration_s=time.monotonic() - task_started,
                            reason='块数校验未通过: ' + '；'.join(details))
                print('  ⚠️ 块数校验未通过')

    # 更新状态文件：失败任务不记录任何指纹（保证下次 task_changed 仍判定为已变更）
    update_state_fingerprints(plan, failed, args.force, state)
    state['last_run'] = now
    save_state(state)
    record_task('maintain_rag', ok=not failed, total=len(plan), failed=len(failed),
                duration_s=time.monotonic() - main_started,
                reason='、'.join(failed) if failed else '')

    # 语料更新后的索引联动：--build-index 显式重建；否则仅提示
    index_failed = False
    if not failed and succeeded:
        if args.build_index:
            print('\n[索引] 语料已更新，重建向量索引 ...')
            try:
                # 子进程输出直接透传、不捕获：索引重建要 2 到 3 分钟，阶段行需实时进入
                # 调用方的日志（界面据此显示进度、判断是否已进入写入阶段）；-u 关掉子进程
                # 的块缓冲，否则走管道时阶段行会成批迟到
                proc = subprocess.run(
                    [sys.executable, '-u', '-m', 'src.rag.indexer'], cwd=ROOT, timeout=600)
                if proc.returncode == 0:
                    print('  ✅ 索引重建完成')
                else:
                    index_failed = True
                    print('  ❌ 索引重建失败（可稍后手动执行 python -m src.rag.indexer）')
            except Exception as e:
                index_failed = True
                print(f'  ❌ 索引重建异常：{e}')
        else:
            print('\n提示：语料已更新，可运行 python -m src.rag.indexer 重建向量索引')

    print('\n' + '=' * 64)
    if failed:
        print(f'完成，但有失败任务：{"、".join(failed)}')
    elif index_failed:
        print('语料任务全部成功，但向量索引重建失败 ❌')
    else:
        print('全部任务执行成功 ✅')
    summarize_counts()
    print('=' * 64)
    # 任务失败也曾以 0 结束：合入脚本与周更脚本只认结束信号，失败因此被当成成功放过
    if failed:
        return 1
    return 2 if index_failed else 0


if __name__ == '__main__':
    sys.stdout.reconfigure(encoding='utf-8')
    sys.exit(main())
