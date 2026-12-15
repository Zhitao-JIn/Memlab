"""封装 IndexScopedMemoryTool 与 LlmRunnerProtocol 的索引更新出站适配器实现。"""

from __future__ import annotations

import logging
from pathlib import Path

from memlab.adapters.index_update.errors import (
    IndexOutputError,
    IndexRunnerError,
    IndexToolError,
)
from memlab.adapters.index_update.schemas import UpdateIndexReq, UpdateIndexResp
from memlab.adapters.index_update.utils import (
    IndexScopedMemoryTool,
    build_index_update_scope,
    build_index_user_message,
    inspect_existing_index,
    verify_index_file_output,
)
from memlab.llm import RunnerError
from memlab.llm.interface import LlmRunnerProtocol
from memlab.memory_tool import MemoryToolError, ScopedMemoryTool
from memlab.schemas import Usage

logger = logging.getLogger(__name__)


class IndexUpdateTool:
    """实现 IndexUpdateProtocol 的记忆索引更新出站适配器。"""

    def __init__(self, memory_root: Path, runner: LlmRunnerProtocol) -> None:
        """初始化索引更新适配器。

        承诺:
            持有受控记忆根目录与注入的 LlmRunnerProtocol，每次调用预检原索引后构造
            IndexScopedMemoryTool、运行一次模型循环并校验索引产物。
        失败:
            构造参数违反前置条件时触发 AssertionError。
        前置:
            memory_root 为 Path 实例，runner 为满足 LlmRunnerProtocol 的对象。
        """
        assert isinstance(memory_root, Path), "memory_root must be a Path"
        assert runner is not None, "runner must not be None"
        self._memory_root = memory_root
        self._runner = runner

    def update_index(self, req: UpdateIndexReq) -> UpdateIndexResp:
        """执行一次记忆索引更新并校验条目唯一性与其余条目保留。

        承诺:
            预检现有 /memories/index.md 后构造受控记忆工具并触发一次 runner 调用，
            校验更新后的索引文件后返回累计 Usage。
        失败:
            记忆工具初始化或原索引预检失败抛出 IndexToolError（零用量）；
            runner 失败抛出 IndexRunnerError（携带下游错误码与已消耗用量）；
            索引未写入、缺失或校验失败抛出 IndexOutputError（携带已消耗用量）。
        前置:
            req 为合法的 UpdateIndexReq 实例。
        """
        assert isinstance(req, UpdateIndexReq), "req must be an UpdateIndexReq"

        # step 1: 预检根目录与现有 /memories/index.md 格式并构造受控记忆工具
        try:
            probe_tool = ScopedMemoryTool(
                self._memory_root,
                build_index_update_scope(),
            )
            before_entries = inspect_existing_index(probe_tool)
            memory_tool = IndexScopedMemoryTool(
                self._memory_root,
                target_task_id=req.task_id,
                target_seq=req.result_seq,
                baseline_entries=before_entries,
            )
        except (MemoryToolError, ValueError) as exc:
            logger.warning("index_update_tool_init_failed error_type=%s", type(exc).__name__)
            raise IndexToolError(
                "Failed to initialize index memory tool or precheck index"
            ) from exc

        # step 2: 调用 runner 执行一次独立索引更新循环
        user_message = build_index_user_message(req.task_id, req.result_seq)
        try:
            output = self._runner.run(req.system_prompt, user_message, memory_tool)
        except RunnerError as exc:
            usage = Usage(
                input_tokens=exc.usage.input_tokens,
                output_tokens=exc.usage.output_tokens,
            )
            logger.warning("index_update_runner_failed error_code=%s", exc.code)
            raise IndexRunnerError(
                f"Index update runner failed ({exc.code})",
                usage=usage,
                code=exc.code,
            ) from exc

        usage = Usage(
            input_tokens=output.usage.input_tokens,
            output_tokens=output.usage.output_tokens,
        )

        # step 3: 校验本次索引写入标志、唯一目标条目与原有条目保留
        failure_reason = verify_index_file_output(
            memory_tool,
            before_entries=before_entries,
            target_task_id=req.task_id,
            target_seq=req.result_seq,
        )
        if failure_reason is not None:
            logger.warning("index_update_output_invalid task_id=%s", req.task_id)
            raise IndexOutputError(failure_reason, usage=usage)

        resp = UpdateIndexResp(usage=usage)
        assert isinstance(resp, UpdateIndexResp), "update_index must return UpdateIndexResp"
        return resp
