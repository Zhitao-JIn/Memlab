"""编排层写流程的响应组装与错误映射辅助。"""

from __future__ import annotations

from memlab.adapters.host import (
    WriteDetailResp,
    WriteFlowError,
    WritePersistenceError,
    WriteTaskReferenceError,
    WriteTaskResp,
)
from memlab.adapters.state_update import StateUpdateError
from memlab.adapters.transcript import TranscriptAdapterError, TranscriptReferenceError
from memlab.schemas import ZERO_USAGE, Usage


def translate_transcript_error(exc: TranscriptAdapterError) -> WriteFlowError:
    """将 transcript 适配层前置失败翻译为入口适配层 WriteFlowError。"""
    if isinstance(exc, TranscriptReferenceError):
        return WriteTaskReferenceError(exc.task_id, field=exc.field)
    return WritePersistenceError(exc.message)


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
        state_error=f"PROMPT_LOAD_ERROR: {type(exc).__name__}",
    )


def build_write_detail_resp() -> WriteDetailResp:
    """构造写细节成功响应。"""
    return WriteDetailResp(accepted=True)
