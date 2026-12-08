"""七个业务模块 schema 公开契约的构造、边界、不可变性与 JSON 往返回归测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError

from memlab.injection.schema import InjectionView
from memlab.llm.schema import FsChange, FsOpKind, RunnerOutput, RunnerUsage
from memlab.notes.schema import NoteMeta
from memlab.relation.schema import RelationRecord
from memlab.representation.schema import WikiLink
from memlab.trace.schema import (
    TRACE_ENTRY_ADAPTER,
    BaseTraceEntry,
    EventIngestTrace,
    FsChangeTrace,
    LlmRunTrace,
    TraceKind,
    TraceMetadataPair,
)
from memlab.transcript.schema import MetadataPair, TranscriptEvent

SAMPLE_TS = datetime(2026, 4, 1, 12, 30, 0, tzinfo=UTC)


def _assert_json_roundtrip(model: BaseModel) -> None:
    """验证模型经 JSON 序列化再反序列化后与原对象完全相等。"""
    raw_json = model.model_dump_json()
    restored = type(model).model_validate_json(raw_json)
    assert restored == model


def _assert_frozen(model: BaseModel, field_name: str, new_value: object) -> None:
    """验证 frozen=True 禁止运行期修改字段。"""
    with pytest.raises(ValidationError):
        setattr(cast(Any, model), field_name, new_value)


def test_metadata_pair_and_transcript_event_contracts() -> None:
    """验证 transcript 模块 MetadataPair 与 TranscriptEvent 的默认值、边界、不可变与往返。"""
    pair = MetadataPair(key="k", value="")
    assert pair.key == "k"
    assert pair.value == ""
    _assert_frozen(pair, "value", "changed")
    _assert_json_roundtrip(pair)

    with pytest.raises(ValidationError):
        MetadataPair(key="", value="v")

    minimal = TranscriptEvent(
        event_id="e",
        scope="s",
        seq=0,
        kind="k",
        text="",
        occurred_at=SAMPLE_TS,
    )
    assert minimal.metadata == ()
    assert minimal.payload_json == ""
    assert minimal.seq == 0
    _assert_frozen(minimal, "text", "mutated")
    _assert_json_roundtrip(minimal)

    full = TranscriptEvent(
        event_id="evt-001",
        scope="session/alpha",
        seq=7,
        kind="tool_result",
        text="opened door",
        metadata=(MetadataPair(key="room", value="hall"),),
        payload_json='{"ok": true}',
        occurred_at=SAMPLE_TS,
    )
    _assert_json_roundtrip(full)

    for bad_kwargs in (
        {"event_id": ""},
        {"scope": ""},
        {"seq": -1},
        {"kind": ""},
    ):
        kwargs: dict[str, Any] = {
            "event_id": "evt-1",
            "scope": "s1",
            "seq": 0,
            "kind": "msg",
            "text": "hi",
            "occurred_at": SAMPLE_TS,
            **bad_kwargs,
        }
        with pytest.raises(ValidationError):
            TranscriptEvent(**kwargs)


def test_note_meta_contract() -> None:
    """验证 notes 模块 NoteMeta 的构造、边界、不可变与往返。"""
    meta = NoteMeta(path="a", size_bytes=0)
    assert meta.path == "a"
    assert meta.size_bytes == 0
    _assert_frozen(meta, "size_bytes", 10)
    _assert_json_roundtrip(meta)

    non_empty_meta = NoteMeta(path="/memories/notes/a.md", size_bytes=128)
    _assert_json_roundtrip(non_empty_meta)

    with pytest.raises(ValidationError):
        NoteMeta(path="", size_bytes=0)

    with pytest.raises(ValidationError):
        NoteMeta(path="/memories/notes/a.md", size_bytes=-1)


def test_wiki_link_contract() -> None:
    """验证 representation 模块 WikiLink 的默认值、边界、不可变与往返。"""
    minimal = WikiLink(source_path="s", target_path="t")
    assert minimal.label == ""
    _assert_frozen(minimal, "label", "x")
    _assert_json_roundtrip(minimal)

    full = WikiLink(
        source_path="/memories/wiki/a.md",
        target_path="/memories/wiki/b.md",
        label="See B",
    )
    _assert_json_roundtrip(full)

    with pytest.raises(ValidationError):
        WikiLink(source_path="", target_path="/memories/wiki/b.md")

    with pytest.raises(ValidationError):
        WikiLink(source_path="/memories/wiki/a.md", target_path="")


def test_injection_view_contract() -> None:
    """验证 injection 模块 InjectionView 的构造、边界、不可变与往返。"""
    view = InjectionView(
        content="",
        exists=False,
        truncated=False,
        line_count=0,
        byte_count=0,
    )
    assert view.line_count == 0
    assert view.byte_count == 0
    _assert_frozen(view, "exists", True)
    _assert_json_roundtrip(view)

    full = InjectionView(
        content="# Index\n- item",
        exists=True,
        truncated=True,
        line_count=2,
        byte_count=14,
    )
    _assert_json_roundtrip(full)

    with pytest.raises(ValidationError):
        InjectionView(content="", exists=True, truncated=False, line_count=-1, byte_count=0)

    with pytest.raises(ValidationError):
        InjectionView(content="", exists=True, truncated=False, line_count=0, byte_count=-1)


def test_relation_record_contract() -> None:
    """验证 relation 模块 RelationRecord 的构造、边界、不可变与往返。"""
    rec = RelationRecord(note_path="p", event_id="e")
    _assert_frozen(rec, "event_id", "e2")
    _assert_json_roundtrip(rec)

    with pytest.raises(ValidationError):
        RelationRecord(note_path="", event_id="evt-1")

    with pytest.raises(ValidationError):
        RelationRecord(note_path="/memories/notes/a.md", event_id="")


def test_llm_schemas_contracts() -> None:
    """验证 llm 模块 FsOpKind、FsChange、RunnerUsage、RunnerOutput 的契约。"""
    assert [op.value for op in FsOpKind] == [
        "create",
        "str_replace",
        "insert",
        "delete",
        "rename",
    ]

    change = FsChange(op=FsOpKind.CREATE, path="p")
    assert change.new_path is None
    _assert_frozen(change, "path", "/other")
    _assert_json_roundtrip(change)

    rename_change = FsChange(
        op=FsOpKind.RENAME,
        path="/memories/notes/a.md",
        new_path="/memories/notes/b.md",
    )
    _assert_json_roundtrip(rename_change)

    with pytest.raises(ValidationError):
        FsChange(op=FsOpKind.DELETE, path="")

    with pytest.raises(ValidationError):
        FsChange(op=cast(Any, "invalid_op"), path="/memories/notes/a.md")

    usage = RunnerUsage(
        model="m",
        iterations=0,
        input_tokens=0,
        output_tokens=0,
        elapsed_ms=0,
    )
    _assert_frozen(usage, "iterations", 1)
    _assert_json_roundtrip(usage)

    positive_usage = RunnerUsage(
        model="claude-sonnet",
        iterations=2,
        input_tokens=100,
        output_tokens=40,
        elapsed_ms=350,
    )
    _assert_json_roundtrip(positive_usage)

    for bad_usage in (
        {"model": ""},
        {"iterations": -1},
        {"input_tokens": -1},
        {"output_tokens": -1},
        {"elapsed_ms": -1},
    ):
        kwargs: dict[str, Any] = {
            "model": "claude-sonnet",
            "iterations": 1,
            "input_tokens": 10,
            "output_tokens": 5,
            "elapsed_ms": 100,
            **bad_usage,
        }
        with pytest.raises(ValidationError):
            RunnerUsage(**kwargs)

    minimal_output = RunnerOutput(final_text="", usage=usage)
    assert minimal_output.changes == ()
    _assert_frozen(minimal_output, "final_text", "changed")
    _assert_json_roundtrip(minimal_output)

    full_output = RunnerOutput(
        final_text="done",
        usage=usage,
        changes=(change, rename_change),
    )
    _assert_json_roundtrip(full_output)


def test_trace_schemas_contracts() -> None:
    """验证 trace 模块 3 类判别式子模型与 TraceMetadataPair 的契约、边界、不可变与往返。"""
    assert [k.value for k in TraceKind] == ["event_ingest", "llm_run", "fs_change"]

    pair = TraceMetadataPair(key="k", value="")
    assert pair.key == "k"
    assert pair.value == ""
    _assert_frozen(pair, "value", "changed")
    _assert_json_roundtrip(pair)

    with pytest.raises(ValidationError):
        TraceMetadataPair(key="", value="v")

    # 1. EventIngestTrace
    ingest_min = EventIngestTrace(timestamp=SAMPLE_TS, step_id="s", summary="")
    assert isinstance(ingest_min, BaseTraceEntry)
    assert ingest_min.kind == TraceKind.EVENT_INGEST
    assert ingest_min.metadata == ()
    assert ingest_min.event_ids == ()
    _assert_frozen(ingest_min, "summary", "mutated")
    assert TRACE_ENTRY_ADAPTER.validate_json(ingest_min.model_dump_json()) == ingest_min

    ingest_full = EventIngestTrace(
        timestamp=SAMPLE_TS,
        step_id="step-1",
        summary="ingested 2 events",
        metadata=(TraceMetadataPair(key="scope", value="session/1"),),
        event_ids=("evt-1", "evt-2"),
    )
    restored_ingest = TRACE_ENTRY_ADAPTER.validate_json(ingest_full.model_dump_json())
    assert isinstance(restored_ingest, EventIngestTrace)
    assert restored_ingest == ingest_full

    with pytest.raises(ValidationError):
        EventIngestTrace(timestamp=SAMPLE_TS, step_id="", summary="x")

    # 2. LlmRunTrace
    llm_min = LlmRunTrace(
        timestamp=SAMPLE_TS,
        step_id="s",
        summary="",
        model="m",
        prompt_name="p",
        prompt_version="1",
    )
    assert llm_min.kind == TraceKind.LLM_RUN
    assert llm_min.metadata == ()
    assert llm_min.input_tokens == 0
    assert llm_min.output_tokens == 0
    assert llm_min.elapsed_ms == 0
    _assert_frozen(llm_min, "model", "other")
    assert TRACE_ENTRY_ADAPTER.validate_json(llm_min.model_dump_json()) == llm_min

    llm_full = LlmRunTrace(
        timestamp=SAMPLE_TS,
        step_id="step-2",
        summary="ran retrieve",
        metadata=(TraceMetadataPair(key="op", value="retrieve"),),
        model="claude-sonnet",
        prompt_name="retrieve",
        prompt_version="1.0.0",
        input_tokens=120,
        output_tokens=45,
        elapsed_ms=820,
    )
    restored_llm = TRACE_ENTRY_ADAPTER.validate_json(llm_full.model_dump_json())
    assert isinstance(restored_llm, LlmRunTrace)
    assert restored_llm == llm_full

    for bad_llm in (
        {"step_id": ""},
        {"model": ""},
        {"prompt_name": ""},
        {"prompt_version": ""},
        {"input_tokens": -1},
        {"output_tokens": -1},
        {"elapsed_ms": -1},
    ):
        kwargs: dict[str, Any] = {
            "timestamp": SAMPLE_TS,
            "step_id": "step-2",
            "summary": "ok",
            "model": "claude-sonnet",
            "prompt_name": "write",
            "prompt_version": "1.0.0",
            **bad_llm,
        }
        with pytest.raises(ValidationError):
            LlmRunTrace(**kwargs)

    # 3. FsChangeTrace
    fs_min = FsChangeTrace(timestamp=SAMPLE_TS, step_id="s", summary="")
    assert fs_min.kind == TraceKind.FS_CHANGE
    assert fs_min.metadata == ()
    assert fs_min.paths == ()
    _assert_frozen(fs_min, "paths", ("/x",))
    assert TRACE_ENTRY_ADAPTER.validate_json(fs_min.model_dump_json()) == fs_min

    fs_full = FsChangeTrace(
        timestamp=SAMPLE_TS,
        step_id="step-3",
        summary="updated index",
        metadata=(TraceMetadataPair(key="op", value="write"),),
        paths=("/memories/index.md", "/memories/notes/a.md"),
    )
    restored_fs = TRACE_ENTRY_ADAPTER.validate_json(fs_full.model_dump_json())
    assert isinstance(restored_fs, FsChangeTrace)
    assert restored_fs == fs_full

    with pytest.raises(ValidationError):
        FsChangeTrace(timestamp=SAMPLE_TS, step_id="", summary="x")

    # 4. 判别式联合体拒绝未知 kind
    bad_json = '{"timestamp":"2026-04-01T12:30:00Z","step_id":"s1","summary":"x","kind":"unknown"}'
    with pytest.raises(ValidationError):
        TRACE_ENTRY_ADAPTER.validate_json(bad_json)
