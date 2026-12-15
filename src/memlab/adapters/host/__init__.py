"""host 入口适配层契约出口（仅导出协议、信封与具名错误，不导出实现）。"""

from memlab.adapters.host.errors import (
    TaskRefField,
    WriteFlowError,
    WritePersistenceError,
    WriteTaskReferenceError,
)
from memlab.adapters.host.interface import WriteFlowProtocol
from memlab.adapters.host.schemas import (
    MetadataPair,
    ResultValue,
    Verifier,
    VerifyResultFailure,
    VerifyResultFailureCode,
    VerifyResultReq,
    VerifyResultResp,
    WriteDetailReq,
    WriteDetailResp,
    WriteResultFailure,
    WriteResultFailureCode,
    WriteResultReq,
    WriteResultResp,
    WriteTaskReq,
    WriteTaskResp,
)

__all__ = [
    "MetadataPair",
    "ResultValue",
    "TaskRefField",
    "Verifier",
    "VerifyResultFailure",
    "VerifyResultFailureCode",
    "VerifyResultReq",
    "VerifyResultResp",
    "WriteDetailReq",
    "WriteDetailResp",
    "WriteFlowError",
    "WriteFlowProtocol",
    "WritePersistenceError",
    "WriteResultFailure",
    "WriteResultFailureCode",
    "WriteResultReq",
    "WriteResultResp",
    "WriteTaskReferenceError",
    "WriteTaskReq",
    "WriteTaskResp",
]
