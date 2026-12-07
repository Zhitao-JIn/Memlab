"""trace（JSONL 结构化可观测账本）的数据契约定义。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum

from pydantic import BaseModel, ConfigDict, Field


class TraceKind(StrEnum):
    """已确认的 3 个账本落点类型。"""

    EVENT_INGEST = "event_ingest"
    LLM_RUN = "llm_run"
    FS_CHANGE = "fs_change"


class TraceEntry(BaseModel):
    """单条追加写 JSONL 账本记录（支持无损反序列化还原）。

    字段:
        timestamp: 记账时间（UTC ISO-8601）。
        step_id: 本次操作唯一标识。
        kind: 落点类型（事件写入 / 模型调用 / 文件变更）。
        summary: 可读输入输出摘要。
        model: 模型调用落点时的模型名（非模型落点为空字符串）。
        input_tokens: 输入 token 统计。
        output_tokens: 输出 token 统计。
        elapsed_ms: 操作耗时（毫秒）。
        paths: 涉及的记忆文件逻辑路径列表。
        event_ids: 涉及的原始事件 ID 列表。
    """

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    step_id: str = Field(min_length=1)
    kind: TraceKind
    summary: str
    model: str = ""
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    elapsed_ms: int = Field(default=0, ge=0)
    paths: tuple[str, ...] = ()
    event_ids: tuple[str, ...] = ()
