"""memlab.llm 公开出口、具名错误、AnthropicToolRunner 与 FakeLlmRunner 测试。"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Any, cast

import httpx2
import pytest
from anthropic import Anthropic
from anthropic.tools import BetaAbstractMemoryTool
from anthropic.types.beta import (
    BetaMemoryTool20250818Command,
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)

import memlab.llm as llm_pkg
from memlab.llm import (
    AnthropicToolRunner,
    FakeLlmRunner,
    RunnerApiError,
    RunnerBudgetExceededError,
    RunnerError,
    RunnerStoppedError,
)
from memlab.llm.interface import LlmRunnerProtocol
from memlab.llm.schemas import RunnerOutput, RunnerUsage


class _RecordingMemoryTool(BetaAbstractMemoryTool):
    """记录所有收到命令的测试用记忆工具。"""

    def __init__(self, *, fail_on_command: str | None = None) -> None:
        super().__init__()
        self.recorded_commands: list[BetaMemoryTool20250818Command] = []
        self._fail_on_command = fail_on_command

    def _record_and_maybe_fail(self, command: BetaMemoryTool20250818Command) -> None:
        self.recorded_commands.append(command)
        if self._fail_on_command is not None and command.command == self._fail_on_command:
            raise RuntimeError(f"simulated failure on {command.command}")

    def view(self, command: BetaMemoryTool20250818ViewCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"viewed:{command.path}"

    def create(self, command: BetaMemoryTool20250818CreateCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"created:{command.path}"

    def str_replace(self, command: BetaMemoryTool20250818StrReplaceCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"replaced:{command.path}"

    def insert(self, command: BetaMemoryTool20250818InsertCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"inserted:{command.path}"

    def delete(self, command: BetaMemoryTool20250818DeleteCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"deleted:{command.path}"

    def rename(self, command: BetaMemoryTool20250818RenameCommand) -> str:
        self._record_and_maybe_fail(command)
        return f"renamed:{command.old_path}->{command.new_path}"


def _make_message_payload(
    *,
    msg_id: str,
    model: str,
    stop_reason: str | None,
    content: list[dict[str, Any]],
    input_tokens: int,
    output_tokens: int,
) -> dict[str, Any]:
    """构造符合 Anthropic BetaMessages API 格式的 JSON 响应载荷。"""
    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "model": model,
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "content": content,
        "usage": {
            "input_tokens": input_tokens,
            "output_tokens": output_tokens,
        },
    }


def _make_client(
    handler: Callable[[httpx2.Request], httpx2.Response],
) -> Anthropic:
    """使用 httpx2.MockTransport 构造离线同步 Anthropic 客户端（零重试）。"""
    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    return Anthropic(api_key="test-placeholder-key", http_client=http_client, max_retries=0)


def test_llm_package_lazy_exports_and_missing_attribute() -> None:
    """验证 memlab.llm 懒加载出口缓存行为及未知属性抛出 AttributeError。"""
    assert set(llm_pkg.__all__) == {
        "AnthropicToolRunner",
        "FakeLlmRunner",
        "RunnerApiError",
        "RunnerBudgetExceededError",
        "RunnerError",
        "RunnerStoppedError",
    }
    assert llm_pkg.AnthropicToolRunner is AnthropicToolRunner
    assert llm_pkg.FakeLlmRunner is FakeLlmRunner
    assert llm_pkg.RunnerError is RunnerError
    assert llm_pkg.RunnerBudgetExceededError is RunnerBudgetExceededError
    assert llm_pkg.RunnerStoppedError is RunnerStoppedError
    assert llm_pkg.RunnerApiError is RunnerApiError
    assert "AnthropicToolRunner" in llm_pkg.__dict__

    with pytest.raises(AttributeError, match="no attribute 'NotExported'"):
        _ = llm_pkg.NotExported


@pytest.mark.parametrize("limit", [1, 16])
def test_runner_errors_contracts_and_boundaries(limit: int) -> None:
    """验证 RunnerError 系列具名错误的属性、错误码、继承关系与前置 assert。"""
    usage = RunnerUsage(
        model="claude-test",
        iterations=1,
        input_tokens=10,
        output_tokens=5,
        elapsed_ms=12,
    )
    base_err = RunnerError("runner failed", usage=usage)
    assert isinstance(base_err, Exception)
    assert base_err.code == "RUNNER_ERROR"
    assert base_err.usage == usage

    budget_err = RunnerBudgetExceededError(limit, usage=usage)
    assert isinstance(budget_err, RunnerError)
    assert budget_err.code == "RUNNER_BUDGET_EXCEEDED"
    assert budget_err.max_iterations == limit
    assert budget_err.usage == usage
    assert budget_err.message == f"Tool runner exceeded max_iterations={limit}"

    stopped_err = RunnerStoppedError("refusal", usage=usage)
    assert isinstance(stopped_err, RunnerError)
    assert stopped_err.code == "RUNNER_STOPPED"
    assert stopped_err.stop_reason == "refusal"
    assert stopped_err.usage == usage

    stopped_none = RunnerStoppedError(None, usage=usage)
    assert stopped_none.stop_reason is None
    assert "None" in stopped_none.message

    api_err = RunnerApiError("network timeout", usage=usage)
    assert isinstance(api_err, RunnerError)
    assert api_err.code == "RUNNER_API_ERROR"
    assert api_err.usage == usage

    for bad_limit in (0, -1, -100, True):
        with pytest.raises(AssertionError):
            RunnerBudgetExceededError(cast(Any, bad_limit), usage=usage)


def test_anthropic_runner_init_and_run_preconditions() -> None:
    """验证 AnthropicToolRunner 构造与 run() 的前置 assert。"""
    client = _make_client(lambda _req: httpx2.Response(200, json={}))
    with pytest.raises(AssertionError, match="client must be an Anthropic instance"):
        AnthropicToolRunner(cast(Any, object()), "claude-test", 1024, 3)
    with pytest.raises(AssertionError, match="model must be a non-empty string"):
        AnthropicToolRunner(client, "   ", 1024, 3)
    for bad_int in (0, -1, True):
        with pytest.raises(AssertionError, match="max_tokens must be a positive int"):
            AnthropicToolRunner(client, "claude-test", cast(Any, bad_int), 3)
        with pytest.raises(AssertionError, match="max_iterations must be a positive int"):
            AnthropicToolRunner(client, "claude-test", 1024, cast(Any, bad_int))

    runner = AnthropicToolRunner(client, "claude-test", 1024, 3)
    tool = _RecordingMemoryTool()
    with pytest.raises(AssertionError, match="system_prompt must be a non-empty string"):
        runner.run("   ", "hello", tool)
    with pytest.raises(AssertionError, match="user_content must be a non-empty string"):
        runner.run("sys", "", tool)
    with pytest.raises(AssertionError, match="memory_tool must be a BetaAbstractMemoryTool"):
        runner.run("sys", "hello", cast(Any, object()))


@pytest.mark.parametrize("stop_reason", ["end_turn", "stop_sequence"])
def test_anthropic_runner_success_and_text_concatenation(stop_reason: str) -> None:
    """验证正常停止原因（end_turn / stop_sequence）、参数转发、多文本块拼接与无文本输出。"""
    captured_requests: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content.decode("utf-8"))
        captured_requests.append(body)
        if len(captured_requests) == 1:
            content: list[dict[str, Any]] = [
                {"type": "text", "text": "part-1 "},
                {"type": "text", "text": "part-2"},
            ]
        else:
            content = []
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id=f"msg-{len(captured_requests)}",
                model="claude-sonnet-actual",
                stop_reason=stop_reason,
                content=content,
                input_tokens=15,
                output_tokens=7,
            ),
        )

    runner: LlmRunnerProtocol = AnthropicToolRunner(
        _make_client(handler),
        model="claude-sonnet-requested",
        max_tokens=512,
        max_iterations=4,
    )
    tool = _RecordingMemoryTool()

    # step 1: 第一次调用包含多个文本块
    out1 = runner.run("system-A", "user-A", tool)
    assert out1.final_text == "part-1 part-2"
    assert out1.usage.model == "claude-sonnet-actual"
    assert out1.usage.iterations == 1
    assert out1.usage.input_tokens == 15
    assert out1.usage.output_tokens == 7
    assert out1.usage.elapsed_ms >= 0

    # step 2: 第二次调用无文本块，且确认对话与用量完全独立
    out2 = runner.run("system-B", "user-B", tool)
    assert out2.final_text == ""
    assert out2.usage.iterations == 1
    assert out2.usage.input_tokens == 15
    assert out2.usage.output_tokens == 7

    assert len(captured_requests) == 2
    assert captured_requests[0]["model"] == "claude-sonnet-requested"
    assert captured_requests[0]["max_tokens"] == 512
    assert captured_requests[0]["system"] == "system-A"
    assert captured_requests[0]["messages"] == [{"role": "user", "content": "user-A"}]
    assert captured_requests[1]["system"] == "system-B"
    assert captured_requests[1]["messages"] == [{"role": "user", "content": "user-B"}]


def test_anthropic_runner_multi_turn_tool_dispatch_and_usage_accumulation() -> None:
    """验证真实 SDK 工具命令分派、多轮累计用量及达到上限轮正常结束的场景。"""
    turn = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal turn
        turn += 1
        if turn == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-1",
                    model="claude-sonnet-1",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/index.md"},
                        }
                    ],
                    input_tokens=100,
                    output_tokens=20,
                ),
            )
        if turn == 2:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-2",
                    model="claude-sonnet-2",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_2",
                            "name": "memory",
                            "input": {
                                "command": "create",
                                "path": "/memories/notes/a.md",
                                "file_text": "hello",
                            },
                        }
                    ],
                    input_tokens=150,
                    output_tokens=30,
                ),
            )
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id="msg-3",
                model="claude-sonnet-3",
                stop_reason="end_turn",
                content=[{"type": "text", "text": "all done"}],
                input_tokens=200,
                output_tokens=40,
            ),
        )

    runner = AnthropicToolRunner(
        _make_client(handler),
        model="claude-sonnet-req",
        max_tokens=1024,
        max_iterations=3,
    )
    tool = _RecordingMemoryTool()
    output = runner.run("sys", "go", tool)

    assert output.final_text == "all done"
    assert output.usage.model == "claude-sonnet-3"
    assert output.usage.iterations == 3
    assert output.usage.input_tokens == 450
    assert output.usage.output_tokens == 90
    assert len(tool.recorded_commands) == 2
    assert isinstance(tool.recorded_commands[0], BetaMemoryTool20250818ViewCommand)
    assert tool.recorded_commands[0].path == "/memories/index.md"
    assert isinstance(tool.recorded_commands[1], BetaMemoryTool20250818CreateCommand)
    assert tool.recorded_commands[1].path == "/memories/notes/a.md"


def test_anthropic_runner_budget_exceeded_at_max_iterations() -> None:
    """验证达到 max_iterations 且最后响应仍为 tool_use 时抛出 RunnerBudgetExceededError。"""
    call_count = 0

    def handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal call_count
        call_count += 1
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id=f"msg-{call_count}",
                model="claude-budget",
                stop_reason="tool_use",
                content=[
                    {
                        "type": "tool_use",
                        "id": f"toolu_{call_count}",
                        "name": "memory",
                        "input": {"command": "view", "path": "/memories/index.md"},
                    }
                ],
                input_tokens=50,
                output_tokens=10,
            ),
        )

    runner = AnthropicToolRunner(
        _make_client(handler),
        model="claude-req",
        max_tokens=512,
        max_iterations=2,
    )
    tool = _RecordingMemoryTool()
    with pytest.raises(RunnerBudgetExceededError) as exc_info:
        runner.run("sys", "loop", tool)

    err = exc_info.value
    assert err.max_iterations == 2
    assert err.code == "RUNNER_BUDGET_EXCEEDED"
    assert err.usage.model == "claude-budget"
    assert err.usage.iterations == 2
    assert err.usage.input_tokens == 100
    assert err.usage.output_tokens == 20


@pytest.mark.parametrize("stop_reason", ["max_tokens", "refusal", None])
def test_anthropic_runner_unexpected_stop_reason(stop_reason: str | None) -> None:
    """验证非 end_turn / stop_sequence 停止原因抛出 RunnerStoppedError 并保留累计用量。"""

    def handler(_request: httpx2.Request) -> httpx2.Response:
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id="msg-stop",
                model="claude-stopped",
                stop_reason=stop_reason,
                content=[{"type": "text", "text": "partial"}],
                input_tokens=30,
                output_tokens=12,
            ),
        )

    runner = AnthropicToolRunner(
        _make_client(handler),
        model="claude-req",
        max_tokens=256,
        max_iterations=3,
    )
    with pytest.raises(RunnerStoppedError) as exc_info:
        runner.run("sys", "user", _RecordingMemoryTool())

    err = exc_info.value
    assert err.stop_reason == stop_reason
    assert err.code == "RUNNER_STOPPED"
    assert err.usage.model == "claude-stopped"
    assert err.usage.iterations == 1
    assert err.usage.input_tokens == 30
    assert err.usage.output_tokens == 12


def test_anthropic_runner_api_error_on_first_turn_and_mid_loop() -> None:
    """验证首轮传输失败与中途 HTTP 500 均转为 RunnerApiError，保留因果链与已消耗用量。"""

    # step 1: 首轮直接网络异常，轮次与 token 为 0，model 取注入值
    def connect_error_handler(request: httpx2.Request) -> httpx2.Response:
        raise httpx2.ConnectError("connection refused", request=request)

    first_turn_runner = AnthropicToolRunner(
        _make_client(connect_error_handler),
        model="claude-initial",
        max_tokens=256,
        max_iterations=3,
    )
    with pytest.raises(RunnerApiError) as first_exc:
        first_turn_runner.run("sys", "user", _RecordingMemoryTool())

    assert first_exc.value.__cause__ is not None
    assert first_exc.value.usage.model == "claude-initial"
    assert first_exc.value.usage.iterations == 0
    assert first_exc.value.usage.input_tokens == 0
    assert first_exc.value.usage.output_tokens == 0
    assert first_exc.value.usage.elapsed_ms >= 0

    # step 2: 第 1 轮成功，第 2 轮 HTTP 500，保留第 1 轮累计用量
    turn = 0

    def mid_fail_handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal turn
        turn += 1
        if turn == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-1",
                    model="claude-mid",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/index.md"},
                        }
                    ],
                    input_tokens=40,
                    output_tokens=15,
                ),
            )
        return httpx2.Response(
            500,
            json={"type": "error", "error": {"type": "api_error", "message": "server boom"}},
        )

    mid_runner = AnthropicToolRunner(
        _make_client(mid_fail_handler),
        model="claude-req",
        max_tokens=256,
        max_iterations=3,
    )
    with pytest.raises(RunnerApiError) as mid_exc:
        mid_runner.run("sys", "user", _RecordingMemoryTool())

    assert mid_exc.value.__cause__ is not None
    assert mid_exc.value.usage.model == "claude-mid"
    assert mid_exc.value.usage.iterations == 1
    assert mid_exc.value.usage.input_tokens == 40
    assert mid_exc.value.usage.output_tokens == 15


def test_anthropic_runner_invalid_json_mid_loop_raises_api_error() -> None:
    """验证中途收到 HTTP 200 但响应体为无效 JSON 时转为 RunnerApiError 并保留用量与因果链。"""
    turn = 0

    def invalid_json_handler(_request: httpx2.Request) -> httpx2.Response:
        nonlocal turn
        turn += 1
        if turn == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-1",
                    model="claude-json-mid",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/index.md"},
                        }
                    ],
                    input_tokens=25,
                    output_tokens=10,
                ),
            )
        return httpx2.Response(
            200,
            headers={"content-type": "application/json"},
            content=b"{not-valid-json",
        )

    runner = AnthropicToolRunner(
        _make_client(invalid_json_handler),
        model="claude-req",
        max_tokens=256,
        max_iterations=3,
    )
    with pytest.raises(RunnerApiError) as exc_info:
        runner.run("sys", "user", _RecordingMemoryTool())

    assert exc_info.value.__cause__ is not None
    assert isinstance(exc_info.value.__cause__, ValueError)
    assert exc_info.value.usage.model == "claude-json-mid"
    assert exc_info.value.usage.iterations == 1
    assert exc_info.value.usage.input_tokens == 25
    assert exc_info.value.usage.output_tokens == 10
    assert exc_info.value.usage.elapsed_ms >= 0


def test_fake_llm_runner_command_replay_repeat_and_errors() -> None:
    """验证 FakeLlmRunner 的命令顺序重放、重复调用、工具抛错中止及三类错误工厂。"""
    cmd1 = BetaMemoryTool20250818ViewCommand(command="view", path="/memories/index.md")
    cmd2 = BetaMemoryTool20250818CreateCommand(
        command="create",
        path="/memories/notes/n1.md",
        file_text="note",
    )
    preset_usage = RunnerUsage(
        model="fake-model",
        iterations=2,
        input_tokens=20,
        output_tokens=10,
        elapsed_ms=5,
    )
    preset_output = RunnerOutput(final_text="fake done", usage=preset_usage)

    # step 1: 正常脚本可重复调用且每次从第一条命令开始
    fake_ok: LlmRunnerProtocol = FakeLlmRunner([cmd1, cmd2], preset_output)
    tool1 = _RecordingMemoryTool()
    tool2 = _RecordingMemoryTool()
    assert fake_ok.run("sys", "u1", tool1) == preset_output
    assert fake_ok.run("sys", "u2", tool2) == preset_output
    assert tool1.recorded_commands == [cmd1, cmd2]
    assert tool2.recorded_commands == [cmd1, cmd2]

    # step 2: 工具执行抛普通异常时继续执行后续命令并返回预设输出
    failing_tool = _RecordingMemoryTool(fail_on_command="view")
    assert fake_ok.run("sys", "u3", failing_tool) == preset_output
    assert failing_tool.recorded_commands == [cmd1, cmd2]

    # step 3: 错误工厂覆盖三类具名错误
    factories: tuple[Callable[[], RunnerError], ...] = (
        lambda: RunnerBudgetExceededError(2, usage=preset_usage),
        lambda: RunnerStoppedError("max_tokens", usage=preset_usage),
        lambda: RunnerApiError("simulated api failure", usage=preset_usage),
    )
    expected_types = (RunnerBudgetExceededError, RunnerStoppedError, RunnerApiError)
    for factory, expected_type in zip(factories, expected_types, strict=True):
        err_runner = FakeLlmRunner([cmd1], factory)
        tool = _RecordingMemoryTool()
        with pytest.raises(expected_type) as exc_info:
            err_runner.run("sys", "u", tool)
        assert isinstance(exc_info.value, RunnerError)
        assert exc_info.value.usage == preset_usage
        assert tool.recorded_commands == [cmd1]


def _make_contract_runner(
    impl_kind: str,
    *,
    fail_outcome: bool = False,
) -> LlmRunnerProtocol:
    """按参数化类型构造满足 LlmRunnerProtocol 的真实或 Fake runner。"""
    cmd1 = BetaMemoryTool20250818ViewCommand(command="view", path="/memories/index.md")
    cmd2 = BetaMemoryTool20250818CreateCommand(
        command="create",
        path="/memories/notes/n1.md",
        file_text="note",
    )
    usage = RunnerUsage(
        model="claude-contract",
        iterations=3,
        input_tokens=30,
        output_tokens=15,
        elapsed_ms=5,
    )
    if impl_kind == "fake":
        if fail_outcome:
            return FakeLlmRunner(
                [cmd1, cmd2],
                lambda: RunnerStoppedError("max_tokens", usage=usage),
            )
        return FakeLlmRunner([cmd1, cmd2], RunnerOutput(final_text="contract ok", usage=usage))

    def ok_handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content.decode("utf-8"))
        messages = body["messages"]
        if len(messages) == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-1",
                    model="claude-contract",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/index.md"},
                        }
                    ],
                    input_tokens=10,
                    output_tokens=5,
                ),
            )
        if len(messages) == 3:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-2",
                    model="claude-contract",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_2",
                            "name": "memory",
                            "input": {
                                "command": "create",
                                "path": "/memories/notes/n1.md",
                                "file_text": "note",
                            },
                        }
                    ],
                    input_tokens=10,
                    output_tokens=5,
                ),
            )
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id="msg-3",
                model="claude-contract",
                stop_reason="end_turn",
                content=[{"type": "text", "text": "contract ok"}],
                input_tokens=10,
                output_tokens=5,
            ),
        )

    def fail_handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content.decode("utf-8"))
        messages = body["messages"]
        if len(messages) == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-fail-1",
                    model="claude-contract",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_1",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/index.md"},
                        }
                    ],
                    input_tokens=10,
                    output_tokens=5,
                ),
            )
        if len(messages) == 3:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-fail-2",
                    model="claude-contract",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_2",
                            "name": "memory",
                            "input": {
                                "command": "create",
                                "path": "/memories/notes/n1.md",
                                "file_text": "note",
                            },
                        }
                    ],
                    input_tokens=10,
                    output_tokens=5,
                ),
            )
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id="msg-fail-3",
                model="claude-contract",
                stop_reason="max_tokens",
                content=[{"type": "text", "text": "partial"}],
                input_tokens=10,
                output_tokens=5,
            ),
        )

    return AnthropicToolRunner(
        _make_client(fail_handler if fail_outcome else ok_handler),
        model="claude-contract",
        max_tokens=256,
        max_iterations=5,
    )


@pytest.mark.parametrize("impl_kind", ["anthropic", "fake"])
def test_llm_runner_protocol_shared_contract(impl_kind: str) -> None:
    """参数化契约测试：两实现共用前置、成功、重复调用、工具异常继续与失败场景。"""
    cmd1 = BetaMemoryTool20250818ViewCommand(command="view", path="/memories/index.md")
    cmd2 = BetaMemoryTool20250818CreateCommand(
        command="create",
        path="/memories/notes/n1.md",
        file_text="note",
    )

    runner = _make_contract_runner(impl_kind)

    # step 1: 前置条件校验
    with pytest.raises(AssertionError, match="system_prompt must be a non-empty string"):
        runner.run("", "user", _RecordingMemoryTool())
    with pytest.raises(AssertionError, match="user_content must be a non-empty string"):
        runner.run("sys", "  ", _RecordingMemoryTool())
    with pytest.raises(AssertionError, match="memory_tool must be a BetaAbstractMemoryTool"):
        runner.run("sys", "user", cast(Any, object()))

    # step 2: 正常执行与重复调用使用各自传入的工具
    tool_a = _RecordingMemoryTool()
    tool_b = _RecordingMemoryTool()
    out_a = runner.run("sys", "u1", tool_a)
    out_b = runner.run("sys", "u2", tool_b)
    assert out_a.final_text == "contract ok"
    assert out_b.final_text == "contract ok"
    assert isinstance(out_a.usage, RunnerUsage)
    assert tool_a.recorded_commands == [cmd1, cmd2]
    assert tool_b.recorded_commands == [cmd1, cmd2]

    # step 3: 首条工具命令抛普通异常后仍继续执行第二条命令并返回 RunnerOutput
    failing_tool = _RecordingMemoryTool(fail_on_command="view")
    out_after_err = runner.run("sys", "u3", failing_tool)
    assert out_after_err.final_text == "contract ok"
    assert failing_tool.recorded_commands == [cmd1, cmd2]

    # step 4: 共同失败路径：首条命令抛错后继续执行第二条命令，再抛出同类具名错误并带累计用量
    failing_runner = _make_contract_runner(impl_kind, fail_outcome=True)
    failing_tool_on_err = _RecordingMemoryTool(fail_on_command="view")
    with pytest.raises(RunnerStoppedError) as exc_info:
        failing_runner.run("sys", "u4", failing_tool_on_err)
    assert isinstance(exc_info.value, RunnerError)
    assert exc_info.value.stop_reason == "max_tokens"
    assert failing_tool_on_err.recorded_commands == [cmd1, cmd2]
    assert isinstance(exc_info.value.usage, RunnerUsage)
    assert exc_info.value.usage.iterations == 3
    assert exc_info.value.usage.input_tokens == 30
    assert exc_info.value.usage.output_tokens == 15


def test_anthropic_runner_forwards_tool_error_as_is_error_true() -> None:
    """验证真实 SDK 在记忆工具抛异常后将 is_error: true 发往下一轮请求并继续完成。"""
    seen_requests: list[dict[str, Any]] = []

    def handler(request: httpx2.Request) -> httpx2.Response:
        body = json.loads(request.content.decode("utf-8"))
        seen_requests.append(body)
        if len(seen_requests) == 1:
            return httpx2.Response(
                200,
                json=_make_message_payload(
                    msg_id="msg-1",
                    model="claude-err",
                    stop_reason="tool_use",
                    content=[
                        {
                            "type": "tool_use",
                            "id": "toolu_err",
                            "name": "memory",
                            "input": {"command": "view", "path": "/memories/missing.md"},
                        }
                    ],
                    input_tokens=15,
                    output_tokens=6,
                ),
            )
        return httpx2.Response(
            200,
            json=_make_message_payload(
                msg_id="msg-2",
                model="claude-err",
                stop_reason="end_turn",
                content=[{"type": "text", "text": "recovered after tool error"}],
                input_tokens=20,
                output_tokens=8,
            ),
        )

    runner = AnthropicToolRunner(
        _make_client(handler),
        model="claude-err",
        max_tokens=256,
        max_iterations=3,
    )
    tool = _RecordingMemoryTool(fail_on_command="view")
    output = runner.run("sys", "user", tool)
    assert output.final_text == "recovered after tool error"
    assert output.usage.iterations == 2
    assert len(seen_requests) == 2

    tool_result_msg = seen_requests[1]["messages"][-1]
    assert tool_result_msg["role"] == "user"
    tool_result_block = tool_result_msg["content"][0]
    assert tool_result_block["type"] == "tool_result"
    assert tool_result_block["tool_use_id"] == "toolu_err"
    assert tool_result_block["is_error"] is True
