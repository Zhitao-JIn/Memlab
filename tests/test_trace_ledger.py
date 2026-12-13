"""memlab.trace 懒加载出口、具名错误与 JsonlTraceLedger 的回归测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import pytest

import memlab.trace as trace_pkg
from memlab.trace import JsonlTraceLedger, TraceError, TraceReadError, TraceWriteError
from memlab.trace.schemas import (
    EventIngestTrace,
    FsChangeTrace,
    LlmRunTrace,
    TraceKind,
    TraceMetadataPair,
)

SAMPLE_TS = datetime(2026, 4, 3, 10, 0, 0, tzinfo=UTC)


def test_trace_package_lazy_exports_and_missing_attribute() -> None:
    """验证 memlab.trace 懒加载出口缓存行为及访问未知属性抛出 AttributeError。"""
    assert set(trace_pkg.__all__) == {
        "JsonlTraceLedger",
        "TraceError",
        "TraceReadError",
        "TraceWriteError",
    }
    assert trace_pkg.JsonlTraceLedger is JsonlTraceLedger
    assert trace_pkg.TraceError is TraceError
    assert trace_pkg.TraceReadError is TraceReadError
    assert trace_pkg.TraceWriteError is TraceWriteError
    assert "JsonlTraceLedger" in trace_pkg.__dict__

    with pytest.raises(AttributeError, match="no attribute 'NotExported'"):
        _ = trace_pkg.NotExported


def test_trace_errors_attributes_and_mcdc_asserts() -> None:
    """验证 TraceWriteError / TraceReadError 属性及复合 assert 条件（MC/DC）。"""
    write_err = TraceWriteError("/tmp/trace.jsonl", "disk full")
    assert isinstance(write_err, TraceError)
    assert write_err.code == "TRACE_WRITE_ERROR"
    assert write_err.path == "/tmp/trace.jsonl"
    assert "/tmp/trace.jsonl" in write_err.message
    assert "disk full" in write_err.message

    read_err = TraceReadError("/tmp/trace.jsonl", "corrupt line")
    assert isinstance(read_err, TraceError)
    assert read_err.code == "TRACE_READ_ERROR"
    assert read_err.path == "/tmp/trace.jsonl"
    assert "/tmp/trace.jsonl" in read_err.message
    assert "corrupt line" in read_err.message

    for bad in ("", "   ", 123, b"/tmp/x"):
        with pytest.raises(AssertionError, match="path must be a non-empty string"):
            TraceWriteError(cast(Any, bad), "detail")
        with pytest.raises(AssertionError, match="detail must be a non-empty string"):
            TraceWriteError("/tmp/x", cast(Any, bad))
        with pytest.raises(AssertionError, match="path must be a non-empty string"):
            TraceReadError(cast(Any, bad), "detail")
        with pytest.raises(AssertionError, match="detail must be a non-empty string"):
            TraceReadError("/tmp/x", cast(Any, bad))


def test_jsonl_trace_ledger_init_and_append_preconditions(tmp_path: Path) -> None:
    """验证 JsonlTraceLedger.__init__ 与 append 的前置 assert 条件。"""
    with pytest.raises(AssertionError, match="ledger_path must be a pathlib.Path"):
        JsonlTraceLedger(cast(Any, "trace.jsonl"))

    with pytest.raises(AssertionError, match="ledger_path must not be empty"):
        JsonlTraceLedger(Path("   "))

    ledger_path = tmp_path / "trace.jsonl"
    ledger = JsonlTraceLedger(ledger_path)
    assert ledger.ledger_path == ledger_path

    with pytest.raises(AssertionError, match="entry must be a TraceEntry instance"):
        ledger.append(cast(Any, {"kind": "event_ingest"}))


def test_jsonl_trace_ledger_append_read_all_and_blank_lines(tmp_path: Path) -> None:
    """验证自动建父目录、3 类子模型无损往返、文件不存在返回空与忽略空行。"""
    ledger_path = tmp_path / "nested" / "dir" / "trace.jsonl"
    ledger = JsonlTraceLedger(ledger_path)

    # step 1: 尚未落盘时 read_all 与 query 均返回空列表
    assert ledger.read_all() == []
    assert ledger.query() == []

    # step 2: 依次追加 3 种具体子模型
    e1 = EventIngestTrace(
        timestamp=SAMPLE_TS,
        step_id="step-1",
        summary="ingested",
        metadata=(TraceMetadataPair(key="scope", value="s1"),),
        event_ids=("evt-1",),
    )
    e2 = LlmRunTrace(
        timestamp=SAMPLE_TS,
        step_id="step-2",
        summary="llm call",
        metadata=(
            TraceMetadataPair(key="scope", value="s1"),
            TraceMetadataPair(key="op", value="write"),
        ),
        model="claude-sonnet",
        prompt_name="write",
        prompt_version="1.0.0",
        input_tokens=100,
        output_tokens=30,
        elapsed_ms=420,
    )
    e3 = FsChangeTrace(
        timestamp=SAMPLE_TS,
        step_id="step-3",
        summary="created note",
        metadata=(TraceMetadataPair(key="op", value="write"),),
        paths=("/memories/notes/a.md",),
    )
    ledger.append(e1)
    ledger.append(e2)
    ledger.append(e3)

    # step 3: 在文件中插入空行与纯空白行，确认 read_all 忽略它们并无损还原具体子类型
    existing = ledger_path.read_text(encoding="utf-8")
    ledger_path.write_text("\n" + existing + "   \n\n", encoding="utf-8")

    restored = ledger.read_all()
    assert restored == [e1, e2, e3]
    assert isinstance(restored[0], EventIngestTrace)
    assert isinstance(restored[1], LlmRunTrace)
    assert isinstance(restored[2], FsChangeTrace)


def test_jsonl_trace_ledger_query_kind_and_metadata_and_intersection(tmp_path: Path) -> None:
    """验证 query 的 kind 过滤、单/多元数据 AND 交集过滤与组合过滤。"""
    ledger = JsonlTraceLedger(tmp_path / "trace.jsonl")

    e_ingest = EventIngestTrace(
        timestamp=SAMPLE_TS,
        step_id="s-1",
        summary="ingest",
        metadata=(
            TraceMetadataPair(key="scope", value="alpha"),
            TraceMetadataPair(key="env", value="prod"),
        ),
        event_ids=("evt-1",),
    )
    e_llm_match = LlmRunTrace(
        timestamp=SAMPLE_TS,
        step_id="s-2",
        summary="llm both",
        metadata=(
            TraceMetadataPair(key="scope", value="alpha"),
            TraceMetadataPair(key="env", value="prod"),
        ),
        model="claude-sonnet",
        prompt_name="write",
        prompt_version="1.0.0",
    )
    e_llm_partial = LlmRunTrace(
        timestamp=SAMPLE_TS,
        step_id="s-3",
        summary="llm partial only scope",
        metadata=(
            TraceMetadataPair(key="scope", value="alpha"),
            TraceMetadataPair(key="env", value="dev"),
        ),
        model="claude-sonnet",
        prompt_name="retrieve",
        prompt_version="1.0.0",
    )
    e_fs = FsChangeTrace(
        timestamp=SAMPLE_TS,
        step_id="s-4",
        summary="fs change",
        metadata=(TraceMetadataPair(key="scope", value="beta"),),
        paths=("/memories/index.md",),
    )
    for entry in (e_ingest, e_llm_match, e_llm_partial, e_fs):
        ledger.append(entry)

    # 1. 无过滤返回全量
    assert ledger.query() == [e_ingest, e_llm_match, e_llm_partial, e_fs]

    # 2. 仅按 kind 过滤
    assert ledger.query(kind=TraceKind.LLM_RUN) == [e_llm_match, e_llm_partial]
    assert ledger.query(kind=TraceKind.FS_CHANGE) == [e_fs]

    # 3. 仅按单条件元数据过滤
    assert ledger.query(filters=(TraceMetadataPair(key="scope", value="alpha"),)) == [
        e_ingest,
        e_llm_match,
        e_llm_partial,
    ]

    # 4. 多条件 AND 交集过滤（仅命中部分条件的 e_llm_partial 必须被排除）
    both_filters = (
        TraceMetadataPair(key="scope", value="alpha"),
        TraceMetadataPair(key="env", value="prod"),
    )
    assert ledger.query(filters=both_filters) == [e_ingest, e_llm_match]

    # 5. kind 与多条件 AND 交集组合过滤
    assert ledger.query(kind=TraceKind.LLM_RUN, filters=both_filters) == [e_llm_match]

    # 6. 无命中返回空列表
    assert ledger.query(filters=(TraceMetadataPair(key="scope", value="missing"),)) == []


def test_jsonl_trace_ledger_write_and_read_error_paths(tmp_path: Path) -> None:
    """验证磁盘不可写抛 TraceWriteError，读取 I/O 失败或 JSON 损坏抛 TraceReadError。"""
    entry = EventIngestTrace(timestamp=SAMPLE_TS, step_id="s-1", summary="ok")

    # step 1: 目标路径已存在为目录 -> append 抛 TraceWriteError
    dir_path = tmp_path / "existing_dir"
    dir_path.mkdir()
    dir_ledger = JsonlTraceLedger(dir_path)
    with pytest.raises(TraceWriteError) as exc_write:
        dir_ledger.append(entry)
    assert exc_write.value.code == "TRACE_WRITE_ERROR"
    assert exc_write.value.path == str(dir_path)

    # step 2: 对目录执行 read_all -> OSError 转为 TraceReadError
    with pytest.raises(TraceReadError) as exc_read_io:
        dir_ledger.read_all()
    assert exc_read_io.value.code == "TRACE_READ_ERROR"
    assert exc_read_io.value.path == str(dir_path)

    # step 3: JSONL 含损坏行 -> ValidationError 转为 TraceReadError 且指明行号
    corrupt_path = tmp_path / "corrupt.jsonl"
    corrupt_ledger = JsonlTraceLedger(corrupt_path)
    corrupt_ledger.append(entry)
    with corrupt_path.open("a", encoding="utf-8") as fh:
        fh.write("\n{not valid json}\n")
    with pytest.raises(TraceReadError, match="invalid entry at line 3") as exc_corrupt:
        corrupt_ledger.read_all()
    assert exc_corrupt.value.code == "TRACE_READ_ERROR"
    assert exc_corrupt.value.path == str(corrupt_path)
