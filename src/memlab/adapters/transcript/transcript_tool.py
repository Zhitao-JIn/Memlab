"""封装 TranscriptSnapshotStoreProtocol 的 transcript 出站适配器实现。"""

from __future__ import annotations

import logging

from pydantic import ValidationError

from memlab.adapters.transcript.errors import (
    TranscriptAppendError,
    TranscriptReferenceError,
    TranscriptSnapshotError,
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
)
from memlab.adapters.transcript.utils.conversion import (
    to_pending_detail_event,
    to_pending_result_event,
    to_pending_task_event,
    to_view_record,
)
from memlab.transcript import TranscriptStoreError, TranscriptTaskNotFoundError
from memlab.transcript.interface import TranscriptSnapshotStoreProtocol

logger = logging.getLogger(__name__)


class TranscriptTool:
    """实现 TranscriptProtocol 的原始轨迹出站适配器。"""

    def __init__(self, store: TranscriptSnapshotStoreProtocol) -> None:
        """初始化 transcript 出站适配器。

        承诺:
            持有注入的 TranscriptSnapshotStoreProtocol，对外通过信封暴露追加与快照能力，
            并将底层存储异常翻译为本包具名错误。
        失败:
            store 为 None 时触发 AssertionError。
        前置:
            store 为满足 TranscriptSnapshotStoreProtocol 的对象。
        """
        assert store is not None, "store must not be None"
        self._store = store

    def append_task(self, req: AppendTaskReq) -> AppendTaskResp:
        """追加任务记录并返回任务 UUID 与对应的只读视图记录。

        承诺:
            将 AppendTaskReq 转为待写入事件落盘，返回 AppendTaskResp(task_id, record)。
        失败:
            父任务引用缺失或非法抛出 TranscriptReferenceError(field='parent_task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为 AppendTaskReq 实例。
        """
        assert isinstance(req, AppendTaskReq), "req must be an AppendTaskReq"
        try:
            pending = to_pending_task_event(req)
            persisted = self._store.append(pending)
            record = to_view_record(persisted)
        except TranscriptTaskNotFoundError as exc:
            raise TranscriptReferenceError(exc.task_id, field="parent_task_id") from exc
        except TranscriptStoreError as exc:
            raise TranscriptAppendError("Failed to append task event to transcript store") from exc
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "transcript_adapter_append_task_failed error_type=%s",
                type(exc).__name__,
            )
            raise TranscriptAppendError("Failed to convert task event for transcript") from exc

        assert persisted.event_id is not None, "persisted task must have event_id"
        resp = AppendTaskResp(task_id=persisted.event_id, record=record)
        assert isinstance(resp, AppendTaskResp), "append_task must return AppendTaskResp"
        return resp

    def append_detail(self, req: AppendDetailReq) -> AppendDetailResp:
        """追加任务细节记录并返回生成的 event_id。

        承诺:
            将 AppendDetailReq 转为待写入细节事件落盘，返回 AppendDetailResp(event_id)。
        失败:
            所属任务引用缺失或非法抛出 TranscriptReferenceError(field='task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为 AppendDetailReq 实例。
        """
        assert isinstance(req, AppendDetailReq), "req must be an AppendDetailReq"
        try:
            pending = to_pending_detail_event(req)
            persisted = self._store.append(pending)
        except TranscriptTaskNotFoundError as exc:
            raise TranscriptReferenceError(exc.task_id, field="task_id") from exc
        except TranscriptStoreError as exc:
            raise TranscriptAppendError(
                "Failed to append detail event to transcript store"
            ) from exc
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "transcript_adapter_append_detail_failed error_type=%s",
                type(exc).__name__,
            )
            raise TranscriptAppendError("Failed to convert detail event for transcript") from exc

        assert persisted.event_id is not None, "persisted detail must have event_id"
        resp = AppendDetailResp(event_id=persisted.event_id)
        assert isinstance(resp, AppendDetailResp), "append_detail must return AppendDetailResp"
        return resp

    def append_result(self, req: AppendResultReq) -> AppendResultResp:
        """追加任务结果记录并返回 event_id、继承的 scope 与对应 ViewRecord。

        承诺:
            将 AppendResultReq 转为待写入 result 事件落盘，返回 AppendResultResp。
        失败:
            所属任务引用缺失或非法抛出 TranscriptReferenceError(field='task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为 AppendResultReq 实例。
        """
        assert isinstance(req, AppendResultReq), "req must be an AppendResultReq"
        try:
            pending = to_pending_result_event(req)
            persisted = self._store.append(pending)
            record = to_view_record(persisted)
        except TranscriptTaskNotFoundError as exc:
            raise TranscriptReferenceError(exc.task_id, field="task_id") from exc
        except TranscriptStoreError as exc:
            raise TranscriptAppendError(
                "Failed to append result event to transcript store"
            ) from exc
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "transcript_adapter_append_result_failed error_type=%s",
                type(exc).__name__,
            )
            raise TranscriptAppendError("Failed to convert result event for transcript") from exc

        assert persisted.event_id is not None, "persisted result must have event_id"
        assert persisted.scope is not None, "persisted result must have scope"
        resp = AppendResultResp(
            event_id=persisted.event_id,
            scope=persisted.scope,
            record=record,
        )
        assert isinstance(resp, AppendResultResp), "append_result must return AppendResultResp"
        return resp

    def list_task_records(self, req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        """读取指定任务截至 through_seq 的有序轨迹记录。

        承诺:
            返回所属任务（含 task/detail/result）中 seq <= through_seq 的有序 ViewRecord 元组。
        失败:
            任务不存在、底层读取失败或记录转换失败抛出 TranscriptTaskReadError。
        前置:
            req 为 ListTaskRecordsReq 实例。
        """
        assert isinstance(req, ListTaskRecordsReq), "req must be a ListTaskRecordsReq"
        try:
            events = self._store.list_by_task(req.task_id)
            filtered = [
                to_view_record(item)
                for item in events
                if item.seq is not None and item.seq <= req.through_seq
            ]
        except TranscriptStoreError as exc:
            raise TranscriptTaskReadError("Failed to read task records from transcript") from exc
        except (ValidationError, ValueError) as exc:
            logger.warning(
                "transcript_adapter_list_task_failed error_type=%s",
                type(exc).__name__,
            )
            raise TranscriptTaskReadError("Failed to convert task records from transcript") from exc

        ordered = tuple(sorted(filtered, key=lambda item: item.seq))
        resp = ListTaskRecordsResp(records=ordered)
        assert isinstance(resp, ListTaskRecordsResp), (
            "list_task_records must return ListTaskRecordsResp"
        )
        return resp

    def snapshot(self, req: SnapshotReq) -> SnapshotResp:
        """读取全库一致性快照并转换为 ViewRecord 元组。

        承诺:
            返回按任务 UUID 字典序及任务内 seq 升序排列的 SnapshotResp。
        失败:
            底层快照读取或记录转换失败时抛出 TranscriptSnapshotError。
        前置:
            req 为 SnapshotReq 实例。
        """
        assert isinstance(req, SnapshotReq), "req must be a SnapshotReq"
        try:
            events = self._store.snapshot()
            records = tuple(to_view_record(item) for item in events)
        except TranscriptStoreError as exc:
            raise TranscriptSnapshotError("Failed to read transcript snapshot") from exc
        except (ValidationError, ValueError) as exc:
            logger.warning("transcript_adapter_snapshot_failed error_type=%s", type(exc).__name__)
            raise TranscriptSnapshotError("Failed to convert transcript snapshot") from exc

        resp = SnapshotResp(records=records)
        assert isinstance(resp, SnapshotResp), "snapshot must return SnapshotResp"
        return resp
