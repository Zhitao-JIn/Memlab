"""transcript 模块自有具名错误定义。"""

from __future__ import annotations

from memlab.errors import MemlabError


class TranscriptStoreError(MemlabError):
    """transcript 存储失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "TRANSCRIPT_STORE_ERROR") -> None:
        """初始化 transcript 存储错误。

        参数:
            message: 面向调用方与账本的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        super().__init__(message, code=code)


class TranscriptTaskNotFoundError(TranscriptStoreError):
    """引用的任务或父任务不存在、或标识未指向 task 记录时抛出的错误。"""

    def __init__(self, task_id: str, detail: str | None = None) -> None:
        """初始化任务引用无法解析错误。

        参数:
            task_id: 无法解析的任务或父任务标识（非空字符串）。
            detail: 可选的补充说明（非空字符串）。
        """
        assert isinstance(task_id, str) and len(task_id) > 0, "task_id must be a non-empty string"
        if detail is not None:
            assert isinstance(detail, str) and len(detail) > 0, "detail must be a non-empty string"
        message = (
            f"Transcript task '{task_id}' not found: {detail}"
            if detail is not None
            else f"Transcript task '{task_id}' not found"
        )
        super().__init__(message, code="TRANSCRIPT_TASK_NOT_FOUND")
        self.task_id = task_id


class TranscriptScopeMismatchError(TranscriptStoreError):
    """细节或结果记录提供的 scope 与所属任务不一致时抛出的错误。"""

    def __init__(self, task_id: str, provided_scope: str, task_scope: str) -> None:
        """初始化作用域冲突错误。

        参数:
            task_id: 所属任务标识（非空字符串）。
            provided_scope: 调用方提供的 scope（非空字符串）。
            task_scope: 所属任务实际持有的 scope（非空字符串）。
        """
        assert isinstance(task_id, str) and len(task_id) > 0, "task_id must be a non-empty string"
        assert isinstance(provided_scope, str) and len(provided_scope) > 0, (
            "provided_scope must be a non-empty string"
        )
        assert isinstance(task_scope, str) and len(task_scope) > 0, (
            "task_scope must be a non-empty string"
        )
        super().__init__(
            f"Scope mismatch for task '{task_id}': "
            f"provided '{provided_scope}', expected '{task_scope}'",
            code="TRANSCRIPT_SCOPE_MISMATCH",
        )
        self.task_id = task_id
        self.provided_scope = provided_scope
        self.task_scope = task_scope
