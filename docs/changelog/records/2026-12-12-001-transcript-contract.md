---
date: 2026-12-12
module: transcript
change_type: spec
layer: business
files:
  - docs/spec/transcript.md
  - src/memlab/transcript/schema/models.py
  - src/memlab/transcript/interface/protocol.py
  - src/memlab/transcript/errors.py
  - src/memlab/transcript/__init__.py
  - tests/test_module_schemas.py
  - src/memlab/transcript/docs/transcript.flow.puml
  - src/memlab/transcript/docs/transcript.dataflow.puml
  - src/memlab/trace/__init__.py
  - docs/changelog/tags.yaml
---

## 改了什么
- 新增 `docs/spec/transcript.md`（v2.0.0），定义 `TranscriptEvent` 2.0 字段约束、生命周期、具名错误与 `TranscriptStoreProtocol` 契约。
- 更新 `src/memlab/transcript/schema/models.py`，限定 `kind` 为 `task`/`detail`/`result`，按记录种类和写入前后状态校验必填、可选与禁填字段。
- 新增 `src/memlab/transcript/errors.py`（`TranscriptStoreError`、`TranscriptTaskNotFoundError`、`TranscriptScopeMismatchError`），并在 `src/memlab/transcript/__init__.py` 按懒加载方式导出。
- 更新 `src/memlab/transcript/interface/protocol.py`：`append` 返回补齐字段后的 `TranscriptEvent`，移除 `append_batch`，新增 `list_by_task`，明确 `list_by_scope` 的 `(occurred_at, 任务标识, seq)` 全序与 `limit` 截取顺序。
- 更新 `tests/test_module_schemas.py` 覆盖四种记录的合法/非法构造、不可变性、JSON 往返、错误导出（含仅含空白的非空字符串参数）与协议签名；交付 `src/memlab/transcript/docs/transcript.flow.puml` 与 `transcript.dataflow.puml`，并初始化 `docs/changelog/tags.yaml`。
- 经用户与设计方批准，在 `src/memlab/trace/__init__.py` 补充 `TYPE_CHECKING` 静态导出声明（不改运行时懒加载行为），以消除 `tests/test_trace_ledger.py` 的既有全量 `mypy --strict` 阻塞。

## 为什么这么改
依据 `docs/设计梳理/07-设计记录-runner与状态文件.md` 第三节，将 `TranscriptEvent` 从通用事件改版为以 `kind` 区分任务、细节、估计结果与验证结果的强约束契约，并由存储层统一分配 `event_id` 和任务内 `seq`，为后续 MEM-8 SQLite 存储实现提供明确且无歧义的契约边界。

## 取舍
- 继续使用单个 `TranscriptEvent` 模型配合模型校验器表达多态约束，不拆分为多个记录类，便于存储层统一序列化与协议签名稳定；代价是部分字段在特定 `kind` 下需保持 `None`。
- `src/memlab/transcript/__init__.py` 补充 `TYPE_CHECKING` 静态导入声明以配合 `__getattr__` 懒加载，在不触发运行时急切加载的前提下通过 `mypy --strict`。

## 影响面
影响 `memlab.transcript` 的数据契约、存储协议与模块测试，以及 `memlab.trace` 的静态类型导出声明；`facade` 对外信封与 SQLite 存储实现不在本次改动范围内。测试结果：`uv run ruff check .` 通过；`uv run mypy --strict src tests` 通过（0 issues）；`uv run pytest` 全量 57 项通过。
