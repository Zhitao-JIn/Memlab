---
date: 2026-12-12
module: transcript
change_type: spec
layer: business
files:
  - docs/spec/transcript.md
  - src/memlab/transcript/__init__.py
  - src/memlab/transcript/interface/protocol.py
  - src/memlab/transcript/schema/models.py
  - src/memlab/transcript/sqlite_store.py
  - src/memlab/transcript/utils/__init__.py
  - src/memlab/transcript/utils/event_codec.py
  - src/memlab/transcript/docs/transcript.flow.puml
  - src/memlab/transcript/docs/transcript.dataflow.puml
  - tests/test_module_schemas.py
  - tests/test_architecture_isolation.py
  - tests/transcript/test_sqlite_store.py
  - docs/changelog/records/2026-12-12-002-transcript-sqlite-store.md
---

# MEM-8：transcript 契约 v3.0.0 与 SqliteTranscriptStore 实现

## 改了什么
- 将 `docs/spec/transcript.md` 升级至 `v3.0.0`：从 `TranscriptStoreProtocol` 中移除未使用的 `get` 与 `list_by_scope` 及其排序/筛选约定，保留 `append` 与 `list_by_task`，并补充 `SqliteTranscriptStore` 的导出、数据库路径、事务边界、并发与重开一致性契约。
- 更新 `src/memlab/transcript/interface/protocol.py` 与 `src/memlab/transcript/schema/models.py` 的契约说明，并在 `src/memlab/transcript/__init__.py` 中以懒加载方式导出 `SqliteTranscriptStore`。
- 新增 `src/memlab/transcript/utils/event_codec.py`（经 `src/memlab/transcript/utils/__init__.py` 导出）与 `src/memlab/transcript/sqlite_store.py`，实现基于 SQLite 的只追加存储：
  - 使用 `event_id` 为主键、`(owner_task_id, seq)` 为唯一约束与索引；
  - `SqliteTranscriptStore` 构造时以当前工作目录 `resolve()` 固定 `db_path`，避免切换工作目录后读写漂移；
  - `event_codec.py` 使用 `isoformat()` / `fromisoformat()` 配合 `occurred_at_fold`、`occurred_at_tz_key` 完整保留 `occurred_at` 时区偏移（含秒级偏移）、`ZoneInfo` 命名时区与 `fold`，并在读回时校验持久化状态与索引列一致性；
  - `append` 在 `BEGIN IMMEDIATE` 写事务内完成引用校验、作用域校验/补齐、`seq` 分配与写入；
  - `list_by_task` 在同一读事务快照中校验任务存在并按 `seq` 升序返回任务及直属记录；
  - 底层 `sqlite3` 故障与损坏行均翻译为 `TranscriptStoreError` 并记录不包含原始正文或载荷的结构化诊断日志。
- 同步更新 `src/memlab/transcript/docs/transcript.flow.puml` 与 `transcript.dataflow.puml`。
- 更新 `tests/test_module_schemas.py`、`tests/test_architecture_isolation.py`，并新增 `tests/transcript/test_sqlite_store.py`（含秒级 UTC 偏移、`fold=1`、`ZoneInfo` 重开往返及相对路径跨 `chdir` 回归）。

## 为什么这么改
- runner 通过 `/memories/transcript/` 只读文件视图按任务和序号读取记录，`get` 与 `list_by_scope` 没有使用方，移除后可精简契约面并避免不必要的索引与查询负担。
- 将 `SqliteTranscriptStore` 设为根出口懒加载可保持 `memlab.transcript.interface` 与 `memlab.transcript.schema` 的冷进程导入隔离。
- 每次操作使用 `BEGIN IMMEDIATE` / 快照读事务配合 `busy_timeout`，可在多实例并发追加时保证任务内 `seq` 唯一且严格递增；读回时核对索引列与 JSON 字段可防止损坏行或待写入态 JSON 冒充有效记录。

## 取舍
- `SqliteTranscriptStore` 每次操作独立打开并关闭短生命周期 `sqlite3.Connection`（配合 `isolation_level=None` 显式控制事务），而非长持单连接；这样天然支持跨线程/多实例并发访问同一数据库文件，代价是单次调用存在微小的连接开销。
- 将完整事件持久化到 `event_json` 列并附加 `occurred_at_fold` / `occurred_at_tz_key` 编解码字段，同时将 `event_id`、`owner_task_id`、`seq`、`kind`、`scope` 冗余为索引列；这样既能无损保留 `metadata` 顺序、`payload_json` 与显式 `occurred_at` 的精确时区与 `fold`，又能高效完成引用检查与按任务排序。

## 影响面
- 不兼容变更：`TranscriptStoreProtocol` 移除 `get` 与 `list_by_scope`，`docs/spec/transcript.md` 升至 `v3.0.0`。
- 测试选择工具 `pytest-testmon`、分支覆盖插件 `pytest-cov` 与变异测试工具 `mutmut` 未在本仓库 dev 依赖中安装，未执行自动筛选与变异测试。
- 验收命令结果（最终编辑后执行）：
  - `uv run ruff check .`：通过（All checks passed!）。
  - `uv run mypy --strict src tests`：通过（57 source files, 0 issues）。
  - `uv run pytest`：通过（68 passed，含确定性 TZif2 夹具下的 `ZoneInfo('Europe/Berlin')` `fold=0/1` 重开往返回归）。
