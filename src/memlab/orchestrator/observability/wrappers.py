"""编排层入口与出站适配器的可观测性透明包装器。"""

from __future__ import annotations

from memlab.adapters.host import (
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteFlowError,
    WriteFlowProtocol,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)
from memlab.adapters.index_update import (
    IndexUpdateError,
    IndexUpdateProtocol,
    UpdateIndexReq,
    UpdateIndexResp,
)
from memlab.adapters.note_write import (
    NoteWriteError,
    NoteWriteProtocol,
    WriteNoteReq,
    WriteNoteResp,
)
from memlab.adapters.state_update import (
    StateUpdateError,
    StateUpdateProtocol,
    UpdateStateReq,
    UpdateStateResp,
)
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
    TranscriptAdapterError,
    TranscriptProtocol,
)
from memlab.orchestrator.observability.observer import EnvelopeObserver
from memlab.orchestrator.observability.schemas import ObservationSummary
from memlab.orchestrator.observability.summaries import summarize_envelope


class ObservedWriteFlow:
    """为 WriteFlowProtocol 建立独立调用上下文并记录入口信封的包装器。"""

    def __init__(self, inner: WriteFlowProtocol, observer: EnvelopeObserver) -> None:
        """初始化入口可观测包装器。

        承诺:
            持有被包装的 WriteFlowProtocol 与 EnvelopeObserver，为每次调用建立独立上下文。
        失败:
            入参为空或类型不匹配时触发 AssertionError。
        前置:
            inner 实现 WriteFlowProtocol，observer 为 EnvelopeObserver 实例。
        """
        assert inner is not None, "inner must not be None"
        assert isinstance(observer, EnvelopeObserver), "observer must be an EnvelopeObserver"
        self._inner = inner
        self._observer = observer

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """建立独立调用上下文并记录 write_task 入口信封往返。

        承诺:
            记录 WriteTaskReq request 与 WriteTaskResp response 或具名错误，并附带本次总用量。
        失败:
            被包装流程抛出 WriteFlowError 时记录 error 阶段记录并原样向上抛出。
        前置:
            req 为 WriteTaskReq 实例。
        """
        assert isinstance(req, WriteTaskReq), "req must be a WriteTaskReq"
        step_id = self._observer.new_step_id()
        with self._observer.call_scope():
            self._observer.record_event(
                step_id=step_id,
                phase="request",
                envelope_name="WriteTaskReq",
                summary=summarize_envelope(req),
            )
            try:
                resp = self._inner.write_task(req)
            except WriteFlowError as exc:
                self._observer.record_event(
                    step_id=step_id,
                    phase="error",
                    envelope_name="WriteTaskReq",
                    summary=ObservationSummary(operation="write_task", ok=False),
                    include_call_usage=True,
                    error_type=type(exc).__name__,
                    error_code=exc.code,
                )
                raise
            self._observer.record_event(
                step_id=step_id,
                phase="response",
                envelope_name="WriteTaskResp",
                summary=summarize_envelope(resp),
                include_call_usage=True,
            )
            assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
            return resp

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        """建立独立调用上下文并记录 write_detail 入口信封往返。

        承诺:
            记录 WriteDetailReq request 与 WriteDetailResp response 或具名错误。
        失败:
            被包装流程抛出 WriteFlowError 时记录 error 阶段记录并原样向上抛出。
        前置:
            req 为 WriteDetailReq 实例。
        """
        assert isinstance(req, WriteDetailReq), "req must be a WriteDetailReq"
        step_id = self._observer.new_step_id()
        with self._observer.call_scope():
            self._observer.record_event(
                step_id=step_id,
                phase="request",
                envelope_name="WriteDetailReq",
                summary=summarize_envelope(req),
            )
            try:
                resp = self._inner.write_detail(req)
            except WriteFlowError as exc:
                self._observer.record_event(
                    step_id=step_id,
                    phase="error",
                    envelope_name="WriteDetailReq",
                    summary=ObservationSummary(operation="write_detail", ok=False),
                    include_call_usage=True,
                    error_type=type(exc).__name__,
                    error_code=exc.code,
                )
                raise
            self._observer.record_event(
                step_id=step_id,
                phase="response",
                envelope_name="WriteDetailResp",
                summary=summarize_envelope(resp),
                include_call_usage=True,
            )
            assert isinstance(resp, WriteDetailResp), "write_detail must return WriteDetailResp"
            return resp

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        """建立独立调用上下文并记录 write_result 入口信封往返。

        承诺:
            记录 WriteResultReq request 与 WriteResultResp response 或具名错误，并附带本次总用量。
        失败:
            被包装流程抛出 WriteFlowError 时记录 error 阶段记录并原样向上抛出。
        前置:
            req 为 WriteResultReq 实例。
        """
        assert isinstance(req, WriteResultReq), "req must be a WriteResultReq"
        step_id = self._observer.new_step_id()
        with self._observer.call_scope():
            self._observer.record_event(
                step_id=step_id,
                phase="request",
                envelope_name="WriteResultReq",
                summary=summarize_envelope(req),
            )
            try:
                resp = self._inner.write_result(req)
            except WriteFlowError as exc:
                self._observer.record_event(
                    step_id=step_id,
                    phase="error",
                    envelope_name="WriteResultReq",
                    summary=ObservationSummary(
                        operation="write_result",
                        task_id=req.task_id,
                        ok=False,
                    ),
                    include_call_usage=True,
                    error_type=type(exc).__name__,
                    error_code=exc.code,
                )
                raise
            self._observer.record_event(
                step_id=step_id,
                phase="response",
                envelope_name="WriteResultResp",
                summary=summarize_envelope(resp),
                include_call_usage=True,
                error_code=resp.error.code if resp.error is not None else None,
            )
            assert isinstance(resp, WriteResultResp), "write_result must return WriteResultResp"
            return resp

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        """建立独立调用上下文并记录 verify_result 入口信封往返。

        承诺:
            记录 VerifyResultReq request 与 VerifyResultResp response 或具名错误，并附带本次总用量。
        失败:
            被包装流程抛出 WriteFlowError 时记录 error 阶段记录并原样向上抛出。
        前置:
            req 为 VerifyResultReq 实例。
        """
        assert isinstance(req, VerifyResultReq), "req must be a VerifyResultReq"
        step_id = self._observer.new_step_id()
        with self._observer.call_scope():
            self._observer.record_event(
                step_id=step_id,
                phase="request",
                envelope_name="VerifyResultReq",
                summary=summarize_envelope(req),
            )
            try:
                resp = self._inner.verify_result(req)
            except WriteFlowError as exc:
                self._observer.record_event(
                    step_id=step_id,
                    phase="error",
                    envelope_name="VerifyResultReq",
                    summary=ObservationSummary(
                        operation="verify_result",
                        task_id=req.task_id,
                        ok=False,
                    ),
                    include_call_usage=True,
                    error_type=type(exc).__name__,
                    error_code=exc.code,
                )
                raise
            self._observer.record_event(
                step_id=step_id,
                phase="response",
                envelope_name="VerifyResultResp",
                summary=summarize_envelope(resp),
                include_call_usage=True,
                error_code=resp.error.code if resp.error is not None else None,
            )
            assert isinstance(resp, VerifyResultResp), "verify_result must return VerifyResultResp"
            return resp


