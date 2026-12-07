"""共享错误基类与通用预期内失败定义（纯函数库，零业务模块依赖）。"""

from __future__ import annotations


class MemlabError(Exception):
    """memlab 预期内运行时失败的共享根异常。

    各业务模块可在此基础上定义自有具名错误；跨模块边界的底层异常
    必须在 facade/tools 适配层捕获并翻译，禁止裸异常穿透。
    """

    def __init__(self, message: str, *, code: str = "MEMLAB_ERROR") -> None:
        """初始化具名错误。

        参数:
            message: 面向调用方与账本的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code


class MissingTranscriptError(MemlabError):
    """存笔记请求未附带有效内联 transcript 时抛出的错误。"""

    def __init__(
        self,
        message: str = "ingest_note requires at least one inline transcript",
    ) -> None:
        """初始化缺失 transcript 错误。"""
        super().__init__(message, code="MISSING_TRANSCRIPT")


class ReadOnlyViolationError(MemlabError):
    """在只读模式下尝试执行写命令时抛出的错误。"""

    def __init__(self, command: str) -> None:
        """初始化只读越权错误。

        参数:
            command: 被拦截的写命令名称。
        """
        assert isinstance(command, str) and command.strip(), "command must be a non-empty string"
        super().__init__(
            f"Write command '{command}' is not allowed in readonly mode",
            code="READONLY_VIOLATION",
        )
        self.command = command


class RunnerBudgetExceededError(MemlabError):
    """模型工具循环超过最大迭代次数或预算上限时抛出的错误。"""

    def __init__(self, max_iterations: int) -> None:
        """初始化循环预算超限错误。

        参数:
            max_iterations: 触发熔断的最大迭代次数上限。
        """
        assert max_iterations > 0, "max_iterations must be positive"
        super().__init__(
            f"Tool runner exceeded max_iterations={max_iterations}",
            code="RUNNER_BUDGET_EXCEEDED",
        )
        self.max_iterations = max_iterations
