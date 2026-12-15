"""note_write 出站适配层具名错误定义（携带累计模型用量）。"""

from __future__ import annotations

from memlab.schemas import ZERO_USAGE, Usage


class NoteWriteError(Exception):
    """note_write 适配层失败的可捕获基类。"""

    def __init__(
        self,
        message: str,
        *,
        code: str = "NOTE_WRITE_ERROR",
        usage: Usage | None = None,
    ) -> None:
        """初始化 note_write 适配层错误。

        承诺:
            构造携带可读错误说明、稳定错误码与累计 Usage 的异常实例。
        失败:
            message 或 code 非非空白字符串，或 usage 非 Usage/None 时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串；usage 为 Usage 或 None。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        if usage is not None:
            assert isinstance(usage, Usage), "usage must be a Usage instance"
        super().__init__(message)
        self.message = message
        self.code = code
        self.usage = usage if usage is not None else ZERO_USAGE


class NoteToolError(NoteWriteError):
    """记忆工具初始化或路径/范围准备失败（零模型用量）。"""

    def __init__(self, message: str) -> None:
        """初始化工具准备失败错误（用量固定为零）。"""
        super().__init__(message, code="NOTE_TOOL_ERROR", usage=ZERO_USAGE)


class NoteRunnerError(NoteWriteError):
    """模型 runner 执行失败（保留下游错误码与已消耗用量）。"""

    def __init__(self, message: str, *, usage: Usage, code: str = "NOTE_RUNNER_ERROR") -> None:
        """初始化 runner 执行失败错误。"""
        super().__init__(message, code=code, usage=usage)


class NoteOutputError(NoteWriteError):
    """笔记文件未写入、缺失或格式校验失败（保留已消耗用量）。"""

    def __init__(self, message: str, *, usage: Usage) -> None:
        """初始化笔记输出校验失败错误。"""
        super().__init__(message, code="NOTE_OUTPUT_ERROR", usage=usage)
