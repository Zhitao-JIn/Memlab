"""transcript 模块的数据契约定义。"""

from __future__ import annotations

from datetime import datetime
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, model_validator

TranscriptKind = Literal["task", "detail", "result"]
TranscriptResultValue = Literal["success", "failure", "unknown"]
TranscriptVerifier = Literal["dreaming", "user", "mechanical"]


class MetadataPair(BaseModel):
    """事件附带或查询筛选用的单条字符串键值对元数据。

    字段:
        key: 元数据键名（非空字符串）。
        value: 元数据值（字符串）。
    """

    model_config = ConfigDict(frozen=True)

    key: str = Field(min_length=1)
    value: str


class TranscriptEvent(BaseModel):
    """单条不可变原始轨迹事件（待写入与已写入共用契约）。

    字段:
        kind: 记录种类（task / detail / result）。
        event_id: 全局唯一 UUID 字符串；写入前为 None，写入后由存储分配。
        seq: 任务内严格递增的非负整数序号；写入前为 None，写入后由存储分配。
        scope: 作用域路径；task 必填，detail/result 写入前可省略，已写入记录必填。
        task_id: 所属任务 event_id；detail/result 必填，task 禁止填写。
        parent_task_id: 父任务 event_id；仅 task 可选填写，其余种类禁止填写。
        text: 任务描述或步骤内容；task/detail 必填，result 禁止填写。
        estimated_result: 估计结果（success / failure / unknown）；仅估计类 result 必填。
        estimated_reason: 估计理由；仅估计类 result 必填。
        verified_result: 验证结果（success / failure / unknown）；仅验证类 result 必填。
        verified_reason: 验证理由；仅验证类 result 必填。
        verifier: 验证人身份（dreaming / user / mechanical）；仅验证类 result 必填。
        metadata: 供键值对精确交集筛选（AND）的结构化元数据标签。
        payload_json: 宿主可选的序列化不透明载荷。
        occurred_at: 事件发生时间（UTC）；写入前可省略，已写入记录必填。
    """

    model_config = ConfigDict(frozen=True)

    kind: TranscriptKind
    event_id: str | None = Field(default=None, min_length=1)
    seq: int | None = Field(default=None, ge=0)
    scope: str | None = Field(default=None, min_length=1)
    task_id: str | None = Field(default=None, min_length=1)
    parent_task_id: str | None = Field(default=None, min_length=1)
    text: str | None = Field(default=None, min_length=1)
    estimated_result: TranscriptResultValue | None = None
    estimated_reason: str | None = Field(default=None, min_length=1)
    verified_result: TranscriptResultValue | None = None
    verified_reason: str | None = Field(default=None, min_length=1)
    verifier: TranscriptVerifier | None = None
    metadata: tuple[MetadataPair, ...] = ()
    payload_json: str = ""
    occurred_at: datetime | None = None

    @model_validator(mode="after")
    def _validate_contract(self) -> Self:
        """校验写入生命周期与按记录种类的字段组合约束。"""
        # step 1: 校验写入前/写入后生命周期字段完整性
        self._validate_lifecycle()
        # step 2: 按记录种类校验必填、可选与禁填字段
        if self.kind == "task":
            self._validate_task_fields()
        elif self.kind == "detail":
            self._validate_detail_fields()
        else:
            self._validate_result_fields()
        return self

    def _validate_lifecycle(self) -> None:
        """校验 event_id / seq 成对出现及已写入记录的必填元数据。"""
        if (self.event_id is None) != (self.seq is None):
            raise ValueError("event_id and seq must both be None or both be set")
        if self.event_id is not None:
            if self.scope is None:
                raise ValueError("persisted event must include scope")
            if self.occurred_at is None:
                raise ValueError("persisted event must include occurred_at")

    def _validate_task_fields(self) -> None:
        """校验 task 记录的必填与禁填字段。"""
        if self.scope is None:
            raise ValueError("task event requires scope")
        if self.text is None:
            raise ValueError("task event requires text")
        if self.task_id is not None:
            raise ValueError("task event forbids task_id")
        self._forbid_result_fields("task")

    def _validate_detail_fields(self) -> None:
        """校验 detail 记录的必填与禁填字段。"""
        if self.task_id is None:
            raise ValueError("detail event requires task_id")
        if self.text is None:
            raise ValueError("detail event requires text")
        if self.parent_task_id is not None:
            raise ValueError("detail event forbids parent_task_id")
        self._forbid_result_fields("detail")

    def _validate_result_fields(self) -> None:
        """校验 result 记录的必填、禁填与估计/验证互斥分组约束。"""
        if self.task_id is None:
            raise ValueError("result event requires task_id")
        if self.parent_task_id is not None:
            raise ValueError("result event forbids parent_task_id")
        if self.text is not None:
            raise ValueError("result event forbids text")

        has_any_estimated = (
            self.estimated_result is not None or self.estimated_reason is not None
        )
        has_all_estimated = (
            self.estimated_result is not None and self.estimated_reason is not None
        )
        has_any_verified = (
            self.verified_result is not None
            or self.verified_reason is not None
            or self.verifier is not None
        )
        has_all_verified = (
            self.verified_result is not None
            and self.verified_reason is not None
            and self.verifier is not None
        )

        if has_any_estimated and has_any_verified:
            raise ValueError("result event cannot mix estimated and verified fields")
        if not has_any_estimated and not has_any_verified:
            raise ValueError("result event must provide either estimated or verified fields")
        if has_any_estimated and not has_all_estimated:
            raise ValueError(
                "estimated result event requires both estimated_result and estimated_reason"
            )
        if has_any_verified and not has_all_verified:
            raise ValueError(
                "verified result event requires verified_result, verified_reason, and verifier"
            )

    def _forbid_result_fields(self, kind_name: str) -> None:
        """校验非 result 记录未携带任何估计或验证字段。"""
        if (
            self.estimated_result is not None
            or self.estimated_reason is not None
            or self.verified_result is not None
            or self.verified_reason is not None
            or self.verifier is not None
        ):
            raise ValueError(f"{kind_name} event forbids estimated and verified fields")
