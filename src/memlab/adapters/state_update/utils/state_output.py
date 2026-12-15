"""state_update 适配层的状态文件输出校验辅助。"""

from __future__ import annotations

from uuid import UUID

from anthropic.types.beta import BetaMemoryTool20250818ViewCommand

from memlab.memory_tool import MemoryToolError, ScopedMemoryTool

_STATE_VIRTUAL_PATH = "/memories/state.md"


def verify_state_file_output(memory_tool: ScopedMemoryTool, expected_task_id: UUID) -> str | None:
    """通过记忆工具读取 /memories/state.md，校验首行与正文；失败返回错误说明，成功返回 None。"""
    try:
        view_output = memory_tool.view(
            BetaMemoryTool20250818ViewCommand(command="view", path=_STATE_VIRTUAL_PATH)
        )
    except MemoryToolError:
        return "State file /memories/state.md is missing or unreadable"

    lines = view_output.split("\n")
    if len(lines) < 2:
        return "State file /memories/state.md is empty"

    content_lines: list[str] = []
    for numbered_line in lines[1:]:
        if "\t" not in numbered_line:
            return "Unexpected memory tool view format for /memories/state.md"
        content_lines.append(numbered_line.split("\t", 1)[1].rstrip("\r"))

    expected_header = f"# 当前任务 {expected_task_id}"
    if content_lines[0] != expected_header:
        return f"State file first line must be '{expected_header}'"

    if not any(line.strip() for line in content_lines[1:]):
        return "State file must contain non-empty body after the header line"

    return None
