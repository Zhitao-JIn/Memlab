"""JsonlTraceLedger 非法 UTF-8 账本编码失败翻译的回归测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import pytest

from memlab.trace import JsonlTraceLedger, TraceReadError
from memlab.trace.schemas import EventIngestTrace, TraceKind


def test_read_all_translates_invalid_utf8_to_trace_read_error(tmp_path: Path) -> None:
    """验证 read_all 读取含非法 UTF-8 字节的账本时抛出 TraceReadError。"""
    ledger_path = tmp_path / "invalid_utf8.jsonl"
    ledger = JsonlTraceLedger(ledger_path)
    ledger.append(
        EventIngestTrace(
            timestamp=datetime(2026, 4, 3, 10, 0, 0, tzinfo=UTC),
            step_id="step-1",
            summary="valid line",
        )
    )
    with ledger_path.open("ab") as fh:
        fh.write(b"\xff\xfe\xfd\n")

    with pytest.raises(TraceReadError) as exc_info:
        ledger.read_all()

    assert exc_info.value.code == "TRACE_READ_ERROR"
    assert exc_info.value.path == str(ledger_path)
    assert isinstance(exc_info.value.__cause__, UnicodeDecodeError)


def test_query_translates_invalid_utf8_to_trace_read_error(tmp_path: Path) -> None:
    """验证 query 读取含非法 UTF-8 字节的账本时抛出 TraceReadError。"""
    ledger_path = tmp_path / "invalid_utf8_query.jsonl"
    ledger = JsonlTraceLedger(ledger_path)
    ledger_path.write_bytes(b"\x80\x81\n")

    with pytest.raises(TraceReadError) as exc_info:
        ledger.query(kind=TraceKind.EVENT_INGEST)

    assert exc_info.value.code == "TRACE_READ_ERROR"
    assert exc_info.value.path == str(ledger_path)
    assert isinstance(exc_info.value.__cause__, UnicodeDecodeError)


def test_append_writes_lf_only_without_crlf(tmp_path: Path) -> None:
    """验证 JsonlTraceLedger 追加记录仅以单个 LF 字节结尾且不含 CRLF。"""
    ledger_path = tmp_path / "lf_only.jsonl"
    ledger = JsonlTraceLedger(ledger_path)
    ledger.append(
        EventIngestTrace(
            timestamp=datetime(2026, 4, 3, 10, 0, 0, tzinfo=UTC),
            step_id="step-1",
            summary="line 1",
        )
    )
    ledger.append(
        EventIngestTrace(
            timestamp=datetime(2026, 4, 3, 10, 1, 0, tzinfo=UTC),
            step_id="step-2",
            summary="line 2",
        )
    )

    raw_bytes = ledger_path.read_bytes()
    assert b"\r" not in raw_bytes
    assert raw_bytes.endswith(b"\n")
    assert raw_bytes.count(b"\n") == 2
    assert len(ledger.read_all()) == 2
