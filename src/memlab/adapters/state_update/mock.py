"""实现 StateUpdateProtocol 的可控测试替身（供契约测试与编排流程测试使用）。"""

from __future__ import annotations

from collections.abc import Callable

from memlab.adapters.state_update.errors import StateUpdateError
from memlab.adapters.state_update.schemas import UpdateStateReq, UpdateStateResp
from memlab.schemas import Usage


class MockStateUpdateTool:
    """满足 StateUpdateProtocol 的可控内存 mock 实现。"""

    def __init__(
        self,
        *,
        usage: Usage | None = None,
        on_update: Callable[[UpdateStateReq], UpdateStateResp] | None = None,
        error_to_raise: StateUpdateError | None = None,
    ) -> None:
        """初始化状态更新 mock。

        承诺:
            记录收到的 UpdateStateReq，按预设响应、回调或具名错误返回或抛出。
        失败:
            配置 error_to_raise 或回调抛出异常时原样抛出。
        前置:
            可选回调与错误符合 StateUpdateProtocol 签名。
        """
        self._usage = usage or Usage(input_tokens=10, output_tokens=5)
        self._on_update = on_update
        self._error_to_raise = error_to_raise
        self.requests: list[UpdateStateReq] = []

    def update_state(self, req: UpdateStateReq) -> UpdateStateResp:
        """模拟执行一次状态更新。"""
        assert isinstance(req, UpdateStateReq), "req must be an UpdateStateReq"
        self.requests.append(req)
        if self._error_to_raise is not None:
            raise self._error_to_raise
        if self._on_update is not None:
            return self._on_update(req)
        return UpdateStateResp(usage=self._usage)
