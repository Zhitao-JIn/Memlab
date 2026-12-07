"""relation 模块溯源存储协议定义。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol


class RelationStoreProtocol(Protocol):
    """笔记/wiki 与原始事件 ID 的多对多关系存储协议。"""

    def link(self, note_path: str, event_ids: Sequence[str]) -> None:
        """幂等绑定逻辑路径与一组 event_id。

        承诺: 重复绑定不会产生重复记录。
        前置: note_path 非空，event_ids 非空。
        """
        ...

    def rename_path(self, old_path: str, new_path: str) -> None:
        """将旧路径（含目录前缀）下的溯源关系原子迁移到新路径。"""
        ...

    def unlink_path(self, note_path: str) -> None:
        """清理被删除文件或目录下的全部溯源关系记录。"""
        ...

    def get_transcript_ids(self, note_path: str) -> list[str]:
        """按稳定顺序返回某笔记/wiki 关联的所有 event_id。"""
        ...

    def get_paths(self, event_id: str) -> list[str]:
        """按稳定顺序返回某 event_id 关联的所有笔记/wiki 路径。"""
        ...
