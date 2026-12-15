"""WriteFlow 编排流程单元测试（使用 mock 出站适配器验证顺序与短路分支）。"""

from __future__ import annotations

import threading
from collections.abc import Callable

import pytest

from memlab.adapters.host import (
    VerifyResultReq,
    WriteDetailReq,
    WritePersistenceError,
    WriteResultReq,
    WriteTaskReferenceError,
    WriteTaskReq,
)
from memlab.adapters.index_update import IndexRunnerError
from memlab.adapters.index_update.mock import MockIndexUpdateTool
from memlab.adapters.note_write import NoteRunnerError
from memlab.adapters.note_write.mock import MockNoteWriteTool
from memlab.adapters.state_update import StateRunnerError
from memlab.adapters.state_update.mock import MockStateUpdateTool
from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendResultReq,
    AppendTaskReq,
    ListTaskRecordsReq,
    ListTaskRecordsResp,
    SnapshotReq,
    SnapshotResp,
    TranscriptAppendError,
    TranscriptSnapshotError,
    TranscriptTaskReadError,
)
from memlab.adapters.transcript.mock import MockTranscriptTool
from memlab.orchestrator import WriteFlow
from memlab.schemas import ZERO_USAGE, Usage

MISSING_UUID = "99999999-9999-4999-8999-999999999999"


def _make_flow(
    t_mock: MockTranscriptTool,
    s_mock: MockStateUpdateTool,
    n_mock: MockNoteWriteTool | None = None,
    i_mock: MockIndexUpdateTool | None = None,
    *,
    state_prompt: Callable[[], str] = lambda: "state prompt",
    note_prompt: Callable[[], str] = lambda: "note prompt",
    index_prompt: Callable[[], str] = lambda: "index prompt",
) -> WriteFlow:
    return WriteFlow(
        t_mock,
        s_mock,
        n_mock or MockNoteWriteTool(),
        i_mock or MockIndexUpdateTool(),
        state_prompt,
        note_prompt,
        index_prompt,
        threading.Lock(),
    )


def test_write_flow_orders_calls_and_returns_usage() -> None:
    """验证 write_task 按序调用 append_task/snapshot/update_state，write_detail 不调模型。"""
    t_mock = MockTranscriptTool()
    s_mock = MockStateUpdateTool(usage=Usage(input_tokens=25, output_tokens=11))
    flow = _make_flow(t_mock, s_mock)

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
    """验证任务或父任务缺失及落盘前故障短路，不读快照、不启动后续步骤。"""
    t_mock = MockTranscriptTool()
    s_mock = MockStateUpdateTool()
    flow = _make_flow(t_mock, s_mock)

    with pytest.raises(WriteTaskReferenceError) as ref_exc:
        flow.write_task(WriteTaskReq(text="x", scope="s", parent_task_id=MISSING_UUID))
    assert ref_exc.value.field == "parent_task_id"
    assert t_mock.calls == ["append_task"]
    assert s_mock.requests == []

    err_flow = _make_flow(
        MockTranscriptTool(error_to_raise=TranscriptAppendError("disk full")),
        s_mock,
    )
    with pytest.raises(WritePersistenceError):
        err_flow.write_task(WriteTaskReq(text="x", scope="s"))
    with pytest.raises(WritePersistenceError):
        err_flow.write_result(
            WriteResultReq(
                task_id=MISSING_UUID,
                estimated_result="success",
                estimated_reason="ok",
            )
        )
    assert s_mock.requests == []


def test_write_flow_returns_partial_success_on_snapshot_or_state_error() -> None:
    """验证任务落盘后快照或状态更新失败时返回已落盘 task_id、累计用量与 state_error。"""

    def _fail_snapshot(_req: SnapshotReq) -> SnapshotResp:
        raise TranscriptSnapshotError("corrupt file")

    t_mock = MockTranscriptTool(on_snapshot=_fail_snapshot)
    s_mock = MockStateUpdateTool()
    flow_snap_err = _make_flow(t_mock, s_mock)

    resp1 = flow_snap_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp1.task_id
    assert resp1.usage == ZERO_USAGE
    assert resp1.state_error is not None
    assert "TRANSCRIPT_SNAPSHOT_ERROR" in resp1.state_error
    assert s_mock.requests == []

    def _fail_prompt() -> str:
        raise FileNotFoundError("missing update_state.txt")

    flow_prompt_err = _make_flow(MockTranscriptTool(), s_mock, state_prompt=_fail_prompt)
    resp_prompt = flow_prompt_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp_prompt.task_id
    assert resp_prompt.usage == ZERO_USAGE
    assert resp_prompt.state_error is not None
    assert "PROMPT_LOAD_ERROR" in resp_prompt.state_error
    assert s_mock.requests == []

    flow_state_err = _make_flow(
        MockTranscriptTool(),
        MockStateUpdateTool(
            error_to_raise=StateRunnerError(
                "api failure",
                usage=Usage(input_tokens=40, output_tokens=5),
                code="RUNNER_API_ERROR",
            )
        ),
    )
    resp2 = flow_state_err.write_task(WriteTaskReq(text="goal", scope="s/1"))
    assert resp2.task_id
    assert resp2.usage == Usage(input_tokens=40, output_tokens=5)
    assert resp2.state_error is not None
    assert "RUNNER_API_ERROR" in resp2.state_error


