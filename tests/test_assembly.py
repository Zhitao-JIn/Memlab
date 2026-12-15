"""通过唯一装配出口 build_memory 与 FakeLlmRunner 跑通端到端写任务与写细节测试。"""

from __future__ import annotations

import json
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast
from uuid import UUID

import pytest
from anthropic.tools import BetaAbstractMemoryTool
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)

from memlab import AssemblyError
from memlab.adapters.host.host_facade import HostFacade
from memlab.adapters.state_update.state_update_tool import StateUpdateTool
from memlab.adapters.transcript.transcript_tool import TranscriptTool
from memlab.assembly import build_memory, load_runtime_settings
from memlab.facade import (
    FacadeInvalidFieldError,
    FacadeNotImplementedError,
    FacadeTaskNotFoundError,
    FacadeWriteError,
)
from memlab.facade.schemas import (
    MetadataPair,
    QueryReq,
    VerifyResultReq,
    WriteDetailReq,
    WriteResultReq,
    WriteTaskReq,
)
from memlab.llm import FakeLlmRunner, RunnerApiError, RunnerBudgetExceededError
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.orchestrator import WriteFlow
from memlab.orchestrator.observability import (
    EnvelopeObserver,
    ObservationLedger,
    ObservedStateUpdateTool,
    ObservedTranscriptTool,
    ObservedWriteFlow,
    TokenBudget,
)
from memlab.transcript import JsonlTranscriptStore

MISSING_UUID = "99999999-9999-4999-8999-999999999999"


class _DynamicStateRunner:
    """读取 new-trace 与 transcript 快照，并按实际 task_id 创建或更新 /memories/state.md。"""

    def __init__(self, *, input_tokens: int = 20, output_tokens: int = 10) -> None:
        self._input_tokens = input_tokens
        self._output_tokens = output_tokens
        self.seen_user_contents: list[str] = []
        self.seen_new_trace_texts: list[str] = []
        self.readonly_write_rejected: list[bool] = []

    def run(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: BetaAbstractMemoryTool,
    ) -> RunnerOutput:
        assert system_prompt.strip()
        self.seen_user_contents.append(user_content)
        task_id = next(
            line.split(": ", 1)[1].strip()
            for line in user_content.splitlines()
            if line.startswith("当前任务 UUID: ")
        )

        # step 1: 读取本次新轨迹与 transcript 目录
        new_trace_view = memory_tool.execute(
            BetaMemoryTool20250818ViewCommand(
                command="view",
                path=f"/memories/new-trace/{task_id}/0.txt",
            )
        )
        assert isinstance(new_trace_view, str)
        self.seen_new_trace_texts.append(new_trace_view)
        memory_tool.execute(
            BetaMemoryTool20250818ViewCommand(command="view", path="/memories/transcript")
        )

        # step 2: 确认只读区域 transcript 禁止写入
        try:
            memory_tool.execute(
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path=f"/memories/transcript/{task_id}/99.txt",
                    file_text="illegal",
                )
            )
            self.readonly_write_rejected.append(False)
        except Exception:
            self.readonly_write_rejected.append(True)

        # step 3: 创建或更新 /memories/state.md
        try:
            existing = memory_tool.execute(
                BetaMemoryTool20250818ViewCommand(command="view", path="/memories/state.md")
            )
            assert isinstance(existing, str)
            first_line = existing.split("\n")[1].split("\t", 1)[1].rstrip("\r")
            memory_tool.execute(
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path="/memories/state.md",
                    old_str=first_line,
                    new_str=f"# 当前任务 {task_id}",
                )
            )
        except Exception:
            memory_tool.execute(
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/state.md",
                    file_text=f"# 当前任务 {task_id}\n\n当前正在执行任务。\n",
                )
            )

        return RunnerOutput(
            final_text="state updated",
            usage=RunnerUsage(
                model="fake-model",
                iterations=2,
                input_tokens=self._input_tokens,
                output_tokens=self._output_tokens,
                elapsed_ms=5,
            ),
        )


