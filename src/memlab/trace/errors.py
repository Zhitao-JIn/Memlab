"""trace 模块自有具名错误定义。"""

from __future__ import annotations


class TraceError(Exception):
    """trace 账本失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "TRACE_ERROR") -> None:
        """初始化 trace 错误。

        承诺:
            构造携带非空错误说明与稳定错误码的账本异常实例。
        失败:
            message 或 code 为空或非字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串。

        参数:
            message: 面向调用方与账本的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code


class TraceWriteError(TraceError):
    """账本追加落盘失败时抛出的错误。"""

    def __init__(self, path: str, detail: str) -> None:
        """初始化账本写入错误。

        参数:
            path: 目标 JSONL 文件路径。
            detail: 底层 I/O 失败说明。
        """
        assert isinstance(path, str) and path.strip(), "path must be a non-empty string"
        assert isinstance(detail, str) and detail.strip(), "detail must be a non-empty string"
        super().__init__(
            f"Failed to append trace ledger '{path}': {detail}",
            code="TRACE_WRITE_ERROR",
        )
        self.path = path


class TraceReadError(TraceError):
    """账本读取或反序列化失败时抛出的错误。"""

    def __init__(self, path: str, detail: str) -> None:
        """初始化账本读取错误。

        参数:
            path: 目标 JSONL 文件路径。
            detail: 读取或解析失败说明。
        """
        assert isinstance(path, str) and path.strip(), "path must be a non-empty string"
        assert isinstance(detail, str) and detail.strip(), "detail must be a non-empty string"
        super().__init__(
            f"Failed to read trace ledger '{path}': {detail}",
            code="TRACE_READ_ERROR",
        )
        self.path = path
