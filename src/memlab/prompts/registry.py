"""prompts 显式管理中心：基于 registry.json 的模板注册表与纯函数渲染器。"""

from __future__ import annotations

from importlib import resources

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from memlab.prompts.errors import PromptNotFoundError, PromptRenderError

_REGISTRY_FILENAME = "registry.json"


class PromptTemplateMeta(BaseModel):
    """单份 Prompt 模板的注册元信息。

    字段:
        name: 逻辑模板名（如 write / retrieve）。
        version: 语义化模板版本号。
        filename: templates 目录下的模板文件名。
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    filename: str = Field(min_length=1)


class PromptRegistryFile(BaseModel):
    """templates/registry.json 的强类型校验模型。"""

    model_config = ConfigDict(frozen=True)

    prompts: tuple[PromptTemplateMeta, ...] = ()


class RenderedPrompt(BaseModel):
    """渲染完成后的 Prompt 产物（携带版本以便落账溯源）。

    字段:
        name: 模板名称。
        version: 模板版本号。
        text: 注入变量后的最终 Prompt 文本。
    """

    model_config = ConfigDict(frozen=True)

    name: str = Field(min_length=1)
    version: str = Field(min_length=1)
    text: str = Field(min_length=1)


def load_prompt_registry() -> dict[str, PromptTemplateMeta]:
    """从包内 templates/registry.json 只读加载并校验 Prompt 注册表。

    承诺: 返回以模板名为键的映射，保证无重名条目。
    失败: 注册表缺失、I/O 失败、JSON 结构非法或存在重名条目时抛出 PromptRenderError。
    """
    # step 1: 读取包内只读 registry.json
    registry_file = resources.files("memlab.prompts.templates").joinpath(_REGISTRY_FILENAME)
    try:
        raw_json = registry_file.read_text(encoding="utf-8")
    except OSError as exc:
        raise PromptRenderError(_REGISTRY_FILENAME, str(exc)) from exc
    # step 2: Pydantic 强类型校验
    try:
        parsed = PromptRegistryFile.model_validate_json(raw_json)
    except ValidationError as exc:
        raise PromptRenderError(_REGISTRY_FILENAME, str(exc)) from exc
    # step 3: 组装字典并拒绝重复模板名
    registry: dict[str, PromptTemplateMeta] = {}
    for meta in parsed.prompts:
        if meta.name in registry:
            raise PromptRenderError(_REGISTRY_FILENAME, f"duplicate prompt name: '{meta.name}'")
        registry[meta.name] = meta
    return registry


def get_prompt_meta(name: str) -> PromptTemplateMeta:
    """按模板名查询已注册的 Prompt 元信息。

    承诺: 返回对应的 PromptTemplateMeta。
    失败: 模板名未注册时抛出 PromptNotFoundError；注册表损坏抛出 PromptRenderError。
    前置: name 为非空字符串。
    """
    assert isinstance(name, str) and name.strip(), "name must be a non-empty string"
    meta = load_prompt_registry().get(name)
    if meta is None:
        raise PromptNotFoundError(name)
    return meta


def _load_template_text(meta: PromptTemplateMeta) -> str:
    """从包内 templates 目录只读加载模板原文。"""
    # step 1: 定位包内只读模板文件
    template_file = resources.files("memlab.prompts.templates").joinpath(meta.filename)
    # step 2: 读取 UTF-8 原文并转换预期内 I/O 异常
    try:
        return template_file.read_text(encoding="utf-8")
    except FileNotFoundError as exc:
        raise PromptNotFoundError(meta.name) from exc
    except OSError as exc:
        raise PromptRenderError(meta.name, str(exc)) from exc


def _render_template(name: str, variables: dict[str, str | int]) -> RenderedPrompt:
    """读取并渲染指定名称的 Prompt 模板。"""
    # step 1: 查询注册元信息并加载原文
    meta = get_prompt_meta(name)
    raw = _load_template_text(meta)
    # step 2: 变量注入并检查输出非空
    try:
        rendered = raw.format(**variables).strip()
    except KeyError as exc:
        raise PromptRenderError(name, f"missing template variable: {exc}") from exc
    assert rendered, "rendered prompt must not be empty"
    return RenderedPrompt(name=meta.name, version=meta.version, text=rendered)


def render_write_prompt(
    *,
    notes_dir: str = "/memories/notes",
    wiki_dir: str = "/memories/wiki",
    index_path: str = "/memories/index.md",
    max_index_lines: int = 200,
) -> RenderedPrompt:
    """渲染写入整理 Prompt（规则与目录约定，不含业务素材）。

    承诺: 返回携带版本号的 RenderedPrompt。
    失败: 模板缺失或读取失败时抛出 PromptNotFoundError / PromptRenderError。
    前置: 路径参数均非空，max_index_lines > 0。
    """
    assert isinstance(notes_dir, str) and notes_dir.strip(), "notes_dir must be non-empty"
    assert isinstance(wiki_dir, str) and wiki_dir.strip(), "wiki_dir must be non-empty"
    assert isinstance(index_path, str) and index_path.strip(), "index_path must be non-empty"
    assert max_index_lines > 0, "max_index_lines must be positive"
    return _render_template(
        "write",
        {
            "notes_dir": notes_dir,
            "wiki_dir": wiki_dir,
            "index_path": index_path,
            "max_index_lines": max_index_lines,
        },
    )


def render_retrieve_prompt(
    *,
    index_path: str = "/memories/index.md",
    notes_dir: str = "/memories/notes",
    wiki_dir: str = "/memories/wiki",
) -> RenderedPrompt:
    """渲染只读检索 Prompt（规则与目录约定，不含任务素材）。

    承诺: 返回携带版本号的 RenderedPrompt。
    失败: 模板缺失或读取失败时抛出 PromptNotFoundError / PromptRenderError。
    前置: 路径参数均非空。
    """
    assert isinstance(index_path, str) and index_path.strip(), "index_path must be non-empty"
    assert isinstance(notes_dir, str) and notes_dir.strip(), "notes_dir must be non-empty"
    assert isinstance(wiki_dir, str) and wiki_dir.strip(), "wiki_dir must be non-empty"
    return _render_template(
        "retrieve",
        {
            "index_path": index_path,
            "notes_dir": notes_dir,
            "wiki_dir": wiki_dir,
        },
    )
