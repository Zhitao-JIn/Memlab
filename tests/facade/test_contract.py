"""facade 公开出口（interface / schemas / errors）契约回归测试。"""

from __future__ import annotations

import inspect
import subprocess
import sys
from datetime import UTC, datetime
from typing import Any, cast, get_type_hints

import pytest
from pydantic import BaseModel, ValidationError

from memlab.facade import (
    FacadeError,
    FacadeInvalidFieldError,
    FacadeTaskNotFoundError,
    FacadeWriteError,
)
from memlab.facade.interface import MemoryFacadeProtocol
from memlab.facade.schemas import (
    FacadeFailure,
    FacadeUsage,
    MetadataPair,
    QueryReq,
    QueryResp,
    ResultValue,
    Verifier,
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)

TASK_UUID = "11111111-1111-4111-8111-111111111111"
PARENT_UUID = "22222222-2222-4222-8222-222222222222"
SAMPLE_TS = datetime(2026, 12, 13, 10, 0, 0, tzinfo=UTC)
ZERO_USAGE = FacadeUsage(input_tokens=0, output_tokens=0)
NONZERO_USAGE = FacadeUsage(input_tokens=120, output_tokens=45)


def _assert_json_roundtrip(model: BaseModel) -> None:
    """验证模型经 JSON 序列化再反序列化后与原对象完全相等。"""
    restored = type(model).model_validate_json(model.model_dump_json())
    assert restored == model


def _assert_frozen(model: BaseModel, field_name: str, new_value: object) -> None:
    """验证 frozen=True 禁止运行期修改字段。"""
    with pytest.raises(ValidationError):
        setattr(cast(Any, model), field_name, new_value)


def test_metadata_pair_usage_and_failure_models() -> None:
    """验证 MetadataPair、FacadeUsage 与 FacadeFailure 的默认值、边界、不可变与往返。"""
    pair = MetadataPair(key="scene", value="")
    assert pair.value == ""
    _assert_frozen(pair, "key", "other")
    _assert_json_roundtrip(pair)

    with pytest.raises(ValidationError):
        MetadataPair(key="", value="v")

    usage = FacadeUsage(input_tokens=0, output_tokens=0)
    _assert_frozen(usage, "input_tokens", 1)
    _assert_json_roundtrip(usage)

    with pytest.raises(ValidationError):
        FacadeUsage(input_tokens=-1, output_tokens=0)
    with pytest.raises(ValidationError):
        FacadeUsage(input_tokens=0, output_tokens=-1)

    failure = FacadeFailure(code="STATE_UPDATE_FAILED", message="state runner failed")
    _assert_frozen(failure, "message", "other")
    _assert_json_roundtrip(failure)

    with pytest.raises(ValidationError):
        FacadeFailure(code="STATE_UPDATE_FAILED", message="")
    with pytest.raises(ValidationError):
        FacadeFailure(code=cast(Any, "UNKNOWN_CODE"), message="err")


def test_write_task_req_and_resp_contract() -> None:
    """验证 WriteTaskReq / WriteTaskResp 的默认透传、父任务 UUID、部分成功与非法错误码。"""
    req_default = WriteTaskReq(text="solve puzzle", scope="level/1")
    assert req_default.parent_task_id is None
    assert req_default.occurred_at is None
    assert req_default.metadata == ()
    assert req_default.payload_json == ""
    _assert_frozen(req_default, "text", "mutated")
    _assert_json_roundtrip(req_default)

    req_full = WriteTaskReq(
        text="sub task",
        scope="level/1",
        parent_task_id=PARENT_UUID,
        occurred_at=SAMPLE_TS,
        metadata=(MetadataPair(key="k1", value="v1"), MetadataPair(key="k2", value="")),
        payload_json='{"step": 1}',
    )
    assert req_full.parent_task_id == PARENT_UUID
    assert req_full.metadata[0].key == "k1"
    _assert_json_roundtrip(req_full)

    resp_ok = WriteTaskResp(task_id=TASK_UUID, usage=NONZERO_USAGE)
    assert resp_ok.error is None
    _assert_frozen(resp_ok, "task_id", PARENT_UUID)
    _assert_json_roundtrip(resp_ok)

    resp_partial = WriteTaskResp(
        task_id=TASK_UUID,
        usage=NONZERO_USAGE,
        error=FacadeFailure(code="STATE_UPDATE_FAILED", message="timeout"),
    )
    assert resp_partial.task_id == TASK_UUID
    assert resp_partial.error is not None
    _assert_json_roundtrip(resp_partial)

    for bad_code in ("NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED", "QUERY_FAILED"):
        with pytest.raises(ValidationError):
            WriteTaskResp(
                task_id=TASK_UUID,
                usage=ZERO_USAGE,
                error=FacadeFailure(code=cast(Any, bad_code), message="bad"),
            )