class ObservedTranscriptTool:
    """记录 TranscriptProtocol 每次信封发出、返回或具名错误的包装器。"""

    def __init__(self, inner: TranscriptProtocol, observer: EnvelopeObserver) -> None:
        """初始化 transcript 出站观测包装器。

        承诺:
            包装 TranscriptProtocol 并为每次调用记录同 step_id 的 request 与 response/error。
        失败:
            入参为空或类型不匹配时触发 AssertionError。
        前置:
            inner 实现 TranscriptProtocol，observer 为 EnvelopeObserver 实例。
        """
        assert inner is not None, "inner must not be None"
        assert isinstance(observer, EnvelopeObserver), "observer must be an EnvelopeObserver"
        self._inner = inner
        self._observer = observer

    def append_task(self, req: AppendTaskReq) -> AppendTaskResp:
        """记录 append_task 信封往返。

        承诺:
            转发 AppendTaskReq 并记录请求与响应或 TranscriptAdapterError。
        失败:
            被包装适配器抛出 TranscriptAdapterError 时记录错误并原样向上抛出。
        前置:
            req 为 AppendTaskReq 实例。
        """
        assert isinstance(req, AppendTaskReq), "req must be an AppendTaskReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="AppendTaskReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.append_task(req)
        except TranscriptAdapterError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="AppendTaskReq",
                summary=ObservationSummary(operation="append_task", ok=False),
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="AppendTaskResp",
            summary=summarize_envelope(resp),
        )
        assert isinstance(resp, AppendTaskResp), "append_task must return AppendTaskResp"
        return resp

    def append_detail(self, req: AppendDetailReq) -> AppendDetailResp:
        """记录 append_detail 信封往返。

        承诺:
            转发 AppendDetailReq 并记录请求与响应或 TranscriptAdapterError。
        失败:
            被包装适配器抛出 TranscriptAdapterError 时记录错误并原样向上抛出。
        前置:
            req 为 AppendDetailReq 实例。
        """
        assert isinstance(req, AppendDetailReq), "req must be an AppendDetailReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="AppendDetailReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.append_detail(req)
        except TranscriptAdapterError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="AppendDetailReq",
                summary=ObservationSummary(operation="append_detail", ok=False),
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="AppendDetailResp",
            summary=summarize_envelope(resp),
        )
        assert isinstance(resp, AppendDetailResp), "append_detail must return AppendDetailResp"
        return resp

    def snapshot(self, req: SnapshotReq) -> SnapshotResp:
        """记录 snapshot 信封往返。

        承诺:
            转发 SnapshotReq 并记录请求与响应或 TranscriptAdapterError。
        失败:
            被包装适配器抛出 TranscriptAdapterError 时记录错误并原样向上抛出。
        前置:
            req 为 SnapshotReq 实例。
        """
        assert isinstance(req, SnapshotReq), "req must be a SnapshotReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="SnapshotReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.snapshot(req)
        except TranscriptAdapterError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="SnapshotReq",
                summary=ObservationSummary(operation="snapshot", ok=False),
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="SnapshotResp",
            summary=summarize_envelope(resp),
        )
        assert isinstance(resp, SnapshotResp), "snapshot must return SnapshotResp"
        return resp

    def append_result(self, req: AppendResultReq) -> AppendResultResp:
        """记录 append_result 信封往返。

        承诺:
            转发 AppendResultReq 并记录请求与响应或 TranscriptAdapterError。
        失败:
            被包装适配器抛出 TranscriptAdapterError 时记录错误并原样向上抛出。
        前置:
            req 为 AppendResultReq 实例。
        """
        assert isinstance(req, AppendResultReq), "req must be an AppendResultReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="AppendResultReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.append_result(req)
        except TranscriptAdapterError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="AppendResultReq",
                summary=ObservationSummary(
                    operation="append_result",
                    task_id=req.task_id,
                    ok=False,
                ),
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="AppendResultResp",
            summary=summarize_envelope(resp),
        )
        assert isinstance(resp, AppendResultResp), "append_result must return AppendResultResp"
        return resp

    def list_task_records(self, req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        """记录 list_task_records 信封往返。

        承诺:
            转发 ListTaskRecordsReq 并记录请求与响应或 TranscriptAdapterError。
        失败:
            被包装适配器抛出 TranscriptAdapterError 时记录错误并原样向上抛出。
        前置:
            req 为 ListTaskRecordsReq 实例。
        """
        assert isinstance(req, ListTaskRecordsReq), "req must be a ListTaskRecordsReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="ListTaskRecordsReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.list_task_records(req)
        except TranscriptAdapterError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="ListTaskRecordsReq",
                summary=ObservationSummary(
                    operation="list_task_records",
                    task_id=req.task_id,
                    ok=False,
                ),
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="ListTaskRecordsResp",
            summary=summarize_envelope(resp),
        )
        assert isinstance(resp, ListTaskRecordsResp), (
            "list_task_records must return ListTaskRecordsResp"
        )
        return resp


