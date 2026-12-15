"""python -m memlab.prompt_manager 命令行校验入口。"""

from __future__ import annotations

import logging

from memlab.prompt_manager.errors import PromptRegistryError
from memlab.prompt_manager.registry import verify_prompt_registry

logger = logging.getLogger(__name__)


def main() -> int:
    """运行提示词登记校验；缺失或非法登记返回 1，匹配或指纹变化返回 0。"""
    if not logging.getLogger().handlers:
        logging.basicConfig(level=logging.INFO, format="%(message)s")

    try:
        items = verify_prompt_registry()
    except PromptRegistryError as exc:
        logger.error("prompt_registry_error reason=%s", exc)
        return 1

    for item in items:
        if item.status == "matched":
            logger.info(
                "prompt_registry_ok name=%s owner=%s version=%s sha256=%s",
                item.name,
                item.owner,
                item.version,
                item.actual_sha256,
            )
        elif item.status == "external_unverified":
            logger.info(
                "prompt_registry_external name=%s owner=%s version=%s external_id=%s "
                "reference_sha256=%s status=external_unverified",
                item.name,
                item.owner,
                item.version,
                item.external_id,
                item.expected_sha256,
            )
        else:
            logger.warning(
                "prompt_registry_changed name=%s owner=%s version=%s expected=%s actual=%s",
                item.name,
                item.owner,
                item.version,
                item.expected_sha256,
                item.actual_sha256,
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
