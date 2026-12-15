"""实现 IndexUpdateProtocol 的可控测试替身（供契约测试与编排流程测试使用）。"""

from __future__ import annotations

from collections.abc import Callable

from memlab.adapters.index_update.errors import IndexUpdateError
from memlab.adapters.index_update.schemas import UpdateIndexReq, UpdateIndexResp
from memlab.schemas import Usage


class MockIndexUpdateTool:
    """满足 IndexUpdateProtocol 的可控内存 mock 实现。"""

    def __init__(
        self,
        *,
        usage: Usage | None = None,
        on_update: Callable[[UpdateIndexReq], UpdateIndexResp] | None = None,
        error_to_raise: IndexUpdateError | None = None,
    ) -> None:
        """初始化索引更新 mock。

        承诺:
            记录收到的 UpdateIndexReq，按预设响应、回调或具名错误返回或抛出。
        失败:
            配置 error_to_raise 或回调抛出异常时原样抛出。
        前置:
            可选回调与错误符合 IndexUpdateProtocol 签名。
        """
        self._usage = usage or Usage(input_tokens=8, output_tokens=4)
        self._on_update = on_update
        self._error_to_raise = error_to_raise
        self.requests: list[UpdateIndexReq] = []

    def update_index(self, req: UpdateIndexReq) -> UpdateIndexResp:
        """模拟执行一次记忆索引更新。"""
        assert isinstance(req, UpdateIndexReq), "req must be an UpdateIndexReq"
        self.requests.append(req)
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_update is not None:
            return self._on_update(req)
        return UpdateIndexResp(usage=self._usage)
