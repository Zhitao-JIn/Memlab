版本：v4.1.0
摘要：transcript 模块 4.1 契约：在 v4.0.0 基础上新增 TranscriptSnapshotStoreProtocol 与 JsonlTranscriptStore.snapshot() 一致性全库只读快照接口。

# transcript 模块 spec

## 变更说明（v4.0.0 -> v4.1.0）
- **向后兼容新增**：`memlab.transcript.interface` 新增 `TranscriptSnapshotStoreProtocol(TranscriptStoreProtocol, Protocol)`，新增 `snapshot() -> tuple[TranscriptEvent, ...]`。
- **实现扩展**：`JsonlTranscriptStore` 在既有根锁内枚举直接子级中命名为规范 `<uuid>.jsonl` 的候选项，按任务 UUID 字典序及任务内 `seq` 升序返回一致性只读快照；空库返回空元组；遇到非法候选对象、损坏文件或 I/O 失败统一抛出 `TranscriptStoreError`，不交付残缺快照。

## 变更说明（v3.0.0 -> v4.0.0）
- **不兼容路径迁移**：`memlab.transcript.schema` 迁移至 `memlab.transcript.schemas`。
- **独立错误根**：`TranscriptStoreError` 直接继承 `Exception`（不再继承已移除的 `MemlabError`），保留 `message` 与 `code`。
- **存储实现替换**：用 `JsonlTranscriptStore` 替换 `SqliteTranscriptStore`；每任务独占 `<根目录>/<task_id>.jsonl`，`seq` 等于从 0 起物理行号，只追加，不迁移旧 SQLite 数据。
- **并发前提**：同一根目录同一时间仅支持单个进程写入，同实例多线程追加保持 `seq` 唯一连续；不支持多进程并发写入。

## 对外契约

### 1. 导出路径
- `memlab.transcript.schemas`：`MetadataPair`、`TranscriptEvent`
- `memlab.transcript.interface`：`TranscriptStoreProtocol`、`TranscriptSnapshotStoreProtocol`
- `memlab.transcript`（根出口懒加载）：`JsonlTranscriptStore`、`TranscriptStoreError`、`TranscriptTaskNotFoundError`、`TranscriptScopeMismatchError`
- 隔离约束：单独导入 `memlab.transcript.interface` 或 `memlab.transcript.schemas` 时，`memlab.transcript.jsonl_store`、`memlab.transcript.jsonl_records` 与 `memlab.transcript.errors` 不得进入 `sys.modules`。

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
- `TranscriptStoreError(Exception)`：模块存储失败捕获基类，始终携带 `message: str` 与 `code: str`。底层 I/O 错误、损坏/半行及读回记录的反序列化/校验失败统一翻译为此错误，不向外穿透。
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

### 5. JSONL 存储实现（`JsonlTranscriptStore`）
- 构造与根目录：`JsonlTranscriptStore(root_dir: str | pathlib.Path)` 将根目录解析为绝对路径，目录缺失时自动创建；无法创建或目标已存在但不是目录时抛出 `TranscriptStoreError`。不提供修改与删除操作，也不迁移旧的 SQLite 数据。
- 文件布局与写入：每个任务以自身 `event_id` 为任务 ID，独占 `<根目录>/<task_id>.jsonl`（UTF-8 编码，每条记录占一行且以 `\n` 结尾）。首行必须是该任务的 `task` 记录且 `seq=0`；`detail` 与 `result` 追加到所属任务文件，`seq` 等于从 `0` 开始的物理行号。子任务校验父任务文件后排他创建自己的任务文件，独立从 `0` 计序。
- 路径与引用校验：`list_by_task` 的 `task_id`、子记录的 `task_id` 与子任务的 `parent_task_id` 必须在构造文件路径前校验为规范 UUID 字符串，非法格式或目标文件缺失均抛出 `TranscriptTaskNotFoundError`；拒绝符号链接、目录或其他非普通文件作为任务文件，确保路径不越出根目录。
- 并发前提：假设同一根目录同一时间只有一个进程写入（**不支持多进程写入**）。使用进程内锁保护引用检查、文件校验、行号分配、追加与同进程读取，确保同一实例内多线程追加得到唯一且连续的 `seq`，且读取不会读到线程正在写入的半行。
- 损坏与半行处理：读取以及向已有文件追加前校验整份相关任务文件（创建子任务前同样校验父任务文件）。空文件、空行、非法 UTF-8、非法 JSON 或事件、末行缺少换行、首行任务与文件名不符，以及后续行的 `kind`/`task_id`/`scope`/`seq` 与布局不符，均抛出 `TranscriptStoreError` 且保持既有文件字节不变。若 I/O 失败留下残缺行，后续读取与追加均按损坏拒绝，不接着写。
- 重开一致性：重新创建存储实例后，读回记录的全部字段与写入时一致，包括 `metadata` 顺序、`payload_json` 与显式提供的 `occurred_at`（含固定偏移、`ZoneInfo` 与 `fold`）。

## 非目标
- 只读文件视图及其任务枚举接口（归属后续视图卡）。
- `facade` 对外信封变更（另开卡）。
- 写结果触发记笔记和更新状态（runner 侧）。
