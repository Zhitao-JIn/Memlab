"""index_update 适配层的索引格式解析、预检与输出校验辅助。"""

from __future__ import annotations

import re
from dataclasses import dataclass
from uuid import UUID

from memlab.memory_tool import MAX_VIEW_LINES

INDEX_VIRTUAL_PATH = "/memories/index.md"
INDEX_HEADER = "# 记忆索引"
_ENTRY_PATTERN = re.compile(
    r"^- \[([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\]"
    r"\(/memories/notes/([0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12})\.md\) "
    r"\| (0|[1-9][0-9]*) \| (.+)$"
)


@dataclass(frozen=True)
class IndexEntry:
    """单条已解析的记忆索引条目。"""

    task_id: UUID
    seq: int
    summary: str
    raw_line: str


def split_index_content_lines(text: str) -> list[str]:
    """将索引文件全文按换行拆分并与视图行格式对齐（保留末尾空行供统一校验）。"""
    return [line.rstrip("\r") for line in text.split("\n")]


def parse_index_lines(lines: list[str]) -> tuple[IndexEntry, ...]:
    """解析并校验记忆索引全文行列表；超出行数上限、格式非法或存在重复 UUID 时抛出 ValueError。"""
    if len(lines) > MAX_VIEW_LINES:
        raise ValueError(f"Index file exceeds maximum line limit of {MAX_VIEW_LINES} lines")
    normalized = list(lines)
    if len(normalized) > 1 and normalized[-1] == "":
        normalized.pop()

    if not normalized or normalized[0] != INDEX_HEADER:
        raise ValueError(f"Index file first line must be '{INDEX_HEADER}'")

    entries: list[IndexEntry] = []
    seen_ids: set[UUID] = set()
    for idx, raw_line in enumerate(normalized[1:], start=2):
        if not raw_line:
            raise ValueError(f"Index file must not contain blank lines (line {idx})")
        match = _ENTRY_PATTERN.fullmatch(raw_line)
        if match is None:
            raise ValueError(f"Invalid index entry format at line {idx}")
        label_id_str, path_id_str, seq_str, summary_raw = match.groups()
        if label_id_str != path_id_str:
            raise ValueError(f"Index entry task_id mismatch between label and path at line {idx}")
        try:
            task_uuid = UUID(label_id_str)
        except ValueError as exc:
            raise ValueError(f"Invalid UUID in index entry at line {idx}") from exc
        if str(task_uuid) != label_id_str:
            raise ValueError(f"Index entry UUID must be canonical lowercase at line {idx}")
        if task_uuid in seen_ids:
            raise ValueError(f"Duplicate task_id '{task_uuid}' in index file")
        seen_ids.add(task_uuid)

        summary = summary_raw.strip()
        if not summary or "|" in summary or "\n" in summary or "\r" in summary:
            raise ValueError(f"Invalid index summary at line {idx}")
        if summary != summary_raw:
            raise ValueError(f"Index summary must not have leading/trailing spaces at line {idx}")

        entries.append(
            IndexEntry(
                task_id=task_uuid,
                seq=int(seq_str),
                summary=summary,
                raw_line=raw_line,
            )
        )
    return tuple(entries)


def validate_index_transition(
    *,
    before_entries: tuple[IndexEntry, ...] | None,
    after_entries: tuple[IndexEntry, ...],
    target_task_id: UUID,
    target_seq: int,
) -> str | None:
    """校验索引更新前后仅新增或原位替换目标任务条目，其余条目与顺序保持不变。"""
    matching = [entry for entry in after_entries if entry.task_id == target_task_id]
    if len(matching) != 1:
        return f"Index must contain exactly one entry for task {target_task_id}"
    if matching[0].seq != target_seq:
        return (
            f"Index entry seq for task {target_task_id} must be {target_seq}, "
            f"got {matching[0].seq}"
        )

    if before_entries is None:
        if len(after_entries) != 1:
            return "Newly created index must contain only the current task entry"
        return None

    before_has_target = any(entry.task_id == target_task_id for entry in before_entries)
    if not before_has_target:
        if len(after_entries) != len(before_entries) + 1:
            return "Index update must append exactly one entry for the new task"
        if after_entries[:-1] != before_entries:
            return "Index update must preserve existing entries and append new task at the end"
        return None

    if len(after_entries) != len(before_entries):
        return (
            "Index update must replace existing task entry in place without adding/removing lines"
        )
    for prev, curr in zip(before_entries, after_entries, strict=True):
        if prev.task_id == target_task_id:
            if curr.task_id != target_task_id:
                return "Index update must replace current task entry in place"
        elif curr.raw_line != prev.raw_line:
            return "Index update must not modify other task entries"
    return None
