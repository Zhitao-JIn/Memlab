"""离线校验已安装 wheel 包的配置资源、公开装配入口与 write_task/write_detail 链路。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID

from anthropic.types.beta import BetaMemoryTool20250818CreateCommand

import memlab
from memlab.assembly import build_memory, load_runtime_settings
from memlab.facade.schemas import WriteDetailReq, WriteTaskReq
from memlab.llm import FakeLlmRunner
from memlab.llm.schemas import RunnerOutput, RunnerUsage


class _StateCreatingRunner:
    """按实际分配的任务 UUID 写入符合首行格式要求的 /memories/state.md。"""

    def run(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: object,
    ) -> RunnerOutput:
        task_id_line = next(
            line for line in user_content.splitlines() if line.startswith("当前任务 UUID: ")
        )
        task_id = UUID(task_id_line.split(": ", 1)[1].strip())
        delegate = FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/state.md",
                    file_text=f"# 当前任务 {task_id}\n\n已从已安装包离线写入状态。\n",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake-model",
                    iterations=1,
                    input_tokens=15,
                    output_tokens=8,
                    elapsed_ms=1,
                ),
            ),
        )
        return delegate.run(system_prompt, user_content, memory_tool)  # type: ignore[arg-type]


def main() -> int:
    """在仓库外环境中校验已安装包导入、集中配置与离线写任务/写细节。"""
    pkg_file = Path(memlab.__file__).resolve()
    assert "site-packages" in str(pkg_file) or ".venv" in str(pkg_file) or "archive" in str(
        pkg_file
    ), f"Expected installed package, got {pkg_file}"

    settings = load_runtime_settings()
    assert settings.runner.max_tokens == 16000
    assert settings.runner.max_iterations == 20
    assert settings.observability.input_token_budget == 32000
    assert settings.observability.output_token_budget == 8000

    with tempfile.TemporaryDirectory() as tmp_dir:
        facade = build_memory(Path(tmp_dir), runner=_StateCreatingRunner())
        task_resp = facade.write_task(WriteTaskReq(text="installed check", scope="pkg/test"))
        assert task_resp.error is None
        assert task_resp.usage.input_tokens == 15
        assert task_resp.usage.output_tokens == 8

        detail_resp = facade.write_detail(
            WriteDetailReq(task_id=task_resp.task_id, text="detail from wheel")
        )
        assert detail_resp.accepted is True
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
