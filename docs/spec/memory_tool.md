版本：v2.1.0
摘要：memory_tool 模块 2.1 契约：ScopedMemoryTool 新增可选单文件写限制 allowed_write_path 与只读写入状态属性 has_written。

# memory_tool 模块 spec

## 对外契约

### 1. 导出路径
- `memlab.memory_tool.schemas`：`MemoryRegion`、`MemoryScope`、`MemoryViewRecord`
- `memlab.memory_tool`（根出口懒加载）：`ScopedMemoryTool`、`MAX_VIEW_LINES`、`MemoryToolError`、`MemoryScopeError`、`MemoryPathError`、`MemoryCommandError`、`MemoryStorageError`
- 隔离约束：单独导入 `memlab.memory_tool.schemas` 时，`memlab.memory_tool.scoped_memory_tool`、`memlab.memory_tool.errors`、`memlab.memory_tool.utils` 与 `anthropic` 不得进入 `sys.modules`。

### 2. 数据契约（`memlab.memory_tool.schemas`）
- `MemoryRegion(StrEnum)`：
  - `STATE = "state"`
  - `NEW_TRACE = "new_trace"`
  - `NOTES = "notes"`
  - `INDEX = "index"`
  - `KNOWLEDGE = "knowledge"`
  - `TRANSCRIPT = "transcript"`
- `MemoryScope`（`frozen=True`）：
  - `read: frozenset[MemoryRegion] = frozenset()`
  - `write: frozenset[MemoryRegion] = frozenset()`
  - 约束：`write` 必须为 `read` 的子集；`NEW_TRACE`、`TRANSCRIPT`、`KNOWLEDGE` 固定只读，禁止出现在 `write` 中；违例抛出 `ValidationError`。
- `MemoryViewRecord`（`frozen=True`）：
  - `task_id: UUID`：所属任务 UUID。
  - `seq: int`（`ge=0, le=2**63 - 1`，拒绝布尔值）：任务内非负有界序号，允许稀疏；超限在构造时抛出 `ValidationError`。
  - `text: str`：模型可读取的 UTF-8 文本。

### 3. `/memories/` 区域布局

| 区域 | 虚拟路径 | 来源 | 可写性 |
|---|---|---|---|
| 状态文件 | `/memories/state.md` | 根目录内单文件 | 受 `STATE` 写权限控制 |
| 笔记 | `/memories/notes/` | 根目录内目录树 | 受 `NOTES` 写权限控制 |
| 索引 | `/memories/index.md` | 根目录内单文件 | 受 `INDEX` 写权限控制 |
| 知识库 | `/memories/knowledge/` | 根目录内目录树 | 固定只读 |
| 新轨迹 | `/memories/new-trace/<task_id>/<seq>.txt` | 构造传入的内存快照 | 固定只读 |
| transcript | `/memories/transcript/<task_id>/<seq>.txt` | 构造传入的内存快照 | 固定只读 |

- `<task_id>` 使用规范小写连字符 UUID 字符串，`<seq>` 使用十进制整数字符串。
- 两份内存视图在 `view` 时按需组装，任务内按数值 `seq` 升序列出；空视图列出为空目录。

### 4. 具名错误（`memlab.memory_tool`）
- `MemoryToolError(Exception)`：模块独立错误基类，始终携带 `message: str` 与 `code: str`。错误文本与日志不得暴露物理路径、凭据或记录正文。
- `MemoryScopeError(MemoryToolError)`：目标区域未获读/写授权、尝试修改保留只读区域、尝试修改 `/memories` 根目录本身或调用 `clear_all_memory()` 时抛出（`code="MEMORY_SCOPE_ERROR"`）。
- `MemoryPathError(MemoryToolError)`：虚拟路径格式非法、包含 `.`/`..`/混用分隔符/盘符/设备路径/Windows 保留名/别名写法，或物理路径存在符号链接、junction 等重解析点及非普通文件/目录对象时抛出（`code="MEMORY_PATH_ERROR"`）。
- `MemoryCommandError(MemoryToolError)`：命令入参不合法、目标缺失、目标已存在、文本替换条件未满足、行号越界或文件超过最大行数限制时抛出（`code="MEMORY_COMMAND_ERROR"`）。
- `MemoryStorageError(MemoryToolError)`：底层文件系统 I/O 失败或 UTF-8 编解码失败时抛出（`code="MEMORY_STORAGE_ERROR"`）。

