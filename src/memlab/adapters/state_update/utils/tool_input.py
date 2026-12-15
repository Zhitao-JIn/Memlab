"""state_update 适配层的记忆工具入参构造与权限限定辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.state_update.schemas import ViewRecord
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope, MemoryViewRecord


def build_state_update_scope() -> MemoryScope:
    """构造更新状态任务的记忆权限：可读 state/new_trace/transcript，仅可写 state。"""
    return MemoryScope(
        read=frozenset({MemoryRegion.STATE, MemoryRegion.NEW_TRACE, MemoryRegion.TRANSCRIPT}),
        write=frozenset({MemoryRegion.STATE}),
    )


def to_memory_view_records(records: tuple[ViewRecord, ...]) -> tuple[MemoryViewRecord, ...]:
    """将适配层 ViewRecord 元组转换为 memory_tool 所需的 MemoryViewRecord 元组。"""
    return tuple(
        MemoryViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
        for item in records
    )


def build_user_message(task_id: UUID, scope: str) -> str:
    """构造仅包含任务 UUID、作用域与新轨迹逻辑路径的用户消息（不内联正文）。"""
    return (
        f"当前任务 UUID: {task_id}\n"
        f"作用域: {scope}\n"
        f"本次新轨迹路径: /memories/new-trace/{task_id}/0.txt"
    )
