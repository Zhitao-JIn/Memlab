"""trace 模块出口（对重实现与错误懒加载，不重复导出 schemas / interface）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.trace.errors import TraceError, TraceReadError, TraceWriteError
    from memlab.trace.jsonl_ledger import JsonlTraceLedger

    __dict__: dict[str, object]

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "JsonlTraceLedger": ("memlab.trace.jsonl_ledger", "JsonlTraceLedger"),
    "TraceError": ("memlab.trace.errors", "TraceError"),
    "TraceReadError": ("memlab.trace.errors", "TraceReadError"),
    "TraceWriteError": ("memlab.trace.errors", "TraceWriteError"),
}

__all__ = ["JsonlTraceLedger", "TraceError", "TraceReadError", "TraceWriteError"]


def __getattr__(name: str) -> object:
    """按需懒加载 trace 具体实现与具名错误并写回模块缓存。"""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module 'memlab.trace' has no attribute {name!r}")
    module_name, attr_name = target
    value: object = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value
