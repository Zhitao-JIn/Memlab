版本：v2.0.0
摘要：orchestrator 模块 2.0 契约：WriteFlow 构造新增 NoteWriteProtocol、IndexUpdateProtocol 与对应提示词加载器，新增 write_result 与 verify_result 编排流程、可观测性包装与三份提示词。

# orchestrator 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.orchestrator`：`WriteFlow`
- `memlab.orchestrator.prompts`：`load_update_state_prompt`、`load_write_note_prompt`、`load_update_index_prompt`
- `memlab.orchestrator.observability`：`EnvelopeObserver`、`ObservationLedger`、`ObservationRecord`、`ObservationSummary`、`ObservedWriteFlow`、`ObservedTranscriptTool`、`ObservedStateUpdateTool`、`ObservedNoteWriteTool`、`ObservedIndexUpdateTool`、`TokenBudget`、`summarize_envelope`

### 2. 流程与隔离约束
- `WriteFlow` 实现 `WriteFlowProtocol`，仅依赖注入的 `TranscriptProtocol`、`StateUpdateProtocol`、`NoteWriteProtocol`、`IndexUpdateProtocol`、三份提示词加载器与 `task_lock`；不直接导入业务模块（`transcript`、`llm`、`memory_tool`、`trace`）或 `anthropic` SDK。
- `write_task` 在共享写锁内按序执行 `append_task` -> `snapshot` -> `update_state`。
- `write_detail` 直接调用 `TranscriptProtocol.append_detail`，不读取快照、不更新状态、不调用模型。
- `write_result` 在共享写锁内按序执行：
  1. `TranscriptProtocol.append_result`（估计组）：落盘前引用无效或存储失败抛出 `WriteTaskReferenceError` / `WritePersistenceError`。
  2. `TranscriptProtocol.list_task_records(through_seq=result_seq)`：失败返回 `NOTE_WRITE_FAILED`（零用量）。
  3. 加载 `write_note.txt` 并调用 `NoteWriteProtocol.write_note`：失败返回 `NOTE_WRITE_FAILED`（保留已消耗用量）。
  4. 加载 `update_index.txt` 并调用 `IndexUpdateProtocol.update_index`：失败返回 `INDEX_UPDATE_FAILED`（累计用量）。
  5. `TranscriptProtocol.snapshot`、加载 `update_state.txt` 并调用 `StateUpdateProtocol.update_state(require_write=True)`：失败返回 `STATE_UPDATE_FAILED`（累计用量）；成功返回 `error=None` 与累计用量。
- `verify_result` 在共享写锁内执行上述第 1~4 步（结果来源为 `"verified"`），索引成功后直接返回，不读取快照、不更新状态。

### 3. 可观测性与软预算
- `ObservedWriteFlow` 为每次调用创建独立 `call_id` 与独立 `call_usage`；每次出站信封往返共享同一 `step_id`。
- 摘要字段遵循白名单脱敏：仅记录操作名、关联 UUID、结果序号/来源、长度/计数与成功/失败状态。
- 模型用量仅在出站模型终态（`ObservedStateUpdateTool`、`ObservedNoteWriteTool`、`ObservedIndexUpdateTool`）计入一次（成功与具名错误均计入）；超软阈值时标记 `over_budget=True` 并发出一次 warning，不中断业务。
