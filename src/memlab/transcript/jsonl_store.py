"""transcript 模块的每任务单文件 JSONL 只追加存储实现。"""

from __future__ import annotations

import logging
import threading
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid4

from memlab.transcript.errors import (
    RecordFormatError,
    TranscriptScopeMismatchError,
    TranscriptStoreError,
    TranscriptTaskNotFoundError,
)
from memlab.transcript.jsonl_records import (
    read_and_validate_task_file,
    write_event_line,
)
from memlab.transcript.schemas import TranscriptEvent

logger = logging.getLogger(__name__)

_ROOT_LOCKS_GUARD = threading.Lock()
_ROOT_LOCKS: dict[Path, threading.RLock] = {}


def _is_canonical_uuid(value: str) -> bool:
    """判断字符串是否为小写带连字符的规范 UUID。"""
    try:
        parsed = UUID(value)
    except ValueError:
        return False
    return str(parsed) == value


def _get_root_lock(root_dir: Path) -> threading.RLock:
    """获取同一根目录在当前进程内共享的可重入互斥锁。"""
    with _ROOT_LOCKS_GUARD:
        lock = _ROOT_LOCKS.get(root_dir)
        if lock is None:
            lock = threading.RLock()
            _ROOT_LOCKS[root_dir] = lock
        return lock


