"""llm 模块工具循环协议定义（TYPE_CHECKING 隔离 SDK 重导入）。"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

from memlab.llm.schemas import RunnerOutput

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

        承诺:
            每次调用从独立的新对话开始，使用本次传入的 memory_tool 执行记忆操作；
            返回最终文本与整个循环的累计用量。
        失败:
            达到 max_iterations 仍请求调用工具时抛出 RunnerBudgetExceededError；
            模型以 end_turn / stop_sequence 之外的原因结束时抛出 RunnerStoppedError；
            SDK、网络异常或无响应结束时抛出 RunnerApiError。
        前置:
            system_prompt 与 user_content 为非空字符串，memory_tool 为有效记忆工具实例。
        """
        ...
