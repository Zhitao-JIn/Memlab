版本：v1.0.0
摘要：adapters/index_update 模块 1.0 契约：IndexUpdateProtocol、IndexUpdateTool、MockIndexUpdateTool、信封模型与携带用量的 IndexUpdateError 错误家族。

# adapters/index_update 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.index_update`（契约出口，不导入实现）：`IndexUpdateProtocol`、`UpdateIndexReq`、`UpdateIndexResp`、`IndexUpdateError`、`IndexToolError`、`IndexRunnerError`、`IndexOutputError`
- `memlab.adapters.index_update.index_update_tool`：`IndexUpdateTool`
- `memlab.adapters.index_update.mock`：`MockIndexUpdateTool`

### 2. 行为与索引约束
- `IndexUpdateTool` 持有受控 `memory_root` 与 `LlmRunnerProtocol`：
  - 每次 `update_index` 先预检现有 `/memories/index.md`（若存在则必须首行为 `# 记忆索引` 且后续每行符合 `- [<task_id>](/memories/notes/<task_id>.md) | <seq> | <摘要>` 且无重复 UUID）；初始化或预检失败抛出 `IndexToolError`（零用量）并保留原文件。
  - 构造 `IndexScopedMemoryTool`，仅读 `NOTES`/`INDEX`、仅允许对 `/memories/index.md` 执行创建标题与当前条目、末尾追加当前条目或原位替换当前条目，拒绝改动其他条目、重复 UUID、删除、改名与其他路径。
  - 调用 `runner.run` 一次；失败抛出 `IndexRunnerError`（保留下游错误码与已消耗 `Usage`）。
  - runner 正常结束后校验 `has_written` 为 True、当前任务条目唯一且序号匹配、其余条目文本与顺序保持；未写入或校验失败抛出 `IndexOutputError`（保留已消耗 `Usage`）。
- `MockIndexUpdateTool` 实现同一 `IndexUpdateProtocol` 供契约测试与编排流程测试共用。
