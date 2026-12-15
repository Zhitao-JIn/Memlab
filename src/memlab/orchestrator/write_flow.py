"""编排层写流程主流程实现（只保留调用顺序、锁与短路分支）。"""

from __future__ import annotations

import threading
from collections.abc import Callable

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
from memlab.adapters.index_update import IndexUpdateError, IndexUpdateProtocol
from memlab.adapters.note_write import NoteWriteError, NoteWriteProtocol
from memlab.adapters.state_update import StateUpdateError, StateUpdateProtocol
from memlab.adapters.transcript import (
    SnapshotReq,
    TranscriptAdapterError,
    TranscriptProtocol,
)
from memlab.orchestrator.utils.write_requests import (
    build_append_detail_req,
    build_append_estimated_result_req,
    build_append_task_req,
    build_append_verified_result_req,
    build_list_task_records_req,
    build_update_index_req,
    build_update_state_req,
    build_write_note_req,
)
from memlab.orchestrator.utils.write_results import (
    ResultFlowState,
    build_prompt_load_failed_resp,
    build_result_adapter_failure,
    build_result_prompt_failure,
    build_state_failed_task_resp,
    build_success_task_resp,
    build_verify_adapter_failure,
    build_verify_prompt_failure,
    build_verify_result_resp,
    build_write_detail_resp,
    build_write_result_resp,
    build_zero_usage_state_failed_resp,
    translate_transcript_error,
)


