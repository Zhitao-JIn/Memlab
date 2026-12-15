"""note_write 出站适配层协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.adapters.note_write.schemas import WriteNoteReq, WriteNoteResp


class NoteWriteProtocol(Protocol):
    """编排层触发任务笔记写入或修正的出站适配协议。"""

    def write_note(self, req: WriteNoteReq) -> WriteNoteResp:
        """使用记忆工具与 runner 为指定任务写入或修订笔记并校验输出格式。

        承诺:
            构造仅读 state/new_trace/notes 且仅写 /memories/notes/<task_id>.md 的记忆工具，
            执行 runner 一次并校验笔记写入标志及标题、结果序号、结果来源与非空正文，
            成功返回累计用量 WriteNoteResp。
        失败:
            工具初始化失败抛出 NoteToolError（零用量）；
            runner 执行失败抛出 NoteRunnerError（保留下游错误码与已消耗用量）；
            笔记未写入、缺失或格式不合格抛出 NoteOutputError（保留已消耗用量）。
        前置:
            req 为合法的 WriteNoteReq 信封。
        """
        ...
