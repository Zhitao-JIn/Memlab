"""transcript 适配层信封与 TranscriptEvent 的双向转换辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.transcript.schemas import (
    AppendDetailReq,
    AppendResultReq,
    AppendTaskReq,
    ViewRecord,
)
from memlab.transcript.schemas import MetadataPair as TranscriptMetadataPair
from memlab.transcript.schemas import TranscriptEvent


def to_pending_task_event(req: AppendTaskReq) -> TranscriptEvent:
    """将 AppendTaskReq 信封转换为待写入的 task 类型 TranscriptEvent。"""
    return TranscriptEvent(
        kind="task",
        scope=req.scope,
        text=req.text,
        parent_task_id=req.parent_task_id,
        occurred_at=req.occurred_at,
        metadata=tuple(
            TranscriptMetadataPair(key=item.key, value=item.value) for item in req.metadata
        ),
        payload_json=req.payload_json,
    )


def to_pending_detail_event(req: AppendDetailReq) -> TranscriptEvent:
    """将 AppendDetailReq 信封转换为待写入的 detail 类型 TranscriptEvent。"""
    return TranscriptEvent(
        kind="detail",
        task_id=req.task_id,
        text=req.text,
        occurred_at=req.occurred_at,
        metadata=tuple(
            TranscriptMetadataPair(key=item.key, value=item.value) for item in req.metadata
        ),
        payload_json=req.payload_json,
    )


def to_pending_result_event(req: AppendResultReq) -> TranscriptEvent:
    """将 AppendResultReq 信封转换为待写入的 result 类型 TranscriptEvent。"""
    return TranscriptEvent(
        kind="result",
        task_id=req.task_id,
        estimated_result=req.estimated_result,
        estimated_reason=req.estimated_reason,
        verified_result=req.verified_result,
        verified_reason=req.verified_reason,
        verifier=req.verifier,
        occurred_at=req.occurred_at,
        metadata=tuple(
            TranscriptMetadataPair(key=item.key, value=item.value) for item in req.metadata
        ),
        payload_json=req.payload_json,
    )


def to_view_record(event: TranscriptEvent) -> ViewRecord:
    """将已写入 TranscriptEvent 转换为只读视图 ViewRecord 信封。"""
    if event.event_id is None or event.seq is None:
        raise ValueError("Persisted TranscriptEvent must have event_id and seq")
    dir_id = event.event_id if event.kind == "task" else event.task_id
    if dir_id is None:
        raise ValueError("Persisted TranscriptEvent missing directory task UUID")
    return ViewRecord(
        task_id=UUID(dir_id),
        seq=event.seq,
        text=event.model_dump_json(),
    )
