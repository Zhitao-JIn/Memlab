"""封装 ScopedMemoryTool 与 LlmRunnerProtocol 的状态更新出站适配器实现。"""

from __future__ import annotations

import logging
from pathlib import Path

from memlab.adapters.state_update.errors import (
    StateOutputError,
    StateRunnerError,
    StateToolError,
)
from memlab.adapters.state_update.schemas import UpdateStateReq, UpdateStateResp
from memlab.adapters.state_update.utils.state_output import verify_state_file_output
from memlab.adapters.state_update.utils.tool_input import (
    build_state_update_scope,
    build_user_message,
    to_memory_view_records,
)
from memlab.llm import RunnerError
from memlab.llm.interface import LlmRunnerProtocol
from memlab.memory_tool import MemoryToolError, ScopedMemoryTool
from memlab.schemas import Usage

logger = logging.getLogger(__name__)


class StateUpdateTool:
    """实现 StateUpdateProtocol 的状态更新出站适配器。"""

    def __init__(self, memory_root: Path, runner: LlmRunnerProtocol) -> None:
        """初始化状态更新适配器。

        承诺:
            持有受控记忆根目录与注入的 LlmRunnerProtocol，在每次调用时构造限定权限的
            记忆工具、运行一次模型循环并校验状态文件输出。
        失败:
            构造参数违反前置条件时触发 AssertionError。
        前置:
            memory_root 为 Path 实例，runner 为满足 LlmRunnerProtocol 的对象。
        """
        assert isinstance(memory_root, Path), "memory_root must be a Path"
        assert runner is not None, "runner must not be None"
        self._memory_root = memory_root
        self._runner = runner

    def update_state(self, req: UpdateStateReq) -> UpdateStateResp:
        """执行一次状态文件更新并校验首行与正文格式。

        承诺:
            创建限定权限与只读视图的 ScopedMemoryTool，触发一次 runner 调用，
            校验 /memories/state.md 后返回累计 Usage。
        失败:
            记忆工具创建失败抛出 StateToolError（零用量）；
            runner 失败抛出 StateRunnerError（携带下游错误码与已消耗用量）；
            状态文件缺失或格式不合格抛出 StateOutputError（携带已消耗用量）。
        前置:
            req 为合法的 UpdateStateReq 实例。
        """
        assert isinstance(req, UpdateStateReq), "req must be an UpdateStateReq"

        # step 1: 构造限定读写权限与只读视图的 ScopedMemoryTool
        allowed_write_path = "/memories/state.md" if req.require_write else None
        try:
            memory_tool = ScopedMemoryTool(
                self._memory_root,
                build_state_update_scope(),
                new_trace=to_memory_view_records(req.new_trace),
                transcript=to_memory_view_records(req.transcript),
                allowed_write_path=allowed_write_path,
            )
        except MemoryToolError as exc:
            logger.warning("state_update_tool_init_failed error_code=%s", exc.code)
            raise StateToolError(f"Failed to initialize memory tool: {exc.code}") from exc

        # step 2: 调用 runner 执行一次独立状态更新循环
        trace_path = (
            f"/memories/new-trace/{req.task_id}/"
            if req.require_write or len(req.new_trace) != 1 or req.new_trace[0].seq != 0
            else f"/memories/new-trace/{req.task_id}/0.txt"
        )
        user_message = build_user_message(
            req.task_id,
            req.scope,
            trace_path=trace_path,
            result_seq=req.result_seq,
        )
        try:
            output = self._runner.run(req.system_prompt, user_message, memory_tool)
        except RunnerError as exc:
            usage = Usage(
                input_tokens=exc.usage.input_tokens,
                output_tokens=exc.usage.output_tokens,
            )
            logger.warning("state_update_runner_failed error_code=%s", exc.code)
            raise StateRunnerError(
                f"State update runner failed ({exc.code})",
                usage=usage,
                code=exc.code,
            ) from exc

        usage = Usage(
            input_tokens=output.usage.input_tokens,
            output_tokens=output.usage.output_tokens,
        )

        # step 3: 若要求本次写入则校验写入标志，并通过记忆工具校验 /memories/state.md 首行与非空正文
        if req.require_write and not memory_tool.has_written:
            logger.warning("state_update_output_not_written task_id=%s", req.task_id)
            raise StateOutputError(
                "State file /memories/state.md was not written during this update",
                usage=usage,
            )

        failure_reason = verify_state_file_output(memory_tool, req.task_id)
        if failure_reason is not None:
            logger.warning("state_update_output_invalid task_id=%s", req.task_id)
            raise StateOutputError(failure_reason, usage=usage)

        resp = UpdateStateResp(usage=usage)
        assert isinstance(resp, UpdateStateResp), "update_state must return UpdateStateResp"
        return resp
