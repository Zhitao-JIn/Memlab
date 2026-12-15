"""编排层写流程的出站请求信封组装辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.host import (
    VerifyResultReq,
    WriteDetailReq,
    WriteResultReq,
    WriteTaskReq,
)
from memlab.adapters.index_update import UpdateIndexReq
from memlab.adapters.note_write import ResultSource, WriteNoteReq
from memlab.adapters.note_write import ViewRecord as NoteViewRecord
from memlab.adapters.state_update import UpdateStateReq
from memlab.adapters.state_update import ViewRecord as StateViewRecord
from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendResultReq,
    AppendTaskReq,
    ListTaskRecordsReq,
    MetadataPair,
    ViewRecord,
)


def build_append_task_req(req: WriteTaskReq) -> AppendTaskReq:
    """将入口 WriteTaskReq 信封转换为 transcript AppendTaskReq 信封。"""
    return AppendTaskReq(
        text=req.text,
        scope=req.scope,
        parent_task_id=req.parent_task_id,
        occurred_at=req.occurred_at,
        metadata=tuple(MetadataPair(key=item.key, value=item.value) for item in req.metadata),
        payload_json=req.payload_json,
    )


def build_append_detail_req(req: WriteDetailReq) -> AppendDetailReq:
    """将入口 WriteDetailReq 信封转换为 transcript AppendDetailReq 信封。"""
    return AppendDetailReq(
        task_id=req.task_id,
        text=req.text,
        occurred_at=req.occurred_at,
        metadata=tuple(MetadataPair(key=item.key, value=item.value) for item in req.metadata),
        payload_json=req.payload_json,
    )


def build_append_estimated_result_req(req: WriteResultReq) -> AppendResultReq:
    """将入口 WriteResultReq 信封转换为 transcript 估计结果 AppendResultReq 信封。"""
    return AppendResultReq(
        task_id=req.task_id,
        estimated_result=req.estimated_result,
        estimated_reason=req.estimated_reason,
        occurred_at=req.occurred_at,
        metadata=tuple(MetadataPair(key=item.key, value=item.value) for item in req.metadata),
        payload_json=req.payload_json,
    )


def build_append_verified_result_req(req: VerifyResultReq) -> AppendResultReq:
    """将入口 VerifyResultReq 信封转换为 transcript 验证结果 AppendResultReq 信封。"""
    return AppendResultReq(
        task_id=req.task_id,
        verified_result=req.verified_result,
        verified_reason=req.verified_reason,
        verifier=req.verifier,
        occurred_at=req.occurred_at,
        metadata=tuple(MetadataPair(key=item.key, value=item.value) for item in req.metadata),
        payload_json=req.payload_json,
    )


def build_list_task_records_req(task_id: str, through_seq: int) -> ListTaskRecordsReq:
    """构造按任务读取截至 through_seq 轨迹的请求信封。"""
    return ListTaskRecordsReq(task_id=task_id, through_seq=through_seq)


def build_write_note_req(
    *,
    task_id: str,
    result_seq: int,
    result_source: ResultSource,
    system_prompt: str,
    task_records: tuple[ViewRecord, ...],
) -> WriteNoteReq:
    """将任务截至结果序号的轨迹记录转换为记笔记请求信封。"""
    return WriteNoteReq(
        task_id=UUID(task_id),
        result_seq=result_seq,
        result_source=result_source,
        system_prompt=system_prompt,
        new_trace=tuple(
            NoteViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
            for item in task_records
        ),
    )


def build_update_index_req(
    *,
    task_id: str,
    result_seq: int,
    system_prompt: str,
) -> UpdateIndexReq:
    """构造更新索引请求信封。"""
    return UpdateIndexReq(
        task_id=UUID(task_id),
        result_seq=result_seq,
        system_prompt=system_prompt,
    )


def build_update_state_req(
    *,
    task_id: str,
    scope: str,
    system_prompt: str,
    task_record: ViewRecord | None = None,
    new_trace_records: tuple[ViewRecord, ...] = (),
    snapshot_records: tuple[ViewRecord, ...] = (),
    require_write: bool = False,
    result_seq: int | None = None,
) -> UpdateStateReq:
    """将落盘新轨迹记录与全库快照转换为状态更新请求信封。"""
    trace_source = (task_record,) if task_record is not None else new_trace_records
    return UpdateStateReq(
        task_id=UUID(task_id),
        scope=scope,
        system_prompt=system_prompt,
        new_trace=tuple(
            StateViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
            for item in trace_source
        ),
        transcript=tuple(
            StateViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
            for item in snapshot_records
        ),
        require_write=require_write,
        result_seq=result_seq,
    )
