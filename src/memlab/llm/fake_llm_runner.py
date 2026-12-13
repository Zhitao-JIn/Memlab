"""用于测试的离线脚本化 FakeLlmRunner 实现。"""

from __future__ import annotations

import logging
from collections.abc import Callable, Sequence

from anthropic.tools import BetaAbstractMemoryTool
from anthropic.types.beta import (
    BetaMemoryTool20250818Command,
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)

from memlab.llm.errors import RunnerError
from memlab.llm.schemas import RunnerOutput
from memlab.llm.utils import assert_runner_output

logger = logging.getLogger(__name__)

_MEMORY_COMMAND_TYPES = (
    BetaMemoryTool20250818ViewCommand,
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818RenameCommand,
)


class FakeLlmRunner:
    """按预设记忆命令序列与结果/错误工厂重放执行的离线替身。"""

    def __init__(
        self,
        commands: Sequence[BetaMemoryTool20250818Command],
        outcome: RunnerOutput | Callable[[], RunnerError],
    ) -> None:
        """初始化脚本化离线 runner。

        承诺:
            每次 run() 从头依次对传入的 memory_tool 执行 commands，完成后返回预设输出
            或抛出由工厂生成的具名 RunnerError。
        失败:
            构造参数违反前置条件时触发 AssertionError。
        前置:
            commands 为 BetaMemoryTool20250818Command 序列；
            outcome 为 RunnerOutput 实例或无参返回 RunnerError 子类的可调用对象。
        """
        assert not isinstance(commands, (str, bytes)), "commands must be a sequence of commands"
        frozen_commands = tuple(commands)
        for cmd in frozen_commands:
            assert isinstance(cmd, _MEMORY_COMMAND_TYPES), (
                "each item in commands must be a BetaMemoryTool20250818Command"
            )
        assert isinstance(outcome, RunnerOutput) or callable(outcome), (
            "outcome must be a RunnerOutput or a zero-arg error factory"
        )
        self._commands = frozen_commands
        self._outcome = outcome

    def run(
        self,
        system_prompt: str,
        user_content: str,
        memory_tool: BetaAbstractMemoryTool,
    ) -> RunnerOutput:
        """按预设脚本重放记忆命令并返回预设输出或抛出预设错误。

        承诺:
            不发起网络请求；每次调用从第一条命令开始依次调用 memory_tool.execute(command)；
            单次命令抛出普通 Exception 时捕获并继续执行后续命令。
        失败:
            若预设 outcome 为错误工厂，命令执行完毕后抛出其生成的 RunnerError。
        前置:
            system_prompt 与 user_content 为非空字符串，memory_tool 为 BetaAbstractMemoryTool。
        """
        assert isinstance(system_prompt, str) and system_prompt.strip(), (
            "system_prompt must be a non-empty string"
        )
        assert isinstance(user_content, str) and user_content.strip(), (
            "user_content must be a non-empty string"
        )
        assert isinstance(memory_tool, BetaAbstractMemoryTool), (
            "memory_tool must be a BetaAbstractMemoryTool"
        )

        # step 1: 按脚本顺序重放所有记忆工具命令，普通异常记录后继续下一条
        for command in self._commands:
            try:
                memory_tool.execute(command)
            except Exception as exc:
                logger.debug(
                    "llm_fake_tool_error command=%s error_type=%s",
                    command.command,
                    type(exc).__name__,
                )

        # step 2: 校验并返回预设输出或抛出新生成的具名错误
        if isinstance(self._outcome, RunnerOutput):
            assert_runner_output(self._outcome)
            return self._outcome

        err = self._outcome()
        assert isinstance(err, RunnerError), "outcome factory must return a RunnerError instance"
        raise err
