版本：v1.0.0
摘要：adapters/transcript 模块 1.0 契约：TranscriptProtocol、TranscriptTool、MockTranscriptTool、信封模型与 TranscriptAdapterError 错误家族。

# adapters/transcript 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.transcript`（契约出口，不导入实现）：`TranscriptProtocol`、`MetadataPair`、`ViewRecord`、`AppendTaskReq`、`AppendTaskResp`、`AppendDetailReq`、`AppendDetailResp`、`SnapshotReq`、`SnapshotResp`、`TranscriptAdapterError`、`TranscriptReferenceError`、`TranscriptAppendError`、`TranscriptSnapshotError`、`TranscriptRefField`
- `memlab.adapters.transcript.transcript_tool`：`TranscriptTool`
- `memlab.adapters.transcript.mock`：`MockTranscriptTool`

### 2. 行为与错误翻译
- `TranscriptTool` 封装 `TranscriptSnapshotStoreProtocol`：
  - `append_task` / `append_detail` 将 `TranscriptTaskNotFoundError` 翻译为 `TranscriptReferenceError(task_id, field=...)`；其余存储或校验失败翻译为 `TranscriptAppendError`。
  - `snapshot` 将全库 `TranscriptEvent` 转换为有序 `ViewRecord`（`task` 事件以 `event_id` 为目录 UUID，`detail`/`result` 以 `task_id` 为目录 UUID，正文为 `TranscriptEvent` 的 UTF-8 JSON 文本）；失败翻译为 `TranscriptSnapshotError`。
- `MockTranscriptTool` 实现同一 `TranscriptProtocol` 供契约测试与编排流程测试共用。
