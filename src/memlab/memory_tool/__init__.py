"""memory_tool 模块出口（对工具实现与具名错误懒加载，不重复导出 schemas）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.memory_tool.errors import (
        MemoryCommandError,
        MemoryPathError,
        MemoryScopeError,
        MemoryStorageError,
        MemoryToolError,
    )
    from memlab.memory_tool.scoped_memory_tool import ScopedMemoryTool

    __dict__: dict[str, object]

__all__ = [
    "MemoryCommandError",
    "MemoryPathError",
    "MemoryScopeError",
    "MemoryStorageError",
    "MemoryToolError",
    "ScopedMemoryTool",
]


def __getattr__(name: str) -> object:
    """按需懒加载记忆工具实现与具名错误并写回模块缓存。"""
    if name == "ScopedMemoryTool":
        value: object = import_module("memlab.memory_tool.scoped_memory_tool").ScopedMemoryTool
    elif name in {
        "MemoryCommandError",
        "MemoryPathError",
        "MemoryScopeError",
        "MemoryStorageError",
        "MemoryToolError",
    }:
        value = getattr(import_module("memlab.memory_tool.errors"), name)
    else:
        raise AttributeError(f"module 'memlab.memory_tool' has no attribute {name!r}")
    globals()[name] = value
    return value
