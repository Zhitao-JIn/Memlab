"""memory_tool 模块的数据契约定义。"""

from __future__ import annotations

from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MemoryRegion(StrEnum):
    """记忆根目录下的逻辑区域标识。"""

    STATE = "state"
    NEW_TRACE = "new_trace"
    NOTES = "notes"
    INDEX = "index"
    KNOWLEDGE = "knowledge"
    TRANSCRIPT = "transcript"


_FIXED_READ_ONLY_REGIONS: frozenset[MemoryRegion] = frozenset(
    {
        MemoryRegion.NEW_TRACE,
        MemoryRegion.TRANSCRIPT,
        MemoryRegion.KNOWLEDGE,
    }
)


class MemoryScope(BaseModel):
    """单个任务实例对各记忆区域的读写权限配置。

    字段:
        read: 允许读取和列举的区域集合。
        write: 允许创建、编辑、删除和改名的区域集合（须为 read 子集且不含固定只读区域）。
    """

    model_config = ConfigDict(frozen=True)

    read: frozenset[MemoryRegion] = frozenset()
    write: frozenset[MemoryRegion] = frozenset()

    @model_validator(mode="after")
    def _validate_scope_constraints(self) -> MemoryScope:
        """校验写权限为读权限子集且不包含固定只读区域。"""
        if not self.write.issubset(self.read):
            missing = sorted(region.value for region in (self.write - self.read))
            raise ValueError(f"write regions must be a subset of read regions: {missing}")

        forbidden = self.write & _FIXED_READ_ONLY_REGIONS
        if forbidden:
            names = sorted(region.value for region in forbidden)
            raise ValueError(f"read-only regions cannot be granted write permission: {names}")

        return self


class MemoryViewRecord(BaseModel):
    """传入记忆工具只读内存视图的单条轨迹或 transcript 记录。

    字段:
        task_id: 所属任务 UUID。
        seq: 任务内非负序号（0 <= seq <= 2**63 - 1，允许稀疏）。
        text: 模型可读取的 UTF-8 文本内容。
    """

    model_config = ConfigDict(frozen=True)

    task_id: UUID
    seq: int = Field(ge=0, le=2**63 - 1)
    text: str

    @field_validator("seq", mode="before")
    @classmethod
    def _reject_bool_seq(cls, value: object) -> object:
        """拒绝将布尔值隐式转换为整数序号。"""
        if isinstance(value, bool):
            raise ValueError("seq must be a non-negative integer, not bool")
        return value
