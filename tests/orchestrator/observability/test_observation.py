"""可观测性包装器、账本与软预算告警单元测试。"""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path

import pytest

from memlab.adapters.host import WriteDetailReq, WriteResultReq, WriteTaskReq
from memlab.adapters.index_update.mock import MockIndexUpdateTool
from memlab.adapters.note_write.mock import MockNoteWriteTool
from memlab.adapters.state_update import StateRunnerError
from memlab.adapters.state_update.mock import MockStateUpdateTool
from memlab.adapters.transcript.mock import MockTranscriptTool
from memlab.orchestrator import WriteFlow
from memlab.orchestrator.observability import (
    EnvelopeObserver,
    ObservationLedger,
    ObservationRecord,
    ObservedIndexUpdateTool,
    ObservedNoteWriteTool,
    ObservedStateUpdateTool,
    ObservedTranscriptTool,
    ObservedWriteFlow,
    TokenBudget,
)
from memlab.schemas import Usage


def _build_observed_flow(
    ledger_path: Path,
    *,
    input_budget: int = 100,
    output_budget: int = 50,
    state_tool: MockStateUpdateTool | None = None,
    note_tool: MockNoteWriteTool | None = None,
    index_tool: MockIndexUpdateTool | None = None,
) -> ObservedWriteFlow:
    ledger = ObservationLedger(ledger_path)
    observer = EnvelopeObserver(
        ledger,
        TokenBudget(input_token_budget=input_budget, output_token_budget=output_budget),
    )
    t_tool = ObservedTranscriptTool(MockTranscriptTool(), observer)
    s_tool = ObservedStateUpdateTool(state_tool or MockStateUpdateTool(), observer)
    n_tool = ObservedNoteWriteTool(note_tool or MockNoteWriteTool(), observer)
    i_tool = ObservedIndexUpdateTool(index_tool or MockIndexUpdateTool(), observer)
    return ObservedWriteFlow(
        WriteFlow(
            t_tool,
            s_tool,
            n_tool,
            i_tool,
            lambda: "SECRET_SYSTEM_PROMPT",
            lambda: "SECRET_NOTE_PROMPT",
            lambda: "SECRET_INDEX_PROMPT",
            threading.Lock(),
        ),
        observer,
    )


