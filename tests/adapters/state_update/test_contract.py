"""StateUpdateProtocol 共用契约测试（同时覆盖真实 StateUpdateTool 与 MockStateUpdateTool）。"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from anthropic.types.beta import BetaMemoryTool20250818CreateCommand

from memlab.adapters.state_update import (
    StateOutputError,
    StateRunnerError,
    StateToolError,
    StateUpdateProtocol,
    UpdateStateReq,
    ViewRecord,
)
from memlab.adapters.state_update.mock import MockStateUpdateTool
from memlab.adapters.state_update.state_update_tool import StateUpdateTool
from memlab.llm import FakeLlmRunner, RunnerBudgetExceededError
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.schemas import ZERO_USAGE, Usage

TASK_ID = UUID("11111111-1111-4111-8111-111111111111")


def _make_req() -> UpdateStateReq:
    return UpdateStateReq(
        task_id=TASK_ID,
        scope="level/1",
        system_prompt="update state prompt",
        new_trace=(ViewRecord(task_id=TASK_ID, seq=0, text='{"kind":"task"}'),),
        transcript=(ViewRecord(task_id=TASK_ID, seq=0, text='{"kind":"task"}'),),
    )


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_state_update_contract_success(kind: str, tmp_path: Path) -> None:
    """验证真实适配器与 mock 共用的状态更新成功契约与用量返回。"""
    adapter: StateUpdateProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/state.md",
                    file_text=f"# 当前任务 {TASK_ID}\n\n正在处理目标。\n",
                )
            ],
            outcome=RunnerOutput(
                final_text="ok",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=30,
                    output_tokens=12,
                    elapsed_ms=2,
                ),
            ),
        )
        adapter = StateUpdateTool(tmp_path, runner)
    else:
        adapter = MockStateUpdateTool(usage=Usage(input_tokens=30, output_tokens=12))

    resp = adapter.update_state(_make_req())
    assert resp.usage == Usage(input_tokens=30, output_tokens=12)
    if kind == "real":
        state_text = (tmp_path / "state.md").read_text(encoding="utf-8")
        assert state_text.startswith(f"# 当前任务 {TASK_ID}\n")


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_state_update_contract_runner_error_preserves_usage(kind: str, tmp_path: Path) -> None:
    """验证 runner 失败时抛出 StateRunnerError 并保留已消耗用量与下游错误码。"""
    expected_usage = Usage(input_tokens=45, output_tokens=18)
    adapter: StateUpdateProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[],
            outcome=lambda: RunnerBudgetExceededError(
                20,
                usage=RunnerUsage(
                    model="fake",
                    iterations=20,
                    input_tokens=45,
                    output_tokens=18,
                    elapsed_ms=5,
                ),
            ),
        )
        adapter = StateUpdateTool(tmp_path, runner)
    else:
        adapter = MockStateUpdateTool(
            error_to_raise=StateRunnerError(
                "budget exceeded",
                usage=expected_usage,
                code="RUNNER_BUDGET_EXCEEDED",
            )
        )

    with pytest.raises(StateRunnerError) as exc_info:
        adapter.update_state(_make_req())
    assert exc_info.value.usage == expected_usage
    assert exc_info.value.code == "RUNNER_BUDGET_EXCEEDED"


def test_real_state_update_tool_require_write_rejects_unmodified_state(tmp_path: Path) -> None:
    """验证 require_write=True 时即使旧 state.md 存在且格式合法，未写入也抛出 StateOutputError。"""
    (tmp_path / "state.md").write_text(f"# 当前任务 {TASK_ID}\n\n旧状态。\n", encoding="utf-8")
    adapter = StateUpdateTool(
        tmp_path,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="no-op",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=10,
                    output_tokens=4,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    req = UpdateStateReq(
        task_id=TASK_ID,
        scope="level/1",
        system_prompt="update state prompt",
        new_trace=(ViewRecord(task_id=TASK_ID, seq=0, text='{"kind":"task"}'),),
        transcript=(ViewRecord(task_id=TASK_ID, seq=0, text='{"kind":"task"}'),),
        require_write=True,
    )
    with pytest.raises(StateOutputError) as exc_info:
        adapter.update_state(req)
    assert exc_info.value.usage == Usage(input_tokens=10, output_tokens=4)


def test_real_state_update_tool_errors_on_tool_init_and_invalid_state_output(
    tmp_path: Path,
) -> None:
    """验证工具准备失败抛 StateToolError（零用量），状态文件缺失或格式不合格抛 StateOutputError。"""
    missing_root = tmp_path / "missing_root"
    bad_adapter = StateUpdateTool(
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
    with pytest.raises(StateToolError) as tool_exc:
        bad_adapter.update_state(_make_req())
    assert tool_exc.value.usage == ZERO_USAGE

    # 状态文件缺失
    mem_root = tmp_path / "mem"
    mem_root.mkdir()
    no_file_adapter = StateUpdateTool(
        mem_root,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=11,
                    output_tokens=4,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(StateOutputError) as missing_exc:
        no_file_adapter.update_state(_make_req())
    assert missing_exc.value.usage == Usage(input_tokens=11, output_tokens=4)

    # 首行错误或正文为空
    wrong_header_adapter = StateUpdateTool(
        mem_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/state.md",
                    file_text="# 错误标题\n\n正文\n",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=13,
                    output_tokens=6,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(StateOutputError) as hdr_exc:
        wrong_header_adapter.update_state(_make_req())
    assert hdr_exc.value.usage == Usage(input_tokens=13, output_tokens=6)

    (mem_root / "state.md").unlink()
    empty_body_adapter = StateUpdateTool(
        mem_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/state.md",
                    file_text=f"# 当前任务 {TASK_ID}\n\n   \n",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=17,
                    output_tokens=7,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(StateOutputError) as body_exc:
        empty_body_adapter.update_state(_make_req())
    assert body_exc.value.usage == Usage(input_tokens=17, output_tokens=7)
