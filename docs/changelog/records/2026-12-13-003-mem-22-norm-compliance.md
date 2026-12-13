---
date: 2026-12-13
module: trace
change_type: feature
layer: business
files:
  - src/memlab/trace/jsonl_ledger.py
  - src/memlab/trace/interface/protocol.py
  - src/memlab/trace/utils/__init__.py
  - src/memlab/trace/docs/trace.flow.puml
  - src/memlab/trace/docs/trace.dataflow.puml
  - src/memlab/transcript/jsonl_store.py
  - src/memlab/facade/utils/__init__.py
  - src/memlab/facade/docs/facade.flow.puml
  - src/memlab/facade/docs/facade.dataflow.puml
  - tests/trace/test_jsonl_ledger_encoding.py
  - tests/test_architecture_isolation.py
  - tests/test_errors.py
  - tests/test_module_schemas.py
  - docs/spec/trace.md
  - docs/changelog/tags.yaml
  - docs/changelog/records/2026-12-13-003-mem-22-norm-compliance.md
  - docs/归档/2026-12-10-首轮设计/05-API机制类图与模块设计.md
  - docs/归档/2026-12-10-首轮设计/assets/05-main-flow.png
  - docs/归档/2026-12-10-首轮设计/assets/05-runner-loop.png
  - docs/归档/2026-12-10-首轮设计/assets/05-data-flow.png
  - src/memlab/injection/__init__.py
  - src/memlab/injection/interface/__init__.py
  - src/memlab/injection/interface/protocol.py
  - src/memlab/injection/schemas/__init__.py
  - src/memlab/injection/schemas/models.py
  - src/memlab/notes/__init__.py
  - src/memlab/notes/interface/__init__.py
  - src/memlab/notes/interface/protocol.py
  - src/memlab/notes/schemas/__init__.py
  - src/memlab/notes/schemas/models.py
  - src/memlab/relation/__init__.py
  - src/memlab/relation/interface/__init__.py
  - src/memlab/relation/interface/protocol.py
  - src/memlab/relation/schemas/__init__.py
  - src/memlab/relation/schemas/models.py
  - src/memlab/representation/__init__.py
  - src/memlab/representation/interface/__init__.py
  - src/memlab/representation/interface/protocol.py
  - src/memlab/representation/schemas/__init__.py
  - src/memlab/representation/schemas/models.py
  - src/memlab/prompts/__init__.py
  - src/memlab/prompts/errors.py
  - src/memlab/prompts/registry.py
  - src/memlab/prompts/templates/__init__.py
  - src/memlab/prompts/templates/registry.json
  - src/memlab/prompts/templates/retrieve.md
  - src/memlab/prompts/templates/write.md
  - tests/test_prompts.py
  - docs/spec/prompts.md
  - docs/设计梳理/05-API机制类图与模块设计.md
  - docs/设计梳理/assets/05-main-flow.png
  - docs/设计梳理/assets/05-runner-loop.png
  - docs/设计梳理/assets/05-data-flow.png
---

# MEM-22 规范整改：trace 异常翻译、遗留模块清理与现行模块补齐

## 改了什么

1. **trace 编码异常翻译与契约补全**：
   - 在 `src/memlab/trace/jsonl_ledger.py` 的 `read_all()` 中捕获 `UnicodeDecodeError`，记录不含正文的结构化警告日志后，使用 `raise ... from exc` 转换为 `TraceReadError`（保留账本路径与 `TRACE_READ_ERROR`）。
   - 在 `src/memlab/trace/interface/protocol.py` 的 `TraceLedgerProtocol.append` / `query` docstring 及 `JsonlTraceLedger` 实现中补明调用方前置条件，并在 `append` / `read_all` / `query` 出口补充 postcondition assert（其中 `read_all` 与 `query` 检查返回元素属于契约允许的三个具体子模型 `EventIngestTrace | LlmRunTrace | FsChangeTrace`）。
   - 新增回归测试 `tests/trace/test_jsonl_ledger_encoding.py`，覆盖 `read_all()` 与 `query()` 读取非法 UTF-8 账本的错误翻译。
   - 将 `docs/spec/trace.md` 从 `v1.0.0` 升至 `v1.0.1`。
2. **transcript 出口后置条件**：
   - 在 `src/memlab/transcript/jsonl_store.py` 的 `JsonlTranscriptStore.append()` 公共出口补充后置条件断言（`event_id`、`seq`、`occurred_at`、`kind` 及 task/child 绑定关系）。
3. **遗留模块删除与首轮文档归档**：
   - 清理 `tests/test_architecture_isolation.py`、`tests/test_errors.py`、`tests/test_module_schemas.py` 中对 `injection`、`notes`、`relation`、`representation`、`prompts` 的引用与专属用例，保留现行模块全部断言。
   - 将 `05-API机制类图与模块设计.md` 及三张配图归档至 `docs/归档/2026-12-10-首轮设计/`（修正归档内相对链接）；五个旧包、专属测试 `tests/test_prompts.py`、`docs/spec/prompts.md` 及旧路径 05 文档与配图已按获批删除清单移除。
4. **现行模块目录、图与标签**：
   - 为 `facade` 与 `trace` 补齐 `utils/__init__.py`。
   - 新增 `src/memlab/trace/docs/trace.flow.puml` 与 `trace.dataflow.puml`，按实现拆分 `mkdir` / `write` / `flush` 并清晰区分 `trace` 侧与存储侧的读写职责。
   - 修正 `src/memlab/facade/docs/facade.flow.puml` 各图对象清单与泳道，并将 `facade.dataflow.puml` 对应拆分为五个独立边界数据流图。
   - 按用户批准在 `docs/changelog/tags.yaml` 的 `module` 列表新增 `trace`。

## 为什么这么改

消除 `JsonlTraceLedger.read_all()` 对非法 UTF-8 账本直接抛出未翻译 `UnicodeDecodeError` 的契约缺陷，清理首轮设计遗留的空契约与旧 `prompts` 模块引用，并补齐 `ai-coding-paradigm` v16 要求的目录结构、契约前置/后置条件、PlantUML 双图与变更标签。

## 取舍

- `JsonlTraceLedger.append()` 的出口断言检查 `fh.write(line)` 返回的逻辑字符数与 `len(line)` 一致，避免每次追加都回读整份账本文件带来额外 I/O 开销。
- 遗留文件与旧路径 05 文档/配图的物理删除由 issueflow 脚本在执行方提交结果后统一执行，执行方仅清理共享测试中的引用并完成归档写入。

## 影响面

- 影响 `trace`、`transcript`、`facade` 模块的契约文档、边界图与共享回归测试；三张 PNG 配图已由用户方代为复制到归档目录。
- 回归与全量检查结果：
  - 改动前基线（执行 `uv run pytest`，含遗留文件）：88 passed in 7.49s。
  - 先失败后通过：`uv run pytest tests/trace/test_jsonl_ledger_encoding.py` 修复前 2 failed（`UnicodeDecodeError`），修复后 `uv run pytest tests/trace/test_jsonl_ledger_encoding.py tests/test_trace_ledger.py` 8 passed。
  - 本次最终全量检查（旧文件删除后）：
    - `uv run ruff check .`：通过（All checks passed!）。
    - `uv run mypy --strict src tests`：通过（Success: no issues found in 44 source files）。
    - `uv run pytest`：通过（79 passed in 6.75s）。
