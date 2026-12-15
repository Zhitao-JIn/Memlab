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
