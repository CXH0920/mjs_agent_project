#!/usr/bin/env python3
"""
名将杀 Agent 打包发版脚本

基于实际打包经验固化整个流程：预检 → 干净构建 → 纯净度校验 → 烟雾启动测试 → 可选打 zip。

用法（在 conda myenv 环境下运行）：
    conda run -n myenv python release.py            # 完整发版（构建+校验+烟雾测试）
    conda run -n myenv python release.py --no-smoke # 跳过 20s 启动烟雾测试
    conda run -n myenv python release.py --zip      # 额外产出 zip 分发包
    conda run -n myenv python release.py --skip-build  # 只对已有 dist 做校验

关键点（来自实际踩坑，详见 打包发版指南.md）：
- OCR 引擎为 RapidOCR/ONNX 双套件（v6 主 + v4 复核）：v6 随 rapidocr wheel 内置，
  v4 三件套由 src/scripts/fetch_recheck_models.py 从官方清单预取（构建前必须先跑，
  spec 前置检查与本项目 preflight 双重兜底）。
- mjs_agent.spec 已处理 PyInstaller 6.x Tree 兼容、Cython/imageio/cnradical 数据、
  char_info_cache/wubi86 路径、torch 等 RAG 依赖排除、Qt 裁剪等；本脚本只
  负责编排，不改 spec 逻辑。
- 构建产物本身不含任何用户资料（config.env/api_profiles/edge_profile/logs/api key），
  首次启动由 main._ensure_clean_runtime 生成。烟雾测试会在运行后清理它产生的运行时文件。
- 烟雾测试用 Popen(DETACHED_PROCESS) 模拟真实双击（不继承控制台 → windowed exe 的
  sys.stdout=None），暴露 Popen(PIPE) 启动会掩盖的双击场景崩溃。
- 中文路径支持：rapidocr 模型复制到 %TEMP%、cv2 用 imdecode/imencode 规避 ANSI fopen
  限制（详见指南"中文路径"一节）。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

# ── 路径常量 ─────────────────────────────────────────────────────
HERE = Path(__file__).resolve().parent  # 项目根（release.py 与 mjs_agent.spec 同级）
SPEC = HERE / "mjs_agent.spec"
DIST = HERE / "dist"
BUILD = HERE / "build"
EXE = DIST / "mjs_agent" / "mjs_agent.exe"
INTERNAL = DIST / "mjs_agent" / "_internal"

# OCR 模型加载需 ~15s，烟雾测试至少给 22s 才能覆盖加载阶段
SMOKE_TIMEOUT_S = 22

# 交付目录 dist/mjs_agent/ 顶层白名单：纯净交付物只应包含启动器与 _internal/，
# 任何其他顶层文件/目录都视为运行时残留（防止新残留静默打进 zip）
ALLOWED_DIST_TOP_LEVEL = {"mjs_agent.exe", "_internal"}

# 构建后由 exe 首次启动或 -m 子进程生成的运行时文件（不应出现在纯净交付物里；
# docs/ 是 _ensure_clean_runtime 部署元规则母本产生的目录）
RUNTIME_ARTIFACT_NAMES = (
    "config.env",
    "data",
    "config",
    "images",
    "templates",
    "mjs.ico",
    "logs",
    "docs",
    "screenshots",
    "screenshot_data",
    "debug.log",
    "mjs_rapidocr_models",
    ".rag_state.json",
    ".rule_doc_snapshot.json",
)
RUNTIME_ARTIFACTS = [DIST / "mjs_agent" / name for name in RUNTIME_ARTIFACT_NAMES]

# _internal/config 与 _internal/data 禁含的本机敏感/运行时状态文件（与 mjs_agent.spec 排除项同步）
_FORBIDDEN_INTERNAL_CONFIG = (
    "api_profiles.json",
    ".disclaimer_state.json",
    ".onboarding_state.json",
)
_FORBIDDEN_INTERNAL_DATA = (
    "card_snapshot.json",
    "card_changes.json",
    "ocr_name_pending_stats.json",
    "ocr_confusion_overrides.json",
    "baike_ignore.json",
    "official_import_pending.json",
)

# ANSI 颜色（Git Bash / 现代终端支持）
_C = {"g": "\033[32m", "y": "\033[33m", "r": "\033[31m", "b": "\033[36m", "x": "\033[0m"}


def _ok(msg: str) -> None:
    print(f"{_C['g']}✓{_C['x']} {msg}")


def _info(msg: str) -> None:
    print(f"{_C['b']}▶{_C['x']} {msg}")


def _warn(msg: str) -> None:
    print(f"{_C['y']}!{_C['x']} {msg}")


def _die(msg: str) -> None:
    print(f"{_C['r']}✗ {_C['x']}{msg}")
    sys.exit(1)


# ── 预检 ───────────────────────────────────────────────────────
def preflight(full: bool = False) -> str:
    """发版前环境检查，返回 git 版本号。"""
    _info(f"预检中…（{'完整版' if full else '精简版'}）")
    if not SPEC.exists():
        _die(f"找不到 spec：{SPEC}")

    # PyInstaller 必须可用
    try:
        import PyInstaller  # noqa: F401
    except ImportError:
        _die("当前环境无 PyInstaller，请在 conda myenv 下运行")

    # 完整版需 playwright（用 channel=msedge 系统 Edge，不需额外下载浏览器二进制）
    if full:
        try:
            import playwright  # noqa: F401
        except ImportError:
            _die("完整版需 playwright：conda run -n myenv pip install playwright")
        _ok("playwright 已就绪")

    # OCR 模型前置检查之二（spec 是其一）：v4 三件套须已预取（哈希校验），
    # v6 内置三件存在性一并确认；缺失即终止并给出预取指引
    sys.path.insert(0, str(HERE))
    from src.scripts.fetch_recheck_models import verify_v4_models

    problems = verify_v4_models()
    if not problems:
        import rapidocr

        models_dir = Path(rapidocr.__file__).resolve().parent / "models"
        problems = [
            f"缺失 {name}" for name in (
                "PP-OCRv6_det_small.onnx", "PP-OCRv6_rec_small.onnx",
                "ch_ppocr_mobile_v2.0_cls_mobile.onnx",
            ) if not (models_dir / name).is_file()
        ]
    if problems:
        _die("OCR 模型未就位：{}\n  请先运行 python -m src.scripts.fetch_recheck_models".format(
            "；".join(problems)))
    _ok("OCR 双套件模型（v6 内置 + v4 预取）已就位")

    # RAG 编码器（S6b①）：ONNX 三件套缺失则自动导出（幂等）
    ensure_onnx_encoder()

    # 版本单一来源：项目根 VERSION 文件（main.py 运行时同源解析）；
    # 缺失时回退 git describe，再回退 0.0.0-unknown
    ver = _read_version_file() or _git("describe", "--tags", "--always", fallback="0.0.0-unknown")
    _ok(f"版本号 {ver}")
    return ver


def ensure_onnx_encoder() -> None:
    """ONNX 编码器就位检查：缺失/损坏时自动导出（导出依赖 torch，dev 机器可用）。"""
    from src.scripts.export_embedding_onnx import check as check_onnx

    problems = check_onnx()
    if not problems:
        _ok("ONNX 编码器三件套已就位（哈希一致）")
        return
    for line in problems:
        _warn(f"ONNX 编码器未就位：{line}")
    _info("自动导出 ONNX 编码器（python -m src.scripts.export_embedding_onnx）…")
    result = subprocess.run(
        [sys.executable, "-m", "src.scripts.export_embedding_onnx"],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        _die("ONNX 编码器自动导出失败：\n" + (result.stderr or "")[-800:])
    problems = check_onnx()
    if problems:
        _die("ONNX 编码器导出后仍校验不过：" + "；".join(problems))
    _ok("ONNX 编码器已自动导出并校验通过")


def rebuild_rag_index_for_release() -> dict:
    """发版前用与打包一致的 backend 强制重建项目内索引（S6b②）。

    spec 在构建期收集 data/rag_index 进包，因此重建必须发生在 build 之前：
    保证「包内索引 == 语料 == ONNX 编码」三者同源；fp32 建索引打 int8 包
    一类的静默降级由本步骤根治。返回 manifest 字段素材。
    """
    from src.rag import config

    _info(f"发版前重建 RAG 索引（backend={config.EMBEDDING_BACKEND}）…")
    if config.EMBEDDING_BACKEND != "onnx":
        _die(f"当前 EMBEDDING_BACKEND={config.EMBEDDING_BACKEND!r}，打包形态要求 onnx"
             "（RAG_EMBEDDING_BACKEND 环境变量需清除）")
    result = subprocess.run(
        [sys.executable, "-m", "src.rag.indexer"],
        cwd=HERE, capture_output=True, text=True, encoding="utf-8", errors="replace")
    if result.returncode != 0:
        _die("RAG 索引重建失败：\n" + (result.stderr or result.stdout)[-800:])
    stored, fingerprint = verify_rag_index_consistency()
    _ok(f"RAG 索引同源校验通过（{stored} 块 == 语料 {stored} 块，指纹 {fingerprint}）")
    return {"index_blocks": stored, "encoder_fingerprint": fingerprint}


def _read_chroma_fingerprint(sqlite_path: Path, collection: str = "mjs_rag_v1") -> str | None:
    """只读查询 chroma.sqlite3 中集合记录的 encoder_fingerprint（零写盘、零 WAL 副作用）。"""
    conn = sqlite3.connect(f"{sqlite_path.resolve().as_uri()}?mode=ro", uri=True)
    try:
        row = conn.execute(
            "SELECT m.str_value FROM collections c "
            "JOIN collection_metadata m ON c.id = m.collection_id "
            "WHERE c.name = ? AND m.key = 'encoder_fingerprint'",
            (collection,),
        ).fetchone()
        return str(row[0]) if row and row[0] else None
    finally:
        conn.close()


def verify_rag_index_consistency() -> tuple[int, str]:
    """只读断言「项目内索引块数 == 语料块数」且「索引编码器指纹 == 当前编码器指纹」
    （rebuild 的校验半程独立成函数，--skip-build 路径同样执行——只校验不重建，
    语料或编码器已变则提示走完整发版）。

    返回 (索引块数, 编码器指纹)（manifest 字段素材）。"""
    from src.rag import config
    from src.rag.embedder import encoder_fingerprint
    from src.rag.indexer import load_all_blocks

    corpus_blocks = len(load_all_blocks())
    expected_fp = encoder_fingerprint()
    import chromadb

    client = chromadb.PersistentClient(path=str(config.CHROMA_DIR))
    try:
        coll = client.get_collection("mjs_rag_v1")
        stored = coll.count()
        stored_fp = (coll.metadata or {}).get("encoder_fingerprint")
    finally:
        # 释放 sqlite 句柄（chromadb 1.x 公开 close()）：Windows 下句柄滞留会
        # 持有 data/rag_index 文件锁直到进程退出，构建期复制该目录前应已放手
        client.close()
    if stored != corpus_blocks:
        _die(f"索引与语料不同源：索引 {stored} 块 != 语料 {corpus_blocks} 块"
             "（--skip-build 不重建索引，语料变动后请走完整发版流程）")
    if not stored_fp:
        _die("索引 mjs_rag_v1 缺少编码器指纹（旧版本构建），"
             "运行期检索会拒绝服务；请走完整发版或运行 python -m src.rag.indexer 重建")
    if stored_fp != expected_fp:
        _die(f"索引与当前编码器指纹不匹配：索引 {stored_fp} != 当前 {expected_fp}"
             "（--skip-build 不重建索引，请走完整发版流程）")
    return stored, stored_fp


def _read_version_file() -> str:
    try:
        text = (HERE / "VERSION").read_text(encoding="utf-8").strip()
        return text or ""
    except OSError:
        return ""


def _git(*args: str, fallback: str = "") -> str:
    try:
        out = subprocess.check_output(["git", *args], cwd=HERE, text=True, stderr=subprocess.DEVNULL)
        return out.strip()
    except Exception:
        return fallback


# ── 构建 ───────────────────────────────────────────────────────
def build(full: bool = False) -> None:
    """干净构建：清 build/dist → PyInstaller --clean --noconfirm。"""
    _info("清理旧的 build/ dist/ …")
    shutil.rmtree(BUILD, ignore_errors=True)
    shutil.rmtree(DIST, ignore_errors=True)

    _info("PyInstaller 构建中…")
    env = os.environ.copy()
    if full:
        env["MJS_FULL"] = "1"  # spec 顶部据此切换完整版 excludes/collect
    cmd = [sys.executable, "-m", "PyInstaller", str(SPEC), "--noconfirm", "--clean"]
    t0 = time.perf_counter()
    try:
        subprocess.run(cmd, env=env, check=True, cwd=HERE)
    except subprocess.CalledProcessError as e:
        _die(f"PyInstaller 构建失败（exit {e.returncode}）")
    elapsed = time.perf_counter() - t0
    _ok(f"构建完成，耗时 {elapsed:.0f}s")

    if not EXE.exists():
        _die(f"构建后未找到 exe：{EXE}")

    if full:
        # 完整版写 .full_build 标记；运行期 is_full_build() 读它决定保留知识库维护页。
        # spec 末尾 touch 会被 PyInstaller 构建覆盖 dist，故在 PyInstaller 完成后写入。
        (INTERNAL / ".full_build").touch()
        _ok(".full_build 标记已写入（完整版）")


# ── 完整版构建产物校验 ─────────────────────────────────────────
def verify_full_artifacts() -> None:
    """完整版构建后校验 playwright driver 与 .full_build 标记已收集进包。"""
    _info("完整版产物校验：playwright driver + .full_build 标记…")
    pw_driver = INTERNAL / "playwright" / "driver"
    if not pw_driver.is_dir():
        _die(f"未找到 playwright driver（{pw_driver}），collect_all 未收集 playwright")
    _ok("playwright driver 已收集")
    if not (INTERNAL / ".full_build").exists():
        _die(".full_build 标记未写入包内，运行期 is_full_build() 会误判为精简版")
    _ok(".full_build 标记已写入")


# ── RAG 产物校验与检索门禁（S6b③④，替代仓库登记的保障）──────────
def verify_rag_artifacts() -> str:
    """包内 RAG 资产校验：ONNX 三件套存在且哈希一致 + chroma.sqlite3 存在
    + 包内不含 int8 产物（S7 裁决维持 fp32，混入只是多背 24MB，但收集
    边界回退要以断言可见）。

    返回 onnx model sha256 前 12 位（manifest 字段素材）。"""
    _info("RAG 产物校验：包内 ONNX 编码器 + 向量索引…")
    onnx_dir = INTERNAL / "data" / "rag_models" / "onnx"
    expected = {
        "model.onnx": onnx_dir / "model.onnx",
        "tokenizer.json": onnx_dir / "tokenizer.json",
        "sha256.json": onnx_dir / "sha256.json",
        "chroma.sqlite3": INTERNAL / "data" / "rag_index" / "chroma" / "chroma.sqlite3",
    }
    for label, path in expected.items():
        if not path.is_file():
            _die(f"包内缺失 {label}（{path}）：spec 的 RAG 收集未生效，请检查后重新构建")
    if (onnx_dir / "model.int8.onnx").is_file():
        _die("包内发现 model.int8.onnx：spec 的 onnx 收集 excludes 未生效（S7 裁决只收 fp32）")
    sidecar = json.loads((onnx_dir / "sha256.json").read_text(encoding="utf-8"))
    model_sha = ""
    for name in ("model.onnx", "tokenizer.json"):
        entry = sidecar.get(name, {})
        expect_sha = entry.get("sha256") if isinstance(entry, dict) else entry
        actual = hashlib.sha256(
            (onnx_dir / name).read_bytes()).hexdigest()
        if expect_sha != actual:
            _die(f"包内 {name} 哈希与侧车不符（构建中文件被改动？）")
        if name == "model.onnx":
            model_sha = actual
    expected_fp = f"onnx:{model_sha[:12]}"
    bundled_fp = _read_chroma_fingerprint(expected["chroma.sqlite3"])
    if bundled_fp != expected_fp:
        _die(f"包内索引编码器指纹不匹配：包内索引 {bundled_fp!r} != 包内模型 {expected_fp!r}"
             "（疑似旧索引残留，请去掉 --skip-build 重新构建）")
    _ok(f"RAG 产物校验通过（onnx sha256 前 12 位 {model_sha[:12]}，包内索引指纹一致）")
    return model_sha[:12]


def eval_gate(skip: bool = False) -> None:
    """包内检索门禁（G4）：exe -m eval_rule_faqs --limit 3，拦截静默降级。

    skip=True 对应 --skip-eval-gate：评估集仍在演化（前 3 题任一合理未命中
    即阻断），确认为已知合理未命中时的人工 override 出口；退出码契约
    （全对才退 0，周更步骤 7 依赖）不动。

    -m 子进程不走 main.py 的首启部署，RAG 资产（评估集/ONNX 编码器/索引）仍在
    只读 _internal 内，而 PROJECT_ROOT（打包态=exe 同级可写根）下没有——先把三处
    部署过去（等价 _ensure_clean_runtime 补缺），门禁跑完即清理。"""
    if skip:
        _warn("已跳过包内 eval 门禁（--skip-eval-gate，人工确认已知未命中）")
        return
    _info("RAG 检索门禁：包内 eval_rule_faqs --limit 3…")
    dist_root = DIST / "mjs_agent"
    logs_existed = (dist_root / "logs").exists()
    staged_roots = []
    # rag_corpus 一并 stage：eval_rule_faqs 会读 len(retriever.blocks) 触发
    # load_all_blocks()，不 stage 会刷 12 条缺语料告警且 corpus_blocks=0
    for rel in ("data/rag_evals", "data/rag_models/onnx", "data/rag_index", "data/rag_corpus"):
        staged = dist_root / Path(rel)
        source = INTERNAL / rel
        if not staged.exists() and source.is_dir():
            staged.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(source, staged)
            staged_roots.append(staged)
    try:
        result = subprocess.run(
            [str(EXE), "-m", "src.scripts.eval_rule_faqs", "--limit", "3",
             "--no-record"],
            cwd=dist_root, capture_output=True, timeout=600,
            text=True, encoding="utf-8", errors="replace")
    except subprocess.TimeoutExpired:
        _die("包内 eval 门禁超时（600s）：疑似索引损坏或模型加载挂起，"
             "请手动跑 dist/mjs_agent/mjs_agent.exe -m src.scripts.eval_rule_faqs --limit 3 排查")
    finally:
        for staged in staged_roots:
            shutil.rmtree(staged, ignore_errors=True)
            if staged.exists():
                _warn(f"staged 数据清理失败，{staged} 残留（会污染后续 zip，请手动删除）")
            # 撤掉因此变空的父目录（rag_models / data），避免 --no-smoke 时残留空壳进 zip
            for ancestor in (staged.parent, dist_root / "data"):
                try:
                    ancestor.rmdir()
                except OSError:
                    pass
        if not logs_existed and (dist_root / "logs").exists():
            shutil.rmtree(dist_root / "logs", ignore_errors=True)
    output = result.stdout or ""
    if result.returncode != 0:
        _die("包内 eval 门禁未通过（退出码 "
             f"{result.returncode}）：\n{output[-600:]}\n{result.stderr or ''}")
    if "命中率" not in output:
        _die(f"包内 eval 门禁输出异常（未见命中率行）：\n{output[-600:]}")
    _ok("包内 eval 门禁通过：" + next(
        (line.strip() for line in output.splitlines() if "命中率" in line), ""))


def _assert_dist_top_level_clean(root: Path) -> None:
    """确认交付目录顶层仅含启动器与 _internal/，拦截未知运行时残留打进 zip。"""
    if not root.is_dir():
        return
    unexpected = sorted(p.name for p in root.iterdir() if p.name not in ALLOWED_DIST_TOP_LEVEL)
    if unexpected:
        _die("交付目录顶层存在未清理的运行时残留："
             + "、".join(unexpected)
             + "（请检查 RUNTIME_ARTIFACTS 或手动删除后重试）")


# ── 纯净度校验 ─────────────────────────────────────────────────
def purity_check(root: Path | None = None) -> None:
    """确认交付物不含用户资料与本机运行时状态（config.env / api_profiles / 状态点文件 / logs / api key）。"""
    _info("纯净度校验（构建产物不应含用户资料与本机状态）…")
    root = root or (DIST / "mjs_agent")
    internal = root / "_internal"

    extra_top = (
        sorted(p.name for p in root.iterdir() if p.name not in ALLOWED_DIST_TOP_LEVEL)
        if root.is_dir() else []
    )
    if extra_top:
        _warn("纯净度问题（将自动清理运行时残留）：" + "、".join(extra_top))
        clean_runtime_artifacts(root)
        _assert_dist_top_level_clean(root)

    # _internal/config 禁含敏感档案与本机弹窗状态/原子写临时文件：
    # 出现 = spec 的 config excludes 未生效，直接终止发版（删文件会掩盖 spec 配置错误）
    internal_cfg = internal / "config"
    for forbidden in _FORBIDDEN_INTERNAL_CONFIG:
        if (internal_cfg / forbidden).exists():
            _die(f"在 _internal/config/ 发现 {forbidden}（敏感档案或本机运行时状态），"
                 "spec 的 config excludes 未生效，请检查后重新构建")
    if internal_cfg.is_dir():
        tmp_files = sorted(p.name for p in internal_cfg.glob("*.tmp"))
        if tmp_files:
            _die(f"在 _internal/config/ 发现原子写残留临时文件：{'、'.join(tmp_files)}，"
                 "spec 的 config excludes 未生效，请检查后重新构建")

    # _internal/data 禁含开发机运行时产物与用户个人数据（spec DATA_NAMES 排除）：
    # _ensure_clean_runtime 首启会将其部署到用户 data/，直接污染新用户初始状态
    internal_data = internal / "data"
    for stale in _FORBIDDEN_INTERNAL_DATA:
        if (internal_data / stale).exists():
            _die(f"在 _internal/data/ 发现 {stale}（本机运行时产物/用户个人数据），"
                 "spec 的 DATA_NAMES 排除未生效，请检查后重新构建")

    # api key 残留扫描（sk- 开头 20+ 位）；扫整个交付目录，覆盖 exe 根的
    # config.env / config/ 与 _internal 全部文本文件
    _scan_apikey(root)
    _ok("纯净度通过：顶层纯净，无敏感档案/本机状态文件/api key")


def _scan_apikey(root: Path) -> None:
    """递归扫描文本类文件内是否残留 api key 字面量（sk- 开头 20+ 位）。

    只扫源码/配置类文本文件；.dll/.pyd/.so 等二进制里的字节巧合命中不报。
    目录级 OSError（长路径/权限）不静默吞掉——这是敏感内容的最后防线，
    覆盖不完整即终止发版（完整版 playwright driver 层级深，未开长路径时
    遍历易在中途抛 OSError，静默截断等于门禁失效）。
    """
    import re

    text_exts = {".py", ".json", ".txt", ".env", ".cfg", ".toml", ".ini",
                 ".yaml", ".yml", ".md", ".js", ".ts"}
    pat = re.compile(r"sk-[A-Za-z0-9]{20,}")
    scan_errors: list[str] = []

    def _on_walk_error(err: OSError) -> None:
        scan_errors.append(f"{err.filename or root}：{err.strerror}")

    for dirpath, _dirnames, filenames in os.walk(root, onerror=_on_walk_error):
        for name in filenames:
            if Path(name).suffix.lower() not in text_exts:
                continue
            p = Path(dirpath) / name
            try:
                text = p.read_text(encoding="utf-8", errors="ignore")
            except OSError:
                continue
            if pat.search(text):
                _die(f"在 {p} 内发现疑似 api key 残留，请检查")
    if scan_errors:
        _die("api key 扫描未完整覆盖交付目录（目录级 OSError，发版终止）：\n  "
             + "\n  ".join(scan_errors[:10]))


def clean_runtime_artifacts(root: Path | None = None) -> None:
    """删除 exe 首次启动产生的运行时文件，恢复纯净交付物。"""
    targets = RUNTIME_ARTIFACTS if root is None else [root / name for name in RUNTIME_ARTIFACT_NAMES]
    for p in targets:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        elif p.is_file():
            p.unlink(missing_ok=True)


def _stage_smoke_disclaimer(dist_root: Path) -> Path:
    """为烟雾测试预置当前版本的免责声明已接受状态，避免模态框阻塞非交互启动。

    main.py 中 DisclaimerDialog.exec() 先于 MainWindow() 与 MJS_ONBOARDING_FORCE=1
    执行；纯净交付物下无状态文件，不预置会阻塞主线程等待人工点击。测试结束由
    finally 的 clean_runtime_artifacts() 连同 config/ 一并清理，不给生产代码留后门。
    """
    from src.config.disclaimer_state import DISCLAIMER_VERSION

    state_file = dist_root / "config" / ".disclaimer_state.json"
    state_file.parent.mkdir(parents=True, exist_ok=True)
    state_file.write_text(
        json.dumps(
            {
                "disclaimer_version": DISCLAIMER_VERSION,
                "accepted_at": datetime.now().isoformat(timespec="seconds"),
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )
    return state_file


# ── 烟雾启动测试 ───────────────────────────────────────────────
def smoke_test() -> None:
    """双击式启动 exe，确认不崩溃、无致命错误、首启向导可构造，随后清理运行时文件。

    DETACHED_PROCESS 启动等价双击语义：新进程不继承父控制台 → windowed exe 的
    sys.stdout=None（踩坑 7 的保护不变，Popen(PIPE) 会掩盖 stdout=None 类崩溃）；
    同时注入 MJS_ONBOARDING_FORCE=1 使首启向导在 OCR 预热之前构造——正常路径
    向导最早 90–120 秒（预热完成）后才出现，22 秒窗口断言不到它。
    进程存活 + 日志无致命错误 + 向导构造埋点即通过。
    """
    import tempfile
    _info(f"烟雾启动测试（{SMOKE_TIMEOUT_S}s，双击模式，含首启向导构造）…")
    # 清掉 %TEMP% 的 OCR 模型缓存，强制重新从本次构建的包内复制，确保验证的是新模型
    for _temp_ocr in (Path(tempfile.gettempdir()) / "mjs_rapidocr_models",
                      Path(tempfile.gettempdir()) / "mjs_ocr_models"):
        if _temp_ocr.is_dir():
            shutil.rmtree(_temp_ocr, ignore_errors=True)
    dist_root = DIST / "mjs_agent"
    env = {**os.environ, "MJS_ONBOARDING_FORCE": "1"}
    proc = None
    try:
        _stage_smoke_disclaimer(dist_root)
        try:
            proc = subprocess.Popen([str(EXE)], cwd=str(EXE.parent), env=env,
                                    creationflags=subprocess.DETACHED_PROCESS)
        except OSError as e:
            _die(f"无法启动 exe：{e}")
        time.sleep(SMOKE_TIMEOUT_S)

        # 判活用 Popen 句柄精确判断：早期 os.startfile 方案无句柄，只能 tasklist 按
        # 镜像名匹配，会被机器上无关同名进程顶替成假阳性
        alive = proc.poll() is None

        # 双击模式无 stdout 捕获，改读 logs 判断致命错误
        log_text = ""
        logs_dir = dist_root / "logs"
        if logs_dir.is_dir():
            for p in logs_dir.rglob("*.log"):
                try:
                    log_text += p.read_text(encoding="utf-8", errors="ignore")
                except OSError:
                    pass
        fatal = any(k in log_text for k in ("No module named", "ModuleNotFoundError",
                                           "Traceback (most recent call last)",
                                           "模型加载失败"))
        # 清理 exe 进程树（无论是否存活）：按 PID 定点 taskkill，/T 连带子进程
        # （体检阶段可能拉起 adb 等）；不再 /IM 按镜像名全杀，避免误杀并行实例
        subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                       capture_output=True, text=True, errors="replace")
        proc = None

        if not alive:
            _warn("exe 未保持运行（疑似一闪而过）")
            if log_text:
                print(log_text[-500:])
            _die("烟雾测试失败：exe 未保持运行")
        if fatal:
            _warn("烟雾测试发现致命错误：")
            for line in log_text.splitlines():
                if any(k in line for k in ("No module", "ModuleNotFound", "Traceback", "模型加载失败")):
                    print("  " + line)
            _die("烟雾测试失败：存在致命导入/加载错误")
        if "首启向导构造" not in log_text:
            _die("烟雾测试失败：首启向导构造埋点未出现（MJS_ONBOARDING_FORCE 通道未生效）")
        _ok("烟雾启动通过：GUI 保持运行，无致命错误，首启向导已构造")
    finally:
        if proc is not None and proc.poll() is None:
            subprocess.run(["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                           capture_output=True, text=True, errors="replace")
        # 烟雾测试会产生 config.env/logs 等运行时文件——成败路径都清理，
        # 失败残留会被误当交付物打进手动 zip
        _info("清理烟雾测试产生的运行时文件…")
        clean_runtime_artifacts(dist_root)
        _assert_dist_top_level_clean(dist_root)
        _ok("已恢复纯净交付物")


# ── zip 分发包 ──────────────────────────────────────────────────
def make_zip(version: str) -> Path:
    """把 dist/mjs_agent 打成 zip 分发包，并产出 sha256 校验文件。"""
    import zipfile

    _info("打包 zip 分发包…")
    src_root = DIST / "mjs_agent"
    _assert_dist_top_level_clean(src_root)
    zip_path = DIST / f"mjs_agent-{version}.zip"
    if zip_path.exists():
        zip_path.unlink()
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED, compresslevel=1) as zf:
        for p in src_root.rglob("*"):
            if p.is_file():
                zf.write(p, p.relative_to(DIST))
    size_mb = zip_path.stat().st_size / 1024 / 1024
    checksum = hashlib.sha256(zip_path.read_bytes()).hexdigest()
    checksum_path = zip_path.with_suffix(".zip.sha256")
    checksum_path.write_text(f"{checksum}  {zip_path.name}\n", encoding="utf-8")
    _ok(f"zip 分发包：{zip_path}（{size_mb:.0f} MB，sha256 前 16 位 {checksum[:16]}…）")
    return zip_path


def write_release_manifest(version: str, zip_path: Path | None, full: bool,
                           smoke_status: str, rag_info: dict | None = None) -> Path:
    """发版清单落 logs/：版本/构建模式/烟测/zip 指纹/RAG 资产，分发包具备校验与追溯手段。"""
    entry = {
        "version": version,
        "built_at": datetime.now().isoformat(timespec="seconds"),
        "full_build": full,
        "smoke_test": smoke_status,
        "zip": zip_path.name if zip_path else None,
        "zip_sha256": (
            zip_path.with_suffix(".zip.sha256").read_text(encoding="utf-8").split()[0]
            if zip_path else None
        ),
        "zip_size_mb": round(zip_path.stat().st_size / 1048576, 1) if zip_path else None,
    }
    entry.update(rag_info or {})
    manifest_path = HERE / "logs" / f"release-{version}.json"
    manifest_path.parent.mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(entry, ensure_ascii=False, indent=2), encoding="utf-8")
    _ok(f"发版清单：{manifest_path}")
    return manifest_path


# ── 汇总 ───────────────────────────────────────────────────────
def report(version: str, zip_path: Path | None, full: bool = False) -> None:
    root = DIST / "mjs_agent"
    total = sum(p.stat().st_size for p in root.rglob("*") if p.is_file()) / 1024 / 1024
    exe_size = EXE.stat().st_size / 1024 / 1024
    print()
    print("=" * 56)
    print(f"  名将杀 Agent {version}  {'完整版' if full else '精简版'}  发版完成")
    print("=" * 56)
    print(f"  交付目录 : {root}")
    print(f"  启动器   : mjs_agent.exe ({exe_size:.0f} MB)")
    print(f"  总体积   : {total:.0f} MB")
    if zip_path:
        print(f"  zip 分发 : {zip_path.name}")
        print("  - zip 内含中文文件名（UTF-8 标记）：Win10+ 自带解压正常，"
              "老解压工具（如老版 WinRAR）可能乱码")
    print()
    print("  双击 mjs_agent.exe 运行，首次启动自动在 exe 同级生成")
    print("  config.env（填 API Key）/ data/edge_profile/ / logs/")
    print()
    print("  注意：")
    print("  - 中文路径已支持（OCR 模型复制到 %TEMP%、cv2 用 imdecode/imencode）")
    print("  - 更新 rapidocr/模型后重新发版，%TEMP%\\mjs_rapidocr_models 会按指纹自动重拷")
    print("  - 首启生成的 config.env 内 API Key 为空（核心对战辅助无需填）")
    print("=" * 56)


def main() -> None:
    # 强制 stdout/stderr 用 UTF-8，规避 Windows GBK locale 下中文/ANSI 输出报错
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except Exception:
            pass

    ap = argparse.ArgumentParser(description="名将杀 Agent 打包发版")
    ap.add_argument("--full", action="store_true", help="构建完整版（含 RAG 知识库维护页 + Playwright 浏览器抓取）")
    ap.add_argument("--no-smoke", action="store_true", help="跳过启动烟雾测试")
    ap.add_argument("--zip", action="store_true", help="额外产出 zip 分发包")
    ap.add_argument("--skip-build", action="store_true", help="跳过构建，只校验已有 dist")
    ap.add_argument("--skip-eval-gate", action="store_true",
                    help="跳过包内 eval 门禁（人工确认前 3 题未命中为已知合理变化时使用；"
                         "退出码契约不动，仅发版流程 override）")
    args = ap.parse_args()

    version = preflight(args.full)

    rag_info: dict = {}
    if not args.skip_build:
        # spec 构建期收集 data/rag_index → 同源重建必须先于 build（S6b②）
        rag_info.update(rebuild_rag_index_for_release())
        build(args.full)
    else:
        if not EXE.exists():
            _die(f"--skip-build 但找不到已构建的 exe：{EXE}")
        # dist 实际模式须与 --full 参数一致（否则体积断言/manifest 模式错报）
        dist_is_full = (INTERNAL / ".full_build").exists()
        if dist_is_full != args.full:
            _die(f"--skip-build 的 dist 是{'完整版' if dist_is_full else '精简版'}，"
                 f"与 {'--full' if args.full else '无 --full'} 参数不符，请用匹配的参数重跑")
        # skip-build 不重建索引，但同源断言不豁免：语料或编码器已变则此包索引过期
        stored, fingerprint = verify_rag_index_consistency()
        rag_info["index_blocks"] = stored
        rag_info["encoder_fingerprint"] = fingerprint
        _ok(f"RAG 索引同源校验通过（--skip-build 只读校验，{stored} 块，指纹 {fingerprint}）")

    purity_check()

    if args.full:
        verify_full_artifacts()

    # S6b③④：RAG 产物校验 + 包内检索门禁（对 RAG 资产的断言，替代仓库登记）
    rag_info["encoder_backend"] = "onnx"
    rag_info["onnx_model_sha256"] = verify_rag_artifacts()
    rag_info["unpacked_mb"] = round(
        sum(p.stat().st_size for p in (DIST / "mjs_agent").rglob("*")
            if p.is_file()) / 1048576, 1)
    # G6 发版断言。方案原设 620MB 对应 int8 打包；2026-10-11 S7 裁决维持
    # fp32（+67MB）且实测 chromadb rust bindings ~61MB（体积账漏算），按
    # fp32 实测基线 + 余量调整。完整版 = 精简 + playwright（实测差 ~105MB），
    # 收集边界回退（如 torch 栈被误 un-exclude）同样以断言可见
    budget_mb = 800 if args.full else 670
    if rag_info["unpacked_mb"] > budget_mb:
        _die(f"{'完整版' if args.full else '精简版'}体积 "
             f"{rag_info['unpacked_mb']}MB 超发版断言 {budget_mb}MB"
             "（检查 spec excludes 是否被回退 / RAG 资产是否重复收集）")
    _ok(f"体积断言通过：{rag_info['unpacked_mb']}MB ≤ {budget_mb}MB")
    eval_gate(skip=args.skip_eval_gate)
    rag_info["eval_gate"] = "skipped" if args.skip_eval_gate else "passed"

    if not args.no_smoke:
        smoke_test()
        smoke_status = "passed"
    else:
        _warn("已跳过烟雾测试")
        smoke_status = "skipped"

    zip_path = make_zip(version) if args.zip else None
    write_release_manifest(version, zip_path, args.full, smoke_status, rag_info)
    report(version, zip_path, args.full)


if __name__ == "__main__":
    main()