def test_write_result_and_verify_result_orchestration_and_short_circuits() -> None:
    """验证 write_result 三步与 verify_result 两步顺序、用量累加及各步失败短路。"""
    t_mock = MockTranscriptTool()
    s_mock = MockStateUpdateTool(usage=Usage(input_tokens=10, output_tokens=5))
    n_mock = MockNoteWriteTool(usage=Usage(input_tokens=20, output_tokens=8))
    i_mock = MockIndexUpdateTool(usage=Usage(input_tokens=7, output_tokens=3))
    flow = _make_flow(t_mock, s_mock, n_mock, i_mock)

    task_resp = flow.write_task(WriteTaskReq(text="goal", scope="s/1"))
    flow.write_detail(WriteDetailReq(task_id=task_resp.task_id, text="step 1"))
    t_mock.calls.clear()

    wr_resp = flow.write_result(
        WriteResultReq(
            task_id=task_resp.task_id,
            estimated_result="success",
            estimated_reason="looks good",
        )
    )
    assert wr_resp.accepted is True
    assert wr_resp.error is None
    assert wr_resp.usage == Usage(input_tokens=37, output_tokens=16)
    assert t_mock.calls == ["append_result", "list_task_records", "snapshot"]
    assert n_mock.requests[-1].result_seq == 2
    assert n_mock.requests[-1].result_source == "estimated"
    assert i_mock.requests[-1].result_seq == 2
    assert s_mock.requests[-1].require_write is True

    t_mock.calls.clear()
    vr_resp = flow.verify_result(
        VerifyResultReq(
            task_id=task_resp.task_id,
            verified_result="failure",
            verified_reason="missed edge case",
            verifier="mechanical",
        )
    )
    assert vr_resp.accepted is True
    assert vr_resp.error is None
    assert vr_resp.usage == Usage(input_tokens=27, output_tokens=11)
    assert t_mock.calls == ["append_result", "list_task_records"]
    assert n_mock.requests[1].result_seq == 3
    assert n_mock.requests[1].result_source == "verified"
    assert i_mock.requests[1].result_seq == 3

    # 记笔记失败时短路，不调索引与状态
    note_err_flow = _make_flow(
        t_mock,
        MockStateUpdateTool(),
        MockNoteWriteTool(
            error_to_raise=NoteRunnerError(
                "note failed",
                usage=Usage(input_tokens=6, output_tokens=2),
            )
        ),
        MockIndexUpdateTool(),
    )
    bad_note_resp = note_err_flow.write_result(
        WriteResultReq(
            task_id=task_resp.task_id,
            estimated_result="unknown",
            estimated_reason="retry",
        )
    )
    assert bad_note_resp.error is not None
    assert bad_note_resp.error.code == "NOTE_WRITE_FAILED"
    assert bad_note_resp.usage == Usage(input_tokens=6, output_tokens=2)

    # 索引失败时保留笔记用量并短路状态更新
    idx_err_flow = _make_flow(
        t_mock,
        MockStateUpdateTool(),
        MockNoteWriteTool(usage=Usage(input_tokens=11, output_tokens=4)),
        MockIndexUpdateTool(
            error_to_raise=IndexRunnerError(
                "index failed",
                usage=Usage(input_tokens=5, output_tokens=1),
            )
        ),
    )
    bad_idx_resp = idx_err_flow.verify_result(
        VerifyResultReq(
            task_id=task_resp.task_id,
            verified_result="success",
            verified_reason="ok",
            verifier="user",
        )
    )
    assert bad_idx_resp.error is not None
    assert bad_idx_resp.error.code == "INDEX_UPDATE_FAILED"
    assert bad_idx_resp.usage == Usage(input_tokens=16, output_tokens=5)

    # list_task_records 失败映射到 NOTE_WRITE_FAILED
    def _fail_list(_req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        raise TranscriptTaskReadError("corrupt task")

    list_err_t = MockTranscriptTool(on_list_task_records=_fail_list)
    seeded = list_err_t.append_task(AppendTaskReq(text="g", scope="s"))
    list_err_flow = _make_flow(list_err_t, MockStateUpdateTool())
    list_fail_resp = list_err_flow.write_result(
        WriteResultReq(
            task_id=seeded.task_id,
            estimated_result="success",
            estimated_reason="ok",
        )
    )
    assert list_fail_resp.error is not None
    assert list_fail_resp.error.code == "NOTE_WRITE_FAILED"
    assert list_fail_resp.usage == ZERO_USAGE


def test_write_result_passes_through_seq_to_exclude_newer_details() -> None:
    """验证结果编排向 list_task_records 传入刚落盘结果的 seq，排除读前已存在的更高序号细节。"""
    seen_list_reqs: list[ListTaskRecordsReq] = []
    inner_t = MockTranscriptTool()
    task_resp = inner_t.append_task(AppendTaskReq(text="goal", scope="s/1"))
    inner_t.append_detail(AppendDetailReq(task_id=task_resp.task_id, text="detail seq 1"))

    def _append_then_inject_newer_detail(req: AppendResultReq) -> object:
        res = inner_t.append_result(req)
        # 在 list_task_records 调用前注入一条 seq=3 的后续细节
        inner_t.append_detail(AppendDetailReq(task_id=req.task_id, text="newer detail seq 3"))
        return res

    def _record_list_req(req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        seen_list_reqs.append(req)
        return inner_t.list_task_records(req)

    wrapped_t = MockTranscriptTool(
        on_append_result=_append_then_inject_newer_detail,  # type: ignore[arg-type]
        on_list_task_records=_record_list_req,
    )
    n_mock = MockNoteWriteTool()
    flow = _make_flow(wrapped_t, MockStateUpdateTool(), n_mock, MockIndexUpdateTool())

    resp = flow.write_result(
        WriteResultReq(
            task_id=task_resp.task_id,
            estimated_result="success",
            estimated_reason="ok",
        )
    )
    assert resp.error is None
    assert len(seen_list_reqs) == 1
    assert seen_list_reqs[0].through_seq == 2
    assert [item.seq for item in n_mock.requests[0].new_trace] == [0, 1, 2]
