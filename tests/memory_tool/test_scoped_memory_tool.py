"""ScopedMemoryTool 公开出口、范围矩阵、路径安全与只读视图单元测试。"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, cast
from uuid import UUID, uuid4

import pytest
from anthropic.tools import ToolError
from anthropic.types.beta import (
    BetaMemoryTool20250818CreateCommand,
    BetaMemoryTool20250818DeleteCommand,
    BetaMemoryTool20250818InsertCommand,
    BetaMemoryTool20250818RenameCommand,
    BetaMemoryTool20250818StrReplaceCommand,
    BetaMemoryTool20250818ViewCommand,
)
from pydantic import ValidationError

import memlab.memory_tool as memory_tool_pkg
from memlab.memory_tool import (
    MemoryCommandError,
    MemoryPathError,
    MemoryScopeError,
    MemoryStorageError,
    MemoryToolError,
    ScopedMemoryTool,
)
from memlab.memory_tool.schemas import MemoryRegion, MemoryScope, MemoryViewRecord

TASK_A = UUID("11111111-1111-4111-8111-111111111111")
TASK_B = UUID("22222222-2222-4222-8222-222222222222")

SCOPE_UPDATE_STATE = MemoryScope(
    read=frozenset({MemoryRegion.STATE, MemoryRegion.NEW_TRACE, MemoryRegion.TRANSCRIPT}),
    write=frozenset({MemoryRegion.STATE}),
)
SCOPE_TAKE_NOTES = MemoryScope(
    read=frozenset({MemoryRegion.STATE, MemoryRegion.NEW_TRACE, MemoryRegion.NOTES}),
    write=frozenset({MemoryRegion.NOTES}),
)
SCOPE_UPDATE_INDEX = MemoryScope(
    read=frozenset({MemoryRegion.NOTES, MemoryRegion.INDEX}),
    write=frozenset({MemoryRegion.INDEX}),
)
SCOPE_RECALL = MemoryScope(
    read=frozenset(
        {MemoryRegion.STATE, MemoryRegion.INDEX, MemoryRegion.NOTES, MemoryRegion.KNOWLEDGE}
    ),
    write=frozenset(),
)


def _seed_memory_tree(root: Path) -> None:
    """初始化包含全部物理区域与未映射文件的测试根目录。"""
    (root / "state.md").write_text("state line 1\nstate line 2\n", encoding="utf-8")
    (root / "index.md").write_text("index line 1\n", encoding="utf-8")
    (root / "notes" / "sub").mkdir(parents=True)
    (root / "notes" / "note1.md").write_text("alpha\nbeta\ngamma\n", encoding="utf-8")
    (root / "notes" / "sub" / "deep.md").write_text("deep note\n", encoding="utf-8")
    (root / "knowledge").mkdir()
    (root / "knowledge" / "kb.md").write_text("kb fact 1\n", encoding="utf-8")
    (root / "unmapped_secret.txt").write_text("do not leak\n", encoding="utf-8")


def _try_create_symlink(link_path: Path, target_path: Path, *, is_dir: bool) -> bool:
    """尝试创建符号链接或 Windows junction，无权限时返回 False。"""
    try:
        os.symlink(target_path, link_path, target_is_directory=is_dir)
        return True
    except OSError:
        if is_dir and sys.platform == "win32":
            try:
                import _winapi

                _winapi.CreateJunction(str(target_path), str(link_path))
                return True
            except OSError:
                return False
        return False


def test_lazy_exports_and_error_hierarchy() -> None:
    """验证 memlab.memory_tool 懒加载出口、未知属性与错误继承根。"""
    assert set(memory_tool_pkg.__all__) == {
        "MAX_VIEW_LINES",
        "MemoryCommandError",
        "MemoryPathError",
        "MemoryScopeError",
        "MemoryStorageError",
        "MemoryToolError",
        "ScopedMemoryTool",
    }
    assert memory_tool_pkg.ScopedMemoryTool is ScopedMemoryTool
    assert MemoryToolError.__bases__ == (Exception,)
    assert issubclass(MemoryScopeError, MemoryToolError)
    assert issubclass(MemoryPathError, MemoryToolError)
    assert issubclass(MemoryCommandError, MemoryToolError)
    assert issubclass(MemoryStorageError, MemoryToolError)

    with pytest.raises(AttributeError, match="no attribute 'NotExported'"):
        _ = memory_tool_pkg.NotExported


def test_scope_and_view_record_validation() -> None:
    """验证 MemoryScope 读写子集与固定只读约束，以及 MemoryViewRecord 校验。"""
    with pytest.raises(ValidationError, match="subset of read"):
        MemoryScope(read=frozenset({MemoryRegion.NOTES}), write=frozenset({MemoryRegion.STATE}))

    for ro_region in (MemoryRegion.NEW_TRACE, MemoryRegion.TRANSCRIPT, MemoryRegion.KNOWLEDGE):
        with pytest.raises(ValidationError, match="read-only"):
            MemoryScope(read=frozenset({ro_region}), write=frozenset({ro_region}))

    with pytest.raises(ValidationError):
        MemoryViewRecord(task_id=TASK_A, seq=-1, text="bad")
    with pytest.raises(ValidationError):
        MemoryViewRecord(task_id=TASK_A, seq=cast(Any, True), text="bad")
    with pytest.raises(ValidationError):
        MemoryViewRecord(task_id=TASK_A, seq=2**63, text="overflow")
    max_record = MemoryViewRecord(task_id=TASK_A, seq=2**63 - 1, text="max")
    assert max_record.seq == 2**63 - 1


def test_init_rejects_bad_root_and_duplicate_view_records(tmp_path: Path) -> None:
    """验证构造时校验根目录存在性、类型、非符号链接及视图内 (task_id, seq) 唯一性。"""
    with pytest.raises(MemoryPathError):
        ScopedMemoryTool(tmp_path / "missing", SCOPE_RECALL)

    with pytest.raises(AssertionError, match="root_dir must be a Path"):
        ScopedMemoryTool(cast(Any, str(tmp_path)), SCOPE_RECALL)

    file_root = tmp_path / "not_a_dir.txt"
    file_root.write_text("x", encoding="utf-8")
    with pytest.raises(MemoryPathError):
        ScopedMemoryTool(file_root, SCOPE_RECALL)

    dup = (
        MemoryViewRecord(task_id=TASK_A, seq=2, text="first"),
        MemoryViewRecord(task_id=TASK_A, seq=2, text="second"),
    )
    with pytest.raises(MemoryCommandError, match="Duplicate"):
        ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE, transcript=dup)

    # step 1: 验证同 (task_id, seq) 分属 new_trace 与 transcript 时允许共存
    tool = ScopedMemoryTool(
        tmp_path,
        SCOPE_UPDATE_STATE,
        new_trace=(MemoryViewRecord(task_id=TASK_A, seq=2, text="trace"),),
        transcript=(MemoryViewRecord(task_id=TASK_A, seq=2, text="transcript"),),
    )
    assert "trace" in tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path=f"/memories/new-trace/{TASK_A}/2.txt"
        )
    )
    assert "transcript" in tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path=f"/memories/transcript/{TASK_A}/2.txt"
        )
    )


@pytest.mark.parametrize(
    ("scope", "allowed_reads", "denied_reads", "allowed_write", "denied_writes"),
    [
        (
            SCOPE_UPDATE_STATE,
            (
                "/memories/state.md",
                f"/memories/new-trace/{TASK_A}/0.txt",
                f"/memories/transcript/{TASK_A}/0.txt",
            ),
            ("/memories/notes/note1.md", "/memories/index.md", "/memories/knowledge/kb.md"),
            "/memories/state.md",
            ("/memories/index.md", "/memories/notes/new.md", "/memories/knowledge/kb.md"),
        ),
        (
            SCOPE_TAKE_NOTES,
            (
                "/memories/state.md",
                f"/memories/new-trace/{TASK_A}/0.txt",
                "/memories/notes/note1.md",
            ),
            ("/memories/index.md", "/memories/knowledge/kb.md", "/memories/transcript"),
            "/memories/notes/new.md",
            ("/memories/state.md", "/memories/index.md", "/memories/knowledge/kb.md"),
        ),
        (
            SCOPE_UPDATE_INDEX,
            ("/memories/notes/note1.md", "/memories/index.md"),
            (
                "/memories/state.md",
                "/memories/new-trace",
                "/memories/transcript",
                "/memories/knowledge",
            ),
            "/memories/index.md",
            ("/memories/state.md", "/memories/notes/new.md", "/memories/knowledge/kb.md"),
        ),
        (
            SCOPE_RECALL,
            (
                "/memories/state.md",
                "/memories/index.md",
                "/memories/notes/note1.md",
                "/memories/knowledge/kb.md",
            ),
            ("/memories/new-trace", "/memories/transcript"),
            None,
            ("/memories/state.md", "/memories/index.md", "/memories/notes/new.md"),
        ),
    ],
)
def test_four_task_scopes_matrix(
    tmp_path: Path,
    scope: MemoryScope,
    allowed_reads: tuple[str, ...],
    denied_reads: tuple[str, ...],
    allowed_write: str | None,
    denied_writes: tuple[str, ...],
) -> None:
    """参数化验证四个任务配置下全部读写区域与六条命令的放行及拒绝矩阵。"""
    _seed_memory_tree(tmp_path)
    tool = ScopedMemoryTool(
        tmp_path,
        scope,
        new_trace=(MemoryViewRecord(task_id=TASK_A, seq=0, text="trace0"),),
        transcript=(MemoryViewRecord(task_id=TASK_A, seq=0, text="trans0"),),
    )

    for allowed_read in allowed_reads:
        assert tool.view(BetaMemoryTool20250818ViewCommand(command="view", path=allowed_read))

    for denied_read in denied_reads:
        with pytest.raises(MemoryScopeError):
            tool.view(BetaMemoryTool20250818ViewCommand(command="view", path=denied_read))

    for denied_write in denied_writes:
        with pytest.raises(MemoryScopeError):
            tool.create(
                BetaMemoryTool20250818CreateCommand(
                    command="create", path=denied_write, file_text="x"
                )
            )
        with pytest.raises(MemoryScopeError):
            tool.str_replace(
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace", path=denied_write, old_str="a", new_str="b"
                )
            )
        with pytest.raises(MemoryScopeError):
            tool.insert(
                BetaMemoryTool20250818InsertCommand(
                    command="insert", path=denied_write, insert_line=0, insert_text="x"
                )
            )
        with pytest.raises(MemoryScopeError):
            tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path=denied_write))
        with pytest.raises(MemoryScopeError):
            tool.rename(
                BetaMemoryTool20250818RenameCommand(
                    command="rename", old_path=denied_write, new_path="/memories/notes/moved.md"
                )
            )

    if allowed_write is not None:
        if allowed_write.endswith("new.md"):
            assert "created" in tool.create(
                BetaMemoryTool20250818CreateCommand(
                    command="create", path=allowed_write, file_text="hello\nworld\n"
                )
            ).lower()
            assert "edited" in tool.insert(
                BetaMemoryTool20250818InsertCommand(
                    command="insert", path=allowed_write, insert_line=1, insert_text="mid"
                )
            ).lower()
            assert "snippet" in tool.str_replace(
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace", path=allowed_write, old_str="mid", new_str="MID"
                )
            ).lower()
            assert "renamed" in tool.rename(
                BetaMemoryTool20250818RenameCommand(
                    command="rename",
                    old_path=allowed_write,
                    new_path="/memories/notes/renamed_new.md",
                )
            ).lower()
            assert "deleted" in tool.delete(
                BetaMemoryTool20250818DeleteCommand(
                    command="delete", path="/memories/notes/renamed_new.md"
                )
            ).lower()
        else:
            assert "edited" in tool.insert(
                BetaMemoryTool20250818InsertCommand(
                    command="insert", path=allowed_write, insert_line=0, insert_text="prepended"
                )
            ).lower()
            assert "snippet" in tool.str_replace(
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace",
                    path=allowed_write,
                    old_str="prepended",
                    new_str="UPDATED",
                )
            ).lower()
            # step 1: 单文件范围无合法改名目的地（同名已存在，他处越界）
            with pytest.raises(MemoryCommandError, match="already exists"):
                tool.rename(
                    BetaMemoryTool20250818RenameCommand(
                        command="rename", old_path=allowed_write, new_path=allowed_write
                    )
                )
            with pytest.raises(MemoryScopeError):
                tool.rename(
                    BetaMemoryTool20250818RenameCommand(
                        command="rename",
                        old_path=allowed_write,
                        new_path="/memories/other.md",
                    )
                )
            assert "deleted" in tool.delete(
                BetaMemoryTool20250818DeleteCommand(command="delete", path=allowed_write)
            ).lower()
            assert "created" in tool.create(
                BetaMemoryTool20250818CreateCommand(
                    command="create", path=allowed_write, file_text="recreated\n"
                )
            ).lower()


def test_root_listing_metadata_and_progressive_navigation(tmp_path: Path) -> None:
    """验证根列举元数据不泄露隐藏项，且模型可直接用列表返回的目录路径逐级 view。"""
    _seed_memory_tree(tmp_path)
    (tmp_path / "unmapped_huge.bin").write_bytes(b"x" * 4096)
    tool = ScopedMemoryTool(
        tmp_path,
        MemoryScope(
            read=frozenset({MemoryRegion.NOTES, MemoryRegion.TRANSCRIPT}),
            write=frozenset(),
        ),
        transcript=(MemoryViewRecord(task_id=TASK_A, seq=0, text="hello transcript"),),
    )

    root_listing = tool.view(BetaMemoryTool20250818ViewCommand(command="view", path="/memories"))
    assert "0B\t/memories" in root_listing
    assert "/memories/notes/" in root_listing
    assert "/memories/transcript/" in root_listing
    assert "state.md" not in root_listing
    assert "unmapped" not in root_listing

    # step 1: 直接使用列表中的带尾部斜杠目录路径逐级读取笔记与 transcript
    notes_listing = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path="/memories/notes/")
    )
    assert "/memories/notes/note1.md" in notes_listing
    note_text = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path="/memories/notes/note1.md")
    )
    assert "alpha" in note_text

    trans_listing = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path="/memories/transcript/")
    )
    assert f"/memories/transcript/{TASK_A}/" in trans_listing
    task_listing = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path=f"/memories/transcript/{TASK_A}/")
    )
    assert f"/memories/transcript/{TASK_A}/0.txt" in task_listing
    rec_text = tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path=f"/memories/transcript/{TASK_A}/0.txt"
        )
    )
    assert "hello transcript" in rec_text

    with pytest.raises(MemoryScopeError):
        tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories"))
    with pytest.raises(MemoryScopeError):
        tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename", old_path="/memories", new_path="/memories/notes/root"
            )
        )
    with pytest.raises(MemoryScopeError):
        tool.clear_all_memory()


def test_single_file_scope_rejects_directories_and_cross_rename(tmp_path: Path) -> None:
    """验证 STATE/INDEX 仅允许普通文件，物理目录读/删/改名均拒绝且保持原状。"""
    (tmp_path / "state.md").mkdir()
    (tmp_path / "state.md" / "inner.txt").write_text("keep", encoding="utf-8")
    (tmp_path / "index.md").write_text("idx", encoding="utf-8")
    (tmp_path / "notes" / "sub").mkdir(parents=True)
    (tmp_path / "notes" / "sub" / "item.md").write_text("item", encoding="utf-8")

    both_scope = MemoryScope(
        read=frozenset({MemoryRegion.STATE, MemoryRegion.INDEX, MemoryRegion.NOTES}),
        write=frozenset({MemoryRegion.STATE, MemoryRegion.INDEX, MemoryRegion.NOTES}),
    )
    tool = ScopedMemoryTool(tmp_path, both_scope)

    with pytest.raises(MemoryPathError):
        tool.view(BetaMemoryTool20250818ViewCommand(command="view", path="/memories/state.md"))
    with pytest.raises(MemoryPathError):
        tool.view(BetaMemoryTool20250818ViewCommand(command="view", path="/memories/state.md/"))
    with pytest.raises(MemoryPathError):
        tool.delete(
            BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/state.md")
        )
    assert (tmp_path / "state.md" / "inner.txt").exists()

    # step 1: 删除 index.md 后尝试将目录改名至单文件目标，须拒绝且原目录完整保留
    tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/index.md"))
    with pytest.raises(MemoryPathError):
        tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename", old_path="/memories/notes/sub", new_path="/memories/index.md"
            )
        )
    assert (tmp_path / "notes" / "sub" / "item.md").exists()
    assert not (tmp_path / "index.md").exists()


def test_single_file_scope_and_rename_constraints(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证单文件改名边界、禁止大小写变体自移动、改名失败回滚父目录及目录根建文件拒绝。"""
    _seed_memory_tree(tmp_path)
    tool = ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE)

    with pytest.raises(MemoryScopeError):
        tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename", old_path="/memories/state.md", new_path="/memories/state2.md"
            )
        )
    assert (tmp_path / "state.md").exists()

    notes_tool = ScopedMemoryTool(tmp_path, SCOPE_TAKE_NOTES)
    # step 1: 禁止将目录改名到自身后代（含 Windows 大小写路径变体），且不得创建目标父目录
    with pytest.raises(MemoryCommandError, match="descendant"):
        notes_tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename",
                old_path="/memories/notes/sub",
                new_path="/memories/notes/sub/child/moved",
            )
        )
    assert (tmp_path / "notes" / "sub" / "deep.md").exists()
    assert not (tmp_path / "notes" / "sub" / "child").exists()

    if sys.platform == "win32":
        with pytest.raises(MemoryCommandError, match="descendant"):
            notes_tool.rename(
                BetaMemoryTool20250818RenameCommand(
                    command="rename",
                    old_path="/memories/notes/sub",
                    new_path="/memories/notes/SUB/child/moved",
                )
            )
        assert not (tmp_path / "notes" / "sub" / "child").exists()

    # step 2: 禁止在 notes 目录缺失时将 /memories/notes 创建为普通文件
    notes_tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/notes"))
    with pytest.raises(MemoryPathError):
        notes_tool.create(
            BetaMemoryTool20250818CreateCommand(
                command="create", path="/memories/notes", file_text="not a dir"
            )
        )
    assert not (tmp_path / "notes").exists()

    # step 3: 重建笔记后验证双端改名成功、目标已存在不覆盖及改名 I/O 失败回滚新建父目录
    notes_tool.create(
        BetaMemoryTool20250818CreateCommand(
            command="create", path="/memories/notes/note1.md", file_text="n1"
        )
    )
    notes_tool.create(
        BetaMemoryTool20250818CreateCommand(
            command="create", path="/memories/notes/sub/deep.md", file_text="deep"
        )
    )
    notes_tool.rename(
        BetaMemoryTool20250818RenameCommand(
            command="rename",
            old_path="/memories/notes/note1.md",
            new_path="/memories/notes/fresh/renamed.md",
        )
    )
    assert not (tmp_path / "notes" / "note1.md").exists()
    assert (tmp_path / "notes" / "fresh" / "renamed.md").exists()

    with pytest.raises(MemoryCommandError, match="already exists"):
        notes_tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename",
                old_path="/memories/notes/sub/deep.md",
                new_path="/memories/notes/fresh/renamed.md",
            )
        )
    assert (tmp_path / "notes" / "sub" / "deep.md").exists()

    def _fail_rename(self: Path, target: str | os.PathLike[str]) -> Path:
        raise OSError("rename failed")

    with monkeypatch.context() as mp:
        mp.setattr(Path, "rename", _fail_rename)
        with pytest.raises(MemoryStorageError):
            notes_tool.rename(
                BetaMemoryTool20250818RenameCommand(
                    command="rename",
                    old_path="/memories/notes/sub/deep.md",
                    new_path="/memories/notes/rollback_dir/deep.md",
                )
            )
    assert (tmp_path / "notes" / "sub" / "deep.md").exists()
    assert not (tmp_path / "notes" / "rollback_dir").exists()


