"""基于 Anthropic SDK tool_runner 的真实模型工具循环实现。"""

from __future__ import annotations

import httpx2
from anthropic import Anthropic, AnthropicError
from anthropic.tools import BetaAbstractMemoryTool
from anthropic.types.beta import BetaMessage

from memlab.llm.anthropic_response import extract_final_text, extract_step_metrics
from memlab.llm.errors import (
    RunnerApiError,
    RunnerBudgetExceededError,
    RunnerStoppedError,
)
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.llm.utils import UsageAccumulator, assert_runner_output, log_runner_failure

_SUCCESS_STOP_REASONS = frozenset({"end_turn", "stop_sequence"})


class AnthropicToolRunner:
    """使用同步 Anthropic 客户端执行单次独立记忆工具循环。"""

    def __init__(
        self,
        client: Anthropic,
        model: str,
        max_tokens: int,
        max_iterations: int,
    ) -> None:
        """初始化真实工具循环执行器。

        承诺:
            持有外部注入的 Anthropic 客户端与运行参数，每次 run() 发起独立循环。
        失败:
            构造参数违反前置条件时触发 AssertionError。
        前置:
            client 为 Anthropic 实例；model 为非空字符串；
            max_tokens 与 max_iterations 为正整数（非布尔值）。
        """
        assert isinstance(client, Anthropic), "client must be an Anthropic instance"
        assert isinstance(model, str) and model.strip(), "model must be a non-empty string"
        assert (
            isinstance(max_tokens, int)
            and not isinstance(max_tokens, bool)
            and max_tokens > 0
        ), "max_tokens must be a positive int"
        assert (
            isinstance(max_iterations, int)
            and not isinstance(max_iterations, bool)
            and max_iterations > 0
        ), "max_iterations must be a positive int"
        self._client = client
        self._model = model
        self._max_tokens = max_tokens
        self._max_iterations = max_iterations

    def run(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: BetaAbstractMemoryTool,
    ) -> RunnerOutput:
        """执行一次完整的模型工具调用循环直至结束。

        承诺:
            每次调用从独立的新对话开始，使用本次传入的 memory_tool 执行记忆操作；
            返回最终文本与整个循环的累计用量。
        失败:
            达到 max_iterations 仍请求调用工具时抛出 RunnerBudgetExceededError；
            模型以 end_turn / stop_sequence 之外的原因结束时抛出 RunnerStoppedError；
            SDK、网络异常或无响应结束时抛出 RunnerApiError。
        前置:
            system_prompt 与 user_content 为非空字符串，memory_tool 为 BetaAbstractMemoryTool。
        """
        assert isinstance(system_prompt, str) and system_prompt.strip(), (
            "system_prompt must be a non-empty string"
        )
        assert isinstance(user_content, str) and user_content.strip(), (
            "user_content must be a non-empty string"
        )
        assert isinstance(memory_tool, BetaAbstractMemoryTool), (
            "memory_tool must be a BetaAbstractMemoryTool"
        )

        # step 1: 初始化用量累加器并执行非流式独立工具循环
        acc = UsageAccumulator(self._model)
        last_message = self._iterate_sdk_loop(system_prompt, user_content, memory_tool, acc)
        usage = acc.snapshot()

        # step 2: 校验存在最终响应并按停止原因决定返回或抛具名错误
        if last_message is None:
            log_runner_failure(error_name="RunnerApiError", usage=usage, reason="empty_stream")
            raise RunnerApiError(
                "Anthropic tool runner finished without any assistant message",
                usage=usage,
            )

        return self._resolve_outcome(last_message, usage, acc.iterations)

    def _iterate_sdk_loop(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: BetaAbstractMemoryTool,
        acc: UsageAccumulator,
    ) -> BetaMessage | None:
        """运行 SDK tool_runner 迭代器并累计每轮用量。"""
        last_message: BetaMessage | None = None
        try:
            runner = self._client.beta.messages.tool_runner(
                model=self._model,
                max_tokens=self._max_tokens,
                max_iterations=self._max_iterations,
                system=system_prompt,
                messages=[{"role": "user", "content": user_content}],
                tools=[memory_tool],
                thread=False,
            )
            for message in runner:
                metrics = extract_step_metrics(message)
                acc.record_step(
                    model=metrics.model,
                    input_tokens=metrics.input_tokens,
                    output_tokens=metrics.output_tokens,
                )
                last_message = message
        except (AnthropicError, httpx2.HTTPError, ValueError) as exc:
            usage = acc.snapshot()
            log_runner_failure(
                error_name="RunnerApiError",
                usage=usage,
                cause=type(exc).__name__,
            )
            raise RunnerApiError(
                f"Anthropic tool runner failed: {type(exc).__name__}",
                usage=usage,
            ) from exc
        return last_message

    def _resolve_outcome(
        self,
        last_message: BetaMessage,
        usage: RunnerUsage,
        iterations: int,
    ) -> RunnerOutput:
        """根据最终响应的 stop_reason 返回 RunnerOutput 或抛出对应具名错误。"""
        stop_reason = extract_step_metrics(last_message).stop_reason
        if stop_reason in _SUCCESS_STOP_REASONS:
            output = RunnerOutput(
                final_text=extract_final_text(last_message),
                usage=usage,
            )
            assert_runner_output(output)
            return output

        if stop_reason == "tool_use" and iterations >= self._max_iterations:
            log_runner_failure(
                error_name="RunnerBudgetExceededError",
                usage=usage,
                max_iterations=self._max_iterations,
            )
            raise RunnerBudgetExceededError(self._max_iterations, usage=usage)

        log_runner_failure(
            error_name="RunnerStoppedError",
            usage=usage,
            stop_reason=stop_reason,
        )
        raise RunnerStoppedError(stop_reason, usage=usage)
