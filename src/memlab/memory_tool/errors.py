"""memory_tool 模块自有具名错误定义。"""

from __future__ import annotations


class MemoryToolError(Exception):
    """memory_tool 操作失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "MEMORY_TOOL_ERROR") -> None:
        """初始化记忆工具具名错误。

        承诺:
            构造携带非空错误说明与稳定错误码的异常实例。
        失败:
            message 或 code 为空或非字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串，且不包含物理路径或记录正文。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code


class MemoryScopeError(MemoryToolError):
    """访问未授权区域、保留只读区域或根目录成员修改时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化范围与权限越界错误。

        承诺:
            构造错误码为 MEMORY_SCOPE_ERROR 的范围越界异常实例。
        失败:
            message 为空或非字符串时触发 AssertionError。
        前置:
            message 为非空白字符串且不包含物理路径或记录正文。
        """
        super().__init__(message, code="MEMORY_SCOPE_ERROR")


class MemoryPathError(MemoryToolError):
    """虚拟路径格式非法或物理路径存在符号链接/重解析点逃逸时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化路径校验或链接安全错误。

        承诺:
            构造错误码为 MEMORY_PATH_ERROR 的路径安全异常实例。
        失败:
            message 为空或非字符串时触发 AssertionError。
        前置:
            message 为非空白字符串且不包含物理路径或记录正文。
        """
        super().__init__(message, code="MEMORY_PATH_ERROR")


class MemoryCommandError(MemoryToolError):
    """命令入参非法、目标状态不符或编辑条件未满足时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化命令执行语义错误。

        承诺:
            构造错误码为 MEMORY_COMMAND_ERROR 的命令语义异常实例。
        失败:
            message 为空或非字符串时触发 AssertionError。
        前置:
            message 为非空白字符串且不包含物理路径或记录正文。
        """
        super().__init__(message, code="MEMORY_COMMAND_ERROR")


class MemoryStorageError(MemoryToolError):
    """底层文件系统 I/O 失败或 UTF-8 编解码异常时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化底层存储错误。

        承诺:
            构造错误码为 MEMORY_STORAGE_ERROR 的底层存储异常实例。
        失败:
            message 为空或非字符串时触发 AssertionError。
        前置:
            message 为非空白字符串且不包含物理路径或记录正文。
        """
        super().__init__(message, code="MEMORY_STORAGE_ERROR")