def test_edit_commands_error_sanitization_and_create_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """验证 str_replace 不回显 old_str、insert 与 view_range，以及 create 写失败清理残留。"""
    _seed_memory_tree(tmp_path)
    tool = ScopedMemoryTool(tmp_path, SCOPE_TAKE_NOTES)

    (tmp_path / "notes" / "dup.md").write_text("dup_secret\ndup_secret\n", encoding="utf-8")
    with pytest.raises(MemoryCommandError):
        tool.str_replace(
            BetaMemoryTool20250818StrReplaceCommand(
                command="str_replace", path="/memories/notes/dup.md", old_str="", new_str="x"
            )
        )
    with pytest.raises(MemoryCommandError) as multi_exc:
        tool.str_replace(
            BetaMemoryTool20250818StrReplaceCommand(
                command="str_replace",
                path="/memories/notes/dup.md",
                old_str="dup_secret",
                new_str="x",
            )
        )
    assert "dup_secret" not in str(multi_exc.value)
    assert "1, 2" in str(multi_exc.value)

    with pytest.raises(MemoryCommandError) as miss_exc:
        tool.str_replace(
            BetaMemoryTool20250818StrReplaceCommand(
                command="str_replace",
                path="/memories/notes/dup.md",
                old_str="absent_token_xyz",
                new_str="x",
            )
        )
    assert "absent_token_xyz" not in str(miss_exc.value)

    snippet = tool.str_replace(
        BetaMemoryTool20250818StrReplaceCommand(
            command="str_replace", path="/memories/notes/note1.md", old_str="beta", new_str="BETA"
        )
    )
    assert "BETA" in snippet

    with pytest.raises(MemoryCommandError):
        tool.insert(
            BetaMemoryTool20250818InsertCommand(
                command="insert", path="/memories/notes/note1.md", insert_line=99, insert_text="x"
            )
        )
    tool.insert(
        BetaMemoryTool20250818InsertCommand(
            command="insert", path="/memories/notes/note1.md", insert_line=3, insert_text="delta"
        )
    )
    ranged = tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path="/memories/notes/note1.md", view_range=[2, -1]
        )
    )
    assert "BETA" in ranged
    assert "delta" in ranged
    assert "alpha" not in ranged

    # step 1: 模拟部分写入后失败且父目录原先不存在，验证无半成品且新建父目录已回滚
    write_calls = 0
    orig_write = os.write

    def _partial_fail_write(fd: int, data: bytes) -> int:
        nonlocal write_calls
        write_calls += 1
        if write_calls == 1:
            return orig_write(fd, data[:2])
        raise OSError("disk full after partial write")

    with monkeypatch.context() as mp:
        mp.setattr(os, "write", _partial_fail_write)
        with pytest.raises(MemoryStorageError):
            tool.create(
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/notes/missing_parent/aborted.md",
                    file_text="partial-content",
                )
            )
    assert not (tmp_path / "notes" / "missing_parent").exists()

    # step 2: 模拟发布成功后首次清理临时链接失败、重试成功，验证目标、临时文件与新建父目录全部回收
    orig_unlink = Path.unlink
    temp_unlink_attempts = 0

    def _fail_first_temp_unlink(self: Path, missing_ok: bool = False) -> None:
        nonlocal temp_unlink_attempts
        if self.name.startswith(".tmp-"):
            temp_unlink_attempts += 1
            if temp_unlink_attempts == 1:
                raise OSError("cannot unlink temp link on first attempt")
        orig_unlink(self, missing_ok=missing_ok)

    with monkeypatch.context() as mp:
        mp.setattr(Path, "unlink", _fail_first_temp_unlink)
        with pytest.raises(MemoryStorageError):
            tool.create(
                BetaMemoryTool20250818CreateCommand(
                    command="create",
                    path="/memories/notes/temp_unlink_fail/new.md",
                    file_text="content",
                )
            )
    assert temp_unlink_attempts == 2
    assert not (tmp_path / "notes" / "temp_unlink_fail").exists()


