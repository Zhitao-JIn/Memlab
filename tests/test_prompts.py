"""memlab.prompts 公开出口的注册表、模板渲染、边界与条件覆盖回归测试。"""

from __future__ import annotations

import importlib.resources as importlib_resources
from pathlib import Path
from typing import Any, cast

import pytest
from pydantic import BaseModel, ValidationError

from memlab.errors import MemlabError
from memlab.prompts import (
    PromptNotFoundError,
    PromptRegistryFile,
    PromptRenderError,
    PromptTemplateMeta,
    RenderedPrompt,
    get_prompt_meta,
    load_prompt_registry,
    render_retrieve_prompt,
    render_write_prompt,
)


def _assert_frozen(model: BaseModel, field_name: str, new_value: object) -> None:
    """验证 frozen=True 禁止运行期修改字段。"""
    with pytest.raises(ValidationError):
        setattr(cast(Any, model), field_name, new_value)


def _assert_json_roundtrip(model: BaseModel) -> None:
    """验证模型经 JSON 序列化再反序列化后与原对象完全相等。"""
    assert type(model).model_validate_json(model.model_dump_json()) == model


class _FailingResourceFile:
    """模拟包内只读文件读取抛出指定异常的测试替身。"""

    def __init__(self, exc: Exception) -> None:
        self._exc = exc

    def read_text(self, encoding: str = "utf-8") -> str:
        raise self._exc


class _FakeTemplatesRoot:
    """将包内模板目录重定向到临时目录或故障文件替身。"""

    def __init__(
        self,
        base_dir: Path,
        overrides: dict[str, _FailingResourceFile] | None = None,
    ) -> None:
        self._base_dir = base_dir
        self._overrides = overrides or {}

    def joinpath(self, name: str) -> Path | _FailingResourceFile:
        if name in self._overrides:
            return self._overrides[name]
        return self._base_dir / name


def test_prompt_models_contracts() -> None:
    """验证 PromptTemplateMeta、PromptRegistryFile、RenderedPrompt 的边界、不可变与往返。"""
    meta = PromptTemplateMeta(name="w", version="1", filename="f")
    _assert_frozen(meta, "version", "2")
    _assert_json_roundtrip(meta)

    for bad_meta in ({"name": ""}, {"version": ""}, {"filename": ""}):
        kwargs: dict[str, Any] = {
            "name": "write",
            "version": "1.0.0",
            "filename": "write.md",
            **bad_meta,
        }
        with pytest.raises(ValidationError):
            PromptTemplateMeta(**kwargs)

    empty_reg = PromptRegistryFile()
    assert empty_reg.prompts == ()
    _assert_frozen(empty_reg, "prompts", ())
    _assert_json_roundtrip(empty_reg)

    full_reg = PromptRegistryFile(prompts=(meta,))
    _assert_json_roundtrip(full_reg)

    rendered = RenderedPrompt(name="w", version="1", text="t")
    _assert_frozen(rendered, "text", "other")
    _assert_json_roundtrip(rendered)

    for bad_rendered in ({"name": ""}, {"version": ""}, {"text": ""}):
        kwargs = {"name": "write", "version": "1.0.0", "text": "hello", **bad_rendered}
        with pytest.raises(ValidationError):
            RenderedPrompt(**kwargs)


def test_prompt_errors_attributes_and_mcdc_asserts() -> None:
    """验证 PromptNotFoundError / PromptRenderError 属性及复合 assert 条件（MC/DC）。"""
    not_found = PromptNotFoundError("unknown")
    assert isinstance(not_found, MemlabError)
    assert not_found.code == "PROMPT_NOT_FOUND"
    assert not_found.name == "unknown"
    assert "unknown" in not_found.message

    for bad in ("", "   ", 123, b"bytes"):
        with pytest.raises(AssertionError, match="name must be a non-empty string"):
            PromptNotFoundError(cast(Any, bad))

    render_err = PromptRenderError("write", "missing key")
    assert isinstance(render_err, MemlabError)
    assert render_err.code == "PROMPT_RENDER_ERROR"
    assert render_err.name == "write"
    assert "write" in render_err.message
    assert "missing key" in render_err.message

    for bad in ("", "   ", 123, b"bytes"):
        with pytest.raises(AssertionError, match="name must be a non-empty string"):
            PromptRenderError(cast(Any, bad), "detail")
        with pytest.raises(AssertionError, match="detail must be a non-empty string"):
            PromptRenderError("write", cast(Any, bad))


