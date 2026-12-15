---
date: 2026-12-15
module: memory_tool
change_type: bugfix
layer: business
files:
  - .gitattributes
  - src/memlab/memory_tool/utils/files.py
  - src/memlab/transcript/jsonl_records.py
  - src/memlab/trace/jsonl_ledger.py
  - src/memlab/orchestrator/observability/ledger.py
  - tests/memory_tool/test_scoped_memory_tool.py
  - tests/transcript/test_jsonl_store.py
  - tests/trace/test_jsonl_ledger_encoding.py
  - tests/orchestrator/observability/test_observation.py
  - docs/changelog/tags.yaml
  - docs/changelog/records/2026-12-15-002-mem-26-windows-newlines.md
---

## 改了什么

- 在 `src/memlab/memory_tool/utils/files.py` 中抽取出共享的临时文件打开标志 `_TEMP_FILE_OPEN_FLAGS = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_BINARY", 0)`，供排他创建（`create_physical_file`）和原子编辑（`_atomic_write_utf8`）两处 `os.open` 共用，确保 Windows 下不再将 UTF-8 字节中的 `\n` 自动改写为 `\r\n`，同时在其他操作系统上保持兼容。
- 排查 `src/memlab/` 下所有写文件位置后，同步修复了三处以默认文本模式写入 UTF-8 JSONL 的位置，显式传入 `newline="\n"`，保留原有打开模式、刷新及错误处理语义：
  - `src/memlab/transcript/jsonl_records.py`：`write_event_line` 中的 `path.open(mode, encoding="utf-8", newline="\n")`（覆盖排他创建与追加）。
  - `src/memlab/trace/jsonl_ledger.py`：`JsonlTraceLedger.append` 中的 `self._ledger_path.open("a", encoding="utf-8", newline="\n")`。
  - `src/memlab/orchestrator/observability/ledger.py`：`ObservationLedger.record` 中的 `self._path.open("a", encoding="utf-8", newline="\n")`。
- 排查范围与结论：除上述四处外，`src/memlab/prompt_manager/` 仅包含对 `config/prompts/prompts.yaml` 与模板文件的读取与校验，无写入路径；`docs/spec/memory_tool.md` 保持 `v2.0.0` 不变。
- 在 `tests/memory_tool/test_scoped_memory_tool.py` 中拆分并新增两个独立回归用例：`test_create_str_replace_insert_preserve_lf_bytes_without_crlf`（`create` → 多行/单行 `str_replace` → `insert` 逐字节验证）与 `test_seeded_atomic_edit_preserves_lf_bytes_without_crlf`（独立字节种子覆盖原子编辑路径），并在 `tests/transcript/test_jsonl_store.py`、`tests/trace/test_jsonl_ledger_encoding.py` 与 `tests/orchestrator/observability/test_observation.py` 中补充了逐字节验证 LF 落盘且不含 `\r` 的断言。
- 经用户确认，向 `docs/changelog/tags.yaml` 的 `change_type` 新增可选值 `bugfix`，本变更记录使用 `bugfix`。
- 经用户批准方案 A，在仓库根目录新增 `.gitattributes`（仅一行 `src/memlab/orchestrator/prompts/*.txt text eol=lf`），并将当前工作副本的 `src/memlab/orchestrator/prompts/update_state.txt` 恢复为登记指纹对应的 LF 字节，以解决 Windows 检出时 Git 自动将模板转为 CRLF 导致 `test_verify_prompt_registry_matches_repo_config` 失败的基线问题（不改动 `prompt_manager` 校验逻辑与 `config/prompts/prompts.yaml`）。

## 为什么这么改

- Windows 下 `os.open` 未传 `os.O_BINARY` 时，C 运行时会按文本模式将 `\n` 转换为 `\r\n`，导致 `ScopedMemoryTool` 创建或编辑后的物理文件出现 `\r\n`，进而使后续多行 `str_replace` 匹配失败、单行 `str_replace` 叠加 `\r\r\n`。
- 同样地，`Path.open(..., encoding="utf-8")` 未显式指定 `newline="\n"` 时，Windows 默认 `os.linesep`（`\r\n`）会在写入 JSONL 行尾时产生 CRLF。
- 仓库此前缺少 `.gitattributes`，Windows 下 Git 检出 `update_state.txt` 会将 `\n` 转为 `\r\n`，导致 `prompt_manager` 按原始字节计算出的 SHA-256 与登记值不一致。

## 取舍

- 对 `memory_tool/utils/files.py` 使用 `getattr(os, "O_BINARY", 0)` 与既有 `os.O_CREAT | os.O_EXCL | os.O_WRONLY` 组合，因为该模块写入的是已编码好的 UTF-8 `bytes`，直接走二进制描述符是最准确的语义，且跨平台无条件安全。
- 对 JSONL 写入点（transcript、trace、observability）保持 `Path.open(..., encoding="utf-8", newline="\n")` 的文本写入接口而非整体改为二进制写入，改动最小且不改变既有的排他创建/追加模式与异常处理逻辑。
- 对 `update_state.txt` 采用 `.gitattributes` 锁定 LF（方案 A）而非在 `prompt_manager` 内忽略 `\r\n`，从而保留原始字节 SHA-256 校验契约。
- 既有的历史记忆/账本文件不作迁移或回写，读取侧兼容逻辑保持不变。

## 影响面

- 修复后 `memory_tool`、`transcript`、`trace`、`orchestrator/observability` 在 Windows 上均逐字节写入 LF，且 prompt 模板在 Windows 检出后保持 LF，无接口、schema 或 spec 契约变更。MEM-25 的打包安装检查将由桌面会话在合入后跟进验证。
- 测试与检查：
  - 改前基线（`uv run pytest`）：141 passed, 1 failed（基线既有失败 `tests/prompt_manager/test_registry.py::test_verify_prompt_registry_matches_repo_config`，系 Windows 检出 `update_state.txt` 为 CRLF 所致）。
  - 补写测试后、改实现前（`uv run pytest tests/memory_tool/test_scoped_memory_tool.py tests/transcript/test_jsonl_store.py tests/trace/test_jsonl_ledger_encoding.py tests/orchestrator/observability/test_observation.py`）：4 failed, 46 passed（新增/增强的 LF 字节断言均因 Windows 写出 `\r\n` 按预期失败）。
  - 最终复验：
    - `uv run ruff check .`：通过（All checks passed!）。
    - `uv run mypy --strict src tests`：通过（Success: no issues found in 114 source files）。
    - `uv run pytest`：全量通过（145 passed in 8.62s）。