@pytest.mark.parametrize(
    "bad_path",
    [
        "",
        "/memories2/state.md",
        "/memories_backup",
        "/memories//state.md",
        "/memories/notes//note1.md",
        "/memories/../secret.txt",
        "/memories/notes/./note1.md",
        r"/memories\state.md",
        "/memories/C:/state.md",
        "/memories/state.md:stream",
        "/memories/notes/CON",
        "/memories/notes/nul.txt",
        "/memories/notes/COM1.md",
        "/memories/notes/note1.md.",
        "/memories/notes/note1.md ",
        "/memories/notes/\x00bad",
    ],
)
def test_path_traversal_and_alias_rejection(tmp_path: Path, bad_path: str) -> None:
    """参数化验证近似前缀、父级穿越、Windows 保留名与别名路径均抛出 MemoryPathError。"""
    _seed_memory_tree(tmp_path)
    tool = ScopedMemoryTool(tmp_path, SCOPE_TAKE_NOTES)
    with pytest.raises(MemoryPathError):
        tool.view(BetaMemoryTool20250818ViewCommand(command="view", path=bad_path))


def test_symlink_hard_link_and_preflight_protection(tmp_path: Path) -> None:
    """验证符号链接、硬链接别名在列表不可见、直接访问拒绝及子树预检无副作用。"""
    mem_root = tmp_path / "mem"
    mem_root.mkdir()
    _seed_memory_tree(mem_root)
    outside = tmp_path / "outside"
    outside.mkdir()
    outside_file = outside / "secret.txt"
    outside_file.write_text("outside secret", encoding="utf-8")

    # step 1: 验证多硬链接别名文件在列表中不可见、直接访问失败且预检无副作用
    hard_alias = mem_root / "notes" / "hard_alias.md"
    try:
        os.link(outside_file, hard_alias)
    except OSError:
        hard_alias_created = False
    else:
        hard_alias_created = True

    tool = ScopedMemoryTool(mem_root, SCOPE_TAKE_NOTES)
    if hard_alias_created:
        notes_listing = tool.view(
            BetaMemoryTool20250818ViewCommand(command="view", path="/memories/notes")
        )
        assert "hard_alias.md" not in notes_listing
        with pytest.raises(MemoryPathError):
            tool.view(
                BetaMemoryTool20250818ViewCommand(
                    command="view", path="/memories/notes/hard_alias.md"
                )
            )
        with pytest.raises(MemoryPathError):
            tool.delete(
                BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/notes")
            )
        assert (mem_root / "notes" / "note1.md").exists()
        hard_alias.unlink()

    # step 2: 验证根目录及目录子树内的符号链接/junction 逃逸拒绝且无部分改动
    root_link = tmp_path / "root_link"
    if _try_create_symlink(root_link, mem_root, is_dir=True):
        with pytest.raises(MemoryPathError):
            ScopedMemoryTool(root_link, SCOPE_TAKE_NOTES)

    escape_dir = mem_root / "notes" / "escape_dir"
    if not _try_create_symlink(escape_dir, outside, is_dir=True):
        pytest.skip("Current environment does not allow creating symlinks or junctions")

    listing = tool.view(BetaMemoryTool20250818ViewCommand(command="view", path="/memories/notes"))
    assert "escape_dir" not in listing

    with pytest.raises(MemoryPathError):
        tool.view(
            BetaMemoryTool20250818ViewCommand(
                command="view", path="/memories/notes/escape_dir/secret.txt"
            )
        )

    with pytest.raises(MemoryPathError):
        tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path="/memories/notes"))
    assert (mem_root / "notes" / "note1.md").exists()

    sub_parent = mem_root / "notes" / "sub_parent"
    sub_parent.mkdir()
    (sub_parent / "keep.md").write_text("keep", encoding="utf-8")
    assert _try_create_symlink(sub_parent / "escape_dir", outside, is_dir=True)
    with pytest.raises(MemoryPathError):
        tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename",
                old_path="/memories/notes/sub_parent",
                new_path="/memories/notes/sub_moved",
            )
        )
    assert not (mem_root / "notes" / "sub_moved").exists()
    assert (sub_parent / "keep.md").exists()