def test_observation_records_step_ids_sanitized_summaries_and_independent_budgets(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """验证同一步共享 step_id、摘要脱敏、阈值相等不告警、两次调用预算独立。"""
    ledger_path = tmp_path / "observability.jsonl"
    exact_budget_tool = MockStateUpdateTool(usage=Usage(input_tokens=100, output_tokens=50))
    flow = _build_observed_flow(
        ledger_path,
        input_budget=100,
        output_budget=50,
        state_tool=exact_budget_tool,
    )

    with caplog.at_level(logging.WARNING, logger="memlab.orchestrator.observability"):
        resp1 = flow.write_task(WriteTaskReq(text="SECRET_TASK_BODY", scope="s/1"))
        resp2 = flow.write_detail(WriteDetailReq(task_id=resp1.task_id, text="SECRET_DETAIL_BODY"))

    assert resp2.accepted is True
    assert not any(rec.getMessage().startswith("token_budget_exceeded") for rec in caplog.records)

    raw_bytes = ledger_path.read_bytes()
    assert b"\r" not in raw_bytes
    assert raw_bytes.endswith(b"\n")
    assert raw_bytes.count(b"\n") == 12
    raw_text = raw_bytes.decode("utf-8")
    assert "SECRET_TASK_BODY" not in raw_text
    assert "SECRET_DETAIL_BODY" not in raw_text
    assert "SECRET_SYSTEM_PROMPT" not in raw_text

    records = [
        ObservationRecord.model_validate_json(line)
        for line in raw_text.splitlines()
        if line.strip()
    ]
    assert len(records) == 12
    assert all(not item.over_budget for item in records)

    # 同一步的 request 与 response/error 使用相同 step_id
    by_step: dict[str, list[ObservationRecord]] = {}
    for item in records:
        by_step.setdefault(item.step_id, []).append(item)
    assert all(len(group) == 2 for group in by_step.values())

    # 两次调用有各自独立的 call_id
    call_ids = {item.call_id for item in records}
    assert len(call_ids) == 2


def test_observation_budget_exceeded_warns_once_and_does_not_abort_even_on_error(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """验证严格超软阈值时记标记并发一次 warning，不中断业务，失败步骤用量同样计入。"""
    ledger_path = tmp_path / "observability.jsonl"
    err_tool = MockStateUpdateTool(
        error_to_raise=StateRunnerError(
            "raw secret error text",
            usage=Usage(input_tokens=101, output_tokens=10),
            code="RUNNER_API_ERROR",
        )
    )
    flow = _build_observed_flow(
        ledger_path,
        input_budget=100,
        output_budget=50,
        state_tool=err_tool,
    )

    with caplog.at_level(logging.WARNING, logger="memlab.orchestrator.observability"):
        resp = flow.write_task(WriteTaskReq(text="task", scope="s/1"))

    assert resp.state_error is not None
    assert resp.usage == Usage(input_tokens=101, output_tokens=10)
    budget_warnings = [
        rec for rec in caplog.records if rec.getMessage().startswith("token_budget_exceeded")
    ]
    assert len(budget_warnings) == 1

    raw_text = ledger_path.read_text(encoding="utf-8")
    assert "raw secret error text" not in raw_text
    lines = [json.loads(line) for line in raw_text.splitlines() if line.strip()]
    assert any(item["over_budget"] is True for item in lines)


def test_observation_ledger_write_failure_warns_without_failing_business_call(
    tmp_path: Path,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """验证账本路径不可写时仅记脱敏 warning，业务返回与用量保持正常。"""
    occupied_path = tmp_path / "occupied_dir"
    occupied_path.mkdir()
    flow = _build_observed_flow(occupied_path)

    with caplog.at_level(logging.WARNING, logger="memlab.orchestrator.observability"):
        resp = flow.write_task(WriteTaskReq(text="task", scope="s/1"))

    assert resp.state_error is None
    assert resp.usage == Usage(input_tokens=10, output_tokens=5)
    assert any(
        rec.getMessage().startswith("observability_ledger_write_failed") for rec in caplog.records
    )


def test_observation_counts_write_result_usage_once_per_model_step(tmp_path: Path) -> None:
    """验证 write_result 三步模型用量在终态各计入一次、不重复累加。"""
    ledger_path = tmp_path / "observability.jsonl"
    flow = _build_observed_flow(
        ledger_path,
        input_budget=1000,
        output_budget=1000,
        note_tool=MockNoteWriteTool(usage=Usage(input_tokens=20, output_tokens=5)),
        index_tool=MockIndexUpdateTool(usage=Usage(input_tokens=15, output_tokens=3)),
        state_tool=MockStateUpdateTool(usage=Usage(input_tokens=10, output_tokens=2)),
    )
    task_resp = flow.write_task(WriteTaskReq(text="goal", scope="s/1"))
    res_resp = flow.write_result(
        WriteResultReq(
            task_id=task_resp.task_id,
            estimated_result="success",
            estimated_reason="SECRET_REASON_TEXT",
        )
    )
    assert res_resp.usage == Usage(input_tokens=45, output_tokens=10)
    raw_text = ledger_path.read_text(encoding="utf-8")
    assert "SECRET_REASON_TEXT" not in raw_text
    assert "SECRET_NOTE_PROMPT" not in raw_text
    assert "SECRET_INDEX_PROMPT" not in raw_text

    records = [
        ObservationRecord.model_validate_json(line)
        for line in raw_text.splitlines()
        if line.strip()
    ]
    write_result_responses = [
        rec for rec in records if rec.envelope_name == "WriteResultResp" and rec.phase == "response"
    ]
    assert len(write_result_responses) == 1
    assert write_result_responses[0].call_usage == Usage(input_tokens=45, output_tokens=10)
