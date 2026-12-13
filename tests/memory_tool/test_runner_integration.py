"""ScopedMemoryTool 与 AnthropicToolRunner / FakeLlmRunner 离线集成测试。"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any
from uuid import UUID

import httpx2
from anthropic import Anthropic
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
)

from memlab.llm import AnthropicToolRunner, FakeLlmRunner
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.memory_tool import ScopedMemoryTool
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope, MemoryViewRecord


def _make_message_payload(
    *,
    msg_id: str,
    stop_reason: str,
    content: list[dict[str, Any]],
) -> dict[str, Any]:
    """构造离线 Anthropic BetaMessage 响应载荷。"""
    return {
        "id": msg_id,
        "type": "message",
        "role": "assistant",
        "model": "claude-test",
        "stop_reason": stop_reason,
        "stop_sequence": None,
        "content": content,
        "usage": {"input_tokens": 10, "output_tokens": 5},
    }


def test_anthropic_runner_continues_after_scoped_tool_rejection(tmp_path: Path) -> None:
    """验证真实 SDK 循环在工具拒绝越界写后收到 is_error=true 并继续完成合法写入。"""
    scope = MemoryScope(
        read=frozenset({MemoryRegion.STATE, MemoryRegion.TRANSCRIPT}),
        write=frozenset({MemoryRegion.STATE}),
    )
    task_id = UUID("aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa")
    tool = ScopedMemoryTool(
        tmp_path,
        scope,
        transcript=(MemoryViewRecord(task_id=task_id, seq=0, text="user asked"),),
    )

    captured_requests: list[dict[str, Any]] = []
    responses = [
        _make_message_payload(
            msg_id="msg_1",
            stop_reason="tool_use",
            content=[
                {
                    "type": "tool_use",
                    "id": "toolu_1",
                    "name": "memory",
                    "input": {
                        "command": "create",
                        "path": "/memories/index.md",
                        "file_text": "forbidden",
                    },
                }
            ],
        ),
        _make_message_payload(
            msg_id="msg_2",
            stop_reason="tool_use",
            content=[
                {
                    "type": "tool_use",
                    "id": "toolu_2",
                    "name": "memory",
                    "input": {
                        "command": "create",
                        "path": "/memories/state.md",
                        "file_text": "updated state",
                    },
                }
            ],
        ),
        _make_message_payload(
            msg_id="msg_3",
            stop_reason="end_turn",
            content=[{"type": "text", "text": "state updated"}],
        ),
    ]

    def handler(request: httpx2.Request) -> httpx2.Response:
        captured_requests.append(json.loads(request.content.decode("utf-8")))
        payload = responses[len(captured_requests) - 1]
        return httpx2.Response(200, json=payload)

    http_client = httpx2.Client(transport=httpx2.MockTransport(handler))
    client = Anthropic(api_key="test-placeholder-key", http_client=http_client, max_retries=0)
    runner = AnthropicToolRunner(
        client=client, model="claude-test", max_tokens=256, max_iterations=4
    )

    output = runner.run("system prompt", "update state", tool)
    assert output.final_text == "state updated"
    assert output.usage.iterations == 3
    assert not (tmp_path / "index.md").exists()
    assert (tmp_path / "state.md").read_text(encoding="utf-8") == "updated state"

    # step 1: 校验第 2 轮请求中的 tool_result 为 is_error: True
    req2_last_msg = captured_requests[1]["messages"][-1]["content"][0]
    assert req2_last_msg["type"] == "tool_result"
    assert req2_last_msg["is_error"] is True

    # step 2: 校验第 3 轮请求中的 tool_result 正常成功
    req3_last_msg = captured_requests[2]["messages"][-1]["content"][0]
    assert req3_last_msg["type"] == "tool_result"
    assert not req3_last_msg.get("is_error")


def test_fake_runner_continues_after_scoped_tool_error(tmp_path: Path) -> None:
    """验证 FakeLlmRunner 在 ScopedMemoryTool 抛出具名错误后继续执行后续命令。"""
    scope = MemoryScope(
        read=frozenset({MemoryRegion.STATE, MemoryRegion.TRANSCRIPT}),
        write=frozenset({MemoryRegion.STATE}),
    )
    tool = ScopedMemoryTool(tmp_path, scope)
    expected = RunnerOutput(
        final_text="done",
        usage=RunnerUsage(
            model="fake",
            iterations=1,
            input_tokens=0,
            output_tokens=0,
            elapsed_ms=1,
        ),
    )
    runner = FakeLlmRunner(
        commands=[
            BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/transcript"),
            BetaMemoryTool20250818CreateCommand(
                command="create", path="/memories/state.md", file_text="ok"
            ),
        ],
        outcome=expected,
    )

    output = runner.run("system", "user", tool)
    assert output == expected
    assert (tmp_path / "state.md").read_text(encoding="utf-8") == "ok"
