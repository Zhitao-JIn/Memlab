"""notes 模块的数据契约定义。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class NoteMeta(BaseModel):
    """单篇笔记的只读元信息。

    字段:
        path: 位于 /memories/notes/ 下的规范逻辑路径。
        size_bytes: 文件字节大小。
    """

    model_config = ConfigDict(frozen=True)

    path: str = Field(min_length=1)
    size_bytes: int = Field(ge=0)