def test_write_detail_req_and_resp_contract() -> None:
    """验证 WriteDetailReq / WriteDetailResp 的构造、不可变、accepted 约束与往返。"""
    req = WriteDetailReq(
        task_id=TASK_UUID,
        text="opened locked chest",
        occurred_at=SAMPLE_TS,
        metadata=(MetadataPair(key="tool", value="key"),),
        payload_json='{"ok": true}',
    )
    _assert_frozen(req, "text", "changed")
    _assert_json_roundtrip(req)

    resp = WriteDetailResp()
    assert resp.accepted is True
    _assert_frozen(resp, "accepted", False)
    _assert_json_roundtrip(resp)

    with pytest.raises(ValidationError):
        WriteDetailResp(accepted=cast(Any, False))


def test_write_result_req_and_resp_contract() -> None:
    """验证 WriteResultReq / WriteResultResp 的枚举、部分成功白名单与往返。"""
    result_values: tuple[ResultValue, ...] = ("success", "failure", "unknown")
    for rv in result_values:
        req = WriteResultReq(
            task_id=TASK_UUID,
            estimated_result=rv,
            estimated_reason="observed outcome",
        )
        _assert_json_roundtrip(req)

    resp_ok = WriteResultResp(usage=NONZERO_USAGE)
    assert resp_ok.accepted is True
    assert resp_ok.error is None
    _assert_frozen(resp_ok, "usage", ZERO_USAGE)
    _assert_json_roundtrip(resp_ok)

    for allowed_code in ("NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED", "STATE_UPDATE_FAILED"):
        resp_partial = WriteResultResp(
            usage=NONZERO_USAGE,
            error=FacadeFailure(code=allowed_code, message="step failed"),
        )
        _assert_json_roundtrip(resp_partial)

    with pytest.raises(ValidationError):
        WriteResultResp(
            usage=ZERO_USAGE,
            error=FacadeFailure(code="QUERY_FAILED", message="wrong"),
        )


def test_verify_result_req_and_resp_contract() -> None:
    """验证 VerifyResultReq / VerifyResultResp 的验证人枚举、部分成功白名单与往返。"""
    verifiers: tuple[Verifier, ...] = ("dreaming", "user", "mechanical")
    for verifier in verifiers:
        req = VerifyResultReq(
            task_id=TASK_UUID,
            verified_result="success",
            verified_reason="confirmed by check",
            verifier=verifier,
        )
        _assert_json_roundtrip(req)

    resp_ok = VerifyResultResp(usage=NONZERO_USAGE)
    assert resp_ok.accepted is True
    assert resp_ok.error is None
    _assert_json_roundtrip(resp_ok)

    for allowed_code in ("NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED"):
        resp_partial = VerifyResultResp(
            usage=NONZERO_USAGE,
            error=FacadeFailure(code=allowed_code, message="step failed"),
        )
        _assert_json_roundtrip(resp_partial)

    for disallowed_code in ("STATE_UPDATE_FAILED", "QUERY_FAILED"):
        with pytest.raises(ValidationError):
            VerifyResultResp(
                usage=ZERO_USAGE,
                error=FacadeFailure(code=cast(Any, disallowed_code), message="wrong"),
            )


