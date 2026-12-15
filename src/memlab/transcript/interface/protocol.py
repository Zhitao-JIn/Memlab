"""transcript 模块存储协议定义。"""

from __future__ import annotations

from typing import Protocol

from memlab.transcript.schemas import TranscriptEvent


class TranscriptStoreProtocol(Protocol):
    """原始轨迹只追加存储协议。"""

    def append(self, event: TranscriptEvent) -> TranscriptEvent:
        """追加单条原始轨迹事件并返回补齐字段后的已写入记录。

        承诺:
            接受合法待写入记录并落盘，分配全局唯一 UUID 字符串 event_id 与任务内严格递增
            非负整数 seq（task 记录以自身 event_id 作为任务标识独立计序）；detail 与 result
            省略 scope 时由存储补齐为所属任务的 scope；省略 occurred_at 时填入当前 UTC 时间；
            返回补齐后的新 TranscriptEvent，调用方传入的不可变模型保持原值。每次成功调用
            追加一条记录，重复调用可产生重复内容；估计与验证结果均追加，任务允许没有结果。
        失败:
            引用的 task_id 或 parent_task_id 不存在、或指向非 task 记录时抛出
            TranscriptTaskNotFoundError 且不追加记录；detail 或 result 提供的 scope 与所属
            任务不一致时抛出 TranscriptScopeMismatchError 且不追加记录；底层存储写入失败时
            抛出 TranscriptStoreError。
        前置:
            event 为合法的待写入 TranscriptEvent（event.event_id is None and event.seq is None）。
        """
        ...

    def list_by_task(self, task_id: str) -> list[TranscriptEvent]:
        """按任务标识列出任务记录本身及直接绑定的细节与结果。

        承诺:
            返回 task_id 对应的 task 记录本身与直接绑定该任务的 detail/result 已写入记录，
            按 seq 升序排列；子任务需各自查询；任务存在但暂无细节和结果时仅返回任务记录本身。
        失败:
            task_id 不存在或未指向 task 记录时抛出 TranscriptTaskNotFoundError；底层存储
            读取或解析失败时抛出 TranscriptStoreError。
        前置:
            task_id 为非空字符串。
        """
        ...


class TranscriptSnapshotStoreProtocol(TranscriptStoreProtocol, Protocol):
    """支持整库只读快照的原始轨迹存储协议。"""

    def snapshot(self) -> tuple[TranscriptEvent, ...]:
        """在存储一致性保护下返回当前全库已写入记录的只读快照。

        承诺:
            枚举存储中全部有效任务记录，按任务 UUID 字典序及任务内 seq 升序返回
            不可变 TranscriptEvent 元组；空库返回空元组。
        失败:
            枚举目录失败、遇到非法候选对象、文件损坏、含半行或 I/O 读取失败时抛出
            TranscriptStoreError，不交付残缺快照。
        前置:
            存储实例已正常初始化。
        """
        ...
