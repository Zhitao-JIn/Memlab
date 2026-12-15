"""memlab 根出口装配错误定义。"""

from __future__ import annotations


class AssemblyError(Exception):
    """装配入口在加载配置或初始化运行依赖失败时抛出的具名错误。"""

    def __init__(self, message: str, *, code: str = "ASSEMBLY_ERROR") -> None:
        """初始化装配异常实例。

        承诺:
            构造携带非空错误说明与稳定错误码的 AssemblyError 实例。
        失败:
            message 或 code 为空或非字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串。

        参数:
            message: 面向宿主与日志的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code
        assert self.message == message and self.code == code, (
            "AssemblyError postcondition: message and code must match inputs"
        )
