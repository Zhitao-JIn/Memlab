"""跨层通用的模型 token 用量值模型。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Usage(BaseModel):
    """跨层传递的模型 token 用量（非负整数，拒绝布尔隐式转换）。

    字段:
        input_tokens: 累计输入 token 数（含内部重试与失败步骤）。
        output_tokens: 累计输出 token 数（含内部重试与失败步骤）。
    """

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)

    @field_validator("input_tokens", "output_tokens", mode="before")
    @classmethod
    def _reject_bool_tokens(cls, value: object) -> object:
        """拒绝将布尔值隐式转换为 token 整数。"""
        if isinstance(value, bool):
            raise ValueError("token count must be a non-negative integer, not bool")
        return value


ZERO_USAGE = Usage(input_tokens=0, output_tokens=0)


def add_usage(left: Usage, right: Usage) -> Usage:
    """累加两份 Usage 并返回新的不可变 Usage 实例。

    承诺:
        返回 input_tokens 与 output_tokens 分别为两入参对应字段之和的 Usage。
    失败:
        入参非 Usage 实例时触发 AssertionError。
    前置:
        left 与 right 均为 Usage 实例。
    """
    assert isinstance(left, Usage), "left must be a Usage"
    assert isinstance(right, Usage), "right must be a Usage"
    return Usage(
        input_tokens=left.input_tokens + right.input_tokens,
        output_tokens=left.output_tokens + right.output_tokens,
    )
