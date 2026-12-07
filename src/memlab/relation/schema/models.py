"""relation（笔记/wiki 与 transcript 溯源关系）的数据契约定义。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RelationRecord(BaseModel):
    """单条笔记/wiki 路径与原始事件 ID 的溯源绑定记录。

    字段:
        note_path: 位于 /memories 下的逻辑文件路径。
        event_id: 支撑该文件的原始事件 ID。
    """

    model_config = ConfigDict(frozen=True)

    note_path: str = Field(min_length=1)
    event_id: str = Field(min_length=1)
