"""transcript 模块的数据契约定义。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MetadataPair(BaseModel):
    """事件附带或查询筛选用的单条字符串键值对元数据。

    字段:
        key: 元数据键名（非空字符串）。
        value: 元数据值（字符串）。
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1)
    value: str


class TranscriptEvent(BaseModel):
    """单条不可变原始事件（Ground Truth）。

    字段:
        event_id: 全局唯一稳定事件 ID，用于幂等去重。
        scope: 作用域路径（如 session/episode 标识），不含领域词汇。
        seq: 同一作用域内的单调序号。
        kind: 事件种类标签（任意非空字符串）。
        text: 供模型阅读的事件可读文本。
        metadata: 供键值对精确交集筛选（AND）的结构化元数据标签。
        payload_json: 宿主可选的序列化不透明载荷。
        occurred_at: 事件发生时间（UTC ISO-8601）。
    """

    model_config = ConfigDict(frozen=True)

    event_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    seq: int = Field(ge=0)
    kind: str = Field(min_length=1)
    text: str
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""
    occurred_at: datetime
