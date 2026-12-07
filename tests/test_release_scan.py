"""release.py 纯净度、烟雾预置、RAG 指纹校验与 spec 排除规则的行为回归。"""

import ast
import hashlib
import json
import os
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
import release
from src.config.disclaimer_state import should_show as should_show_disclaimer
from src.rag import embedder as embedder_mod
from src.rag import indexer as indexer_mod


def _make_clean_dist(tmp_path: Path) -> Path:
    root = tmp_path / "mjs_agent"
    (root / "_internal" / "config").mkdir(parents=True)
    (root / "_internal" / "data").mkdir(parents=True)
    (root / "mjs_agent.exe").write_bytes(b"stub")
    (root / "_internal" / "config" / "faction_colors.json").write_text("{}", encoding="utf-8")
    return root


def _make_chroma_db(path: Path, fingerprint: str | None) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path)
    try:
        conn.execute("CREATE TABLE collections (id TEXT PRIMARY KEY, name TEXT)")
        conn.execute(
            "CREATE TABLE collection_metadata "
            "(collection_id TEXT, key TEXT, str_value TEXT)"
        )
        conn.execute("INSERT INTO collections VALUES ('cid1', 'mjs_rag_v1')")
        if fingerprint is not None:
            conn.execute(
                "INSERT INTO collection_metadata VALUES ('cid1', 'encoder_fingerprint', ?)",
                (fingerprint,),
            )
        conn.commit()
    finally:
        conn.close()


def _patch_rag_index(monkeypatch, *, metadata: dict) -> None:
    """打桩项目侧索引门禁的外部依赖：假 chromadb 集合（5 块）+ 语料 5 块
    + 当前编码器指纹。门禁经 PersistentClient 读集合的 count/metadata，不走
    sqlite 直读，故不能复用 _make_chroma_db；块数两侧同取 5，用例只落在指纹分支。"""
    coll = SimpleNamespace(count=lambda: 5, metadata=metadata)
    client = SimpleNamespace(get_collection=lambda name: coll, close=lambda: None)
    monkeypatch.setitem(sys.modules, "chromadb",
                        SimpleNamespace(PersistentClient=lambda path: client))
    monkeypatch.setattr(indexer_mod, "load_all_blocks", lambda: [None] * 5)
    monkeypatch.setattr(embedder_mod, "encoder_fingerprint", lambda: "onnx:abc123def456")


def test_scan_apikey_passes_clean_tree(tmp_path):
    (tmp_path / "sub").mkdir()
    (tmp_path / "sub" / "a.py").write_text("x = 1", encoding="utf-8")
    (tmp_path / "b.json").write_text("{}", encoding="utf-8")
    release._scan_apikey(tmp_path)  # 不抛即通过


def test_scan_apikey_detects_key(tmp_path, capsys):
    (tmp_path / "a.py").write_text(
        'key = "sk-abcdefghijklmnopqrstuvwxyz012345"', encoding="utf-8")
    with pytest.raises(SystemExit) as ei:
        release._scan_apikey(tmp_path)
    assert ei.value.code == 1
    assert "api key" in capsys.readouterr().out


def test_scan_apikey_dies_on_incomplete_scan(tmp_path, monkeypatch, capsys):
    (tmp_path / "a.py").write_text("x = 1", encoding="utf-8")
    real_walk = os.walk

    def walk_with_error(top, **kwargs):
        # 模拟遍历中途的目录级 OSError（长路径/权限），onerror 应被收集并终止
        onerror = kwargs.get("onerror")
        if onerror is not None:
            onerror(OSError(206, "文件名或扩展名太长", str(tmp_path / "deep")))
        yield from real_walk(top, **kwargs)

    monkeypatch.setattr(release.os, "walk", walk_with_error)
    with pytest.raises(SystemExit) as ei:
        release._scan_apikey(tmp_path)
    assert ei.value.code == 1
    assert "未完整覆盖" in capsys.readouterr().out


def test_purity_check_cleans_known_top_level_artifacts(tmp_path):
    root = _make_clean_dist(tmp_path)
    (root / "debug.log").write_text("log", encoding="utf-8")
    (root / "mjs_rapidocr_models").mkdir()
    (root / "mjs_rapidocr_models" / "dummy.onnx").write_bytes(b"x")

    release.purity_check(root)

    assert not (root / "debug.log").exists()
    assert not (root / "mjs_rapidocr_models").exists()


def test_purity_check_dies_on_unknown_top_level_artifact(tmp_path, capsys):
    root = _make_clean_dist(tmp_path)
    (root / "stray_dump.bin").write_bytes(b"x")

    with pytest.raises(SystemExit) as ei:
        release.purity_check(root)
    assert ei.value.code == 1
    assert "stray_dump.bin" in capsys.readouterr().out


@pytest.mark.parametrize("name", [
    "api_profiles.json",
    ".disclaimer_state.json",
    ".onboarding_state.json",
    ".faction_colors.abc.tmp",
])
def test_purity_check_dies_on_forbidden_internal_config(tmp_path, name, capsys):
    root = _make_clean_dist(tmp_path)
    (root / "_internal" / "config" / name).write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit) as ei:
        release.purity_check(root)
    assert ei.value.code == 1
    assert name in capsys.readouterr().out


