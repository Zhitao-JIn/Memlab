"""llm runner 内部用量累计、耗时快照、输出校验与诊断日志辅助函数。"""

from __future__ import annotations

import logging
import time

from memlab.llm.schemas import RunnerOutput, RunnerUsage

logger = logging.getLogger(__name__)


class UsageAccumulator:
    """单次工具循环的用量与单调时钟耗时累加器。"""

    def __init__(self, initial_model: str) -> None:
        """初始化累加器并记录单调时钟起点。"""
        assert isinstance(initial_model, str) and initial_model.strip(), (
            "initial_model must be a non-empty string"
        )
        self._start_ns = time.monotonic_ns()
        self._model = initial_model
        self._iterations = 0
        self._input_tokens = 0
        self._output_tokens = 0

    @property
    def iterations(self) -> int:
        """返回已累计的助手响应轮数。"""
        return self._iterations

    def record_step(
        self,
        *,
        model: str | None,
        input_tokens: int,
        output_tokens: int,
    ) -> None:
        """累计单轮助手响应的轮数、token 用量与模型名。"""
        self._iterations += 1
        self._input_tokens += input_tokens
        self._output_tokens += output_tokens
        if model:
            self._model = model

    def snapshot(self) -> RunnerUsage:
        """生成当前累计用量与非负毫秒耗时的不可变快照。"""
        elapsed_ms = max(0, (time.monotonic_ns() - self._start_ns) // 1_000_000)
        return RunnerUsage(
            model=self._model,
            iterations=self._iterations,
            input_tokens=self._input_tokens,
            output_tokens=self._output_tokens,
            elapsed_ms=elapsed_ms,
        )


def assert_runner_output(output: RunnerOutput) -> None:
    """校验 runner 内部产出满足 RunnerOutput 契约（postcondition）。"""
    assert isinstance(output, RunnerOutput), "output must be a RunnerOutput"
    assert isinstance(output.final_text, str), "output.final_text must be a str"
    assert isinstance(output.usage, RunnerUsage), "output.usage must be a RunnerUsage"


def log_runner_failure(
    *,
    error_name: str,
    usage: RunnerUsage,
    reason: str | None = None,
    cause: str | None = None,
    max_iterations: int | None = None,
    stop_reason: str | None = None,
) -> None:
    """以事件名加键值字段记录 runner 失败诊断日志（不含正文与载荷）。"""
    fields: list[str] = [f"error={error_name}"]
    if reason is not None:
        fields.append(f"reason={reason}")
    if cause is not None:
        fields.append(f"cause={cause}")
    if max_iterations is not None:
        fields.append(f"max_iterations={max_iterations}")
    if stop_reason is not None or error_name == "RunnerStoppedError":
        fields.append(f"stop_reason={stop_reason!r}")
    fields.extend(
        [
            f"model={usage.model}",
            f"iterations={usage.iterations}",
            f"input_tokens={usage.input_tokens}",
            f"output_tokens={usage.output_tokens}",
            f"elapsed_ms={usage.elapsed_ms}",
        ]
    )
    logger.warning("llm_runner_failed %s", " ".join(fields))
