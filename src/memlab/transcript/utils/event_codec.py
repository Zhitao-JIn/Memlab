"""transcript 已写入事件的 JSON 编解码与读回一致性校验工具。"""

from __future__ import annotations

import json
from datetime import datetime
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from memlab.transcript.schema import TranscriptEvent


def encode_persisted_event(event: TranscriptEvent) -> str:
    """将已补齐字段的 TranscriptEvent 序列化为 JSON 字符串（保留时区与 fold）。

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
    return json.dumps(payload, ensure_ascii=False)


def decode_persisted_event(
    raw_json: object,
    *,
    expected_event_id: object,
    expected_owner_task_id: object,
    expected_seq: object,
    expected_kind: object,
    expected_scope: object,
) -> TranscriptEvent:
    """反序列化并校验数据库读回的已写入事件与索引列的一致性。

    参数:
        raw_json: 数据库中存储的原始 JSON 载荷。
        expected_event_id: 表主键值。
        expected_owner_task_id: 表归属任务标识列值。
        expected_seq: 表任务内序号列值。
        expected_kind: 表记录种类列值。
        expected_scope: 表作用域列值。
    """
    # step 1: 校验原始载荷类型并解析 JSON（完整还原时区、ZoneInfo 与 fold）
    if not isinstance(raw_json, str):
        raise ValueError("corrupted transcript row: event_json must be str")
    parsed = json.loads(raw_json)
    if not isinstance(parsed, dict):
        raise ValueError("corrupted transcript row: event_json must decode to a JSON object")

    occurred_at_raw = parsed.get("occurred_at")
    fold_raw = parsed.pop("occurred_at_fold", None)
    tz_key_raw = parsed.pop("occurred_at_tz_key", None)
    if isinstance(occurred_at_raw, str):
        parsed["occurred_at"] = _decode_occurred_at(occurred_at_raw, fold_raw, tz_key_raw)

    event = TranscriptEvent.model_validate(parsed)

    # step 2: 拒绝仍处于待写入状态的记录
    if (
        event.event_id is None
        or event.seq is None
        or event.scope is None
        or event.occurred_at is None
    ):
        raise ValueError("corrupted transcript row: event is not in persisted state")

    # step 3: 校验索引列与反序列化模型字段完全一致
    if event.event_id != expected_event_id:
        raise ValueError("corrupted transcript row: event_id mismatch")
    if event.seq != expected_seq:
        raise ValueError("corrupted transcript row: seq mismatch")
    if event.kind != expected_kind:
        raise ValueError("corrupted transcript row: kind mismatch")
    if event.scope != expected_scope:
        raise ValueError("corrupted transcript row: scope mismatch")

    actual_owner = event.event_id if event.kind == "task" else event.task_id
    if actual_owner != expected_owner_task_id:
        raise ValueError("corrupted transcript row: owner_task_id mismatch")
    return event


def _decode_occurred_at(
    occurred_at_raw: str,
    fold_raw: object,
    tz_key_raw: object,
) -> datetime:
    """从 ISO 字符串与可选 fold/ZoneInfo 键还原完整 datetime。"""
    dt = datetime.fromisoformat(occurred_at_raw)
    fold = 0
    if fold_raw is not None:
        if not isinstance(fold_raw, int) or isinstance(fold_raw, bool) or fold_raw not in (0, 1):
            raise ValueError("corrupted transcript row: invalid occurred_at_fold")
        fold = fold_raw

    if tz_key_raw is not None:
        if not isinstance(tz_key_raw, str) or not tz_key_raw:
            raise ValueError("corrupted transcript row: invalid occurred_at_tz_key")
        try:
            tz = ZoneInfo(tz_key_raw)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError(f"corrupted transcript row: unknown timezone {tz_key_raw!r}") from exc
        return dt.replace(tzinfo=tz, fold=fold)
    return dt.replace(fold=fold)