class ObservedStateUpdateTool:
    """记录 StateUpdateProtocol 信封往返、累计模型用量并触发软阈值告警的包装器。"""

    def __init__(self, inner: StateUpdateProtocol, observer: EnvelopeObserver) -> None:
        """初始化 state_update 出站观测包装器。

        承诺:
            包装 StateUpdateProtocol，在终态计入模型用量并检查软阈值预算。
        失败:
            入参为空或类型不匹配时触发 AssertionError。
        前置:
            inner 实现 StateUpdateProtocol，observer 为 EnvelopeObserver 实例。
        """
        assert inner is not None, "inner must not be None"
        assert isinstance(observer, EnvelopeObserver), "observer must be an EnvelopeObserver"
        self._inner = inner
        self._observer = observer

    def update_state(self, req: UpdateStateReq) -> UpdateStateResp:
        """记录 update_state 信封往返并在终态计入模型用量。

        承诺:
            转发 UpdateStateReq，在成功或 StateUpdateError 终态计入模型用量一次并检测预算。
        失败:
            被包装适配器抛出 StateUpdateError 时记录 error 阶段与用量后原样向上抛出。
        前置:
            req 为 UpdateStateReq 实例。
        """
        assert isinstance(req, UpdateStateReq), "req must be an UpdateStateReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="UpdateStateReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.update_state(req)
        except StateUpdateError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="UpdateStateReq",
                summary=ObservationSummary(
                    operation="update_state",
                    task_id=str(req.task_id),
                    ok=False,
                ),
                usage=exc.usage,
                count_usage=True,
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="UpdateStateResp",
            summary=summarize_envelope(resp),
            usage=resp.usage,
            count_usage=True,
        )
        assert isinstance(resp, UpdateStateResp), "update_state must return UpdateStateResp"
        return resp


