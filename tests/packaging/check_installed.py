"""离线校验已安装 wheel 包的配置资源、公开装配入口与 write_task/write_detail 链路。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID

from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818StrReplaceCommand,
)

import memlab
from memlab.assembly import build_memory, load_runtime_settings
from memlab.facade.schemas import VerifyResultReq, WriteDetailReq, WriteResultReq, WriteTaskReq
from memlab.llm import FakeLlmRunner
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.prompt_manager import verify_prompt_registry


class _InstalledFlowRunner:
    """在已安装包冒烟检查中处理 state、note 与 index 三类记忆命令。"""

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
        if "目标笔记路径:" in user_content:
            seq = int(
                next(
                    line for line in user_content.splitlines() if line.startswith("结果序号: ")
                ).split(": ", 1)[1]
            )
            source = next(
                line for line in user_content.splitlines() if line.startswith("结果来源: ")
            ).split(": ", 1)[1].strip()
            note_path = f"/memories/notes/{task_id}.md"
            text = f"# 任务 {task_id}\n结果序号：{seq}\n结果来源：{source}\n\n已安装包笔记。\n"
            if source == "估计":
                cmd: object = BetaMemoryTool20250818CreateCommand(
                    command="create", path=note_path, file_text=text
                )
            else:
                cmd = BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path=note_path,
                    old_str=f"结果序号：{seq - 1}\n结果来源：估计",
                    new_str=f"结果序号：{seq}\n结果来源：验证",
                )
        elif "索引路径:" in user_content:
            seq = int(
                next(
                    line for line in user_content.splitlines() if line.startswith("结果序号: ")
                ).split(": ", 1)[1]
            )
            if seq == 2:
                cmd = BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/index.md",
                    file_text=(
                        "# 记忆索引\n"
                        f"- [{task_id}](/memories/notes/{task_id}.md) | {seq} | 安装包测试\n"
                    ),
                )
            else:
                cmd = BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path="/memories/index.md",
                    old_str=f"- [{task_id}](/memories/notes/{task_id}.md) | {seq - 1} | 安装包测试",
                    new_str=f"- [{task_id}](/memories/notes/{task_id}.md) | {seq} | 安装包已验证",
                )
        else:
            state_path = Path(getattr(memory_tool, "_root_dir", "")) / "state.md"
            text = f"# 当前任务 {task_id}\n\n已从已安装包离线写入状态。\n"
            if not state_path.exists():
                cmd = BetaMemoryTool20250818CreateCommand(
                    command="create", path="/memories/state.md", file_text=text
                )
            else:
                old = state_path.read_text(encoding="utf-8")
                cmd = BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace", path="/memories/state.md", old_str=old, new_str=text
                )
        delegate = FakeLlmRunner(
            commands=[cmd],  # type: ignore[list-item]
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
    """在仓库外环境中校验已安装包导入、集中配置、提示词登记与离线写链路。"""
    pkg_file = Path(memlab.__file__).resolve()
    assert "site-packages" in str(pkg_file) or ".venv" in str(pkg_file) or "archive" in str(
        pkg_file
    ), f"Expected installed package, got {pkg_file}"

    settings = load_runtime_settings()
    assert settings.runner.max_tokens == 16000
    assert settings.runner.max_iterations == 20
    assert settings.observability.input_token_budget == 32000
    assert settings.observability.output_token_budget == 8000

    items = verify_prompt_registry()
    by_name = {item.name: item for item in items}
    assert by_name["update_state"].status == "matched"
    assert by_name["write_note"].status == "matched"
    assert by_name["update_index"].status == "matched"
    assert by_name["anthropic_memory_20250818_system_prompt"].status == "external_unverified"

    with tempfile.TemporaryDirectory() as tmp_dir:
        facade = build_memory(Path(tmp_dir), runner=_InstalledFlowRunner())
        task_resp = facade.write_task(WriteTaskReq(text="installed check", scope="pkg/test"))
        assert task_resp.error is None
        assert task_resp.usage.input_tokens == 15
        assert task_resp.usage.output_tokens == 8

        detail_resp = facade.write_detail(
            WriteDetailReq(task_id=task_resp.task_id, text="detail from wheel")
        )
        assert detail_resp.accepted is True

        result_resp = facade.write_result(
            WriteResultReq(
                task_id=task_resp.task_id,
                estimated_result="success",
                estimated_reason="ok",
            )
        )
        assert result_resp.error is None
        assert result_resp.usage.input_tokens == 45

        verify_resp = facade.verify_result(
            VerifyResultReq(
                task_id=task_resp.task_id,
                verified_result="success",
                verified_reason="verified ok",
                verifier="mechanical",
            )
        )
        assert verify_resp.error is None
        assert verify_resp.usage.input_tokens == 30
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
