"""NoteWriteProtocol 共用契约测试（同时覆盖真实 NoteWriteTool 与 MockNoteWriteTool）。"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from anthropic.types.beta import BetaMemoryTool20250818CreateCommand

from memlab.adapters.note_write import (
    NoteOutputError,
    NoteRunnerError,
    NoteToolError,
    NoteWriteProtocol,
    ViewRecord,
    WriteNoteReq,
)
from memlab.adapters.note_write.mock import MockNoteWriteTool
from memlab.adapters.note_write.note_write_tool import NoteWriteTool
from memlab.llm import FakeLlmRunner, RunnerBudgetExceededError
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.schemas import ZERO_USAGE, Usage

TASK_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_TASK_ID = UUID("22222222-2222-4222-8222-222222222222")


def _make_req(
    *,
    result_seq: int = 2,
    result_source: str = "estimated",
) -> WriteNoteReq:
    return WriteNoteReq(
        task_id=TASK_ID,
        result_seq=result_seq,
        result_source=result_source,  # type: ignore[arg-type]
        system_prompt="write note prompt",
        new_trace=(
            ViewRecord(task_id=TASK_ID, seq=0, text='{"kind":"task"}'),
            ViewRecord(task_id=TASK_ID, seq=result_seq, text='{"kind":"result"}'),
        ),
    )


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_note_write_contract_success(kind: str, tmp_path: Path) -> None:
    """验证真实适配器与 mock 共用的记笔记成功契约与用量返回。"""
    adapter: NoteWriteProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path=f"/memories/notes/{TASK_ID}.md",
                    file_text=(
                        f"# 任务 {TASK_ID}\n"
                        "结果序号：2\n"
                        "结果来源：估计\n"
                        "\n"
                        "任务成功完成。\n"
                    ),
                )
            ],
            outcome=RunnerOutput(
                final_text="ok",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=20,
                    output_tokens=10,
                    elapsed_ms=2,
                ),
            ),
        )
        adapter = NoteWriteTool(tmp_path, runner)
    else:
        adapter = MockNoteWriteTool(usage=Usage(input_tokens=20, output_tokens=10))

    resp = adapter.write_note(_make_req())
    assert resp.usage == Usage(input_tokens=20, output_tokens=10)
    if kind == "real":
        note_text = (tmp_path / "notes" / f"{TASK_ID}.md").read_text(encoding="utf-8")
        assert note_text.startswith(f"# 任务 {TASK_ID}\n结果序号：2\n结果来源：估计\n\n")


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_note_write_contract_runner_error_preserves_usage(kind: str, tmp_path: Path) -> None:
    """验证 runner 失败时抛出 NoteRunnerError 并保留已消耗用量与下游错误码。"""
    expected_usage = Usage(input_tokens=33, output_tokens=9)
    adapter: NoteWriteProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[],
            outcome=lambda: RunnerBudgetExceededError(
                20,
                usage=RunnerUsage(
                    model="fake",
                    iterations=20,
                    input_tokens=33,
                    output_tokens=9,
                    elapsed_ms=4,
                ),
            ),
        )
        adapter = NoteWriteTool(tmp_path, runner)
    else:
        adapter = MockNoteWriteTool(
            error_to_raise=NoteRunnerError(
                "budget exceeded",
                usage=expected_usage,
                code="RUNNER_BUDGET_EXCEEDED",
            )
        )

    with pytest.raises(NoteRunnerError) as exc_info:
        adapter.write_note(_make_req())
    assert exc_info.value.usage == expected_usage
    assert exc_info.value.code == "RUNNER_BUDGET_EXCEEDED"


def test_real_note_write_tool_errors_and_existing_note_not_reused(tmp_path: Path) -> None:
    """验证工具初始化失败零用量，且旧笔记存在但未写入或格式不合格均抛 NoteOutputError。"""
    missing_root = tmp_path / "missing"
    bad_adapter = NoteWriteTool(
        missing_root,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="ok",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=1,
                    output_tokens=1,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(NoteToolError) as tool_exc:
        bad_adapter.write_note(_make_req())
    assert tool_exc.value.usage == ZERO_USAGE

    mem_root = tmp_path / "mem"
    (mem_root / "notes").mkdir(parents=True)
    # 预置旧笔记（即使格式正确，本次未写入也不得复用）
    (mem_root / "notes" / f"{TASK_ID}.md").write_text(
        f"# 任务 {TASK_ID}\n结果序号：2\n结果来源：估计\n\n旧笔记正文。\n",
        encoding="utf-8",
    )
    noop_adapter = NoteWriteTool(
        mem_root,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=14,
                    output_tokens=5,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(NoteOutputError) as out_exc:
        noop_adapter.write_note(_make_req())
    assert out_exc.value.usage == Usage(input_tokens=14, output_tokens=5)

    # 写入其他任务笔记会被单文件权限拒绝，导致本次未写入并抛 NoteOutputError
    wrong_path_adapter = NoteWriteTool(
        mem_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path=f"/memories/notes/{OTHER_TASK_ID}.md",
                    file_text=f"# 任务 {OTHER_TASK_ID}\n结果序号：2\n结果来源：估计\n\n错路径。\n",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=18,
                    output_tokens=6,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(NoteOutputError):
        wrong_path_adapter.write_note(_make_req())
    assert not (mem_root / "notes" / f"{OTHER_TASK_ID}.md").exists()
