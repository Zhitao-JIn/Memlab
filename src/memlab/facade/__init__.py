"""facade 模块出口（对具名错误懒加载，不重复导出 schemas / interface）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.facade.errors import (
        FacadeError,
        FacadeInvalidFieldError,
        FacadeNotImplementedError,
        FacadeTaskNotFoundError,
        FacadeWriteError,
    )

    __dict__: dict[str, object]

__all__ = [
    "FacadeError",
    "FacadeInvalidFieldError",
    "FacadeNotImplementedError",
    "FacadeTaskNotFoundError",
    "FacadeWriteError",
]


def __getattr__(name: str) -> object:
    """按需懒加载 facade 具名错误并写回模块缓存。"""
    if name not in __all__:
        raise AttributeError(f"module 'memlab.facade' has no attribute {name!r}")
    value: object = getattr(import_module("memlab.facade.errors"), name)
    globals()[name] = value
    return value