def test_virtual_views_ordering_errors_and_all_write_rejections(tmp_path: Path) -> None:
    """验证只读视图数值排序、非规范序号/编码错误处理及两份视图对全部写命令的拒绝。"""
    _seed_memory_tree(tmp_path)
    max_seq = 2**63 - 1
    records = (
        MemoryViewRecord(task_id=TASK_B, seq=10, text="line1\nline2\nline3"),
        MemoryViewRecord(task_id=TASK_B, seq=2, text="second"),
        MemoryViewRecord(task_id=TASK_B, seq=max_seq, text="max boundary seq"),
        MemoryViewRecord(task_id=TASK_A, seq=0, text="zero"),
    )
    tool = ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE, transcript=records)

    empty_trace = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path="/memories/new-trace")
    )
    assert "/memories/new-trace" in empty_trace

    task_b_listing = tool.view(
        BetaMemoryTool20250818ViewCommand(command="view", path=f"/memories/transcript/{TASK_B}")
    )
    assert task_b_listing.index("2.txt") < task_b_listing.index("10.txt")
    assert f"{max_seq}.txt" in task_b_listing
    max_seq_view = tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path=f"/memories/transcript/{TASK_B}/{max_seq}.txt"
        )
    )
    assert "max boundary seq" in max_seq_view
    assert "max boundary seq" in tool.call(
        {"command": "view", "path": f"/memories/transcript/{TASK_B}/{max_seq}.txt"}
    )

    ranged = tool.view(
        BetaMemoryTool20250818ViewCommand(
            command="view", path=f"/memories/transcript/{TASK_B}/10.txt", view_range=[2, 3]
        )
    )
    assert "line2" in ranged
    assert "line3" in ranged
    assert "line1" not in ranged

    # step 1: 验证 Unicode 上标数字与超长数字序号均抛出 MemoryCommandError 及 ToolError
    with pytest.raises(MemoryCommandError):
        tool.view(
            BetaMemoryTool20250818ViewCommand(
                command="view", path=f"/memories/transcript/{TASK_B}/\u00b2.txt"
            )
        )
    huge_seq_path = f"/memories/transcript/{TASK_B}/{'9' * 5000}.txt"
    with pytest.raises(MemoryCommandError):
        tool.view(BetaMemoryTool20250818ViewCommand(command="view", path=huge_seq_path))
    with pytest.raises(ToolError):
        tool.call({"command": "view", "path": huge_seq_path})

    # step 2: 验证两份只读视图对全部五类写命令均抛出 MemoryScopeError
    for region_dir in ("transcript", "new-trace"):
        target = f"/memories/{region_dir}/{uuid4()}/0.txt"
        with pytest.raises(MemoryScopeError):
            tool.create(
                BetaMemoryTool20250818CreateCommand(command="create", path=target, file_text="hack")
            )
        with pytest.raises(MemoryScopeError):
            tool.str_replace(
                BetaMemoryTool20250818StrReplaceCommand(
                    command="str_replace", path=target, old_str="a", new_str="b"
                )
            )
        with pytest.raises(MemoryScopeError):
            tool.insert(
                BetaMemoryTool20250818InsertCommand(
                    command="insert", path=target, insert_line=0, insert_text="x"
                )
            )
        with pytest.raises(MemoryScopeError):
            tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path=target))
        with pytest.raises(MemoryScopeError):
            tool.rename(
                BetaMemoryTool20250818RenameCommand(
                    command="rename", old_path=target, new_path="/memories/state.md"
                )
            )

    # step 3: 验证含孤立代理字符的视图记录在列举与直接读取阶段均抛出 MemoryStorageError 与 ToolError
    bad_tool = ScopedMemoryTool(
        tmp_path,
        SCOPE_UPDATE_STATE,
        transcript=(MemoryViewRecord(task_id=TASK_A, seq=0, text="\ud800"),),
    )
    with pytest.raises(MemoryStorageError):
        bad_tool.view(
            BetaMemoryTool20250818ViewCommand(command="view", path="/memories/transcript")
        )
    with pytest.raises(MemoryStorageError):
        bad_tool.view(
            BetaMemoryTool20250818ViewCommand(
                command="view", path=f"/memories/transcript/{TASK_A}/0.txt"
            )
        )
    with pytest.raises(ToolError):
        bad_tool.call({"command": "view", "path": f"/memories/transcript/{TASK_A}/0.txt"})


