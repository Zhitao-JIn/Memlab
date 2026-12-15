"""state_update 出站适配层具名错误定义（始终携带已消耗 Usage）。"""

from __future__ import annotations

from memlab.schemas import ZERO_USAGE, Usage


class StateUpdateError(Exception):
    """状态更新适配层失败的可捕获基类，始终携带已消耗模型用量。"""

    def __init__(
        self,
        message: str,
        *,
        usage: Usage,
        code: str = "STATE_UPDATE_ERROR",
    ) -> None:
        """初始化状态更新异常。

        承诺:
            构造携带非空可读说明、稳定错误码与非负 Usage 的异常实例。
        失败:
            message 或 code 为空、或 usage 非 Usage 时触发 AssertionError。
        前置:
            message 与 code 为非空白字符串，usage 为 Usage 实例。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        assert isinstance(usage, Usage), "usage must be a Usage instance"
        super().__init__(message)
        self.message = message
        self.code = code
        self.usage = usage


class StateToolError(StateUpdateError):
    """构造或准备记忆工具失败时抛出的错误（零用量）。"""

    def __init__(self, message: str) -> None:
        """初始化工具准备失败错误。"""
        super().__init__(message, usage=ZERO_USAGE, code="STATE_TOOL_ERROR")


class StateRunnerError(StateUpdateError):
    """runner 执行阶段失败时抛出的错误（保留下游错误码与已消耗用量）。"""

    def __init__(
        self,
        message: str,
        *,
        usage: Usage,
        code: str = "STATE_RUNNER_ERROR",
    ) -> None:
        """初始化 runner 失败错误。"""
        super().__init__(message, usage=usage, code=code)


class StateOutputError(StateUpdateError):
    """runner 正常结束后状态文件缺失或格式不合格时抛出的错误（保留已消耗用量）。"""

    def __init__(self, message: str, *, usage: Usage) -> None:
        """初始化状态输出校验失败错误。"""
        super().__init__(message, usage=usage, code="STATE_OUTPUT_ERROR")