def test_build_memory_validates_arguments_and_runtime_settings(tmp_path: Path) -> None:
    """验证装配入口参数校验、集中配置数值与文件占用根路径错误。"""
    settings = load_runtime_settings()
    assert settings.runner.max_tokens == 16000
    assert settings.runner.max_iterations == 20
    assert settings.observability.input_token_budget == 32000
    assert settings.observability.output_token_budget == 8000

    with pytest.raises(ValueError):
        build_memory(tmp_path)
    with pytest.raises(ValueError):
        build_memory(tmp_path, model="  ")
    with pytest.raises(ValueError):
        build_memory(
            tmp_path,
            model="claude-test",
            runner=FakeLlmRunner(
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
    with pytest.raises(ValueError):
        build_memory(cast(Any, "not-a-path"), model="claude-test")

    occupied = tmp_path / "occupied"
    occupied.write_text("file", encoding="utf-8")
    with pytest.raises(AssemblyError):
        build_memory(
            occupied,
            runner=FakeLlmRunner(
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


def test_end_to_end_write_task_detail_reopen_and_unimplemented(tmp_path: Path) -> None:
    """验证写任务、父子独立计序、写细节继承 scope 与可选字段、重开一致性及预留方法。"""
    runner = _DynamicStateRunner(input_tokens=33, output_tokens=14)
    facade = build_memory(tmp_path, runner=runner)

    ts = datetime(2026, 12, 15, 2, 0, 0, tzinfo=UTC)
    parent_resp = facade.write_task(
        WriteTaskReq(
            text="parent goal",
            scope="game/level1",
            occurred_at=ts,
            metadata=(MetadataPair(key="k1", value="v1"), MetadataPair(key="k2", value="")),
            payload_json='{"step":0}',
        )
    )
    assert parent_resp.error is None
    assert parent_resp.usage.input_tokens == 33
    assert parent_resp.usage.output_tokens == 14
    assert runner.readonly_write_rejected == [True]
    assert (tmp_path / "state.md").read_text(encoding="utf-8").startswith(
        f"# 当前任务 {parent_resp.task_id}\n"
    )

    detail_resp = facade.write_detail(
        WriteDetailReq(
            task_id=parent_resp.task_id,
            text="step 1 detail",
            occurred_at=ts,
            metadata=(MetadataPair(key="d", value="1"),),
            payload_json='{"d":1}',
        )
    )
    assert detail_resp.accepted is True
    assert len(runner.seen_user_contents) == 1

    child_resp = facade.write_task(
        WriteTaskReq(
            text="child goal",
            scope="game/level1/sub",
            parent_task_id=parent_resp.task_id,
        )
    )
    assert child_resp.error is None
    assert child_resp.task_id != parent_resp.task_id
    assert (tmp_path / "state.md").read_text(encoding="utf-8").startswith(
        f"# 当前任务 {child_resp.task_id}\n"
    )

    # step 1: 重开存储验证落盘一致
    reopened_store = JsonlTranscriptStore(tmp_path / "transcript")
    parent_events = reopened_store.list_by_task(parent_resp.task_id)
    assert [e.seq for e in parent_events] == [0, 1]
    assert parent_events[1].scope == "game/level1"
    assert parent_events[1].payload_json == '{"d":1}'
    child_events = reopened_store.list_by_task(child_resp.task_id)
    assert [e.seq for e in child_events] == [0]
    assert child_events[0].parent_task_id == parent_resp.task_id

    # step 2: 校验观测账本为合法 JSONL
    obs_lines = (tmp_path / "observability.jsonl").read_text(encoding="utf-8").splitlines()
    assert len(obs_lines) >= 12
    for line in obs_lines:
        parsed = json.loads(line)
        assert "call_id" in parsed and "step_id" in parsed

    # step 3: 校验三个预留方法抛 FacadeNotImplementedError 且无副作用
    unimpl_cases: tuple[tuple[Any, Any, str], ...] = (
        (
            facade.write_result,
            WriteResultReq(
                task_id=parent_resp.task_id,
                estimated_result="success",
                estimated_reason="ok",
            ),
            "write_result",
        ),
        (
            facade.verify_result,
            VerifyResultReq(
                task_id=parent_resp.task_id,
                verified_result="success",
                verified_reason="ok",
                verifier="user",
            ),
            "verify_result",
        ),
        (facade.query, QueryReq(context="status"), "query"),
    )
    for fn, req_obj, op_name in unimpl_cases:
        with pytest.raises(FacadeNotImplementedError) as exc_info:
            fn(req_obj)
        assert exc_info.value.operation == op_name

    assert len(reopened_store.list_by_task(parent_resp.task_id)) == 2


def test_end_to_end_failures_and_partial_success(tmp_path: Path) -> None:
    """验证前置错误、部分成功（提示词/预算/API/状态不合格）、以及部分成功后可续写细节。"""
    runner = _DynamicStateRunner()
    facade = build_memory(tmp_path, runner=runner)

    # step 1: 绕过构造、顶层及嵌套 model_copy 注入非法/禁填字段不落盘、不调 runner
    bad_req = WriteTaskReq.model_construct(
        text="",
        scope="s",
        parent_task_id=None,
        occurred_at=None,
        metadata=(),
        payload_json="",
    )
    with pytest.raises(FacadeInvalidFieldError):
        facade.write_task(bad_req)

    bad_nested_meta = MetadataPair(key="k", value="v").model_copy(update={"key": ""})
    with pytest.raises(FacadeInvalidFieldError) as nested_exc:
        facade.write_task(WriteTaskReq(text="bad meta", scope="s/1", metadata=(bad_nested_meta,)))
    assert nested_exc.value.field == "metadata"
    assert runner.seen_user_contents == []

    valid_task = facade.write_task(WriteTaskReq(text="valid base", scope="s/base"))
    copied_detail = WriteDetailReq(task_id=valid_task.task_id, text="should not append").model_copy(
        update={"scope": "s/other"}
    )
    with pytest.raises(FacadeInvalidFieldError) as copy_exc:
        facade.write_detail(copied_detail)
    assert copy_exc.value.field == "scope"
    assert len(JsonlTranscriptStore(tmp_path / "transcript").list_by_task(valid_task.task_id)) == 1

    with pytest.raises(FacadeTaskNotFoundError) as parent_exc:
        facade.write_task(WriteTaskReq(text="orphan", scope="s", parent_task_id=MISSING_UUID))
    assert parent_exc.value.field == "parent_task_id"

    with pytest.raises(FacadeTaskNotFoundError) as detail_exc:
        facade.write_detail(WriteDetailReq(task_id=MISSING_UUID, text="orphan detail"))
    assert detail_exc.value.field == "task_id"
    assert len(runner.seen_user_contents) == 1

    # step 2: 通过依赖注入缺失提示词加载器验证任务落盘、零用量、STATE_UPDATE_FAILED 且跳过 runner
    prompt_fail_root = tmp_path / "prompt_fail"
    prompt_fail_root.mkdir()
    prompt_fail_store = JsonlTranscriptStore(prompt_fail_root / "transcript")
    prompt_fail_runner = _DynamicStateRunner()
    observer = EnvelopeObserver(
        ObservationLedger(prompt_fail_root / "observability.jsonl"),
        TokenBudget(input_token_budget=32000, output_token_budget=8000),
    )

    def _missing_prompt_loader() -> str:
        raise FileNotFoundError("missing update_state.txt")

    prompt_fail_facade = HostFacade(
        ObservedWriteFlow(
            WriteFlow(
                ObservedTranscriptTool(TranscriptTool(prompt_fail_store), observer),
                ObservedStateUpdateTool(
                    StateUpdateTool(prompt_fail_root, prompt_fail_runner),
                    observer,
                ),
                _missing_prompt_loader,
                threading.Lock(),
            ),
            observer,
        )
    )
    prompt_fail_resp = prompt_fail_facade.write_task(
        WriteTaskReq(text="task with missing prompt", scope="s/1")
    )
    assert UUID(prompt_fail_resp.task_id)
    assert prompt_fail_resp.usage.input_tokens == 0
    assert prompt_fail_resp.usage.output_tokens == 0
    assert prompt_fail_resp.error is not None
    assert prompt_fail_resp.error.code == "STATE_UPDATE_FAILED"
    assert prompt_fail_runner.seen_user_contents == []
    persisted_after_prompt_fail = prompt_fail_store.list_by_task(prompt_fail_resp.task_id)
    assert len(persisted_after_prompt_fail) == 1
    assert persisted_after_prompt_fail[0].event_id == prompt_fail_resp.task_id

    # step 3: runner 预算超限 -> 部分成功，仍返回 task_id 与用量，只写一条任务记录，可续写细节
    budget_runner = FakeLlmRunner(
        commands=[],
        outcome=lambda: RunnerBudgetExceededError(
            20,
            usage=RunnerUsage(
                model="fake",
                iterations=20,
                input_tokens=50,
                output_tokens=20,
                elapsed_ms=10,
            ),
        ),
    )
    partial_facade = build_memory(tmp_path / "partial_budget", runner=budget_runner)
    partial_resp = partial_facade.write_task(WriteTaskReq(text="will fail state", scope="s/1"))
    assert UUID(partial_resp.task_id)
    assert partial_resp.usage.input_tokens == 50
    assert partial_resp.usage.output_tokens == 20
    assert partial_resp.error is not None
    assert partial_resp.error.code == "STATE_UPDATE_FAILED"
    assert partial_facade.write_detail(
        WriteDetailReq(task_id=partial_resp.task_id, text="detail after partial")
    ).accepted is True

    # step 4: runner API 错误 -> 部分成功
    api_runner = FakeLlmRunner(
        commands=[],
        outcome=lambda: RunnerApiError(
            "network down",
            usage=RunnerUsage(
                model="fake",
                iterations=1,
                input_tokens=12,
                output_tokens=0,
                elapsed_ms=3,
            ),
        ),
    )
    api_facade = build_memory(tmp_path / "partial_api", runner=api_runner)
    api_resp = api_facade.write_task(WriteTaskReq(text="api fail", scope="s/1"))
    assert api_resp.error is not None
    assert api_resp.error.code == "STATE_UPDATE_FAILED"
    assert api_resp.usage.input_tokens == 12

    # step 5: runner 正常结束但未写 state.md -> STATE_UPDATE_FAILED
    no_state_runner = FakeLlmRunner(
        commands=[],
        outcome=RunnerOutput(
            final_text="forgot to write state",
            usage=RunnerUsage(
                model="fake",
                iterations=1,
                input_tokens=9,
                output_tokens=4,
                elapsed_ms=1,
            ),
        ),
    )
    invalid_state_facade = build_memory(tmp_path / "invalid_state", runner=no_state_runner)
    invalid_state_resp = invalid_state_facade.write_task(
        WriteTaskReq(text="no state", scope="s/1")
    )
    assert invalid_state_resp.error is not None
    assert invalid_state_resp.error.code == "STATE_UPDATE_FAILED"
    assert invalid_state_resp.usage.input_tokens == 9

    # step 6: 损坏的旧任务文件导致 snapshot 失败 -> 仍返回新落盘任务 UUID，零用量
    corrupt_root = tmp_path / "corrupt_snap"
    corrupt_facade = build_memory(corrupt_root, runner=_DynamicStateRunner())
    (corrupt_root / "transcript" / f"{MISSING_UUID}.jsonl").write_text(
        "{bad json\n",
        encoding="utf-8",
    )
    corrupt_resp = corrupt_facade.write_task(WriteTaskReq(text="new task", scope="s/1"))
    assert UUID(corrupt_resp.task_id)
    assert corrupt_resp.error is not None
    assert corrupt_resp.error.code == "STATE_UPDATE_FAILED"
    assert corrupt_resp.usage.input_tokens == 0
    assert corrupt_resp.usage.output_tokens == 0

    # step 7: 存储目录被删除/损坏导致写入前失败 -> FacadeWriteError
    bad_store_root = tmp_path / "bad_store"
    bad_store_facade = build_memory(bad_store_root, runner=_DynamicStateRunner())
    (bad_store_root / "transcript").rmdir()
    (bad_store_root / "transcript").write_text("occupied", encoding="utf-8")
    with pytest.raises(FacadeWriteError):
        bad_store_facade.write_task(WriteTaskReq(text="blocked", scope="s/1"))


def test_concurrent_write_tasks_are_serialized_on_instance(tmp_path: Path) -> None:
    """验证同一门面实例多线程并发 write_task 时按实例串行，状态文件与记录保持一致。"""
    runner = _DynamicStateRunner()
    facade = build_memory(tmp_path, runner=runner)
    results: list[str] = []
    errors: list[Exception] = []
    lock = threading.Lock()

    def _worker(idx: int) -> None:
        try:
            resp = facade.write_task(WriteTaskReq(text=f"task {idx}", scope="s/conc"))
            assert resp.error is None
            with lock:
                results.append(resp.task_id)
        except Exception as exc:  # pragma: no cover - diagnostic fallback
            with lock:
                errors.append(exc)

    threads = [threading.Thread(target=_worker, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert not errors
    assert len(results) == 4
    state_text = (tmp_path / "state.md").read_text(encoding="utf-8")
    assert state_text.startswith(f"# 当前任务 {results[-1]}\n")
