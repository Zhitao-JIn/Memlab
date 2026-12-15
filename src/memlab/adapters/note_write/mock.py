"""实现 NoteWriteProtocol 的可控测试替身（供契约测试与编排流程测试使用）。"""

from __future__ import annotations

from collections.abc import Callable

from memlab.adapters.note_write.errors import NoteWriteError
from memlab.adapters.note_write.schemas import WriteNoteReq, WriteNoteResp
from memlab.schemas import Usage


class MockNoteWriteTool:
    """满足 NoteWriteProtocol 的可控内存 mock 实现。"""

    def __init__(
        self,
        *,
        usage: Usage | None = None,
        on_write: Callable[[WriteNoteReq], WriteNoteResp] | None = None,
        error_to_raise: NoteWriteError | None = None,
    ) -> None:
        """初始化记笔记 mock。

        承诺:
            记录收到的 WriteNoteReq，按预设响应、回调或具名错误返回或抛出。
        失败:
            配置 error_to_raise 或回调抛出异常时原样抛出。
        前置:
            可选回调与错误符合 NoteWriteProtocol 签名。
        """
        self._usage = usage or Usage(input_tokens=12, output_tokens=6)
        self._on_write = on_write
        self._error_to_raise = error_to_raise
        self.requests: list[WriteNoteReq] = []

    def write_note(self, req: WriteNoteReq) -> WriteNoteResp:
        """模拟执行一次任务笔记写入。"""
        assert isinstance(req, WriteNoteReq), "req must be a WriteNoteReq"
        self.requests.append(req)
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_write is not None:
            return self._on_write(req)
        return WriteNoteResp(usage=self._usage)
