"""index_update 出站适配层协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.adapters.index_update.schemas import UpdateIndexReq, UpdateIndexResp


class IndexUpdateProtocol(Protocol):
    """编排层触发记忆索引更新的出站适配协议。"""

    def update_index(self, req: UpdateIndexReq) -> UpdateIndexResp:
        """使用记忆工具与 runner 更新 /memories/index.md 并校验输出格式。

        承诺:
            构造仅读 notes/index 且仅受控写 /memories/index.md 的记忆工具，
            预检现有索引格式后执行 runner 一次，并校验当前任务条目唯一性与其余条目保留，
            成功返回累计用量 UpdateIndexResp。
        失败:
            工具初始化或原索引预检失败抛出 IndexToolError（零用量）；
            runner 执行失败抛出 IndexRunnerError（保留下游错误码与已消耗用量）；
            索引未写入、缺失或格式/条目校验失败抛出 IndexOutputError（保留已消耗用量）。
        前置:
            req 为合法的 UpdateIndexReq 信封。
        """
        ...
