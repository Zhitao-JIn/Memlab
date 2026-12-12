"""llm 模块出口（对重实现与错误懒加载，不重复导出 schema / interface）。"""

from __future__ import annotations

from importlib import import_module
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from memlab.llm.anthropic_tool_runner import AnthropicToolRunner
    from memlab.llm.errors import (
        RunnerApiError,
        RunnerBudgetExceededError,
        RunnerError,
        RunnerStoppedError,
    )
    from memlab.llm.fake_llm_runner import FakeLlmRunner

    __dict__: dict[str, object]

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "AnthropicToolRunner": ("memlab.llm.anthropic_tool_runner", "AnthropicToolRunner"),
    "FakeLlmRunner": ("memlab.llm.fake_llm_runner", "FakeLlmRunner"),
    "RunnerApiError": ("memlab.llm.errors", "RunnerApiError"),
    "RunnerBudgetExceededError": ("memlab.llm.errors", "RunnerBudgetExceededError"),
    "RunnerError": ("memlab.llm.errors", "RunnerError"),
    "RunnerStoppedError": ("memlab.llm.errors", "RunnerStoppedError"),
}

__all__ = [
    "AnthropicToolRunner",
    "FakeLlmRunner",
    "RunnerApiError",
    "RunnerBudgetExceededError",
    "RunnerError",
    "RunnerStoppedError",
]


def __getattr__(name: str) -> object:
    """按需懒加载 llm 实现与具名错误并写回模块缓存。"""
    target = _LAZY_EXPORTS.get(name)
    if target is None:
        raise AttributeError(f"module 'memlab.llm' has no attribute {name!r}")
    module_name, attr_name = target
    value: object = getattr(import_module(module_name), attr_name)
    globals()[name] = value
    return value
