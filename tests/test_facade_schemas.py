"""memlab.facade.schemas 对外宿主信封模型的构造、边界、不可变性与 JSON 往返回归测试。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError

from memlab.facade.schemas import (
    GetEventsReq,
    GetEventsResp,
    GetInjectionReq,
    GetInjectionResp,
    HostEventInput,
    HostMetadataPair,
    IngestEventReq,
    IngestEventResp,
    IngestNoteReq,
    IngestNoteResp,
    RetrieveReq,
    RetrieveResp,
)

SAMPLE_TS = datetime(2026, 4, 2, 8, 0, 0, tzinfo=UTC)


def _sample_host_event() -> HostEventInput:
    """构造最小合法 HostEventInput 供各信封测试复用。"""
    return HostEventInput(
        event_id="evt-1",
        scope="session/1",
        seq=0,
        kind="user_turn",
        text="hello",
        occurred_at=SAMPLE_TS,
    )


def _assert_json_roundtrip(model: BaseModel) -> None:
    """验证模型经 JSON 序列化再反序列化后与原对象完全相等。"""
    restored = type(model).model_validate_json(model.model_dump_json())
    assert restored == model


def _assert_frozen(model: BaseModel, field_name: str, new_value: object) -> None:
    """验证 frozen=True 禁止运行期修改字段。"""
    with pytest.raises(ValidationError):
        setattr(cast(Any, model), field_name, new_value)


def test_host_metadata_pair_and_host_event_input() -> None:
    """验证 HostMetadataPair 与 HostEventInput 的默认值、边界、不可变与往返。"""
    pair = HostMetadataPair(key="k", value="")
    _assert_frozen(pair, "key", "other")
    _assert_json_roundtrip(pair)

    with pytest.raises(ValidationError):
        HostMetadataPair(key="", value="v")

    minimal = HostEventInput(
        event_id="e",
        scope="s",
        seq=0,
        kind="k",
        text="",
        occurred_at=SAMPLE_TS,
    )
    assert minimal.metadata == ()
    assert minimal.payload_json == ""
    _assert_frozen(minimal, "seq", 99)
    _assert_json_roundtrip(minimal)

    full = HostEventInput(
        event_id="evt-2",
        scope="session/2",
        seq=3,
        kind="obs",
        text="saw key",
        metadata=(HostMetadataPair(key="loc", value="lab"),),
        payload_json='{"x": 1}',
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
            "kind": "k",
            "text": "",
            "occurred_at": SAMPLE_TS,
            **bad_kwargs,
        }
        with pytest.raises(ValidationError):
            HostEventInput(**kwargs)


def test_ingest_event_req_and_resp() -> None:
    """验证 IngestEventReq / IngestEventResp 的构造、边界、不可变与往返。"""
    req = IngestEventReq(event=_sample_host_event())
    _assert_frozen(req, "event", _sample_host_event())
    _assert_json_roundtrip(req)

    resp_inserted = IngestEventResp(event_id="e", inserted=True)
    _assert_frozen(resp_inserted, "inserted", False)
    _assert_json_roundtrip(resp_inserted)

    resp_duplicate = IngestEventResp(event_id="evt-1", inserted=False)
    assert resp_duplicate.inserted is False
    _assert_json_roundtrip(resp_duplicate)

    with pytest.raises(ValidationError):
        IngestEventResp(event_id="", inserted=False)


def test_ingest_note_req_and_resp() -> None:
    """验证 IngestNoteReq / IngestNoteResp 的默认值、边界、不可变与往返。"""
    req_default = IngestNoteReq(scope="s", note_content="c")
    assert req_default.transcripts == ()
    _assert_frozen(req_default, "scope", "other")
    _assert_json_roundtrip(req_default)

    req_full = IngestNoteReq(
        scope="session/1",
        note_content="key finding",
        transcripts=(_sample_host_event(),),
    )
    _assert_json_roundtrip(req_full)

    with pytest.raises(ValidationError):
        IngestNoteReq(scope="", note_content="ok")

    with pytest.raises(ValidationError):
        IngestNoteReq(scope="s", note_content="")

    resp_default = IngestNoteResp(summary="done")
    assert resp_default.touched_paths == ()
    assert resp_default.linked_event_ids == ()
    _assert_frozen(resp_default, "summary", "mutated")
    _assert_json_roundtrip(resp_default)

    resp_full = IngestNoteResp(
        summary="saved",
        touched_paths=("/memories/notes/a.md",),
        linked_event_ids=("evt-1",),
    )
    _assert_json_roundtrip(resp_full)


def test_get_events_req_and_resp() -> None:
    """验证 GetEventsReq / GetEventsResp 的默认值、gt=0 边界、不可变与往返。"""
    req_default = GetEventsReq(scope="s")
    assert req_default.limit == 100
    assert req_default.filters == ()
    _assert_frozen(req_default, "limit", 50)
    _assert_json_roundtrip(req_default)

    req_min = GetEventsReq(
        scope="session/1",
        limit=1,
        filters=(HostMetadataPair(key="k", value="v"),),
    )
    assert req_min.limit == 1
    _assert_json_roundtrip(req_min)

    with pytest.raises(ValidationError):
        GetEventsReq(scope="")

    for bad_limit in (0, -1):
        with pytest.raises(ValidationError):
            GetEventsReq(scope="s", limit=bad_limit)

    resp_default = GetEventsResp()
    assert resp_default.events == ()
    _assert_frozen(resp_default, "events", ())
    _assert_json_roundtrip(resp_default)

    resp_full = GetEventsResp(events=(_sample_host_event(),))
    _assert_json_roundtrip(resp_full)


def test_get_injection_req_and_resp() -> None:
    """验证 GetInjectionReq / GetInjectionResp 的默认值、gt=0 / ge=0 边界、不可变与往返。"""
    req_default = GetInjectionReq()
    assert req_default.max_lines == 200
    assert req_default.max_bytes == 25_600
    _assert_frozen(req_default, "max_lines", 10)
    _assert_json_roundtrip(req_default)

    req_min = GetInjectionReq(max_lines=1, max_bytes=1)
    assert req_min.max_lines == 1
    assert req_min.max_bytes == 1
    _assert_json_roundtrip(req_min)

    for bad_val in (0, -1):
        with pytest.raises(ValidationError):
            GetInjectionReq(max_lines=bad_val)
        with pytest.raises(ValidationError):
            GetInjectionReq(max_bytes=bad_val)

    resp_empty = GetInjectionResp(
        content="",
        exists=False,
        truncated=False,
        line_count=0,
        byte_count=0,
    )
    _assert_frozen(resp_empty, "truncated", True)
    _assert_json_roundtrip(resp_empty)

    resp_truncated = GetInjectionResp(
        content="# Index\n- item",
        exists=True,
        truncated=True,
        line_count=2,
        byte_count=14,
    )
    _assert_json_roundtrip(resp_truncated)

    with pytest.raises(ValidationError):
        GetInjectionResp(content="", exists=False, truncated=False, line_count=-1, byte_count=0)

    with pytest.raises(ValidationError):
        GetInjectionResp(content="", exists=False, truncated=False, line_count=0, byte_count=-1)


def test_retrieve_req_and_resp() -> None:
    """验证 RetrieveReq / RetrieveResp 的默认值、边界、不可变与往返。"""
    req_default = RetrieveReq(task="t")
    assert req_default.instruction == ""
    _assert_frozen(req_default, "instruction", "other")
    _assert_json_roundtrip(req_default)

    req_full = RetrieveReq(task="find boss weakness", instruction="cite notes")
    _assert_json_roundtrip(req_full)

    with pytest.raises(ValidationError):
        RetrieveReq(task="")

    resp_default = RetrieveResp(answer="fire")
    assert resp_default.input_tokens == 0
    assert resp_default.output_tokens == 0
    _assert_frozen(resp_default, "answer", "water")
    _assert_json_roundtrip(resp_default)

    resp_full = RetrieveResp(answer="fire", input_tokens=50, output_tokens=20)
    _assert_json_roundtrip(resp_full)

    with pytest.raises(ValidationError):
        RetrieveResp(answer="ok", input_tokens=-1)

    with pytest.raises(ValidationError):
        RetrieveResp(answer="ok", output_tokens=-1)
