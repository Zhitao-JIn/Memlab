版本：v2.0.0
摘要：adapters/transcript 模块 2.0 契约：TranscriptProtocol 新增 append_result 与 list_task_records 必备方法，新增 TranscriptTaskReadError，并由 TranscriptTool 与 MockTranscriptTool 共用契约测试。

# adapters/transcript 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.transcript`（契约出口，不导入实现）：`TranscriptProtocol`、`MetadataPair`、`ViewRecord`、`TranscriptResultValue`、`TranscriptVerifier`、`AppendTaskReq`、`AppendTaskResp`、`AppendDetailReq`、`AppendDetailResp`、`AppendResultReq`、`AppendResultResp`、`ListTaskRecordsReq`、`ListTaskRecordsResp`、`SnapshotReq`、`SnapshotResp`、`TranscriptAdapterError`、`TranscriptReferenceError`、`TranscriptAppendError`、`TranscriptSnapshotError`、`TranscriptTaskReadError`、`TranscriptRefField`
- `memlab.adapters.transcript.transcript_tool`：`TranscriptTool`
- `memlab.adapters.transcript.mock`：`MockTranscriptTool`

### 2. 行为与错误翻译
- `TranscriptTool` 封装 `TranscriptSnapshotStoreProtocol`：
  - `append_task` / `append_detail` / `append_result` 将 `TranscriptTaskNotFoundError` 翻译为 `TranscriptReferenceError(task_id, field=...)`；其余存储或校验失败翻译为 `TranscriptAppendError`。`append_result` 校验估计组与验证组二选一，并返回 `event_id`、继承的 `scope` 与本条 `ViewRecord`。
  - `list_task_records` 按任务读取 `seq <= through_seq` 的有序 `ViewRecord` 元组；任务不存在或读取/转换失败翻译为 `TranscriptTaskReadError`。
  - `snapshot` 将全库 `TranscriptEvent` 转换为有序 `ViewRecord`（`task` 事件以 `event_id` 为目录 UUID，`detail`/`result` 以 `task_id` 为目录 UUID，正文为 `TranscriptEvent` 的 UTF-8 JSON 文本）；失败翻译为 `TranscriptSnapshotError`。
- `MockTranscriptTool` 实现同一 `TranscriptProtocol` 供契约测试与编排流程测试共用。
