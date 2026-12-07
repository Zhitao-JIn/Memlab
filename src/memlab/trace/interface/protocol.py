"""trace 模块结构化账本协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.trace.schema import TraceEntry


class TraceLedgerProtocol(Protocol):
    """只追加的结构化账本落盘协议（盘上账本即唯一真相）。"""

    def append(self, entry: TraceEntry) -> None:
        """追加写入单条账本记录到磁盘。

        承诺: 立即落盘且可按反函数无损还原为 TraceEntry。
        失败: 磁盘不可写时抛出模块具名错误。
        """
        ...
