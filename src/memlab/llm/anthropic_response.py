"""Anthropic SDK BetaMessage 响应字段提取与文本转换实现。"""

from __future__ import annotations

from dataclasses import dataclass

from anthropic.types.beta import BetaMessage, BetaTextBlock


@dataclass(frozen=True, slots=True)
class AssistantStepMetrics:
    """单轮助手响应中与用量和停止判定相关的轻量字段快照。"""

    model: str | None
    input_tokens: int
    output_tokens: int
    stop_reason: str | None


def extract_step_metrics(message: BetaMessage) -> AssistantStepMetrics:
    """从 SDK BetaMessage 中提取单轮用量、模型名与停止原因。

    参数:
        message: Anthropic SDK 返回的助手响应消息。
    """
    return AssistantStepMetrics(
        model=message.model or None,
        input_tokens=message.usage.input_tokens,
        output_tokens=message.usage.output_tokens,
        stop_reason=message.stop_reason,
    )


def extract_final_text(message: BetaMessage) -> str:
    """按原顺序拼接最终助手响应中的全部文本块。

    参数:
        message: Anthropic SDK 返回的最终助手响应消息。
    """
    parts = [
        block.text
        for block in message.content
        if isinstance(block, BetaTextBlock)
    ]
    return "".join(parts)
