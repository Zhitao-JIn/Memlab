"""IndexUpdateProtocol 共用契约测试（同时覆盖真实 IndexUpdateTool 与 MockIndexUpdateTool）。"""

from __future__ import annotations

from pathlib import Path
from uuid import UUID

import pytest
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818StrReplaceCommand,
)

from memlab.adapters.index_update import (
    IndexOutputError,
    IndexRunnerError,
    IndexToolError,
    IndexUpdateProtocol,
    UpdateIndexReq,
)
from memlab.adapters.index_update.index_update_tool import IndexUpdateTool
from memlab.adapters.index_update.mock import MockIndexUpdateTool
from memlab.llm import FakeLlmRunner, RunnerBudgetExceededError
from memlab.llm.schemas import RunnerOutput, RunnerUsage
from memlab.schemas import ZERO_USAGE, Usage

TASK_ID = UUID("11111111-1111-4111-8111-111111111111")
OTHER_TASK_ID = UUID("22222222-2222-4222-8222-222222222222")


def _make_req(*, result_seq: int = 2) -> UpdateIndexReq:
    return UpdateIndexReq(
        task_id=TASK_ID,
        result_seq=result_seq,
        system_prompt="update index prompt",
    )


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_index_update_contract_success(kind: str, tmp_path: Path) -> None:
    """验证真实适配器与 mock 共用的索引创建、追加与原位替换契约。"""
    adapter: IndexUpdateProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/index.md",
                    file_text=(
                        "# 记忆索引\n"
                        f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 任务成功\n"
                    ),
                )
            ],
            outcome=RunnerOutput(
                final_text="ok",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=16,
                    output_tokens=7,
                    elapsed_ms=2,
                ),
            ),
        )
        adapter = IndexUpdateTool(tmp_path, runner)
    else:
        adapter = MockIndexUpdateTool(usage=Usage(input_tokens=16, output_tokens=7))

    resp = adapter.update_index(_make_req())
    assert resp.usage == Usage(input_tokens=16, output_tokens=7)
    if kind == "real":
        text = (tmp_path / "index.md").read_text(encoding="utf-8")
        assert text == (
            "# 记忆索引\n"
            f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 任务成功\n"
        )


@pytest.mark.parametrize("kind", ["real", "mock"])
def test_index_update_contract_runner_error_preserves_usage(kind: str, tmp_path: Path) -> None:
    """验证 runner 失败时抛出 IndexRunnerError 并保留已消耗用量与下游错误码。"""
    expected_usage = Usage(input_tokens=21, output_tokens=8)
    adapter: IndexUpdateProtocol
    if kind == "real":
        runner = FakeLlmRunner(
            commands=[],
            outcome=lambda: RunnerBudgetExceededError(
                20,
                usage=RunnerUsage(
                    model="fake",
                    iterations=20,
                    input_tokens=21,
                    output_tokens=8,
                    elapsed_ms=4,
                ),
            ),
        )
        adapter = IndexUpdateTool(tmp_path, runner)
    else:
        adapter = MockIndexUpdateTool(
            error_to_raise=IndexRunnerError(
                "budget exceeded",
                usage=expected_usage,
                code="RUNNER_BUDGET_EXCEEDED",
            )
        )

    with pytest.raises(IndexRunnerError) as exc_info:
        adapter.update_index(_make_req())
    assert exc_info.value.usage == expected_usage
    assert exc_info.value.code == "RUNNER_BUDGET_EXCEEDED"


