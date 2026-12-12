版本：v2.0.0
摘要：transcript 模块 2.0 契约改版，按记录种类（task/detail/result）约束 TranscriptEvent 字段、生命周期与存储协议排序/错误语义。

# transcript 模块 spec

## 变更说明（v1.x -> v2.0.0）
- **不兼容改版**：`TranscriptEvent.kind` 收敛为 `task` / `detail` / `result`；`event_id` 与 `seq` 改为写入前留空、由存储在 `append` 时分配；`TranscriptStoreProtocol.append` 返回补齐后的 `TranscriptEvent`，移除 `append_batch`，新增 `list_by_task`，明确 `list_by_scope` 全序与具名错误。

## 对外契约

### 1. 导出路径
- `memlab.transcript.schema`：`MetadataPair`、`TranscriptEvent`
- `memlab.transcript.interface`：`TranscriptStoreProtocol`
- `memlab.transcript`（根出口懒加载）：`TranscriptStoreError`、`TranscriptTaskNotFoundError`、`TranscriptScopeMismatchError`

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
  - 保留 `metadata: tuple[MetadataPair, ...] = ()` 与 `payload_json: str = ""`。
- 生命周期约束：
  - 待写入记录：`event_id` 和 `seq` 均为 `None`；`occurred_at` 可由调用方提供或省略。
  - 已写入记录：`event_id`（全局唯一 UUID 字符串）和 `seq`（任务内严格递增非负整数 `ge=0`）必须同时存在，且必须具备 `scope` 和 `occurred_at`。
  - 拒绝仅补齐 `event_id` 或 `seq` 其中一项的记录；缺项、混填、禁填与非法取值均抛出 Pydantic `ValidationError`。

### 3. 具名错误
- `TranscriptStoreError(MemlabError)`：模块存储失败捕获基类。
- `TranscriptTaskNotFoundError(TranscriptStoreError)`：`append` 引用的 `task_id` 或 `parent_task_id` 不存在或指向非 `task` 记录，或 `list_by_task` 的 `task_id` 未指向 `task` 记录时抛出；携带 `task_id` 属性。
- `TranscriptScopeMismatchError(TranscriptStoreError)`：`detail` 或 `result` 在写入前提供了 `scope` 且与所属任务的 `scope` 不一致时抛出；携带 `task_id`、`provided_scope`、`task_scope` 属性。

### 4. 存储协议（`TranscriptStoreProtocol`）
- `append(event: TranscriptEvent) -> TranscriptEvent`
  - 承诺：接受合法待写入记录；若为 `task` 且带 `parent_task_id`，校验父任务存在且为 `task`；若为 `detail`/`result`，校验 `task_id` 存在且为 `task`，省略 `scope` 时补齐为所属任务的 `scope`，提供 `scope` 时须与所属任务一致；分配全局唯一 UUID `event_id` 与任务内严格递增非负整数 `seq`（`task` 按自身 `event_id` 独立计序）；省略 `occurred_at` 时填入当前 UTC 时间；落盘并返回补齐字段的新 `TranscriptEvent`（调用方传入的不可变模型保持原值）。每次成功调用追加一条记录，重试可产生重复内容；估计和验证均追加，任务允许没有结果。
  - 失败：任务或父任务不存在或非 `task` 时抛出 `TranscriptTaskNotFoundError`（不追加）；作用域不一致时抛出 `TranscriptScopeMismatchError`（不追加）；底层存储失败时抛出 `TranscriptStoreError`。
  - 前置：`event` 为合法待写入记录（`event_id is None and seq is None`）。
- `get(event_id: str) -> TranscriptEvent | None`
  - 承诺：按 `event_id` 精确查询已写入记录，未命中返回 `None`。
  - 前置：`event_id` 为非空字符串。
- `list_by_task(task_id: str) -> list[TranscriptEvent]`
  - 承诺：返回任务记录本身及直接绑定该任务的 `detail` 和 `result` 已写入记录，按 `seq` 升序；子任务各自查询；任务存在但暂无细节和结果时仅返回任务记录。
  - 失败：`task_id` 不存在或未指向 `task` 记录时抛出 `TranscriptTaskNotFoundError`。
  - 前置：`task_id` 为非空字符串。
- `list_by_scope(scope: str, limit: int = 100, filters: Sequence[MetadataPair] = ()) -> list[TranscriptEvent]`
  - 承诺：先按 `scope` 与 `filters` 全部元数据键值对的交集（AND）筛选已写入记录，再依次按 `occurred_at`（UTC 时刻比较，未带时区的 `datetime` 按 UTC 解读）、任务标识（`task` 取自身 `event_id`，`detail` 与 `result` 取 `task_id`，按字符串字典序）、`seq` 升序排序，最后截取前 `limit` 条返回。
  - 前置：`scope` 为非空字符串，`limit > 0`。

## 非目标
- 不包含 SQLite 存储实现（归属 MEM-8）。
- 不包含 `facade` 对外信封变更（另开卡）。
