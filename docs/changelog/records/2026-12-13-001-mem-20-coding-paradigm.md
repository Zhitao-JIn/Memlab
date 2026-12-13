---
date: 2026-12-13
module: llm
change_type: feature
layer: business
files:
  - docs/changelog/records/2026-12-13-001-mem-20-coding-paradigm.md
  - docs/spec/llm.md
  - docs/spec/prompts.md
  - docs/spec/trace.md
  - docs/spec/transcript.md
  - docs/设计梳理/07-设计记录-runner与状态文件.md
  - src/memlab/errors.py
  - src/memlab/injection/interface/protocol.py
  - src/memlab/injection/schema/__init__.py
  - src/memlab/injection/schema/models.py
  - src/memlab/injection/schemas/__init__.py
  - src/memlab/injection/schemas/models.py
  - src/memlab/llm/anthropic_response.py
  - src/memlab/llm/anthropic_tool_runner.py
  - src/memlab/llm/docs/llm.dataflow.puml
  - src/memlab/llm/docs/llm.flow.puml
  - src/memlab/llm/errors.py
  - src/memlab/llm/fake_llm_runner.py
  - src/memlab/llm/interface/protocol.py
  - src/memlab/llm/schema/__init__.py
  - src/memlab/llm/schema/models.py
  - src/memlab/llm/schemas/__init__.py
  - src/memlab/llm/schemas/models.py
  - src/memlab/llm/utils/__init__.py
  - src/memlab/llm/utils/runner_support.py
  - src/memlab/notes/schema/__init__.py
  - src/memlab/notes/schema/models.py
  - src/memlab/notes/schemas/__init__.py
  - src/memlab/notes/schemas/models.py
  - src/memlab/prompts/__init__.py
  - src/memlab/prompts/errors.py
  - src/memlab/relation/schema/__init__.py
  - src/memlab/relation/schema/models.py
  - src/memlab/relation/schemas/__init__.py
  - src/memlab/relation/schemas/models.py
  - src/memlab/representation/interface/protocol.py
  - src/memlab/representation/schema/__init__.py
  - src/memlab/representation/schema/models.py
  - src/memlab/representation/schemas/__init__.py
  - src/memlab/representation/schemas/models.py
  - src/memlab/trace/__init__.py
  - src/memlab/trace/errors.py
  - src/memlab/trace/interface/protocol.py
  - src/memlab/trace/jsonl_ledger.py
  - src/memlab/trace/schema/__init__.py
  - src/memlab/trace/schema/models.py
  - src/memlab/trace/schemas/__init__.py
  - src/memlab/trace/schemas/models.py
  - src/memlab/transcript/__init__.py
  - src/memlab/transcript/docs/transcript.dataflow.puml
  - src/memlab/transcript/docs/transcript.flow.puml
  - src/memlab/transcript/errors.py
  - src/memlab/transcript/interface/protocol.py
  - src/memlab/transcript/jsonl_records.py
  - src/memlab/transcript/jsonl_store.py
  - src/memlab/transcript/schema/__init__.py
  - src/memlab/transcript/schema/models.py
  - src/memlab/transcript/schemas/__init__.py
  - src/memlab/transcript/schemas/models.py
  - src/memlab/transcript/sqlite_store.py
  - src/memlab/transcript/utils/__init__.py
  - src/memlab/transcript/utils/event_codec.py
  - tests/llm/test_runners.py
  - tests/test_architecture_isolation.py
  - tests/test_errors.py
  - tests/test_module_schemas.py
  - tests/test_prompts.py
  - tests/test_trace_ledger.py
  - tests/transcript/test_jsonl_store.py
  - tests/transcript/test_sqlite_store.py
---

## 改了什么

