"""prompts 模块自有具名错误定义。"""

from __future__ import annotations


class PromptError(Exception):
    """prompts 模块失败的可捕获基类。"""

    def __init__(self, message: str, *, code: str = "PROMPT_ERROR") -> None:
        """初始化 prompts 错误。

        承诺:
            构造携带非空错误说明与稳定错误码的模板异常实例。
        失败:
            message 或 code 为空或非字符串时触发 AssertionError。
        前置:
            message 与 code 均为非空白字符串。

        参数:
            message: 面向调用方的可读错误说明。
            code: 机器可归类统计的稳定错误码。
        """
        assert isinstance(message, str) and message.strip(), "message must be a non-empty string"
        assert isinstance(code, str) and code.strip(), "code must be a non-empty string"
        super().__init__(message)
        self.message = message
        self.code = code


class PromptNotFoundError(PromptError):
    """请求的 Prompt 模板未注册或模板文件缺失时抛出的错误。"""

    def __init__(self, name: str) -> None:
        """初始化模板未找到错误。

        参数:
            name: 未命中的 Prompt 模板名称。
        """
        assert isinstance(name, str) and name.strip(), "name must be a non-empty string"
        super().__init__(f"Prompt template not found: '{name}'", code="PROMPT_NOT_FOUND")
        self.name = name


class PromptRenderError(PromptError):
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
