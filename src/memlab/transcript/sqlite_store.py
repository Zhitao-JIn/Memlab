"""transcript 模块的 SQLite 只追加存储实现。"""

from __future__ import annotations

import logging
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from uuid import uuid4

from pydantic import ValidationError

from memlab.transcript.errors import (
    TranscriptScopeMismatchError,
    TranscriptStoreError,
    TranscriptTaskNotFoundError,
)
from memlab.transcript.schema import TranscriptEvent
from memlab.transcript.utils import decode_persisted_event, encode_persisted_event

logger = logging.getLogger(__name__)

_CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS transcript_events (
    event_id TEXT PRIMARY KEY,
    owner_task_id TEXT NOT NULL,
    seq INTEGER NOT NULL CHECK (seq >= 0),
    kind TEXT NOT NULL CHECK (kind IN ('task', 'detail', 'result')),
    scope TEXT NOT NULL,
    event_json TEXT NOT NULL,
    UNIQUE (owner_task_id, seq)
)
"""

_CREATE_INDEX_SQL = """
CREATE INDEX IF NOT EXISTS idx_transcript_events_owner_seq
    ON transcript_events (owner_task_id, seq)
"""

_BUSY_TIMEOUT_SECONDS = 30.0


class SqliteTranscriptStore:
    """基于 SQLite 的只追加原始轨迹存储，满足 TranscriptStoreProtocol。"""

    def __init__(self, db_path: str | Path) -> None:
        """初始化 SQLite 数据库路径并创建表与索引。

        承诺:
            若数据库文件尚不存在则创建（父目录由调用方准备），并初始化表和索引；
            若数据库已存在则保留已有记录。
        失败:
            打开数据库或初始化表结构失败时抛出 TranscriptStoreError。
        前置:
            db_path 为非空路径字符串或 pathlib.Path，且其父目录已存在。
        """
        assert isinstance(db_path, (str, Path)), "db_path must be a str or pathlib.Path"
        assert str(db_path).strip(), "db_path must not be empty"
        self._db_path = Path(db_path).resolve()
        self._init_schema()

    @property
    def db_path(self) -> Path:
        """返回 SQLite 数据库文件路径（只读）。"""
        return self._db_path

    def append(self, event: TranscriptEvent) -> TranscriptEvent:
        """在写事务内校验引用与作用域、分配 event_id/seq 并落盘。

        承诺:
            分配全局唯一 UUID 字符串 event_id 与任务内严格递增非负整数 seq；
            detail 与 result 省略 scope 时继承所属任务的 scope；省略 occurred_at 时
            填入当前 UTC 时间；返回补齐后的新 TranscriptEvent，原入参保持不变。
        失败:
            引用的 task_id 或 parent_task_id 不存在、或指向非 task 记录时抛出
            TranscriptTaskNotFoundError 且不追加记录；detail 或 result 提供的 scope
            与所属任务不一致时抛出 TranscriptScopeMismatchError 且不追加记录；
            底层 sqlite3 异常或数据异常时回滚并抛出 TranscriptStoreError。
        前置:
            event 为合法待写入 TranscriptEvent（event.event_id is None and event.seq is None）。
        """
        assert isinstance(event, TranscriptEvent), "event must be a TranscriptEvent instance"
        assert event.event_id is None and event.seq is None, (
            "append requires a pending TranscriptEvent (event_id and seq must be None)"
        )

        # step 1: 打开连接并开启 IMMEDIATE 写事务，确保引用检查与 seq 分配原子完成
        conn = self._connect("append")
        try:
            conn.execute("BEGIN IMMEDIATE")

            # step 2: 按记录种类校验父任务/所属任务引用，确定归属键、作用域与下一 seq
            if event.kind == "task":
                new_event_id, owner_task_id, next_seq, resolved_scope = (
                    self._prepare_task_append(conn, event)
                )
            else:
                new_event_id, owner_task_id, next_seq, resolved_scope = (
                    self._prepare_child_append(conn, event)
                )

            # step 3: 构造已写入模型并序列化
            resolved_occurred_at = (
                event.occurred_at if event.occurred_at is not None else datetime.now(UTC)
            )
            persisted = event.model_copy(
                update={
                    "event_id": new_event_id,
                    "seq": next_seq,
                    "scope": resolved_scope,
                    "occurred_at": resolved_occurred_at,
                }
            )
            event_json = encode_persisted_event(persisted)

            # step 4: 写入记录并提交事务
            conn.execute(
                """
                INSERT INTO transcript_events (
                    event_id, owner_task_id, seq, kind, scope, event_json
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    new_event_id,
                    owner_task_id,
                    next_seq,
                    persisted.kind,
                    resolved_scope,
                    event_json,
                ),
            )
            conn.execute("COMMIT")
        except TranscriptStoreError:
            self._safe_rollback(conn)
            raise
        except sqlite3.Error as exc:
            self._safe_rollback(conn)
            self._log_store_failure("append", exc)
            raise TranscriptStoreError(f"Failed to append transcript event: {exc}") from exc
        finally:
            conn.close()

        assert persisted.event_id is not None and persisted.seq is not None
        assert persisted.scope is not None and persisted.occurred_at is not None
        return persisted

    def list_by_task(self, task_id: str) -> list[TranscriptEvent]:
        """在同一读取快照中校验任务存在并按 seq 升序返回任务及直属记录。

        承诺:
            返回 task_id 对应的 task 记录本身及直接绑定它的 detail/result 已写入记录，
            按 seq 升序排列；子任务各自独立查询。
        失败:
            task_id 不存在或未指向 task 记录时抛出 TranscriptTaskNotFoundError；
            sqlite3 读取错误或读回记录反序列化/校验失败时抛出 TranscriptStoreError。
        前置:
            task_id 为非空字符串。
        """
        assert isinstance(task_id, str) and len(task_id) > 0, (
            "task_id must be a non-empty string"
        )

        # step 1: 在同一事务快照中校验任务存在并查询直属记录
        conn = self._connect("list_by_task")
        try:
            conn.execute("BEGIN")
            task_row = conn.execute(
                "SELECT kind FROM transcript_events WHERE event_id = ?",
                (task_id,),
            ).fetchone()
            if task_row is None or task_row[0] != "task":
                raise TranscriptTaskNotFoundError(task_id)

            rows = conn.execute(
                """
                SELECT event_id, owner_task_id, seq, kind, scope, event_json
                FROM transcript_events
                WHERE owner_task_id = ?
                ORDER BY seq ASC
                """,
                (task_id,),
            ).fetchall()

            # step 2: 逐行反序列化并校验与索引列一致性
            events: list[TranscriptEvent] = []
            for row in rows:
                event = decode_persisted_event(
                    row[5],
                    expected_event_id=row[0],
                    expected_owner_task_id=row[1],
                    expected_seq=row[2],
                    expected_kind=row[3],
                    expected_scope=row[4],
                )
                events.append(event)

            if not events or events[0].kind != "task" or events[0].event_id != task_id:
                raise ValueError("corrupted transcript task group: missing primary task row")

            conn.execute("COMMIT")
            return events
        except TranscriptStoreError:
            self._safe_rollback(conn)
            raise
        except (sqlite3.Error, ValidationError, ValueError) as exc:
            self._safe_rollback(conn)
            self._log_store_failure("list_by_task", exc)
            raise TranscriptStoreError(
                f"Failed to read transcript task '{task_id}': {exc}"
            ) from exc
        finally:
            conn.close()

    def _connect(self, operation: str) -> sqlite3.Connection:
        """建立带超时与显式事务控制的 SQLite 连接。"""
        try:
            return sqlite3.connect(
                self._db_path,
                timeout=_BUSY_TIMEOUT_SECONDS,
                isolation_level=None,
            )
        except sqlite3.Error as exc:
            self._log_store_failure(operation, exc)
            raise TranscriptStoreError(f"Failed to open transcript database: {exc}") from exc

    def _init_schema(self) -> None:
        """初始化 transcript_events 表与索引。"""
        conn = self._connect("init_schema")
        try:
            conn.execute("BEGIN IMMEDIATE")
            conn.execute(_CREATE_TABLE_SQL)
            conn.execute(_CREATE_INDEX_SQL)
            conn.execute("COMMIT")
        except sqlite3.Error as exc:
            self._safe_rollback(conn)
            self._log_store_failure("init_schema", exc)
            raise TranscriptStoreError(f"Failed to initialize transcript schema: {exc}") from exc
        finally:
            conn.close()

    def _prepare_task_append(
        self,
        conn: sqlite3.Connection,
        event: TranscriptEvent,
    ) -> tuple[str, str, int, str]:
        """校验 task 的父任务引用并分配 event_id 与 seq=0。"""
        assert event.scope is not None
        if event.parent_task_id is not None:
            parent_row = conn.execute(
                "SELECT kind FROM transcript_events WHERE event_id = ?",
                (event.parent_task_id,),
            ).fetchone()
            if parent_row is None or parent_row[0] != "task":
                raise TranscriptTaskNotFoundError(event.parent_task_id)

        new_event_id = str(uuid4())
        return new_event_id, new_event_id, 0, event.scope

    def _prepare_child_append(
        self,
        conn: sqlite3.Connection,
        event: TranscriptEvent,
    ) -> tuple[str, str, int, str]:
        """校验 detail/result 的所属任务、作用域并分配任务内递增 seq。"""
        assert event.task_id is not None
        task_row = conn.execute(
            "SELECT kind, scope FROM transcript_events WHERE event_id = ?",
            (event.task_id,),
        ).fetchone()
        if task_row is None or task_row[0] != "task":
            raise TranscriptTaskNotFoundError(event.task_id)

        task_scope = task_row[1]
        if not isinstance(task_scope, str) or len(task_scope) == 0:
            raise TranscriptStoreError(f"Corrupted task scope for task '{event.task_id}'")

        if event.scope is not None and event.scope != task_scope:
            raise TranscriptScopeMismatchError(event.task_id, event.scope, task_scope)

        seq_row = conn.execute(
            "SELECT COALESCE(MAX(seq), -1) + 1 FROM transcript_events WHERE owner_task_id = ?",
            (event.task_id,),
        ).fetchone()
        assert seq_row is not None
        next_seq = int(seq_row[0])
        new_event_id = str(uuid4())
        return new_event_id, event.task_id, next_seq, task_scope

    def _safe_rollback(self, conn: sqlite3.Connection) -> None:
        """在连接仍处于事务中时安全回滚。"""
        if conn.in_transaction:
            try:
                conn.execute("ROLLBACK")
            except sqlite3.Error:
                logger.warning(
                    "Failed to rollback transcript transaction",
                    extra={"db_path": str(self._db_path)},
                )

    def _log_store_failure(self, operation: str, exc: Exception) -> None:
        """记录不包含原始正文与载荷的结构化存储故障诊断。"""
        logger.error(
            "Transcript sqlite store operation failed",
            extra={
                "operation": operation,
                "db_path": str(self._db_path),
                "error_type": type(exc).__name__,
            },
        )
