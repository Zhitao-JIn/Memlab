"""prompt_manager 模块具名错误定义。"""

from __future__ import annotations


class PromptRegistryError(Exception):
    """提示词登记文件非法或模板文件缺失时抛出的具名错误。"""