def test_query_req_and_resp_contract() -> None:
    """验证 QueryReq / QueryResp 的有命中、空命中、失败响应及非法组合拒绝。"""
    req = QueryReq(context="boss weak to fire?")
    _assert_frozen(req, "context", "changed")
    _assert_json_roundtrip(req)

    resp_hit = QueryResp(answer="Use fire spells.", usage=NONZERO_USAGE)
    assert resp_hit.error is None
    _assert_json_roundtrip(resp_hit)

    resp_empty = QueryResp(answer="", usage=NONZERO_USAGE)
    assert resp_empty.error is None
    _assert_json_roundtrip(resp_empty)

    resp_failed = QueryResp(
        answer="",
        usage=NONZERO_USAGE,
        error=FacadeFailure(code="QUERY_FAILED", message="index unreadable"),
    )
    _assert_json_roundtrip(resp_failed)

    with pytest.raises(ValidationError):
        QueryResp(
            answer="stale partial text",
            usage=NONZERO_USAGE,
            error=FacadeFailure(code="QUERY_FAILED", message="failed"),
        )

    for disallowed_code in ("STATE_UPDATE_FAILED", "NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED"):
        with pytest.raises(ValidationError):
            QueryResp(
                answer="",
                usage=ZERO_USAGE,
                error=FacadeFailure(code=cast(Any, disallowed_code), message="wrong"),
            )


@pytest.mark.parametrize(
    "bad_uuid",
    [
        "",
        "not-a-uuid",
        "11111111111141118111111111111111",
        "11111111-1111-4111-8111-11111111111A",
        " 11111111-1111-4111-8111-111111111111",
    ],
)
def test_requests_reject_non_canonical_uuids(bad_uuid: str) -> None:
    """验证 task_id 与 parent_task_id 拒绝非规范小写带连字符 UUID 字符串。"""
    with pytest.raises(ValidationError):
        WriteTaskReq(text="t", scope="s", parent_task_id=bad_uuid)
    with pytest.raises(ValidationError):
        WriteDetailReq(task_id=bad_uuid, text="d")
    with pytest.raises(ValidationError):
        WriteResultReq(task_id=bad_uuid, estimated_result="unknown", estimated_reason="r")
    with pytest.raises(ValidationError):
        VerifyResultReq(
            task_id=bad_uuid,
            verified_result="unknown",
            verified_reason="r",
            verifier="user",
        )


def test_requests_and_responses_reject_missing_required_fields() -> None:
    """验证所有请求、估计/验证组与带模型用量的响应在省略必填字段时抛出 ValidationError。"""
    missing_payloads: list[tuple[type[BaseModel], dict[str, Any]]] = [
        (WriteTaskReq, {"scope": "s"}),
        (WriteTaskReq, {"text": "t"}),
        (WriteDetailReq, {"text": "d"}),
        (WriteDetailReq, {"task_id": TASK_UUID}),
        (WriteResultReq, {"estimated_result": "success", "estimated_reason": "r"}),
        (WriteResultReq, {"task_id": TASK_UUID, "estimated_reason": "r"}),
        (WriteResultReq, {"task_id": TASK_UUID, "estimated_result": "success"}),
        (
            VerifyResultReq,
            {"verified_result": "success", "verified_reason": "r", "verifier": "user"},
        ),
        (
            VerifyResultReq,
            {"task_id": TASK_UUID, "verified_reason": "r", "verifier": "user"},
        ),
        (
            VerifyResultReq,
            {"task_id": TASK_UUID, "verified_result": "success", "verifier": "user"},
        ),
        (
            VerifyResultReq,
            {"task_id": TASK_UUID, "verified_result": "success", "verified_reason": "r"},
        ),
        (QueryReq, {}),
        (WriteTaskResp, {"task_id": TASK_UUID}),
        (WriteTaskResp, {"usage": {"input_tokens": 0, "output_tokens": 0}}),
        (WriteResultResp, {}),
        (VerifyResultResp, {}),
        (QueryResp, {"answer": "ok"}),
        (QueryResp, {"usage": {"input_tokens": 0, "output_tokens": 0}}),
        (FacadeUsage, {"input_tokens": 0}),
        (FacadeUsage, {"output_tokens": 0}),
        (FacadeFailure, {"code": "QUERY_FAILED"}),
        (FacadeFailure, {"message": "err"}),
    ]
    for model_cls, payload in missing_payloads:
        with pytest.raises(ValidationError):
            model_cls.model_validate(payload)