class ObservedNoteWriteTool:
    """记录 NoteWriteProtocol 信封往返、累计模型用量并触发软阈值告警的包装器。"""

    def __init__(self, inner: NoteWriteProtocol, observer: EnvelopeObserver) -> None:
        """初始化 note_write 出站观测包装器。

        承诺:
            包装 NoteWriteProtocol，在终态计入模型用量并检查软阈值预算。
        失败:
            入参为空或类型不匹配时触发 AssertionError。
        前置:
            inner 实现 NoteWriteProtocol，observer 为 EnvelopeObserver 实例。
        """
        assert inner is not None, "inner must not be None"
        assert isinstance(observer, EnvelopeObserver), "observer must be an EnvelopeObserver"
        self._inner = inner
        self._observer = observer

    def write_note(self, req: WriteNoteReq) -> WriteNoteResp:
        """记录 write_note 信封往返并在终态计入模型用量。

        承诺:
            转发 WriteNoteReq，在成功或 NoteWriteError 终态计入模型用量一次并检测预算。
        失败:
            被包装适配器抛出 NoteWriteError 时记录 error 阶段与用量后原样向上抛出。
        前置:
            req 为 WriteNoteReq 实例。
        """
        assert isinstance(req, WriteNoteReq), "req must be a WriteNoteReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="WriteNoteReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.write_note(req)
        except NoteWriteError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="WriteNoteReq",
                summary=ObservationSummary(
                    operation="write_note",
                    task_id=str(req.task_id),
                    result_seq=req.result_seq,
                    result_source=req.result_source,
                    ok=False,
                ),
                usage=exc.usage,
                count_usage=True,
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="WriteNoteResp",
            summary=summarize_envelope(resp),
            usage=resp.usage,
            count_usage=True,
        )
        assert isinstance(resp, WriteNoteResp), "write_note must return WriteNoteResp"
        return resp


class ObservedIndexUpdateTool:
    """记录 IndexUpdateProtocol 信封往返、累计模型用量并触发软阈值告警的包装器。"""

    def __init__(self, inner: IndexUpdateProtocol, observer: EnvelopeObserver) -> None:
        """初始化 index_update 出站观测包装器。

        承诺:
            包装 IndexUpdateProtocol，在终态计入模型用量并检查软阈值预算。
        失败:
            入参为空或类型不匹配时触发 AssertionError。
        前置:
            inner 实现 IndexUpdateProtocol，observer 为 EnvelopeObserver 实例。
        """
        assert inner is not None, "inner must not be None"
        assert isinstance(observer, EnvelopeObserver), "observer must be an EnvelopeObserver"
        self._inner = inner
        self._observer = observer

    def update_index(self, req: UpdateIndexReq) -> UpdateIndexResp:
        """记录 update_index 信封往返并在终态计入模型用量。

        承诺:
            转发 UpdateIndexReq，在成功或 IndexUpdateError 终态计入模型用量一次并检测预算。
        失败:
            被包装适配器抛出 IndexUpdateError 时记录 error 阶段与用量后原样向上抛出。
        前置:
            req 为 UpdateIndexReq 实例。
        """
        assert isinstance(req, UpdateIndexReq), "req must be an UpdateIndexReq"
        step_id = self._observer.new_step_id()
        self._observer.record_event(
            step_id=step_id,
            phase="request",
            envelope_name="UpdateIndexReq",
            summary=summarize_envelope(req),
        )
        try:
            resp = self._inner.update_index(req)
        except IndexUpdateError as exc:
            self._observer.record_event(
                step_id=step_id,
                phase="error",
                envelope_name="UpdateIndexReq",
                summary=ObservationSummary(
                    operation="update_index",
                    task_id=str(req.task_id),
                    result_seq=req.result_seq,
                    ok=False,
                ),
                usage=exc.usage,
                count_usage=True,
                error_type=type(exc).__name__,
                error_code=exc.code,
            )
            raise
        self._observer.record_event(
            step_id=step_id,
            phase="response",
            envelope_name="UpdateIndexResp",
            summary=summarize_envelope(resp),
            usage=resp.usage,
            count_usage=True,
        )
        assert isinstance(resp, UpdateIndexResp), "update_index must return UpdateIndexResp"
        return resp
