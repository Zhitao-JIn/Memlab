"""JsonlTranscriptStore 公开契约、文件布局、并发、损坏拒绝与重开一致性测试。"""

from __future__ import annotations

import logging
import struct
import zoneinfo
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

import pytest

from memlab.transcript import (
    JsonlTranscriptStore,
    TranscriptScopeMismatchError,
    TranscriptStoreError,
    TranscriptTaskNotFoundError,
)
from memlab.transcript.interface import TranscriptStoreProtocol
from memlab.transcript.schemas import MetadataPair, TranscriptEvent


def test_append_list_ordering_defaults_and_file_layout(tmp_path: Path) -> None:
    """验证每任务单文件 JSONL 布局、seq 等于物理行号、默认字段补齐与重复追加。"""
    root_dir = tmp_path / "transcripts"
    store: TranscriptStoreProtocol = JsonlTranscriptStore(str(root_dir))
    assert root_dir.is_dir()

    # step 1: 追加 task，校验 event_id/seq/occurred_at 补齐、原模型不变与独占文件落盘
    pending_task = TranscriptEvent(kind="task", scope="session/alpha", text="open chest")
    persisted_task = store.append(pending_task)
    assert pending_task.event_id is None
    assert pending_task.seq is None
    assert pending_task.occurred_at is None

    assert persisted_task.event_id is not None
    UUID(persisted_task.event_id)
    assert persisted_task.seq == 0
    assert persisted_task.scope == "session/alpha"
    assert persisted_task.occurred_at is not None
    assert persisted_task.occurred_at.tzinfo == UTC

    task_file = root_dir / f"{persisted_task.event_id}.jsonl"
    assert task_file.is_file()
    assert store.list_by_task(persisted_task.event_id) == [persisted_task]

    # step 2: 追加 detail、重复 detail、估计 result 与验证 result
    pending_detail = TranscriptEvent(
        kind="detail",
        task_id=persisted_task.event_id,
        text="found brass key",
    )
    persisted_detail = store.append(pending_detail)
    assert persisted_detail.seq == 1
    assert persisted_detail.scope == "session/alpha"

    persisted_detail_dup = store.append(pending_detail)
    assert persisted_detail_dup.seq == 2
    assert persisted_detail_dup.event_id != persisted_detail.event_id

    persisted_est = store.append(
        TranscriptEvent(
            kind="result",
            task_id=persisted_task.event_id,
            scope="session/alpha",
            estimated_result="success",
            estimated_reason="chest unlocked",
        )
    )
    assert persisted_est.seq == 3

    persisted_ver = store.append(
        TranscriptEvent(
            kind="result",
            task_id=persisted_task.event_id,
            verified_result="failure",
            verified_reason="chest was trapped",
            verifier="mechanical",
        )
    )
    assert persisted_ver.seq == 4

    records = store.list_by_task(persisted_task.event_id)
    assert records == [
        persisted_task,
        persisted_detail,
        persisted_detail_dup,
        persisted_est,
        persisted_ver,
    ]
    assert [item.seq for item in records] == [0, 1, 2, 3, 4]

    raw_bytes = task_file.read_bytes()
    assert b"\r" not in raw_bytes
    assert raw_bytes.endswith(b"\n")
    assert raw_bytes.count(b"\n") == 5

    raw_text = raw_bytes.decode("utf-8")
    assert raw_text.endswith("\n")
    assert len(raw_text.splitlines()) == 5


def test_subtask_independent_file_and_direct_children_isolation(tmp_path: Path) -> None:
    """验证子任务校验父任务后创建独立 JSONL 文件并从 0 计序。"""
    root_dir = tmp_path / "transcripts"
    store = JsonlTranscriptStore(root_dir)
    parent = store.append(TranscriptEvent(kind="task", scope="session/1", text="parent task"))
    assert parent.event_id is not None
    parent_detail = store.append(
        TranscriptEvent(kind="detail", task_id=parent.event_id, text="parent step")
    )

    subtask = store.append(
        TranscriptEvent(
            kind="task",
            scope="session/1/sub",
            parent_task_id=parent.event_id,
            text="child task",
        )
    )
    assert subtask.event_id is not None
    assert subtask.seq == 0
    assert subtask.parent_task_id == parent.event_id
    assert (root_dir / f"{subtask.event_id}.jsonl").is_file()

    sub_detail = store.append(
        TranscriptEvent(kind="detail", task_id=subtask.event_id, text="child step")
    )
    assert sub_detail.seq == 1

    assert store.list_by_task(parent.event_id) == [parent, parent_detail]
    assert store.list_by_task(subtask.event_id) == [subtask, sub_detail]