def test_requests_reject_missing_empty_forbidden_and_mixed_fields() -> None:
    """验证必填缺项、空字符串、禁止字段、估计与验证混填以及额外字段均被拒绝。"""
    with pytest.raises(ValidationError):
        WriteTaskReq(text="", scope="s")
    with pytest.raises(ValidationError):
        WriteTaskReq(text="t", scope="")
    with pytest.raises(ValidationError):
        WriteDetailReq(task_id=TASK_UUID, text="")
    with pytest.raises(ValidationError):
        WriteResultReq(task_id=TASK_UUID, estimated_result="success", estimated_reason="")
    with pytest.raises(ValidationError):
        VerifyResultReq(
            task_id=TASK_UUID,
            verified_result="success",
            verified_reason="",
            verifier="user",
        )
    with pytest.raises(ValidationError):
        QueryReq(context="")

    with pytest.raises(ValidationError):
        WriteResultReq(
            task_id=TASK_UUID,
            estimated_result=cast(Any, "invalid"),
            estimated_reason="r",
        )
    with pytest.raises(ValidationError):
        VerifyResultReq(
            task_id=TASK_UUID,
            verified_result="success",
            verified_reason="r",
            verifier=cast(Any, "robot"),
        )

    for forbidden_key, forbidden_val in (
        ("event_id", TASK_UUID),
        ("seq", 0),
        ("kind", "task"),
    ):
        with pytest.raises(ValidationError):
            WriteTaskReq.model_validate({"text": "t", "scope": "s", forbidden_key: forbidden_val})
        with pytest.raises(ValidationError):
            WriteDetailReq.model_validate(
                {"task_id": TASK_UUID, "text": "d", forbidden_key: forbidden_val}
            )
        with pytest.raises(ValidationError):
            WriteResultReq.model_validate(
                {
                    "task_id": TASK_UUID,
                    "estimated_result": "unknown",
                    "estimated_reason": "r",
                    forbidden_key: forbidden_val,
                }
            )
        with pytest.raises(ValidationError):
            VerifyResultReq.model_validate(
                {
                    "task_id": TASK_UUID,
                    "verified_result": "unknown",
                    "verified_reason": "r",
                    "verifier": "mechanical",
                    forbidden_key: forbidden_val,
                }
            )

    with pytest.raises(ValidationError):
        WriteDetailReq.model_validate({"task_id": TASK_UUID, "text": "d", "scope": "s"})
    with pytest.raises(ValidationError):
        WriteResultReq.model_validate(
            {
                "task_id": TASK_UUID,
                "estimated_result": "success",
                "estimated_reason": "r",
                "scope": "s",
            }
        )
    with pytest.raises(ValidationError):
        VerifyResultReq.model_validate(
            {
                "task_id": TASK_UUID,
                "verified_result": "success",
                "verified_reason": "r",
                "verifier": "user",
                "scope": "s",
            }
        )
    with pytest.raises(ValidationError):
        WriteResultReq.model_validate(
            {
                "task_id": TASK_UUID,
                "estimated_result": "success",
                "estimated_reason": "r",
                "verified_result": "success",
            }
        )
    with pytest.raises(ValidationError):
        VerifyResultReq.model_validate(
            {
                "task_id": TASK_UUID,
                "verified_result": "success",
                "verified_reason": "r",
                "verifier": "user",
                "estimated_result": "success",
            }
        )
    with pytest.raises(ValidationError):
        QueryReq.model_validate({"context": "hello", "scope": "s"})


def test_facade_errors_inheritance_and_attributes() -> None:
    """验证 FacadeError 直接继承 Exception 及各具名子类的稳定属性。"""
    assert FacadeError.__bases__ == (Exception,)
    assert issubclass(FacadeInvalidFieldError, FacadeError)
    assert issubclass(FacadeTaskNotFoundError, FacadeError)
    assert issubclass(FacadeWriteError, FacadeError)

    root_err = FacadeError("root failure")
    assert root_err.code == "FACADE_ERROR"
    assert root_err.message == "root failure"

    field_err = FacadeInvalidFieldError("invalid scope", field="scope")
    assert field_err.code == "FACADE_INVALID_FIELD"
    assert field_err.field == "scope"

    missing_parent = FacadeTaskNotFoundError(PARENT_UUID, field="parent_task_id")
    assert missing_parent.code == "FACADE_TASK_NOT_FOUND"
    assert missing_parent.task_id == PARENT_UUID
    assert missing_parent.field == "parent_task_id"

    missing_task = FacadeTaskNotFoundError(TASK_UUID, field="task_id", detail="not a task")
    assert missing_task.task_id == TASK_UUID
    assert missing_task.field == "task_id"

    write_err = FacadeWriteError("disk full")
    assert write_err.code == "FACADE_WRITE_ERROR"
    assert write_err.message == "disk full"


