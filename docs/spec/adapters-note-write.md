版本：v1.0.0
摘要：adapters/note_write 模块 1.0 契约：NoteWriteProtocol、NoteWriteTool、MockNoteWriteTool、信封模型与携带用量的 NoteWriteError 错误家族。

# adapters/note_write 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.note_write`（契约出口，不导入实现）：`NoteWriteProtocol`、`ResultSource`、`ViewRecord`、`WriteNoteReq`、`WriteNoteResp`、`NoteWriteError`、`NoteToolError`、`NoteRunnerError`、`NoteOutputError`
- `memlab.adapters.note_write.note_write_tool`：`NoteWriteTool`
- `memlab.adapters.note_write.mock`：`MockNoteWriteTool`

### 2. 行为与笔记校验
- `NoteWriteTool` 持有受控 `memory_root` 与 `LlmRunnerProtocol`：
  - 每次 `write_note` 构造仅读 `STATE`/`NEW_TRACE`/`NOTES`、仅写 `/memories/notes/<task_id>.md` 的 `ScopedMemoryTool`（禁止删除、改名与其他路径写入）；初始化失败抛出 `NoteToolError`（零用量）。
  - 构造仅含任务 UUID、结果序号、结果来源与虚拟路径的用户消息，调用 `runner.run` 一次；失败抛出 `NoteRunnerError`（保留下游错误码与已消耗 `Usage`）。
  - runner 正常结束后校验 `has_written` 为 True，且 `/memories/notes/<task_id>.md` 首行为 `# 任务 <task_id>`、第二行 `结果序号：<seq>`、第三行 `结果来源：估计` 或 `结果来源：验证`、第四行空行及后续非空正文；未写入、缺失或格式不合格抛出 `NoteOutputError`（保留已消耗 `Usage`）。
- `MockNoteWriteTool` 实现同一 `NoteWriteProtocol` 供契约测试与编排流程测试共用。
