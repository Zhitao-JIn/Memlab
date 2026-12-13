"""trace 模块结构化账本协议定义。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from memlab.trace.schemas import TraceEntry, TraceKind, TraceMetadataPair


class TraceLedgerProtocol(Protocol):
    """只追加的结构化账本落盘与切片查询协议（盘上账本即唯一真相）。"""

    def append(self, entry: TraceEntry) -> None:
        """追加写入单条账本记录到磁盘。

        承诺: 立即落盘且可按 kind 反函数无损还原为对应具体子模型。
        失败: 磁盘不可写时抛出模块具名错误。
        前置: entry 为 BaseTraceEntry 的具体子模型实例。
        """
        ...

    def query(
        self,
        *,
        kind: TraceKind | None = None,
        filters: Sequence[TraceMetadataPair] = (),
    ) -> list[TraceEntry]:
        """直接读盘并按落点类型与元数据键值对交集（AND）切片返回记录。

        承诺: 不建内存镜像；按写入顺序返回同时满足 kind（若指定）与全部 filters 的记录。
        失败: 磁盘读取或反序列化失败时抛出模块具名错误。
        前置: kind 为 None 或 TraceKind 成员，filters 为 TraceMetadataPair 序列。
        """
        ...
