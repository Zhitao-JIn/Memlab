"""WriteFlow 编排流程单元测试（使用 mock 出站适配器验证顺序与短路分支）。"""

from __future__ import annotations

import threading

import pytest

from memlab.adapters.host import (
    WriteDetailReq,
    WritePersistenceError,
    WriteTaskReferenceError,
    WriteTaskReq,
)
from memlab.adapters.state_update import StateRunnerError
from memlab.adapters.state_update.mock import MockStateUpdateTool
from memlab.adapters.transcript import (
    SnapshotReq,
    SnapshotResp,
    TranscriptAppendError,
    TranscriptSnapshotError,
)
from memlab.adapters.transcript.mock import MockTranscriptTool
from memlab.orchestrator import WriteFlow
from memlab.schemas import ZERO_USAGE, Usage

MISSING_UUID = "99999999-9999-4999-8999-999999999999"


def test_write_flow_orders_calls_and_returns_usage() -> None:
    """验证 write_task 按序调用 append_task/snapshot/update_state，write_detail 不调模型。"""
    t_mock = MockTranscriptTool()
    s_mock = MockStateUpdateTool(usage=Usage(input_tokens=25, output_tokens=11))
    flow = WriteFlow(t_mock, s_mock, lambda: "system prompt", threading.Lock())

    task_resp = flow.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert task_resp.state_error is None
    assert task_resp.usage == Usage(input_tokens=25, output_tokens=11)
    assert t_mock.calls == ["append_task", "snapshot"]
    assert len(s_mock.requests) == 1
    assert len(s_mock.requests[0].new_trace) == 1
    assert len(s_mock.requests[0].transcript) == 1

    detail_resp = flow.write_detail(WriteDetailReq(task_id=task_resp.task_id, text="step"))
    assert detail_resp.accepted is True
    assert t_mock.calls == ["append_task", "snapshot", "append_detail"]
    assert len(s_mock.requests) == 1


def test_write_flow_short_circuits_on_reference_or_append_error() -> None:
    """验证任务或父任务缺失及落盘前故障短路，不读快照、不启动状态更新。"""
    t_mock = MockTranscriptTool()
    s_mock = MockStateUpdateTool()
    flow = WriteFlow(t_mock, s_mock, lambda: "system prompt", threading.Lock())

    with pytest.raises(WriteTaskReferenceError) as ref_exc:
        flow.write_task(WriteTaskReq(text="x", scope="s", parent_task_id=MISSING_UUID))
    assert ref_exc.value.field == "parent_task_id"
    assert t_mock.calls == ["append_task"]
    assert s_mock.requests == []

    err_flow = WriteFlow(
        MockTranscriptTool(error_to_raise=TranscriptAppendError("disk full")),
        s_mock,
        lambda: "system prompt",
        threading.Lock(),
    )
    with pytest.raises(WritePersistenceError):
        err_flow.write_task(WriteTaskReq(text="x", scope="s"))
    assert s_mock.requests == []


def test_write_flow_returns_partial_success_on_snapshot_or_state_error() -> None:
    """验证任务落盘后快照或状态更新失败时返回已落盘 task_id、累计用量与 state_error。"""

    def _fail_snapshot(_req: SnapshotReq) -> SnapshotResp:
        raise TranscriptSnapshotError("corrupt file")

    t_mock = MockTranscriptTool(on_snapshot=_fail_snapshot)
    s_mock = MockStateUpdateTool()
    flow_snap_err = WriteFlow(t_mock, s_mock, lambda: "system prompt", threading.Lock())

    resp1 = flow_snap_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp1.task_id
    assert resp1.usage == ZERO_USAGE
    assert resp1.state_error is not None
    assert "TRANSCRIPT_SNAPSHOT_ERROR" in resp1.state_error
    assert s_mock.requests == []

    def _fail_prompt() -> str:
        raise FileNotFoundError("missing update_state.txt")

    flow_prompt_err = WriteFlow(
        MockTranscriptTool(),
        s_mock,
        _fail_prompt,
        threading.Lock(),
    )
    resp_prompt = flow_prompt_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp_prompt.task_id
    assert resp_prompt.usage == ZERO_USAGE
    assert resp_prompt.state_error is not None
    assert "PROMPT_LOAD_ERROR" in resp_prompt.state_error
    assert s_mock.requests == []

    flow_state_err = WriteFlow(
        MockTranscriptTool(),
        MockStateUpdateTool(
            error_to_raise=StateRunnerError(
                "api failure",
                usage=Usage(input_tokens=40, output_tokens=5),
                code="RUNNER_API_ERROR",
            )
        ),
        lambda: "system prompt",
        threading.Lock(),
    )
    resp2 = flow_state_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp2.task_id
    assert resp2.usage == Usage(input_tokens=40, output_tokens=5)
    assert resp2.state_error is not None
    assert "RUNNER_API_ERROR" in resp2.state_error
