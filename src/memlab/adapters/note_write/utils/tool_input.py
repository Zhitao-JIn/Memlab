"""note_write 适配层的记忆工具入参构造与权限限定辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.note_write.schemas import ResultSource, ViewRecord
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope, MemoryViewRecord


def note_virtual_path(task_id: UUID) -> str:
    """返回指定任务笔记的固定虚拟路径。"""
    return f"/memories/notes/{task_id}.md"


def build_note_write_scope() -> MemoryScope:
    """构造记笔记任务的记忆权限：可读 state/new_trace/notes，仅可写 notes。"""
    return MemoryScope(
        read=frozenset({MemoryRegion.STATE, MemoryRegion.NEW_TRACE, MemoryRegion.NOTES}),
        write=frozenset({MemoryRegion.NOTES}),
    )


def to_memory_view_records(records: tuple[ViewRecord, ...]) -> tuple[MemoryViewRecord, ...]:
    """将适配层 ViewRecord 元组转换为 memory_tool 所需的 MemoryViewRecord 元组。"""
    return tuple(
        MemoryViewRecord(task_id=item.task_id, seq=item.seq, text=item.text)
        for item in records
    )


def build_note_user_message(
    task_id: UUID,
    result_seq: int,
    result_source: ResultSource,
) -> str:
    """构造仅包含任务 UUID、结果序号、结果来源与虚拟路径的用户消息。"""
    source_label = "估计" if result_source == "estimated" else "验证"
    return (
        f"当前任务 UUID: {task_id}\n"
        f"结果序号: {result_seq}\n"
        f"结果来源: {source_label}\n"
        f"状态文件路径: /memories/state.md\n"
        f"新轨迹目录: /memories/new-trace/{task_id}/\n"
        f"目标笔记路径: {note_virtual_path(task_id)}"
    )
