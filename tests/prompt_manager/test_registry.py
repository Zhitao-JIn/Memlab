"""prompt_manager 离线登记校验测试（本地模板匹配/变更、外部提示词参考指纹、非法登记）。"""

from __future__ import annotations

import hashlib
import json
import logging
from pathlib import Path

import pytest

from memlab.prompt_manager import PromptRegistryError, verify_prompt_registry
from memlab.prompt_manager.__main__ import main

REPO_ROOT = Path(__file__).resolve().parents[2]


def _extract_server_memory_prompt_bytes() -> bytes:
    """从 docs/引用/memory-tool.md Prompting guidance 首个代码块提取参考提示词字节。"""
    doc_path = REPO_ROOT / "docs" / "引用" / "memory-tool.md"
    text = doc_path.read_text(encoding="utf-8-sig").replace("\r\n", "\n")
    marker = "## Prompting guidance"
    idx = text.index(marker)
    fence_start = text.index("```\n", idx) + len("```\n")
    fence_end = text.index("\n```", fence_start)
    body = text[fence_start:fence_end].rstrip("\n") + "\n"
    assert body.startswith("IMPORTANT: ALWAYS VIEW")
    return body.encode("utf-8")


def test_verify_prompt_registry_matches_repo_config(caplog: pytest.LogCaptureFixture) -> None:
    """验证仓库内 prompts.yaml 四条登记与本地模板及外部参考快照完全一致。"""
    items = verify_prompt_registry()
    by_name = {item.name: item for item in items}
    assert set(by_name) == {
        "anthropic_memory_20250818_system_prompt",
        "update_index",
        "update_state",
        "write_note",
    }

    expected_versions = {
        "update_state": "1.1.0",
        "write_note": "1.0.0",
        "update_index": "1.0.0",
    }
    for name, version in expected_versions.items():
        item = by_name[name]
        assert item.kind == "local"
        assert item.owner == "orchestrator"
        assert item.version == version
        assert item.actual_sha256 == item.expected_sha256
        assert item.status == "matched"

    ext = by_name["anthropic_memory_20250818_system_prompt"]
    assert ext.kind == "external"
    assert ext.owner == "anthropic"
    assert ext.version == "1.0.0"
    assert ext.external_id == "anthropic:memory_20250818:server-system-prompt"
    assert ext.path is None
    assert ext.actual_sha256 is None
    assert ext.status == "external_unverified"
    expected_ext_hash = hashlib.sha256(_extract_server_memory_prompt_bytes()).hexdigest()
    assert ext.expected_sha256 == expected_ext_hash

    with caplog.at_level(logging.INFO, logger="memlab.prompt_manager"):
        assert main() == 0
    joined = "\n".join(rec.getMessage() for rec in caplog.records)
    assert "external_unverified" in joined
    assert ext.expected_sha256 in joined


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
                        "kind": "local",
                        "path": "src/memlab/orchestrator/prompts/update_state.txt",
                        "version": "1.1.0",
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

    bad_external_registry = tmp_path / "bad_external.yaml"
    bad_external_registry.write_text(
        json.dumps(
            {
                "prompts": {
                    "ext": {
                        "owner": "anthropic",
                        "kind": "external",
                        "version": "1.0.0",
                        "sha256": "0" * 64,
                    }
                }
            }
        ),
        encoding="utf-8",
    )
    with pytest.raises(PromptRegistryError):
        verify_prompt_registry(registry_path=bad_external_registry, repo_root=tmp_path)
