"""HostFacade 入口适配器边界映射与预留方法测试（使用 mock WriteFlowProtocol）。"""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any, cast

import pytest

from memlab.adapters.host import (
    VerifyResultFailure,
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteFlowError,
    WritePersistenceError,
    WriteResultFailure,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReferenceError,
    WriteTaskReq,
    WriteTaskResp,
)
from memlab.adapters.host.host_facade import HostFacade
from memlab.facade import (
    FacadeInvalidFieldError,
    FacadeNotImplementedError,
    FacadeTaskNotFoundError,
    FacadeWriteError,
)
from memlab.facade.interface import MemoryFacadeProtocol
from memlab.facade.schemas import (
    MetadataPair as FacadeMetadataPair,
)
from memlab.facade.schemas import (
    QueryReq,
)
from memlab.facade.schemas import (
    VerifyResultReq as FacadeVerifyResultReq,
)
from memlab.facade.schemas import (
    WriteDetailReq as FacadeWriteDetailReq,
)
from memlab.facade.schemas import (
    WriteResultReq as FacadeWriteResultReq,
)
from memlab.facade.schemas import (
    WriteTaskReq as FacadeWriteTaskReq,
)
from memlab.schemas import Usage

TASK_UUID = "11111111-1111-4111-8111-111111111111"
PARENT_UUID = "22222222-2222-4222-8222-222222222222"


class _MockWriteFlow:
    """可控的 WriteFlowProtocol mock 实现。"""

    def __init__(
        self,
        *,
        task_resp: WriteTaskResp | None = None,
        result_resp: WriteResultResp | None = None,
        verify_resp: VerifyResultResp | None = None,
        error: WriteFlowError | None = None,
    ) -> None:
        self._task_resp = task_resp or WriteTaskResp(
            task_id=TASK_UUID,
            usage=Usage(input_tokens=12, output_tokens=7),
            state_error=None,
        )
        self._result_resp = result_resp or WriteResultResp(
            accepted=True,
            usage=Usage(input_tokens=15, output_tokens=8),
            error=None,
        )
        self._verify_resp = verify_resp or VerifyResultResp(
            accepted=True,
            usage=Usage(input_tokens=10, output_tokens=4),
            error=None,
        )
        self._error = error
        self.task_reqs: list[WriteTaskReq] = []
        self.detail_reqs: list[WriteDetailReq] = []
        self.result_reqs: list[WriteResultReq] = []
        self.verify_reqs: list[VerifyResultReq] = []

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        self.task_reqs.append(req)
        if self._error is not None:
            raise self._error
        return self._task_resp

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        self.detail_reqs.append(req)
        if self._error is not None:
            raise self._error
        return WriteDetailResp(accepted=True)

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        self.result_reqs.append(req)
        if self._error is not None:
            raise self._error
        return self._result_resp

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        self.verify_reqs.append(req)
        if self._error is not None:
            raise self._error
        return self._verify_resp


def test_host_facade_maps_requests_responses_and_partial_success() -> None:
    """验证 HostFacade 正确转换请求/响应及部分成功状态错误。"""
    ts = datetime(2026, 12, 15, 1, 0, 0, tzinfo=UTC)
    flow = _MockWriteFlow(
        task_resp=WriteTaskResp(
            task_id=TASK_UUID,
            usage=Usage(input_tokens=20, output_tokens=9),
            state_error="STATE_RUNNER_ERROR: failed",
        )
    )
    facade: MemoryFacadeProtocol = HostFacade(flow)

    resp = facade.write_task(
        FacadeWriteTaskReq(
            text="solve",
            scope="level/1",
            parent_task_id=PARENT_UUID,
            occurred_at=ts,
            metadata=(FacadeMetadataPair(key="k", value="v"),),
            payload_json='{"a":1}',
        )
    )
    assert resp.task_id == TASK_UUID
    assert resp.usage.input_tokens == 20
    assert resp.usage.output_tokens == 9
    assert resp.error is not None
    assert resp.error.code == "STATE_UPDATE_FAILED"

    detail_resp = facade.write_detail(
        FacadeWriteDetailReq(task_id=TASK_UUID, text="step 1", occurred_at=ts)
    )
    assert detail_resp.accepted is True
    assert len(flow.task_reqs) == 1
    assert len(flow.detail_reqs) == 1


