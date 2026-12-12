"""SqliteTranscriptStore 公开契约、事务一致性、并发与故障翻译测试。"""

from __future__ import annotations

import sqlite3
import struct
import zoneinfo
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta, timezone
from pathlib import Path
from uuid import UUID
from zoneinfo import ZoneInfo

import pytest

from memlab.transcript import (
    SqliteTranscriptStore,
    TranscriptScopeMismatchError,
    TranscriptStoreError,
    TranscriptTaskNotFoundError,
)
from memlab.transcript.interface import TranscriptStoreProtocol
from memlab.transcript.schema import MetadataPair, TranscriptEvent


def test_append_list_ordering_defaults_and_duplicate_append(tmp_path: Path) -> None:
    """验证同任务 seq 升序、默认字段补齐、原入参不变、仅任务列表及重复追加。"""
    db_path = tmp_path / "transcript.sqlite"
    store: TranscriptStoreProtocol = SqliteTranscriptStore(str(db_path))

    # step 1: 追加 task，校验 event_id/seq/occurred_at 补齐且原模型不变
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
    assert store.list_by_task(persisted_task.event_id) == [persisted_task]

    # step 2: 追加省略 scope 的 detail、匹配 scope 的估计 result 与验证 result
    pending_detail = TranscriptEvent(
        kind="detail",
        task_id=persisted_task.event_id,
        text="found brass key",
    )
    persisted_detail = store.append(pending_detail)
    assert persisted_detail.seq == 1
    assert persisted_detail.scope == "session/alpha"

    # 重复追加同一待写入记录应产生两条不同 event_id 的记录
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


def test_subtask_independent_sequence_and_direct_children_isolation(tmp_path: Path) -> None:
    """验证子任务校验父任务后独立计序，且 list_by_task 仅返回直属记录。"""
    store = SqliteTranscriptStore(tmp_path / "transcript.sqlite")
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

    sub_detail = store.append(
        TranscriptEvent(kind="detail", task_id=subtask.event_id, text="child step")
    )
    assert sub_detail.seq == 1

    assert store.list_by_task(parent.event_id) == [parent, parent_detail]
    assert store.list_by_task(subtask.event_id) == [subtask, sub_detail]


def test_reopen_roundtrip_preserves_all_fields_metadata_order_and_timestamp(
    tmp_path: Path,
) -> None:
    """验证重新打开数据库后全部字段（含元数据顺序、载荷与显式时间）一致。"""
    db_path = tmp_path / "transcript.sqlite"
    explicit_tz = timezone(timedelta(hours=8))
    task_time = datetime(2026, 12, 12, 10, 0, 0, tzinfo=explicit_tz)
    detail_time = datetime(2026, 12, 12, 10, 5, 30, tzinfo=UTC)

    store_v1 = SqliteTranscriptStore(db_path)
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

    store_reopened = SqliteTranscriptStore(db_path)
    restored = store_reopened.list_by_task(task.event_id)
    assert restored == [task, detail]
    assert restored[0].metadata == task.metadata
    assert restored[0].payload_json == '{"room":"altar","items":[1,2]}'
    assert restored[0].occurred_at == task_time
    assert restored[1].occurred_at == detail_time


def test_reference_and_scope_errors_do_not_append(tmp_path: Path) -> None:
    """验证引用错误与 scope 不一致时抛出对应具名错误且不写入任何记录。"""
    store = SqliteTranscriptStore(tmp_path / "transcript.sqlite")
    task = store.append(TranscriptEvent(kind="task", scope="scope/a", text="root"))
    assert task.event_id is not None
    detail = store.append(
        TranscriptEvent(kind="detail", task_id=task.event_id, text="step 1")
    )
    assert detail.event_id is not None

    # step 1: 引用不存在或指向非 task 记录时抛 TranscriptTaskNotFoundError
    with pytest.raises(TranscriptTaskNotFoundError) as missing_exc:
        store.append(
            TranscriptEvent(kind="detail", task_id="missing-task", text="nope")
        )
    assert missing_exc.value.task_id == "missing-task"

    with pytest.raises(TranscriptTaskNotFoundError) as non_task_exc:
        store.append(
            TranscriptEvent(
                kind="result",
                task_id=detail.event_id,
                estimated_result="unknown",
                estimated_reason="bad ref",
            )
        )
    assert non_task_exc.value.task_id == detail.event_id

    with pytest.raises(TranscriptTaskNotFoundError):
        store.append(
            TranscriptEvent(
                kind="task",
                scope="scope/a",
                parent_task_id=detail.event_id,
                text="bad parent",
            )
        )

    with pytest.raises(TranscriptTaskNotFoundError):
        store.list_by_task("missing-task")

    with pytest.raises(TranscriptTaskNotFoundError):
        store.list_by_task(detail.event_id)

    # step 2: scope 不一致时抛 TranscriptScopeMismatchError 且不追加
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


