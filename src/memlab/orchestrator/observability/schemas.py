"""orchestrator 可观测性记录与预算配置数据模型。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from memlab.schemas import Usage

ObservationPhase = Literal["request", "response", "error"]


class TokenBudget(BaseModel):
    """单次门面调用的输入/输出 token 软阈值配置。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_token_budget: int = Field(ge=0)
    output_token_budget: int = Field(ge=0)


class ObservationSummary(BaseModel):
    """信封脱敏摘要的强类型白名单模型（不含正文、提示词、路径或元数据值）。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    operation: str = Field(min_length=1)
    ok: bool | None = None
    task_id: str | None = None
    event_id: str | None = None
    has_parent_task: bool | None = None
    scope_len: int | None = Field(default=None, ge=0)
    text_len: int | None = Field(default=None, ge=0)
    metadata_count: int | None = Field(default=None, ge=0)
    payload_len: int | None = Field(default=None, ge=0)
    record_count: int | None = Field(default=None, ge=0)
    new_trace_count: int | None = Field(default=None, ge=0)
    transcript_count: int | None = Field(default=None, ge=0)
    state_failed: bool | None = None
    accepted: bool | None = None
    result_seq: int | None = Field(default=None, ge=0)
    result_source: str | None = None
    has_error: bool | None = None
    envelope_type: str | None = None


class ObservationRecord(BaseModel):
    """写入 observability.jsonl 的单条脱敏信封观测记录。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    timestamp: datetime
    call_id: str = Field(min_length=1)
    step_id: str = Field(min_length=1)
    phase: ObservationPhase
    envelope_name: str = Field(min_length=1)
    summary: ObservationSummary
    usage: Usage | None = None
    call_usage: Usage | None = None
    error_type: str | None = None
    error_code: str | None = None
    over_budget: bool = False
