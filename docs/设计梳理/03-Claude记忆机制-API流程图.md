# Claude 记忆机制：API 流程图（未含 MS 等外部模块）

> 变更（相对 v3）：去掉“独立 agent”抽象。本质上是 **对外 API → 前置处理 → `tool_runner`(专属 Prompt + handler) → 后置收尾**；纯读写接口不走 `tool_runner`。
> 约定：流程图一律自上而下（`flowchart TD`），带 if / else 判断，不使用嵌套子图。
> 路线 B = memory tool（模型侧 6 命令）+ 继承 SDK `BetaLocalFilesystemMemoryTool`（同步/异步待定）+ SDK `tool_runner`；dreaming 自己实现。
> 宿主只做「存」和「取」；存笔记必须带对应 transcript，memlab 内部据此重建 笔记与 transcript 的关系。

---

## 一、总览：API 如何连接 tool_runner

```mermaid
flowchart TD
    A["宿主调用 memlab 对外 API"] --> B{"请求类型"}
    B -->|"存原始事件"| C["纯机械追加到 transcript 存储"]
    B -->|"取原始事件或索引"| D["纯机械读取存储或索引文件"]
    B -->|"存笔记"| E["前置: 校验并保存 transcript"]
    B -->|"按任务检索 待讨论"| F["前置: 组装任务描述"]
    B -->|"触发 Dream"| G["前置: 克隆 notes 为输出目录"]

    E --> R1["tool_runner: 写入 Prompt + 可写 handler"]
    F --> R2["tool_runner: 检索 Prompt + 只读 handler"]
    G --> R3["tool_runner: Dream Prompt + 可写 handler"]

    R1 --> P1["后置: 更新笔记与 transcript 关系索引"]
    R2 --> P2["后置: 返回选中笔记与理由"]
    R3 --> P3["后置: 更新关系索引并等待审阅"]

    C --> Z["返回结果给宿主"]
    D --> Z
    P1 --> Z
    P2 --> Z
    P3 --> Z
```

说明：
- 所谓“写入 agent / 检索 agent / dream agent”，在代码里就是给 `tool_runner` 传入**不同的 Prompt** 和**不同权限的 handler**。
- 存事件、取事件、取索引不涉及模型判断，不走 `tool_runner`。

---

## 二、存（原始事件 / 笔记）API 流程

```mermaid
flowchart TD
    A["收到存请求"] --> B{"存什么"}
    B -->|"原始事件"| C["追加写入 transcript 存储"]
    C --> Z["返回受理结果"]

    B -->|"笔记"| D{"是否带有对应 transcript"}
    D -->|"否"| E["直接拒绝: 缺少 transcript"]
    D -->|"是"| F{"transcript 是否已存在"}
    F -->|"是"| G["复用已有 transcript"]
    F -->|"否"| H["写入 transcript 存储"]

    G --> I["组装输入: 笔记内容 + transcript"]
    H --> I
    I --> J["调用 tool_runner: 写入 Prompt + 可写 handler"]
    J --> K["模型在循环内 view 目录并决定 create 或 str_replace 等"]
    K --> L["后置: 写入关系索引 笔记对应 transcript"]
    L --> Z
```

---

## 三、取（原始事件 / 记忆）API 流程

```mermaid
flowchart TD
    A["收到取请求"] --> B{"取什么"}
    B -->|"原始事件"| C["按范围查询 transcript 存储"]
    C --> Z["返回给宿主"]

    B -->|"记忆"| D{"取回方式 待讨论"}
    D -->|"仅取索引"| E{"索引是否超过 200 行或 25KB"}
    E -->|"是"| F["截取前 200 行或 25KB"]
    E -->|"否"| G["取完整索引"]
    F --> Z
    G --> Z

    D -->|"按任务检索"| H["调用 tool_runner: 检索 Prompt + 只读 handler"]
    H --> I["模型先 view 索引再 view 相关笔记"]
    I --> J["返回选中笔记正文与理由"]
    J --> Z
```

---

## 四、Dream API 流程（离线整理）

