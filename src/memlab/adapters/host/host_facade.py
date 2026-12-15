"""将宿主 MemoryFacadeProtocol 映射到编排层 WriteFlowProtocol 的入口适配器。"""

from __future__ import annotations

from memlab.adapters.host.errors import WriteFlowError
from memlab.adapters.host.interface import WriteFlowProtocol
from memlab.adapters.host.utils.conversion import (
    to_facade_verify_result_resp,
    to_facade_write_detail_resp,
    to_facade_write_result_resp,
    to_facade_write_task_resp,
    to_host_verify_result_req,
    to_host_write_detail_req,
    to_host_write_result_req,
    to_host_write_task_req,
    translate_write_flow_error,
)
from memlab.facade import FacadeNotImplementedError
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


class HostFacade:
    """实现 MemoryFacadeProtocol 的宿主入口适配器。"""

    def __init__(self, write_flow: WriteFlowProtocol) -> None:
        """初始化宿主入口适配器。

        承诺:
            持有注入的 WriteFlowProtocol 实例，对外提供 MemoryFacadeProtocol 五个方法，
            其中 write_task、write_detail、write_result 与 verify_result 经信封转发至编排层，
            query 抛出 FacadeNotImplementedError。
        失败:
            write_flow 为 None 时触发 AssertionError。
        前置:
            write_flow 为实现 WriteFlowProtocol 的对象。
        """
        assert write_flow is not None, "write_flow must not be None"
        self._write_flow = write_flow

    def write_task(self, req: WriteTaskReq) -> WriteTaskResp:
        """校验公开 WriteTaskReq、转发编排层并映射响应或具名错误。

        承诺:
            先校验请求字段，再调用编排层 write_task，返回 WriteTaskResp；
            编排层提前失败时转换为 FacadeTaskNotFoundError 或 FacadeWriteError。
        失败:
            字段非法抛出 FacadeInvalidFieldError；父任务不存在抛出 FacadeTaskNotFoundError；
            存储失败抛出 FacadeWriteError。
        前置:
            req 为 WriteTaskReq 实例。
        """
        host_req = to_host_write_task_req(req)
        try:
            host_resp = self._write_flow.write_task(host_req)
        except WriteFlowError as exc:
            raise translate_write_flow_error(exc) from exc
        resp = to_facade_write_task_resp(host_resp)
        assert isinstance(resp, WriteTaskResp), "write_task must return WriteTaskResp"
        return resp

    def write_detail(self, req: WriteDetailReq) -> WriteDetailResp:
        """校验公开 WriteDetailReq、转发编排层并映射响应或具名错误。

        承诺:
            先校验请求字段，再调用编排层 write_detail，返回 WriteDetailResp(accepted=True)。
        失败:
            字段非法抛出 FacadeInvalidFieldError；所属任务不存在抛出 FacadeTaskNotFoundError；
            存储失败抛出 FacadeWriteError。
        前置:
            req 为 WriteDetailReq 实例。
        """
        host_req = to_host_write_detail_req(req)
        try:
            host_resp = self._write_flow.write_detail(host_req)
        except WriteFlowError as exc:
            raise translate_write_flow_error(exc) from exc
        resp = to_facade_write_detail_resp(host_resp)
        assert isinstance(resp, WriteDetailResp), "write_detail must return WriteDetailResp"
        return resp

    def write_result(self, req: WriteResultReq) -> WriteResultResp:
        """校验公开 WriteResultReq、转发编排层并映射响应或具名错误。

        承诺:
            先校验请求字段，再调用编排层 write_result，返回 WriteResultResp；
            编排层提前失败时转换为 FacadeTaskNotFoundError 或 FacadeWriteError。
        失败:
            字段非法抛出 FacadeInvalidFieldError；所属任务不存在抛出 FacadeTaskNotFoundError；
            存储失败抛出 FacadeWriteError。
        前置:
            req 为 WriteResultReq 实例。
        """
        host_req = to_host_write_result_req(req)
        try:
            host_resp = self._write_flow.write_result(host_req)
        except WriteFlowError as exc:
            raise translate_write_flow_error(exc) from exc
        resp = to_facade_write_result_resp(host_resp)
        assert isinstance(resp, WriteResultResp), "write_result must return WriteResultResp"
        return resp

    def verify_result(self, req: VerifyResultReq) -> VerifyResultResp:
        """校验公开 VerifyResultReq、转发编排层并映射响应或具名错误。

        承诺:
            先校验请求字段，再调用编排层 verify_result，返回 VerifyResultResp；
            编排层提前失败时转换为 FacadeTaskNotFoundError 或 FacadeWriteError。
        失败:
            字段非法抛出 FacadeInvalidFieldError；所属任务不存在抛出 FacadeTaskNotFoundError；
            存储失败抛出 FacadeWriteError。
        前置:
            req 为 VerifyResultReq 实例。
        """
        host_req = to_host_verify_result_req(req)
        try:
            host_resp = self._write_flow.verify_result(host_req)
        except WriteFlowError as exc:
            raise translate_write_flow_error(exc) from exc
        resp = to_facade_verify_result_resp(host_resp)
        assert isinstance(resp, VerifyResultResp), "verify_result must return VerifyResultResp"
        return resp

    def query(self, req: QueryReq) -> QueryResp:
        """预留方法：本阶段未实现，立即抛出 FacadeNotImplementedError(operation='query')。"""
        raise FacadeNotImplementedError("query")
