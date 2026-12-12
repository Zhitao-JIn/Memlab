"""基于 Anthropic SDK tool_runner 的真实模型工具循环实现。"""

from __future__ import annotations

import logging
import time

import httpx2
from anthropic import Anthropic, AnthropicError
from anthropic.tools import BetaAbstractMemoryTool
from anthropic.types.beta import BetaMessage, BetaTextBlock

from memlab.llm.errors import (
    RunnerApiError,
    RunnerBudgetExceededError,
    RunnerStoppedError,
)
from memlab.llm.schema import RunnerOutput, RunnerUsage

logger = logging.getLogger(__name__)

_SUCCESS_STOP_REASONS = frozenset({"end_turn", "stop_sequence"})


def _calc_elapsed_ms(start_ns: int) -> int:
    """根据单调时钟起点计算非负毫秒耗时。"""
    return max(0, (time.monotonic_ns() - start_ns) // 1_000_000)


def _extract_final_text(message: BetaMessage) -> str:
    """按原顺序拼接最终助手响应中的全部文本块。"""
    parts = [
        block.text
        for block in message.content
        if isinstance(block, BetaTextBlock)
    ]
    return "".join(parts)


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

        # step 1: 初始化单调时钟与本次调用独立的用量累加器
        start_ns = time.monotonic_ns()
        iterations = 0
        input_tokens = 0
        output_tokens = 0
        current_model = self._model
        last_message: BetaMessage | None = None

        # step 2: 创建非流式独立 tool_runner 并逐轮累计用量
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
                iterations += 1
                input_tokens += message.usage.input_tokens
                output_tokens += message.usage.output_tokens
                if message.model:
                    current_model = message.model
                last_message = message
        except (AnthropicError, httpx2.HTTPError, ValueError) as exc:
            usage = RunnerUsage(
                model=current_model,
                iterations=iterations,
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                elapsed_ms=_calc_elapsed_ms(start_ns),
            )
            logger.warning(
                "llm_runner_failed error=RunnerApiError cause=%s model=%s "
                "iterations=%d input_tokens=%d output_tokens=%d elapsed_ms=%d",
                type(exc).__name__,
                usage.model,
                usage.iterations,
                usage.input_tokens,
                usage.output_tokens,
                usage.elapsed_ms,
            )
            raise RunnerApiError(
                f"Anthropic tool runner failed: {type(exc).__name__}",
                usage=usage,
            ) from exc

        usage = RunnerUsage(
            model=current_model,
            iterations=iterations,
            input_tokens=input_tokens,
            output_tokens=output_tokens,
            elapsed_ms=_calc_elapsed_ms(start_ns),
        )

        # step 3: 校验存在最终响应并按停止原因决定返回或抛具名错误
        if last_message is None:
            logger.warning(
                "llm_runner_failed error=RunnerApiError reason=empty_stream model=%s "
                "iterations=%d input_tokens=%d output_tokens=%d elapsed_ms=%d",
                usage.model,
                usage.iterations,
                usage.input_tokens,
                usage.output_tokens,
                usage.elapsed_ms,
            )
            raise RunnerApiError(
                "Anthropic tool runner finished without any assistant message",
                usage=usage,
            )

        stop_reason = last_message.stop_reason
        if stop_reason in _SUCCESS_STOP_REASONS:
            return RunnerOutput(
                final_text=_extract_final_text(last_message),
                usage=usage,
            )

        if stop_reason == "tool_use" and iterations >= self._max_iterations:
            logger.warning(
                "llm_runner_failed error=RunnerBudgetExceededError max_iterations=%d "
                "model=%s iterations=%d input_tokens=%d output_tokens=%d elapsed_ms=%d",
                self._max_iterations,
                usage.model,
                usage.iterations,
                usage.input_tokens,
                usage.output_tokens,
                usage.elapsed_ms,
            )
            raise RunnerBudgetExceededError(self._max_iterations, usage=usage)

        logger.warning(
            "llm_runner_failed error=RunnerStoppedError stop_reason=%r "
            "model=%s iterations=%d input_tokens=%d output_tokens=%d elapsed_ms=%d",
            stop_reason,
            usage.model,
            usage.iterations,
            usage.input_tokens,
            usage.output_tokens,
            usage.elapsed_ms,
        )
        raise RunnerStoppedError(stop_reason, usage=usage)
