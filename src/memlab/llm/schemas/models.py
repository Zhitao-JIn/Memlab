"""llm（模型工具循环）模块的数据契约定义。"""

from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field


class RunnerUsage(BaseModel):
    """单次工具循环累计的模型用量与耗时。

    字段:
        model: 实际调用的模型名称。
        iterations: 实际执行的工具循环轮数。
        input_tokens: 累计输入 token 数。
        output_tokens: 累计输出 token 数。
        elapsed_ms: 总耗时（毫秒）。
    """

    model_config = ConfigDict(frozen=True)

    model: str = Field(min_length=1)
    iterations: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    elapsed_ms: int = Field(ge=0)


class RunnerOutput(BaseModel):
    """工具循环执行完成后的结构化产出。

    字段:
        final_text: 模型最终输出的总结或检索说明。
        usage: 本次循环累计的 token 与耗时统计。
    """

    model_config = ConfigDict(frozen=True)

    final_text: str
    usage: RunnerUsage
