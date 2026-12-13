"""injection（顶层注入层）的数据契约定义。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class InjectionView(BaseModel):
    """顶层索引（/memories/index.md）的受限读取视图。

    字段:
        content: 经行数与字节上限截断后的索引文本。
        exists: 索引文件是否存在。
        truncated: 是否因超过行数或字节上限而发生截断。
        line_count: 返回内容的行数。
        byte_count: 返回内容的 UTF-8 字节数。
    """

    model_config = ConfigDict(frozen=True)

    content: str
    exists: bool
    truncated: bool
    line_count: int = Field(ge=0)
    byte_count: int = Field(ge=0)