def test_real_index_update_tool_precheck_append_replace_and_rejects_tampering(
    tmp_path: Path,
) -> None:
    """验证原索引非法预检失败、追加与原位替换，以及越界改动被工具拒绝。"""
    # step 1: 原索引格式非法 -> IndexToolError 零用量且保留原文件
    bad_root = tmp_path / "bad_index"
    bad_root.mkdir()
    (bad_root / "index.md").write_text("# 错误标题\n", encoding="utf-8")
    bad_adapter = IndexUpdateTool(
        bad_root,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="ok",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=5,
                    output_tokens=2,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(IndexToolError) as tool_exc:
        bad_adapter.update_index(_make_req())
    assert tool_exc.value.usage == ZERO_USAGE
    assert (bad_root / "index.md").read_text(encoding="utf-8") == "# 错误标题\n"

    # step 2: 已有其他任务条目时追加当前任务条目
    mem_root = tmp_path / "mem"
    mem_root.mkdir()
    other_line = f"- [{OTHER_TASK_ID}](/memories/notes/{OTHER_TASK_ID}.md) | 1 | 其他任务"
    (mem_root / "index.md").write_text(
        f"# 记忆索引\n{other_line}\n",
        encoding="utf-8",
        newline="\n",
    )

    append_adapter = IndexUpdateTool(
        mem_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818InsertCommand(
                    command="insert",
                    path="/memories/index.md",
                    insert_line=2,
                    insert_text=f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 初次估计",
                )
            ],
            outcome=RunnerOutput(
                final_text="ok",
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
    append_adapter.update_index(_make_req(result_seq=2))
    lines = (mem_root / "index.md").read_text(encoding="utf-8").splitlines()
    assert lines == [
        "# 记忆索引",
        other_line,
        f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 初次估计",
    ]

    # step 3: 尝试篡改其他任务或删除索引时被工具拒绝，最终触发 IndexOutputError 且原索引不变
    tamper_adapter = IndexUpdateTool(
        mem_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path="/memories/index.md",
                    old_str=other_line,
                    new_str=f"- [{OTHER_TASK_ID}](/memories/notes/{OTHER_TASK_ID}.md) | 9 | 篡改",
                ),
                BetaMemoryTool20250818DeleteCommand(
                    command="delete",
                    path="/memories/index.md",
                ),
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake",
                    iterations=1,
                    input_tokens=9,
                    output_tokens=3,
                    elapsed_ms=1,
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError) as out_exc:
        tamper_adapter.update_index(_make_req(result_seq=4))
    assert out_exc.value.usage == Usage(input_tokens=9, output_tokens=3)
    assert (mem_root / "index.md").read_text(encoding="utf-8").splitlines() == lines


def test_real_index_update_tool_preserves_bytes_on_crlf_no_trailing_lf_and_precheck_failure(
    tmp_path: Path,
) -> None:
    """验证 CRLF、末行无换行及预检失败时，越界命令均不改动原索引字节。"""
    other_line = f"- [{OTHER_TASK_ID}](/memories/notes/{OTHER_TASK_ID}.md) | 1 | 其他任务"

    # step 1: CRLF 现有索引下尝试带换行符替换其他行，预校验拒绝且字节完全不变
    crlf_root = tmp_path / "crlf"
    crlf_root.mkdir()
    crlf_bytes = f"# 记忆索引\r\n{other_line}\r\n".encode()
    (crlf_root / "index.md").write_bytes(crlf_bytes)
    crlf_adapter = IndexUpdateTool(
        crlf_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path="/memories/index.md",
                    old_str=f"{other_line}\r\n",
                    new_str=(
                        f"- [{OTHER_TASK_ID}](/memories/notes/{OTHER_TASK_ID}.md) "
                        "| 9 | 篡改\r\n"
                    ),
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=8, output_tokens=2, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError):
        crlf_adapter.update_index(_make_req(result_seq=2))
    assert (crlf_root / "index.md").read_bytes() == crlf_bytes

    # step 2: 末行无换行索引下尝试越界插入与篡改，预校验拒绝且字节完全不变
    no_lf_root = tmp_path / "no_lf"
    no_lf_root.mkdir()
    no_lf_bytes = f"# 记忆索引\n{other_line}".encode()
    (no_lf_root / "index.md").write_bytes(no_lf_bytes)
    no_lf_adapter = IndexUpdateTool(
        no_lf_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818InsertCommand(
                    command="insert",
                    path="/memories/index.md",
                    insert_line=1,
                    insert_text=f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 插在前面",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=8, output_tokens=2, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError):
        no_lf_adapter.update_index(_make_req(result_seq=2))
    assert (no_lf_root / "index.md").read_bytes() == no_lf_bytes

    # step 3: 现有索引编码损坏导致预检读取失败 -> IndexToolError 零用量且保留原文件
    corrupt_root = tmp_path / "corrupt_utf8"
    corrupt_root.mkdir()
    corrupt_bytes = b"# \xff\xfeinvalid\n"
    (corrupt_root / "index.md").write_bytes(corrupt_bytes)
    corrupt_adapter = IndexUpdateTool(
        corrupt_root,
        FakeLlmRunner(
            commands=[],
            outcome=RunnerOutput(
                final_text="unused",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=5, output_tokens=1, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexToolError) as corrupt_exc:
        corrupt_adapter.update_index(_make_req(result_seq=2))
    assert corrupt_exc.value.usage == ZERO_USAGE
    assert (corrupt_root / "index.md").read_bytes() == corrupt_bytes

    # step 4: 含多余尾部空行的创建在写入前被拒绝，不落盘
    blank_create_root = tmp_path / "blank_create"
    blank_create_root.mkdir()
    blank_create_adapter = IndexUpdateTool(
        blank_create_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/index.md",
                    file_text=(
                        "# 记忆索引\n"
                        f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 多余空行\n\n"
                    ),
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=6, output_tokens=2, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError):
        blank_create_adapter.update_index(_make_req(result_seq=2))
    assert not (blank_create_root / "index.md").exists()

    # step 5: 对已有索引执行引入多余尾部空行的替换，写入前拒绝且原字节不变
    blank_edit_root = tmp_path / "blank_edit"
    blank_edit_root.mkdir()
    existing_bytes = f"# 记忆索引\n{other_line}\n".encode()
    (blank_edit_root / "index.md").write_bytes(existing_bytes)
    blank_edit_adapter = IndexUpdateTool(
        blank_edit_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path="/memories/index.md",
                    old_str=other_line,
                    new_str=(
                        f"{other_line}\n"
                        f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 多余空行\n"
                    ),
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=6, output_tokens=2, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError):
        blank_edit_adapter.update_index(_make_req(result_seq=2))
    assert (blank_edit_root / "index.md").read_bytes() == existing_bytes

    # step 6: 已有索引达到视图 999,999 行上限时，追加一条合法条目在写前被拒绝且原索引字节不变
    limit_root = tmp_path / "line_limit"
    limit_root.mkdir()
    # "# 记忆索引" + 999,997 条目 + 末尾换行符 = 999,999 行（刚好处于视图上限内）
    unique_lines = ["# 记忆索引"] + [
        f"- [{UUID(int=i + 1)}](/memories/notes/{UUID(int=i + 1)}.md) | 1 | 条目"
        for i in range(999_997)
    ]
    limit_bytes = ("\n".join(unique_lines) + "\n").encode("utf-8")
    (limit_root / "index.md").write_bytes(limit_bytes)
    limit_adapter = IndexUpdateTool(
        limit_root,
        FakeLlmRunner(
            commands=[
                BetaMemoryTool20250818InsertCommand(
                    command="insert",
                    path="/memories/index.md",
                    insert_line=len(unique_lines),
                    insert_text=f"- [{TASK_ID}](/memories/notes/{TASK_ID}.md) | 2 | 超限追加",
                )
            ],
            outcome=RunnerOutput(
                final_text="done",
                usage=RunnerUsage(
                    model="fake", iterations=1, input_tokens=6, output_tokens=2, elapsed_ms=1
                ),
            ),
        ),
    )
    with pytest.raises(IndexOutputError):
        limit_adapter.update_index(_make_req(result_seq=2))
    assert (limit_root / "index.md").read_bytes() == limit_bytes
