版本：v2.0.0
摘要：adapters/host 模块 2.0 契约：WriteFlowProtocol 新增 write_result 与 verify_result 必备方法，HostFacade 启用结果写入与补验证映射，仅 query 保留 FacadeNotImplementedError。

# adapters/host 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.adapters.host`（契约出口，不导入实现）：`WriteFlowProtocol`、`MetadataPair`、`ResultValue`、`Verifier`、`WriteTaskReq`、`WriteTaskResp`、`WriteDetailReq`、`WriteDetailResp`、`WriteResultFailureCode`、`WriteResultFailure`、`WriteResultReq`、`WriteResultResp`、`VerifyResultFailureCode`、`VerifyResultFailure`、`VerifyResultReq`、`VerifyResultResp`、`WriteFlowError`、`WriteTaskReferenceError`、`WritePersistenceError`、`TaskRefField`
- `memlab.adapters.host.host_facade`：`HostFacade`

### 2. 边界行为
- `HostFacade` 结构化实现 `MemoryFacadeProtocol`：
  - `write_task`、`write_detail`、`write_result`、`verify_result` 均在方法边界重新校验输入模型（拦截绕过构造的非法字段并抛出 `FacadeInvalidFieldError`），随后通过信封调用注入的 `WriteFlowProtocol`。
  - `WriteTaskReferenceError` 翻译为 `FacadeTaskNotFoundError`；`WritePersistenceError` 翻译为 `FacadeWriteError`；响应中的 `state_error` / `error` 映射为对应 `FacadeFailure`。
  - `query` 立即抛出 `FacadeNotImplementedError(operation="query")`，不产生任何副作用。