def test_call_boundary_translates_errors_without_leaking_physical_path(tmp_path: Path) -> None:
    """验证 call() 对不受信载荷与 MemoryToolError 转为 ToolError 且不泄露物理路径。"""
    _seed_memory_tree(tmp_path)
    tool = ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE)

    out = tool.call({"command": "view", "path": "/memories/state.md"})
    assert "state line 1" in out

    with pytest.raises(ToolError) as invalid_exc:
        tool.call({"command": "unknown_cmd"})
    assert str(tmp_path) not in str(invalid_exc.value)

    with pytest.raises(ToolError) as scope_exc:
        tool.call({"command": "create", "path": "/memories/index.md", "file_text": "nope"})
    assert str(tmp_path) not in str(scope_exc.value)


def test_create_str_replace_insert_preserve_lf_bytes_without_crlf(tmp_path: Path) -> None:
    """验证 create、str_replace 与 insert 逐字节落盘 LF 且不产生 CRLF。"""
    tool = ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE)
    state_path = tmp_path / "state.md"

    # step 1: 验证 create -> 多行 str_replace -> 单行 str_replace -> insert 的物理字节
    tool.create(
        BetaMemoryTool20250818CreateCommand(
            command="create",
            path="/memories/state.md",
            file_text="a\nb\nc\n",
        )
    )
    created_bytes = state_path.read_bytes()
    assert created_bytes == b"a\nb\nc\n"
    assert b"\r" not in created_bytes

    tool.str_replace(
        BetaMemoryTool20250818StrReplaceCommand(
            command="str_replace",
            path="/memories/state.md",
            old_str="a\nb",
            new_str="x\ny",
        )
    )
    multi_replaced_bytes = state_path.read_bytes()
    assert multi_replaced_bytes == b"x\ny\nc\n"
    assert b"\r" not in multi_replaced_bytes

    tool.str_replace(
        BetaMemoryTool20250818StrReplaceCommand(
            command="str_replace",
            path="/memories/state.md",
            old_str="c",
            new_str="z",
        )
    )
    single_replaced_bytes = state_path.read_bytes()
    assert single_replaced_bytes == b"x\ny\nz\n"
    assert b"\r" not in single_replaced_bytes

    tool.insert(
        BetaMemoryTool20250818InsertCommand(
            command="insert",
            path="/memories/state.md",
            insert_line=1,
            insert_text="i",
        )
    )
    inserted_bytes = state_path.read_bytes()
    assert inserted_bytes == b"x\ni\ny\nz\n"
    assert b"\r" not in inserted_bytes


