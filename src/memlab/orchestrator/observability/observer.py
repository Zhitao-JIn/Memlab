"""每次门面调用独立的观测上下文、用量累计与软预算告警协调器。"""

from __future__ import annotations

import logging
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import uuid4

from memlab.orchestrator.observability.ledger import ObservationLedger
from memlab.orchestrator.observability.schemas import (
    ObservationPhase,
    ObservationRecord,
    ObservationSummary,
    TokenBudget,
)
from memlab.schemas import ZERO_USAGE, Usage, add_usage

logger = logging.getLogger(__name__)


@dataclass
class _CallContext:
    """单次门面调用的可变观测状态。"""

    call_id: str
    call_usage: Usage = field(default=ZERO_USAGE)
    budget_warned: bool = False


class EnvelopeObserver:
    """记录信封发出/返回/错误、累计单次调用 token 用量并检查软阈值。"""

    def __init__(self, ledger: ObservationLedger, budget: TokenBudget) -> None:
        """初始化信封观测器。

        承诺:
            为每次门面调用建立独立上下文，写入观测账本并在严格超过预算时记录一次 warning。
        失败:
            ledger 或 budget 类型不合法时触发 AssertionError。
        前置:
            ledger 为 ObservationLedger 实例，budget 为 TokenBudget 实例。
        """
        assert isinstance(ledger, ObservationLedger), "ledger must be an ObservationLedger"
        assert isinstance(budget, TokenBudget), "budget must be a TokenBudget"
        self._ledger = ledger
        self._budget = budget
        self._ctx_var: ContextVar[_CallContext | None] = ContextVar(
            "memlab_observation_call_ctx",
            default=None,
        )

    @contextmanager
    def call_scope(self) -> Iterator[str]:
        """为一次门面调用创建并清理独立的观测上下文。"""
        ctx = _CallContext(call_id=str(uuid4()))
        token = self._ctx_var.set(ctx)
        try:
            yield ctx.call_id
        finally:
            self._ctx_var.reset(token)

    def new_step_id(self) -> str:
        """生成单次信封往返共享的 step_id。"""
        return str(uuid4())

    def record_event(
        self,
        *,
        step_id: str,
        phase: ObservationPhase,
        envelope_name: str,
        summary: ObservationSummary,
        usage: Usage | None = None,
        count_usage: bool = False,
        include_call_usage: bool = False,
        error_type: str | None = None,
        error_code: str | None = None,
    ) -> None:
        """写入一条信封观测记录，必要时累加模型用量并触发软阈值告警。"""
        assert isinstance(summary, ObservationSummary), "summary must be an ObservationSummary"
        ctx = self._ctx_var.get()
        call_id = ctx.call_id if ctx is not None else str(uuid4())

        if ctx is not None and count_usage and usage is not None:
            ctx.call_usage = add_usage(ctx.call_usage, usage)

        over_budget = False
        recorded_call_usage: Usage | None = None
        if ctx is not None and (count_usage or include_call_usage):
            recorded_call_usage = ctx.call_usage
            over_budget = (
                ctx.call_usage.input_tokens > self._budget.input_token_budget
                or ctx.call_usage.output_tokens > self._budget.output_token_budget
            )
            if over_budget and not ctx.budget_warned:
                ctx.budget_warned = True
                logger.warning(
                    "token_budget_exceeded call_id=%s input_tokens=%d output_tokens=%d "
                    "input_budget=%d output_budget=%d",
                    call_id,
                    ctx.call_usage.input_tokens,
                    ctx.call_usage.output_tokens,
                    self._budget.input_token_budget,
                    self._budget.output_token_budget,
                )

        record = ObservationRecord(
            timestamp=datetime.now(UTC),
            call_id=call_id,
            step_id=step_id,
            phase=phase,
            envelope_name=envelope_name,
            summary=summary,
            usage=usage,
            call_usage=recorded_call_usage,
            error_type=error_type,
            error_code=error_code,
            over_budget=over_budget,
        )
        self._ledger.record(record)
