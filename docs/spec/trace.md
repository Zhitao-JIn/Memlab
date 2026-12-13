版本：v1.0.0
摘要：trace 模块初始契约定稿：定义 TraceLedgerProtocol、schemas 导出路径与独立 TraceError 错误根。

# trace 模块 spec

## 变更说明（v1.0.0）
- **路径统一**：公开模型路径统一为 `memlab.trace.schemas`。
- **独立错误根**：新增 `TraceError(Exception)` 作为模块自有可捕获基类，统一捕获 `TraceWriteError` 与 `TraceReadError`（保留 `message`、`code` 与 `path`）。

## 对外契约

### 1. 导出路径
- `memlab.trace.schemas`：`TraceKind`、`TraceMetadataPair`、`BaseTraceEntry`、`EventIngestTrace`、`FsChangeTrace`、`LlmRunTrace`、`TraceEntry`、`TRACE_ENTRY_ADAPTER`
- `memlab.trace.interface`：`TraceLedgerProtocol`
- `memlab.trace`（根出口懒加载）：`JsonlTraceLedger`、`TraceError`、`TraceWriteError`、`TraceReadError`
- 隔离约束：单独导入 `memlab.trace.interface` 或 `memlab.trace.schemas` 时，`memlab.trace.jsonl_ledger` 与 `memlab.trace.errors` 不得进入 `sys.modules`。

### 2. 具名错误（`memlab.trace.errors`）
- `TraceError(Exception)`：模块可捕获基类，始终携带 `message: str` 与 `code: str`。
- `TraceWriteError(TraceError)`：账本追加落盘失败时抛出，携带 `path: str`，错误码为 `"TRACE_WRITE_ERROR"`。
- `TraceReadError(TraceError)`：账本读取或反序列化失败时抛出，携带 `path: str`，错误码为 `"TRACE_READ_ERROR"`。

### 3. 账本协议（`TraceLedgerProtocol`）
- `append(entry: TraceEntry) -> None`：追加写入单条账本记录到磁盘，失败抛出 `TraceWriteError`。
- `query(*, kind: TraceKind | None = None, filters: Sequence[TraceMetadataPair] = ()) -> list[TraceEntry]`：读盘按 `kind` 与全部 `filters` 交集（AND）切片返回记录，失败抛出 `TraceReadError`。