- 将 `transcript` 存储由 SQLite 替换为每任务单文件 JSONL 实现 `JsonlTranscriptStore`（`<root_dir>/<task_id>.jsonl`，`seq` 等于从 0 起物理行号，支持同实例多线程追加、UUID 路径防护、整份文件与半行损坏检测、时区与 `fold` 还原，以及事件名+键值诊断日志），并由工作流删除 `SqliteTranscriptStore`、`event_codec.py` 与 `test_sqlite_store.py`。
- 取消全局错误根 `memlab.errors`（含 `MissingTranscriptError`、`ReadOnlyViolationError`），让 `RunnerError`、`TranscriptStoreError`、`TraceError`、`PromptError` 各自直接继承 `Exception` 并从所属模块出口导出。
- 将七个业务模块的模型目录从 `schema/` 统一迁移为 `schemas/`，同步所有引用、冷进程隔离测试与契约测试。
- 拆分 `AnthropicToolRunner.run`：将 `BetaMessage` 字段提取与文本拼接放入 `llm/anthropic_response.py`，将用量累加、耗时快照、输出 postcondition 校验与结构化失败日志放入 `llm/utils/runner_support.py`；让 `FakeLlmRunner` 在单次 `memory_tool.execute()` 抛出普通 `Exception` 时继续执行下一条命令，并为两个 `LlmRunnerProtocol` 实现补充参数化契约测试及 `is_error: true` 转发测试。
- 同步更新 `docs/spec/llm.md`（v2.0.0）、`docs/spec/transcript.md`（v4.0.0），新增 `docs/spec/trace.md`（v1.0.0）与 `docs/spec/prompts.md`（v1.0.0），补充 `docs/设计梳理/07-设计记录-runner与状态文件.md` 中的 JSONL 布局与单进程写入前提，并拆分更新 `llm` 与 `transcript` 的 PlantUML 流程图与数据流图。

## 为什么这么改

- 对齐 `ai-coding-paradigm` v16 规范：消除全局错误根、统一 `schemas/` 命名、确保业务模块 `utils/` 不拆装外部原始结构、精简顶层入口方法并补全 postcondition 与结构化诊断日志。
- `transcript` 现行设计仅需只追加与按任务读取，且后续 runner 只读视图按任务与序号组织，切换到每任务单文件 JSONL 更贴合需求且减少 SQLite 事务与建表复杂度。

## 取舍

- `JsonlTranscriptStore` 明确假设同一根目录同一时间仅单进程写入（不支持多进程写入），用进程内锁换取简单清晰的顺序与一致语义，并在 spec 与设计记录中显式写明。
- 不迁移旧的 SQLite 数据（当前尚无使用方）。
- `FakeLlmRunner` 在工具抛错后仅捕获普通 `Exception` 并记录调试日志后继续，保留 `BaseException` 控制流异常不被吞掉。

## 影响面

- 不兼容变更：`memlab.errors` 移除，`memlab.<模块>.schema` 迁移至 `memlab.<模块>.schemas`，`SqliteTranscriptStore` 替换为 `JsonlTranscriptStore`。
- 实施前基线（`a897133`）：`uv run ruff check .` 无问题；`uv run mypy --strict src tests` 62 个源文件无错误；`uv run pytest` 78 项通过（基线 `test_fake_llm_runner_command_replay_repeat_and_errors` 显式断言工具抛错时中止，实施前未先单独编写并运行新的 Fake 复现失败用例再改实现）。
- 事后基线复验（由 Claude 代用户在仓库外由 `git archive` 导出的 `a897133` 隔离临时目录中执行，未改动本仓库工作树）：运行等价用例 `tests/llm/test_fake_repro.py::test_fake_continues_after_tool_error`（`FakeLlmRunner` 脚本为 `view`、`create` 两条命令，工具对 `view` 抛 `RuntimeError("view failed")`，断言 `run` 返回预设 `RunnerOutput` 且两条命令都被记录）；命令 `uv run pytest tests/llm/test_fake_repro.py` 退出码 `1`（`1 failed`），失败原因为 `RuntimeError: view failed` 从 `src/memlab/llm/fake_llm_runner.py:90` 的 `memory_tool.execute(command)` 直接传出 `run()`，首条命令抛错后提前退出、第二条命令未执行（首次运行因复现用例自身漏填 `RunnerUsage.model` 报 `ValidationError`，补上后得到上述结果）。
- 验收命令（删除 `sqlite_store.py` 与 `test_sqlite_store.py` 后原样运行）：`uv run ruff check .` 通过；`uv run mypy --strict src tests` 63 个源文件无错误；`uv run pytest` 75 项全部通过（当前 Windows 环境无创建符号链接特权 `WinError 1314`，符号链接拒绝用例通过 `Path.is_symlink` 替身覆盖，未执行真实 OS 符号链接测试）。未安装 `pytest-cov` / `mutmut`，分支覆盖与变异测试未执行。
