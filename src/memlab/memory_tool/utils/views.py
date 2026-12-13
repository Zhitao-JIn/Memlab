"""只读内存视图（new-trace 与 transcript）的索引构建与按需目录/文件渲染工具。"""

from __future__ import annotations

from memlab.memory_tool.errors import MemoryCommandError, MemoryStorageError
from memlab.memory_tool.schemas import MemoryViewRecord

MAX_VIEW_LINES = 999_999
LINE_NUMBER_WIDTH = len(str(MAX_VIEW_LINES))


class VirtualViewIndex:
    """按任务 UUID 与非负序号索引只读内存视图记录。"""

    def __init__(self, records: tuple[MemoryViewRecord, ...]) -> None:
        """构建索引并校验同视图内 (task_id, seq) 唯一性。"""
        by_task: dict[str, dict[int, str]] = {}
        for record in records:
            task_key = str(record.task_id)
            task_entries = by_task.setdefault(task_key, {})
            if record.seq in task_entries:
                raise MemoryCommandError(
                    f"Duplicate view record for task '{task_key}' seq={record.seq}"
                )
            task_entries[record.seq] = record.text
        self._by_task = by_task

    def list_task_ids(self) -> list[str]:
        """返回按字典序排序的任务 UUID 字符串列表。"""
        return sorted(self._by_task.keys())

    def list_seqs(self, task_id: str) -> list[int] | None:
        """返回指定任务按数值升序排列的序号列表；任务不存在时返回 None。"""
        task_entries = self._by_task.get(task_id)
        if task_entries is None:
            return None
        return sorted(task_entries.keys())

    def get_text(self, task_id: str, seq: int) -> str | None:
        """获取指定任务与序号的记录正文；不存在时返回 None。"""
        task_entries = self._by_task.get(task_id)
        if task_entries is None:
            return None
        return task_entries.get(seq)