class JsonlTranscriptStore:
    """基于每任务单文件 JSONL 的只追加原始轨迹存储，满足 TranscriptStoreProtocol。

    并发前提:
        假设同一根目录同一时间仅有一个进程写入（不支持多进程并发写入）；
        同一实例内多线程追加通过进程内锁串行化以保证 seq 唯一连续。
    """

    def __init__(self, root_dir: str | Path) -> None:
        """初始化 JSONL 存储根目录并在缺失时创建。

        承诺:
            将 root_dir 解析为绝对路径，缺失时创建目录并保留既有任务文件。
        失败:
            目录无法创建或目标已存在但不是目录时抛出 TranscriptStoreError。
        前置:
            root_dir 为非空路径字符串或 pathlib.Path。
        """
        assert isinstance(root_dir, (str, Path)), "root_dir must be a str or pathlib.Path"
        assert str(root_dir).strip(), "root_dir must not be empty"
        self._root_dir = self._init_root_dir(root_dir)
        self._lock = _get_root_lock(self._root_dir)

    @property
    def root_dir(self) -> Path:
        """返回 JSONL 存储根目录绝对路径（只读）。"""
        return self._root_dir

    def append(self, event: TranscriptEvent) -> TranscriptEvent:
        """校验引用与作用域、分配 event_id/seq 并只追加写入任务 JSONL 文件。

        承诺:
            分配全局唯一 UUID 字符串 event_id 与任务内从 0 起的物理行号 seq；
            detail 与 result 省略 scope 时继承所属任务的 scope；省略 occurred_at 时
            填入当前 UTC 时间；返回补齐后的新 TranscriptEvent，原入参保持不变。
        失败:
            引用的 task_id 或 parent_task_id 非法或不存在时抛出 TranscriptTaskNotFoundError；
            detail 或 result 提供的 scope 与所属任务不一致时抛出 TranscriptScopeMismatchError；
            相关任务文件损坏、含半行或 I/O 失败时抛出 TranscriptStoreError 且不破坏已有字节。
        前置:
            event 为合法待写入 TranscriptEvent（event.event_id is None and event.seq is None）。
        """
        assert isinstance(event, TranscriptEvent), "event must be a TranscriptEvent instance"
        assert event.event_id is None and event.seq is None, (
            "append requires a pending TranscriptEvent (event_id and seq must be None)"
        )

        with self._lock:
            if event.kind == "task":
                persisted = self._append_task(event)
            else:
                persisted = self._append_child(event)

        assert isinstance(persisted, TranscriptEvent), "append must return a TranscriptEvent"
        assert persisted.event_id is not None and len(persisted.event_id) > 0, (
            "append must assign a non-empty event_id"
        )
        assert persisted.seq is not None and persisted.seq >= 0, (
            "append must assign a non-negative seq"
        )
        assert persisted.occurred_at is not None, "append must ensure occurred_at is set"
        assert persisted.kind == event.kind, "append must preserve event kind"
        if event.kind == "task":
            assert persisted.seq == 0, "task event must have seq == 0"
        else:
            assert persisted.seq > 0, "child event must have seq > 0"
            assert persisted.task_id == event.task_id, "child event must stay bound to task_id"
        return persisted

    def list_by_task(self, task_id: str) -> list[TranscriptEvent]:
        """按任务标识列出任务记录本身及直接绑定的细节与结果。

        承诺:
            返回以目标 task 为首项、按 seq 升序排列的已写入 TranscriptEvent 列表，
            后续项仅包含直接绑定该任务的 detail 与 result。
        失败:
            task_id 非法或对应任务文件不存在时抛出 TranscriptTaskNotFoundError；
            文件损坏、含半行或 I/O 读取失败时抛出 TranscriptStoreError。
        前置:
            task_id 为非空字符串。
        """
        assert isinstance(task_id, str) and len(task_id) > 0, "task_id must be a non-empty string"

        with self._lock:
            task_path = self._resolve_task_path(task_id)
            events = self._read_task_events(task_path, task_id, operation="list_by_task")

        assert len(events) >= 1, "list_by_task must return at least the task event"
        assert events[0].kind == "task" and events[0].event_id == task_id, (
            "first event must be the target task"
        )
        assert all(
            item.seq == idx
            and (
                idx == 0
                or (item.kind in ("detail", "result") and item.task_id == task_id)
            )
            for idx, item in enumerate(events)
        ), "list_by_task output violated layout contract"
        return events

    def snapshot(self) -> tuple[TranscriptEvent, ...]:
        """在根锁内枚举全部规范 <uuid>.jsonl 任务文件并生成只读一致快照。

        承诺:
            按任务 UUID 字典序及任务内 seq 升序返回全库已写入 TranscriptEvent 元组；
            空库返回空元组。
        失败:
            根目录列举失败、存在非法候选对象、任务文件损坏或 I/O 读取失败时抛出
            TranscriptStoreError，不交付残缺快照。
        前置:
            存储根目录已完成初始化。
        """
        with self._lock:
            candidates = self._collect_snapshot_candidates()
            events: list[TranscriptEvent] = []
            for task_id, task_path in candidates:
                events.extend(
                    self._read_task_events(task_path, task_id, operation="snapshot")
                )

        result = tuple(events)
        assert all(
            item.event_id is not None and item.seq is not None for item in result
        ), "snapshot must only contain persisted events"
        return result

    def _collect_snapshot_candidates(self) -> list[tuple[str, Path]]:
        """枚举根目录直接子级中命名为规范 <uuid>.jsonl 的候选项并按 UUID 字典序排列。"""
        try:
            entries = list(self._root_dir.iterdir())
        except OSError as exc:
            self._log_failure(operation="snapshot", exc=exc)
            raise TranscriptStoreError("Failed to list transcript root directory") from exc

        candidates: list[tuple[str, Path]] = []
        for entry in entries:
            if not entry.name.endswith(".jsonl"):
                continue
            stem = entry.name[:-6]
            if not _is_canonical_uuid(stem):
                continue
            candidates.append((stem, entry))
        candidates.sort(key=lambda item: item[0])
        return candidates

    def _init_root_dir(self, root_dir: str | Path) -> Path:
        """解析根目录绝对路径并确保其存在且为普通目录。"""
        try:
            resolved = Path(root_dir).resolve()
            if resolved.exists() and not resolved.is_dir():
                raise TranscriptStoreError("Transcript root_dir exists and is not a directory")
            resolved.mkdir(parents=True, exist_ok=True)
            return resolved
        except (OSError, ValueError, RuntimeError) as exc:
            self._log_failure(operation="init", exc=exc)
            raise TranscriptStoreError("Failed to initialize transcript root directory") from exc

    def _append_task(self, event: TranscriptEvent) -> TranscriptEvent:
        """校验可选父任务后排他创建新任务 JSONL 文件。"""
        if event.parent_task_id is not None:
            parent_path = self._resolve_task_path(event.parent_task_id)
            self._read_task_events(parent_path, event.parent_task_id, operation="append")

        new_event_id = str(uuid4())
        task_path = self._resolve_task_path(new_event_id)
        persisted = event.model_copy(
            update={
                "event_id": new_event_id,
                "seq": 0,
                "occurred_at": event.occurred_at or datetime.now(UTC),
            }
        )
        self._write_line(task_path, persisted, exclusive=True, operation="append")
        return persisted

    def _append_child(self, event: TranscriptEvent) -> TranscriptEvent:
        """校验所属任务文件与作用域后追加 detail 或 result 记录。"""
        assert event.task_id is not None
        task_path = self._resolve_task_path(event.task_id)
        existing = self._read_task_events(task_path, event.task_id, operation="append")
        task_scope = existing[0].scope
        assert task_scope is not None

        if event.scope is not None and event.scope != task_scope:
            raise TranscriptScopeMismatchError(event.task_id, event.scope, task_scope)

        persisted = event.model_copy(
            update={
                "event_id": str(uuid4()),
                "seq": len(existing),
                "scope": event.scope or task_scope,
                "occurred_at": event.occurred_at or datetime.now(UTC),
            }
        )
        self._write_line(task_path, persisted, exclusive=False, operation="append")
        return persisted

    def _resolve_task_path(self, task_id: str) -> Path:
        """在构造路径前校验 task_id 为规范 UUID 字符串且不越出根目录。"""
        try:
            parsed = UUID(task_id)
        except ValueError as exc:
            raise TranscriptTaskNotFoundError(task_id, "invalid task_id format") from exc
        if str(parsed) != task_id:
            raise TranscriptTaskNotFoundError(task_id, "invalid task_id format")

        candidate = self._root_dir / f"{task_id}.jsonl"
        if candidate.parent != self._root_dir:
            raise TranscriptTaskNotFoundError(task_id, "invalid task_id path")
        return candidate

    def _read_task_events(
        self,
        task_path: Path,
        task_id: str,
        *,
        operation: str,
    ) -> list[TranscriptEvent]:
        """校验任务文件为普通文件并读取整份事件列表。"""
        try:
            if task_path.is_symlink():
                err = ValueError("symlink task file is not allowed")
                self._log_failure(operation=operation, exc=err)
                raise TranscriptStoreError("Invalid transcript task file: symlink not allowed")
            if not task_path.exists():
                raise TranscriptTaskNotFoundError(task_id)
            if not task_path.is_file():
                err = ValueError("non-regular task file is not allowed")
                self._log_failure(operation=operation, exc=err)
                raise TranscriptStoreError("Invalid transcript task file: not a regular file")
            return read_and_validate_task_file(task_path, task_id)
        except (RecordFormatError, OSError) as exc:
            self._log_failure(operation=operation, exc=exc)
            raise TranscriptStoreError("Failed to read or validate transcript file") from exc

    def _write_line(
        self,
        task_path: Path,
        event: TranscriptEvent,
        *,
        exclusive: bool,
        operation: str,
    ) -> None:
        """将单条事件写入任务 JSONL 文件并翻译底层 I/O 异常。"""
        try:
            write_event_line(task_path, event, exclusive=exclusive)
        except OSError as exc:
            self._log_failure(operation=operation, exc=exc)
            raise TranscriptStoreError("Failed to write transcript file") from exc

    def _log_failure(self, *, operation: str, exc: Exception) -> None:
        """以事件名加键值字段记录存储诊断日志（不含正文、载荷与原始异常文本）。"""
        line_no = getattr(exc, "line_no", None)
        if isinstance(line_no, int):
            logger.warning(
                "transcript_store_failed op=%s error_type=%s line_no=%d",
                operation,
                type(exc).__name__,
                line_no,
            )
            return
        logger.warning(
            "transcript_store_failed op=%s error_type=%s",
            operation,
            type(exc).__name__,
        )
