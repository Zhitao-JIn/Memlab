"""transcript 出站适配层契约出口（仅导出协议、信封与具名错误，不导出实现）。"""

from memlab.adapters.transcript.errors import (
    TranscriptAdapterError,
    TranscriptAppendError,
    TranscriptReferenceError,
    TranscriptRefField,
    TranscriptSnapshotError,
)
from memlab.adapters.transcript.interface import TranscriptProtocol
from memlab.adapters.transcript.schemas import (
    AppendDetailReq,
    AppendDetailResp,
    AppendTaskReq,
    AppendTaskResp,
    MetadataPair,
    SnapshotReq,
    SnapshotResp,
    ViewRecord,
)

__all__ = [
    "AppendDetailReq",
    "AppendDetailResp",
    "AppendTaskReq",
    "AppendTaskResp",
    "MetadataPair",
    "SnapshotReq",
    "SnapshotResp",
    "TranscriptAdapterError",
    "TranscriptAppendError",
    "TranscriptProtocol",
    "TranscriptRefField",
    "TranscriptReferenceError",
    "TranscriptSnapshotError",
    "ViewRecord",
]
