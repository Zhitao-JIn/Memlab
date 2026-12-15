"""封装 ScopedMemoryTool 与 LlmRunnerProtocol 的记笔记出站适配器实现。"""

from __future__ import annotations

import logging
from pathlib import Path

from memlab.adapters.note_write.errors import (
    NoteOutputError,
    NoteRunnerError,
    NoteToolError,
)
from memlab.adapters.note_write.schemas import WriteNoteReq, WriteNoteResp
from memlab.adapters.note_write.utils import (
    build_note_user_message,
    build_note_write_scope,
    note_virtual_path,
    to_memory_view_records,
    verify_note_file_output,
)
from memlab.llm import RunnerError
from memlab.llm.interface import LlmRunnerProtocol
from memlab.memory_tool import MemoryToolError, ScopedMemoryTool
from memlab.schemas import Usage

logger = logging.getLogger(__name__)


class NoteWriteTool:
    """实现 NoteWriteProtocol 的记笔记出站适配器。"""

    def __init__(self, memory_root: Path, runner: LlmRunnerProtocol) -> None:
        """初始化记笔记适配器。

        承诺:
            持有受控记忆根目录与注入的 LlmRunnerProtocol，每次调用构造仅允许写入当前任务笔记的
            ScopedMemoryTool、运行一次模型循环并校验笔记产物。
        失败:
            构造参数违反前置条件时触发 AssertionError。
        前置:
            memory_root 为 Path 实例，runner 为满足 LlmRunnerProtocol 的对象。
        """
        assert isinstance(memory_root, Path), "memory_root must be a Path"
        assert runner is not None, "runner must not be None"
        self._memory_root = memory_root
        self._runner = runner

    def write_note(self, req: WriteNoteReq) -> WriteNoteResp:
        """执行一次任务笔记写入或修订并校验输出格式。

        承诺:
            构造限定单文件写权限与新轨迹只读视图的 ScopedMemoryTool，触发一次 runner 调用，
            校验 /memories/notes/<task_id>.md 后返回累计 Usage。
        失败:
            记忆工具创建失败抛出 NoteToolError（零用量）；
            runner 失败抛出 NoteRunnerError（携带下游错误码与已消耗用量）；
            笔记未写入、缺失或格式不合格抛出 NoteOutputError（携带已消耗用量）。
        前置:
            req 为合法的 WriteNoteReq 实例。
        """
        assert isinstance(req, WriteNoteReq), "req must be a WriteNoteReq"

        # step 1: 构造限定单文件写权限与新轨迹只读视图的 ScopedMemoryTool
        try:
            memory_tool = ScopedMemoryTool(
                self._memory_root,
                build_note_write_scope(),
                new_trace=to_memory_view_records(req.new_trace),
                allowed_write_path=note_virtual_path(req.task_id),
            )
        except MemoryToolError as exc:
            logger.warning("note_write_tool_init_failed error_code=%s", exc.code)
            raise NoteToolError(f"Failed to initialize memory tool: {exc.code}") from exc

        # step 2: 调用 runner 执行一次独立记笔记循环
        user_message = build_note_user_message(req.task_id, req.result_seq, req.result_source)
        try:
            output = self._runner.run(req.system_prompt, user_message, memory_tool)
        except RunnerError as exc:
            usage = Usage(
                input_tokens=exc.usage.input_tokens,
                output_tokens=exc.usage.output_tokens,
            )
            logger.warning("note_write_runner_failed error_code=%s", exc.code)
            raise NoteRunnerError(
                f"Note write runner failed ({exc.code})",
                usage=usage,
                code=exc.code,
            ) from exc

        usage = Usage(
            input_tokens=output.usage.input_tokens,
            output_tokens=output.usage.output_tokens,
        )

        # step 3: 校验本次笔记写入标志及标题、结果序号、结果来源与非空正文
        failure_reason = verify_note_file_output(
            memory_tool,
            req.task_id,
            req.result_seq,
            req.result_source,
        )
        if failure_reason is not None:
            logger.warning("note_write_output_invalid task_id=%s", req.task_id)
            raise NoteOutputError(failure_reason, usage=usage)

        resp = WriteNoteResp(usage=usage)
        assert isinstance(resp, WriteNoteResp), "write_note must return WriteNoteResp"
        return resp
