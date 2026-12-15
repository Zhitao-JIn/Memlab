"""transcript 出站适配层信封与值模型定义。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, field_validator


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
    """transcript 适配层持有的键值对元数据。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    key: str = Field(min_length=1)
    value: str


class ViewRecord(BaseModel):
    """用于只读记忆视图的单条轨迹记录信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: UUID
    seq: int = Field(ge=0, le=2**63 - 1)
    text: str

    @field_validator("seq", mode="before")
    @classmethod
    def _reject_bool_seq(cls, value: object) -> object:
        """拒绝将布尔值隐式转换为整数序号。"""
        if isinstance(value, bool):
            raise ValueError("seq must be a non-negative integer, not bool")
        return value


class AppendTaskReq(BaseModel):
    """追加任务记录请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    text: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    parent_task_id: CanonicalUuidStr | None = None
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class AppendDetailReq(BaseModel):
    """追加细节记录请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    text: str = Field(min_length=1)
    occurred_at: datetime | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""


class SnapshotReq(BaseModel):
    """读取全库只读快照的无字段请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")


class AppendTaskResp(BaseModel):
    """追加任务记录响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: CanonicalUuidStr
    record: ViewRecord


class AppendDetailResp(BaseModel):
    """追加细节记录响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    event_id: CanonicalUuidStr


class SnapshotResp(BaseModel):
    """全库只读快照响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    records: tuple[ViewRecord, ...]
