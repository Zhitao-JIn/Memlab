版本：v2.0.0
摘要：llm 模块 2.0 契约：迁移模型导出路径至 schemas、RunnerError 独立继承 Exception、FakeLlmRunner 与真实 runner 对齐单次工具异常继续执行契约。

# llm 模块 spec

## 变更说明（v1.0.0 -> v2.0.0）
- **不兼容路径迁移**：`memlab.llm.schema` 迁移至 `memlab.llm.schemas`。
- **独立错误根**：`RunnerError` 直接继承 `Exception`（不再继承已移除的 `MemlabError`），保留 `message`、`code` 与 `usage`。
- **工具异常约定对齐**：`FakeLlmRunner` 在单次 `memory_tool.execute(command)` 抛出普通 `Exception` 时不再立即中止，而是捕获后继续执行下一条脚本命令，与真实 runner（SDK 包装为 `is_error: true`）保持一致。

## 对外契约

### 1. 导出路径
- `memlab.llm.schemas`：`RunnerUsage`、`RunnerOutput`
- `memlab.llm.interface`：`LlmRunnerProtocol`
- `memlab.llm`（根出口懒加载）：`AnthropicToolRunner`、`FakeLlmRunner`、`RunnerError`、`RunnerBudgetExceededError`、`RunnerStoppedError`、`RunnerApiError`
- 隔离约束：单独导入 `memlab.llm.interface` 或 `memlab.llm.schemas` 时，`memlab.llm.anthropic_tool_runner`、`memlab.llm.fake_llm_runner`、`memlab.llm.errors` 与 `anthropic` 不得进入 `sys.modules`。

### 2. 数据契约
- `RunnerUsage`（`frozen=True`）：
  - `model: str`（非空）：最后已收到助手响应中的模型名；首个响应前失败时取注入的模型名。
  - `iterations: int`（`ge=0`）：按 SDK 交付的助手响应消息计数。
  - `input_tokens: int`（`ge=0`）：整个循环累计输入 token 数（含最终轮及异常停止轮）。
  - `output_tokens: int`（`ge=0`）：整个循环累计输出 token 数（含最终轮及异常停止轮）。
  - `elapsed_ms: int`（`ge=0`）：使用单调时钟度量的本次调用总耗时（毫秒）。
- `RunnerOutput`（`frozen=True`）：
  - `final_text: str`：按原顺序拼接最终助手响应中的文本块内容，无文本块时为空字符串。
  - `usage: RunnerUsage`：本次循环的累计用量与耗时。

### 3. 具名错误（`memlab.llm.errors`）
- `RunnerError(Exception)`：可捕获基类，始终携带 `message: str`、`code: str` 与 `usage: RunnerUsage`。
- `RunnerBudgetExceededError(RunnerError)`：最终响应的 `stop_reason == "tool_use"` 且已执行轮数达到 `max_iterations` 时抛出；携带 `max_iterations: int`（正整数）与 `usage`，错误码为 `"RUNNER_BUDGET_EXCEEDED"`。
- `RunnerStoppedError(RunnerError)`：退出时最终响应的 `stop_reason` 不在 `{"end_turn", "stop_sequence"}` 且不属于预算超限时抛出；携带原始 `stop_reason: str | None` 与 `usage`，错误码为 `"RUNNER_STOPPED"`。
- `RunnerApiError(RunnerError)`：SDK 异常、网络/传输异常或迭代无任何助手响应即结束时抛出；通过 `raise ... from exc` 保留因果链，首个响应前失败时 `iterations=0`、token 为零、仍记录 `elapsed_ms`，错误码为 `"RUNNER_API_ERROR"`。

### 4. 执行协议（`LlmRunnerProtocol`）
- `run(system_prompt: str, user_content: str, memory_tool: BetaAbstractMemoryTool) -> RunnerOutput`
  - 承诺：每次调用独立，不跨调用保留对话上下文；提示词作为独立 `system` 参数传入，消息列表仅含单条本次 `user_content`；始终使用本次传入的 `memory_tool`，路径与可写范围由该工具自行决定；仅当最终响应 `stop_reason` 为 `"end_turn"` 或 `"stop_sequence"` 时返回 `RunnerOutput`。
  - 失败：达到 `max_iterations` 仍请求工具调用抛出 `RunnerBudgetExceededError`；其他非成功停止原因抛出 `RunnerStoppedError`；SDK/网络异常或无响应结束抛出 `RunnerApiError`。
  - 前置：`system_prompt` 与 `user_content` 为非空字符串，`memory_tool` 为 `BetaAbstractMemoryTool`。

### 5. 实现约定
- `AnthropicToolRunner(client, model, max_tokens, max_iterations)`：
  - 外部注入同步 `Anthropic` 客户端、非空 `model`、正整数 `max_tokens` 与 `max_iterations`；模块内不读环境变量与配置，型号不设默认值。
  - 每次 `run()` 调用非流式 `client.beta.messages.tool_runner(..., thread=False)`；不追加额外重试（沿用注入客户端的重试策略），不降级。
  - 预算超限判断在 SDK 循环结束后进行；在 `anthropic==2.18.0` 下最后一轮的工具调用在循环退出前可能已执行，已发生的工具写入由工具自身管理。
- `FakeLlmRunner(commands, outcome)`：
  - 接受有序 `BetaMemoryTool20250818Command` 序列与预设 `outcome`（`RunnerOutput` 或零参返回 `RunnerError` 子类的工厂）。
  - 每次 `run()` 从首条命令开始依次调用 `memory_tool.execute(command)`；单次调用抛出普通 `Exception` 时捕获并继续执行下一条命令（保留 `BaseException` 控制流异常不被吞掉）；全部执行后返回 `RunnerOutput`（正常返回前校验输出满足 `RunnerOutput` 契约）或抛出工厂生成的 `RunnerError`。不发起 HTTP 请求。

## 非目标
- 记忆工具本身（`/memories/transcript/` 只读视图、路径防护与任务可写范围控制）。
- 具体任务提示词拼装与门面信封改版装配。
- 依赖真实远端 API 的联网集成测试。