@pytest.mark.parametrize("name", [
    "card_snapshot.json",
    "card_changes.json",
    "ocr_name_pending_stats.json",
    "ocr_confusion_overrides.json",
    "baike_ignore.json",
    "official_import_pending.json",
])
def test_purity_check_dies_on_forbidden_internal_data(tmp_path, name, capsys):
    root = _make_clean_dist(tmp_path)
    (root / "_internal" / "data" / name).write_text("{}", encoding="utf-8")

    with pytest.raises(SystemExit) as ei:
        release.purity_check(root)
    assert ei.value.code == 1
    assert name in capsys.readouterr().out


def test_stage_smoke_disclaimer_skips_dialog_and_cleans_up(tmp_path):
    root = _make_clean_dist(tmp_path)
    state_file = release._stage_smoke_disclaimer(root)

    assert state_file.is_file()
    assert should_show_disclaimer(state_file) is False

    release.clean_runtime_artifacts(root)
    assert not (root / "config").exists()
    release._assert_dist_top_level_clean(root)


def test_verify_rag_artifacts_checks_bundled_fingerprint(tmp_path, monkeypatch, capsys):
    internal = tmp_path / "mjs_agent" / "_internal"
    onnx_dir = internal / "data" / "rag_models" / "onnx"
    onnx_dir.mkdir(parents=True)
    model_bytes = b"fake-onnx-model-bytes"
    tok_bytes = b'{"tok": true}'
    (onnx_dir / "model.onnx").write_bytes(model_bytes)
    (onnx_dir / "tokenizer.json").write_bytes(tok_bytes)
    model_sha = hashlib.sha256(model_bytes).hexdigest()
    tok_sha = hashlib.sha256(tok_bytes).hexdigest()
    (onnx_dir / "sha256.json").write_text(
        json.dumps({"model.onnx": {"sha256": model_sha}, "tokenizer.json": {"sha256": tok_sha}}),
        encoding="utf-8",
    )
    chroma_db = internal / "data" / "rag_index" / "chroma" / "chroma.sqlite3"
    monkeypatch.setattr(release, "INTERNAL", internal)

    # 指纹一致 → 通过
    _make_chroma_db(chroma_db, f"onnx:{model_sha[:12]}")
    assert release.verify_rag_artifacts() == model_sha[:12]

    # 指纹失配 → 终止发版
    chroma_db.unlink()
    _make_chroma_db(chroma_db, "onnx:deadbeef0000")
    with pytest.raises(SystemExit) as ei:
        release.verify_rag_artifacts()
    assert ei.value.code == 1
    assert "指纹不匹配" in capsys.readouterr().out

    # 缺指纹（旧版索引）→ 终止发版
    chroma_db.unlink()
    _make_chroma_db(chroma_db, None)
    with pytest.raises(SystemExit) as ei:
        release.verify_rag_artifacts()
    assert ei.value.code == 1
    assert "指纹不匹配" in capsys.readouterr().out


def test_verify_rag_index_consistency_passes_when_fingerprint_matches(monkeypatch):
    # 完整发版与 --skip-build 共用的项目侧校验：同源时放行并回传 manifest 素材
    _patch_rag_index(monkeypatch, metadata={"encoder_fingerprint": "onnx:abc123def456"})

    assert release.verify_rag_index_consistency() == (5, "onnx:abc123def456")


def test_verify_rag_index_consistency_dies_on_missing_fingerprint(monkeypatch, capsys):
    # 旧版本构建的无指纹索引：运行期检索会拒绝服务，--skip-build 不重建，必须终止
    _patch_rag_index(monkeypatch, metadata={})

    with pytest.raises(SystemExit) as ei:
        release.verify_rag_index_consistency()
    assert ei.value.code == 1
    assert "缺少编码器指纹" in capsys.readouterr().out


def test_verify_rag_index_consistency_dies_on_fingerprint_mismatch(monkeypatch, capsys):
    # 换过编码器未重建索引：终止，报错带两侧指纹以便判断是哪一侧过期
    _patch_rag_index(monkeypatch, metadata={"encoder_fingerprint": "onnx:oldenc00000"})

    with pytest.raises(SystemExit) as ei:
        release.verify_rag_index_consistency()
    assert ei.value.code == 1
    out = capsys.readouterr().out
    assert "指纹不匹配" in out
    assert "onnx:oldenc00000" in out
    assert "onnx:abc123def456" in out


def test_spec_excludes_and_hiddenimports_stay_in_sync_with_release():
    spec_text = (release.HERE / "mjs_agent.spec").read_text(encoding="utf-8")
    tree = ast.parse(spec_text, filename="mjs_agent.spec")
    assert tree is not None

    for name in release._FORBIDDEN_INTERNAL_CONFIG:
        assert f'"{name}"' in spec_text, f"mjs_agent.spec 缺少 config 排除项 {name}"
    assert '"*.tmp"' in spec_text
    for name in release._FORBIDDEN_INTERNAL_DATA:
        assert f'"{name}"' in spec_text, f"mjs_agent.spec 缺少 DATA_NAMES 排除项 {name}"
    assert '"windows_capture"' in spec_text