def test_reopen_roundtrip_preserves_all_fields_metadata_order_and_timestamp(
    tmp_path: Path,
) -> None:
    """验证重新创建存储实例后全部字段（含元数据顺序、载荷与显式时间）一致。"""
    root_dir = tmp_path / "transcripts"
    explicit_tz = timezone(timedelta(hours=8))
    task_time = datetime(2026, 12, 12, 10, 0, 0, tzinfo=explicit_tz)
    detail_time = datetime(2026, 12, 12, 10, 5, 30, tzinfo=UTC)

    store_v1 = JsonlTranscriptStore(root_dir)
    task = store_v1.append(
        TranscriptEvent(
            kind="task",
            scope="world/room-1",
            text="inspect altar",
            metadata=(
                MetadataPair(key="z_last", value="1"),
                MetadataPair(key="a_first", value="2"),
                MetadataPair(key="z_last", value="3"),
            ),
            payload_json='{"room":"altar","items":[1,2]}',
            occurred_at=task_time,
        )
    )
    assert task.event_id is not None
    detail = store_v1.append(
        TranscriptEvent(
            kind="detail",
            task_id=task.event_id,
            text="noticed inscription",
            metadata=(MetadataPair(key="clue", value="rune"),),
            payload_json='{"confidence":0.9}',
            occurred_at=detail_time,
        )
    )

    store_reopened = JsonlTranscriptStore(root_dir)
    restored = store_reopened.list_by_task(task.event_id)
    assert restored == [task, detail]
    assert restored[0].metadata == task.metadata
    assert restored[0].payload_json == '{"room":"altar","items":[1,2]}'
    assert restored[0].occurred_at == task_time
    assert restored[1].occurred_at == detail_time


