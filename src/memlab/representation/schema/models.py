"""representation（wiki 表示层）的数据契约定义。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class WikiLink(BaseModel):
    """wiki 页面中的单条出站链接。

    字段:
        source_path: 发起链接的 wiki 页逻辑路径。
        target_path: 链接指向的目标逻辑路径。
        label: 链接显示文本。
    """

    model_config = ConfigDict(frozen=True)

    source_path: str = Field(min_length=1)
    target_path: str = Field(min_length=1)
    label: str = ""
