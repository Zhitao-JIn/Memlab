"""加载编排层内置提示词模板的薄装配辅助。"""

from __future__ import annotations

from importlib.resources import files


def _load_prompt_resource(filename: str) -> str:
    """从 memlab.orchestrator.prompts 包资源读取指定 UTF-8 提示词模板。"""
    text = (
        files("memlab.orchestrator.prompts")
        .joinpath(filename)
        .read_text(encoding="utf-8")
        .strip()
    )
    if not text:
        raise ValueError(f"{filename} must not be empty")
    return text


def load_update_state_prompt() -> str:
    """从包内资源读取更新状态系统提示词全文。

    承诺:
        通过 importlib.resources 读取 UTF-8 编码的 update_state.txt 并返回非空文本。
    失败:
        模板资源缺失或内容为空时抛出 FileNotFoundError / OSError / ValueError。
    前置:
        memlab.orchestrator.prompts 包资源完整可用。
    """
    return _load_prompt_resource("update_state.txt")


def load_write_note_prompt() -> str:
    """从包内资源读取记笔记系统提示词全文。

    承诺:
        通过 importlib.resources 读取 UTF-8 编码的 write_note.txt 并返回非空文本。
    失败:
        模板资源缺失或内容为空时抛出 FileNotFoundError / OSError / ValueError。
    前置:
        memlab.orchestrator.prompts 包资源完整可用。
    """
    return _load_prompt_resource("write_note.txt")


def load_update_index_prompt() -> str:
    """从包内资源读取更新索引系统提示词全文。

    承诺:
        通过 importlib.resources 读取 UTF-8 编码的 update_index.txt 并返回非空文本。
    失败:
        模板资源缺失或内容为空时抛出 FileNotFoundError / OSError / ValueError。
    前置:
        memlab.orchestrator.prompts 包资源完整可用。
    """
    return _load_prompt_resource("update_index.txt")
