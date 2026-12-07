"""memlab.errors 共享错误类与前置契约的回归测试。"""

from __future__ import annotations

from typing import Any, cast

import pytest

from memlab.errors import (
    MemlabError,
    MissingTranscriptError,
    ReadOnlyViolationError,
    RunnerBudgetExceededError,
)


def test_memlab_error_default_and_custom_code() -> None:
    """演示 MemlabError 的默认错误码与自定义错误码用法。"""
    default_err = MemlabError("disk unavailable")
    assert isinstance(default_err, Exception)
    assert default_err.message == "disk unavailable"
    assert default_err.code == "MEMLAB_ERROR"
    assert str(default_err) == "disk unavailable"

    custom_err = MemlabError("parse failed", code="PARSE_FAILURE")
    assert custom_err.message == "parse failed"
    assert custom_err.code == "PARSE_FAILURE"
    assert str(custom_err) == "parse failed"


@pytest.mark.parametrize("bad_message", ["", "   ", "\t\n"])
def test_memlab_error_rejects_blank_message(bad_message: str) -> None:
    """验证 MemlabError 对空白 message 触发前置 assert。"""
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        MemlabError(bad_message)


@pytest.mark.parametrize("bad_message", [123, b"bytes-with-strip"])
def test_memlab_error_rejects_non_string_message(bad_message: object) -> None:
    """验证 MemlabError 对非字符串（含带 .strip() 的 bytes）触发左原子条件 assert。"""
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        MemlabError(cast(Any, bad_message))


@pytest.mark.parametrize("bad_code", [None, b"BYTES_CODE"])
def test_memlab_error_rejects_non_string_code(bad_code: object) -> None:
    """验证 MemlabError 对非字符串 code（含带 .strip() 的 bytes）触发左原子条件 assert。"""
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        MemlabError("valid", code=cast(Any, bad_code))


@pytest.mark.parametrize("bad_code", ["", "   ", "\n"])
def test_memlab_error_rejects_blank_code(bad_code: str) -> None:
    """验证 MemlabError 对空白 code 触发前置 assert。"""
    with pytest.raises(AssertionError, match="code must be a non-empty string"):
        MemlabError("valid message", code=bad_code)


def test_missing_transcript_error_default_and_custom_message() -> None:
    """演示 MissingTranscriptError 的默认消息、错误码与自定义消息。"""
    default_err = MissingTranscriptError()
    assert isinstance(default_err, MemlabError)
    assert default_err.code == "MISSING_TRANSCRIPT"
    assert default_err.message == "ingest_note requires at least one inline transcript"
    assert str(default_err) == "ingest_note requires at least one inline transcript"

    custom_err = MissingTranscriptError("no transcripts supplied")
    assert custom_err.code == "MISSING_TRANSCRIPT"
    assert custom_err.message == "no transcripts supplied"


@pytest.mark.parametrize("bad_message", ["", "  "])
def test_missing_transcript_error_rejects_blank_message(bad_message: str) -> None:
    """验证 MissingTranscriptError 继承父类对空白 message 的前置 assert。"""
    with pytest.raises(AssertionError, match="message must be a non-empty string"):
        MissingTranscriptError(bad_message)


def test_readonly_violation_error_usage_and_attributes() -> None:
    """演示 ReadOnlyViolationError 的正常构造与属性暴露。"""
    err = ReadOnlyViolationError("create")
    assert isinstance(err, MemlabError)
    assert err.code == "READONLY_VIOLATION"
    assert err.command == "create"
    assert err.message == "Write command 'create' is not allowed in readonly mode"
    assert str(err) == err.message


@pytest.mark.parametrize("bad_command", ["", "   ", "\t"])
def test_readonly_violation_error_rejects_blank_command(bad_command: str) -> None:
    """验证 ReadOnlyViolationError 对空白 command 触发前置 assert。"""
    with pytest.raises(AssertionError, match="command must be a non-empty string"):
        ReadOnlyViolationError(bad_command)


@pytest.mark.parametrize("bad_command", [42, b"create"])
def test_readonly_violation_error_rejects_non_string_command(bad_command: object) -> None:
    """验证 ReadOnlyViolationError 对非字符串 command（含 bytes）触发左原子条件 assert。"""
    with pytest.raises(AssertionError, match="command must be a non-empty string"):
        ReadOnlyViolationError(cast(Any, bad_command))


@pytest.mark.parametrize("limit", [1, 16])
def test_runner_budget_exceeded_error_usage_and_boundary(limit: int) -> None:
    """演示 RunnerBudgetExceededError 的正常构造与正整数下界（1）。"""
    err = RunnerBudgetExceededError(limit)
    assert isinstance(err, MemlabError)
    assert err.code == "RUNNER_BUDGET_EXCEEDED"
    assert err.max_iterations == limit
    assert err.message == f"Tool runner exceeded max_iterations={limit}"
    assert str(err) == err.message


@pytest.mark.parametrize("bad_limit", [0, -1, -100])
def test_runner_budget_exceeded_error_rejects_non_positive_limit(bad_limit: int) -> None:
    """验证 RunnerBudgetExceededError 对非正 max_iterations 触发前置 assert。"""
    with pytest.raises(AssertionError, match="max_iterations must be positive"):
        RunnerBudgetExceededError(bad_limit)
