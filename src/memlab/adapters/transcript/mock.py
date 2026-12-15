"""实现 TranscriptProtocol 的内存测试替身（供契约测试与编排流程测试使用）。"""

from __future__ import annotations

import json
from collections.abc import Callable
from datetime import UTC, datetime
from uuid import UUID, uuid4

from memlab.adapters.transcript.errors import (
    TranscriptAdapterError,
    TranscriptReferenceError,
    TranscriptTaskReadError,
)
from memlab.adapters.transcript.schemas import (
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
    ViewRecord,
)


class MockTranscriptTool:
    """满足 TranscriptProtocol 的可控内存 mock 实现。"""

    def __init__(
        self,
        *,
        on_append_task: Callable[[AppendTaskReq], AppendTaskResp] | None = None,
        on_append_detail: Callable[[AppendDetailReq], AppendDetailResp] | None = None,
        on_append_result: Callable[[AppendResultReq], AppendResultResp] | None = None,
        on_list_task_records: Callable[[ListTaskRecordsReq], ListTaskRecordsResp] | None = None,
        on_snapshot: Callable[[SnapshotReq], SnapshotResp] | None = None,
        error_to_raise: TranscriptAdapterError | None = None,
    ) -> None:
        """初始化内存 mock。

        承诺:
            默认在内存中维护任务、细节与结果记录并生成规范 UUID 与 ViewRecord；
            支持通过回调或预置异常注入定制行为与失败路径。
        失败:
            预置 error_to_raise 或回调抛出异常时按对应错误抛出。
        前置:
            可选回调与错误符合 TranscriptProtocol 签名。
        """
        self._on_append_task = on_append_task
        self._on_append_detail = on_append_detail
        self._on_append_result = on_append_result
        self._on_list_task_records = on_list_task_records
        self._on_snapshot = on_snapshot
        self._error_to_raise = error_to_raise
        self._tasks: dict[str, list[ViewRecord]] = {}
        self._scopes: dict[str, str] = {}
        self.calls: list[str] = []

    def append_task(self, req: AppendTaskReq) -> AppendTaskResp:
        """模拟追加任务记录。"""
        assert isinstance(req, AppendTaskReq), "req must be an AppendTaskReq"
        self.calls.append("append_task")
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_append_task is not None:
            return self._on_append_task(req)
        if req.parent_task_id is not None and req.parent_task_id not in self._tasks:
            raise TranscriptReferenceError(req.parent_task_id, field="parent_task_id")

        task_id = str(uuid4())
        occurred = (req.occurred_at or datetime.now(UTC)).isoformat()
        record = ViewRecord(
            task_id=UUID(task_id),
            seq=0,
            text=f'{{"kind":"task","event_id":"{task_id}","seq":0,"occurred_at":"{occurred}"}}',
        )
        self._tasks[task_id] = [record]
        self._scopes[task_id] = req.scope
        return AppendTaskResp(task_id=task_id, record=record)

    def append_detail(self, req: AppendDetailReq) -> AppendDetailResp:
        """模拟追加细节记录。"""
        assert isinstance(req, AppendDetailReq), "req must be an AppendDetailReq"
        self.calls.append("append_detail")
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_append_detail is not None:
            return self._on_append_detail(req)
        if req.task_id not in self._tasks:
            raise TranscriptReferenceError(req.task_id, field="task_id")

        event_id = str(uuid4())
        seq = len(self._tasks[req.task_id])
        occurred = (req.occurred_at or datetime.now(UTC)).isoformat()
        record = ViewRecord(
            task_id=UUID(req.task_id),
            seq=seq,
            text=f'{{"kind":"detail","event_id":"{event_id}","seq":{seq},"occurred_at":"{occurred}"}}',
        )
        self._tasks[req.task_id].append(record)
        return AppendDetailResp(event_id=event_id)

    def append_result(self, req: AppendResultReq) -> AppendResultResp:
        """模拟追加结果记录。"""
        assert isinstance(req, AppendResultReq), "req must be an AppendResultReq"
        self.calls.append("append_result")
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_append_result is not None:
            return self._on_append_result(req)
        if req.task_id not in self._tasks:
            raise TranscriptReferenceError(req.task_id, field="task_id")

        event_id = str(uuid4())
        seq = len(self._tasks[req.task_id])
        scope = self._scopes[req.task_id]
        occurred = (req.occurred_at or datetime.now(UTC)).isoformat()
        payload = {
            "kind": "result",
            "event_id": event_id,
            "task_id": req.task_id,
            "seq": seq,
            "scope": scope,
            "occurred_at": occurred,
        }
        if req.estimated_result is not None:
            payload["estimated_result"] = req.estimated_result
            payload["estimated_reason"] = req.estimated_reason
        else:
            payload["verified_result"] = req.verified_result
            payload["verified_reason"] = req.verified_reason
            payload["verifier"] = req.verifier
        record = ViewRecord(
            task_id=UUID(req.task_id),
            seq=seq,
            text=json.dumps(payload, ensure_ascii=False),
        )
        self._tasks[req.task_id].append(record)
        return AppendResultResp(event_id=event_id, scope=scope, record=record)

    def list_task_records(self, req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        """模拟按任务读取截至 through_seq 的轨迹记录。"""
        assert isinstance(req, ListTaskRecordsReq), "req must be a ListTaskRecordsReq"
        self.calls.append("list_task_records")
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_list_task_records is not None:
            return self._on_list_task_records(req)
        if req.task_id not in self._tasks:
            raise TranscriptTaskReadError(f"Task '{req.task_id}' not found")
        records = tuple(
            item for item in self._tasks[req.task_id] if item.seq <= req.through_seq
        )
        return ListTaskRecordsResp(records=records)

    def snapshot(self, req: SnapshotReq) -> SnapshotResp:
        """模拟读取全库快照。"""
        assert isinstance(req, SnapshotReq), "req must be a SnapshotReq"
        self.calls.append("snapshot")
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_snapshot is not None:
            return self._on_snapshot(req)

        records: list[ViewRecord] = []
        for task_id in sorted(self._tasks):
            records.extend(self._tasks[task_id])
        return SnapshotResp(records=tuple(records))
