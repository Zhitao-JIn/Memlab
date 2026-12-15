"""TranscriptProtocol 共用契约测试（同时覆盖真实 TranscriptTool 与 MockTranscriptTool）。"""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
from uuid import UUID

import pytest

from memlab.adapters.transcript import (
    AppendDetailReq,
    AppendResultReq,
    AppendTaskReq,
    ListTaskRecordsReq,
    SnapshotReq,
    TranscriptProtocol,
    TranscriptReferenceError,
    TranscriptSnapshotError,
    TranscriptTaskReadError,
)
from memlab.adapters.transcript.mock import MockTranscriptTool
from memlab.adapters.transcript.transcript_tool import TranscriptTool
from memlab.transcript import JsonlTranscriptStore

MISSING_UUID = "99999999-9999-4999-8999-999999999999"


@pytest.fixture(params=["real", "mock"])
def make_transcript_adapter(
    request: pytest.FixtureRequest,
    tmp_path: Path,
) -> Callable[[], TranscriptProtocol]:
    """返回构建 TranscriptProtocol 实现的工厂函数。"""
    if request.param == "real":
        return lambda: TranscriptTool(JsonlTranscriptStore(tmp_path / "transcript"))
    return MockTranscriptTool


def test_transcript_adapter_contract_append_and_snapshot(
    make_transcript_adapter: Callable[[], TranscriptProtocol],
) -> None:
    """验证真实适配器与 mock 共用的任务/细节追加与快照顺序契约。"""
    adapter = make_transcript_adapter()

    empty_snap = adapter.snapshot(SnapshotReq())
    assert empty_snap.records == ()

    parent = adapter.append_task(AppendTaskReq(text="parent task", scope="s/1"))
    assert UUID(parent.task_id) == parent.record.task_id
    assert parent.record.seq == 0

    child = adapter.append_task(
        AppendTaskReq(text="child task", scope="s/1", parent_task_id=parent.task_id)
    )
    detail = adapter.append_detail(AppendDetailReq(task_id=parent.task_id, text="step 1"))
    assert UUID(detail.event_id)

    snap = adapter.snapshot(SnapshotReq())
    assert len(snap.records) == 3
    task_ids = [str(item.task_id) for item in snap.records]
    assert task_ids == sorted(task_ids)
    for tid in {parent.task_id, child.task_id}:
        seqs = [item.seq for item in snap.records if str(item.task_id) == tid]
        assert seqs == sorted(seqs)


def test_transcript_adapter_contract_reference_errors(
    make_transcript_adapter: Callable[[], TranscriptProtocol],
) -> None:
    """验证缺失父任务与所属任务均抛出 TranscriptReferenceError。"""
    adapter = make_transcript_adapter()

    with pytest.raises(TranscriptReferenceError) as parent_exc:
        adapter.append_task(
            AppendTaskReq(text="orphan", scope="s/1", parent_task_id=MISSING_UUID)
        )
    assert parent_exc.value.field == "parent_task_id"
    assert parent_exc.value.task_id == MISSING_UUID

    with pytest.raises(TranscriptReferenceError) as detail_exc:
        adapter.append_detail(AppendDetailReq(task_id=MISSING_UUID, text="orphan detail"))
    assert detail_exc.value.field == "task_id"
    assert detail_exc.value.task_id == MISSING_UUID


def test_real_transcript_tool_translates_corrupted_snapshot_error(tmp_path: Path) -> None:
    """验证真实适配器将损坏任务文件的快照读取错误翻译为 TranscriptSnapshotError。"""
    store_dir = tmp_path / "transcript"
    store = JsonlTranscriptStore(store_dir)
    adapter = TranscriptTool(store)
    resp = adapter.append_task(AppendTaskReq(text="task", scope="s/1"))
    (store_dir / f"{resp.task_id}.jsonl").write_text("{corrupt\n", encoding="utf-8")

    with pytest.raises(TranscriptSnapshotError):
        adapter.snapshot(SnapshotReq())


def test_transcript_adapter_contract_append_result_and_list_task_records(
    make_transcript_adapter: Callable[[], TranscriptProtocol],
) -> None:
    """验证真实适配器与 mock 共用的结果追加、任务轨迹裁剪读取与错误契约。"""
    adapter = make_transcript_adapter()
    task = adapter.append_task(AppendTaskReq(text="goal", scope="s/1"))
    adapter.append_detail(AppendDetailReq(task_id=task.task_id, text="step 1"))
    est = adapter.append_result(
        AppendResultReq(
            task_id=task.task_id,
            estimated_result="success",
            estimated_reason="looks good",
        )
    )
    assert est.scope == "s/1"
    assert est.record.seq == 2

    adapter.append_detail(AppendDetailReq(task_id=task.task_id, text="late detail"))
    ver = adapter.append_result(
        AppendResultReq(
            task_id=task.task_id,
            verified_result="failure",
            verified_reason="actually failed",
            verifier="mechanical",
        )
    )
    assert ver.scope == "s/1"
    assert ver.record.seq == 4

    bounded = adapter.list_task_records(ListTaskRecordsReq(task_id=task.task_id, through_seq=2))
    assert [item.seq for item in bounded.records] == [0, 1, 2]

    with pytest.raises(TranscriptReferenceError) as ref_exc:
        adapter.append_result(
            AppendResultReq(
                task_id=MISSING_UUID,
                estimated_result="unknown",
                estimated_reason="missing",
            )
        )
    assert ref_exc.value.field == "task_id"

    with pytest.raises(TranscriptTaskReadError):
        adapter.list_task_records(ListTaskRecordsReq(task_id=MISSING_UUID, through_seq=0))
