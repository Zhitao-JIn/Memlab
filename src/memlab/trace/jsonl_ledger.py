"""trace 模块的 JSONL 追加写账本实现（盘上账本即唯一真相）。"""

from __future__ import annotations

import logging
from collections.abc import Sequence
from pathlib import Path

from pydantic import ValidationError

from memlab.trace.errors import TraceReadError, TraceWriteError
from memlab.trace.schemas import (
    TRACE_ENTRY_ADAPTER,
    BaseTraceEntry,
    EventIngestTrace,
    FsChangeTrace,
    LlmRunTrace,
    TraceEntry,
    TraceKind,
    TraceMetadataPair,
)

logger = logging.getLogger(__name__)
_CONCRETE_TRACE_ENTRY_TYPES = (EventIngestTrace, LlmRunTrace, FsChangeTrace)


class JsonlTraceLedger:
    """只追加的 JSONL 结构化账本，满足 TraceLedgerProtocol。"""

    def __init__(self, ledger_path: Path) -> None:
        """初始化 JSONL 账本路径（不创建内存镜像）。

        参数:
            ledger_path: 落盘 JSONL 文件路径。
        """
        assert isinstance(ledger_path, Path), "ledger_path must be a pathlib.Path"
        assert str(ledger_path).strip(), "ledger_path must not be empty"
        self._ledger_path = ledger_path

    @property
    def ledger_path(self) -> Path:
        """返回账本文件路径（只读）。"""
        return self._ledger_path

    def append(self, entry: TraceEntry) -> None:
        """追加写入单条 TraceEntry 到磁盘 JSONL 并立即刷新。

        承诺: 每条记录占一行 UTF-8 JSON，支持通过 read_all / query 无损还原为具体子模型。
        失败: 目录创建或磁盘写入失败时抛出 TraceWriteError。
        前置: entry 为 BaseTraceEntry 的具体子模型实例。
        """
        assert isinstance(entry, BaseTraceEntry), "entry must be a TraceEntry instance"
        # step 1: 序列化为单行 UTF-8 JSON
        line = entry.model_dump_json() + "\n"
        # step 2: 确保父目录存在并追加落盘
        try:
            self._ledger_path.parent.mkdir(parents=True, exist_ok=True)
            with self._ledger_path.open("a", encoding="utf-8", newline="\n") as fh:
                written_chars = fh.write(line)
                fh.flush()
        except OSError as exc:
            raise TraceWriteError(str(self._ledger_path), str(exc)) from exc
        assert written_chars == len(line), "append must write the complete JSON line"

    def read_all(self) -> list[TraceEntry]:
        """从磁盘按顺序无损还原全部账本记录（盘上即真相）。

        承诺: 文件不存在时返回空列表；否则按写入顺序还原为具体子模型列表。
        失败: 磁盘读取、UTF-8 解码或 JSON 行校验失败时抛出 TraceReadError。
        前置: 实例已通过有效 ledger_path 初始化。
        """
        # step 1: 账本尚未创建时返回空列表
        if not self._ledger_path.exists():
            return []
        # step 2: 逐行按 kind 判别式反序列化
        entries: list[TraceEntry] = []
        try:
            with self._ledger_path.open("r", encoding="utf-8") as fh:
                for line_no, raw_line in enumerate(fh, start=1):
                    stripped = raw_line.strip()
                    if not stripped:
                        continue
                    try:
                        entries.append(TRACE_ENTRY_ADAPTER.validate_json(stripped))
                    except ValidationError as exc:
                        raise TraceReadError(
                            str(self._ledger_path),
                            f"invalid entry at line {line_no}: {exc}",
                        ) from exc
        except (OSError, UnicodeDecodeError) as exc:
            logger.warning(
                "trace_ledger_read_failed error_type=%s",
                type(exc).__name__,
            )
            raise TraceReadError(str(self._ledger_path), str(exc)) from exc
        assert all(isinstance(item, _CONCRETE_TRACE_ENTRY_TYPES) for item in entries), (
            "read_all must return concrete TraceEntry instances"
        )
        return entries

    def query(
        self,
        *,
        kind: TraceKind | None = None,
        filters: Sequence[TraceMetadataPair] = (),
    ) -> list[TraceEntry]:
        """直接读盘并按 kind 与元数据键值对交集（AND）切片返回账本记录。

        承诺: filters 为空时不过滤元数据；kind 为 None 时不过滤类型。
        失败: 磁盘读取、UTF-8 解码或反序列化失败时抛出 TraceReadError。
        前置: kind 为 None 或 TraceKind 成员，filters 为 TraceMetadataPair 序列。
        """
        assert kind is None or isinstance(kind, TraceKind), (
            "kind must be None or a TraceKind member"
        )
        assert all(isinstance(pair, TraceMetadataPair) for pair in filters), (
            "filters must contain TraceMetadataPair instances"
        )
        # step 1: 直接从盘上读取全量记录
        all_entries = self.read_all()
        required_pairs = {(pair.key, pair.value) for pair in filters}
        # step 2: 按 kind 与元数据交集（AND）过滤
        matched: list[TraceEntry] = []
        for entry in all_entries:
            if kind is not None and entry.kind != kind:
                continue
            if required_pairs:
                entry_pairs = {(pair.key, pair.value) for pair in entry.metadata}
                if not required_pairs.issubset(entry_pairs):
                    continue
            matched.append(entry)
        assert len(matched) <= len(all_entries), "query result count cannot exceed total entries"
        assert all(isinstance(item, _CONCRETE_TRACE_ENTRY_TYPES) for item in matched), (
            "query must return concrete TraceEntry instances"
        )
        return matched
