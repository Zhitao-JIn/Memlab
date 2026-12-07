# API 机制：架构、类图、流程图与数据流图（对齐 ai-coding-paradigm）

> 范围：同步版 API 机制（存事件、存笔记+内联 transcript、取事件、取顶层注入、按任务检索），暂不含 MS 与 Dream 实现。
> 遵循：`ai-coding-paradigm` v12（总分模式、模块间零相互依赖、schema 按产出地归档、显式 `prompts/` 中心、唯一装配点、PlantUML 交付顶层流程图与数据流图）。

---

## 一、研究文四层与 memlab 模块映射

| 研究文层级 | memlab 模块 | 物理载体 | 职责边界 |
| :--- | :--- | :--- | :--- |
| **1. Transcripts** | `transcript/` | SQLite | 原始事件日志，只追加、按 `event_id` 幂等，永不修改 |
| **2. Memory Notes** | `notes/` | `/memories/notes/` | 写入流程沉淀的笔记（事实、规则、局部经验） |
| **3. Representations（表示层）** | `representation/` | `/memories/wiki/` | 按主题聚合、带跨页互链的 wiki 结构化页面 |
| **4. Injected Context（顶层）** | `injection/` | `/memories/index.md` | 体积受限（≤200 行 / 25KB）、每会话开头加载的精简地图 |
| **辅助：关系索引** | `relation/` | SQLite / JSON | 记录 `note / wiki ↔ transcript_ids` 溯源关系 |
| **辅助：Prompt 中心** | `prompts/` | 纯函数库 | 集中管理写入 / 检索 Prompt 模板与变量注入 |
| **辅助：可观测账本** | `trace/` | JSONL | 追加写结构化账本（事件写入、模型用量、文件变更） |

---

## 二、类图（总分架构 + 依赖注入 + Tool 只调接口）

> 约束：每个被 `facade/tools/` 使用的模块都提供独立的 `Protocol` 接口（位于各自 `interface/` 子包），所有 Tool 构造函数只依赖接口、不接触具体实现类；具体实现只在 `assembly.py` 注入。

