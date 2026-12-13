"""trace（JSONL 结构化可观测账本）的数据契约定义（按 3 类落点拆分子模型）。"""

from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter


class TraceKind(StrEnum):
    """已确认的 3 个账本落点类型。"""

    EVENT_INGEST = "event_ingest"
    LLM_RUN = "llm_run"
    FS_CHANGE = "fs_change"


class TraceMetadataPair(BaseModel):
    """账本记录附带或查询切片用的单条字符串键值对元数据。

    字段:
        key: 元数据键名（非空字符串）。
        value: 元数据值（字符串）。
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1)
    value: str


class BaseTraceEntry(BaseModel):
    """3 类账本落点的公共基类。

    字段:
        timestamp: 记账时间（UTC ISO-8601）。
        step_id: 本次操作唯一标识。
        summary: 可读输入输出摘要。
        metadata: 键值对元数据，用于盘上账本按交集（AND）切片查询。
    """

    model_config = ConfigDict(frozen=True)

    timestamp: datetime
    step_id: str = Field(min_length=1)
    summary: str
    metadata: tuple[TraceMetadataPair, ...] = ()


class EventIngestTrace(BaseTraceEntry):
    """落点 1：原始事件写入账本记录。

    字段:
        kind: 固定为 TraceKind.EVENT_INGEST。
        event_ids: 本次写入或复用的原始事件 ID 列表。
    """

    kind: Literal[TraceKind.EVENT_INGEST] = TraceKind.EVENT_INGEST
    event_ids: tuple[str, ...] = ()


class LlmRunTrace(BaseTraceEntry):
    """落点 2：模型工具循环调用账本记录（含 Prompt 版本与 token 成本）。

    字段:
        kind: 固定为 TraceKind.LLM_RUN。
        model: 实际调用的模型名称。
        prompt_name: 本次使用的 Prompt 模板名称。
        prompt_version: 本次使用的 Prompt 模板版本号。
        input_tokens: 累计输入 token 数。
        output_tokens: 累计输出 token 数。
        elapsed_ms: 总耗时（毫秒）。
    """

    kind: Literal[TraceKind.LLM_RUN] = TraceKind.LLM_RUN
    model: str = Field(min_length=1)
    prompt_name: str = Field(min_length=1)
    prompt_version: str = Field(min_length=1)
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
    elapsed_ms: int = Field(default=0, ge=0)


class FsChangeTrace(BaseTraceEntry):
    """落点 3：记忆目录文件变更账本记录。

    字段:
        kind: 固定为 TraceKind.FS_CHANGE。
        paths: 本次涉及的记忆文件逻辑路径列表。
    """

    kind: Literal[TraceKind.FS_CHANGE] = TraceKind.FS_CHANGE
    paths: tuple[str, ...] = ()


TraceEntry = Annotated[
    EventIngestTrace | LlmRunTrace | FsChangeTrace,
    Field(discriminator="kind"),
]

TRACE_ENTRY_ADAPTER: TypeAdapter[TraceEntry] = TypeAdapter(TraceEntry)
