"""index_update 出站适配层信封模型定义。"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from memlab.schemas import Usage


class UpdateIndexReq(BaseModel):
    """触发一次记忆索引更新的请求信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    task_id: UUID
    result_seq: int = Field(ge=0, le=2**63 - 1)
    system_prompt: str = Field(min_length=1)

    @field_validator("result_seq", mode="before")
    @classmethod
    def _reject_bool_result_seq(cls, value: object) -> object:
        """拒绝将布尔值隐式转换为结果序号。"""
        if isinstance(value, bool):
            raise ValueError("result_seq must be a non-negative integer, not bool")
        return value


class UpdateIndexResp(BaseModel):
    """记忆索引更新成功返回的响应信封。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    usage: Usage
