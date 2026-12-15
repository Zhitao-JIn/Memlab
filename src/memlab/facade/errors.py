"""facade 模块自有具名错误定义。"""

from __future__ import annotations

from typing import Literal

FacadeTaskRefField = Literal["task_id", "parent_task_id"]


class FacadeError(Exception):
    """facade 对外调用失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "FACADE_ERROR") -> None:
        """初始化 facade 异常实例。

        承诺:
            构造携带非空可读说明与稳定错误码的 facade 异常实例。
        失败:
            message 或 code 为空或非字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串。

        参数:
            message: 面向调用方与日志的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code
        assert self.message == message and self.code == code, (
            "FacadeError postcondition: message and code must match inputs"
        )


class FacadeInvalidFieldError(FacadeError):
    """方法边界发现请求字段非法时抛出的错误。"""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        """初始化字段非法错误。

        承诺:
            构造错误码为 FACADE_INVALID_FIELD 的异常实例并记录可选非法字段名。
        失败:
            message 非非空白字符串，或显式提供的 field 为空或非字符串时触发 AssertionError。
        前置:
            message 为非空白字符串；若提供 field 则须为非空白字符串。

        参数:
            message: 字段非法原因的可读说明。
            field: 触发校验失败的字段名（可选）。
        """
        if field is not None:
            assert isinstance(field, str) and field.strip(), "field must be a non-empty string"
        super().__init__(message, code="FACADE_INVALID_FIELD")
        self.field = field
        assert self.code == "FACADE_INVALID_FIELD" and self.field == field, (
            "FacadeInvalidFieldError postcondition: code and field must be initialized"
        )


class FacadeTaskNotFoundError(FacadeError):
    """引用的任务或父任务不存在、或未指向任务记录时抛出的错误。"""

    def __init__(
        self,
        task_id: str,
        *,
        field: FacadeTaskRefField = "task_id",
        detail: str | None = None,
    ) -> None:
        """初始化任务引用无法解析错误。

        承诺:
            构造错误码为 FACADE_TASK_NOT_FOUND 的异常实例，保留引用 ID 与字段标识。
        失败:
            task_id 非非空字符串、field 非受支持引用字段名，或 detail 为空时触发 AssertionError。
        前置:
            task_id 为非空字符串，field 为 'task_id' 或 'parent_task_id'。

        参数:
            task_id: 无法解析的任务或父任务引用 ID。
            field: 引发失败的引用字段名（'task_id' 或 'parent_task_id'）。
            detail: 可选的补充诊断说明（非空字符串）。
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
        super().__init__(message, code="FACADE_TASK_NOT_FOUND")
        self.task_id = task_id
        self.field: FacadeTaskRefField = field
        assert (
            self.code == "FACADE_TASK_NOT_FOUND"
            and self.task_id == task_id
            and self.field == field
        ), "FacadeTaskNotFoundError postcondition: code, task_id and field must be initialized"


class FacadeWriteError(FacadeError):
    """写接口在确认原始记录追加成功前遇到存储故障时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化底层写入失败错误。

        承诺:
            构造错误码为 FACADE_WRITE_ERROR 的异常实例，不透出底层存储异常类型。
        失败:
            message 非非空白字符串时触发 AssertionError。
        前置:
            message 为非空白字符串。

        参数:
            message: 写入失败的可读错误说明。
        """
        super().__init__(message, code="FACADE_WRITE_ERROR")
        assert self.code == "FACADE_WRITE_ERROR" and self.message == message, (
            "FacadeWriteError postcondition: code and message must match inputs"
        )


class FacadeNotImplementedError(FacadeError):
    """当前装配实现尚未开放的门面方法被调用时抛出的错误。"""

    def __init__(self, operation: str) -> None:
        """初始化门面方法未实现错误。

        承诺:
            构造错误码为 FACADE_NOT_IMPLEMENTED 的异常实例并记录方法名 operation。
        失败:
            operation 非非空白字符串时触发 AssertionError。
        前置:
            operation 为非空白字符串（如 'write_result'、'verify_result'、'query'）。

        参数:
            operation: 被调用的未实现门面方法名称。
        """
        assert isinstance(operation, str) and operation.strip(), (
            "operation must be a non-empty string"
        )
        super().__init__(
            f"Facade operation '{operation}' is not implemented",
            code="FACADE_NOT_IMPLEMENTED",
        )
        self.operation = operation
        assert self.code == "FACADE_NOT_IMPLEMENTED" and self.operation == operation, (
            "FacadeNotImplementedError postcondition: code and operation must match inputs"
        )
