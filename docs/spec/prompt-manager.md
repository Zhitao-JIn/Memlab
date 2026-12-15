版本：v1.0.0
摘要：prompt_manager 模块 1.0 契约：离线提示词登记校验、支持 local 与 external 条目及 CLI 退出码约定。

# prompt_manager 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.prompt_manager`：`PromptCheckItem`、`PromptCheckStatus`、`PromptEntry`、`PromptKind`、`PromptRegistryDocument`、`PromptRegistryError`、`verify_prompt_registry`
- `memlab.prompt_manager.__main__`：`main`

### 2. 登记与校验行为
- 登记清单位于 `config/prompts/prompts.yaml`（安装态读 `memlab/_config/prompts/prompts.yaml`），采用严格 JSON 子集。
- `kind="local"` 条目要求 `path` 并禁止 `external_id`，逐字节读取模板并计算 SHA-256，返回 `status="matched"` 或 `"changed"`；模板缺失或不可读抛出 `PromptRegistryError`（CLI 返回 1）。
- `kind="external"` 条目要求 `external_id` 并禁止 `path`，仅校验登记字段与 64 位小写十六进制参考指纹格式，不访问网络或寻找本地模板文件，返回 `status="external_unverified"` 与 `actual_sha256=None`（CLI 输出参考指纹并返回 0）。
