版本：v1.0.0
摘要：assembly 模块 1.0 契约：唯一装配入口 build_memory、集中运行配置加载校验，以及离线注入与真实模型模式边界。

# assembly 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.assembly`：`build_memory`、`load_runtime_settings`、`RuntimeSettings`
- `memlab`（根出口懒加载）：`AssemblyError`

### 2. 公开接口
- `build_memory(data_root: Path, *, model: str | None = None, runner: LlmRunnerProtocol | None = None) -> MemoryFacadeProtocol`
  - 真实模式（`runner is None`）：必须提供非空 `model`，装配函数读取 `config/runtime/settings.json` 中的 `runner.max_tokens=16000`、`runner.max_iterations=20`、`observability.input_token_budget=32000`、`observability.output_token_budget=8000`，构造 `Anthropic` 客户端与 `AnthropicToolRunner`。
  - 离线/测试模式（`runner is not None`）：必须省略 `model`（`model is None`），不构造 Anthropic 客户端、不读取模型凭据。
  - 参数组合不合法或 `data_root` 非有效 `Path` 时抛出 `ValueError`；配置加载、目录初始化或依赖创建失败时抛出 `AssemblyError`。提示词模板读取能力以 `load_update_state_prompt` 注入编排层，在 `write_task` 追加成功后按需加载；加载失败时返回已落盘 UUID、零用量与 `STATE_UPDATE_FAILED`。
  - 装配顺序：`JsonlTranscriptStore` -> `TranscriptTool` / `StateUpdateTool` -> `Observed*` 包装与 `ObservationLedger` -> `WriteFlow`（配实例级 `threading.Lock`）-> `HostFacade`。
- 数据根目录文件布局：
  - `<data_root>/state.md`：UTF-8 Markdown 状态文件，首个成功更新时创建。
  - `<data_root>/transcript/<task_id>.jsonl`：只追加原始轨迹存储。
  - `<data_root>/observability.jsonl`：编排层信封可观测性账本。
