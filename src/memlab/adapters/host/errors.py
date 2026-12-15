"""host 入口适配层具名错误定义。"""

from __future__ import annotations

from typing import Literal

TaskRefField = Literal["task_id", "parent_task_id"]


class WriteFlowError(Exception):
    """编排层写流程提前失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "WRITE_FLOW_ERROR") -> None:
        """初始化写流程具名错误。

        承诺:
            构造携带非空可读说明与稳定错误码的 WriteFlowError 实例。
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


class WriteTaskReferenceError(WriteFlowError):
    """任务或父任务引用不存在或未指向任务记录时抛出的错误。"""

    def __init__(
        self,
        task_id: str,
        *,
        field: TaskRefField,
        detail: str | None = None,
    ) -> None:
        """初始化任务引用错误。

        承诺:
            保留缺失的引用 ID 与引用字段标识，错误码固定为 WRITE_TASK_REFERENCE_ERROR。
        失败:
            task_id 非非空字符串、field 非法或 detail 为空时触发 AssertionError。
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
        super().__init__(message, code="WRITE_TASK_REFERENCE_ERROR")
        self.task_id = task_id
        self.field: TaskRefField = field


class WritePersistenceError(WriteFlowError):
    """确认原始记录追加成功前发生存储故障时抛出的错误。"""

    def __init__(self, message: str) -> None:
        """初始化持久化故障错误。

        承诺:
            构造错误码为 WRITE_PERSISTENCE_ERROR 的异常实例。
        失败:
            message 非非空白字符串时触发 AssertionError。
        前置:
            message 为非空白字符串。
        """
        super().__init__(message, code="WRITE_PERSISTENCE_ERROR")
