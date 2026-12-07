"""transcript 模块存储协议定义。"""

from __future__ import annotations

from collections.abc import Sequence
from typing import Protocol

from memlab.transcript.schema import MetadataPair, TranscriptEvent


class TranscriptStoreProtocol(Protocol):
    """原始事件只追加存储协议。"""

    def append(self, event: TranscriptEvent) -> bool:
        """幂等追加单条原始事件。

        承诺: 相同 event_id 重复写入时不修改原记录并返回 False，新写入返回 True。
        失败: 底层存储不可写时抛出模块具名错误。
        前置: event 为合法 TranscriptEvent。
        """
        ...

    def append_batch(self, events: Sequence[TranscriptEvent]) -> list[str]:
        """事务内批量幂等追加原始事件。

        承诺: 所有传入事件均确保落盘（已存在则复用），按输入顺序返回去重后的 event_id 列表。
        失败: 底层事务失败时回滚并抛出模块具名错误。
        前置: events 非空。
        """
        ...

    def get(self, event_id: str) -> TranscriptEvent | None:
        """按 event_id 精确查询单条事件，不存在返回 None。"""
        ...

    def list_by_scope(
        self,
        scope: str,
        limit: int = 100,
        filters: Sequence[MetadataPair] = (),
    ) -> list[TranscriptEvent]:
        """按作用域与键值对元数据交集（AND）有序列出原始事件。

        承诺: 仅返回同时满足 filters 全部键值对的事件，按 seq 升序最多返回 limit 条。
        前置: scope 非空，limit > 0。
        """
        ...
