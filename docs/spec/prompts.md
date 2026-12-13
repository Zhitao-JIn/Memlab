版本：v1.0.0
摘要：prompts 模块初始契约定稿：定义 Prompt 模板查询与渲染公开出口及独立 PromptError 错误根。

# prompts 模块 spec

## 变更说明（v1.0.0）
- **独立错误根**：新增 `PromptError(Exception)` 作为模块自有可捕获基类，统一捕获 `PromptNotFoundError` 与 `PromptRenderError`（保留 `message`、`code` 与 `name`）。

## 对外契约

### 1. 导出路径
- `memlab.prompts`：`PromptError`、`PromptNotFoundError`、`PromptRenderError`、`PromptTemplateMeta`、`PromptRegistryFile`、`RenderedPrompt`、`load_prompt_registry`、`get_prompt_meta`、`render_write_prompt`、`render_retrieve_prompt`

### 2. 具名错误（`memlab.prompts.errors`）
- `PromptError(Exception)`：模块可捕获基类，始终携带 `message: str` 与 `code: str`。
- `PromptNotFoundError(PromptError)`：请求的 Prompt 模板未注册或模板文件缺失时抛出，携带 `name: str`，错误码为 `"PROMPT_NOT_FOUND"`。
- `PromptRenderError(PromptError)`：Prompt 注册表损坏、模板渲染缺少变量或读取失败时抛出，携带 `name: str`，错误码为 `"PROMPT_RENDER_ERROR"`。