def test_load_registry_and_get_prompt_meta_normal_and_missing() -> None:
    """演示 load_prompt_registry 与 get_prompt_meta 的正常路径及未注册报错。"""
    registry = load_prompt_registry()
    assert set(registry.keys()) == {"write", "retrieve"}
    assert registry["write"].version == "1.0.0"
    assert registry["retrieve"].version == "1.0.0"

    write_meta = get_prompt_meta("write")
    assert write_meta == registry["write"]
    retrieve_meta = get_prompt_meta("retrieve")
    assert retrieve_meta == registry["retrieve"]

    with pytest.raises(PromptNotFoundError) as exc_info:
        get_prompt_meta("nonexistent")
    assert exc_info.value.code == "PROMPT_NOT_FOUND"
    assert exc_info.value.name == "nonexistent"

    for bad in ("", "   ", 99, b"write"):
        with pytest.raises(AssertionError, match="name must be a non-empty string"):
            get_prompt_meta(cast(Any, bad))


def test_render_write_and_retrieve_prompts_defaults_and_custom() -> None:
    """演示 render_write_prompt 与 render_retrieve_prompt 的默认与自定义变量注入。"""
    default_write = render_write_prompt()
    assert default_write.name == "write"
    assert default_write.version == "1.0.0"
    assert "/memories/notes" in default_write.text
    assert "/memories/wiki" in default_write.text
    assert "/memories/index.md" in default_write.text
    assert "200" in default_write.text

    custom_write = render_write_prompt(
        notes_dir="/custom/notes",
        wiki_dir="/custom/wiki",
        index_path="/custom/index.md",
        max_index_lines=1,
    )
    assert "/custom/notes" in custom_write.text
    assert "/custom/wiki" in custom_write.text
    assert "/custom/index.md" in custom_write.text
    assert "1" in custom_write.text

    default_retrieve = render_retrieve_prompt()
    assert default_retrieve.name == "retrieve"
    assert default_retrieve.version == "1.0.0"
    assert "/memories/index.md" in default_retrieve.text
    assert "/memories/notes" in default_retrieve.text
    assert "/memories/wiki" in default_retrieve.text

    custom_retrieve = render_retrieve_prompt(
        index_path="/r/index.md",
        notes_dir="/r/notes",
        wiki_dir="/r/wiki",
    )
    assert "/r/index.md" in custom_retrieve.text
    assert "/r/notes" in custom_retrieve.text
    assert "/r/wiki" in custom_retrieve.text


def test_render_prompt_precondition_asserts_mcdc() -> None:
    """验证 render_write_prompt 与 render_retrieve_prompt 全部前置 assert 原子条件。"""
    for bad_str in ("", "   ", 123, b"/memories/x"):
        with pytest.raises(AssertionError, match="notes_dir must be non-empty"):
            render_write_prompt(notes_dir=cast(Any, bad_str))
        with pytest.raises(AssertionError, match="wiki_dir must be non-empty"):
            render_write_prompt(wiki_dir=cast(Any, bad_str))
        with pytest.raises(AssertionError, match="index_path must be non-empty"):
            render_write_prompt(index_path=cast(Any, bad_str))
        with pytest.raises(AssertionError, match="index_path must be non-empty"):
            render_retrieve_prompt(index_path=cast(Any, bad_str))
        with pytest.raises(AssertionError, match="notes_dir must be non-empty"):
            render_retrieve_prompt(notes_dir=cast(Any, bad_str))
        with pytest.raises(AssertionError, match="wiki_dir must be non-empty"):
            render_retrieve_prompt(wiki_dir=cast(Any, bad_str))

    for bad_lines in (0, -1, -50):
        with pytest.raises(AssertionError, match="max_index_lines must be positive"):
            render_write_prompt(max_index_lines=bad_lines)


