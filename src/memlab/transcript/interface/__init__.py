"""transcript.interface 统一出口。"""

from memlab.transcript.interface.protocol import (
    TranscriptSnapshotStoreProtocol,
    TranscriptStoreProtocol,
)

__all__ = ["TranscriptSnapshotStoreProtocol", "TranscriptStoreProtocol"]
