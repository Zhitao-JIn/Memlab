"""trace 模块自有具名错误定义。"""

from __future__ import annotations

from memlab.errors import MemlabError


class TraceWriteError(MemlabError):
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


class TraceReadError(MemlabError):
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
