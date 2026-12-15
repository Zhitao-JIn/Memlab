"""host 入口适配层协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.adapters.host.schemas import (
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)


class WriteFlowProtocol(Protocol):
    """编排层对宿主入口适配器提供的写流程协议。"""

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """执行写任务并触发状态更新的编排流程。

        承诺:
            先校验并落盘任务记录，随后执行一次状态更新并返回任务 UUID、累计用量及可选状态错误。
        失败:
            父任务引用无效时抛出 WriteTaskReferenceError（不落盘）；
            任务落盘前存储故障抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteTaskReq 信封。
        """
        ...

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        """执行写细节的编排流程。

        承诺:
            校验所属任务存在并追加细节记录，不触发状态更新或模型调用。
        失败:
            所属任务引用无效时抛出 WriteTaskReferenceError；
            存储写入失败时抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteDetailReq 信封。
        """
        ...

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        """执行写结果并依次触发记笔记、更新索引与更新状态的编排流程。

        承诺:
            校验任务存在并追加估计结果记录，随后按序执行记笔记、更新索引与更新状态；
            任一后续步骤失败即停止并返回首个失败步骤的错误及累计用量。
        失败:
            所属任务引用无效时抛出 WriteTaskReferenceError（不落盘）；
            结果落盘前存储故障抛出 WritePersistenceError。
        前置:
            req 为合法的 WriteResultReq 信封。
        """
        ...

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        """执行补验证并依次触发记笔记与更新索引的编排流程。

        承诺:
            校验任务存在并追加验证结果记录，随后按序执行记笔记与更新索引（不更新状态）；
            任一后续步骤失败即停止并返回首个失败步骤的错误及累计用量。
        失败:
            所属任务引用无效时抛出 WriteTaskReferenceError（不落盘）；
            验证落盘前存储故障抛出 WritePersistenceError。
        前置:
            req 为合法的 VerifyResultReq 信封。
        """
        ...