def test_seeded_atomic_edit_preserves_lf_bytes_without_crlf(tmp_path: Path) -> None:
    """独立用字节种子覆盖原子编辑路径，避免 create 失败时掩盖编辑写入缺陷。"""
    seeded_state = tmp_path / "state.md"
    seeded_state.write_bytes(b"a\nb\nc\n")
    seeded_tool = ScopedMemoryTool(tmp_path, SCOPE_UPDATE_STATE)

    # step 1: 验证字节种子下的多行 str_replace 与 insert 均逐字节落盘 LF
    seeded_tool.str_replace(
        BetaMemoryTool20250818StrReplaceCommand(
            command="str_replace",
            path="/memories/state.md",
            old_str="a\nb",
            new_str="x\ny",
        )
    )
    seeded_replaced = seeded_state.read_bytes()
    assert seeded_replaced == b"x\ny\nc\n"
    assert b"\r" not in seeded_replaced

    seeded_tool.insert(
        BetaMemoryTool20250818InsertCommand(
            command="insert",
            path="/memories/state.md",
            insert_line=1,
            insert_text="i",
        )
    )
    seeded_inserted = seeded_state.read_bytes()
    assert seeded_inserted == b"x\ni\ny\nc\n"
    assert b"\r" not in seeded_inserted


