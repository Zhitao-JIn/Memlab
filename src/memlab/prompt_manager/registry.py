"""提示词登记校验工具（仅用于离线校验登记清单与模板字节指纹，不在运行时加载）。"""

from __future__ import annotations

import hashlib
import json
from dataclasses import dataclass
from importlib.resources import files
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from memlab.prompt_manager.errors import PromptRegistryError

PromptCheckStatus = Literal["matched", "changed"]


class PromptEntry(BaseModel):
    """单条提示词登记项。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    owner: str = Field(min_length=1)
    path: str = Field(min_length=1)
    version: str = Field(min_length=1)
    sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class PromptRegistryDocument(BaseModel):
    """提示词登记清单根文档。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    prompts: dict[str, PromptEntry] = Field(min_length=1)


@dataclass(frozen=True)
class PromptCheckItem:
    """单条提示词校验结果。"""

    name: str
    owner: str
    version: str
    path: str
    expected_sha256: str
    actual_sha256: str
    status: PromptCheckStatus


def detect_source_repo_root() -> Path | None:
    """若当前位于源码工作树则返回仓库根目录，否则返回 None。"""
    current = Path(__file__).resolve()
    if len(current.parents) < 4:
        return None
    src_dir = current.parents[2]
    repo_root = current.parents[3]
    if (
        src_dir.name == "src"
        and (repo_root / "pyproject.toml").is_file()
        and (repo_root / "config" / "prompts" / "prompts.yaml").is_file()
    ):
        return repo_root
    return None


def _read_registry_bytes(
    *,
    registry_path: Path | None = None,
    repo_root: Path | None = None,
) -> tuple[bytes, Path | None]:
    """按显式路径、源码树根或已安装包资源读取 prompts.yaml 字节。"""
    if registry_path is not None:
        try:
            return registry_path.read_bytes(), repo_root
        except OSError as exc:
            raise PromptRegistryError(f"Failed to read prompt registry: {registry_path}") from exc

    detected_root = repo_root if repo_root is not None else detect_source_repo_root()
    if detected_root is not None:
        candidate = detected_root / "config" / "prompts" / "prompts.yaml"
        try:
            return candidate.read_bytes(), detected_root
        except OSError as exc:
            raise PromptRegistryError(f"Failed to read prompt registry: {candidate}") from exc

    try:
        resource = files("memlab").joinpath("_config/prompts/prompts.yaml")
        return resource.read_bytes(), None
    except (OSError, FileNotFoundError, ModuleNotFoundError) as exc:
        raise PromptRegistryError("Failed to read packaged prompt registry resource") from exc


def _read_template_bytes(template_rel_path: str, repo_root: Path | None) -> bytes:
    """按源码仓库相对路径或已安装包资源读取模板文件字节。"""
    if repo_root is not None:
        target = (repo_root / template_rel_path).resolve()
        try:
            target.relative_to(repo_root.resolve())
        except ValueError as exc:
            raise PromptRegistryError(
                f"Prompt path escapes repository root: {template_rel_path}"
            ) from exc
        if not target.is_file():
            raise PromptRegistryError(f"Prompt template file not found: {template_rel_path}")
        try:
            return target.read_bytes()
        except OSError as exc:
            raise PromptRegistryError(
                f"Failed to read prompt template: {template_rel_path}"
            ) from exc

    pkg_prefix = "src/memlab/"
    if not template_rel_path.startswith(pkg_prefix):
        raise PromptRegistryError(
            f"Installed mode requires package-relative prompt path under {pkg_prefix}: "
            f"{template_rel_path}"
        )
    pkg_rel = template_rel_path[len(pkg_prefix) :]
    try:
        resource = files("memlab").joinpath(pkg_rel)
        if not resource.is_file():
            raise PromptRegistryError(f"Packaged prompt template not found: {pkg_rel}")
        return resource.read_bytes()
    except (OSError, FileNotFoundError, ModuleNotFoundError) as exc:
        raise PromptRegistryError(f"Failed to read packaged prompt template: {pkg_rel}") from exc


def verify_prompt_registry(
    *,
    registry_path: Path | None = None,
    repo_root: Path | None = None,
) -> tuple[PromptCheckItem, ...]:
    """校验提示词登记清单格式及所有已登记模板的 SHA-256 指纹。

    承诺:
        读取并解析登记文件，逐项读取模板字节并比对 SHA-256，返回不可变校验结果元组。
    失败:
        登记文件缺失/非合法 JSON 子集/字段校验失败，或模板文件缺失/不可读时抛出
        PromptRegistryError；指纹变化不抛错而标记 status='changed'。
    前置:
        registry_path 与 repo_root 为可选 Path 或 None。
    """
    raw_bytes, effective_root = _read_registry_bytes(
        registry_path=registry_path,
        repo_root=repo_root,
    )
    try:
        parsed = json.loads(raw_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError, ValueError) as exc:
        raise PromptRegistryError("Invalid prompt registry JSON/YAML subset") from exc

    try:
        doc = PromptRegistryDocument.model_validate(parsed)
    except ValidationError as exc:
        raise PromptRegistryError("Invalid prompt registry schema") from exc

    results: list[PromptCheckItem] = []
    for name, entry in sorted(doc.prompts.items()):
        template_bytes = _read_template_bytes(entry.path, effective_root)
        actual_sha256 = hashlib.sha256(template_bytes).hexdigest()
        status: PromptCheckStatus = "matched" if actual_sha256 == entry.sha256 else "changed"
        results.append(
            PromptCheckItem(
                name=name,
                owner=entry.owner,
                version=entry.version,
                path=entry.path,
                expected_sha256=entry.sha256,
                actual_sha256=actual_sha256,
                status=status,
            )
        )
    return tuple(results)
