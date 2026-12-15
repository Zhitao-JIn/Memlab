"""prompt_manager 离线登记校验测试（正常匹配、指纹变化、文件缺失/非法登记）。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from memlab.prompt_manager import PromptRegistryError, verify_prompt_registry
from memlab.prompt_manager.__main__ import main


def test_verify_prompt_registry_matches_repo_config() -> None:
    """验证仓库内 config/prompts/prompts.yaml 与 update_state.txt 指纹完全匹配。"""
    items = verify_prompt_registry()
    assert len(items) == 1
    item = items[0]
    assert item.name == "update_state"
    assert item.owner == "orchestrator"
    assert item.version == "1.0.0"
    assert item.actual_sha256 == item.expected_sha256
    assert item.status == "matched"
    assert main() == 0


def test_verify_prompt_registry_reports_changed_fingerprint(tmp_path: Path) -> None:
    """验证模板内容变化时标记 status='changed' 且不抛出异常。"""
    template = tmp_path / "src" / "memlab" / "orchestrator" / "prompts" / "update_state.txt"
    template.parent.mkdir(parents=True, exist_ok=True)
    template.write_bytes(b"changed prompt content\n")

    registry = tmp_path / "prompts.yaml"
    registry.write_text(
        json.dumps(
            {
                "prompts": {
                    "update_state": {
                        "owner": "orchestrator",
                        "path": "src/memlab/orchestrator/prompts/update_state.txt",
                        "version": "1.0.0",
                        "sha256": "0" * 64,
                    }
                }
            }
        ),
        encoding="utf-8",
    )

    items = verify_prompt_registry(registry_path=registry, repo_root=tmp_path)
    assert len(items) == 1
    assert items[0].status == "changed"
    assert items[0].actual_sha256 == hashlib.sha256(b"changed prompt content\n").hexdigest()


def test_verify_prompt_registry_raises_on_missing_file_or_invalid_schema(tmp_path: Path) -> None:
    """验证模板文件缺失或登记文件格式非法时抛出 PromptRegistryError。"""
    missing_registry = tmp_path / "missing.yaml"
    with pytest.raises(PromptRegistryError):
        verify_prompt_registry(registry_path=missing_registry, repo_root=tmp_path)

    bad_registry = tmp_path / "bad.yaml"
    bad_registry.write_text("{not valid json", encoding="utf-8")
    with pytest.raises(PromptRegistryError):
        verify_prompt_registry(registry_path=bad_registry, repo_root=tmp_path)

    missing_template_registry = tmp_path / "missing_tpl.yaml"
    missing_template_registry.write_text(
        json.dumps(
            {
                "prompts": {
                    "update_state": {
                        "owner": "orchestrator",
                        "path": "src/memlab/orchestrator/prompts/nonexistent.txt",
                        "version": "1.0.0",
                        "sha256": "0" * 64,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PromptRegistryError):
        verify_prompt_registry(registry_path=missing_template_registry, repo_root=tmp_path)
