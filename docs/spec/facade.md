版本：v1.1.0
摘要：facade 模块 1.1 契约：在 v1.0.0 基础上新增 FacadeNotImplementedError（错误码 FACADE_NOT_IMPLEMENTED，携带 operation），明确本阶段装配实现中 write_result、verify_result、query 暂未开放并立即抛出该错误且无副作用。

# facade 模块 spec

## 变更说明（v1.0.0 -> v1.1.0）
- **向后兼容新增**：`memlab.facade` 懒加载出口新增 `FacadeNotImplementedError(FacadeError)`，固定 `code="FACADE_NOT_IMPLEMENTED"`，携带 `operation: str` 属性。
- **阶段性可用边界**：`write_result`、`verify_result`、`query` 的请求/响应模型及后续正式语义保持 v1.0.0 不变；在当前阶段未实现这些方法的装配实例中，调用它们会立即抛出 `FacadeNotImplementedError` 且不产生任何追加、查询、模型或状态副作用。

## 对外契约

### 1. 导出路径
- `memlab.facade.interface`：`MemoryFacadeProtocol`
- `memlab.facade.schemas`：
  - 值类型与公共模型：`ResultValue`、`Verifier`、`MetadataPair`、`FacadeUsage`、`FacadeFailureCode`、`FacadeFailure`
  - 五对请求/响应模型：`WriteTaskReq`、`WriteTaskResp`、`WriteDetailReq`、`WriteDetailResp`、`WriteResultReq`、`WriteResultResp`、`VerifyResultReq`、`VerifyResultResp`、`QueryReq`、`QueryResp`
- `memlab.facade`（根出口懒加载）：`FacadeError`、`FacadeInvalidFieldError`、`FacadeTaskNotFoundError`、`FacadeWriteError`、`FacadeNotImplementedError`
- 隔离约束：单独导入 `memlab.facade.interface` 或 `memlab.facade.schemas` 时，不得加载 `memlab.facade.errors`、任何业务模块具体实现或 `anthropic` SDK；契约目录内不直接 import 任何业务模块或 `anthropic` SDK。

### 2. 公开接口与数据模型
- `MemoryFacadeProtocol` 为同步协议，包含五个相互独立的方法，调用时机由宿主或验证方自行决定：

| 方法与调用方 | 请求 | 响应 |
|---|---|---|
| `write_task`，宿主 | `WriteTaskReq`：`text: str`、`scope: str`、`parent_task_id: str \| None = None` | `WriteTaskResp`：`task_id: str`、`usage: FacadeUsage`、`error: FacadeFailure \| None = None` |
| `write_detail`，宿主 | `WriteDetailReq`：`task_id: str`、`text: str` | `WriteDetailResp`：`accepted: Literal[True] = True` |
| `write_result`，宿主 | `WriteResultReq`：`task_id: str`、`estimated_result: ResultValue`、`estimated_reason: str` | `WriteResultResp`：`accepted: Literal[True] = True`、`usage: FacadeUsage`、`error: FacadeFailure \| None = None` |
| `verify_result`，验证方 | `VerifyResultReq`：`task_id: str`、`verified_result: ResultValue`、`verified_reason: str`、`verifier: Verifier` | `VerifyResultResp`：`accepted: Literal[True] = True`、`usage: FacadeUsage`、`error: FacadeFailure \| None = None` |
| `query`，宿主 | `QueryReq`：`context: str` | `QueryResp`：`answer: str`、`usage: FacadeUsage`、`error: FacadeFailure \| None = None` |

- 四种写入请求共用可选字段：`occurred_at: datetime | None = None`、`metadata: tuple[MetadataPair, ...] = ()`、`payload_json: str = ""`。显式提供的 `occurred_at` 原值保留，省略时由存储填入写入时的 UTC 时间。`metadata` 保留顺序，`key` 为非空字符串，`value` 可为空字符串。`payload_json` 为不透明字符串。
- 字段归属与转换约定：
  - 各写入接口决定底层记录 `kind`：`write_task` 对应 `"task"`，`write_detail` 对应 `"detail"`，`write_result` 对应 `"result"`（估计组），`verify_result` 对应 `"result"`（验证组）。
  - `scope` 归属：`write_task` 显式提供任务 `scope`；`write_detail`、`write_result`、`verify_result` 禁止传入 `scope`，由所属任务记录继承。
  - `event_id` 与 `seq` 均由存储分配，宿主与验证方不得传入。
  - `MetadataPair`、`ResultValue`、`Verifier` 与 `FacadeUsage` 等概念由 facade 自主定义，不直接复用其他业务模块的 schema；与 `transcript`、`llm` 等模块之间的类型转换由后续适配层负责。
