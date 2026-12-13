"""facade 对外同步门面协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.facade.schemas import (
    QueryReq,
    QueryResp,
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)


class MemoryFacadeProtocol(Protocol):
    """宿主与验证方调用 memlab 的统一同步对外接口协议。"""

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """写入任务记录并触发状态更新。

        承诺:
            追加任务记录并在成功后更新状态文件，返回已落盘任务的规范 UUID 与累计模型用量；
            若更新状态失败，仍返回已落盘 task_id 及 error.code == 'STATE_UPDATE_FAILED'。
        失败:
            方法边界发现字段非法时抛出 FacadeInvalidFieldError；提供的 parent_task_id
            不存在或未指向任务记录时抛出 FacadeTaskNotFoundError（不追加记录）；确认任务
            落盘前发生存储故障时抛出 FacadeWriteError。
        前置:
            req 为合法的 WriteTaskReq 实例（text 与 scope 非空，parent_task_id 为
            合法规范 UUID 或 None）。
        """
        ...

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        """写入任务执行过程中的单条步骤细节。

        承诺:
            校验所属任务存在后只追加写入细节记录，落盘成功即返回 WriteDetailResp(accepted=True)；
            不触发记笔记、更新索引或更新状态。
        失败:
            方法边界发现字段非法时抛出 FacadeInvalidFieldError；引用的 task_id 不存在或
            未指向任务记录时抛出 FacadeTaskNotFoundError（不追加记录）；确认落盘前发生
            存储故障时抛出 FacadeWriteError。
        前置:
            req 为合法的 WriteDetailReq 实例（task_id 为规范 UUID，text 非空）。
        """
        ...

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        """写入宿主估计的任务结果并依次触发记笔记、更新索引与更新状态。

        承诺:
            先追加估计结果记录，再依次执行记笔记、更新索引与更新状态，返回受理确认与累计用量；
            若任一后续步骤失败则停止后续步骤并在响应中返回首个失败步骤的错误，已落盘的原始记录保留。
        失败:
            方法边界发现字段非法时抛出 FacadeInvalidFieldError；引用的 task_id 不存在或
            未指向任务记录时抛出 FacadeTaskNotFoundError（不追加记录）；确认结果记录落盘前
            发生存储故障时抛出 FacadeWriteError。
        前置:
            req 为合法的 WriteResultReq 实例（task_id 为规范 UUID，estimated_reason 非空）。
        """
        ...

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        """由验证方补写验证结果并依次触发记笔记与更新索引。

        承诺:
            先追加验证结果记录，再依次执行记笔记与更新索引，返回受理确认与累计用量，不更新状态文件；
            若后续步骤失败则停止后续步骤并在响应中返回首个失败步骤的错误，已落盘的原始记录保留。
        失败:
            方法边界发现字段非法时抛出 FacadeInvalidFieldError；引用的 task_id 不存在或
            未指向任务记录时抛出 FacadeTaskNotFoundError（不追加记录）；确认验证记录落盘前
            发生存储故障时抛出 FacadeWriteError。
        前置:
            req 为合法的 VerifyResultReq 实例（task_id 为规范 UUID，verified_reason 非空）。
        """
        ...

    def query(self, req: QueryReq) -> QueryResp:
        """根据当前情境只读召回相关记忆与知识。

        承诺:
            只读执行召回并返回相关文本与累计模型用量；无相关信息时返回空字符串且 error 为 None；
            召回读取或执行失败时返回空字符串、累计用量与 error.code == 'QUERY_FAILED'。
        失败:
            方法边界发现字段非法时抛出 FacadeInvalidFieldError；召回阶段的读取与执行失败
            不抛出异常，而是通过 QueryResp.error 返回。
        前置:
            req 为合法的 QueryReq 实例（context 为非空字符串）。
        """
        ...