Dream 的完整流程与触发点已独立拆出，见 [04-Dream机制与触发点.md](./04-Dream机制与触发点.md)。

---

## 五、tool_runner 与 handler 内部循环（通用底座）

三个走模型的 API 都复用这同一个循环机制，区别只在传入的 `system`（Prompt）和 `handler` 权限：

```mermaid
flowchart TD
    A["tool_runner 发送 system + messages + tools 给模型"] --> B{"是否达到 max_iterations"}
    B -->|"是"| C["强制终止并抛出或返回超时状态"]
    B -->|"否"| D{"模型是否发出 memory tool_use"}
    D -->|"否"| E["循环结束 tool_runner 返回最终结果"]
    D -->|"是"| F["调用继承了 BetaLocalFilesystemMemoryTool 的 handler"]

    F --> G{"是否为只读模式 且 命令非 view"}
    G -->|"是"| H["拦截并返回错误: is_error=true"]
    G -->|"否"| I{"路径是否在 memories 根目录内"}
    I -->|"否"| H
    I -->|"是"| J{"分发 6 个命令"}

    J -->|"view"| K{"目标是否存在"}
    K -->|"否"| H
    K -->|"是"| K1["目录列2层带大小 / 文件带行号 超16000字截断"]

    J -->|"create"| L{"文件是否已存在"}
    L -->|"是"| H
    L -->|"否"| L1["创建新文件"]

    J -->|"str_replace"| M{"old_str 是否唯一匹配"}
    M -->|"找不到或多处"| H
    M -->|"唯一"| M1["执行替换"]

    J -->|"insert"| N{"insert_line 是否在有效范围"}
    N -->|"否"| H
    N -->|"是"| N1["插入文本"]

    J -->|"delete"| O{"目标是否为根目录"}
    O -->|"是"| H
    O -->|"否"| O1["删除文件或递归删目录"]

    J -->|"rename"| P{"目标已存在 或 源为根目录"}
    P -->|"是"| H
    P -->|"否"| P1["重命名或移动"]

    H --> Q["打包为 tool_result 追加到 messages"]
    K1 --> Q
    L1 --> Q
    M1 --> Q
    N1 --> Q
    O1 --> Q
    P1 --> Q
    Q --> A
```

---

## 六、整体闭环

```mermaid
flowchart TD
    A["宿主会话 N"] --> B{"宿主调用 memlab 存"}
    B -->|"事件"| C["追加到 transcript 存储"]
    B -->|"笔记加 transcript"| D["写入 Prompt + runner 落盘并建关系"]

    C --> E{"是否触发 Dream"}
    D --> E
    E -->|"否"| F["维持当前 notes 与索引"]
    E -->|"是"| G["Dream Prompt + runner 整理出新目录"]
    G --> H{"是否采用新版本"}
    H -->|"否"| F
    H -->|"是"| I["切换为新版 notes、wiki、关系与索引"]

    F --> J["宿主会话 N+1 调用 memlab 取"]
    I --> J
    J --> K["获得索引或检索后的笔记"]
    K --> A
```

---

## 七、待讨论汇总（按依赖顺序）

1. **SDK 同步 vs 异步**：选 `BetaLocalFilesystemMemoryTool` 还是 `BetaAsyncLocalFilesystemMemoryTool`（决定 API 接口是同步还是 `async`）。
2. **「带上 transcript」的接口形态**：存笔记时 transcript 是内联传内容，还是传已上报的事件 ID；transcript 如何去重。
3. **「取记忆」的形态**：只返回注入层索引、只走检索 runner、还是两者都提供。
4. **关系索引的落盘与更新时机**：存在哪里（SQLite / JSON），是在 `tool_runner` 结束后统一扫描变更更新，还是在 `handler` 每次写文件时记录。
5. **版本与输出切换机制**：Dream 的“克隆并切换”用普通目录副本、还是 git 分支/软链，以及是否保留历史版本。
6. **三个专属 Prompt 的具体内容**（写入 Prompt、检索 Prompt、Dream Prompt）以及索引由谁生成（模型维护 vs 代码生成）。
7. **Dream 触发方式与审阅机制**。
