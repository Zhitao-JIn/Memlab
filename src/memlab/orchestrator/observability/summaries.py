"""信封脱敏摘要白名单构造辅助（返回强类型 ObservationSummary）。"""

from __future__ import annotations

from memlab.adapters.host import (
    WriteDetailReq,
    WriteDetailResp,
    WriteTaskReq,
    WriteTaskResp,
)
from memlab.adapters.state_update import UpdateStateReq, UpdateStateResp
from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendDetailResp,
    AppendTaskReq,
    AppendTaskResp,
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
    return ObservationSummary(operation="unknown", envelope_type=type(envelope).__name__)
