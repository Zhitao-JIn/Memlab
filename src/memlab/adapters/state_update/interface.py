"""state_update 出站适配层协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.adapters.state_update.schemas import UpdateStateReq, UpdateStateResp


class StateUpdateProtocol(Protocol):
    """编排层触发状态更新的出站适配协议。"""

    def update_state(self, req: UpdateStateReq) -> UpdateStateResp:
        """使用记忆工具与 runner 执行一次状态更新并校验状态文件输出。

        承诺:
            构造限定权限的记忆工具与只读视图，执行 runner 一次并校验 /memories/state.md
            首行与正文格式，成功返回累计用量 UpdateStateResp。
        失败:
            工具初始化失败抛出 StateToolError（零用量）；
            runner 执行失败抛出 StateRunnerError（保留下游错误码与已消耗用量）；
            状态文件缺失、不可读或格式不合格抛出 StateOutputError（保留已消耗用量）。
        前置:
            req 为合法的 UpdateStateReq 信封。
        """
        ...
