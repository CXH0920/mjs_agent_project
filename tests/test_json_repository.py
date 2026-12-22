"""json_repository 原子写基元测试（唯一临时名 + 失败清理 + 原文件不动）。"""

from __future__ import annotations

import json
from datetime import datetime

import pytest
from src.config.atomic_write import atomic_write_bytes
from src.data import json_repository as repo_module
from src.data.json_repository import atomic_write_json, atomic_write_text, snapshot_to_backups


def test_atomic_write_json_roundtrip(tmp_path) -> None:
    path = tmp_path / "data.json"
    atomic_write_json(path, [{"id": 2, "名": "值"}])

    assert json.loads(path.read_text(encoding="utf-8")) == [{"id": 2, "名": "值"}]
    assert path.read_bytes().endswith(b"\n")
    assert b"\r\n" not in path.read_bytes()
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_json_replaces_existing(tmp_path) -> None:
    path = tmp_path / "data.json"
    path.write_text('["old"]', encoding="utf-8")
    atomic_write_json(path, ["new"])
    assert json.loads(path.read_text(encoding="utf-8")) == ["new"]


def test_atomic_write_json_indent_and_sort_keys(tmp_path) -> None:
    path = tmp_path / "data.json"
    atomic_write_json(path, {"b": 1, "a": 2}, indent=1, sort_keys=True)
    text = path.read_text(encoding="utf-8")
    assert text == '{\n "a": 2,\n "b": 1\n}\n'


def test_atomic_write_json_failure_keeps_old_file_and_cleans_tmp(tmp_path) -> None:
    """序列化失败时原文件不动、临时文件被清理（mkstemp 唯一名不覆盖既有文件）"""
    path = tmp_path / "data.json"
    path.write_text('["old"]', encoding="utf-8")

    with pytest.raises(TypeError):
        atomic_write_json(path, {"bad": object()})

    assert json.loads(path.read_text(encoding="utf-8")) == ["old"]
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_text_roundtrip(tmp_path) -> None:
    path = tmp_path / "conf.env"
    atomic_write_text(path, "A=1\nB=2\n")

    assert path.read_text(encoding="utf-8") == "A=1\nB=2\n"
    assert b"\r\n" not in path.read_bytes()
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_text_failure_keeps_old_file(tmp_path) -> None:
    path = tmp_path / "conf.env"
    path.write_text("OLD=1\n", encoding="utf-8")

    with pytest.raises(TypeError):
        atomic_write_text(path, {"not": "str"})

    assert path.read_text(encoding="utf-8") == "OLD=1\n"
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_bytes_roundtrip(tmp_path) -> None:
    path = tmp_path / "img.png"
    payload = b"\x89PNG\r\n\x1a\n" + bytes(range(256))

    atomic_write_bytes(path, payload)

    assert path.read_bytes() == payload
    assert not list(tmp_path.glob("*.tmp"))


def test_atomic_write_bytes_failure_keeps_old_file_and_cleans_tmp(tmp_path) -> None:
    """字节写盘中途失败时原文件不动、临时文件被清理（与 json/text 变体同纪律）"""
    path = tmp_path / "img.png"
    path.write_bytes(b"OLD")

    with pytest.raises(TypeError):
        atomic_write_bytes(path, {"not": "bytes"})

    assert path.read_bytes() == b"OLD"
    assert not list(tmp_path.glob("*.tmp"))


def test_fixed_tmp_name_no_longer_used(tmp_path) -> None:
    """改造点：不再使用固定名 `{stem}.tmp`——旧实现下两个写者会同开同名
    临时文件互相截断；mkstemp 唯一名后临时文件彼此不可见。
    （注：同一目标的 replace 竞争在 Windows 上仍需调用方锁/is_busy 守卫，
    这不属于本基元的职责。）"""
    path = tmp_path / "shared.json"
    atomic_write_json(path, [{"ok": True}])

    assert json.loads(path.read_text(encoding="utf-8")) == [{"ok": True}]
    assert not (tmp_path / "shared.json.tmp").exists()


