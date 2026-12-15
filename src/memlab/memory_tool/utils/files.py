"""物理记忆文件的安全列举、读取、创建、原子编辑、删除与改名操作工具。"""

from __future__ import annotations

import contextlib
import logging
import os
import shutil
import stat
import uuid
from pathlib import Path

from memlab.memory_tool.errors import MemoryCommandError, MemoryPathError, MemoryStorageError
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope
from memlab.memory_tool.utils.paths import (
    DIRECTORY_TREE_REGIONS,
    SINGLE_FILE_REGIONS,
    ParsedMemoryPath,
    is_unsafe_stat,
    resolve_safe_physical_path,
    validate_region_object_type,
)
from memlab.memory_tool.utils.views import (
    LINE_NUMBER_WIDTH,
    VirtualViewIndex,
    collect_virtual_entries,
    format_file_size,
    format_numbered_file_view,
)

_FILE_CREATE_MODE = 0o600
_DIR_CREATE_MODE = 0o700
_TEMP_FILE_OPEN_FLAGS = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)
logger = logging.getLogger(__name__)


def view_root_directory(
    root_dir: Path,
    scope: MemoryScope,
    new_trace_index: VirtualViewIndex,
    transcript_index: VirtualViewIndex,
) -> str:
    """按读权限过滤并列举 /memories 根目录（元数据仅依赖授权视图，不泄露隐藏项）。"""
    items: list[tuple[str, str]] = []

    if MemoryRegion.INDEX in scope.read:
        _append_single_file_if_present(root_dir, "index.md", items)

    if MemoryRegion.KNOWLEDGE in scope.read:
        _append_dir_tree_if_present(root_dir, "knowledge", items)

    if MemoryRegion.NEW_TRACE in scope.read:
        items.extend(collect_virtual_entries(new_trace_index, "new-trace"))

    if MemoryRegion.NOTES in scope.read:
        _append_dir_tree_if_present(root_dir, "notes", items)

    if MemoryRegion.STATE in scope.read:
        _append_single_file_if_present(root_dir, "state.md", items)

    if MemoryRegion.TRANSCRIPT in scope.read:
        items.extend(collect_virtual_entries(transcript_index, "transcript"))

    header = (
        "Here're the files and directories up to 2 levels deep in /memories, "
        "excluding hidden items:"
    )
    lines = ["0B\t/memories"]
    lines.extend(f"{size}\t/memories/{rel}" for size, rel in items)
    return f"{header}\n" + "\n".join(lines)


def view_physical_target(
    root_dir: Path,
    parsed: ParsedMemoryPath,
    view_range: list[int] | None,
) -> str:
    """校验区域对象类型后读取物理文件或列举物理子目录（最多两层）。"""
    target_path = resolve_safe_physical_path(root_dir, parsed.parts)
    try:
        leaf = os.lstat(target_path)
    except (FileNotFoundError, NotADirectoryError) as exc:
        raise MemoryCommandError(
            f"The path {parsed.virtual_path} does not exist. Please provide a valid path."
        ) from exc
    except OSError as exc:
        raise MemoryStorageError(f"Failed to inspect path {parsed.virtual_path}") from exc

    if is_unsafe_stat(leaf):
        raise MemoryPathError("Path escapes /memories via symlink, reparse point, or hard link")
    validate_region_object_type(parsed, leaf)

    if stat.S_ISDIR(leaf.st_mode):
        if view_range is not None:
            raise MemoryCommandError("view_range is only supported when viewing a file")
        items: list[tuple[str, str]] = []
        _collect_safe_dir_items(target_path, "", 1, items)
        header = (
            f"Here're the files and directories up to 2 levels deep in {parsed.virtual_path}, "
            "excluding hidden items:"
        )
        lines = [f"0B\t{parsed.virtual_path}"]
        lines.extend(f"{size}\t{parsed.virtual_path}/{rel}" for size, rel in items)
        return f"{header}\n" + "\n".join(lines)

    if stat.S_ISREG(leaf.st_mode):
        content = _read_utf8_file(target_path, parsed.virtual_path)
        return format_numbered_file_view(content, parsed.virtual_path, view_range)

    raise MemoryPathError(f"Unsupported file type for {parsed.virtual_path}")


