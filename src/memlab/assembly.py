"""memlab 唯一装配入口：加载集中配置、初始化存储与适配器并组装 MemoryFacadeProtocol。"""

from __future__ import annotations

import json
import threading
from importlib.resources import files
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from memlab.adapters.host.host_facade import HostFacade
from memlab.adapters.index_update.index_update_tool import IndexUpdateTool
from memlab.adapters.note_write.note_write_tool import NoteWriteTool
from memlab.adapters.state_update.state_update_tool import StateUpdateTool
from memlab.adapters.transcript.transcript_tool import TranscriptTool
from memlab.errors import AssemblyError
from memlab.facade.interface import MemoryFacadeProtocol
from memlab.llm.interface import LlmRunnerProtocol
from memlab.orchestrator import WriteFlow
from memlab.orchestrator.observability import (
    EnvelopeObserver,
    ObservationLedger,
    ObservedIndexUpdateTool,
    ObservedNoteWriteTool,
    ObservedStateUpdateTool,
    ObservedTranscriptTool,
    ObservedWriteFlow,
    TokenBudget,
)
from memlab.orchestrator.prompts import (
    load_update_index_prompt,
    load_update_state_prompt,
    load_write_note_prompt,
)
from memlab.transcript import JsonlTranscriptStore, TranscriptStoreError

_ROOT_LOCKS_GUARD = threading.Lock()
_ROOT_LOCKS: dict[Path, threading.Lock] = {}


def _get_shared_write_lock(resolved_root: Path) -> threading.Lock:
    """为同一规范化 data_root 返回进程内共享的写流程串行锁。"""
    with _ROOT_LOCKS_GUARD:
        lock = _ROOT_LOCKS.get(resolved_root)
        if lock is None:
            lock = threading.Lock()
            _ROOT_LOCKS[resolved_root] = lock
        return lock


class _RunnerSettings(BaseModel):
    """集中运行参数中的 runner 配置节。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    max_tokens: int = Field(gt=0)
    max_iterations: int = Field(gt=0)

    @field_validator("max_tokens", "max_iterations", mode="before")
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        """拒绝布尔值隐式转换为整数。"""
        if isinstance(value, bool):
            raise ValueError("runner setting must be a positive integer, not bool")
        return value


class _ObservabilitySettings(BaseModel):
    """集中运行参数中的可观测性软预算配置节。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    input_token_budget: int = Field(ge=0)
    output_token_budget: int = Field(ge=0)

    @field_validator("input_token_budget", "output_token_budget", mode="before")
    @classmethod
    def _reject_bool(cls, value: object) -> object:
        """拒绝布尔值隐式转换为整数。"""
        if isinstance(value, bool):
            raise ValueError("observability budget must be a non-negative integer, not bool")
        return value


