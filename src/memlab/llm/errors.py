"""llm 模块自有具名错误定义。"""

from __future__ import annotations

from memlab.llm.schemas import RunnerUsage


class RunnerError(Exception):
    """llm 工具循环失败的可捕获基类，始终携带已消耗用量。"""

    def __init__(
        self,
        message: str,
        *,
        usage: RunnerUsage,
        code: str = "RUNNER_ERROR",
    ) -> None:
        """初始化 runner 具名错误。

        承诺:
            构造携带非空错误说明、稳定错误码与累计用量的 runner 异常实例。
        失败:
            message 或 code 为空或非字符串，或 usage 非 RunnerUsage 时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串，usage 为 RunnerUsage 实例。

        参数:
            message: 面向调用方的可读错误说明（非空字符串）。
            usage: 失败发生时已累计的模型用量与耗时。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        assert isinstance(usage, RunnerUsage), "usage must be a RunnerUsage"
        super().__init__(message)
        self.message = message
        self.code = code
        self.usage = usage


class RunnerBudgetExceededError(RunnerError):
    """模型工具循环达到 max_iterations 上限且仍请求调用工具时抛出的错误。"""

    def __init__(self, max_iterations: int, *, usage: RunnerUsage) -> None:
        """初始化循环预算超限错误。

        参数:
            max_iterations: 触发熔断的最大迭代次数上限（正整数）。
            usage: 失败发生时已累计的模型用量与耗时。
        """
        assert isinstance(max_iterations, int) and not isinstance(max_iterations, bool), (
            "max_iterations must be a positive int"
        )
        assert max_iterations > 0, "max_iterations must be positive"
        super().__init__(
            f"Tool runner exceeded max_iterations={max_iterations}",
            usage=usage,
            code="RUNNER_BUDGET_EXCEEDED",
        )
        self.max_iterations = max_iterations


class RunnerStoppedError(RunnerError):
    """模型以 end_turn 或 stop_sequence 之外的原因停止时抛出的错误。"""

    def __init__(self, stop_reason: str | None, *, usage: RunnerUsage) -> None:
        """初始化非预期停止原因错误。

        参数:
            stop_reason: 模型返回的原始停止原因（可能为 None）。
            usage: 失败发生时已累计的模型用量与耗时。
        """
        super().__init__(
            f"Tool runner stopped with unexpected stop_reason={stop_reason!r}",
            usage=usage,
            code="RUNNER_STOPPED",
        )
        self.stop_reason = stop_reason


class RunnerApiError(RunnerError):
    """SDK 调用、网络传输或无响应结束时抛出的错误。"""

    def __init__(self, message: str, *, usage: RunnerUsage) -> None:
        """初始化模型接口异常错误。

        参数:
            message: 面向调用方的可读错误说明（非空字符串）。
            usage: 失败发生时已累计的模型用量与耗时。
        """
        super().__init__(message, usage=usage, code="RUNNER_API_ERROR")
