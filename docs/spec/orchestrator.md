版本：v1.0.0
摘要：orchestrator 模块 1.0 契约：WriteFlow 写任务/写细节编排流程、可观测性账本与软预算告警规则，以及内置更新状态提示词。

# orchestrator 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.orchestrator`：`WriteFlow`
- `memlab.orchestrator.prompts`：`load_update_state_prompt`
- `memlab.orchestrator.observability`：`EnvelopeObserver`、`ObservationLedger`、`ObservationRecord`、`ObservationSummary`、`ObservedWriteFlow`、`ObservedTranscriptTool`、`ObservedStateUpdateTool`、`TokenBudget`、`summarize_envelope`

### 2. 流程与隔离约束
- `WriteFlow` 实现 `WriteFlowProtocol`，仅依赖注入的 `TranscriptProtocol`、`StateUpdateProtocol`、`prompt_loader` 与 `task_lock`；不直接导入业务模块（`transcript`、`llm`、`memory_tool`、`trace`）或 `anthropic` SDK。
- `write_task` 在实例锁内按序执行：
  1. `TranscriptProtocol.append_task`：父任务不存在或存储失败时抛出 `WriteTaskReferenceError` / `WritePersistenceError`，不读取快照、不加载提示词、不启动状态更新。
  2. `TranscriptProtocol.snapshot`：失败时返回已落盘 `task_id`、零用量与 `state_error`。
  3. `prompt_loader()`：加载或校验失败时返回已落盘 `task_id`、零用量与 `PROMPT_LOAD_ERROR`，跳过状态更新。
  4. `StateUpdateProtocol.update_state`：失败时返回已落盘 `task_id`、已消耗 `Usage` 与 `state_error`；成功返回 `task_id`、`Usage` 与 `state_error=None`。
- `write_detail` 直接调用 `TranscriptProtocol.append_detail`，不读取快照、不更新状态、不调用模型。

### 3. 可观测性与软预算
- `ObservedWriteFlow` 为每次调用创建独立 `call_id` 与独立 `call_usage`；每次出站信封往返共享同一 `step_id`。
- 摘要字段遵循白名单脱敏：仅记录操作名、关联 UUID、是否有父任务、文本/载荷长度、记录数与成功/失败状态；不保存正文、提示词、模型输出、原始异常消息、物理路径或元数据值。
- 模型用量仅在出站模型终态计入一次（成功与具名错误均计入）；当累计 `input_tokens > input_token_budget` 或 `output_tokens > output_token_budget` 时标记 `over_budget=True` 并发出一次结构化 warning，流程继续且不中断、不抛错。
- 账本写入 `<data_root>/observability.jsonl` 失败时仅记录脱敏 warning，不影响业务返回。
