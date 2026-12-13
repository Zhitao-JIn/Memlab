"""各模块自有具名错误基类（直接继承 Exception）与前置契约的回归测试。"""

from __future__ import annotations

from typing import Any, cast

import pytest

from memlab.llm import (
    RunnerApiError,
    RunnerBudgetExceededError,
    RunnerError,
    RunnerStoppedError,
)
from memlab.llm.schemas import RunnerUsage
from memlab.prompts import PromptError, PromptNotFoundError, PromptRenderError
from memlab.trace import TraceError, TraceReadError, TraceWriteError
from memlab.transcript import (
    TranscriptScopeMismatchError,
    TranscriptStoreError,
    TranscriptTaskNotFoundError,
)


def test_module_error_roots_inherit_exception_directly() -> None:
    """验证四个模块的错误基类直接继承 Exception 且保留 message 与 code。"""
    usage = RunnerUsage(
        model="claude-test",
        iterations=1,
        input_tokens=1,
        output_tokens=1,
        elapsed_ms=1,
    )
    runner_err = RunnerError("runner boom", usage=usage)
    transcript_err = TranscriptStoreError("transcript boom")
    trace_err = TraceError("trace boom")
    prompt_err = PromptError("prompt boom")

    assert RunnerError.__bases__ == (Exception,)
    assert TranscriptStoreError.__bases__ == (Exception,)
    assert TraceError.__bases__ == (Exception,)
    assert PromptError.__bases__ == (Exception,)

    assert runner_err.message == "runner boom"
    assert runner_err.code == "RUNNER_ERROR"
    assert str(runner_err) == "runner boom"

    assert transcript_err.message == "transcript boom"
    assert transcript_err.code == "TRANSCRIPT_STORE_ERROR"
    assert str(transcript_err) == "transcript boom"

    assert trace_err.message == "trace boom"
    assert trace_err.code == "TRACE_ERROR"
    assert str(trace_err) == "trace boom"

    assert prompt_err.message == "prompt boom"
    assert prompt_err.code == "PROMPT_ERROR"
    assert str(prompt_err) == "prompt boom"


def test_module_error_subclasses_inherit_respective_roots() -> None:
    """验证各模块具名子类均可通过各自模块错误根捕获。"""
    usage = RunnerUsage(
        model="claude-test",
        iterations=1,
        input_tokens=1,
        output_tokens=1,
        elapsed_ms=1,
    )
    assert issubclass(RunnerBudgetExceededError, RunnerError)
    assert issubclass(RunnerStoppedError, RunnerError)
    assert issubclass(RunnerApiError, RunnerError)
    assert isinstance(RunnerApiError("api", usage=usage), RunnerError)

    assert issubclass(TranscriptTaskNotFoundError, TranscriptStoreError)
    assert issubclass(TranscriptScopeMismatchError, TranscriptStoreError)

    assert issubclass(TraceWriteError, TraceError)
    assert issubclass(TraceReadError, TraceError)

    assert issubclass(PromptNotFoundError, PromptError)
    assert issubclass(PromptRenderError, PromptError)


@pytest.mark.parametrize("bad_message", ["", "   ", "\t\n", 123, b"bytes-with-strip"])
def test_error_roots_reject_invalid_message(bad_message: object) -> None:
    """验证各模块错误根对空白或非字符串 message 触发前置 assert。"""
    usage = RunnerUsage(
        model="claude-test",
        iterations=0,
        input_tokens=0,
        output_tokens=0,
        elapsed_ms=0,
    )
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        RunnerError(cast(Any, bad_message), usage=usage)
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        TranscriptStoreError(cast(Any, bad_message))
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        TraceError(cast(Any, bad_message))
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        PromptError(cast(Any, bad_message))


@pytest.mark.parametrize("bad_code", ["", "   ", "\n", None, b"BYTES_CODE"])
def test_error_roots_reject_invalid_code(bad_code: object) -> None:
    """验证各模块错误根对空白或非字符串 code 触发前置 assert。"""
    usage = RunnerUsage(
        model="claude-test",
        iterations=0,
        input_tokens=0,
        output_tokens=0,
        elapsed_ms=0,
    )
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        RunnerError("valid", usage=usage, code=cast(Any, bad_code))
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        TranscriptStoreError("valid", code=cast(Any, bad_code))
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        TraceError("valid", code=cast(Any, bad_code))
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        PromptError("valid", code=cast(Any, bad_code))
