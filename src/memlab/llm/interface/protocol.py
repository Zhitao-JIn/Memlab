"""llm 模块工具循环协议定义（TYPE_CHECKING 隔离 SDK 重导入）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from memlab.llm.schema import RunnerOutput

if TYPE_CHECKING:
    from anthropic.tools import BetaAbstractMemoryTool


class LlmRunnerProtocol(Protocol):
    """模型多轮工具循环执行协议（真实实现与 Fake 实现共用）。"""

    def run(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: BetaAbstractMemoryTool,
    ) -> RunnerOutput:
        """执行一次完整的模型工具调用循环直至结束。

        承诺: 返回最终文本与累计用量；不直接修改调用方传入的外部状态。
        失败: 超过 max_iterations 抛出 RunnerBudgetExceededError；外部 SDK 异常转为具名错误。
        前置: system_prompt 与 user_content 非空。
        """
        ...
