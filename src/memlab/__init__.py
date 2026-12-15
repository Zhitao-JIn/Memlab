"""memlab 包根出口（仅声明包边界并按需懒加载 AssemblyError）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.errors import AssemblyError

    __dict__: dict[str, object]

__all__ = ["AssemblyError"]


def __getattr__(name: str) -> object:
    """按需懒加载根出口错误并写回模块缓存。"""
    if name not in __all__:
        raise AttributeError(f"module 'memlab' has no attribute {name!r}")
    value: object = getattr(import_module("memlab.errors"), name)
    globals()[name] = value
    return value