def test_memory_facade_protocol_signatures_and_docstrings() -> None:
    """验证 MemoryFacadeProtocol 的五个方法签名与契约 docstring 三要素。"""
    expected_methods = {
        "write_task": (WriteTaskReq, WriteTaskResp),
        "write_detail": (WriteDetailReq, WriteDetailResp),
        "write_result": (WriteResultReq, WriteResultResp),
        "verify_result": (VerifyResultReq, VerifyResultResp),
        "query": (QueryReq, QueryResp),
    }

    for method_name, (expected_req, expected_resp) in expected_methods.items():
        method = getattr(MemoryFacadeProtocol, method_name)
        assert not inspect.iscoroutinefunction(method)
        hints = get_type_hints(method)
        assert hints["req"] is expected_req
        assert hints["return"] is expected_resp
        doc = inspect.getdoc(method)
        assert doc is not None
        assert "承诺:" in doc
        assert "失败:" in doc
        assert "前置:" in doc

    class _StubFacade:
        def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
            return WriteTaskResp(task_id=TASK_UUID, usage=ZERO_USAGE)

        def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
            return WriteDetailResp()

        def write_result(self, req: WriteResultReq) -> WriteResultResp:
            return WriteResultResp(usage=ZERO_USAGE)

        def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
            return VerifyResultResp(usage=ZERO_USAGE)

        def query(self, req: QueryReq) -> QueryResp:
            return QueryResp(answer="", usage=ZERO_USAGE)

    facade: MemoryFacadeProtocol = _StubFacade()
    assert facade.write_task(WriteTaskReq(text="t", scope="s")).task_id == TASK_UUID
    assert facade.write_detail(WriteDetailReq(task_id=TASK_UUID, text="d")).accepted is True
    assert (
        facade.write_result(
            WriteResultReq(
                task_id=TASK_UUID,
                estimated_result="unknown",
                estimated_reason="r",
            )
        ).accepted
        is True
    )
    assert (
        facade.verify_result(
            VerifyResultReq(
                task_id=TASK_UUID,
                verified_result="success",
                verified_reason="ok",
                verifier="user",
            )
        ).accepted
        is True
    )
    assert facade.query(QueryReq(context="ctx")).answer == ""


@pytest.mark.parametrize(
    ("export_module", "allowed_memlab_modules"),
    [
        (
            "memlab.facade.interface",
            {
                "memlab",
                "memlab.facade",
                "memlab.facade.interface",
                "memlab.facade.interface.protocol",
                "memlab.facade.schemas",
                "memlab.facade.schemas.models",
            },
        ),
        (
            "memlab.facade.schemas",
            {
                "memlab",
                "memlab.facade",
                "memlab.facade.schemas",
                "memlab.facade.schemas.models",
            },
        ),
    ],
)
def test_facade_contract_imports_in_clean_subprocess_load_no_impl_or_sdk(
    export_module: str,
    allowed_memlab_modules: set[str],
) -> None:
    """验证在两个独立子进程中分别导入契约出口时，仅加载白名单内的契约模块且不加载 SDK。"""
    probe_code = (
        "import importlib, sys\n"
        f"importlib.import_module({export_module!r})\n"
        f"allowed = {sorted(allowed_memlab_modules)!r}\n"
        "loaded_memlab = sorted(\n"
        "    m for m in sys.modules if m == 'memlab' or m.startswith('memlab.')\n"
        ")\n"
        "unexpected_memlab = [m for m in loaded_memlab if m not in allowed]\n"
        "assert not unexpected_memlab, (\n"
        "    f'unexpected memlab modules loaded: {unexpected_memlab}'\n"
        ")\n"
        "loaded_sdk = [m for m in sys.modules if m == 'anthropic' or m.startswith('anthropic.')]\n"
        "assert not loaded_sdk, f'anthropic SDK loaded: {loaded_sdk}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Isolation check failed for {export_module}:\n{proc.stderr}"


def test_facade_not_implemented_error_lazy_export() -> None:
    """验证 FacadeNotImplementedError 从 memlab.facade 懒加载导出并携带 operation 与稳定错误码。"""
    from memlab.facade import FacadeError, FacadeNotImplementedError

    err = FacadeNotImplementedError("query")
    assert isinstance(err, FacadeError)
    assert err.code == "FACADE_NOT_IMPLEMENTED"
    assert err.operation == "query"
