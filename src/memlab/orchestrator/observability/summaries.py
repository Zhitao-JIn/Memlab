"""信封脱敏摘要白名单构造辅助（返回强类型 ObservationSummary）。"""

from __future__ import annotations

from memlab.adapters.host import (
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)
from memlab.adapters.index_update import UpdateIndexReq, UpdateIndexResp
from memlab.adapters.note_write import WriteNoteReq, WriteNoteResp
from memlab.adapters.state_update import UpdateStateReq, UpdateStateResp
from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendDetailResp,
    AppendResultReq,
    AppendResultResp,
    AppendTaskReq,
    AppendTaskResp,
    ListTaskRecordsReq,
    ListTaskRecordsResp,
    SnapshotReq,
    SnapshotResp,
)
from memlab.orchestrator.observability.schemas import ObservationSummary


def summarize_envelope(envelope: object) -> ObservationSummary:
    """按白名单提取信封结构化摘要模型，严禁记录敏感正文与原文。"""
    if isinstance(envelope, WriteTaskReq):
        return ObservationSummary(
            operation="write_task",
            has_parent_task=envelope.parent_task_id is not None,
            scope_len=len(envelope.scope),
            text_len=len(envelope.text),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
        )
    if isinstance(envelope, WriteTaskResp):
        return ObservationSummary(
            operation="write_task",
            task_id=envelope.task_id,
            state_failed=envelope.state_error is not None,
        )
    if isinstance(envelope, WriteDetailReq):
        return ObservationSummary(
            operation="write_detail",
            task_id=envelope.task_id,
            text_len=len(envelope.text),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
        )
    if isinstance(envelope, WriteDetailResp):
        return ObservationSummary(operation="write_detail", accepted=envelope.accepted)
    if isinstance(envelope, WriteResultReq):
        return ObservationSummary(
            operation="write_result",
            task_id=envelope.task_id,
            text_len=len(envelope.estimated_reason),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
            result_source="estimated",
        )
    if isinstance(envelope, WriteResultResp):
        return ObservationSummary(
            operation="write_result",
            accepted=envelope.accepted,
            has_error=envelope.error is not None,
        )
    if isinstance(envelope, VerifyResultReq):
        return ObservationSummary(
            operation="verify_result",
            task_id=envelope.task_id,
            text_len=len(envelope.verified_reason),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
            result_source="verified",
        )
    if isinstance(envelope, VerifyResultResp):
        return ObservationSummary(
            operation="verify_result",
            accepted=envelope.accepted,
            has_error=envelope.error is not None,
        )
    if isinstance(envelope, AppendTaskReq):
        return ObservationSummary(
            operation="append_task",
            has_parent_task=envelope.parent_task_id is not None,
            scope_len=len(envelope.scope),
            text_len=len(envelope.text),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
        )
    if isinstance(envelope, AppendTaskResp):
        return ObservationSummary(operation="append_task", task_id=envelope.task_id)
    if isinstance(envelope, AppendDetailReq):
        return ObservationSummary(
            operation="append_detail",
            task_id=envelope.task_id,
            text_len=len(envelope.text),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
        )
    if isinstance(envelope, AppendDetailResp):
        return ObservationSummary(operation="append_detail", event_id=envelope.event_id)
    if isinstance(envelope, AppendResultReq):
        source = "estimated" if envelope.estimated_result is not None else "verified"
        reason = (
            envelope.estimated_reason
            if envelope.estimated_reason is not None
            else (envelope.verified_reason or "")
        )
        return ObservationSummary(
            operation="append_result",
            task_id=envelope.task_id,
            text_len=len(reason),
            metadata_count=len(envelope.metadata),
            payload_len=len(envelope.payload_json),
            result_source=source,
        )
    if isinstance(envelope, AppendResultResp):
        return ObservationSummary(
            operation="append_result",
            event_id=envelope.event_id,
            scope_len=len(envelope.scope),
            result_seq=envelope.record.seq,
        )
    if isinstance(envelope, ListTaskRecordsReq):
        return ObservationSummary(
            operation="list_task_records",
            task_id=envelope.task_id,
            result_seq=envelope.through_seq,
        )
    if isinstance(envelope, ListTaskRecordsResp):
        return ObservationSummary(
            operation="list_task_records",
            record_count=len(envelope.records),
        )
    if isinstance(envelope, SnapshotReq):
        return ObservationSummary(operation="snapshot")
    if isinstance(envelope, SnapshotResp):
        return ObservationSummary(operation="snapshot", record_count=len(envelope.records))
    if isinstance(envelope, UpdateStateReq):
        return ObservationSummary(
            operation="update_state",
            task_id=str(envelope.task_id),
            new_trace_count=len(envelope.new_trace),
            transcript_count=len(envelope.transcript),
        )
    if isinstance(envelope, UpdateStateResp):
        return ObservationSummary(operation="update_state", ok=True)
    if isinstance(envelope, WriteNoteReq):
        return ObservationSummary(
            operation="write_note",
            task_id=str(envelope.task_id),
            result_seq=envelope.result_seq,
            result_source=envelope.result_source,
            new_trace_count=len(envelope.new_trace),
        )
    if isinstance(envelope, WriteNoteResp):
        return ObservationSummary(operation="write_note", ok=True)
    if isinstance(envelope, UpdateIndexReq):
        return ObservationSummary(
            operation="update_index",
            task_id=str(envelope.task_id),
            result_seq=envelope.result_seq,
        )
    if isinstance(envelope, UpdateIndexResp):
        return ObservationSummary(operation="update_index", ok=True)
    return ObservationSummary(operation="unknown", envelope_type=type(envelope).__name__)
