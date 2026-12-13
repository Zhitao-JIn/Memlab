"""虚拟记忆路径校验、区域映射、权限检查与物理路径安全解析工具。"""

from __future__ import annotations

import os
import stat
from dataclasses import dataclass
from pathlib import Path

from memlab.memory_tool.errors import MemoryPathError, MemoryScopeError, MemoryStorageError
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope

_MEMORY_PREFIX = "/memories"
_FILE_ATTRIBUTE_REPARSE_POINT = getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0x0400)
SINGLE_FILE_REGIONS = frozenset({MemoryRegion.STATE, MemoryRegion.INDEX})
DIRECTORY_TREE_REGIONS = frozenset({MemoryRegion.NOTES, MemoryRegion.KNOWLEDGE})
_WINDOWS_RESERVED_NAMES = frozenset(
    {
        "CON",
        "PRN",
        "AUX",
        "NUL",
        *(f"COM{i}" for i in range(1, 10)),
        *(f"LPT{i}" for i in range(1, 10)),
    }
)


@dataclass(frozen=True)
class ParsedMemoryPath:
    """解析后的规范虚拟记忆路径及所属逻辑区域。"""

    virtual_path: str
    parts: tuple[str, ...]
    region: MemoryRegion | None
    is_root: bool


def is_reparse_or_symlink(st: os.stat_result) -> bool:
    """判断 stat 结果是否指向符号链接、junction 或其他重解析点。"""
    if stat.S_ISLNK(st.st_mode):
        return True
    attrs = getattr(st, "st_file_attributes", 0)
    return bool(attrs & _FILE_ATTRIBUTE_REPARSE_POINT)


def is_unsafe_stat(st: os.stat_result) -> bool:
    """判断 stat 结果是否为链接/重解析点或存在多硬链接别名的文件。"""
    if is_reparse_or_symlink(st):
        return True
    return stat.S_ISREG(st.st_mode) and st.st_nlink > 1


def validate_physical_root(root_dir: Path) -> Path:
    """校验并返回已存在且非符号链接/重解析点的受控物理根目录。"""
    if not isinstance(root_dir, Path):
        raise MemoryPathError("root_dir must be a Path")

    try:
        st = os.lstat(root_dir)
    except FileNotFoundError as exc:
        raise MemoryPathError("Configured memory root directory does not exist") from exc
    except OSError as exc:
        raise MemoryStorageError("Failed to inspect configured memory root directory") from exc

    if is_reparse_or_symlink(st):
        raise MemoryPathError(
            "Configured memory root directory cannot be a symlink or reparse point"
        )
    if not stat.S_ISDIR(st.st_mode):
        raise MemoryPathError("Configured memory root path is not a directory")

    try:
        return root_dir.resolve(strict=True)
    except OSError as exc:
        raise MemoryStorageError("Failed to resolve configured memory root directory") from exc


def parse_virtual_path(raw_path: object) -> ParsedMemoryPath:
    """校验虚拟路径语法、拒绝穿越与别名写法，并映射到逻辑区域。"""
    if not isinstance(raw_path, str) or not raw_path:
        raise MemoryPathError("Memory path must be a non-empty string")
    if "\x00" in raw_path:
        raise MemoryPathError("Memory path contains null byte")
    if "\\" in raw_path or ":" in raw_path:
        raise MemoryPathError("Memory path contains disallowed separator or drive/stream character")
    if raw_path != _MEMORY_PREFIX and not raw_path.startswith(f"{_MEMORY_PREFIX}/"):
        raise MemoryPathError("Memory path must start with /memories")

    has_trailing_slash = len(raw_path) > len(_MEMORY_PREFIX) and raw_path.endswith("/")
    normalized = raw_path[:-1] if has_trailing_slash else raw_path

    if normalized == _MEMORY_PREFIX:
        return ParsedMemoryPath(
            virtual_path=_MEMORY_PREFIX,
            parts=(),
            region=None,
            is_root=True,
        )

    suffix = normalized[len(_MEMORY_PREFIX) + 1 :]
    if not suffix or "//" in suffix:
        raise MemoryPathError("Memory path contains empty segment")

    segments = suffix.split("/")
    for segment in segments:
        _validate_segment(segment)

    parts = tuple(segments)
    region = _map_parts_to_region(parts)
    if has_trailing_slash and region in SINGLE_FILE_REGIONS:
        raise MemoryPathError("Single-file region path cannot end with a trailing slash")

    return ParsedMemoryPath(
        virtual_path=normalized,
        parts=parts,
        region=region,
        is_root=False,
    )