def test_sqlite_errors_and_corrupted_rows_translate_to_store_error(tmp_path: Path) -> None:
    """验证 sqlite3 故障与损坏记录行均翻译为 TranscriptStoreError。"""
    # step 1: 父目录不存在或路径为目录时初始化失败并翻译为 TranscriptStoreError
    missing_parent_db = tmp_path / "missing_dir" / "transcript.sqlite"
    with pytest.raises(TranscriptStoreError) as init_exc:
        SqliteTranscriptStore(missing_parent_db)
    assert init_exc.value.__cause__ is not None

    with pytest.raises(TranscriptStoreError):
        SqliteTranscriptStore(tmp_path)

    # step 2: 写入损坏记录（非法 JSON、待写入态 JSON、索引列不一致）
    db_path = tmp_path / "corrupt.sqlite"
    store = SqliteTranscriptStore(db_path)
    task = store.append(TranscriptEvent(kind="task", scope="scope/c", text="valid task"))
    assert task.event_id is not None

    with sqlite3.connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO transcript_events (
                event_id, owner_task_id, seq, kind, scope, event_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("corrupt-json", task.event_id, 1, "detail", "scope/c", "{not-json"),
        )
        conn.commit()

    with pytest.raises(TranscriptStoreError) as bad_json_exc:
        store.list_by_task(task.event_id)
    assert bad_json_exc.value.__cause__ is not None

    # 构造“待写入态”JSON 落库场景
    pending_db_path = tmp_path / "pending_row.sqlite"
    pending_store = SqliteTranscriptStore(pending_db_path)
    pending_task = pending_store.append(
        TranscriptEvent(kind="task", scope="scope/p", text="root")
    )
    assert pending_task.event_id is not None
    pending_json = TranscriptEvent(
        kind="detail",
        task_id=pending_task.event_id,
        text="not persisted",
    ).model_dump_json()
    with sqlite3.connect(pending_db_path) as conn:
        conn.execute(
            """
            INSERT INTO transcript_events (
                event_id, owner_task_id, seq, kind, scope, event_json
            ) VALUES (?, ?, ?, ?, ?, ?)
            """,
            ("bad-pending", pending_task.event_id, 1, "detail", "scope/p", pending_json),
        )
        conn.commit()

    with pytest.raises(TranscriptStoreError):
        pending_store.list_by_task(pending_task.event_id)

    # 构造索引列 seq 与 JSON 内 seq 不一致的场景
    mismatch_db_path = tmp_path / "seq_mismatch.sqlite"
    mismatch_store = SqliteTranscriptStore(mismatch_db_path)
    m_task = mismatch_store.append(TranscriptEvent(kind="task", scope="scope/m", text="root"))
    assert m_task.event_id is not None
    m_detail = mismatch_store.append(
        TranscriptEvent(kind="detail", task_id=m_task.event_id, text="ok")
    )
    assert m_detail.event_id is not None
    with sqlite3.connect(mismatch_db_path) as conn:
        conn.execute(
            "UPDATE transcript_events SET seq = 99 WHERE event_id = ?",
            (m_detail.event_id,),
        )
        conn.commit()

    with pytest.raises(TranscriptStoreError):
        mismatch_store.list_by_task(m_task.event_id)