def test_allowed_write_path_and_has_written_flag(tmp_path: Path) -> None:
    """验证单文件写限制仅放行指定文件的创建与编辑、拒绝删除/改名并记录 has_written。"""
    _seed_memory_tree(tmp_path)
    target = f"/memories/notes/{TASK_A}.md"
    tool = ScopedMemoryTool(tmp_path, SCOPE_TAKE_NOTES, allowed_write_path=target)
    assert tool.has_written is False

    # 拒绝写入其他笔记、删除或改名
    with pytest.raises(MemoryScopeError):
        tool.create(
            BetaMemoryTool20250818CreateCommand(
                command="create",
                path=f"/memories/notes/{TASK_B}.md",
                file_text="other",
            )
        )
    with pytest.raises(ToolError):
        tool.call({"command": "create", "path": f"/memories/notes/{TASK_B}.md", "file_text": "no"})
    with pytest.raises(MemoryScopeError):
        tool.delete(BetaMemoryTool20250818DeleteCommand(command="delete", path=target))
    with pytest.raises(MemoryScopeError):
        tool.rename(
            BetaMemoryTool20250818RenameCommand(
                command="rename",
                old_path=target,
                new_path=f"/memories/notes/{TASK_B}.md",
            )
        )
    assert tool.has_written is False

    # 放行目标文件的 create 与 str_replace 并更新 has_written
    tool.create(
        BetaMemoryTool20250818CreateCommand(
            command="create",
            path=target,
            file_text="line 1\n",
        )
    )
    assert tool.has_written is True
    tool.str_replace(
        BetaMemoryTool20250818StrReplaceCommand(
            command="str_replace",
            path=target,
            old_str="line 1",
            new_str="line 1 updated",
        )
    )
    assert (tmp_path / "notes" / f"{TASK_A}.md").read_text(encoding="utf-8").startswith(
        "line 1 updated"
    )
