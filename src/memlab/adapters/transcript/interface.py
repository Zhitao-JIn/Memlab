"""transcript 出站适配层协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.adapters.transcript.schemas import (
    AppendDetailReq,
    AppendDetailResp,
    AppendResultReq,
    AppendResultResp,
    AppendTaskReq,
    AppendTaskResp,
    ListTaskRecordsReq,
    ListTaskRecordsResp,
    SnapshotReq,
    SnapshotResp,
)


class TranscriptProtocol(Protocol):
    """编排层访问原始轨迹存储的统一适配协议。"""

    def append_task(self, req: AppendTaskReq) -> AppendTaskResp:
        """追加任务记录并返回任务 UUID 及对应的视图记录。

        承诺:
            校验可选父任务后落盘任务记录，返回生成的 task_id 与 seq=0 的 ViewRecord。
        失败:
            父任务不存在或非任务记录时抛出 TranscriptReferenceError(field='parent_task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为合法的 AppendTaskReq 信封。
        """
        ...

    def append_detail(self, req: AppendDetailReq) -> AppendDetailResp:
        """追加任务细节记录并返回生成的 event_id。

        承诺:
            校验所属任务存在并继承任务 scope 后追加细节记录。
        失败:
            所属任务不存在或非任务记录时抛出 TranscriptReferenceError(field='task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为合法的 AppendDetailReq 信封。
        """
        ...

    def append_result(self, req: AppendResultReq) -> AppendResultResp:
        """追加任务结果记录并返回 event_id、继承的 scope 与对应的 ViewRecord。

        承诺:
            校验所属任务存在并继承任务 scope 后追加估计或验证结果记录。
        失败:
            所属任务不存在或非任务记录时抛出 TranscriptReferenceError(field='task_id')；
            存储或转换失败抛出 TranscriptAppendError。
        前置:
            req 为合法的 AppendResultReq 信封。
        """
        ...

    def list_task_records(self, req: ListTaskRecordsReq) -> ListTaskRecordsResp:
        """按任务读取 seq <= through_seq 的有序轨迹记录。

        承诺:
            返回所属任务（含任务本身、细节与结果）中 seq <= through_seq 的有序 ViewRecord 元组。
        失败:
            任务不存在、存储读取或记录转换失败时抛出 TranscriptTaskReadError。
        前置:
            req 为合法的 ListTaskRecordsReq 信封。
        """
        ...

    def snapshot(self, req: SnapshotReq) -> SnapshotResp:
        """读取当前全库已写入记录并转换为有序 ViewRecord 快照。

        承诺:
            返回按任务 UUID 字典序及任务内 seq 升序排列的 ViewRecord 元组。
        失败:
            存储读取、文件校验或记录转换失败时抛出 TranscriptSnapshotError。
        前置:
            req 为合法的 SnapshotReq 信封。
        """
        ...
