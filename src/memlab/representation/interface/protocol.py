"""representation（wiki 表示层）规则协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.representation.schemas import WikiLink


class WikiRuleProtocol(Protocol):
    """表示层（/memories/wiki/）路径归属、写入校验与链接解析协议。"""

    def owns_path(self, path: str) -> bool:
        """判断给定逻辑路径是否归属 wiki 表示层分区。"""
        ...

    def validate_write(self, path: str, content: str) -> None:
        """校验 wiki 页路径与正文格式。

        承诺: 校验通过返回 None。
        失败: 非 .md 后缀或格式违规时抛出模块具名错误。
        前置: owns_path(path) 为 True。
        """
        ...

    def extract_links(self, source_path: str, content: str) -> list[WikiLink]:
        """从 wiki 页正文中提取结构化出站链接列表。"""
        ...
