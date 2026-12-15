"""架构与模块隔离回归测试：SDK 零重导入、业务模块零横向依赖、统一出口约束。"""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

BUSINESS_MODULES: tuple[str, ...] = (
    "transcript",
    "llm",
    "trace",
    "memory_tool",
)

INTERFACE_BUSINESS_MODULES: tuple[str, ...] = (
    "transcript",
    "llm",
    "trace",
)

SRC_MEMLAB_DIR = Path(__file__).resolve().parents[1] / "src" / "memlab"


def _collect_imported_modules(file_path: Path) -> set[str]:
    """用 AST 收集单个 Python 文件中所有静态 import 的顶层/完整模块路径。"""
    tree = ast.parse(file_path.read_text(encoding="utf-8"), filename=str(file_path))
    imported: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                imported.add(alias.name)
        elif isinstance(node, ast.ImportFrom):
            if node.level > 0:
                # 相对导入还原为包路径，防止跨模块相对导入绕过检查
                rel_parts = file_path.relative_to(SRC_MEMLAB_DIR.parent).with_suffix("").parts
                base_parts = rel_parts[: len(rel_parts) - node.level]
                prefix = ".".join(base_parts)
                target = f"{prefix}.{node.module}" if node.module else prefix
                imported.add(target)
            elif node.module:
                imported.add(node.module)
    return imported


