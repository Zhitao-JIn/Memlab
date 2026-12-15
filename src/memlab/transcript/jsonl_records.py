"""transcript JSONL 文件原始行编解码、时区/fold 还原与文件布局校验实现。"""

from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import ValidationError

from memlab.transcript.errors import RecordFormatError
from memlab.transcript.schemas import TranscriptEvent


def encode_persisted_event_line(event: TranscriptEvent) -> str:
    """将已补齐字段的 TranscriptEvent 序列化为单行 UTF-8 JSONL（保留时区与 fold）。

    参数:
        event: 已分配 event_id 与 seq 的已写入事件。
    """
    assert isinstance(event, TranscriptEvent), "event must be a TranscriptEvent instance"
    assert event.event_id is not None and event.seq is not None, (
        "persisted event must include event_id and seq"
    )
    assert event.scope is not None and event.occurred_at is not None, (
        "persisted event must include scope and occurred_at"
    )
    payload = event.model_dump(mode="json")
    payload["occurred_at"] = event.occurred_at.isoformat()
    payload["occurred_at_fold"] = event.occurred_at.fold
    if isinstance(event.occurred_at.tzinfo, ZoneInfo):
        payload["occurred_at_tz_key"] = event.occurred_at.tzinfo.key
    return json.dumps(payload, ensure_ascii=False) + "\n"


def read_and_validate_task_file(path: Path, expected_task_id: str) -> list[TranscriptEvent]:
    """读取并整份校验任务 JSONL 文件，返回按 seq 升序排列的已写入事件列表。

    参数:
        path: 任务 JSONL 文件路径。
        expected_task_id: 文件名对应的任务 ID。
    """
    # step 1: 严格按 UTF-8 读取并拒绝空文件或末尾半行
    raw_bytes = path.read_bytes()
    try:
        text = raw_bytes.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise RecordFormatError("invalid UTF-8 in transcript file") from exc

    if not text:
        raise RecordFormatError("empty transcript file")
    if not text.endswith("\n"):
        raise RecordFormatError("incomplete trailing line without newline")

    # step 2: 仅按 LF 分隔逐行反序列化并校验任务归属、seq 连续性与 scope 一致性
    lines = text[:-1].split("\n")
    events: list[TranscriptEvent] = []
    task_scope: str | None = None

    for idx, raw_line in enumerate(lines):
        line_no = idx + 1
        if not raw_line or not raw_line.strip():
            raise RecordFormatError("blank line in transcript file", line_no=line_no)
        event = _decode_event_line(raw_line, line_no=line_no)
        task_scope = _validate_line_layout(
            event,
            expected_seq=idx,
            expected_task_id=expected_task_id,
            task_scope=task_scope,
            line_no=line_no,
        )
        events.append(event)

    return events


def write_event_line(path: Path, event: TranscriptEvent, *, exclusive: bool) -> None:
    """将单条已写入事件编码为 JSONL 行并追加或排他创建落盘。

    参数:
        path: 目标任务 JSONL 文件路径。
        event: 已补齐字段的已写入事件。
        exclusive: 为 True 时排他创建新文件，为 False 时追加到已有文件末尾。
    """
    line = encode_persisted_event_line(event)
    mode = "x" if exclusive else "a"
    with path.open(mode, encoding="utf-8", newline="\n") as fh:
        fh.write(line)
        fh.flush()


def _decode_event_line(raw_line: str, *, line_no: int) -> TranscriptEvent:
    """反序列化单行 JSONL 并还原完整时区与 fold。"""
    try:
        parsed = json.loads(raw_line)
    except (json.JSONDecodeError, RecursionError, ValueError, TypeError) as exc:
        raise RecordFormatError("invalid JSON in transcript line", line_no=line_no) from exc

    if not isinstance(parsed, dict):
        raise RecordFormatError("transcript line must decode to a JSON object", line_no=line_no)

    seq_raw = parsed.get("seq")
    if type(seq_raw) is not int:
        raise RecordFormatError("invalid seq type in transcript line", line_no=line_no)

    occurred_at_raw = parsed.get("occurred_at")
    fold_raw = parsed.pop("occurred_at_fold", None)
    tz_key_raw = parsed.pop("occurred_at_tz_key", None)
    if isinstance(occurred_at_raw, str):
        parsed["occurred_at"] = _decode_occurred_at(
            occurred_at_raw,
            fold_raw,
            tz_key_raw,
            line_no=line_no,
        )

    try:
        event = TranscriptEvent.model_validate(parsed)
    except ValidationError as exc:
        raise RecordFormatError(
            "invalid TranscriptEvent in transcript line",
            line_no=line_no,
        ) from exc

    if (
        event.event_id is None
        or event.seq is None
        or event.scope is None
        or event.occurred_at is None
    ):
        raise RecordFormatError("event is not in persisted state", line_no=line_no)
    return event


def _validate_line_layout(
    event: TranscriptEvent,
    *,
    expected_seq: int,
    expected_task_id: str,
    task_scope: str | None,
    line_no: int,
) -> str:
    """校验单行事件与 JSONL 文件布局（seq/kind/task_id/scope）是否一致。"""
    if event.seq != expected_seq:
        raise RecordFormatError("seq mismatch with line index", line_no=line_no)

    if expected_seq == 0:
        if event.kind != "task" or event.event_id != expected_task_id:
            raise RecordFormatError("first line must be target task event", line_no=line_no)
        assert event.scope is not None
        return event.scope

    if event.kind == "task":
        raise RecordFormatError("unexpected task event after first line", line_no=line_no)
    if event.task_id != expected_task_id:
        raise RecordFormatError("child event task_id mismatch", line_no=line_no)
    if event.scope != task_scope:
        raise RecordFormatError("child event scope mismatch", line_no=line_no)
    assert task_scope is not None
    return task_scope


def _decode_occurred_at(
    occurred_at_raw: str,
    fold_raw: object,
    tz_key_raw: object,
    *,
    line_no: int,
) -> datetime:
    """从 ISO 字符串与可选 fold/ZoneInfo 键还原完整 datetime。"""
    try:
        dt = datetime.fromisoformat(occurred_at_raw)
    except ValueError as exc:
        raise RecordFormatError("invalid occurred_at timestamp", line_no=line_no) from exc

    fold = 0
    if fold_raw is not None:
        if not isinstance(fold_raw, int) or isinstance(fold_raw, bool) or fold_raw not in (0, 1):
            raise RecordFormatError("invalid occurred_at_fold", line_no=line_no)
        fold = fold_raw

    if tz_key_raw is not None:
        if not isinstance(tz_key_raw, str) or not tz_key_raw:
            raise RecordFormatError("invalid occurred_at_tz_key", line_no=line_no)
        try:
            tz = ZoneInfo(tz_key_raw)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise RecordFormatError(
                f"unknown timezone {tz_key_raw!r}",
                line_no=line_no,
            ) from exc
        return dt.replace(tzinfo=tz, fold=fold)
    return dt.replace(fold=fold)
