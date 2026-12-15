"""index_update 适配层的受控记忆工具（在写入前拦截非法索引命令）。"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818StrReplaceCommand,
)
from typing_extensions import override

from memlab.adapters.index_update.utils.index_format import (
    INDEX_VIRTUAL_PATH,
    IndexEntry,
    parse_index_lines,
    split_index_content_lines,
    validate_index_transition,
)
from memlab.adapters.utils import read_memory_file_lines
from memlab.memory_tool import (
    MemoryCommandError,
    MemoryScopeError,
    MemoryStorageError,
    MemoryToolError,
    ScopedMemoryTool,
)
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope


def build_index_update_scope() -> MemoryScope:
    """构造更新索引任务的记忆权限：可读 notes/index，仅可写 index。"""
    return MemoryScope(
        read=frozenset({MemoryRegion.NOTES, MemoryRegion.INDEX}),
        write=frozenset({MemoryRegion.INDEX}),
    )


def build_index_user_message(task_id: UUID, result_seq: int) -> str:
    """构造仅包含任务 UUID、结果序号与笔记/索引虚拟路径的用户消息。"""
    return (
        f"当前任务 UUID: {task_id}\n"
        f"结果序号: {result_seq}\n"
        f"笔记路径: /memories/notes/{task_id}.md\n"
        f"索引路径: {INDEX_VIRTUAL_PATH}"
    )


def _split_lines_like_memory_tool(content: str) -> list[str]:
    """按与 memory_tool.insert_physical_file 一致的行拆分规则拆分文件文本。"""
    if not content:
        return []
    if content.endswith("\n"):
        return content[:-1].split("\n")
    return content.split("\n")


class IndexScopedMemoryTool(ScopedMemoryTool):
    """在 ScopedMemoryTool 之上增加 /memories/index.md 写入命令语义预校验的专用工具。"""

    def __init__(
        self,
        root_dir: Path,
        *,
        target_task_id: UUID,
        target_seq: int,
        baseline_entries: tuple[IndexEntry, ...] | None,
    ) -> None:
        """初始化索引更新专用记忆工具。

        承诺:
            仅放行 /memories/index.md 的合法创建、末尾追加当前任务条目或原位替换当前任务条目，
            在任何实际磁盘写入前拦截越界或破坏格式的命令。
        失败:
            根目录或基线参数无效时抛出 MemoryToolError 或 AssertionError。
        前置:
            root_dir 为受控现有目录；target_task_id 为 UUID；target_seq >= 0。
        """
        super().__init__(
            root_dir,
            build_index_update_scope(),
            allowed_write_path=INDEX_VIRTUAL_PATH,
        )
        self._target_task_id = target_task_id
        self._target_seq = target_seq
        self._baseline_entries = baseline_entries

    def _validate_candidate_text(self, candidate_text: str) -> None:
        """校验模拟编辑后的索引全文是否合法且仅修改当前任务条目。"""
        try:
            after_entries = parse_index_lines(split_index_content_lines(candidate_text))
        except ValueError as exc:
            raise MemoryScopeError(f"Rejected invalid index edit: {exc}") from exc

        reason = validate_index_transition(
            before_entries=self._baseline_entries,
            after_entries=after_entries,
            target_task_id=self._target_task_id,
            target_seq=self._target_seq,
        )
        if reason is not None:
            raise MemoryScopeError(f"Rejected index edit: {reason}")

    def _read_existing_index_text(self) -> str:
        """先经 ScopedMemoryTool 安全校验与读取，再按物理读取规则获取当前索引全文。"""
        existing_lines = read_memory_file_lines(self, INDEX_VIRTUAL_PATH)
        if existing_lines is None:
            raise MemoryCommandError(f"The path {INDEX_VIRTUAL_PATH} does not exist.")
        target_path = self._root_dir / "index.md"
        try:
            return target_path.read_bytes().decode("utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise MemoryStorageError(f"Failed to read {INDEX_VIRTUAL_PATH}") from exc

    @override
    def create(self, command: BetaMemoryTool20250818CreateCommand) -> str:
        """在创建 /memories/index.md 前校验仅含标题和当前任务条目。

        承诺:
            仅当目标为 /memories/index.md 且候选全文通过索引格式及条目转移校验时才执行创建。
        失败:
            非目标路径、删除/改名或候选格式/条目不合法时抛出 MemoryScopeError；
            目标已存在或 I/O 失败由父类抛出 MemoryCommandError / MemoryStorageError。
        前置:
            command 为合法的 BetaMemoryTool20250818CreateCommand 实例。
        """
        if command.path == INDEX_VIRTUAL_PATH:
            self._validate_candidate_text(command.file_text)
        return super().create(command)

    @override
    def str_replace(self, command: BetaMemoryTool20250818StrReplaceCommand) -> str:
        """在替换 /memories/index.md 前模拟结果并校验仅修改当前任务条目。

        承诺:
            使用与底层一致的文本匹配规则模拟替换并校验结果，仅校验通过才写入磁盘。
        失败:
            old_str 为空、未匹配或多次匹配抛出 MemoryCommandError；
            索引读取失败抛出 MemoryStorageError；
            替换后格式非法或改动其他任务条目抛出 MemoryScopeError。
        前置:
            command 为合法的 BetaMemoryTool20250818StrReplaceCommand 实例。
        """
        if command.path == INDEX_VIRTUAL_PATH:
            if not command.old_str:
                raise MemoryCommandError("old_str must be a non-empty string")
            content = self._read_existing_index_text()
            count = content.count(command.old_str)
            if count == 0:
                raise MemoryCommandError(
                    f"No replacement was performed: old_str did not appear verbatim in "
                    f"{INDEX_VIRTUAL_PATH}."
                )
            if count > 1:
                raise MemoryCommandError(
                    f"No replacement was performed: multiple occurrences of old_str found in "
                    f"{INDEX_VIRTUAL_PATH}."
                )
            candidate = content.replace(command.old_str, command.new_str, 1)
            self._validate_candidate_text(candidate)
        return super().str_replace(command)

    @override
    def insert(self, command: BetaMemoryTool20250818InsertCommand) -> str:
        """在向 /memories/index.md 插入行前模拟结果并校验仅追加当前任务条目。

        承诺:
            使用与底层一致的行拆分规则模拟插入并校验结果，仅校验通过才写入磁盘。
        失败:
            insert_line 越界或目标缺失抛出 MemoryCommandError；
            索引读取失败抛出 MemoryStorageError；
            插入后格式非法或未按规则追加当前条目抛出 MemoryScopeError。
        前置:
            command 为合法的 BetaMemoryTool20250818InsertCommand 实例。
        """
        if command.path == INDEX_VIRTUAL_PATH:
            content = self._read_existing_index_text()
            lines = _split_lines_like_memory_tool(content)
            if (
                isinstance(command.insert_line, bool)
                or command.insert_line < 0
                or command.insert_line > len(lines)
            ):
                raise MemoryCommandError(
                    f"Invalid `insert_line` parameter: {command.insert_line}. "
                    f"It should be within the range [0, {len(lines)}]."
                )
            lines.insert(command.insert_line, command.insert_text.rstrip("\n"))
            candidate = "\n".join(lines)
            if not candidate.endswith("\n"):
                candidate += "\n"
            self._validate_candidate_text(candidate)
        return super().insert(command)


def inspect_existing_index(
    memory_tool: ScopedMemoryTool,
) -> tuple[IndexEntry, ...] | None:
    """预检现有 /memories/index.md；缺失返回 None，读取或格式非法抛出异常。"""
    lines = read_memory_file_lines(memory_tool, INDEX_VIRTUAL_PATH)
    if lines is None:
        return None
    return parse_index_lines(lines)


def verify_index_file_output(
    memory_tool: ScopedMemoryTool,
    *,
    before_entries: tuple[IndexEntry, ...] | None,
    target_task_id: UUID,
    target_seq: int,
) -> str | None:
    """校验本次已写入 /memories/index.md 且当前任务条目唯一、其余条目保留。"""
    if not memory_tool.has_written:
        return f"Index file {INDEX_VIRTUAL_PATH} was not written during this update"

    try:
        lines = read_memory_file_lines(memory_tool, INDEX_VIRTUAL_PATH)
    except MemoryToolError as exc:
        return f"Index file {INDEX_VIRTUAL_PATH} could not be read: {exc.code}"

    if lines is None:
        return f"Index file {INDEX_VIRTUAL_PATH} is missing or unreadable"

    try:
        after_entries = parse_index_lines(lines)
    except ValueError as exc:
        return str(exc)

    return validate_index_transition(
        before_entries=before_entries,
        after_entries=after_entries,
        target_task_id=target_task_id,
        target_seq=target_seq,
    )
