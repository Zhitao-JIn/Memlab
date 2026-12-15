"""state_update 出站适配层信封与值模型定义。"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from memlab.schemas import Usage


class ViewRecord(BaseModel):
    """传入状态更新只读记忆视图的单条轨迹记录信封。"""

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


class UpdateStateReq(BaseModel):
    """触发一次状态文件更新的请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: UUID
    scope: str = Field(min_length=1)
    system_prompt: str = Field(min_length=1)
    new_trace: tuple[ViewRecord, ...] = ()
    transcript: tuple[ViewRecord, ...] = ()
    require_write: bool = False
    result_seq: int | None = Field(default=None, ge=0, le=2**63 - 1)

    @field_validator("result_seq", mode="before")
    @classmethod
    def _reject_bool_result_seq(cls, value: object) -> object:
        """拒绝将布尔值隐式转换为结果序号。"""
        if isinstance(value, bool):
            raise ValueError("result_seq must be a non-negative integer, not bool")
        return value


class UpdateStateResp(BaseModel):
    """状态更新成功返回的响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    usage: Usage
