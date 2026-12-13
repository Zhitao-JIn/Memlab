"""架构与模块隔离回归测试：SDK 零重导入、业务模块零横向依赖、统一出口约束。"""

from __future__ import annotations

import ast
import importlib
import subprocess
import sys
from pathlib import Path

BUSINESS_MODULES: tuple[str, ...] = (
    "transcript",
    "notes",
    "representation",
    "injection",
    "relation",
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
    """验证导入全部 7 个 interface/schema 与 facade.schemas 后 anthropic 不进入 sys.modules。"""
    # step 1: 在干净子进程中导入全部公开契约出口，避免同进程其他用例干扰
    modules_to_import = [
        "memlab.prompts",
        "memlab.facade.schemas",
        *(f"memlab.{mod}.interface" for mod in BUSINESS_MODULES),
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
    """AST 扫描确认 7 个业务模块之间零横向 import。"""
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


def test_facade_schemas_has_no_direct_business_module_or_sdk_imports() -> None:
    """AST 扫描确认 facade/schemas 不直接 import 任何业务模块或 anthropic SDK。"""
    facade_schemas_dir = SRC_MEMLAB_DIR / "facade" / "schemas"
    forbidden_roots = {f"memlab.{mod}" for mod in BUSINESS_MODULES}
    violations: list[str] = []
    for py_file in sorted(facade_schemas_dir.rglob("*.py")):
        for mod_path in _collect_imported_modules(py_file):
            if mod_path == "anthropic" or mod_path.startswith("anthropic."):
                violations.append(f"{py_file.name} imports {mod_path}")
            if any(mod_path == root or mod_path.startswith(f"{root}.") for root in forbidden_roots):
                violations.append(f"{py_file.name} imports {mod_path}")
    assert not violations, "Forbidden imports in facade/schemas:\n" + "\n".join(violations)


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


def test_public_export_files_only_reexport_and_define_all() -> None:
    """确认所有 schema/interface/prompts 出口文件声明 __all__ 且不直接定义类或函数。"""
    export_modules = [
        "memlab.prompts",
        "memlab.facade.schemas",
        *(f"memlab.{mod}.interface" for mod in BUSINESS_MODULES),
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