def format_file_size(bytes_size: int) -> str:
    """按 SDK 记忆工具一致的单位格式（B/K/M/G）格式化字节大小。"""
    if bytes_size == 0:
        return "0B"
    sizes = ("B", "K", "M", "G")
    idx = min((bytes_size.bit_length() - 1) // 10, len(sizes) - 1)
    size = bytes_size / (1024**idx)
    if size == int(size):
        return f"{int(size)}{sizes[idx]}"
    return f"{size:.1f}{sizes[idx]}"


def format_numbered_file_view(
    content: str,
    virtual_path: str,
    view_range: list[int] | None,
) -> str:
    """按 1 起始行号与可选 view_range 格式化文本内容。"""
    lines = content.split("\n")
    if len(lines) > MAX_VIEW_LINES:
        raise MemoryCommandError(
            f"File {virtual_path} exceeds maximum line limit of 999,999 lines."
        )

    display_lines = lines
    start_num = 1

    if view_range is not None:
        if len(view_range) != 2:
            raise MemoryCommandError("view_range must contain exactly two integers")
        start_val, end_val = view_range
        if (
            isinstance(start_val, bool)
            or isinstance(end_val, bool)
            or not isinstance(start_val, int)
            or not isinstance(end_val, int)
        ):
            raise MemoryCommandError("view_range entries must be integers")
        if start_val < 1 or (end_val != -1 and end_val < start_val) or end_val < -1:
            raise MemoryCommandError(
                f"Invalid view_range {view_range} for {virtual_path}"
            )
        start_idx = start_val - 1
        end_idx = len(lines) if end_val == -1 else end_val
        display_lines = lines[start_idx:end_idx]
        start_num = start_val

    numbered_lines = [
        f"{str(idx + start_num).rjust(LINE_NUMBER_WIDTH)}\t{line}"
        for idx, line in enumerate(display_lines)
    ]
    return f"Here's the content of {virtual_path} with line numbers:\n" + "\n".join(numbered_lines)


def collect_virtual_entries(index: VirtualViewIndex, region_dir: str) -> list[tuple[str, str]]:
    """收集用于 /memories 根列举的虚拟区域目录及一级任务子目录条目。"""
    entries: list[tuple[str, str]] = [("0B", f"{region_dir}/")]
    for task_id in index.list_task_ids():
        entries.append(("0B", f"{region_dir}/{task_id}/"))
    return entries


def view_virtual_path(
    index: VirtualViewIndex,
    virtual_path: str,
    subparts: tuple[str, ...],
    view_range: list[int] | None,
) -> str:
    """按虚拟路径层级渲染只读视图目录（最多两层）或单条记录文本。"""
    if len(subparts) == 0:
        if view_range is not None:
            raise MemoryCommandError("view_range is only supported when viewing a file")
        items: list[tuple[str, str]] = []
        for task_id in index.list_task_ids():
            items.append(("0B", f"{task_id}/"))
            seqs = index.list_seqs(task_id) or []
            for seq in seqs:
                text = index.get_text(task_id, seq)
                if text is not None:
                    size_str = format_file_size(_utf8_byte_len(text, virtual_path))
                    items.append((size_str, f"{task_id}/{seq}.txt"))
        return _format_dir_listing(virtual_path, "0B", items)

    if len(subparts) == 1:
        if view_range is not None:
            raise MemoryCommandError("view_range is only supported when viewing a file")
        task_id = subparts[0]
        task_seqs = index.list_seqs(task_id)
        if task_seqs is None:
            raise MemoryCommandError(
                f"The path {virtual_path} does not exist. Please provide a valid path."
            )
        items = []
        for seq in task_seqs:
            text = index.get_text(task_id, seq)
            if text is not None:
                size_str = format_file_size(_utf8_byte_len(text, virtual_path))
                items.append((size_str, f"{seq}.txt"))
        return _format_dir_listing(virtual_path, "0B", items)

    if len(subparts) == 2:
        task_id, filename = subparts
        parsed_seq = _parse_seq_filename(filename)
        if parsed_seq is None:
            raise MemoryCommandError(
                f"The path {virtual_path} does not exist. Please provide a valid path."
            )
        text = index.get_text(task_id, parsed_seq)
        if text is None:
            raise MemoryCommandError(
                f"The path {virtual_path} does not exist. Please provide a valid path."
            )
        _utf8_byte_len(text, virtual_path)
        return format_numbered_file_view(text, virtual_path, view_range)

    raise MemoryCommandError(
        f"The path {virtual_path} does not exist. Please provide a valid path."
    )


def _utf8_byte_len(text: str, virtual_path: str) -> int:
    """计算视图记录的 UTF-8 字节长度并将编码异常翻译为 MemoryStorageError。"""
    try:
        return len(text.encode("utf-8"))
    except UnicodeEncodeError as exc:
        raise MemoryStorageError(
            f"View record text cannot be encoded as UTF-8 for {virtual_path}"
        ) from exc


def _parse_seq_filename(filename: str) -> int | None:
    """解析规范 ASCII 十进制 <seq>.txt 文件名（禁止前导零、非 ASCII 数字与超限整数）。"""
    if not filename.endswith(".txt"):
        return None
    stem = filename[:-4]
    if not stem or not stem.isascii() or not stem.isdigit():
        return None
    if len(stem) > 1 and stem.startswith("0"):
        return None
    try:
        return int(stem)
    except ValueError:
        return None


def _format_dir_listing(
    virtual_path: str,
    root_size: str,
    items: list[tuple[str, str]],
) -> str:
    """按 SDK 格式输出目录最多两层的列表文本。"""
    header = (
        f"Here're the files and directories up to 2 levels deep in {virtual_path}, "
        "excluding hidden items:"
    )
    lines = [f"{root_size}\t{virtual_path}"]
    lines.extend(f"{size}\t{virtual_path}/{rel}" for size, rel in items)
    return f"{header}\n" + "\n".join(lines)
