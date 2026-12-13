"""injection（顶层注入层）直读协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.injection.schemas import InjectionView


class InjectionStoreProtocol(Protocol):
    """顶层注入索引直读协议（纯机械读取，不经过 LLM）。"""

    def read_top_index(
        self,
        max_lines: int = 200,
        max_bytes: int = 25_600,
    ) -> InjectionView:
        """读取顶层 index.md 并按行数与字节上限截断。

        承诺: 返回的 byte_count <= max_bytes 且 line_count <= max_lines；文件不存在时返回空视图。
        失败: 磁盘读取异常时抛出模块具名错误。
        前置: max_lines > 0 且 max_bytes > 0。
        """
        ...
