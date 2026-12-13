---
date: "2026-12-13"
module: facade
change_type: spec
layer: business
files:
  - docs/spec/facade.md
  - docs/changelog/tags.yaml
  - src/memlab/facade/__init__.py
  - src/memlab/facade/errors.py
  - src/memlab/facade/interface/__init__.py
  - src/memlab/facade/interface/protocol.py
  - src/memlab/facade/schemas/__init__.py
  - src/memlab/facade/schemas/models.py
  - src/memlab/facade/docs/facade.flow.puml
  - src/memlab/facade/docs/facade.dataflow.puml
  - tests/facade/test_contract.py
  - tests/test_architecture_isolation.py
  - src/memlab/facade/schemas/envelopes.py
  - tests/test_facade_schemas.py
---

## 改了什么
- 新增 `docs/spec/facade.md`（v1.0.0），定义宿主与验证方调用的 `MemoryFacadeProtocol` 五个同步接口契约、五对强类型请求/响应模型、`FacadeUsage`、`FacadeFailure` 及独立 `FacadeError` 错误体系。
- 新增 `src/memlab/facade/errors.py` 并更新 `src/memlab/facade/__init__.py`（直接基于 `__all__` 按需懒加载导出 `FacadeError`、`FacadeInvalidFieldError`、`FacadeTaskNotFoundError`、`FacadeWriteError`），确保 `FacadeError` 直接继承 `Exception`、构造函数具备前置与后置断言且单独导入契约出口时不加载 `errors.py`。
- 新增 `src/memlab/facade/schemas/models.py` 并更新 `src/memlab/facade/schemas/__init__.py`，提供五对不可变、禁止额外字段的请求/响应模型及值类型，移除旧信封导出；新增 `src/memlab/facade/interface/protocol.py` 与 `__init__.py` 定义 `MemoryFacadeProtocol`。
- 新增边界流程图 `src/memlab/facade/docs/facade.flow.puml` 与数据流图 `src/memlab/facade/docs/facade.dataflow.puml`。
- 新增 `tests/facade/test_contract.py` 并扩展 `tests/test_architecture_isolation.py`；在 `docs/changelog/tags.yaml` 新增 `module: facade`（`layer` 使用既有 `business`）。
- 归档旧信封 `src/memlab/facade/schemas/envelopes.py` 与旧测试 `tests/test_facade_schemas.py` 交由 issueflow 脚本在提交结果后删除。

## 为什么这么改
- 现有 `envelopes.py` 要求宿主提供 `event_id` 与 `seq`，且接口为旧版 `ingest_note` / `get_injection` / `retrieve`，与现行设计记录 07、顶层流程图 06 及 `docs/spec/transcript.md`（v4.0.0）不匹配。
- 需要先定下 facade 对外接口契约、错误边界、部分成功语义与 spec（v1.0.0），作为后续编排层、适配层与装配函数的依据。

## 取舍
- 四种写入请求共用基类 `_WriteRequestBase` 承载 `occurred_at`、`metadata`、`payload_json`，统一 `frozen=True, extra="forbid"`，避免重复字段定义并天然拒绝 `event_id`、`seq`、`kind` 及非任务请求的 `scope`、混填估计/验证字段。
- 采用响应内嵌 `FacadeFailure` 表达写任务、写结果、补验证的部分成功与只读查询失败，同时以 `FacadeInvalidFieldError` / `FacadeTaskNotFoundError` / `FacadeWriteError` 区分方法边界校验失败、引用不存在与落盘前存储故障。
- `mutmut` 变异测试未执行：本轮检查环境未安装 `mutmut` 且受允许命令清单限制无法执行额外安装或工具命令。

## 影响面
- 影响 `memlab.facade`、`memlab.facade.interface`、`memlab.facade.schemas` 全部对外契约，旧信封导出与旧测试已移除；不涉及实现模块与业务模块代码修改。
- 交付图：`src/memlab/facade/docs/facade.flow.puml`、`src/memlab/facade/docs/facade.dataflow.puml`。
- 改动前基线结果：
  - `uv run ruff check .`：通过（All checks passed!）。
  - `uv run mypy --strict src tests`：通过（63 source files, 0 issues）。
  - `uv run pytest`：通过（75 passed in 5.28s）。
- 改动后完整验收结果：
  - `uv run ruff check .`：通过（All checks passed!）。
  - `uv run mypy --strict src tests`：通过（66 source files, 0 issues）。
  - `uv run pytest`：通过（88 passed in 6.53s）。
- 未执行步骤：`mutmut` 变异测试未执行（环境未安装 `mutmut` 且受允许命令清单限制）。