def create_physical_file(
    root_dir: Path,
    parsed: ParsedMemoryPath,
    file_text: str,
) -> str:
    """在同目录临时文件完整写盘后排他发布 UTF-8 物理文件，失败时回滚临时文件与新建父目录。"""
    if parsed.region in DIRECTORY_TREE_REGIONS and len(parsed.parts) == 1:
        raise MemoryPathError(
            f"Directory region {parsed.virtual_path} cannot be created as a regular file"
        )

    target_path = resolve_safe_physical_path(root_dir, parsed.parts)
    try:
        data = file_text.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise MemoryStorageError(
            f"Failed to encode content as UTF-8 for {parsed.virtual_path}"
        ) from exc

    # step 1: 预先检查目标是否已存在，避免提前创建缺失父目录
    try:
        os.lstat(target_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise MemoryStorageError(f"Failed to inspect path {parsed.virtual_path}") from exc
    else:
        raise MemoryCommandError(f"File {parsed.virtual_path} already exists")

    # step 2: 创建缺失父目录并记录新建列表，先写临时文件再排他发布
    created_dirs = _ensure_parent_dirs(target_path.parent)
    temp_path = target_path.parent / f".tmp-{os.getpid()}-{uuid.uuid4()}"
    try:
        fd = os.open(temp_path, _TEMP_FILE_OPEN_FLAGS, _FILE_CREATE_MODE)
        try:
            _write_all_and_sync(fd, data)
        finally:
            os.close(fd)
        os.link(temp_path, target_path)
    except FileExistsError as exc:
        _cleanup_create_artifacts(temp_path, created_dirs)
        raise MemoryCommandError(f"File {parsed.virtual_path} already exists") from exc
    except OSError as exc:
        _cleanup_create_artifacts(temp_path, created_dirs)
        raise MemoryStorageError(f"Failed to create file {parsed.virtual_path}") from exc

    try:
        temp_path.unlink()
    except OSError as exc:
        logger.warning("memory_tool_temp_cleanup_failed error_type=%s", type(exc).__name__)
        try:
            target_path.unlink(missing_ok=True)
        except OSError as target_exc:
            logger.warning(
                "memory_tool_target_rollback_failed error_type=%s",
                type(target_exc).__name__,
            )
        try:
            temp_path.unlink(missing_ok=True)
        except OSError as retry_exc:
            logger.warning(
                "memory_tool_temp_retry_cleanup_failed error_type=%s",
                type(retry_exc).__name__,
            )
        _rollback_created_dirs(created_dirs)
        raise MemoryStorageError(f"Failed to finalize file {parsed.virtual_path}") from exc

    return f"File created successfully at: {parsed.virtual_path}"


def str_replace_physical_file(
    root_dir: Path,
    parts: tuple[str, ...],
    virtual_path: str,
    old_str: str,
    new_str: str,
) -> str:
    """校验非空旧文本唯一匹配后原子替换物理文件内容（不回显敏感原文）。"""
    if not old_str:
        raise MemoryCommandError("old_str must be a non-empty string")

    target_path = resolve_safe_physical_path(root_dir, parts)
    _require_existing_regular_file(target_path, virtual_path)

    content = _read_utf8_file(target_path, virtual_path)
    count = content.count(old_str)
    if count == 0:
        raise MemoryCommandError(
            f"No replacement was performed: old_str did not appear verbatim in {virtual_path}."
        )
    if count > 1:
        matching_lines: list[int] = []
        start = 0
        while True:
            pos = content.find(old_str, start)
            if pos == -1:
                break
            matching_lines.append(content[:pos].count("\n") + 1)
            start = pos + 1
        lines_str = ", ".join(map(str, matching_lines))
        raise MemoryCommandError(
            f"No replacement was performed: multiple occurrences of old_str found in "
            f"{virtual_path} at lines {lines_str}. Please ensure it is unique."
        )

    pos = content.find(old_str)
    changed_line_index = content[:pos].count("\n")
    new_content = content.replace(old_str, new_str, 1)
    _atomic_write_utf8(target_path, new_content, virtual_path)

    new_lines = new_content.split("\n")
    context_start = max(0, changed_line_index - 2)
    context_end = min(len(new_lines), changed_line_index + 3)
    snippet = [
        f"{str(line_num).rjust(LINE_NUMBER_WIDTH)}\t{new_lines[line_num - 1]}"
        for line_num in range(context_start + 1, context_end + 1)
    ]
    return (
        "The memory file has been edited. Here is the snippet showing the change "
        "(with line numbers):\n" + "\n".join(snippet)
    )


def insert_physical_file(
    root_dir: Path,
    parts: tuple[str, ...],
    virtual_path: str,
    insert_line: int,
    insert_text: str,
) -> str:
    """在指定行位置插入文本并原子写回物理文件。"""
    target_path = resolve_safe_physical_path(root_dir, parts)
    _require_existing_regular_file(target_path, virtual_path)

    content = _read_utf8_file(target_path, virtual_path)
    lines = _split_lines_keeping_cr(content)

    if isinstance(insert_line, bool) or insert_line < 0 or insert_line > len(lines):
        raise MemoryCommandError(
            f"Invalid `insert_line` parameter: {insert_line}. "
            f"It should be within the range [0, {len(lines)}]."
        )

    lines.insert(insert_line, insert_text.rstrip("\n"))
    new_content = "\n".join(lines)
    if not new_content.endswith("\n"):
        new_content += "\n"

    _atomic_write_utf8(target_path, new_content, virtual_path)
    return f"The file {virtual_path} has been edited."


def delete_physical_target(
    root_dir: Path,
    parsed: ParsedMemoryPath,
) -> str:
    """校验区域对象类型并删除物理文件或经子树预检的物理目录。"""
    target_path = resolve_safe_physical_path(root_dir, parsed.parts)
    try:
        leaf = os.lstat(target_path)
    except FileNotFoundError as exc:
        raise MemoryCommandError(f"The path {parsed.virtual_path} does not exist") from exc
    except OSError as exc:
        raise MemoryStorageError(f"Failed to inspect path {parsed.virtual_path}") from exc

    if is_unsafe_stat(leaf):
        raise MemoryPathError("Path escapes /memories via symlink, reparse point, or hard link")
    validate_region_object_type(parsed, leaf)

    if stat.S_ISREG(leaf.st_mode):
        try:
            target_path.unlink()
        except FileNotFoundError as exc:
            raise MemoryCommandError(f"The path {parsed.virtual_path} does not exist") from exc
        except OSError as exc:
            raise MemoryStorageError(f"Failed to delete file {parsed.virtual_path}") from exc
        return f"Successfully deleted {parsed.virtual_path}"

    if stat.S_ISDIR(leaf.st_mode):
        # step 1: 删除前完整预检子树，确保不含链接、多硬链接别名或异常对象
        _preflight_directory_subtree(target_path)
        # step 2: 预检全部通过后再执行递归删除
        try:
            shutil.rmtree(target_path)
        except OSError as exc:
            raise MemoryStorageError(f"Failed to delete directory {parsed.virtual_path}") from exc
        return f"Successfully deleted {parsed.virtual_path}"

    raise MemoryPathError(f"Unsupported file type for {parsed.virtual_path}")


def rename_physical_target(
    root_dir: Path,
    old_parsed: ParsedMemoryPath,
    new_parsed: ParsedMemoryPath,
) -> str:
    """校验区域对象类型与目录子树后执行不覆盖改名。"""
    old_path = resolve_safe_physical_path(root_dir, old_parsed.parts)
    new_path = resolve_safe_physical_path(root_dir, new_parsed.parts)

    try:
        old_leaf = os.lstat(old_path)
    except FileNotFoundError as exc:
        raise MemoryCommandError(f"The path {old_parsed.virtual_path} does not exist") from exc
    except OSError as exc:
        raise MemoryStorageError(f"Failed to inspect path {old_parsed.virtual_path}") from exc

    if is_unsafe_stat(old_leaf):
        raise MemoryPathError(
            "Source path escapes /memories via symlink, reparse point, or hard link"
        )
    validate_region_object_type(old_parsed, old_leaf)
    if new_parsed.region in SINGLE_FILE_REGIONS and not stat.S_ISREG(old_leaf.st_mode):
        raise MemoryPathError(
            f"Single-file destination {new_parsed.virtual_path} only accepts a regular file"
        )
    if (
        new_parsed.region in DIRECTORY_TREE_REGIONS
        and len(new_parsed.parts) == 1
        and not stat.S_ISDIR(old_leaf.st_mode)
    ):
        raise MemoryPathError(
            f"Directory region {new_parsed.virtual_path} cannot be replaced by a regular file"
        )

    if stat.S_ISDIR(old_leaf.st_mode):
        norm_old = Path(os.path.normcase(os.path.abspath(old_path)))
        norm_new = Path(os.path.normcase(os.path.abspath(new_path)))
        if norm_new == norm_old or norm_new.is_relative_to(norm_old):
            raise MemoryCommandError(
                f"Cannot rename directory {old_parsed.virtual_path} into itself or its descendant"
            )
        _preflight_directory_subtree(old_path)
    elif not stat.S_ISREG(old_leaf.st_mode):
        raise MemoryPathError(f"Unsupported file type for {old_parsed.virtual_path}")

    # step 1: 使用 lstat 检查目标是否存在（含悬空符号链接），禁止覆盖
    try:
        os.lstat(new_path)
    except FileNotFoundError:
        pass
    except OSError as exc:
        raise MemoryStorageError(
            f"Failed to inspect destination {new_parsed.virtual_path}"
        ) from exc
    else:
        raise MemoryCommandError(f"The destination {new_parsed.virtual_path} already exists")

    # step 2: 全部预检通过后按需创建目标父目录并改名，失败时回滚新建父目录
    created_dirs = _ensure_parent_dirs(new_path.parent)
    try:
        old_path.rename(new_path)
    except FileExistsError as exc:
        _rollback_created_dirs(created_dirs)
        raise MemoryCommandError(
            f"The destination {new_parsed.virtual_path} already exists"
        ) from exc
    except FileNotFoundError as exc:
        _rollback_created_dirs(created_dirs)
        raise MemoryCommandError(f"The path {old_parsed.virtual_path} does not exist") from exc
    except OSError as exc:
        _rollback_created_dirs(created_dirs)
        raise MemoryStorageError(
            f"Failed to rename {old_parsed.virtual_path} to {new_parsed.virtual_path}"
        ) from exc

    return f"Successfully renamed {old_parsed.virtual_path} to {new_parsed.virtual_path}"


def _append_single_file_if_present(
    root_dir: Path,
    filename: str,
    items: list[tuple[str, str]],
) -> None:
    """若单文件存在且为安全普通文件，则加入根列举列表。"""
    candidate = root_dir / filename
    try:
        st = os.lstat(candidate)
    except OSError:
        return
    if is_unsafe_stat(st) or not stat.S_ISREG(st.st_mode):
        return
    items.append((format_file_size(st.st_size), filename))


def _append_dir_tree_if_present(
    root_dir: Path,
    dirname: str,
    items: list[tuple[str, str]],
) -> None:
    """若区域目录存在且为安全目录，则加入目录自身及下一层条目。"""
    candidate = root_dir / dirname
    try:
        st = os.lstat(candidate)
    except OSError:
        return
    if is_unsafe_stat(st) or not stat.S_ISDIR(st.st_mode):
        return
    items.append(("0B", f"{dirname}/"))
    _collect_safe_dir_items(candidate, dirname, 2, items)


def _collect_safe_dir_items(
    dir_path: Path,
    rel_prefix: str,
    depth: int,
    items: list[tuple[str, str]],
) -> None:
    """递归收集目录条目（最多两层），跳过隐藏项与链接/多硬链接文件。"""
    if depth > 2:
        return
    try:
        children = sorted(dir_path.iterdir(), key=lambda p: p.name)
    except OSError:
        return

    for child in children:
        if child.name.startswith("."):
            continue
        try:
            st = os.lstat(child)
        except OSError:
            continue
        if is_unsafe_stat(st):
            continue

        item_rel = f"{rel_prefix}/{child.name}" if rel_prefix else child.name
        if stat.S_ISDIR(st.st_mode):
            items.append(("0B", f"{item_rel}/"))
            if depth < 2:
                _collect_safe_dir_items(child, item_rel, depth + 1, items)
        elif stat.S_ISREG(st.st_mode):
            items.append((format_file_size(st.st_size), item_rel))


def _preflight_directory_subtree(dir_path: Path) -> None:
    """递归预检目录子树内全部条目，确保无链接、多硬链接别名或异常文件类型。"""
    try:
        entries = list(os.scandir(dir_path))
    except OSError as exc:
        raise MemoryStorageError("Failed to inspect directory subtree") from exc

    for entry in entries:
        try:
            st = os.lstat(entry.path)
        except OSError as exc:
            raise MemoryStorageError("Failed to inspect subtree entry") from exc

        if is_unsafe_stat(st):
            raise MemoryPathError("Subtree contains symlink, reparse point, or hard link")
        if stat.S_ISDIR(st.st_mode):
            _preflight_directory_subtree(Path(entry.path))
        elif not stat.S_ISREG(st.st_mode):
            raise MemoryPathError("Subtree contains unsupported filesystem object")


def _require_existing_regular_file(target_path: Path, virtual_path: str) -> None:
    """校验目标路径存在且为非链接、单硬链接普通文件。"""
    try:
        st = os.lstat(target_path)
    except FileNotFoundError as exc:
        raise MemoryCommandError(
            f"The path {virtual_path} does not exist. Please provide a valid path."
        ) from exc
    except OSError as exc:
        raise MemoryStorageError(f"Failed to inspect path {virtual_path}") from exc

    if is_unsafe_stat(st):
        raise MemoryPathError("Path escapes /memories via symlink, reparse point, or hard link")
    if not stat.S_ISREG(st.st_mode):
        raise MemoryCommandError(f"The path {virtual_path} is not a file.")


def _read_utf8_file(target_path: Path, virtual_path: str) -> str:
    """以 UTF-8 读取普通文件内容并将 I/O 与编码错误翻译为 MemoryStorageError。"""
    try:
        raw = target_path.read_bytes()
    except FileNotFoundError as exc:
        raise MemoryCommandError(
            f"The path {virtual_path} does not exist. Please provide a valid path."
        ) from exc
    except OSError as exc:
        raise MemoryStorageError(f"Failed to read file {virtual_path}") from exc

    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise MemoryStorageError(f"File {virtual_path} is not valid UTF-8") from exc


def _atomic_write_utf8(target_path: Path, content: str, virtual_path: str) -> None:
    """使用同目录临时文件写入并原子替换目标文件，失败时安全清理临时文件。"""
    try:
        data = content.encode("utf-8")
    except UnicodeEncodeError as exc:
        raise MemoryStorageError(f"Failed to encode content as UTF-8 for {virtual_path}") from exc

    temp_path = target_path.parent / f".tmp-{os.getpid()}-{uuid.uuid4()}"
    try:
        fd = os.open(temp_path, _TEMP_FILE_OPEN_FLAGS, _FILE_CREATE_MODE)
        try:
            _write_all_and_sync(fd, data)
        finally:
            os.close(fd)
        os.replace(temp_path, target_path)
    except OSError as exc:
        with contextlib.suppress(OSError):
            temp_path.unlink(missing_ok=True)
        raise MemoryStorageError(f"Failed to write file {virtual_path}") from exc


def _write_all_and_sync(fd: int, data: bytes) -> None:
    """循环写入全部字节并刷盘。"""
    offset = 0
    while offset < len(data):
        written = os.write(fd, data[offset:])
        if written == 0:
            raise OSError("os.write returned 0")
        offset += written
    os.fsync(fd)


def _ensure_parent_dirs(parent_path: Path) -> list[Path]:
    """逐级创建缺失父目录并限制目录权限，返回本次新建的目录列表。"""
    missing: list[Path] = []
    created: list[Path] = []
    current = parent_path
    while not current.exists():
        missing.append(current)
        parent = current.parent
        if parent == current:
            break
        current = parent

    for directory in reversed(missing):
        try:
            directory.mkdir(mode=_DIR_CREATE_MODE)
        except FileExistsError:
            continue
        except OSError as exc:
            _rollback_created_dirs(created)
            raise MemoryStorageError("Failed to create parent directory") from exc
        created.append(directory)
        with contextlib.suppress(OSError):
            os.chmod(directory, _DIR_CREATE_MODE)

    return created


def _cleanup_create_artifacts(temp_path: Path, created_dirs: list[Path]) -> None:
    """清理创建失败留下的临时文件与新建空父目录，记录清理异常但不覆盖原始错误。"""
    try:
        temp_path.unlink(missing_ok=True)
    except OSError as exc:
        logger.warning("memory_tool_temp_cleanup_failed error_type=%s", type(exc).__name__)
    _rollback_created_dirs(created_dirs)


def _rollback_created_dirs(created_dirs: list[Path]) -> None:
    """逆序回收本次新建的空父目录，失败时仅记告警日志。"""
    for directory in reversed(created_dirs):
        try:
            directory.rmdir()
        except OSError as exc:
            logger.warning("memory_tool_dir_rollback_failed error_type=%s", type(exc).__name__)


def _split_lines_keeping_cr(content: str) -> list[str]:
    """按 LF 切分行并移除末尾空尾项，与 SDK insert 语义保持一致。"""
    lines = content.split("\n")
    if lines[-1] == "":
        lines.pop()
    return lines
