"""transcript 出站适配层具名错误定义。"""

from __future__ import annotations

from typing import Literal

TranscriptRefField = Literal["task_id", "parent_task_id"]


class TranscriptAdapterError(Exception):
    """transcript 适配层失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "TRANSCRIPT_ADAPTER_ERROR") -> None:
        """初始化 transcript 适配层错误。

        承诺:
            构造携带非空可读说明与稳定错误码的异常实例。
        失败:
            message 或 code 非非空白字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code


class TranscriptReferenceError(TranscriptAdapterError):
    """引用的任务或父任务不存在或未指向任务记录时抛出的错误。"""

    def __init__(
        self,
        task_id: str,
        *,
        field: TranscriptRefField,
        detail: str | None = None,
    ) -> None:
        """初始化任务引用错误。

        承诺:
            保留引用的 task_id 与 field，错误码固定为 TRANSCRIPT_REFERENCE_ERROR。
        失败:
            task_id 为空、field 非法或 detail 为空时触发 AssertionError。
        前置:
            task_id 为非空字符串，field 为 'task_id' 或 'parent_task_id'。
        """
        assert isinstance(task_id, str) and len(task_id) > 0, "task_id must be a non-empty string"
        assert field in ("task_id", "parent_task_id"), (
            "field must be 'task_id' or 'parent_task_id'"
        )
        if detail is not None:
            assert isinstance(detail, str) and len(detail) > 0, "detail must be a non-empty string"
        message = (
            f"Referenced {field} '{task_id}' not found: {detail}"
            if detail is not None
            else f"Referenced {field} '{task_id}' not found"
        )
        super().__init__(message, code="TRANSCRIPT_REFERENCE_ERROR")
        self.task_id = task_id
        self.field: TranscriptRefField = field


class TranscriptAppendError(TranscriptAdapterError):
    """追加原始轨迹记录失败时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化追加失败错误。

        承诺:
            构造错误码为 TRANSCRIPT_APPEND_ERROR 的异常实例。
        失败:
            message 非非空白字符串时触发 AssertionError。
        前置:
            message 为非空白字符串。
        """
        super().__init__(message, code="TRANSCRIPT_APPEND_ERROR")


class TranscriptSnapshotError(TranscriptAdapterError):
    """读取或转换全库快照失败时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化快照失败错误。

        承诺:
            构造错误码为 TRANSCRIPT_SNAPSHOT_ERROR 的异常实例。
        失败:
            message 非非空白字符串时触发 AssertionError。
        前置:
            message 为非空白字符串。
        """
        super().__init__(message, code="TRANSCRIPT_SNAPSHOT_ERROR")


class TranscriptTaskReadError(TranscriptAdapterError):
    """按任务读取或转换轨迹记录失败时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化任务轨迹读取失败错误。

        承诺:
            构造错误码为 TRANSCRIPT_TASK_READ_ERROR 的异常实例。
        失败:
            message 非非空白字符串时触发 AssertionError。
        前置:
            message 为非空白字符串。
        """
        super().__init__(message, code="TRANSCRIPT_TASK_READ_ERROR")