### 5. 工具门面（`ScopedMemoryTool`）
- 继承 `anthropic.tools.BetaAbstractMemoryTool`，可直接传入 `LlmRunnerProtocol.run(..., memory_tool=...)`。
- 构造签名：
  `ScopedMemoryTool(root_dir: Path, scope: MemoryScope, *, new_trace: tuple[MemoryViewRecord, ...] = (), transcript: tuple[MemoryViewRecord, ...] = (), allowed_write_path: str | None = None)`
  - 承诺：绑定已存在的受控物理根目录与范围配置，索引两份只读内存视图；对所有命令执行路径安全校验、区域授权与原子存储操作；若提供 `allowed_write_path`，则仅放行该精确虚拟文件的 `create`/`str_replace`/`insert` 并禁止 `delete`/`rename`。
  - 属性：`has_written: bool`（只读），记录本工具实例自创建以来是否已成功执行过写操作。
  - 失败：`root_dir` 不存在、非目录、自身为符号链接/重解析点时抛出 `MemoryPathError`；底层 `stat` 失败抛出 `MemoryStorageError`；视图内存在重复 `(task_id, seq)` 时抛出 `MemoryCommandError`。
  - 前置：`root_dir` 为宿主提供的受控现有物理目录 `Path`（宿主须避免其他进程并发替换根目录或路径组件），`scope` 为 `MemoryScope`，`new_trace` 与 `transcript` 为 `MemoryViewRecord` 元组。
- 命令边界：
  - 直接调用 `execute(command)` 或六个命令方法（`view`、`create`、`str_replace`、`insert`、`delete`、`rename`）失败时抛出 `MemoryToolError` 子类。
  - `call(input)` 显式校验不受信输入，并将预期内的 `MemoryToolError` 翻译为 `anthropic.tools.ToolError`，使真实 SDK 工具循环返回 `is_error: true` 后继续。
  - `clear_all_memory()` 始终抛出 `MemoryScopeError`。
- 六条命令语义：
  - `view`：根 `/memories` 始终可列举，目录输出最多两层，逐项按读权限过滤且不泄露未授权项名称或元数据；文件按 UTF-8 读取并附 1 起始行号，`view_range` 支持 `[start, end]`（`end=-1` 读至末尾）。
  - `create`：先检查目标不存在且非目录区域根路径（禁止将 `/memories/notes` 或 `/memories/knowledge` 创建为普通文件），在同目录临时文件完整写盘并 `fsync` 后排他发布为 UTF-8 文件并清理临时链接；写入或发布失败时清理临时文件并回滚新建空父目录。若发布后清理临时链接失败，回滚目标文件并再尝试清理一次临时文件后逆序回收新建空父目录，同时抛出 `MemoryStorageError`；若底层文件系统持续拒绝删除临时文件，则记录 warning 日志并抛出 `MemoryStorageError`，此时未清理的临时文件及其非空父目录可能残留在磁盘上。
  - `str_replace`：要求 `old_str` 非空且在目标文件中恰好出现一次，使用同目录临时文件原子替换；失败时不回显 `old_str` 原文，仅报告匹配状态与必要行号。
  - `insert`：`insert_line` 范围为 `[0, len(lines)]`（`0` 为首行前，`len(lines)` 为末尾），原子替换写入。
  - `delete`：可删除有写权限的单文件或完整授权的 `/memories/notes`（及其子目录）子树；删除目录前完整预检子树无非法条目，预检拒绝时不留下部分改动（递归删除期间若发生底层文件系统 `OSError` 则抛出 `MemoryStorageError`）。禁止删除 `/memories` 本身；`STATE` 与 `INDEX` 仅允许删除各自对应的普通文件，不得用于删除目录。
  - `rename`：在创建任何目标父目录前，先完整校验源路径、目标路径、区域对象类型、按文件系统路径语义禁止目录向自身或后代移动、源目录子树及目标存在性；目标已存在即失败，不覆盖；`STATE` 与 `INDEX` 写权限仅限各自固定文件，不得借改名创建其他路径；预检拒绝或底层改名失败时均回滚新建空父目录，使源、目标及缺失父目录保持原状。

## 非目标
- 四个任务的提示词、编排层、适配层、装配函数与可观测性。
- 状态文件、笔记、索引的具体内容格式。
- 知识库的写入、冲突处理与索引注入 runner 上下文。
