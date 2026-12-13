版本：v1.0.1
摘要：trace 模块补丁修订：明确非法 UTF-8 解码失败翻译为 TraceReadError、列出 JsonlTraceLedger.read_all() 与调用方前置条件。

# trace 模块 spec

## 变更说明（v1.0.0 -> v1.0.1）
- **编码失败翻译**：`read_all()` 与 `query()` 读取含非法 UTF-8 字节的账本时，统一抛出 `TraceReadError`（保留账本路径、`"TRACE_READ_ERROR"` 与底层异常链），不再向外透出 `UnicodeDecodeError`。
- **具体读取方法与前置条件**：明确 `JsonlTraceLedger.read_all()` 公开方法以及 `append()`、`query()` 的调用方前置条件；公开接口出口补充后置条件断言。

## 对外契约

### 1. 导出路径
- `memlab.trace.schemas`：`TraceKind`、`TraceMetadataPair`、`BaseTraceEntry`、`EventIngestTrace`、`FsChangeTrace`、`LlmRunTrace`、`TraceEntry`、`TRACE_ENTRY_ADAPTER`
- `memlab.trace.interface`：`TraceLedgerProtocol`
- `memlab.trace`（根出口懒加载）：`JsonlTraceLedger`、`TraceError`、`TraceWriteError`、`TraceReadError`
- 隔离约束：单独导入 `memlab.trace.interface` 或 `memlab.trace.schemas` 时，`memlab.trace.jsonl_ledger` 与 `memlab.trace.errors` 不得进入 `sys.modules`。

### 2. 具名错误（`memlab.trace.errors`）
- `TraceError(Exception)`：模块可捕获基类，始终携带 `message: str` 与 `code: str`。
- `TraceWriteError(TraceError)`：账本追加落盘失败时抛出，携带 `path: str`，错误码为 `"TRACE_WRITE_ERROR"`。
- `TraceReadError(TraceError)`：账本读取、UTF-8 解码或反序列化校验失败时抛出，携带 `path: str`，错误码为 `"TRACE_READ_ERROR"`。

### 3. 账本协议与实现（`TraceLedgerProtocol` / `JsonlTraceLedger`）
- `append(entry: TraceEntry) -> None`
  - 承诺：追加写入单条账本记录到磁盘并立即刷新，支持按 `kind` 无损还原为对应具体子模型。
  - 失败：目录创建或磁盘写入失败时抛出 `TraceWriteError`。
  - 前置：`entry` 为 `BaseTraceEntry` 的具体子模型实例。
- `query(*, kind: TraceKind | None = None, filters: Sequence[TraceMetadataPair] = ()) -> list[TraceEntry]`
  - 承诺：直接读盘，按写入顺序返回同时满足 `kind`（若指定）与全部 `filters`（AND 交集）的记录；`kind` 为 `None` 时不过滤类型，`filters` 为空时不过滤元数据。
  - 失败：磁盘读取、UTF-8 解码或反序列化校验失败时抛出 `TraceReadError`。
  - 前置：`kind` 为 `None` 或 `TraceKind` 成员，`filters` 为 `TraceMetadataPair` 序列。
- `JsonlTraceLedger.read_all() -> list[TraceEntry]`
  - 承诺：账本文件不存在时返回空列表；否则跳过空白行，按写入顺序无损还原全部具体子模型列表。
  - 失败：磁盘读取、UTF-8 解码或 JSON 行校验失败（报告行号）时抛出 `TraceReadError`。