def test_registry_failure_paths(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    """验证注册表 OSError、损坏 JSON、空列表与重复模板名的显式错误翻译。"""
    # step 1: 注册表读取 OSError -> PromptRenderError（前置 assert 先于 I/O 触发）
    monkeypatch.setattr(
        importlib_resources,
        "files",
        lambda _pkg: _FakeTemplatesRoot(
            tmp_path,
            {"registry.json": _FailingResourceFile(OSError("disk error"))},
        ),
    )
    with pytest.raises(AssertionError, match="name must be a non-empty string"):
        get_prompt_meta("   ")
    with pytest.raises(PromptRenderError) as exc_io:
        load_prompt_registry()
    assert exc_io.value.code == "PROMPT_RENDER_ERROR"
    assert "disk error" in exc_io.value.message

    # step 2: 注册表 JSON 损坏 -> PromptRenderError
    (tmp_path / "registry.json").write_text("{broken json", encoding="utf-8")
    monkeypatch.setattr(
        importlib_resources,
        "files",
        lambda _pkg: _FakeTemplatesRoot(tmp_path),
    )
    with pytest.raises(PromptRenderError) as exc_json:
        load_prompt_registry()
    assert exc_json.value.code == "PROMPT_RENDER_ERROR"

    # step 3: 空注册表合法并返回空字典
    (tmp_path / "registry.json").write_text('{"prompts": []}', encoding="utf-8")
    assert load_prompt_registry() == {}

    # step 4: 重复模板名 -> PromptRenderError
    dup_json = (
        '{"prompts": ['
        '{"name": "write", "version": "1.0.0", "filename": "a.md"},'
        '{"name": "write", "version": "2.0.0", "filename": "b.md"}'
        "]}"
    )
    (tmp_path / "registry.json").write_text(dup_json, encoding="utf-8")
    with pytest.raises(PromptRenderError, match="duplicate prompt name"):
        load_prompt_registry()


def test_template_loading_and_rendering_failure_paths(
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    """验证模板文件缺失、OSError、缺变量 KeyError 与渲染结果为空的错误路径。"""
    valid_reg = '{"prompts": [{"name": "write", "version": "1.0.0", "filename": "write.md"}]}'
    (tmp_path / "registry.json").write_text(valid_reg, encoding="utf-8")

    # step 1: 模板文件不存在 -> FileNotFoundError 转为 PromptNotFoundError
    monkeypatch.setattr(
        importlib_resources,
        "files",
        lambda _pkg: _FakeTemplatesRoot(tmp_path),
    )
    with pytest.raises(PromptNotFoundError) as exc_missing:
        render_write_prompt()
    assert exc_missing.value.name == "write"

    # step 2: 模板文件读取 OSError -> PromptRenderError
    monkeypatch.setattr(
        importlib_resources,
        "files",
        lambda _pkg: _FakeTemplatesRoot(
            tmp_path,
            {"write.md": _FailingResourceFile(PermissionError("denied"))},
        ),
    )
    with pytest.raises(PromptRenderError) as exc_perm:
        render_write_prompt()
    assert "denied" in exc_perm.value.message

    # step 3: 模板包含未知占位符 -> KeyError 转为 PromptRenderError
    (tmp_path / "write.md").write_text("Needs {unknown_var}", encoding="utf-8")
    monkeypatch.setattr(
        importlib_resources,
        "files",
        lambda _pkg: _FakeTemplatesRoot(tmp_path),
    )
    with pytest.raises(PromptRenderError, match="missing template variable"):
        render_write_prompt()

    # step 4: 模板渲染结果全空白 -> 触发出口 assert
    (tmp_path / "write.md").write_text("   \n\t  ", encoding="utf-8")
    with pytest.raises(AssertionError, match="rendered prompt must not be empty"):
        render_write_prompt()