def test_concurrent_appends_produce_unique_contiguous_sequences(tmp_path: Path) -> None:
    """验证多实例并发追加同一任务时 seq 唯一且严格递增无缺口。"""
    db_path = tmp_path / "concurrent.sqlite"
    root_store = SqliteTranscriptStore(db_path)
    task = root_store.append(TranscriptEvent(kind="task", scope="scope/conc", text="concurrent"))
    assert task.event_id is not None
    task_id = task.event_id

    worker_count = 12

    def _append_worker(idx: int) -> TranscriptEvent:
        worker_store = SqliteTranscriptStore(db_path)
        return worker_store.append(
            TranscriptEvent(kind="detail", task_id=task_id, text=f"worker-{idx}")
        )

    with ThreadPoolExecutor(max_workers=4) as pool:
        appended = list(pool.map(_append_worker, range(worker_count)))

    assert len({item.event_id for item in appended}) == worker_count
    assert sorted(item.seq for item in appended if item.seq is not None) == list(
        range(1, worker_count + 1)
    )
    all_events = root_store.list_by_task(task_id)
    assert [item.seq for item in all_events] == list(range(0, worker_count + 1))


def test_reopen_preserves_subminute_timezone_offset(tmp_path: Path) -> None:
    """验证带秒级 UTC 偏移的显式 occurred_at 在重开数据库后完整保留。"""
    db_path = tmp_path / "tz_offset.sqlite"
    second_offset = timedelta(hours=1, minutes=2, seconds=3)
    explicit_tz = timezone(second_offset)
    task_time = datetime(2026, 12, 12, 10, 0, 0, 123456, tzinfo=explicit_tz)

    store = SqliteTranscriptStore(db_path)
    task = store.append(
        TranscriptEvent(
            kind="task",
            scope="scope/tz",
            text="precise offset",
            occurred_at=task_time,
        )
    )
    assert task.event_id is not None

    reopened = SqliteTranscriptStore(db_path)
    restored = reopened.list_by_task(task.event_id)
    assert restored == [task]
    assert restored[0].occurred_at == task_time
    assert restored[0].occurred_at is not None
    assert restored[0].occurred_at.utcoffset() == second_offset


def test_relative_db_path_survives_working_directory_change(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证构造时传入相对路径，切换工作目录后同一实例仍读写原数据库。"""
    orig_dir = tmp_path / "orig"
    other_dir = tmp_path / "other"
    orig_dir.mkdir()
    other_dir.mkdir()

    monkeypatch.chdir(orig_dir)
    store = SqliteTranscriptStore("rel.sqlite")
    task = store.append(TranscriptEvent(kind="task", scope="scope/rel", text="before chdir"))
    assert task.event_id is not None

    monkeypatch.chdir(other_dir)
    detail = store.append(
        TranscriptEvent(kind="detail", task_id=task.event_id, text="after chdir")
    )
    assert store.list_by_task(task.event_id) == [task, detail]
    assert (orig_dir / "rel.sqlite").exists()
    assert not (other_dir / "rel.sqlite").exists()


def test_reopen_preserves_fold(tmp_path: Path) -> None:
    """验证 fold=1 在重开数据库后完整还原且比较相等。"""
    db_path = tmp_path / "fold.sqlite"
    aware_fold = datetime(2026, 10, 25, 2, 30, 0, tzinfo=timezone(timedelta(hours=1)), fold=1)
    naive_fold = datetime(2026, 10, 25, 2, 30, 0, fold=1)

    store = SqliteTranscriptStore(db_path)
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

    reopened = SqliteTranscriptStore(db_path)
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
    """验证命名时区（ZoneInfo）与 fold=1 在重开数据库后完整还原且比较相等。"""
    del deterministic_berlin_tzpath
    berlin = ZoneInfo("Europe/Berlin")
    db_path = tmp_path / "zoneinfo_fold.sqlite"
    first_occurrence = datetime(2026, 10, 25, 2, 30, 0, tzinfo=berlin, fold=0)
    second_occurrence = datetime(2026, 10, 25, 2, 30, 0, tzinfo=berlin, fold=1)

    store = SqliteTranscriptStore(db_path)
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

    reopened = SqliteTranscriptStore(db_path)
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
