版本：v3.0.0
摘要：transcript 模块 3.0 契约改版与 SQLite 存储实现：移除未使用的 get 与 list_by_scope，新增 SqliteTranscriptStore 导出、事务与重开一致性约定。

# transcript 模块 spec

## 变更说明（v2.0.0 -> v3.0.0）
- **不兼容改版**：`TranscriptStoreProtocol` 移除 `get` 与 `list_by_scope`（及其排序与筛选约定），仅保留 `append` 与 `list_by_task`。
- **新增实现与导出**：`memlab.transcript` 根出口懒加载导出 `SqliteTranscriptStore`；明确数据库路径、事务边界、并发追加、重开一致性与异常翻译约定。
- **文档同步**：同步 `MetadataPair` 与 `TranscriptEvent.metadata` 的用途说明，保留全部模型字段与校验逻辑不变。

## 对外契约

### 1. 导出路径
- `memlab.transcript.schema`：`MetadataPair`、`TranscriptEvent`
- `memlab.transcript.interface`：`TranscriptStoreProtocol`
- `memlab.transcript`（根出口懒加载）：`SqliteTranscriptStore`、`TranscriptStoreError`、`TranscriptTaskNotFoundError`、`TranscriptScopeMismatchError`
- 隔离约束：单独导入 `memlab.transcript.interface` 或 `memlab.transcript.schema` 时，`memlab.transcript.sqlite_store` 与 `memlab.transcript.errors` 不得进入 `sys.modules`。

### 2. 数据契约（`TranscriptEvent`）
- 不可变 Pydantic 模型（`frozen=True`），同一模型同时表示待写入记录与已写入记录。
- `kind` 仅接受 `"task"`、`"detail"`、`"result"`。
- 禁止字段以 `None` 表示留空；必填的正文、理由、作用域与引用 ID 必须是非空字符串。
- 按记录种类的字段约束如下（✓ 必填，○ 可选，— 必须留空）：

| 记录 | 必填 | 可选 | 禁止 |
|---|---|---|---|
| `task` | `scope`、`text` | `parent_task_id` | `task_id`、全部估计及验证字段 |
| `detail` | `task_id`、`text` | 写入前可省略 `scope` | `parent_task_id`、全部估计及验证字段 |
| `result`（估计） | `task_id`、`estimated_result`、`estimated_reason` | 写入前可省略 `scope` | `parent_task_id`、`text`、全部验证字段 |
| `result`（验证） | `task_id`、`verified_result`、`verified_reason`、`verifier` | 写入前可省略 `scope` | `parent_task_id`、`text`、全部估计字段 |

- 取值约束：
  - `estimated_result`、`verified_result` 仅接受 `"success"`、`"failure"`、`"unknown"`。
  - `verifier` 仅接受 `"dreaming"`、`"user"`、`"mechanical"`。
  - `result` 记录必须完整满足估计组或验证组之一，禁止缺项或混填。
  - 保留 `metadata: tuple[MetadataPair, ...] = ()`（附带的结构化键值对元数据）与 `payload_json: str = ""`。
- 生命周期约束：
  - 待写入记录：`event_id` 和 `seq` 均为 `None`；`occurred_at` 可由调用方提供或省略。
  - 已写入记录：`event_id`（全局唯一 UUID 字符串）和 `seq`（任务内严格递增非负整数 `ge=0`）必须同时存在，且必须具备 `scope` 和 `occurred_at`。
  - 拒绝仅补齐 `event_id` 或 `seq` 其中一项的记录；缺项、混填、禁填与非法取值均抛出 Pydantic `ValidationError`。

### 3. 具名错误
- `TranscriptStoreError(MemlabError)`：模块存储失败捕获基类。底层 `sqlite3` 错误与读回记录的反序列化/校验失败统一翻译为此错误，不向外穿透。
- `TranscriptTaskNotFoundError(TranscriptStoreError)`：`append` 引用的 `task_id` 或 `parent_task_id` 不存在或指向非 `task` 记录，或 `list_by_task` 的 `task_id` 不存在或未指向 `task` 记录时抛出；携带 `task_id` 属性。
- `TranscriptScopeMismatchError(TranscriptStoreError)`：`detail` 或 `result` 在写入前提供了 `scope` 且与所属任务的 `scope` 不一致时抛出；携带 `task_id`、`provided_scope`、`task_scope` 属性。

### 4. 存储协议（`TranscriptStoreProtocol`）
- `append(event: TranscriptEvent) -> TranscriptEvent`
  - 承诺：接受合法待写入记录；若为 `task` 且带 `parent_task_id`，校验父任务存在且为 `task`；若为 `detail`/`result`，校验 `task_id` 存在且为 `task`，省略 `scope` 时补齐为所属任务的 `scope`，提供 `scope` 时须与所属任务一致；分配全局唯一 UUID `event_id` 与任务内严格递增非负整数 `seq`（`task` 按自身 `event_id` 独立计序，从 `0` 开始；直属 `detail` 与 `result` 依次递增；子任务校验父任务后独立计序）；省略 `occurred_at` 时填入当前 UTC 时间，调用方提供的时间原样保留；落盘并返回补齐字段的新 `TranscriptEvent`（调用方传入的不可变模型保持原值）。每次成功调用追加一条记录，不按内容或 `event_id` 去重，重复调用产生重复记录；估计和验证均追加，任务允许没有结果。
  - 失败：任务或父任务不存在或非 `task` 时抛出 `TranscriptTaskNotFoundError`（不追加）；作用域不一致时抛出 `TranscriptScopeMismatchError`（不追加）；底层存储失败时抛出 `TranscriptStoreError`。
  - 前置：`event` 为合法待写入记录（`event_id is None and seq is None`）。
- `list_by_task(task_id: str) -> list[TranscriptEvent]`
  - 承诺：返回任务记录本身及直接绑定该任务的 `detail` 和 `result` 已写入记录，按 `seq` 升序；子任务各自独立查询；任务存在但暂无细节和结果时仅返回任务记录。
  - 失败：`task_id` 不存在或未指向 `task` 记录时抛出 `TranscriptTaskNotFoundError`；底层存储读取或解析失败时抛出 `TranscriptStoreError`。
  - 前置：`task_id` 为非空字符串。

### 5. SQLite 存储实现（`SqliteTranscriptStore`）
- 构造与路径：`SqliteTranscriptStore(db_path: str | pathlib.Path)` 接受文件系统上的 SQLite 数据库路径，父目录由调用方准备。构造时初始化所需的表和索引，可重复打开同一数据库并保留已有记录。不提供修改与删除操作。
- 事务与并发：引用检查、作用域检查、`seq` 分配和写入在同一写事务（`BEGIN IMMEDIATE`）内完成，失败时回滚；同一数据库文件上的并发追加遵守任务内 `seq` 唯一且严格递增的约定。`list_by_task` 在同一读取快照中确认任务存在并查询直属记录。
- 重开一致性：重新打开数据库后，读回记录的全部字段与写入时一致，包括 `metadata` 顺序、`payload_json` 与显式提供的 `occurred_at`。

## 非目标
- 只读文件视图及其任务枚举接口（归属后续视图卡）。
- `facade` 对外信封变更（另开卡）。
- 写结果触发记笔记和更新状态（runner 侧）。