- ID 与取值约束：
  - `task_id` 与 `parent_task_id` 使用小写带连字符的规范 UUID 字符串。
  - `text`、`scope`、`estimated_reason`、`verified_reason`、`context` 及 `FacadeFailure.message` 为非空字符串。
  - `ResultValue` 仅允许 `"success"`、`"failure"`、`"unknown"`。
  - `Verifier` 仅允许 `"dreaming"`、`"user"`、`"mechanical"`。
- 不可变与严格字段约束：
  - Req、Resp 及其值模型均为不可变 Pydantic 模型（`frozen=True`）并拒绝额外字段（`extra="forbid"`）。
  - 所有请求禁止传入 `event_id`、`seq`、`kind`；`WriteDetailReq`、`WriteResultReq`、`VerifyResultReq` 禁止传入 `scope`；估计与验证字段分别由对应请求承载，混填或缺项均非法；`QueryReq` 仅接受 `context`。
- 用量统计（`FacadeUsage`）：
  - `input_tokens: int`（`ge=0`）与 `output_tokens: int`（`ge=0`）。
  - 四个带 `usage` 的响应均必填该字段，汇总本次调用全部模型步骤及内部重试已计入的用量（含失败步骤已消耗的用量）；未发生模型调用时两项均为 `0`。

### 3. 成功、部分成功与失败
- `write_task`：先追加任务记录，再更新状态。只要返回 `WriteTaskResp`，`task_id` 即为已落盘任务记录的 UUID。更新状态失败时仍返回该 `task_id`，并带 `error.code == "STATE_UPDATE_FAILED"`。
- `write_detail`：追加成功即返回 `WriteDetailResp(accepted=True)`，不更新状态。
- `write_result` 与 `verify_result`：先追加原始记录，再依次记笔记、更新索引；`write_result` 还会更新状态，`verify_result` 在更新索引后完成。后续步骤失败时停止本次处理并返回第一个失败步骤的错误。`accepted=True` 仅确认原始记录已落盘，`error` 表示后续处理是否失败。原始记录保留，已发生的副作用可能保留，调用不自动重写原始记录。调用方重试写入可能追加重复记录；同一任务以最新结果记录为准，也允许始终没有结果。
- `query`：只读接口。有相关信息时 `answer` 为召回文本且 `error=None`；无相关信息时 `answer=""` 且 `error=None`；召回所需的读取或执行失败时返回 `answer=""` 与 `error.code == "QUERY_FAILED"`，模型用量仍随响应返回。
- 响应错误（`FacadeFailure`）白名单与组合约束：
  - `WriteTaskResp`：`error.code` 仅允许 `"STATE_UPDATE_FAILED"`。
  - `WriteResultResp`：`error.code` 仅允许 `"NOTE_WRITE_FAILED"`、`"INDEX_UPDATE_FAILED"`、`"STATE_UPDATE_FAILED"`。
  - `VerifyResultResp`：`error.code` 仅允许 `"NOTE_WRITE_FAILED"`、`"INDEX_UPDATE_FAILED"`。
  - `QueryResp`：`error.code` 仅允许 `"QUERY_FAILED"`，且 `error` 非 `None` 时 `answer` 必须为 `""`。
- 异常边界划分：
  - 请求构造或解析阶段的字段错误由 Pydantic `ValidationError` 报告，发生在方法调用之前。
  - 方法边界发现字段非法时抛出 `FacadeInvalidFieldError`。
  - 引用格式合法但任务或父任务不存在、或未指向任务记录时抛出 `FacadeTaskNotFoundError`（不追加记录），携带引用 ID（`task_id`）及字段标识（`field`: `"task_id"` 或 `"parent_task_id"`）。
  - 写接口在确认追加成功前遇到存储故障时抛出 `FacadeWriteError`，不返回受理响应，也不承诺底层写入已回滚。

### 4. 具名错误（`memlab.facade.errors`）
- `FacadeError(Exception)`：模块对外调用失败的可捕获基类，直接继承 `Exception`，始终携带 `message: str` 与 `code: str`。底层 `transcript` 与 `llm` 错误类型不向外穿透。
- `FacadeInvalidFieldError(FacadeError)`：方法边界字段非法，错误码 `"FACADE_INVALID_FIELD"`，可选携带 `field: str | None`。
- `FacadeTaskNotFoundError(FacadeError)`：引用的任务或父任务不存在或非任务记录，错误码 `"FACADE_TASK_NOT_FOUND"`，携带 `task_id: str` 与 `field: Literal["task_id", "parent_task_id"]`。
- `FacadeWriteError(FacadeError)`：确认原始记录追加成功前的存储写入故障，错误码 `"FACADE_WRITE_ERROR"`。

## 非目标
- 接口实现、编排层、适配层、装配函数与可观测性。
- 记忆工具读写范围与 transcript 只读文件视图。
- 知识库与经验记忆的冲突处理（见 `docs/roadmap/roadmap.md`）。
- dreaming 任务配置。