class WriteFlow:
    """实现 WriteFlowProtocol 的写任务、写细节、写结果与补验证编排流程。"""

    def __init__(
        self,
        transcript: TranscriptProtocol,
        state_update: StateUpdateProtocol,
        note_write: NoteWriteProtocol,
        index_update: IndexUpdateProtocol,
        prompt_loader: Callable[[], str],
        write_note_prompt_loader: Callable[[], str],
        update_index_prompt_loader: Callable[[], str],
        task_lock: threading.Lock,
    ) -> None:
        """初始化写流程编排器。

        承诺:
            持有注入的出站适配器、三份提示词加载器与共享写流程锁，按序编排写入与后续步骤。
        失败:
            入参违反前置条件时触发 AssertionError。
        前置:
            transcript、state_update、note_write、index_update 为有效适配器实例；
            三个 prompt_loader 均为无参返回提示词字符串的可调用对象；
            task_lock 为外部注入的 threading.Lock 实例。
        """
        assert transcript is not None, "transcript must not be None"
        assert state_update is not None, "state_update must not be None"
        assert note_write is not None, "note_write must not be None"
        assert index_update is not None, "index_update must not be None"
        assert callable(prompt_loader), "prompt_loader must be callable"
        assert callable(write_note_prompt_loader), "write_note_prompt_loader must be callable"
        assert callable(update_index_prompt_loader), "update_index_prompt_loader must be callable"
        assert callable(getattr(task_lock, "acquire", None)) and callable(
            getattr(task_lock, "release", None)
        ), "task_lock must be a lock object"
        self._transcript = transcript
        self._state_update = state_update
        self._note_write = note_write
        self._index_update = index_update
        self._prompt_loader = prompt_loader
        self._write_note_prompt_loader = write_note_prompt_loader
        self._update_index_prompt_loader = update_index_prompt_loader
        self._task_lock = task_lock

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """先追加任务记录，再读取快照、加载提示词并执行一次状态更新（共享写锁串行）。

        承诺:
            任务记录落盘后无论快照、提示词加载或状态更新是否失败，均返回已落盘 task_id 与
            累计用量；落盘前失败则抛出 WriteFlowError 且不启动状态更新。
        失败:
            父任务引用无效抛出 WriteTaskReferenceError；存储失败抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteTaskReq 信封。
        """
        assert isinstance(req, WriteTaskReq), "req must be a WriteTaskReq"

        with self._task_lock:
            # step 1: 校验父任务并追加任务记录
            try:
                append_resp = self._transcript.append_task(build_append_task_req(req))
            except TranscriptAdapterError as exc:
                raise translate_transcript_error(exc) from exc

            # step 2: 读取全库快照，失败时返回部分成功（零用量）
            try:
                snapshot_resp = self._transcript.snapshot(SnapshotReq())
            except TranscriptAdapterError as exc:
                resp = build_zero_usage_state_failed_resp(append_resp.task_id, exc)
                assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
                return resp

            # step 3: 加载更新状态系统提示词，失败时返回部分成功（零用量）并跳过模型调用
            try:
                system_prompt = self._prompt_loader()
            except (OSError, ValueError) as exc:
                resp = build_prompt_load_failed_resp(append_resp.task_id, exc)
                assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
                return resp

            # step 4: 触发一次状态更新，失败时返回部分成功并保留已消耗用量
            update_req = build_update_state_req(
                task_id=append_resp.task_id,
                scope=req.scope,
                system_prompt=system_prompt,
                task_record=append_resp.record,
                snapshot_records=snapshot_resp.records,
            )
            try:
                state_resp = self._state_update.update_state(update_req)
            except StateUpdateError as exc:
                resp = build_state_failed_task_resp(append_resp.task_id, exc.usage, exc)
                assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
                return resp

            resp = build_success_task_resp(append_resp.task_id, state_resp.usage)
            assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
            return resp

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        """追加任务细节记录（不读快照、不更新状态、不调用模型）。

        承诺:
            校验所属任务存在并追加细节记录后返回 WriteDetailResp(accepted=True)。
        失败:
            所属任务引用无效抛出 WriteTaskReferenceError；存储失败抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteDetailReq 信封。
        """
        assert isinstance(req, WriteDetailReq), "req must be a WriteDetailReq"
        try:
            self._transcript.append_detail(build_append_detail_req(req))
        except TranscriptAdapterError as exc:
            raise translate_transcript_error(exc) from exc
        resp = build_write_detail_resp()
        assert isinstance(resp, WriteDetailResp), "write_detail must return WriteDetailResp"
        return resp

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        """先追加估计结果记录，再依次记笔记、更新索引与更新状态（共享写锁串行）。

        承诺:
            结果落盘后按序执行记笔记、更新索引与更新状态，任一步失败即停止后续步骤并
            返回首个失败步骤的错误及累计用量。
        失败:
            任务引用无效抛出 WriteTaskReferenceError；落盘前存储故障抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteResultReq 信封。
        """
        assert isinstance(req, WriteResultReq), "req must be a WriteResultReq"

        with self._task_lock:
            state = ResultFlowState()

            # step 1: 校验任务并追加估计结果记录
            try:
                append_resp = self._transcript.append_result(
                    build_append_estimated_result_req(req)
                )
            except TranscriptAdapterError as exc:
                raise translate_transcript_error(exc) from exc

            result_seq = append_resp.record.seq

            # step 2: 按已落盘 seq 上界读取本任务轨迹
            try:
                trace_resp = self._transcript.list_task_records(
                    build_list_task_records_req(req.task_id, result_seq)
                )
            except TranscriptAdapterError as exc:
                return build_result_adapter_failure(state, "NOTE_WRITE_FAILED", exc)

            # step 3: 加载记笔记提示词并执行记笔记
            try:
                note_prompt = self._write_note_prompt_loader()
            except (OSError, ValueError) as exc:
                return build_result_prompt_failure(state, "NOTE_WRITE_FAILED", exc)
            try:
                note_resp = self._note_write.write_note(
                    build_write_note_req(
                        task_id=req.task_id,
                        result_seq=result_seq,
                        result_source="estimated",
                        system_prompt=note_prompt,
                        task_records=trace_resp.records,
                    )
                )
            except NoteWriteError as exc:
                return build_result_adapter_failure(state, "NOTE_WRITE_FAILED", exc)
            state.add(note_resp.usage)

            # step 4: 加载更新索引提示词并执行更新索引
            try:
                index_prompt = self._update_index_prompt_loader()
            except (OSError, ValueError) as exc:
                return build_result_prompt_failure(state, "INDEX_UPDATE_FAILED", exc)
            try:
                index_resp = self._index_update.update_index(
                    build_update_index_req(
                        task_id=req.task_id,
                        result_seq=result_seq,
                        system_prompt=index_prompt,
                    )
                )
            except IndexUpdateError as exc:
                return build_result_adapter_failure(state, "INDEX_UPDATE_FAILED", exc)
            state.add(index_resp.usage)

            # step 5: 读取全库快照并加载更新状态提示词
            try:
                snapshot_resp = self._transcript.snapshot(SnapshotReq())
            except TranscriptAdapterError as exc:
                return build_result_adapter_failure(state, "STATE_UPDATE_FAILED", exc)
            try:
                state_prompt = self._prompt_loader()
            except (OSError, ValueError) as exc:
                return build_result_prompt_failure(state, "STATE_UPDATE_FAILED", exc)

            # step 6: 触发状态更新（携带 result_seq 且要求本次写入 state.md）
            try:
                state_resp = self._state_update.update_state(
                    build_update_state_req(
                        task_id=req.task_id,
                        scope=append_resp.scope,
                        system_prompt=state_prompt,
                        new_trace_records=trace_resp.records,
                        snapshot_records=snapshot_resp.records,
                        require_write=True,
                        result_seq=result_seq,
                    )
                )
            except StateUpdateError as exc:
                return build_result_adapter_failure(state, "STATE_UPDATE_FAILED", exc)

            resp = build_write_result_resp(state.add(state_resp.usage))
            assert isinstance(resp, WriteResultResp), "write_result must return WriteResultResp"
            return resp

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        """先追加验证结果记录，再依次记笔记与更新索引（不更新状态，共享写锁串行）。

        承诺:
            验证落盘后按序执行记笔记与更新索引，任一步失败即停止后续步骤并返回首个失败
            步骤的错误及累计用量。
        失败:
            任务引用无效抛出 WriteTaskReferenceError；落盘前存储故障抛出 WritePersistenceError。
        前置:
            req 为合法的 VerifyResultReq 信封。
        """
        assert isinstance(req, VerifyResultReq), "req must be a VerifyResultReq"

        with self._task_lock:
            state = ResultFlowState()

            # step 1: 校验任务并追加验证结果记录
            try:
                append_resp = self._transcript.append_result(
                    build_append_verified_result_req(req)
                )
            except TranscriptAdapterError as exc:
                raise translate_transcript_error(exc) from exc

            result_seq = append_resp.record.seq

            # step 2: 按已落盘 seq 上界读取本任务轨迹
            try:
                trace_resp = self._transcript.list_task_records(
                    build_list_task_records_req(req.task_id, result_seq)
                )
            except TranscriptAdapterError as exc:
                return build_verify_adapter_failure(state, "NOTE_WRITE_FAILED", exc)

            # step 3: 加载记笔记提示词并执行记笔记
            try:
                note_prompt = self._write_note_prompt_loader()
            except (OSError, ValueError) as exc:
                return build_verify_prompt_failure(state, "NOTE_WRITE_FAILED", exc)
            try:
                note_resp = self._note_write.write_note(
                    build_write_note_req(
                        task_id=req.task_id,
                        result_seq=result_seq,
                        result_source="verified",
                        system_prompt=note_prompt,
                        task_records=trace_resp.records,
                    )
                )
            except NoteWriteError as exc:
                return build_verify_adapter_failure(state, "NOTE_WRITE_FAILED", exc)
            state.add(note_resp.usage)

            # step 4: 加载更新索引提示词并执行更新索引
            try:
                index_prompt = self._update_index_prompt_loader()
            except (OSError, ValueError) as exc:
                return build_verify_prompt_failure(state, "INDEX_UPDATE_FAILED", exc)
            try:
                index_resp = self._index_update.update_index(
                    build_update_index_req(
                        task_id=req.task_id,
                        result_seq=result_seq,
                        system_prompt=index_prompt,
                    )
                )
            except IndexUpdateError as exc:
                return build_verify_adapter_failure(state, "INDEX_UPDATE_FAILED", exc)

            resp = build_verify_result_resp(state.add(index_resp.usage))
            assert isinstance(resp, VerifyResultResp), "verify_result must return VerifyResultResp"
            return resp
