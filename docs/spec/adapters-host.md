版本：v1.0.0
摘要：adapters/host 模块 1.0 契约：HostFacade 门面入口适配器、WriteFlowProtocol 内部写流程协议、请求/响应信封与 WriteFlowError 错误家族。

# adapters/host 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.host`（契约出口，不导入实现）：`WriteFlowProtocol`、`MetadataPair`、`WriteTaskReq`、`WriteTaskResp`、`WriteDetailReq`、`WriteDetailResp`、`WriteFlowError`、`WriteTaskReferenceError`、`WritePersistenceError`、`TaskRefField`
- `memlab.adapters.host.host_facade`：`HostFacade`

### 2. 边界行为
- `HostFacade` 结构化实现 `MemoryFacadeProtocol`：
  - `write_task` 与 `write_detail` 在方法边界重新校验输入模型（拦截绕过构造的非法字段并抛出 `FacadeInvalidFieldError`），随后通过信封调用注入的 `WriteFlowProtocol`。
  - `WriteTaskReferenceError` 翻译为 `FacadeTaskNotFoundError`；`WritePersistenceError` 翻译为 `FacadeWriteError`；`WriteTaskResp.state_error` 映射为 `FacadeFailure(code="STATE_UPDATE_FAILED")`。
  - `write_result`、`verify_result`、`query` 立即抛出 `FacadeNotImplementedError(operation=...)`，不产生任何副作用。
