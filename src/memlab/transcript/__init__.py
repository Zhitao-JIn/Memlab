"""transcript 模块出口（对重实现与错误懒加载，不重复导出 schema / interface）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.transcript.errors import (
        TranscriptScopeMismatchError,
        TranscriptStoreError,
        TranscriptTaskNotFoundError,
    )
    from memlab.transcript.sqlite_store import SqliteTranscriptStore

    __dict__: dict[str, object]

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "SqliteTranscriptStore": ("memlab.transcript.sqlite_store", "SqliteTranscriptStore"),
    "TranscriptScopeMismatchError": ("memlab.transcript.errors", "TranscriptScopeMismatchError"),
    "TranscriptStoreError": ("memlab.transcript.errors", "TranscriptStoreError"),
    "TranscriptTaskNotFoundError": ("memlab.transcript.errors", "TranscriptTaskNotFoundError"),
}

__all__ = [
    "SqliteTranscriptStore",
    "TranscriptScopeMismatchError",
    "TranscriptStoreError",
    "TranscriptTaskNotFoundError",
]


def __getattr__(name: str) -> object:
    """按需懒加载 transcript 具名错误并写回模块缓存。"""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module 'memlab.transcript' has no attribute {name!r}")
    module_name, attr_name = target
    value: object = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value