def test_importing_all_interfaces_and_schemas_does_not_load_anthropic() -> None:
    """验证导入全部 3 个业务模块与 facade 契约出口后 anthropic 不进入 sys.modules。"""
    # step 1: 在干净子进程中导入全部公开契约出口，避免同进程其他用例干扰
    modules_to_import = [
        "memlab.facade.interface",
        "memlab.facade.schemas",
        *(f"memlab.{mod}.interface" for mod in INTERFACE_BUSINESS_MODULES),
        *(f"memlab.{mod}.schemas" for mod in BUSINESS_MODULES),
    ]
    probe_code = (
        "import importlib, sys\n"
        f"for name in {modules_to_import!r}:\n"
        "    importlib.import_module(name)\n"
        "leaked = [m for m in sys.modules if m == 'anthropic' or m.startswith('anthropic.')]\n"
        "assert not leaked, f'anthropic leaked into sys.modules: {leaked}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"SDK isolation check failed:\n{proc.stderr}"


def test_zero_lateral_imports_between_business_modules() -> None:
    """AST 扫描确认 3 个业务模块之间零横向 import。"""
    violations: list[str] = []
    for owner in BUSINESS_MODULES:
        owner_dir = SRC_MEMLAB_DIR / owner
        other_modules = set(BUSINESS_MODULES) - {owner}
        for py_file in sorted(owner_dir.rglob("*.py")):
            for mod_path in _collect_imported_modules(py_file):
                parts = mod_path.split(".")
                if len(parts) >= 2 and parts[0] == "memlab" and parts[1] in other_modules:
                    rel = py_file.relative_to(SRC_MEMLAB_DIR)
                    violations.append(f"{rel} imports {mod_path}")
    assert not violations, "Business module lateral imports detected:\n" + "\n".join(violations)


def test_facade_contracts_have_no_direct_business_module_or_sdk_imports() -> None:
    """AST 扫描确认 facade 契约目录不直接 import 业务模块或 anthropic SDK。"""
    contract_dirs = (
        SRC_MEMLAB_DIR / "facade" / "schemas",
        SRC_MEMLAB_DIR / "facade" / "interface",
    )
    forbidden_roots = {f"memlab.{mod}" for mod in BUSINESS_MODULES}
    violations: list[str] = []
    for contract_dir in contract_dirs:
        for py_file in sorted(contract_dir.rglob("*.py")):
            for mod_path in _collect_imported_modules(py_file):
                if mod_path == "anthropic" or mod_path.startswith("anthropic."):
                    violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")
                if any(
                    mod_path == root or mod_path.startswith(f"{root}.") for root in forbidden_roots
                ):
                    violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")
    assert not violations, "Forbidden imports in facade contracts:\n" + "\n".join(violations)


def test_facade_interface_and_schemas_do_not_load_implementation() -> None:
    """验证导入 memlab.facade.interface/schemas 时父包懒加载不急切导入 errors 与业务模块。"""
    probe_code = (
        "import importlib, sys\n"
        "importlib.import_module('memlab.facade.interface')\n"
        "importlib.import_module('memlab.facade.schemas')\n"
        "forbidden = ('memlab.facade.errors', 'anthropic')\n"
        "leaked = [m for m in forbidden if m in sys.modules]\n"
        "assert not leaked, f'facade errors or SDK leaked on contract import: {leaked}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"facade lazy-load isolation failed:\n{proc.stderr}"


def test_trace_interface_import_does_not_load_implementation() -> None:
    """验证导入 memlab.trace.interface 时父包懒加载不急切导入具体实现与错误模块。"""
    probe_code = (
        "import importlib, sys\n"
        "importlib.import_module('memlab.trace.interface')\n"
        "forbidden = ('memlab.trace.jsonl_ledger', 'memlab.trace.errors')\n"
        "leaked = [m for m in forbidden if m in sys.modules]\n"
        "assert not leaked, f'trace implementation leaked on interface import: {leaked}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"trace lazy-load isolation failed:\n{proc.stderr}"


def test_transcript_interface_import_does_not_load_implementation() -> None:
    """验证导入 memlab.transcript.interface/schemas 时不急切导入 JSONL 实现与错误模块。"""
    probe_code = (
        "import importlib, sys\n"
        "importlib.import_module('memlab.transcript.interface')\n"
        "importlib.import_module('memlab.transcript.schemas')\n"
        "forbidden = (\n"
        "    'memlab.transcript.jsonl_store',\n"
        "    'memlab.transcript.jsonl_records',\n"
        "    'memlab.transcript.errors',\n"
        ")\n"
        "leaked = [m for m in forbidden if m in sys.modules]\n"
        "assert not leaked, (\n"
        "    f'transcript implementation leaked on interface/schemas import: {leaked}'\n"
        ")\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"transcript lazy-load isolation failed:\n{proc.stderr}"


def test_llm_interface_import_does_not_load_implementation() -> None:
    """验证导入 memlab.llm.interface/schemas 时不急切导入具体实现、错误模块与 SDK。"""
    probe_code = (
        "import importlib, sys\n"
        "importlib.import_module('memlab.llm.interface')\n"
        "importlib.import_module('memlab.llm.schemas')\n"
        "forbidden = (\n"
        "    'memlab.llm.anthropic_tool_runner',\n"
        "    'memlab.llm.anthropic_response',\n"
        "    'memlab.llm.fake_llm_runner',\n"
        "    'memlab.llm.errors',\n"
        "    'anthropic',\n"
        ")\n"
        "leaked = [m for m in forbidden if m in sys.modules]\n"
        "assert not leaked, f'llm implementation leaked on interface/schemas import: {leaked}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"llm lazy-load isolation failed:\n{proc.stderr}"


def test_memory_tool_schemas_import_does_not_load_implementation() -> None:
    """验证导入 memlab.memory_tool.schemas 时不急切导入工具实现、错误模块与 SDK。"""
    probe_code = (
        "import importlib, sys\n"
        "importlib.import_module('memlab.memory_tool.schemas')\n"
        "forbidden = (\n"
        "    'memlab.memory_tool.scoped_memory_tool',\n"
        "    'memlab.memory_tool.errors',\n"
        "    'memlab.memory_tool.utils',\n"
        "    'anthropic',\n"
        ")\n"
        "leaked = [m for m in forbidden if m in sys.modules]\n"
        "assert not leaked, (\n"
        "    f'memory_tool implementation leaked on schemas import: {leaked}'\n"
        ")\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"memory_tool lazy-load isolation failed:\n{proc.stderr}"


def test_public_export_files_only_reexport_and_define_all() -> None:
    """确认所有 schema/interface 出口文件声明 __all__ 且不直接定义类或函数。"""
    export_modules = [
        "memlab.facade.interface",
        "memlab.facade.schemas",
        *(f"memlab.{mod}.interface" for mod in INTERFACE_BUSINESS_MODULES),
        *(f"memlab.{mod}.schemas" for mod in BUSINESS_MODULES),
    ]
    for mod_name in export_modules:
        mod = importlib.import_module(mod_name)
        exported_names = getattr(mod, "__all__", None)
        assert isinstance(exported_names, list) and exported_names, f"{mod_name} missing __all__"
        for symbol in exported_names:
            assert hasattr(mod, symbol), f"{mod_name}.__all__ lists missing symbol {symbol}"

        init_path = Path(str(mod.__file__))
        tree = ast.parse(init_path.read_text(encoding="utf-8"), filename=str(init_path))
        defined_entities = [
            node.name
            for node in tree.body
            if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
        ]
        assert not defined_entities, (
            f"{mod_name} __init__.py should only re-export, found: {defined_entities}"
        )


def test_legacy_facade_envelopes_removed_from_exports() -> None:
    """确认归档旧信封符号已从 memlab.facade.schemas 导出中移除。"""
    schemas_mod = importlib.import_module("memlab.facade.schemas")
    legacy_names = (
        "HostMetadataPair",
        "HostEventInput",
        "IngestEventReq",
        "IngestEventResp",
        "IngestNoteReq",
        "IngestNoteResp",
        "GetEventsReq",
        "GetEventsResp",
        "GetInjectionReq",
        "GetInjectionResp",
        "RetrieveReq",
        "RetrieveResp",
    )
    for legacy_name in legacy_names:
        assert not hasattr(schemas_mod, legacy_name), (
            f"Legacy symbol {legacy_name} should be removed from memlab.facade.schemas"
        )


def test_orchestrator_and_adapters_respect_dependency_direction() -> None:
    """AST 扫描确认 orchestrator、adapters 与业务模块严格遵守单向依赖隔离。"""
    violations: list[str] = []
    adapter_dirs = ("host", "transcript", "state_update", "note_write", "index_update")

    # step 1: 业务模块不得导入 adapters 或 orchestrator
    for owner in BUSINESS_MODULES:
        owner_dir = SRC_MEMLAB_DIR / owner
        for py_file in sorted(owner_dir.rglob("*.py")):
            for mod_path in _collect_imported_modules(py_file):
                if mod_path.startswith(("memlab.adapters", "memlab.orchestrator")):
                    violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")

    # step 2: 不同 adapters/<x> 之间不得互相导入，且 adapters 不得导入 orchestrator
    for adapter_name in adapter_dirs:
        adapter_dir = SRC_MEMLAB_DIR / "adapters" / adapter_name
        others = {f"memlab.adapters.{other}" for other in adapter_dirs if other != adapter_name}
        for py_file in sorted(adapter_dir.rglob("*.py")):
            for mod_path in _collect_imported_modules(py_file):
                if mod_path.startswith("memlab.orchestrator"):
                    violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")
                if any(mod_path == o or mod_path.startswith(f"{o}.") for o in others):
                    violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")

    # step 3: orchestrator 不得直接导入任何业务模块或 anthropic SDK
    orch_dir = SRC_MEMLAB_DIR / "orchestrator"
    forbidden_orch = {f"memlab.{mod}" for mod in BUSINESS_MODULES}
    for py_file in sorted(orch_dir.rglob("*.py")):
        for mod_path in _collect_imported_modules(py_file):
            if mod_path == "anthropic" or mod_path.startswith("anthropic."):
                violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")
            if any(mod_path == f or mod_path.startswith(f"{f}.") for f in forbidden_orch):
                violations.append(f"{py_file.relative_to(SRC_MEMLAB_DIR)} imports {mod_path}")

    assert not violations, "Architecture isolation violations:\n" + "\n".join(violations)


def test_importing_root_and_adapter_contracts_does_not_load_impl_or_sdk() -> None:
    """验证导入根包、共享 schemas 与适配层契约出口时不加载具体实现或 anthropic SDK。"""
    probe_code = (
        "import importlib, sys\n"
        "for name in (\n"
        "    'memlab',\n"
        "    'memlab.schemas',\n"
        "    'memlab.adapters.host',\n"
        "    'memlab.adapters.transcript',\n"
        "    'memlab.adapters.state_update',\n"
        "    'memlab.adapters.note_write',\n"
        "    'memlab.adapters.index_update',\n"
        "    'memlab.orchestrator',\n"
        "):\n"
        "    importlib.import_module(name)\n"
        "forbidden_impls = (\n"
        "    'memlab.adapters.host.host_facade',\n"
        "    'memlab.adapters.transcript.transcript_tool',\n"
        "    'memlab.adapters.transcript.mock',\n"
        "    'memlab.adapters.state_update.state_update_tool',\n"
        "    'memlab.adapters.state_update.mock',\n"
        "    'memlab.adapters.note_write.note_write_tool',\n"
        "    'memlab.adapters.note_write.mock',\n"
        "    'memlab.adapters.index_update.index_update_tool',\n"
        "    'memlab.adapters.index_update.mock',\n"
        ")\n"
        "leaked_impl = [m for m in forbidden_impls if m in sys.modules]\n"
        "assert not leaked_impl, f'adapter implementations leaked: {leaked_impl}'\n"
        "leaked = [m for m in sys.modules if m == 'anthropic' or m.startswith('anthropic.')]\n"
        "assert not leaked, f'anthropic leaked: {leaked}'\n"
    )
    proc = subprocess.run(
        [sys.executable, "-c", probe_code],
        capture_output=True,
        text=True,
        check=False,
    )
    assert proc.returncode == 0, f"Adapter/orchestrator isolation failed:\n{proc.stderr}"
