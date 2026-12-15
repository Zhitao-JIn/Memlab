"""编排层写任务与写细节主流程实现（只保留调用顺序与分支）。"""

from __future__ import annotations

import threading
from collections.abc import Callable

from memlab.adapters.host import WriteDetailReq, WriteDetailResp, WriteTaskReq, WriteTaskResp
from memlab.adapters.state_update import StateUpdateError, StateUpdateProtocol
from memlab.adapters.transcript import (
    SnapshotReq,
    TranscriptAdapterError,
    TranscriptProtocol,
)
from memlab.orchestrator.utils.write_requests import (
    build_append_detail_req,
    build_append_task_req,
    build_update_state_req,
)
from memlab.orchestrator.utils.write_results import (
    build_prompt_load_failed_resp,
    build_state_failed_task_resp,
    build_success_task_resp,
    build_write_detail_resp,
    build_zero_usage_state_failed_resp,
    translate_transcript_error,
)


class WriteFlow:
    """实现 WriteFlowProtocol 的写任务与写细节编排流程。"""

    def __init__(
        self,
        transcript: TranscriptProtocol,
        state_update: StateUpdateProtocol,
        prompt_loader: Callable[[], str],
        task_lock: threading.Lock,
    ) -> None:
        """初始化写流程编排器。

        承诺:
            持有注入的出站适配器、提示词加载器与写任务串行锁，按序编排写入与状态更新。
        失败:
            入参违反前置条件时触发 AssertionError。
        前置:
            transcript 与 state_update 为有效适配器实例；
            prompt_loader 为无参返回提示词字符串的可调用对象；
            task_lock 为外部注入的 threading.Lock 实例。
        """
        assert transcript is not None, "transcript must not be None"
        assert state_update is not None, "state_update must not be None"
        assert callable(prompt_loader), "prompt_loader must be callable"
        assert callable(getattr(task_lock, "acquire", None)) and callable(
            getattr(task_lock, "release", None)
        ), "task_lock must be a lock object"
        self._transcript = transcript
        self._state_update = state_update
        self._prompt_loader = prompt_loader
        self._task_lock = task_lock

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """先追加任务记录，再读取快照、加载提示词并执行一次状态更新（同实例串行）。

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
