"""facade 对外强类型请求、响应与值模型定义。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Self
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

ResultValue = Literal["success", "failure", "unknown"]
Verifier = Literal["dreaming", "user", "mechanical"]
FacadeFailureCode = Literal[
    "STATE_UPDATE_FAILED",
    "NOTE_WRITE_FAILED",
    "INDEX_UPDATE_FAILED",
    "QUERY_FAILED",
]

_WRITE_TASK_ALLOWED_ERRORS: frozenset[str] = frozenset({"STATE_UPDATE_FAILED"})
_WRITE_RESULT_ALLOWED_ERRORS: frozenset[str] = frozenset(
    {"NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED", "STATE_UPDATE_FAILED"}
)
_VERIFY_RESULT_ALLOWED_ERRORS: frozenset[str] = frozenset(
    {"NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED"}
)
_QUERY_ALLOWED_ERRORS: frozenset[str] = frozenset({"QUERY_FAILED"})


def _validate_canonical_uuid(value: str) -> str:
    """校验字符串为小写带连字符的规范 UUID。"""
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError("must be a canonical lowercase UUID string") from exc
    if str(parsed) != value:
        raise ValueError("must be a canonical lowercase UUID string")
    return value


def _validate_allowed_failure_code(
    error: FacadeFailure | None,
    allowed_codes: frozenset[str],
    model_name: str,
) -> None:
    """校验响应内嵌的错误码属于当前接口允许的错误码集合。"""
    if error is not None and error.code not in allowed_codes:
        raise ValueError(f"{model_name} does not allow error code {error.code!r}")


CanonicalUuidStr = Annotated[str, AfterValidator(_validate_canonical_uuid)]


class MetadataPair(BaseModel):
    """请求附带的单条字符串键值对元数据。

    字段:
        key: 元数据键名（非空字符串）。
        value: 元数据值（字符串，可为空字符串）。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=1)
    value: str


class FacadeUsage(BaseModel):
    """单次 facade 调用累计的模型 token 用量。

    字段:
        input_tokens: 累计输入 token 数（非负整数，含内部重试与失败步骤）。
        output_tokens: 累计输出 token 数（非负整数，含内部重试与失败步骤）。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)


class FacadeFailure(BaseModel):
    """响应中携带的部分成功或查询失败信息。

    字段:
        code: 机器可归类处理的稳定错误码。
        message: 可读错误说明（非空字符串）。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: FacadeFailureCode
    message: str = Field(min_length=1)


class _WriteRequestBase(BaseModel):
    """四种写入请求共用的可选透传字段基类。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class WriteTaskReq(_WriteRequestBase):
    """写任务请求模型。

    字段:
        text: 任务描述正文（非空字符串）。
        scope: 任务所属作用域（非空字符串）。
        parent_task_id: 可选父任务规范 UUID 字符串。
        occurred_at: 可选事件发生时间；省略时由存储填入 UTC 当前时间。
        metadata: 保留顺序的键值对元数据。
        payload_json: 可选不透明 JSON 字符串载荷。
    """

    text: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    parent_task_id: CanonicalUuidStr | None = None


class WriteTaskResp(BaseModel):
    """写任务响应模型。

    字段:
        task_id: 已落盘任务记录的规范 UUID 字符串。
        usage: 本次调用累计的模型 token 用量。
        error: 更新状态失败时的错误信息，仅允许 STATE_UPDATE_FAILED。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    usage: FacadeUsage
    error: FacadeFailure | None = None

    @model_validator(mode="after")
    def _validate_error_code(self) -> Self:
        """校验写任务响应仅允许 STATE_UPDATE_FAILED 错误码。"""
        _validate_allowed_failure_code(self.error, _WRITE_TASK_ALLOWED_ERRORS, "WriteTaskResp")
        return self