def test_concurrent_writers_to_distinct_targets_do_not_interfere(tmp_path) -> None:
    import threading

    errors: list[Exception] = []

    def writer(tag: str) -> None:
        try:
            atomic_write_json(tmp_path / f"out-{tag}.json", [{"writer": tag}])
        except Exception as exc:  # noqa: BLE001 - 测试收集线程内异常
            errors.append(exc)

    threads = [threading.Thread(target=writer, args=(f"w{i}",)) for i in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert errors == []
    for i in range(8):
        assert json.loads((tmp_path / f"out-w{i}.json").read_text(encoding="utf-8")) == [
            {"writer": f"w{i}"}
        ]
    assert not list(tmp_path.glob("*.tmp"))


# ── snapshot_to_backups（写前快照与轮转） ─────────────────────────────


def test_snapshot_creates_backup_matchable_by_diff_glob(tmp_path) -> None:
    """快照命名必须能被 diff_source_data.newest_backup 的 {stem}-*.json glob 命中"""
    path = tmp_path / "heroes.json"
    path.write_text('{"v": 1}', encoding="utf-8")

    backup = snapshot_to_backups(path)

    assert backup is not None and backup.exists()
    assert backup.parent == tmp_path / "backups"
    assert json.loads(backup.read_text(encoding="utf-8")) == {"v": 1}
    hits = sorted((tmp_path / "backups").glob("heroes-*.json"))
    assert hits == [backup]


def test_snapshot_rotation_keeps_newest(tmp_path) -> None:
    path = tmp_path / "guides.json"
    path.write_text("v0", encoding="utf-8")
    for i in range(5):
        snapshot_to_backups(path, keep=2)
        path.write_text(f"v{i + 1}", encoding="utf-8")

    backups = sorted((tmp_path / "backups").glob("guides-*.json"))
    assert len(backups) == 2
    assert [b.read_text(encoding="utf-8") for b in backups] == ["v3", "v4"]


class _FrozenDatetime(datetime):
    """时钟停在同一个微秒：模拟 Windows 上约 1ms 的时钟粒度内的连续快照。"""

    @classmethod
    def now(cls, tz=None):
        return datetime(2026, 12, 22, 12, 0, 0, 123456)


def test_snapshot_same_timestamp_never_overwrites(tmp_path, monkeypatch) -> None:
    """同一时间戳内的第二次快照不得覆盖前一份（此前同名即静默覆盖）：文件名微秒位顺延，
    仍按时间可排序，轮转清掉的才是真正最旧的一份。"""
    monkeypatch.setattr(repo_module, "datetime", _FrozenDatetime)
    path = tmp_path / "cards.json"
    for index in range(3):
        path.write_text(json.dumps({"rev": index}), encoding="utf-8")
        snapshot_to_backups(path, keep=2)

    backups = sorted((tmp_path / "backups").glob("cards-[0-9]*.json"))
    assert [json.loads(b.read_text(encoding="utf-8"))["rev"] for b in backups] == [1, 2]


def test_snapshot_never_deletes_corrupt_or_manual_rescue_files(tmp_path) -> None:
    path = tmp_path / "baike_snapshot.json"
    path.write_text("cur", encoding="utf-8")
    rescue = tmp_path / "backups"
    rescue.mkdir()
    (rescue / "baike_snapshot.corrupt-20260918-000000-000000.json").write_text("corrupt", encoding="utf-8")
    (rescue / "baike_snapshot_polluted_20260813_133906.json").write_text("rescued", encoding="utf-8")

    for _ in range(12):
        snapshot_to_backups(path, keep=3)

    assert (rescue / "baike_snapshot.corrupt-20260918-000000-000000.json").exists()
    assert (rescue / "baike_snapshot_polluted_20260813_133906.json").exists()
    assert len(list(rescue.glob("baike_snapshot-[0-9]*.json"))) == 3


def test_snapshot_missing_source_is_noop(tmp_path) -> None:
    assert snapshot_to_backups(tmp_path / "absent.json") is None
    assert not (tmp_path / "backups").exists()


def test_read_root_preserves_corrupt_file_to_backups(tmp_path) -> None:
    """回归：加载损坏 JSON 时先按原字节留底到 backups——save() 不校验
    available，坏文件加载后的任意一次保存会把空数据原子覆盖上去。"""
    from src.data.json_repository import JsonRepository

    path = tmp_path / "cards.json"
    path.write_text('{"broken": ', encoding="utf-8")

    repo = JsonRepository(path)
    root, ok = repo._read_root()

    assert ok is False and root is None
    backups = sorted((tmp_path / "backups").glob("cards-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == '{"broken": '


def test_read_root_missing_file_creates_no_backup(tmp_path) -> None:
    from src.data.json_repository import JsonRepository

    repo = JsonRepository(tmp_path / "absent.json")
    root, ok = repo._read_root()

    assert ok is False and root is None
    assert not (tmp_path / "backups").exists()


def test_issue_error_preserves_bad_file_once_per_load_cycle(tmp_path) -> None:
    """回归（VUL-B4-001）：逐条 ValidationError 与整体读失败同构——坏记录
    被跳过后任意一次保存会把它永久覆盖掉，error 首次出现时按原字节留底，
    同一加载周期内不重复备份。"""
    from src.data.json_repository import JsonRepository

    path = tmp_path / "schema.json"
    path.write_text('{"broken": ', encoding="utf-8")
    repo = JsonRepository(path)

    repo._issue("error", "invalid_record", "坏记录")
    repo._issue("error", "duplicate_key", "重复键")

    backups = sorted((tmp_path / "backups").glob("schema-*.json"))
    assert len(backups) == 1
    assert backups[0].read_text(encoding="utf-8") == '{"broken": '

    # 下一加载周期重置标志后可再次留底（文件内容可能已变化）
    repo._corrupt_preserved = False
    repo._issue("error", "invalid_record", "又坏了一条")
    assert len(sorted((tmp_path / "backups").glob("schema-*.json"))) == 2


def test_save_payload_guard_rejects_overwrite_after_load_error(tmp_path) -> None:
    """回归（VUL-B4-001）：加载存在 error 时拒绝覆盖保存——内存库是残缺
    子集，继续保存会静默丢弃坏记录；重新加载干净数据后恢复可保存。"""
    from src.data.json_repository import JsonRepository

    path = tmp_path / "cards.json"
    path.write_text('{"broken": ', encoding="utf-8")
    repo = JsonRepository(path)
    repo._read_root()

    with pytest.raises(RuntimeError, match="禁止覆盖保存"):
        repo.save_payload({"cards": []})
    assert path.read_text(encoding="utf-8") == '{"broken": '

    path.write_text('{"cards": []}', encoding="utf-8")
    assert repo._read_root() == ({"cards": []}, True)
    repo.save_payload({"cards": [], "extra": True})
    assert json.loads(path.read_text(encoding="utf-8")) == {"cards": [], "extra": True}