class RuntimeSettings(BaseModel):
    """从 config/runtime/settings.json 加载的强类型运行配置。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    runner: _RunnerSettings
    observability: _ObservabilitySettings


def _detect_source_repo_root() -> Path | None:
    """若当前位于源码工作树则返回仓库根目录，否则返回 None。"""
    current = Path(__file__).resolve()
    if len(current.parents) < 3:
        return None
    src_dir = current.parents[1]
    repo_root = current.parents[2]
    if (
        src_dir.name == "src"
        and (repo_root / "pyproject.toml").is_file()
        and (repo_root / "config" / "runtime" / "settings.json").is_file()
    ):
        return repo_root
    return None


def load_runtime_settings() -> RuntimeSettings:
    """加载并校验运行配置（源码树读根 config/runtime/settings.json，安装态读包资源）。

    承诺:
        返回经过强类型校验的不可变 RuntimeSettings。
    失败:
        配置文件缺失、不可读、JSON 非法或字段校验失败时抛出 AssemblyError。
    前置:
        无外部前置条件。
    """
    repo_root = _detect_source_repo_root()
    try:
        if repo_root is not None:
            raw_bytes = (repo_root / "config" / "runtime" / "settings.json").read_bytes()
        else:
            raw_bytes = (
                files("memlab").joinpath("_config/runtime/settings.json").read_bytes()
            )
    except (OSError, FileNotFoundError, ModuleNotFoundError) as exc:
        raise AssemblyError("Failed to read runtime settings configuration") from exc

    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
        return RuntimeSettings.model_validate(parsed)
    except (UnicodeDecodeError, json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise AssemblyError("Invalid runtime settings configuration") from exc


def _create_real_runner(model: str, settings: RuntimeSettings) -> LlmRunnerProtocol:
    """在真实模式下构造 Anthropic 客户端与 AnthropicToolRunner。"""
    try:
        from anthropic import Anthropic, AnthropicError

        from memlab.llm import AnthropicToolRunner

        client = Anthropic()
        return AnthropicToolRunner(
            client=client,
            model=model,
            max_tokens=settings.runner.max_tokens,
            max_iterations=settings.runner.max_iterations,
        )
    except (AnthropicError, OSError, ValueError, RuntimeError) as exc:
        raise AssemblyError("Failed to initialize Anthropic runner") from exc


def build_memory(
    data_root: Path,
    *,
    model: str | None = None,
    runner: LlmRunnerProtocol | None = None,
) -> MemoryFacadeProtocol:
    """装配并返回供宿主调用的 MemoryFacadeProtocol 实例。

    承诺:
        校验参数组合后加载集中配置与提示词，初始化数据根目录、JSONL 存储、
        可观测性账本、适配器包装与写任务串行锁，返回完整可用的 MemoryFacadeProtocol。
    失败:
        参数组合不合法（如缺失或混填 model 与 runner、非法 data_root）抛出 ValueError；
        配置读取、提示词加载、目录创建或依赖初始化失败抛出 AssemblyError。
    前置:
        data_root 为有效 Path；真实模式提供非空 model 且省略 runner，
        离线/测试模式注入 runner 且省略 model。
    """
    # step 1: 校验参数组合与路径前置条件
    if not isinstance(data_root, Path) or not str(data_root).strip():
        raise ValueError("data_root must be a non-empty pathlib.Path")
    if runner is None:
        if not isinstance(model, str) or not model.strip():
            raise ValueError("model must be a non-empty string when runner is not provided")
    elif model is not None:
        raise ValueError("model must be omitted when runner is provided")

    # step 2: 加载集中运行配置（提示词模板在写任务追加成功后按需加载）
    settings = load_runtime_settings()

    # step 3: 初始化受控数据根目录与 transcript 存储
    try:
        resolved_root = data_root.resolve()
        if resolved_root.exists() and not resolved_root.is_dir():
            raise AssemblyError("data_root exists and is not a directory")
        resolved_root.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        raise AssemblyError("Failed to initialize data_root directory") from exc

    try:
        store = JsonlTranscriptStore(resolved_root / "transcript")
    except TranscriptStoreError as exc:
        raise AssemblyError("Failed to initialize transcript store") from exc

    # step 4: 解析真实或注入 runner，并装配可观测包装、写流程与入口适配器
    effective_runner = (
        runner if runner is not None else _create_real_runner(model.strip(), settings)  # type: ignore[union-attr]
    )
    ledger = ObservationLedger(resolved_root / "observability.jsonl")
    budget = TokenBudget(
        input_token_budget=settings.observability.input_token_budget,
        output_token_budget=settings.observability.output_token_budget,
    )
    observer = EnvelopeObserver(ledger, budget)

    transcript_tool = ObservedTranscriptTool(TranscriptTool(store), observer)
    state_update_tool = ObservedStateUpdateTool(
        StateUpdateTool(resolved_root, effective_runner),
        observer,
    )
    note_write_tool = ObservedNoteWriteTool(
        NoteWriteTool(resolved_root, effective_runner),
        observer,
    )
    index_update_tool = ObservedIndexUpdateTool(
        IndexUpdateTool(resolved_root, effective_runner),
        observer,
    )
    write_flow = ObservedWriteFlow(
        WriteFlow(
            transcript_tool,
            state_update_tool,
            note_write_tool,
            index_update_tool,
            load_update_state_prompt,
            load_write_note_prompt,
            load_update_index_prompt,
            _get_shared_write_lock(resolved_root),
        ),
        observer,
    )
    return HostFacade(write_flow)
