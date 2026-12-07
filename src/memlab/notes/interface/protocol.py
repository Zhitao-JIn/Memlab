"""notes 模块分区规则协议定义。"""

from __future__ import annotations

from typing import Protocol


class NotesRuleProtocol(Protocol):
    """笔记层（/memories/notes/）路径归属与写入校验协议。"""

    def owns_path(self, path: str) -> bool:
        """判断给定逻辑路径是否归属 notes 分区。"""
        ...

    def validate_write(self, path: str, content: str) -> None:
        """校验目标路径与写入正文是否满足笔记层约束。

        承诺: 校验通过返回 None。
        失败: 非 .md 后缀、路径越界或非法内容时抛出模块具名错误。
        前置: owns_path(path) 为 True。
        """
        ...
