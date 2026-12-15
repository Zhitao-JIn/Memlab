"""note_write 适配层的笔记文件输出校验辅助。"""

from __future__ import annotations

from uuid import UUID

from memlab.adapters.note_write.schemas import ResultSource
from memlab.adapters.note_write.utils.tool_input import note_virtual_path
from memlab.adapters.utils import read_memory_file_lines
from memlab.memory_tool import MemoryToolError, ScopedMemoryTool


def verify_note_file_output(
    memory_tool: ScopedMemoryTool,
    expected_task_id: UUID,
    expected_seq: int,
    expected_source: ResultSource,
) -> str | None:
    """校验本次已写入目标笔记且格式符合契约；失败返回错误说明，成功返回 None。"""
    target_path = note_virtual_path(expected_task_id)
    if not memory_tool.has_written:
        return f"Note file {target_path} was not written during this update"

    try:
        content_lines = read_memory_file_lines(memory_tool, target_path)
    except MemoryToolError as exc:
        return f"Note file {target_path} could not be read: {exc.code}"

    if content_lines is None:
        return f"Note file {target_path} is missing or unreadable"

    if len(content_lines) < 5:
        return f"Note file {target_path} must include header, metadata, blank line and body"

    expected_header = f"# 任务 {expected_task_id}"
    if content_lines[0] != expected_header:
        return f"Note file first line must be '{expected_header}'"

    expected_seq_line = f"结果序号：{expected_seq}"
    if content_lines[1] != expected_seq_line:
        return f"Note file second line must be '{expected_seq_line}'"

    expected_source_label = "估计" if expected_source == "estimated" else "验证"
    expected_source_line = f"结果来源：{expected_source_label}"
    if content_lines[2] != expected_source_line:
        return f"Note file third line must be '{expected_source_line}'"

    if content_lines[3] != "":
        return "Note file fourth line must be empty"

    if not any(line.strip() for line in content_lines[4:]):
        return "Note file must contain non-empty body after metadata lines"

    return None
