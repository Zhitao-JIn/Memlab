"""prompts 模块自有具名错误定义。"""

from __future__ import annotations

from memlab.errors import MemlabError


class PromptNotFoundError(MemlabError):
    """请求的 Prompt 模板未注册或模板文件缺失时抛出的错误。"""

    def __init__(self, name: str) -> None:
        """初始化模板未找到错误。

        参数:
            name: 未命中的 Prompt 模板名称。
        """
        assert isinstance(name, str) and name.strip(), "name must be a non-empty string"
        super().__init__(f"Prompt template not found: '{name}'", code="PROMPT_NOT_FOUND")
        self.name = name


class PromptRenderError(MemlabError):
    """Prompt 注册表损坏、模板渲染缺少变量或读取失败时抛出的错误。"""

    def __init__(self, name: str, detail: str) -> None:
        """初始化模板渲染失败错误。

        参数:
            name: 渲染或加载失败的模板/注册表名称。
            detail: 具体失败说明。
        """
        assert isinstance(name, str) and name.strip(), "name must be a non-empty string"
        assert isinstance(detail, str) and detail.strip(), "detail must be a non-empty string"
        super().__init__(f"Failed to render prompt '{name}': {detail}", code="PROMPT_RENDER_ERROR")
        self.name = name