def _validate_segment(segment: str) -> None:
    """校验单个虚拟路径组件不包含穿越、控制符、Windows 保留名或别名后缀。"""
    if not segment or segment in {".", ".."}:
        raise MemoryPathError("Memory path contains invalid traversal segment")
    if segment != segment.strip():
        raise MemoryPathError("Memory path segment contains leading or trailing whitespace")
    if segment.endswith("."):
        raise MemoryPathError("Memory path segment cannot end with a dot")
    if any(ord(ch) < 32 for ch in segment):
        raise MemoryPathError("Memory path segment contains control characters")

    stem = segment.split(".", 1)[0].upper()
    if stem in _WINDOWS_RESERVED_NAMES:
        raise MemoryPathError("Memory path segment uses a reserved device name")


def _map_parts_to_region(parts: tuple[str, ...]) -> MemoryRegion | None:
    """将非根虚拟路径组件映射到对应 MemoryRegion；未归属路径返回 None。"""
    head = parts[0]
    if head == "state.md":
        return MemoryRegion.STATE if len(parts) == 1 else None
    if head == "index.md":
        return MemoryRegion.INDEX if len(parts) == 1 else None
    if head == "notes":
        return MemoryRegion.NOTES
    if head == "knowledge":
        return MemoryRegion.KNOWLEDGE
    if head == "new-trace":
        return MemoryRegion.NEW_TRACE
    if head == "transcript":
        return MemoryRegion.TRANSCRIPT
    return None


def require_read_access(scope: MemoryScope, parsed: ParsedMemoryPath) -> None:
    """校验调用是否具备读取目标路径的权限。"""
    if parsed.is_root:
        return
    if parsed.region is None or parsed.region not in scope.read:
        raise MemoryScopeError(f"Read access denied for path: {parsed.virtual_path}")


def require_write_access(scope: MemoryScope, parsed: ParsedMemoryPath) -> None:
    """校验调用是否具备写入目标路径的权限（根目录及固定只读区域始终拒绝）。"""
    if parsed.is_root:
        raise MemoryScopeError("Cannot modify the /memories root directory")
    if parsed.region is None or parsed.region not in scope.write:
        raise MemoryScopeError(f"Write access denied for path: {parsed.virtual_path}")


def validate_region_object_type(parsed: ParsedMemoryPath, st: os.stat_result) -> None:
    """校验物理对象类型与所属逻辑区域契约一致（单文件区域禁止目录，目录根禁止普通文件）。"""
    if parsed.region in SINGLE_FILE_REGIONS and not stat.S_ISREG(st.st_mode):
        raise MemoryPathError(
            f"Single-file region {parsed.virtual_path} must target a regular file"
        )
    if (
        parsed.region in DIRECTORY_TREE_REGIONS
        and len(parsed.parts) == 1
        and not stat.S_ISDIR(st.st_mode)
    ):
        raise MemoryPathError(
            f"Directory region {parsed.virtual_path} must target a directory"
        )


def resolve_safe_physical_path(root_dir: Path, parts: tuple[str, ...]) -> Path:
    """逐级校验物理路径组件（拒绝链接/多硬链接别名与逃逸）并返回目标 Path。"""
    current = root_dir
    last_index = len(parts) - 1

    # step 1: 逐级 lstat 校验已存在组件，遇到未创建后缀则拼出完整目标路径
    for idx, part in enumerate(parts):
        current = current / part
        try:
            st = os.lstat(current)
        except FileNotFoundError:
            current = root_dir.joinpath(*parts)
            break
        except NotADirectoryError as exc:
            raise MemoryPathError("Parent path component is not a directory") from exc
        except OSError as exc:
            raise MemoryStorageError("Failed to inspect memory path") from exc

        if is_unsafe_stat(st):
            raise MemoryPathError("Path escapes /memories via symlink, reparse point, or hard link")

        if idx < last_index:
            if not stat.S_ISDIR(st.st_mode):
                raise MemoryPathError("Intermediate path component is not a directory")
        elif not (stat.S_ISREG(st.st_mode) or stat.S_ISDIR(st.st_mode)):
            raise MemoryPathError("Unsupported filesystem object type")

    # step 2: 确认最终绝对路径不越出受控根目录边界
    resolved_root = os.path.abspath(root_dir)
    resolved_target = os.path.abspath(current)
    if resolved_target != resolved_root and not resolved_target.startswith(resolved_root + os.sep):
        raise MemoryPathError("Resolved path escapes memory root directory")

    return current
