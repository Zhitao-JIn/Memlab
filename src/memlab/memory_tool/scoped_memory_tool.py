"""按任务范围限定读写权限并提供只读内存视图的记忆工具门面。"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, cast

from anthropic.tools import BetaAbstractMemoryTool, ToolError
from anthropic.types.beta import (
    BetaMemoryTool20250818Command,
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)
from pydantic import TypeAdapter, ValidationError
from typing_extensions import override

from memlab.memory_tool.errors import MemoryCommandError, MemoryScopeError, MemoryToolError
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope, MemoryViewRecord
from memlab.memory_tool.utils import (
    VirtualViewIndex,
    create_physical_file,
    delete_physical_target,
    insert_physical_file,
    parse_virtual_path,
    rename_physical_target,
    require_read_access,
    require_write_access,
    str_replace_physical_file,
    validate_physical_root,
    view_physical_target,
    view_root_directory,
    view_virtual_path,
)

logger = logging.getLogger(__name__)

_COMMAND_ADAPTER: TypeAdapter[BetaMemoryTool20250818Command] = TypeAdapter(
    cast(Any, BetaMemoryTool20250818Command)
)


class ScopedMemoryTool(BetaAbstractMemoryTool):
    """按 MemoryScope 控制读写权限、屏蔽符号链接逃逸并暴露只读视图的记忆工具。"""

    def __init__(
        self,
        root_dir: Path,
        scope: MemoryScope,
        *,
        new_trace: tuple[MemoryViewRecord, ...] = (),
        transcript: tuple[MemoryViewRecord, ...] = (),
        allowed_write_path: str | None = None,
    ) -> None:
        """初始化作用域受限的记忆工具。

        承诺:
            绑定已存在的受控物理根目录与范围配置，索引两份只读内存视图；
            对全部模型记忆命令强制执行路径安全校验与区域权限隔离；
            若提供 allowed_write_path，则仅放行该精确虚拟文件的创建与编辑并禁止删除/改名。
        失败:
            root_dir 不存在、非目录或自身为符号链接/重解析点时抛出 MemoryPathError；
            底层 stat 失败抛出 MemoryStorageError；
            视图内存在重复 (task_id, seq) 抛出 MemoryCommandError；
            allowed_write_path 非法抛出 MemoryPathError。
        前置:
            root_dir 为宿主提供的受控现有物理目录 Path（避免并发替换根目录或组件）；
            scope 为 MemoryScope 实例；new_trace 与 transcript 均为 MemoryViewRecord 元组；
            allowed_write_path 为 None 或规范 /memories/... 文件路径。
        """
        assert isinstance(root_dir, Path), "root_dir must be a Path"
        assert isinstance(scope, MemoryScope), "scope must be a MemoryScope"
        assert isinstance(new_trace, tuple) and all(
            isinstance(item, MemoryViewRecord) for item in new_trace
        ), "new_trace must be a tuple of MemoryViewRecord"
        assert isinstance(transcript, tuple) and all(
            isinstance(item, MemoryViewRecord) for item in transcript
        ), "transcript must be a tuple of MemoryViewRecord"
        if allowed_write_path is not None:
            assert isinstance(allowed_write_path, str) and allowed_write_path.strip(), (
                "allowed_write_path must be a non-empty str"
            )

        super().__init__()
        self._root_dir = validate_physical_root(root_dir)
        self._scope = scope
        self._new_trace_index = VirtualViewIndex(new_trace)
        self._transcript_index = VirtualViewIndex(transcript)
        if allowed_write_path is not None:
            parsed_allowed = parse_virtual_path(allowed_write_path)
            if parsed_allowed.is_root:
                raise MemoryScopeError("allowed_write_path cannot be /memories root")
            self._allowed_write_path: str | None = parsed_allowed.virtual_path
        else:
            self._allowed_write_path = None
        self._has_written = False

    @property
    def has_written(self) -> bool:
        """返回本工具实例自创建以来是否已成功执行过写操作。"""
        return self._has_written

    @override
    def call(self, input: object) -> str:
        """校验不受信命令载荷、分派执行并将预期 MemoryToolError 转为 SDK ToolError。

        承诺:
            供 Anthropic SDK tool_runner 调用；命令合法且成功时返回结果字符串；
            预期内命令校验、范围越界、路径或存储失败均转换为 ToolError(is_error: true)。
        失败:
            输入非法或执行抛出 MemoryToolError 时抛出 ToolError。
        前置:
            由 SDK 工具循环传入原始工具入参对象。
        """
        try:
            command = _COMMAND_ADAPTER.validate_python(input)
        except ValidationError as exc:
            logger.debug("memory_tool_invalid_input error_type=%s", type(exc).__name__)
            raise ToolError("Invalid memory tool command payload") from exc

        try:
            result = self.execute(command)
        except MemoryToolError as exc:
            logger.debug(
                "memory_tool_rejected command=%s error_code=%s",
                command.command,
                exc.code,
            )
            raise ToolError(exc.message) from exc
        assert isinstance(result, str), "ScopedMemoryTool.execute must return str"
        return result

    @override
    def view(self, command: BetaMemoryTool20250818ViewCommand) -> str:
        """查看 /memories 根目录、授权子目录或文件/只读视图记录。

        承诺:
            仅返回具备读权限的区域与条目，不泄露未授权项名称或元数据。
        失败:
            路径非法抛出 MemoryPathError；未授权抛出 MemoryScopeError；
            目标不存在或 view_range 非法抛出 MemoryCommandError；读取失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818ViewCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818ViewCommand), (
            "command must be BetaMemoryTool20250818ViewCommand"
        )
        # step 1: 解析虚拟路径并校验读权限
        parsed = parse_virtual_path(command.path)
        require_read_access(self._scope, parsed)

        # step 2: 按根目录、虚拟视图或物理路径分派读取并校验返回非空字符串
        if parsed.is_root:
            if command.view_range is not None:
                raise MemoryCommandError("view_range is only supported when viewing a file")
            result = view_root_directory(
                self._root_dir,
                self._scope,
                self._new_trace_index,
                self._transcript_index,
            )
        elif parsed.region is MemoryRegion.NEW_TRACE:
            result = view_virtual_path(
                self._new_trace_index,
                parsed.virtual_path,
                parsed.parts[1:],
                command.view_range,
            )
        elif parsed.region is MemoryRegion.TRANSCRIPT:
            result = view_virtual_path(
                self._transcript_index,
                parsed.virtual_path,
                parsed.parts[1:],
                command.view_range,
            )
        else:
            result = view_physical_target(
                self._root_dir,
                parsed,
                command.view_range,
            )

        assert isinstance(result, str) and len(result) > 0, "view must return non-empty str"
        return result

    @override
    def create(self, command: BetaMemoryTool20250818CreateCommand) -> str:
        """在具备写权限的区域排他创建新文件。

        承诺:
            成功时以 UTF-8 创建新文件并返回确认信息；失败时不留下半成品或未授权目录。
        失败:
            路径非法抛出 MemoryPathError；未授权或只读区域抛出 MemoryScopeError；
            文件已存在抛出 MemoryCommandError；写入失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818CreateCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818CreateCommand), (
            "command must be BetaMemoryTool20250818CreateCommand"
        )
        parsed = parse_virtual_path(command.path)
        require_write_access(self._scope, parsed)
        if self._allowed_write_path is not None and parsed.virtual_path != self._allowed_write_path:
            raise MemoryScopeError(f"Write restricted to {self._allowed_write_path}")
        result = create_physical_file(
            self._root_dir,
            parsed,
            command.file_text,
        )
        self._has_written = True
        assert isinstance(result, str) and len(result) > 0, "create must return non-empty str"
        return result

    @override
    def str_replace(self, command: BetaMemoryTool20250818StrReplaceCommand) -> str:
        """在具备写权限的文件中唯一替换非空旧文本。

        承诺:
            仅当 old_str 非空且在目标文件中恰好出现一次时原子替换并返回上下文片段。
        失败:
            路径非法抛出 MemoryPathError；未授权抛出 MemoryScopeError；
            条件不满足或目标缺失抛出 MemoryCommandError；I/O 失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818StrReplaceCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818StrReplaceCommand), (
            "command must be BetaMemoryTool20250818StrReplaceCommand"
        )
        parsed = parse_virtual_path(command.path)
        require_write_access(self._scope, parsed)
        if self._allowed_write_path is not None and parsed.virtual_path != self._allowed_write_path:
            raise MemoryScopeError(f"Write restricted to {self._allowed_write_path}")
        result = str_replace_physical_file(
            self._root_dir,
            parsed.parts,
            parsed.virtual_path,
            command.old_str,
            command.new_str,
        )
        self._has_written = True
        assert isinstance(result, str) and len(result) > 0, "str_replace must return non-empty str"
        return result

    @override
    def insert(self, command: BetaMemoryTool20250818InsertCommand) -> str:
        """在具备写权限的文件指定行位置原子插入文本。

        承诺:
            insert_line 为 0 表示首行前，等于总行数表示末尾；原子写回文件。
        失败:
            路径非法抛出 MemoryPathError；未授权抛出 MemoryScopeError；
            行号越界或目标缺失抛出 MemoryCommandError；I/O 失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818InsertCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818InsertCommand), (
            "command must be BetaMemoryTool20250818InsertCommand"
        )
        parsed = parse_virtual_path(command.path)
        require_write_access(self._scope, parsed)
        if self._allowed_write_path is not None and parsed.virtual_path != self._allowed_write_path:
            raise MemoryScopeError(f"Write restricted to {self._allowed_write_path}")
        result = insert_physical_file(
            self._root_dir,
            parsed.parts,
            parsed.virtual_path,
            command.insert_line,
            command.insert_text,
        )
        self._has_written = True
        assert isinstance(result, str) and len(result) > 0, "insert must return non-empty str"
        return result

    @override
    def delete(self, command: BetaMemoryTool20250818DeleteCommand) -> str:
        """删除具备写权限的文件或完整授权的笔记子树。

        承诺:
            删除目录前完整预检子树安全性；任一预检失败时不删除任何内容。
        失败:
            路径或子树含链接/单文件区域指向目录抛出 MemoryPathError；
            未授权或尝试删除根目录抛出 MemoryScopeError；
            目标不存在抛出 MemoryCommandError；I/O 失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818DeleteCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818DeleteCommand), (
            "command must be BetaMemoryTool20250818DeleteCommand"
        )
        if self._allowed_write_path is not None:
            raise MemoryScopeError("delete is not permitted under single-file write restriction")
        parsed = parse_virtual_path(command.path)
        require_write_access(self._scope, parsed)
        result = delete_physical_target(self._root_dir, parsed)
        self._has_written = True
        assert isinstance(result, str) and len(result) > 0, "delete must return non-empty str"
        return result

    @override
    def rename(self, command: BetaMemoryTool20250818RenameCommand) -> str:
        """在具备双端写权限的前提下不覆盖地重命名或移动文件/目录。

        承诺:
            同时校验源路径、目标路径、区域对象类型、源目录子树及目标父目录安全；
            目标已存在时拒绝覆盖。
        失败:
            路径非法、含链接或单文件区域目标为目录抛出 MemoryPathError；
            任一端未授权抛出 MemoryScopeError；
            源缺失或目标已存在抛出 MemoryCommandError；I/O 失败抛出 MemoryStorageError。
        前置:
            command 为 BetaMemoryTool20250818RenameCommand 实例。
        """
        assert isinstance(command, BetaMemoryTool20250818RenameCommand), (
            "command must be BetaMemoryTool20250818RenameCommand"
        )
        if self._allowed_write_path is not None:
            raise MemoryScopeError("rename is not permitted under single-file write restriction")
        old_parsed = parse_virtual_path(command.old_path)
        new_parsed = parse_virtual_path(command.new_path)
        require_write_access(self._scope, old_parsed)
        require_write_access(self._scope, new_parsed)
        result = rename_physical_target(self._root_dir, old_parsed, new_parsed)
        self._has_written = True
        assert isinstance(result, str) and len(result) > 0, "rename must return non-empty str"
        return result

    @override
    def clear_all_memory(self) -> str:
        """显式禁止宿主整库清空操作。

        承诺:
            始终拒绝清空，保护未授权区域与只读区域。
        失败:
            每次调用均抛出 MemoryScopeError。
        前置:
            无。
        """
        raise MemoryScopeError("clear_all_memory is not permitted on ScopedMemoryTool")
