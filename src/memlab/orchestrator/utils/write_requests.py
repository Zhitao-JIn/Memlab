"""编排层写流程的出站请求信封组装辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.host import WriteDetailReq, WriteTaskReq
from memlab.adapters.state_update import UpdateStateReq
from memlab.adapters.state_update import ViewRecord as StateViewRecord
from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendTaskReq,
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


def build_update_state_req(
    *,
    task_id: str,
    scope: str,
    system_prompt: str,
    task_record: ViewRecord,
    snapshot_records: tuple[ViewRecord, ...],
) -> UpdateStateReq:
    """将落盘任务记录与全库快照转换为状态更新请求信封。"""
    return UpdateStateReq(
        task_id=UUID(task_id),
        scope=scope,
        system_prompt=system_prompt,
        new_trace=(
            StateViewRecord(
                task_id=task_record.task_id,
                seq=task_record.seq,
                text=task_record.text,
            ),
        ),
        transcript=tuple(
            StateViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
            for item in snapshot_records
        ),
    )
