"""可观测性 JSONL 账本写入实现（进程内串行追加，写失败只告警不中断业务）。"""

from __future__ import annotations

import logging
import threading
from pathlib import Path

from memlab.orchestrator.observability.schemas import ObservationRecord

logger = logging.getLogger(__name__)


class ObservationLedger:
    """将脱敏后的 ObservationRecord 以 UTF-8 JSONL 串行追加到 observability.jsonl。"""

    def __init__(self, path: Path) -> None:
        """初始化可观测性账本。

        承诺:
            持有目标账本路径与进程内互斥锁，按行追加并刷新观测记录。
        失败:
            path 非 Path 时触发 AssertionError；写入失败不抛出异常。
        前置:
            path 为目标 observability.jsonl 文件的 Path。
        """
        assert isinstance(path, Path), "path must be a Path"
        self._path = path
        self._lock = threading.Lock()

    @property
    def path(self) -> Path:
        """返回账本文件路径（只读）。"""
        return self._path

    def record(self, item: ObservationRecord) -> None:
        """将单条观测记录追加并刷新到磁盘；I/O 失败仅记录脱敏 warning。"""
        assert isinstance(item, ObservationRecord), "item must be an ObservationRecord"
        line = item.model_dump_json() + "\n"
        try:
            with self._lock:
                self._path.parent.mkdir(parents=True, exist_ok=True)
                with self._path.open("a", encoding="utf-8", newline="\n") as fh:
                    fh.write(line)
                    fh.flush()
        except OSError as exc:
            logger.warning(
                "observability_ledger_write_failed error_type=%s",
                type(exc).__name__,
            )
