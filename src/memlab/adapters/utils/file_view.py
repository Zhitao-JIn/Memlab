"""适配层公共记忆工具视图读取与行解析辅助（仅供 adapters 内部使用）。"""

from __future__ import annotations

from anthropic.types.beta import BetaMemoryTool20250818ViewCommand

from memlab.memory_tool import MemoryCommandError, ScopedMemoryTool


def read_memory_file_lines(memory_tool: ScopedMemoryTool, virtual_path: str) -> list[str] | None:
    """通过 ScopedMemoryTool.view 读取指定虚拟文件并解析为正文行列表。

    承诺:
        仅当目标文件不存在时返回 None；存在时返回按行解析的正文行列表。
    失败:
        读取权限不足、路径非法、超出视图行数上限或底层 I/O 失败时原样抛出 MemoryToolError；
        view 输出格式异常时抛出 MemoryCommandError。
    前置:
        memory_tool 为有效 ScopedMemoryTool，virtual_path 为规范 /memories/... 文件路径。
    """
    try:
        view_output = memory_tool.view(
            BetaMemoryTool20250818ViewCommand(command="view", path=virtual_path)
        )
    except MemoryCommandError as exc:
        if "does not exist" in exc.message:
            return None
        raise

    lines = view_output.split("\n")
    if len(lines) < 2:
        return []

    content_lines: list[str] = []
    for numbered_line in lines[1:]:
        if "\t" not in numbered_line:
            raise MemoryCommandError(f"Unexpected memory tool view format for {virtual_path}")
        content_lines.append(numbered_line.split("\t", 1)[1].rstrip("\r"))
    return content_lines
