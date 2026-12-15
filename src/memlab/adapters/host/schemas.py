"""host 入口适配层信封与值模型定义。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field

from memlab.schemas import Usage


def _validate_canonical_uuid(value: str) -> str:
    """校验字符串为小写带连字符的规范 UUID。"""
    try:
        parsed = UUID(value)
    except ValueError as exc:
        raise ValueError("must be a canonical lowercase UUID string") from exc
    if str(parsed) != value:
        raise ValueError("must be a canonical lowercase UUID string")
    return value


CanonicalUuidStr = Annotated[str, AfterValidator(_validate_canonical_uuid)]


class MetadataPair(BaseModel):
    """入口适配层持有的单条字符串键值对元数据。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=1)
    value: str


class WriteTaskReq(BaseModel):
    """传入编排层的写任务请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    parent_task_id: CanonicalUuidStr | None = None
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class WriteDetailReq(BaseModel):
    """传入编排层的写细节请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    text: str = Field(min_length=1)
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class WriteTaskResp(BaseModel):
    """编排层返回的写任务响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    usage: Usage
    state_error: str | None = None


class WriteDetailResp(BaseModel):
    """编排层返回的写细节响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True


ResultValue = Literal["success", "failure", "unknown"]
Verifier = Literal["dreaming", "user", "mechanical"]
WriteResultFailureCode = Literal[
    "NOTE_WRITE_FAILED",
    "INDEX_UPDATE_FAILED",
    "STATE_UPDATE_FAILED",
]
VerifyResultFailureCode = Literal["NOTE_WRITE_FAILED", "INDEX_UPDATE_FAILED"]


class WriteResultFailure(BaseModel):
    """写结果后续步骤失败时返回的内部具名失败模型。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: WriteResultFailureCode
    message: str = Field(min_length=1)


class VerifyResultFailure(BaseModel):
    """补验证后续步骤失败时返回的内部具名失败模型。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    code: VerifyResultFailureCode
    message: str = Field(min_length=1)


class WriteResultReq(BaseModel):
    """传入编排层的写结果（宿主估计）请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    estimated_result: ResultValue
    estimated_reason: str = Field(min_length=1)
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class WriteResultResp(BaseModel):
    """编排层返回的写结果响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True
    usage: Usage
    error: WriteResultFailure | None = None


class VerifyResultReq(BaseModel):
    """传入编排层的补验证结果请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    verified_result: ResultValue
    verified_reason: str = Field(min_length=1)
    verifier: Verifier
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class VerifyResultResp(BaseModel):
    """编排层返回的补验证响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    accepted: Literal[True] = True
    usage: Usage
    error: VerifyResultFailure | None = None