class WriteDetailReq(_WriteRequestBase):
    """写细节请求模型。

    字段:
        task_id: 所属任务规范 UUID 字符串。
        text: 任务步骤内容（非空字符串）。
        occurred_at: 可选事件发生时间；省略时由存储填入 UTC 当前时间。
        metadata: 保留顺序的键值对元数据。
        payload_json: 可选不透明 JSON 字符串载荷。
    """

    task_id: CanonicalUuidStr
    text: str = Field(min_length=1)


class WriteDetailResp(BaseModel):
    """写细节响应模型。

    字段:
        accepted: 原始细节记录已落盘受理确认，固定为 True。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True


class WriteResultReq(_WriteRequestBase):
    """写结果（宿主估计）请求模型。

    字段:
        task_id: 所属任务规范 UUID 字符串。
        estimated_result: 宿主估计结果（success / failure / unknown）。
        estimated_reason: 估计理由（非空字符串）。
        occurred_at: 可选事件发生时间；省略时由存储填入 UTC 当前时间。
        metadata: 保留顺序的键值对元数据。
        payload_json: 可选不透明 JSON 字符串载荷。
    """

    task_id: CanonicalUuidStr
    estimated_result: ResultValue
    estimated_reason: str = Field(min_length=1)


class WriteResultResp(BaseModel):
    """写结果（宿主估计）响应模型。

    字段:
        accepted: 原始结果记录已落盘确认，固定为 True。
        usage: 本次调用累计的模型 token 用量。
        error: 记笔记、更新索引或更新状态失败时的首个错误信息。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True
    usage: FacadeUsage
    error: FacadeFailure | None = None

    @model_validator(mode="after")
    def _validate_error_code(self) -> Self:
        """校验写结果响应仅允许笔记、索引或状态更新失败错误码。"""
        _validate_allowed_failure_code(
            self.error,
            _WRITE_RESULT_ALLOWED_ERRORS,
            "WriteResultResp",
        )
        return self


class VerifyResultReq(_WriteRequestBase):
    """补验证结果请求模型。

    字段:
        task_id: 所属任务规范 UUID 字符串。
        verified_result: 验证结果（success / failure / unknown）。
        verified_reason: 验证理由（非空字符串）。
        verifier: 验证人身份（dreaming / user / mechanical）。
        occurred_at: 可选事件发生时间；省略时由存储填入 UTC 当前时间。
        metadata: 保留顺序的键值对元数据。
        payload_json: 可选不透明 JSON 字符串载荷。
    """

    task_id: CanonicalUuidStr
    verified_result: ResultValue
    verified_reason: str = Field(min_length=1)
    verifier: Verifier


class VerifyResultResp(BaseModel):
    """补验证结果响应模型。

    字段:
        accepted: 原始验证记录已落盘确认，固定为 True。
        usage: 本次调用累计的模型 token 用量。
        error: 记笔记或更新索引失败时的首个错误信息。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True
    usage: FacadeUsage
    error: FacadeFailure | None = None

    @model_validator(mode="after")
    def _validate_error_code(self) -> Self:
        """校验补验证响应仅允许笔记或索引更新失败错误码。"""
        _validate_allowed_failure_code(
            self.error,
            _VERIFY_RESULT_ALLOWED_ERRORS,
            "VerifyResultResp",
        )
        return self


class QueryReq(BaseModel):
    """只读查询请求模型。

    字段:
        context: 当前情境描述（非空字符串）。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    context: str = Field(min_length=1)


class QueryResp(BaseModel):
    """只读查询响应模型。

    字段:
        answer: 召回的相关信息文本；无相关信息或查询失败时为空字符串。
        usage: 本次调用累计的模型 token 用量。
        error: 召回读取或执行失败时的错误信息，仅允许 QUERY_FAILED。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    answer: str
    usage: FacadeUsage
    error: FacadeFailure | None = None

    @model_validator(mode="after")
    def _validate_error_and_answer(self) -> Self:
        """校验查询失败时错误码为 QUERY_FAILED 且召回正文为空。"""
        _validate_allowed_failure_code(self.error, _QUERY_ALLOWED_ERRORS, "QueryResp")
        if self.error is not None and self.answer != "":
            raise ValueError("QueryResp must have empty answer when error is set")
        return self
