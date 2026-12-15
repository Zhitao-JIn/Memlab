版本：v1.1.0
摘要：adapters/state_update 模块 1.1 契约：UpdateStateReq 新增 require_write 与可选 result_seq，支持结果路径强制校验本次写入状态文件并兼容任务新轨迹目录入参。

# adapters/state_update 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.state_update`（契约出口，不导入实现）：`StateUpdateProtocol`、`ViewRecord`、`UpdateStateReq`、`UpdateStateResp`、`StateUpdateError`、`StateToolError`、`StateRunnerError`、`StateOutputError`
- `memlab.adapters.state_update.state_update_tool`：`StateUpdateTool`
- `memlab.adapters.state_update.mock`：`MockStateUpdateTool`

### 2. 行为与状态校验
- `StateUpdateTool` 持有受控 `memory_root` 与 `LlmRunnerProtocol`：
  - 每次 `update_state` 构造只读 `NEW_TRACE` / `TRANSCRIPT`、读写 `STATE` 的 `ScopedMemoryTool`（`require_write=True` 时附加 `allowed_write_path="/memories/state.md"`）；初始化失败抛出 `StateToolError`（零用量）。
  - 构造仅含当前任务 UUID、作用域、可选结果序号（`result_seq`）与新轨迹逻辑路径（单条 `seq=0` 兼容 `/memories/new-trace/<task_id>/0.txt`，结果路径传 `/memories/new-trace/<task_id>/`）的用户消息，调用 `runner.run` 一次；失败抛出 `StateRunnerError`（保留下游错误码、脱敏说明与已消耗 `Usage`）。
  - runner 正常结束后，若 `require_write=True` 则先校验 `has_written`，再通过记忆工具读取 `/memories/state.md` 校验首行 `# 当前任务 <task_id>` 与非空正文；缺失、未写入、不可读或格式不合格抛出 `StateOutputError`（保留已消耗 `Usage`）。
- `MockStateUpdateTool` 实现同一 `StateUpdateProtocol` 供契约测试与编排流程测试共用。