def test_reference_path_and_scope_errors_do_not_append(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证非法路径、缺失引用、非普通文件与 scope 不一致时的具名错误且不写入。"""
    root_dir = tmp_path / "transcripts"
    store = JsonlTranscriptStore(root_dir)
    task = store.append(TranscriptEvent(kind="task", scope="scope/a", text="root"))
    assert task.event_id is not None
    detail = store.append(
        TranscriptEvent(kind="detail", task_id=task.event_id, text="step 1")
    )
    assert detail.event_id is not None

    # step 1: 路径穿越、非法格式、不存在或指向 detail 的 task_id 均抛 TranscriptTaskNotFoundError
    missing_uuid = str(uuid4())
    for bad_id in ("../escape", "nested/id", "not-a-uuid", missing_uuid, detail.event_id):
        with pytest.raises(TranscriptTaskNotFoundError) as exc_info:
            store.append(TranscriptEvent(kind="detail", task_id=bad_id, text="nope"))
        assert exc_info.value.task_id == bad_id

        with pytest.raises(TranscriptTaskNotFoundError):
            store.list_by_task(bad_id)

        with pytest.raises(TranscriptTaskNotFoundError):
            store.append(
                TranscriptEvent(
                    kind="task",
                    scope="scope/a",
                    parent_task_id=bad_id,
                    text="bad parent",
                )
            )

    # step 2: 拒绝目录或符号链接伪装成任务文件（目标文件本身内容完全合法，仅因类型/链接被拒绝）
    dir_uuid = str(uuid4())
    (root_dir / f"{dir_uuid}.jsonl").mkdir()
    with pytest.raises(TranscriptStoreError):
        store.list_by_task(dir_uuid)

    outside_store = JsonlTranscriptStore(tmp_path / "outside_root")
    outside_task = outside_store.append(
        TranscriptEvent(kind="task", scope="scope/a", text="valid external task")
    )
    assert outside_task.event_id is not None
    outside_uuid = outside_task.event_id
    outside_file = tmp_path / "outside_root" / f"{outside_uuid}.jsonl"
    outside_bytes = outside_file.read_bytes()

    symlink_path = root_dir / f"{outside_uuid}.jsonl"
    try:
        symlink_path.symlink_to(outside_file)
    except OSError:
        symlink_path.write_bytes(outside_bytes)
        orig_is_symlink = Path.is_symlink
        monkeypatch.setattr(
            Path,
            "is_symlink",
            lambda self: True if self == symlink_path else orig_is_symlink(self),
        )
    with pytest.raises(TranscriptStoreError):
        store.list_by_task(outside_uuid)
    with pytest.raises(TranscriptStoreError):
        store.append(TranscriptEvent(kind="detail", task_id=outside_uuid, text="via symlink"))
    assert outside_file.read_bytes() == outside_bytes

    # step 3: scope 不一致时抛 TranscriptScopeMismatchError 且不追加
    with pytest.raises(TranscriptScopeMismatchError) as scope_exc:
        store.append(
            TranscriptEvent(
                kind="detail",
                task_id=task.event_id,
                scope="scope/b",
                text="wrong scope",
            )
        )
    assert scope_exc.value.task_id == task.event_id
    assert scope_exc.value.provided_scope == "scope/b"
    assert scope_exc.value.task_scope == "scope/a"

    assert store.list_by_task(task.event_id) == [task, detail]
    after_valid = store.append(
        TranscriptEvent(kind="detail", task_id=task.event_id, text="step 2")
    )
    assert after_valid.seq == 2


def test_corrupted_and_incomplete_lines_reject_read_and_append_without_mutation(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """验证根目录异常、损坏行与半行均抛 TranscriptStoreError、不改文件并记结构化日志。"""
    # step 1: 目标根目录已存在为普通文件或含空字符时构造抛 TranscriptStoreError
    file_as_root = tmp_path / "not_a_dir"
    file_as_root.write_text("occupied", encoding="utf-8")
    with pytest.raises(TranscriptStoreError):
        JsonlTranscriptStore(file_as_root)
    with pytest.raises(TranscriptStoreError) as nul_exc:
        JsonlTranscriptStore("bad\x00root")
    assert nul_exc.value.__cause__ is not None

    root_dir = tmp_path / "transcripts"
    store = JsonlTranscriptStore(root_dir)
    task = store.append(TranscriptEvent(kind="task", scope="scope/c", text="secret body text"))
    assert task.event_id is not None
    task_file = root_dir / f"{task.event_id}.jsonl"
    valid_bytes = task_file.read_bytes()

    bad_bool_seq_line = (
        f'{{"kind":"detail","event_id":"{uuid4()}","seq":true,"scope":"scope/c",'
        f'"task_id":"{task.event_id}","text":"x","occurred_at":"2026-12-13T00:00:00+00:00"}}\n'
    ).encode()
    bad_str_seq_line = (
        f'{{"kind":"detail","event_id":"{uuid4()}","seq":"1","scope":"scope/c",'
        f'"task_id":"{task.event_id}","text":"x","occurred_at":"2026-12-13T00:00:00+00:00"}}\n'
    ).encode()
    deeply_nested_line = b'{"a":' * 1500 + b"1" + b"}" * 1500 + b"\n"

    corrupted_variants: tuple[bytes, ...] = (
        b"",
        valid_bytes + b"\n",
        valid_bytes + b"{not-json}\n",
        valid_bytes + b'{"kind":"detail"}\n',
        valid_bytes + b'{"incomplete": true',
        b"\xff\xfe\xfd\n",
        valid_bytes + bad_bool_seq_line,
        valid_bytes + bad_str_seq_line,
        valid_bytes + deeply_nested_line,
    )

    with caplog.at_level(logging.WARNING, logger="memlab.transcript"):
        for bad_bytes in corrupted_variants:
            caplog.clear()
            task_file.write_bytes(bad_bytes)

            with pytest.raises(TranscriptStoreError) as read_exc:
                store.list_by_task(task.event_id)
            assert read_exc.value.__cause__ is not None
            assert task_file.read_bytes() == bad_bytes

            with pytest.raises(TranscriptStoreError) as append_exc:
                store.append(
                    TranscriptEvent(kind="detail", task_id=task.event_id, text="should not append")
                )
            assert append_exc.value.__cause__ is not None
            assert task_file.read_bytes() == bad_bytes

            with pytest.raises(TranscriptStoreError):
                store.append(
                    TranscriptEvent(
                        kind="task",
                        scope="scope/c",
                        parent_task_id=task.event_id,
                        text="child of corrupt",
                    )
                )

            assert caplog.records
            for rec in caplog.records:
                msg = rec.getMessage()
                assert msg.startswith("transcript_store_failed op=")
                assert "error_type=" in msg
                assert "secret body text" not in msg
                assert "should not append" not in msg


def test_same_instance_multithreaded_appends_produce_unique_contiguous_sequences(
    tmp_path: Path,
) -> None:
    """验证同一实例多线程并发追加同一任务时 seq 唯一且严格递增无缺口。"""
    store = JsonlTranscriptStore(tmp_path / "transcripts")
    task = store.append(TranscriptEvent(kind="task", scope="scope/conc", text="concurrent"))
    assert task.event_id is not None
    task_id = task.event_id

    worker_count = 16

    def _append_worker(idx: int) -> TranscriptEvent:
        return store.append(
            TranscriptEvent(kind="detail", task_id=task_id, text=f"worker-{idx}")
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        appended = list(pool.map(_append_worker, range(worker_count)))

    assert len({item.event_id for item in appended}) == worker_count
    assert sorted(item.seq for item in appended if item.seq is not None) == list(
        range(1, worker_count + 1)
    )
    all_events = store.list_by_task(task_id)
    assert [item.seq for item in all_events] == list(range(0, worker_count + 1))


def test_unicode_line_separators_survive_reopen_and_subsequent_append(tmp_path: Path) -> None:
    """验证正文与元数据中的 U+2028/U+2029 在重开与再次追加时不被误判为 JSONL 行界。"""
    root_dir = tmp_path / "unicode_sep"
    store_v1 = JsonlTranscriptStore(root_dir)
    tricky_text = "line1\u2028line2\u2029end"
    task = store_v1.append(
        TranscriptEvent(
            kind="task",
            scope="scope/unicode",
            text=tricky_text,
            metadata=(MetadataPair(key="sep", value="a\u2028b\u2029c"),),
        )
    )
    assert task.event_id is not None

    store_v2 = JsonlTranscriptStore(root_dir)
    assert store_v2.list_by_task(task.event_id) == [task]

    detail = store_v2.append(
        TranscriptEvent(
            kind="detail",
            task_id=task.event_id,
            text="second\u2028step",
        )
    )
    assert detail.seq == 1
    assert store_v2.list_by_task(task.event_id) == [task, detail]


def test_cross_instance_concurrent_appends_and_reads_share_root_lock(tmp_path: Path) -> None:
    """验证同进程内指向同一根目录的多个实例并发追加与读取保持 seq 连续与快照一致。"""
    root_dir = tmp_path / "shared_lock"
    bootstrap_store = JsonlTranscriptStore(root_dir)
    task = bootstrap_store.append(TranscriptEvent(kind="task", scope="scope/shared", text="root"))
    assert task.event_id is not None
    task_id = task.event_id

    writer_count = 12

    def _writer(idx: int) -> TranscriptEvent:
        worker_store = JsonlTranscriptStore(root_dir)
        return worker_store.append(
            TranscriptEvent(kind="detail", task_id=task_id, text=f"cross-{idx}")
        )

    def _reader(_idx: int) -> list[int]:
        reader_store = JsonlTranscriptStore(root_dir)
        events = reader_store.list_by_task(task_id)
        return [item.seq for item in events if item.seq is not None]

    with ThreadPoolExecutor(max_workers=6) as pool:
        write_futures = [pool.submit(_writer, i) for i in range(writer_count)]
        read_futures = [pool.submit(_reader, i) for i in range(writer_count)]
        written = [fut.result() for fut in write_futures]
        snapshots = [fut.result() for fut in read_futures]

    assert sorted(item.seq for item in written if item.seq is not None) == list(
        range(1, writer_count + 1)
    )
    for seqs in snapshots:
        assert seqs == list(range(len(seqs)))
    final_events = bootstrap_store.list_by_task(task_id)
    assert [item.seq for item in final_events] == list(range(0, writer_count + 1))


def test_reopen_preserves_subminute_timezone_offset(tmp_path: Path) -> None:
    """验证带秒级 UTC 偏移的显式 occurred_at 在重开存储后完整保留。"""
    root_dir = tmp_path / "tz_offset"
    second_offset = timedelta(hours=1, minutes=2, seconds=3)
    explicit_tz = timezone(second_offset)
    task_time = datetime(2026, 12, 12, 10, 0, 0, 123456, tzinfo=explicit_tz)

    store = JsonlTranscriptStore(root_dir)
    task = store.append(
        TranscriptEvent(
            kind="task",
            scope="scope/tz",
            text="precise offset",
            occurred_at=task_time,
        )
    )
    assert task.event_id is not None

    reopened = JsonlTranscriptStore(root_dir)
    restored = reopened.list_by_task(task.event_id)
    assert restored == [task]
    assert restored[0].occurred_at == task_time
    assert restored[0].occurred_at is not None
    assert restored[0].occurred_at.utcoffset() == second_offset


def test_relative_root_dir_survives_working_directory_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证构造时传入相对路径，切换工作目录后同一实例仍读写原根目录。"""
    orig_dir = tmp_path / "orig"
    other_dir = tmp_path / "other"
    orig_dir.mkdir()
    other_dir.mkdir()

    monkeypatch.chdir(orig_dir)
    store = JsonlTranscriptStore("rel_transcripts")
    task = store.append(TranscriptEvent(kind="task", scope="scope/rel", text="before chdir"))
    assert task.event_id is not None

    monkeypatch.chdir(other_dir)
    detail = store.append(
        TranscriptEvent(kind="detail", task_id=task.event_id, text="after chdir")
    )
    assert store.list_by_task(task.event_id) == [task, detail]
    assert (orig_dir / "rel_transcripts" / f"{task.event_id}.jsonl").is_file()
    assert not (other_dir / "rel_transcripts").exists()


def test_reopen_preserves_fold(tmp_path: Path) -> None:
    """验证 fold=1 在重开存储后完整还原且比较相等。"""
    root_dir = tmp_path / "fold_store"
    aware_fold = datetime(2026, 10, 25, 2, 30, 0, tzinfo=timezone(timedelta(hours=1)), fold=1)
    naive_fold = datetime(2026, 10, 25, 2, 30, 0, fold=1)

    store = JsonlTranscriptStore(root_dir)
    task = store.append(
        TranscriptEvent(
            kind="task",
            scope="scope/fold",
            text="aware fold",
            occurred_at=aware_fold,
        )
    )
    assert task.event_id is not None
    detail = store.append(
        TranscriptEvent(
            kind="detail",
            task_id=task.event_id,
            text="naive fold",
            occurred_at=naive_fold,
        )
    )

    reopened = JsonlTranscriptStore(root_dir)
    restored = reopened.list_by_task(task.event_id)
    assert restored == [task, detail]
    assert restored[0].occurred_at is not None
    assert restored[0].occurred_at.fold == 1
    assert restored[1].occurred_at is not None
    assert restored[1].occurred_at.fold == 1


def _build_cet_tzif2_bytes() -> bytes:
    """构造仅依赖 POSIX 规则的最小合法 TZif2 二进制数据（模拟 Europe/Berlin DST）。"""
    header = b"TZif2" + b"\x00" * 15 + struct.pack(">6I", 0, 0, 0, 0, 1, 4)
    ttinfo = struct.pack(">iBB", 3600, 0, 0)
    abbrev = b"CET\x00"
    v1_block = header + ttinfo + abbrev
    v2_block = header + ttinfo + abbrev
    footer = b"\nCET-1CEST,M3.5.0,M10.5.0/3\n"
    return v1_block + v2_block + footer


@pytest.fixture()
def deterministic_berlin_tzpath(tmp_path: Path) -> Iterator[None]:
    """为当前进程提供确定性的 Europe/Berlin TZif2 夹具并隔离 TZPATH 缓存。"""
    tz_root = tmp_path / "tzdata"
    berlin_file = tz_root / "Europe" / "Berlin"
    berlin_file.parent.mkdir(parents=True, exist_ok=True)
    berlin_file.write_bytes(_build_cet_tzif2_bytes())

    previous_tzpath = zoneinfo.TZPATH
    zoneinfo.reset_tzpath([str(tz_root)])
    ZoneInfo.clear_cache()
    try:
        yield
    finally:
        zoneinfo.reset_tzpath(previous_tzpath)
        ZoneInfo.clear_cache()


def test_reopen_preserves_named_timezone_and_fold(
    tmp_path: Path,
    deterministic_berlin_tzpath: None,
) -> None:
    """验证命名时区（ZoneInfo）与 fold=1 在重开存储后完整还原且比较相等。"""
    del deterministic_berlin_tzpath
    berlin = ZoneInfo("Europe/Berlin")
    root_dir = tmp_path / "zoneinfo_fold"
    first_occurrence = datetime(2026, 10, 25, 2, 30, 0, tzinfo=berlin, fold=0)
    second_occurrence = datetime(2026, 10, 25, 2, 30, 0, tzinfo=berlin, fold=1)

    store = JsonlTranscriptStore(root_dir)
    task = store.append(
        TranscriptEvent(
            kind="task",
            scope="scope/dst",
            text="dst transition",
            occurred_at=second_occurrence,
        )
    )
    assert task.event_id is not None
    detail = store.append(
        TranscriptEvent(
            kind="detail",
            task_id=task.event_id,
            text="earlier fold",
            occurred_at=first_occurrence,
        )
    )

    reopened = JsonlTranscriptStore(root_dir)
    restored = reopened.list_by_task(task.event_id)
    assert restored == [task, detail]

    restored_task, restored_detail = restored
    assert restored_task.occurred_at == second_occurrence
    assert restored_task.occurred_at is not None
    assert restored_task.occurred_at.tzinfo == berlin
    assert restored_task.occurred_at.fold == 1
    assert restored_task.occurred_at.utcoffset() == timedelta(hours=1)

    assert restored_detail.occurred_at == first_occurrence
    assert restored_detail.occurred_at is not None
    assert restored_detail.occurred_at.tzinfo == berlin
    assert restored_detail.occurred_at.fold == 0
    assert restored_detail.occurred_at.utcoffset() == timedelta(hours=2)


def test_snapshot_returns_empty_and_sorted_events_and_rejects_corrupt_candidates(
    tmp_path: Path,
) -> None:
    """验证 snapshot 返回空库空元组、按任务 UUID 与 seq 排序，并拒绝损坏或非法候选对象。"""
    store = JsonlTranscriptStore(tmp_path / "transcripts")
    assert store.snapshot() == ()

    t1 = store.append(TranscriptEvent(kind="task", scope="s/1", text="t1"))
    t2 = store.append(TranscriptEvent(kind="task", scope="s/2", text="t2"))
    assert t1.event_id is not None and t2.event_id is not None
    d1 = store.append(TranscriptEvent(kind="detail", task_id=t1.event_id, text="d1"))

    # 非规范名称文件被忽略
    (tmp_path / "transcripts" / "notes.txt").write_text("ignore", encoding="utf-8")

    snap = store.snapshot()
    expected_ids = sorted([t1.event_id, t2.event_id])
    if expected_ids[0] == t1.event_id:
        assert snap == (t1, d1, t2)
    else:
        assert snap == (t2, t1, d1)

    # 非法候选目录 <uuid>.jsonl 触发 TranscriptStoreError
    bad_dir = tmp_path / "transcripts" / f"{uuid4()}.jsonl"
    bad_dir.mkdir()
    with pytest.raises(TranscriptStoreError):
        store.snapshot()
