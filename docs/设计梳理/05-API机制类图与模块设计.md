# API 机制：顶层流程图与数据流图

> 范围：同步版 API 机制（存事件、存笔记+内联 transcript、取事件、取顶层注入、按任务检索），暂不含 MS 与 Dream 实现。
> 说明：模块映射、类图、目录结构与已确认决策已归档，见 [归档/2026-12-10-首轮设计/05-实现规范-模块映射类图目录与决策.md](../归档/2026-12-10-首轮设计/05-实现规范-模块映射类图目录与决策.md)，不再作为约束；下面的流程图和数据流图保留，其中出现的 Tool、Protocol 等类名来自已归档的设计，待重新讨论后再对齐。

---

## 三、顶层流程图（PlantUML，自上而下含 if / else）

### 3.1 MemoryFacade 主流程

![MemoryFacade 顶层主流程](./assets/05-main-flow.png)

```plantuml
@startuml
title MemoryFacade 顶层主流程（同步版）

start
:宿主调用 MemoryFacade;

if (请求类型?) then (存原始事件\ningest_event)
  :TranscriptTool.append(event)\n写入 transcript/ (按 event_id 幂等);
  :TraceTool 记录写入;
  :返回 IngestEventResp;

elseif (存笔记\ningest_note) then (是)
  if (内联 transcripts 非空?) then (否)
    :抛出 MissingTranscriptError;
    stop
  else (是)
    :TranscriptTool.append_batch(transcripts)\n追加或去重落盘，得到 event_ids;
    :PromptCenter.render_write_prompt();
    :out = LlmRunnerTool.run(prompt, note + transcripts, readonly=False);
    note right
      LlmRunnerTool 内部新建可写 MemoryFsTool
      进入 3.2 tool_runner 循环:
      view 顶层索引与现有目录
      操作 notes/ 与 wiki/
      并按 Claude Code 方式顺手维护 index.md
      跑完收回 out.changes
    end note
    :RelationTool.apply_changes(out.changes, event_ids)\n更新 note/wiki <-> transcript 关系;
    :TraceTool 记录模型用量与文件变更;
    :返回 IngestNoteResp;
  endif

elseif (取原始事件\nget_events) then (是)
  :TranscriptTool.list_by_scope(scope, limit);
  :返回 GetEventsResp;

elseif (取顶层注入\nget_injection) then (是)
  :InjectionTool.read_top_index(200行 / 25KB);
  if (index.md 存在?) then (否)
    :返回空 InjectionView;
  else (是)
    if (超出 200 行或 25KB?) then (是)
      :截断至上限并标记 truncated=True;
    else (否)
      :返回完整 index.md;
    endif
  endif
  :返回 GetInjectionResp;

else (按任务检索\nretrieve)
  :PromptCenter.render_retrieve_prompt();
  :out = LlmRunnerTool.run(prompt, task, readonly=True);
  note right
    LlmRunnerTool 内部新建只读 MemoryFsTool
    进入 3.2 tool_runner 循环:
    先 view 顶层 index.md
    再按需 view notes/ 与 wiki/
    所有写命令被拦截返回 is_error=True
  end note
  :TraceTool 记录检索调用与用量;
  :返回 RetrieveResp(选中笔记 + 理由);
endif

stop
@enduml
```

### 3.2 `LlmRunnerTool` 与 `MemoryFsTool` 内部循环

![LlmRunnerTool 与 MemoryFsTool 内部循环](./assets/05-runner-loop.png)

```plantuml
@startuml
title LlmRunnerTool + MemoryFsTool 内部循环

start
:SDK tool_runner 发送 system + messages + tools;

while (模型返回 memory tool_use?) is (是)
  if (迭代次数 > max_iterations?) then (是)
    :抛出 RunnerBudgetExceededError;
    stop
  else (否)
    :分发到 MemoryFsTool;
    if (readonly=True 且 命令非 view?) then (是)
      :拦截，返回 tool_result(is_error=True);
    else (否)
      :调用 super() 执行 SDK 路径防护与 6 命令;
      if (命令执行成功?) then (是)
        if (属于写命令\ncreate/str_replace/insert/delete/rename?) then (是)
          :记录 FsChange(op, path, new_path) 到 changes;
        else (否)
        endif
        :返回 tool_result(成功内容);
      else (否)
        :返回 tool_result(is_error=True + 错误文本);
      endif
    endif
  endif
  :将 tool_result 追加到 messages 继续请求模型;
endwhile (否)

:收集最终文本与 token usage;
:返回 RunnerOutput;
stop
@enduml
```


---

## 四、顶层数据流图（PlantUML，自上而下）

![memlab 顶层数据流图](./assets/05-data-flow.png)

```plantuml
@startuml
title memlab 顶层数据流图（四层存储 + 编排层 + 账本）
top to bottom direction

actor "宿主" as Host

rectangle "facade 编排层" {
  component "MemoryFacade" as Facade
}

rectangle "facade/tools 适配层（唯一通道，只调接口）" {
  component "TranscriptTool" as TTool
  component "LlmRunnerTool\n(SDK tool_runner)" as RTool
  component "MemoryFsTool\n(继承 SDK MemoryTool)" as FsTool
  component "InjectionTool" as ITool
  component "RelationTool" as RelTool
  component "TraceTool" as TrTool
}

component "PromptCenter\n(prompts 纯函数库)" as Prompts

rectangle "四层记忆存储" {
  database "① transcript/\nSQLite 原始事件" as DB_T
  folder "② notes/\n/memories/notes/" as FS_N
  folder "③ representation/\n/memories/wiki/" as FS_W
  file "④ injection/\n/memories/index.md" as FS_I
}

database "relation/\n笔记/wiki <-> event_ids" as DB_Rel
file "trace/\nJSONL 结构化账本" as Trace

' 宿主 <-> 编排层（第一跳信封）
Host --> Facade : IngestEventReq / IngestNoteReq(含内联events)\nGetEventsReq / GetInjectionReq / RetrieveReq
Facade --> Host : IngestEventResp / IngestNoteResp\nGetEventsResp / GetInjectionResp / RetrieveResp

' 编排层 -> 纯函数库
Facade --> Prompts : 请求 WRITE / RETRIEVE 模板

' 编排层 -> 适配层
Facade --> TTool : TranscriptEvent[] / scope查询
Facade --> ITool : max_lines, max_bytes
Facade --> RTool : system_prompt + user_content + readonly
RTool --> Facade : RunnerOutput(文本 + usage + FsChange[])
Facade --> RelTool : FsChange[] + event_ids
Facade --> TrTool : TraceEntry(事件/用量/变更)

' Runner <-> MemoryFsTool
RTool <--> FsTool : tool_use(6命令) / tool_result

' 适配层 -> 各自存储模块接口
TTool <--> DB_T : 追加 / 去重 / 按范围读
FsTool <--> FS_N : 读/写笔记 (readonly拦截写)
FsTool <--> FS_W : 读/写 wiki 页 (readonly拦截写)
FsTool <--> FS_I : 读/写顶层索引 (Claude Code 方式)
ITool --> FS_I : 读取并截断 <=200行 / 25KB
RelTool <--> DB_Rel : link / rename / unlink
TrTool --> Trace : 追加 JSONL 账本

@enduml
```
