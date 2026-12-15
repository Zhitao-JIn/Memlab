"""transcript 出站适配层契约出口（仅导出协议、信封与具名错误，不导出实现）。"""

from memlab.adapters.transcript.errors import (
    TranscriptAdapterError,
    TranscriptAppendError,
    TranscriptReferenceError,
    TranscriptRefField,
    TranscriptSnapshotError,
    TranscriptTaskReadError,
)
from memlab.adapters.transcript.interface import TranscriptProtocol
from memlab.adapters.transcript.schemas import (
    AppendDetailReq,
    AppendDetailResp,
    AppendResultReq,
    AppendResultResp,
    AppendTaskReq,
    AppendTaskResp,
    ListTaskRecordsReq,
    ListTaskRecordsResp,
    MetadataPair,
    SnapshotReq,
    SnapshotResp,
    TranscriptResultValue,
    TranscriptVerifier,
    ViewRecord,
)

__all__ = [
    "AppendDetailReq",
    "AppendDetailResp",
    "AppendResultReq",
    "AppendResultResp",
    "AppendTaskReq",
    "AppendTaskResp",
    "ListTaskRecordsReq",
    "ListTaskRecordsResp",
    "MetadataPair",
    "SnapshotReq",
    "SnapshotResp",
    "TranscriptAdapterError",
    "TranscriptAppendError",
    "TranscriptProtocol",
    "TranscriptRefField",
    "TranscriptReferenceError",
    "TranscriptResultValue",
    "TranscriptSnapshotError",
    "TranscriptTaskReadError",
    "TranscriptVerifier",
    "ViewRecord",
]