def test_host_facade_rejects_bypassed_invalid_requests_before_flow() -> None:
    """验证绕过 Pydantic 构造的非法请求在方法边界抛出 FacadeInvalidFieldError 且不调用流程。"""
    flow = _MockWriteFlow()
    facade = HostFacade(flow)

    bad_task_req = FacadeWriteTaskReq.model_construct(
        text="",
        scope="level/1",
        parent_task_id="not-a-uuid",
        occurred_at=None,
        metadata=(),
        payload_json="",
    )
    with pytest.raises(FacadeInvalidFieldError):
        facade.write_task(bad_task_req)

    bad_detail_req = FacadeWriteDetailReq.model_construct(
        task_id="bad-uuid",
        text="ok",
        occurred_at=None,
        metadata=(),
        payload_json="",
    )
    with pytest.raises(FacadeInvalidFieldError):
        facade.write_detail(bad_detail_req)

    with pytest.raises(FacadeInvalidFieldError):
        facade.write_task(cast(Any, "not a request"))

    copied_with_scope = FacadeWriteDetailReq(task_id=TASK_UUID, text="ok").model_copy(
        update={"scope": "forbidden/scope"}
    )
    with pytest.raises(FacadeInvalidFieldError) as scope_exc:
        facade.write_detail(copied_with_scope)
    assert scope_exc.value.field == "scope"

    bad_meta_key = FacadeMetadataPair(key="k", value="v").model_copy(update={"key": ""})
    with pytest.raises(FacadeInvalidFieldError) as meta_key_exc:
        facade.write_task(
            FacadeWriteTaskReq(text="ok", scope="s/1", metadata=(bad_meta_key,))
        )
    assert meta_key_exc.value.field == "metadata"

    bad_meta_extra = FacadeMetadataPair(key="k", value="v").model_copy(update={"extra": "x"})
    with pytest.raises(FacadeInvalidFieldError) as meta_extra_exc:
        facade.write_detail(
            FacadeWriteDetailReq(task_id=TASK_UUID, text="ok", metadata=(bad_meta_extra,))
        )
    assert meta_extra_exc.value.field == "extra"

    assert flow.task_reqs == []
    assert flow.detail_reqs == []


def test_host_facade_translates_flow_errors_and_unimplemented_methods() -> None:
    """验证写流程具名错误翻译、结果/验证部分成功映射与 query 抛出 FacadeNotImplementedError。"""
    ref_facade = HostFacade(
        _MockWriteFlow(error=WriteTaskReferenceError(PARENT_UUID, field="parent_task_id"))
    )
    with pytest.raises(FacadeTaskNotFoundError) as ref_exc:
        ref_facade.write_task(FacadeWriteTaskReq(text="x", scope="s", parent_task_id=PARENT_UUID))
    assert ref_exc.value.field == "parent_task_id"
    assert ref_exc.value.task_id == PARENT_UUID

    persist_facade = HostFacade(_MockWriteFlow(error=WritePersistenceError("disk error")))
    with pytest.raises(FacadeWriteError):
        persist_facade.write_detail(FacadeWriteDetailReq(task_id=TASK_UUID, text="step"))
    with pytest.raises(FacadeWriteError):
        persist_facade.write_result(
            FacadeWriteResultReq(
                task_id=TASK_UUID,
                estimated_result="success",
                estimated_reason="ok",
            )
        )
    with pytest.raises(FacadeWriteError):
        persist_facade.verify_result(
            FacadeVerifyResultReq(
                task_id=TASK_UUID,
                verified_result="success",
                verified_reason="ok",
                verifier="user",
            )
        )

    partial_facade = HostFacade(
        _MockWriteFlow(
            result_resp=WriteResultResp(
                accepted=True,
                usage=Usage(input_tokens=7, output_tokens=3),
                error=WriteResultFailure(code="INDEX_UPDATE_FAILED", message="index bad"),
            ),
            verify_resp=VerifyResultResp(
                accepted=True,
                usage=Usage(input_tokens=5, output_tokens=2),
                error=VerifyResultFailure(code="NOTE_WRITE_FAILED", message="note bad"),
            ),
        )
    )
    wr_resp = partial_facade.write_result(
        FacadeWriteResultReq(
            task_id=TASK_UUID,
            estimated_result="success",
            estimated_reason="ok",
        )
    )
    assert wr_resp.accepted is True
    assert wr_resp.error is not None
    assert wr_resp.error.code == "INDEX_UPDATE_FAILED"

    vr_resp = partial_facade.verify_result(
        FacadeVerifyResultReq(
            task_id=TASK_UUID,
            verified_result="failure",
            verified_reason="actually failed",
            verifier="mechanical",
        )
    )
    assert vr_resp.accepted is True
    assert vr_resp.error is not None
    assert vr_resp.error.code == "NOTE_WRITE_FAILED"

    with pytest.raises(FacadeNotImplementedError) as q_exc:
        persist_facade.query(QueryReq(context="what happened?"))
    assert q_exc.value.operation == "query"
