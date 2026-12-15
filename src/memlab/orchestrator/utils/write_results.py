"""编排层写流程的响应组装、用量累计与错误映射辅助。"""

from __future__ import annotations

from dataclasses import dataclass

from memlab.adapters.host import (
    VerifyResultFailure,
    VerifyResultFailureCode,
    VerifyResultResp,
    WriteDetailResp,
    WriteFlowError,
    WritePersistenceError,
    WriteResultFailure,
    WriteResultFailureCode,
    WriteResultResp,
    WriteTaskReferenceError,
    WriteTaskResp,
)
from memlab.adapters.index_update import IndexUpdateError
from memlab.adapters.note_write import NoteWriteError
from memlab.adapters.state_update import StateUpdateError
from memlab.adapters.transcript import TranscriptAdapterError, TranscriptReferenceError
from memlab.schemas import ZERO_USAGE, Usage, add_usage


@dataclass
class ResultFlowState:
    """记录单次结果/补验证编排过程中的累计用量（只放在 utils 中管理）。"""

    total_usage: Usage = ZERO_USAGE

    def add(self, usage: Usage) -> Usage:
        """累加步骤用量并更新状态。"""
        self.total_usage = add_usage(self.total_usage, usage)
        return self.total_usage


def translate_transcript_error(exc: TranscriptAdapterError) -> WriteFlowError:
    """将 transcript 适配层前置失败翻译为入口适配层 WriteFlowError。"""
    if isinstance(exc, TranscriptReferenceError):
        return WriteTaskReferenceError(exc.task_id, field=exc.field)
    return WritePersistenceError(exc.message)


def format_adapter_error_message(
    exc: TranscriptAdapterError | NoteWriteError | IndexUpdateError | StateUpdateError,
) -> str:
    """将出站适配器具名错误格式化为稳定的失败说明。"""
    return f"{exc.code}: {exc.message}"


def format_prompt_load_error_message(exc: Exception) -> str:
    """将提示词加载异常格式化为稳定的失败说明。"""
    return f"PROMPT_LOAD_ERROR: {type(exc).__name__}"


def build_state_failed_task_resp(
    task_id: str,
    usage: Usage,
    exc: TranscriptAdapterError | StateUpdateError,
) -> WriteTaskResp:
    """构造任务已落盘但状态更新阶段失败的部分成功 WriteTaskResp。"""
    return WriteTaskResp(
        task_id=task_id,
        usage=usage,
        state_error=f"{exc.code}: {exc.message}",
    )


def build_success_task_resp(task_id: str, usage: Usage) -> WriteTaskResp:
    """构造任务与状态更新均成功的 WriteTaskResp。"""
    return WriteTaskResp(
        task_id=task_id,
        usage=usage,
        state_error=None,
    )


def build_zero_usage_state_failed_resp(
    task_id: str,
    exc: TranscriptAdapterError,
) -> WriteTaskResp:
    """构造未调用模型前因快照失败的零用量部分成功 WriteTaskResp。"""
    return build_state_failed_task_resp(task_id, ZERO_USAGE, exc)


def build_prompt_load_failed_resp(task_id: str, exc: Exception) -> WriteTaskResp:
    """构造提示词加载失败时的零用量部分成功 WriteTaskResp。"""
    return WriteTaskResp(
        task_id=task_id,
        usage=ZERO_USAGE,
        state_error=format_prompt_load_error_message(exc),
    )


def build_write_detail_resp() -> WriteDetailResp:
    """构造写细节成功响应。"""
    return WriteDetailResp(accepted=True)


def build_write_result_resp(
    usage: Usage,
    *,
    error_code: WriteResultFailureCode | None = None,
    error_message: str | None = None,
) -> WriteResultResp:
    """构造写结果成功或部分成功响应。"""
    error = (
        WriteResultFailure(code=error_code, message=error_message)
        if error_code is not None and error_message is not None
        else None
    )
    return WriteResultResp(accepted=True, usage=usage, error=error)


def build_verify_result_resp(
    usage: Usage,
    *,
    error_code: VerifyResultFailureCode | None = None,
    error_message: str | None = None,
) -> VerifyResultResp:
    """构造补验证成功或部分成功响应。"""
    error = (
        VerifyResultFailure(code=error_code, message=error_message)
        if error_code is not None and error_message is not None
        else None
    )
    return VerifyResultResp(accepted=True, usage=usage, error=error)


def build_result_adapter_failure(
    state: ResultFlowState,
    code: WriteResultFailureCode,
    exc: TranscriptAdapterError | NoteWriteError | IndexUpdateError | StateUpdateError,
) -> WriteResultResp:
    """累加失败步骤用量并构造 WriteResultResp 错误响应。"""
    step_usage = getattr(exc, "usage", ZERO_USAGE)
    return build_write_result_resp(
        state.add(step_usage),
        error_code=code,
        error_message=format_adapter_error_message(exc),
    )


def build_result_prompt_failure(
    state: ResultFlowState,
    code: WriteResultFailureCode,
    exc: Exception,
) -> WriteResultResp:
    """构造提示词加载失败时的 WriteResultResp 错误响应。"""
    return build_write_result_resp(
        state.total_usage,
        error_code=code,
        error_message=format_prompt_load_error_message(exc),
    )


def build_verify_adapter_failure(
    state: ResultFlowState,
    code: VerifyResultFailureCode,
    exc: TranscriptAdapterError | NoteWriteError | IndexUpdateError,
) -> VerifyResultResp:
    """累加失败步骤用量并构造 VerifyResultResp 错误响应。"""
    step_usage = getattr(exc, "usage", ZERO_USAGE)
    return build_verify_result_resp(
        state.add(step_usage),
        error_code=code,
        error_message=format_adapter_error_message(exc),
    )


def build_verify_prompt_failure(
    state: ResultFlowState,
    code: VerifyResultFailureCode,
    exc: Exception,
) -> VerifyResultResp:
    """构造提示词加载失败时的 VerifyResultResp 错误响应。"""
    return build_verify_result_resp(
        state.total_usage,
        error_code=code,
        error_message=format_prompt_load_error_message(exc),
    )