```mermaid
classDiagram
    class MemoryFacade {
        <<facade 编排层入口>>
        -TranscriptTool transcript_tool
        -InjectionTool injection_tool
        -RelationTool relation_tool
        -LlmRunnerTool llm_runner_tool
        -TraceTool trace_tool
        +ingest_event(req) IngestEventResp
        +ingest_note(req) IngestNoteResp
        +get_events(req) GetEventsResp
        +get_injection(req) GetInjectionResp
        +retrieve(req) RetrieveResp
    }

    class TranscriptTool {
        <<facade/tools>>
        -TranscriptStoreProtocol store
        +append(event) bool
        +append_batch(events) list~str~
        +list_by_scope(scope, limit) list~TranscriptEvent~
    }

    class MemoryFsTool {
        <<facade/tools>>
        -NotesRuleProtocol notes_rule
        -WikiRuleProtocol wiki_rule
        -bool readonly
        -list~FsChange~ changes
        +create(command)
        +str_replace(command)
        +insert(command)
        +delete(command)
        +rename(command)
        +pop_changes() list~FsChange~
    }

    class InjectionTool {
        <<facade/tools>>
        -InjectionStoreProtocol store
        +read_top_index(max_lines, max_bytes) InjectionView
    }

    class RelationTool {
        <<facade/tools>>
        -RelationStoreProtocol store
        +apply_changes(changes, transcript_ids)
    }

    class LlmRunnerTool {
        <<facade/tools>>
        -LlmRunnerProtocol runner
        -NotesRuleProtocol notes_rule
        -WikiRuleProtocol wiki_rule
        -Path memory_root
        +run(system_prompt, user_content, readonly) RunnerOutput
    }

    class TraceTool {
        <<facade/tools>>
        -TraceLedgerProtocol ledger
        +record(entry)
    }

    class BetaLocalFilesystemMemoryTool {
        <<Anthropic SDK>>
        +view / create / str_replace / insert / delete / rename()
    }

    class TranscriptStoreProtocol {
        <<interface>>
        +append(event) bool
        +append_batch(events) list~str~
        +list_by_scope(scope, limit) list~TranscriptEvent~
    }
    class SqliteTranscriptStore {
        <<transcript 实现>>
    }

    class NotesRuleProtocol {
        <<interface>>
        +owns_path(path) bool
        +validate_write(path, content)
    }
    class LocalNotesRule {
        <<notes 实现>>
    }

    class WikiRuleProtocol {
        <<interface>>
        +owns_path(path) bool
        +validate_write(path, content)
        +extract_links(content) list~str~
    }
    class LocalWikiRule {
        <<representation 实现>>
    }

    class InjectionStoreProtocol {
        <<interface>>
        +read_top_index(max_lines, max_bytes) InjectionView
    }
    class LocalInjectionStore {
        <<injection 实现>>
    }

    class RelationStoreProtocol {
        <<interface>>
        +link(path, event_ids)
        +rename_path(old_path, new_path)
        +unlink_path(path)
        +get_transcript_ids(path) list~str~
    }
    class SqliteRelationStore {
        <<relation 实现>>
    }

    class LlmRunnerProtocol {
        <<interface>>
        +run(system_prompt, user_content, fs_tool) RunnerOutput
    }
    class AnthropicToolRunner {
        <<llm 真实实现>>
    }
    class FakeLlmRunner {
        <<llm 测试实现>>
    }

    class TraceLedgerProtocol {
        <<interface>>
        +append(entry)
    }
    class JsonlTraceLedger {
        <<trace 实现>>
    }

    class PromptCenter {
        <<prompts 纯函数库>>
        +render_write_prompt() str
        +render_retrieve_prompt() str
    }

    MemoryFacade --> TranscriptTool
    MemoryFacade --> InjectionTool
    MemoryFacade --> RelationTool
    MemoryFacade --> LlmRunnerTool
    MemoryFacade --> TraceTool
    MemoryFacade ..> PromptCenter : 读取模板

    BetaLocalFilesystemMemoryTool <|-- MemoryFsTool : 继承
    LlmRunnerTool ..> MemoryFsTool : 按请求内部创建并收回 changes

    TranscriptTool --> TranscriptStoreProtocol : 只调接口
    MemoryFsTool --> NotesRuleProtocol : 只调接口
    MemoryFsTool --> WikiRuleProtocol : 只调接口
    InjectionTool --> InjectionStoreProtocol : 只调接口
    RelationTool --> RelationStoreProtocol : 只调接口
    LlmRunnerTool --> LlmRunnerProtocol : 只调接口
    TraceTool --> TraceLedgerProtocol : 只调接口

    TranscriptStoreProtocol <|.. SqliteTranscriptStore : 实现
    NotesRuleProtocol <|.. LocalNotesRule : 实现
    WikiRuleProtocol <|.. LocalWikiRule : 实现
    InjectionStoreProtocol <|.. LocalInjectionStore : 实现
    RelationStoreProtocol <|.. SqliteRelationStore : 实现
    LlmRunnerProtocol <|.. AnthropicToolRunner : 实现
    LlmRunnerProtocol <|.. FakeLlmRunner : 实现
    TraceLedgerProtocol <|.. JsonlTraceLedger : 实现
```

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

---

## 五、目录结构规划（同构：每个被调模块分离 `interface/` 与具体实现）

```text
memlab/
├── pyproject.toml
├── docs/
│   ├── 引用/
│   └── 设计梳理/
└── src/memlab/
    ├── assembly.py          # 唯一装配点（注入具体实现，其余代码零耦合）
    ├── errors.py            # 共享错误基类
    ├── prompts/             # 显式 Prompt 管理中心（纯函数库）
    ├── llm/                 # interface/(LlmRunnerProtocol) + AnthropicToolRunner / FakeLlmRunner
    ├── trace/               # interface/(TraceLedgerProtocol) + schema/ + JsonlTraceLedger
    ├── transcript/          # ① interface/(TranscriptStoreProtocol) + schema/ + SqliteTranscriptStore
    ├── notes/               # ② interface/(NotesRuleProtocol) + schema/ + LocalNotesRule
    ├── representation/      # ③ interface/(WikiRuleProtocol) + schema/ + LocalWikiRule
    ├── injection/           # ④ interface/(InjectionStoreProtocol) + schema/ + LocalInjectionStore
    ├── relation/            # interface/(RelationStoreProtocol) + schema/ + SqliteRelationStore
    └── facade/              # MemoryFacade + 第一跳信封(schemas/) + tools/(只调上述 interface/)
```

---

## 六、已确认决策

1. **顶层 `index.md` 的更新归属**：**Claude Code 方式**——由写入 Prompt 指导模型同步更新 `index.md`，读取侧由 `InjectionStore` 强制截断 ≤200 行 / 25KB。
2. **Trace 落点**：**事件写入、模型调用（含 token 用量）、文件变更** 3 处追加落盘 JSONL。
3. **接口隔离**：每个被 Tool 使用的模块均定义独立 `Protocol`（位于 `interface/`），Tool 只依赖并调用接口。
4. **同步模型 & 传参**：同步版实现；`ingest_note` 仅支持内联事件列表。
