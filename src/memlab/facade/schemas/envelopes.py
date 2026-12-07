"""facade 对外强类型接口模型（宿主 <-> MemoryFacade，Req 与 Resp 成对同文件）。"""

from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class HostMetadataPair(BaseModel):
    """宿主层键值对元数据（用于事件标签与查询筛选）。

    字段:
        key: 元数据键名（非空字符串）。
        value: 元数据值（字符串）。
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1)
    value: str


class HostEventInput(BaseModel):
    """宿主提交的单条原始事件载荷（facade 自有形状，由 TranscriptTool 转换）。

    字段:
        event_id: 稳定唯一事件 ID。
        scope: 作用域路径。
        seq: 作用域内单调序号。
        kind: 事件种类。
        text: 可读事件文本。
        metadata: 键值对元数据标签，支持查询时按交集（AND）筛选。
        payload_json: 可选序列化不透明载荷。
        occurred_at: 发生时间（UTC）。
    """

    model_config = ConfigDict(frozen=True)

    event_id: str = Field(min_length=1)
    scope: str = Field(min_length=1)
    seq: int = Field(ge=0)
    kind: str = Field(min_length=1)
    text: str
    metadata: tuple[HostMetadataPair, ...] = ()
    payload_json: str = ""
    occurred_at: datetime


class IngestEventReq(BaseModel):
    """存单条原始事件的请求契约。"""

    model_config = ConfigDict(frozen=True)

    event: HostEventInput


class IngestEventResp(BaseModel):
    """存单条原始事件的响应契约。"""

    model_config = ConfigDict(frozen=True)

    event_id: str = Field(min_length=1)
    inserted: bool


class IngestNoteReq(BaseModel):
    """存笔记的请求契约（仅支持内联事件列表，且必须非空）。

    字段:
        scope: 本次笔记所属作用域。
        note_content: 宿主提交的笔记素材正文。
        transcripts: 支撑本次笔记的对应内联原始事件列表（至少 1 条）。
    """

    model_config = ConfigDict(frozen=True)

    scope: str = Field(min_length=1)
    note_content: str = Field(min_length=1)
    transcripts: tuple[HostEventInput, ...] = ()


class IngestNoteResp(BaseModel):
    """存笔记的响应契约。

    字段:
        summary: 模型整理完成后的简要说明。
        touched_paths: 本次实际创建、修改、重命名或删除的逻辑路径列表。
        linked_event_ids: 已落盘并建立溯源关系的 event_id 列表。
    """

    model_config = ConfigDict(frozen=True)

    summary: str
    touched_paths: tuple[str, ...] = ()
    linked_event_ids: tuple[str, ...] = ()


class GetEventsReq(BaseModel):
    """按作用域与键值对元数据交集（AND）查询原始事件的请求契约。

    字段:
        scope: 目标作用域路径。
        limit: 最多返回条数。
        filters: 键值对筛选条件，全部满足（AND）才命中；为空则不筛。
    """

    model_config = ConfigDict(frozen=True)

    scope: str = Field(min_length=1)
    limit: int = Field(default=100, gt=0)
    filters: tuple[HostMetadataPair, ...] = ()


class GetEventsResp(BaseModel):
    """按作用域查询原始事件的响应契约。"""

    model_config = ConfigDict(frozen=True)

    events: tuple[HostEventInput, ...] = ()


class GetInjectionReq(BaseModel):
    """直读顶层注入索引（index.md）的请求契约。"""

    model_config = ConfigDict(frozen=True)

    max_lines: int = Field(default=200, gt=0)
    max_bytes: int = Field(default=25_600, gt=0)


class GetInjectionResp(BaseModel):
    """直读顶层注入索引的响应契约。"""

    model_config = ConfigDict(frozen=True)

    content: str
    exists: bool
    truncated: bool
    line_count: int = Field(ge=0)
    byte_count: int = Field(ge=0)


class RetrieveReq(BaseModel):
    """按任务检索记忆的请求契约（只读 runner）。"""

    model_config = ConfigDict(frozen=True)

    task: str = Field(min_length=1)
    instruction: str = ""


class RetrieveResp(BaseModel):
    """按任务检索记忆的响应契约。"""

    model_config = ConfigDict(frozen=True)

    answer: str
    input_tokens: int = Field(default=0, ge=0)
    output_tokens: int = Field(default=0, ge=0)
