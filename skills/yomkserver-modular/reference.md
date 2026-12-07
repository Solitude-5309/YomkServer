# YomkServer API 参考

## 链式域入口（七个）

框架全部操作经七个链式域入口暴露，累积方法（`url/msg/srv/key/loop/fn_name/tag/dir` 等）前置、任意顺序组合，终结动作（`request/create/set/start/call/remove/loggers/info` 等）一律无参（唯一例外：log 域六级发射终端接收可变参数包）：

| 入口 | 模块 | 职责 |
|------|------|------|
| `yomk::server()` | YomkServer | 请求通信、服务器生命周期、服务管理 |
| `yomk::srv_info()` | YomkServerInfo | 拓扑内省：服务清单 / 函数清单 / 单函数元信息 / 全量拓扑 |
| `yomk::log()` | YomkLogger | 日志发射（六级 × 模板参数包） |
| `yomk::log_mgr()` | YomkLogger | 日志管理：门控 / 代理 / 位置前缀 / 文件日志器生命周期 / 内省 |
| `yomk::ctx()` | YomkContext | 跨服务强类型键值存储 + Checker/Monitor |
| `yomk::event_loop()` | YomkEventLoop | 具名单线程 FIFO 事件循环 |
| `yomk::fn_pool()` | YomkFunctionPool | 动态函数池（注册 / 调用 / 热替换） |

**术语口径（全文唯一权威出处）**：**模块** = 六个功能组件（YomkServer / YomkServerInfo / YomkLogger / YomkContext / YomkEventLoop / YomkFunctionPool，对应 `<yomk/>` 下六个 Api 头）；**入口** = 七个链式域入口函数（上表；log 模块拆 `log()` 发射与 `log_mgr()` 管理两个入口）。全文统一口径为「**六模块七入口**」。

**builder 通用规则（必须遵守）**：

- builder 按值传递，链式表达式须**单表达式内联**使用，接收变量一律 `auto` 或不接收，**任何域的 builder 都不要存变量跨语句缓存复用**：
  - server / ctx 域 builder 内部持 `string_view`（引用调用方字符串）：链式表达式结束后原字符串若为临时量即悬垂，缓存复用必然悬垂引用（各 Api 头 `@warning` 注释即此规则）。
  - event_loop / fn_pool / srv_info 域 builder 累积字段持拷贝（内部 `std::string`），无悬垂风险，但缓存复用会累积脏状态，同样禁止。
  - log 域 `log()` 的位置前缀（默认仅行号 `[N]`）在**调用行**经默认实参捕获：缓存 builder 复用会让位置前缀错指首次调用行。
- 按模块头导入（无伞形聚合头）：`<yomk/server/YomkServerApi.h>`、`YomkServerInfoApi.h`、`YomkLoggerApi.h`、`YomkContextApi.h`、`YomkEventLoopApi.h`、`YomkFunctionPoolApi.h`；自定义消息包含 `<yomk/msg/YomkMsg.h>` 使用 `YOMK_DEFINE_MSG` 与 `yomk::msgs::unpack`，标准类型见 `<yomk/msg/YomkStdMsg.h>`，核心载荷消息见 `<yomk/server/YomkServerMsg.h>`，模块专属消息/载荷见 `<yomk/{ctx,event_loop,fn_pool,log,srv_info}/Yomk{Module}Msg.h>` / `Yomk{Module}Payload.h`（对应 `*Api.h` 已按需包含）；`YOMK_DEFINE_MSG` 生成类型位于 `yomk::msgs` 命名空间。

## 状态码约定

| 状态 | 值 | 语义 |
|------|----|------|
| `ResStatus::Succeeded` | 0 | 调用成功 |
| `ResStatus::Failed` | 1 | not-found / 目标不存在 / 被拒绝 / 条件不满足 |
| `ResStatus::Invalid` | -1 | 入参非法（空名等）或服务器未初始化 |

未初始化守卫（全框架统一约定）：

| 入口形态 | 返回体系 | 未初始化行为 |
|---|---|---|
| request / status / 各域写与内省终结 | `ResStatus` / `Response.status`（三态） | `ResStatus::Invalid` |
| create / add / remove（服务注册类终结） | 裸 `int`（0 成功 / -1 失败） | `-1` |
| `.async_cb()` 异步请求 | 无返回（结果经回调送达） | 静默丢弃，回调不触发 |
| `ctx().msg<T>().get()` 类型化读 | `shared_ptr<const T>` | 原样返回调用方默认值 |
| `.version()` / `.instance()` / `.shutdown()` | 各自类型 | 免初始化安全 |

两套返回体系并行，按终结方法声明的返回类型区分：域终结类返回 `ResStatus`/`Response`（三态），服务注册类（`create`/`add`/`remove`）返回裸 `int`（0/-1）。裸 `int` 的 `-1` 是独立失败值，与 `ResStatus::Invalid`（枚举值同为 -1）数值巧合但体系独立，不做换算、不混用比较。

均记录错误诊断日志，不抛异常。判断"目标是否存在"用 `Failed`，判断"参数是否合法"用 `Invalid`，不要混用。

## 并发语义总览

全部域入口可多线程并发调用，单例内部状态均有同步设施保护；builder 为栈上临时对象（单表达式内联使用，见 builder 通用规则），不得跨线程共享。

| 域 | 内部同步设施 | 多线程结论 |
|---|---|---|
| `server()` | 服务表 `shared_mutex`；异步任务池（mutex + worker 线程）；`init` 经 `call_once` 幂等 | 同步 `request()` 在**调用方线程**直调目标服务函数；`async_cb()` 任务在池线程执行、回调也在池线程送达（生命周期约束见 "installFunc / weakFunc"）；服务增删与请求并发安全 |
| `srv_info()` | 无自有状态，经 server 拓扑快照读取（server 侧共享锁） | 只读查询，任意线程并发安全 |
| `log()` / `log_mgr()` | console/file 日志器表各持 `shared_mutex`，代理回调独立加锁，级别开关 atomic；文件日志器写缓冲有内部锁 | 任意线程并发发射安全；文件日志器写盘串行化 |
| `ctx()` | 组表与键表 `shared_mutex`（读共享、写独占） | 多线程读写安全；**checker 回调在写锁内执行**——回调内重入 `set` 死锁（Context 域已述） |
| `event_loop()` | 每循环独立队列 mutex + 专属线程 | 同循环事件 FIFO 串行、不同循环并行；`post/stop/destroy` 可任意线程调用，回调与等待者约束见 EventLoop 域 |
| `fn_pool()` | 函数表 `shared_mutex` | `install/call` 多线程安全；`call` 阻塞执行于**调用方线程** |

跨域规则：

- 弱绑定判活：`weakFunc` 包装的回调经原子注销标志 + funcMap 锁判活，服务删除后并发到达的回调安全丢弃（不会悬垂 `this`）；`installFunc` 与请求并发安全（funcMap 内部有锁）
- `shutdown()` 假定主线程调用（拒新 → 排空 → join）；其余生命周期细节见 server 域生命周期表

## 核心类型

```cpp
using YomkMsgPtr = std::shared_ptr<YomkMsg>;              // 生产侧：自己构造并交出可变指针
using YomkConstMsgPtr = std::shared_ptr<const YomkMsg>;   // 消费侧：传输/存储/回调/返回值只读

// yomk::payload::Response —— 统一响应（三态状态码）
struct Response {
    ResStatus status;       // 本次请求的状态
    std::string msg;        // 对状态的说明（成功多为 "ok" 或描述文本，失败为契约消息；不携带返回数据）
    YomkConstMsgPtr data;   // 携带的返回数据（结构化消息包，只读）
};

using YomkServiceFunc  = std::function<yomk::payload::Response(YomkConstMsgPtr msg)>;
using YomkResponseFunc = std::function<void(yomk::payload::Response response)>;
```

字段口径固化：返回数据一律放 `data`，`msg` 仅作状态说明。**生产侧与消费侧分界线**：自己构造消息用 `YomkMsgPtr`（或 `MsgName::shared(...)`）；一旦交给框架，传输字段、存储字段、回调形参与返回值一律是 `YomkConstMsgPtr`。需要修改消息时用 `clone()` 拷出副本再提交（无原地修改存储对象的逃生口；副本隔离深度跟随载荷拷贝语义，指针成员需深拷贝见下「YOMK_DEFINE_MSG 与解包」）。

**内置数据结构**：

```cpp
namespace yomk {
    struct EventOpts {              // 事件投递用户输入面（内部执行单元 Event 另含 eventId/handler，见 src/event_loop/Event.h）
        std::string loopName; YomkConstMsgPtr msg;
        YomkServiceFunc handleFunc;     // 单次处理器，空则回落循环默认处理函数
        std::string tag;                // 用户事件标记，post 时可选，仅内省采样展示
        YomkResponseFunc onDoneFunc;    // 异步完成回调，可空；仅 post 生效，与 post_wait 互斥
    };
    // loggerName=日志器名（服务端按其选择/惰性创建）；tag=记录标签（随记录显示 [tag]）
    // LogLevel 为命名空间级 enum class（见 YomkLoggerPayload.h），非 LogOpts 内嵌枚举
    struct LogOpts { payload::LogLevel level; std::string content; std::string loggerName; std::string tag; };
    struct ContextOpts { std::string key; YomkConstMsgPtr value; std::string group = "main"; };  // group=key 所属组名（缺省 main）
    enum class CheckStatus{Accept, Reject};   // checker 门控结论（定义见 YomkContextPayload.h）
}
namespace yomk { struct FunctionEntryInfo {           // 功能函数元信息（内省用，定义见 YomkServerInfoPayload.h）
    std::string funcName;      // 路由名（/ 开头）
    std::string msgName;       // 期望消息类型名（声明处第三参 / msg_name()，可为空）
    std::string description;   // 函数说明（第四参 / description()，自由字符串，可为空）
}; }
```

**回调签名（Context / Logger）**：

```cpp
using YomkContextMonitorFunc  = std::function<void(const yomk::payload::ContextOpts& ctx)>;
using YomkContextCheckerFunc  = std::function<yomk::payload::CheckStatus(const yomk::payload::ContextOpts& ctx)>;
using YomkConsoleLogProxyFunc = std::function<bool(const yomk::payload::LogOpts& log)>;
```

## YOMK_DEFINE_MSG 与解包

```cpp
struct MyData { std::string field1; int field2; };   // 数据类先在命名空间外定义
YOMK_DEFINE_MSG(MyData, MyData, d);   // 生成 yomk::msgs::MyData / MyDataPtr，成员名约定 d
```

- `yomk::msgs::MyData::shared(args...)` — 类内静态工厂，转发构造参数 → `shared_ptr` 消息包。
  **注意**：模板形参 `A&&...` 无法从花括号初始化列表推导，传聚合对象须带类型：`MyData::shared(MyData{"a", 1})`、`Int32Array::shared(std::vector<std::int32_t>{1,2,3})`。
- `yomk::msgs::MyData::shared(std::move(data))` — 右值重载移动入包，大对象免拷贝。
- `msg->clone()` — `make_shared<MsgName>(*this)` 按拷贝构造整条重建（返回只读 `YomkConstMsgPtr`），**不调用载荷上任何名为 clone() 的成员函数**；隔离深度跟随载荷拷贝构造：值成员（标量/string/vector）天然隔离，裸指针/句柄成员浅拷贝共享底层。指针成员需深拷贝时在载荷上写拷贝构造/拷贝赋值（Rule of Three，保留默认构造——宏里 `DataType VarName{};` 是值初始化），clone/ContextOpts 入库/get_copy 随之自动加深；明确不许拷贝就 `= delete` 载荷拷贝构造，宏内 `static_assert(is_copy_constructible)` 即时报错。`void*` 无法深拷贝（无类型/长度信息），需深拷贝用类型化指针+长度或值类型成员。
- `yomk::msgs::unpack<yomk::msgs::MyData>(msg)` — 按运行期类型名解包，返回 `UnpackResult<MyData>`；msg 为空或类型不匹配时结果判假、`error()` 给出标准文案 `"msg is not <期望>, got '<实际>'"`（内部判空取实际类型，空包报 `"null"`），不抛异常。
- 结果对象用法：`if (!x)` 语境化判假（`explicit operator bool`，不与 `nullptr` 比较）、`x->字段` / `*x` / `x.msg()` 取成功解出的消息；失败分支统一写 `return {yomk::payload::ResStatus::Failed, x.error()};`，不手拼字符串。
- 运行期类型名 `kTypeName` 为全限定名（根级 `"yomk::msgs::MsgName"`、NS 形式 `"yomk::msgs::NS::MsgName"`），恒等于 C++ 全限定名：
  - **类型身份唯一权威常量**：基类纯虚 `typeName()` 直接返回它，`std::string_view` 零分配且不可伪造，是运行期反查实际类型的唯一入口；判空与自有 `std::string` 拼接由调用方负责。
  - **唯一权威出处**：各处声明的"期望消息类型名"（`installFunc` 第三参、`fn_pool().msg_name()`、`event_loop().msg_name()`）一律引用 `T::kTypeName`、禁止手写字符串；仅作内省元数据、不拦截调用。

**内置标准类型**（成员名均为 `d`，共 30 种）：`Bool`、`Char`、`UChar`、`Byte`、`Int8`、`Uint8`、`Int16`、`Uint16`、`Int32`、`Uint32`、`Int64`、`Uint64`、`Float32`、`Float64`、`String` 及对应 `XxxArray`（如 `StringArray`、`Int32Array`）。

## installFunc / weakFunc

```cpp
installFunc("/x", &C::m)                         // 成员函数直装本服务 funcMap（内部自动 weakFunc 包装）
installFunc("/x", &C::m, yomk::msgs::MsgName::kTypeName)              // 第三参：期望消息类型名（引用 T::kTypeName 禁手写，仅内省元数据）
installFunc("/x", &C::m, yomk::msgs::MsgName::kTypeName, "Description")  // 第四参：语义描述（惯例见下）
installFunc("/x", &C::m, "", "Description")      // 无期望类型但有描述：第三参显式传 "" 占位（C++ 不支持跳参）
weakFunc(&Class::Method)                         // 弱绑定成员函数（不装 funcMap），注册到外部子系统必用
```

第三/四参均有默认值 `""`：**省略第三参与传 `""` 完全等价**（同一形参的默认值，无语义差异）；需要第四参描述而无期望类型时，第三参必须显式写 `""` 占位（示例0 的 `/load` `/reload` `/version` 端点即此形态）。

**第四参语义描述惯例**（非强制约束，语义澄清，越清晰越好）：描述常量与 URL 常量同置各域 `XxxUrl.h`（URL 常量集中在前、语义描述常量集中在后按序一一对应，命名对称 `<常量名>` 与 `<常量名>Desc`，如 `kCtxCreate` / `kCtxCreateDesc`；URL 常量为 `k` + 域 + 端点，描述常量 `inline constexpr const char*`），installFunc 第四参仅引用常量，安装表一行一端点。一律多行 `R"(...)"` 块，固定五章节且顺序不变：`# Overview`（做什么、语义边界）、`# Inputs`（载荷字段与前置参数）、`# Outputs`（status/msg/data 与回调载荷）、`# Behavior`（同步/异步、阻塞语义、副作用、线程上下文）、`# Notes`（约束、前置条件、线程安全、生命周期陷阱、失败归因）；某章节无内容时保留标题、正文留空。文案必须与实现相符（依据处理函数真实分支写，不确定的分支不写）；失败按三态归因写在 Notes（Invalid=入参非法，Failed=业务未命中/冲突）。框架全部内置端点已按此填写，见 `src/` 各文件描述常量块与 `docs/YomkServer.md`「内省描述惯例」。

弱绑定判活：回调触发时先 `weak_ptr.lock()`，服务已删除则安全丢弃，不会悬垂 `this`。同一 `weakFunc` 是泛型模板，按调用处目标 `std::function` 类型自动适配全部回调签名，丢弃行为按返回类型（所有丢弃分支统一前置记录错误日志 "service has been deleted or unregistered, callback ignored"）：功能函数/FunctionPool/EventLoop（`Response(YomkConstMsgPtr)` → `Failed`）、异步响应（`void(Response)` → 丢弃）、checker（`CheckStatus(const ContextOpts&)` → 放行 `Accept`）、void monitor（→ 丢弃）。其他返回类型 → `Ret{}` 默认值。构造期绑定（init 之前）永久无效。

`YomkService` 还提供便捷成员：`invoke(funcName, msg)`（不经 URL 路由直调本服务函数）、`request(url, msg)` / `asyncRequest(url, msg, cb)`（转调 server 域链），以及 `funcInfos()` 本服务元信息。

## 服务器域（yomk::server()）

### 请求与响应

| 链 | 终结与返回 |
|---|---|
| `.url(u).msg(msg)` | `.request()` → `Response` 阻塞至服务应答；`.status()` → 三态 `ResStatus`（失败细节进诊断日志） |
| `.url(u).async_cb(cb)` | 切入异步分面，`.msg(msg)`（可在 `.async_cb()` 前或后）后 `.request()` → `void`：投递到内置线程池立即返回，结果经 `cb` 送达；`cb` 传 `nullptr` 仅投递不取回 |

`.msg(msg)` 可省略 = 空消息。

### 生命周期与服务管理

| 链 | 终结与返回 |
|---|---|
| `.async_thread(n)` | `.init()`：初始化单例并自动启动内置服务（Logger/Context/EventLoop/FunctionPool/ServerInfo）；`n` 异步线程池大小（省略 = 0 自动检测），仅首次生效；进程内幂等（call_once），挂 atexit 兜底销毁 |
| — | `.version()` 版本字符串（各域入口 `srv_info()/log_mgr()/ctx()/event_loop()/fn_pool()` 同样提供 `.version()` 模块版本终结，编译期常量直返）/ `.instance()` `shared_ptr<YomkServer>` 快照（未初始化 `nullptr`）/ `.shutdown()` 优雅关闭（未初始化空转）——三者免初始化安全 |
| `.srv<T>(name)` | `.create()` → `int`：创建并注册 `YomkService` 派生服务；`name` 省略沿用 T 构造默认名；0 成功，-1 失败（未初始化 / 未先调 `srv<T>` / `T::init()` 非 0 自动回滚） |
| `.srv_name(n).srv_ptr(s)` | `.add()` → `int`：注册已有实例，所有权移交框架；累积非空 `srv_name` 时注册前先改名；同名替换 = 旧服务置注销标志 + deinit 后安装新服务；builder 层守卫拒绝（未初始化 / `srv_ptr` 为空）时指针仍归调用方，`T::init()` 非 0 则框架回滚并销毁实例 |
| `.srv_name(n)` | `.remove()` → `int`：按名注销并释放所有权；-1 = 不存在 / 名称为空 / 未初始化 |
| `.boot(cfg)` | `.run()` → `int`：先 init 再按 before → start → after 执行 `YomkBoot` 编排；`cfg` 为 `std::unique_ptr<YomkBoot>`，所有权移交 `run`；任一阶段非 0 立即中止并传播；`boot` 省略 = 仅 init 返回 0 |

`shutdown()`：拒新 → 排空 → join 异步请求池，再清空服务表逐个 `deinit`；幂等，假定主线程；**关闭后不支持二次 init**。`deinit()` 四触发时机：`remove()` 单删、`shutdown()` 全关、`add()` 同名替换、进程退出 atexit 兜底。

### 拓扑内省（读终结，返回 `Response`）

`.services()` 服务名清单（StringArray）/ `.srv_name(n).functions()` 指定服务函数清单（FunctionEntryInfoList）/ `.fn_url(u).info()` 单函数元信息（FunctionEntryInfo）/ `.all()` 全量拓扑（ServiceInfoList：`serviceName` + `funcs`）。服务不存在时 `functions()` 为空清单。

## Context 域（yomk::ctx()）

| 场景 | 链 | 终结与返回 |
|---|---|---|
| 创建 | `.key(k).group(g).value(msg)` | `.create()` → `ResStatus`（g 省略 = 缺省组 `"main"`） |
| 整体替换 | `.key(k).group(g).value(msg)` | `.set()` → `ResStatus` |
| 类型化读 | `.key(k).group(g).msg<T>()` | `.with_default(d).get()` → `shared_ptr<const T>`（零拷贝只读快照）；`.with_default` 可省略 = 未命中回退 `nullptr` |
| 读-改-写 | `.key(k).group(g).msg<T>()` | `.get_copy()` → `shared_ptr<T>` 独立副本，改完经 `.value(copy).set()` 提交 |
| 销毁键 | `.key(k).group(g)` | `.destroy()` → `ResStatus` |
| 键级校验门控 | `.key(k).group(g).checker_fn(fn)` | `.apply()` → `ResStatus` |
| 键级变更监听 | `.key(k).group(g).monitor_fn(fn).queued(on)` | `.apply()` → `ResStatus`；`.queued(on)` 可省略 = 同步 |
| 组级开关 | `.group(g).checker()` / `.monitor()` | `.enable()` / `.disable()` → `ResStatus`（**建组默认关**，须显式开启；回调保留不删除） |
| 内省 | `.group(g)` / `.key(k).group(g)` / — | `.keys()` 组内键名 / `.info()` 单键元信息 / `.groups()` 全部组名 / `.all()` 跨组聚合（含组级 checker/monitor 开关状态），均 → `Response` |

- 键级回调（`checker_fn`/`monitor_fn`）只能注册到**已存在**的键（否则 `Failed` "context key '{k}' does not exist"），即先 `create()` 再注册；monitors 为追加式（可注册多个）。
- Checker 生效条件：组开关 ON **且**该键已注册 checker；门控在写锁内执行，**回调内重入 set 会死锁**。Reject 拦截 set（`Failed` "set context key '{k}' rejected by checker"），monitor 不触发。
- Monitor 仅通知"发生了一次 set"并回传该次键值快照（不保证实时，留存请拷贝；需最新值回调内重读 `get()`）；`.queued(true)` 经该组单线程池按 set 提交序保序送达；同步形态锁外即时执行、并发下不保证跨线程序、回调内重入 set 会递归。
- 组名约定：`.group()` 省略即 `"main"`；空组名 `Invalid` "group name is empty"；非 main 组首次寻址惰性自动创建，组名唯一、**不支持销毁组**，异步监控池每组自持。
- 写路径失败契约：空键名 `Invalid` "context key is empty"（set 路径 detail 为 "set context key is empty"）；create 值空 `Invalid` "create context key '{k}' failed: value is empty"、键已存在 `Failed` "context key '{k}' already exists"；set 键不存在 `Failed` "context key '{k}' does not exist"、类型不符 `Failed` "context type not match: ..."。入参非法（空名/空值）一律 `Invalid`，运行期状态冲突（已存在/不存在）用 `Failed`。
- `get()` 返回 `shared_ptr<const T>`：编译期即无法原地修改；需要修改走 `get_copy()` 拿独立副本，改完 `.value(copy).set()` 提交。写入侧 `create/set` 内部 `clone()` 入表，提交后改写原句柄不影响存储，checker/monitor 拿到的 `ctx.value` 也是同一入库快照。类型化读按 `kTypeName` 运行期比对（`unpack`），`T` 须为 `YomkMsg` 派生。

## EventLoop 域（yomk::event_loop()）

| 场景 | 链 | 终结与返回 |
|---|---|---|
| 启动 | `.loop(name).handle_fn(fn).msg_name(m)` | `.start()` → `ResStatus`；`handle_fn` 为循环默认处理函数（未带一次性处理器时实际回落执行）、`msg_name` 期望类型名（仅内省元数据），两者均可省略 |
| 停止 | `.loop(name)` | `.stop()` → `ResStatus`（停线程**保留队列**） |
| 销毁 | `.loop(name)` | `.destroy()` → `ResStatus`（停线程 + 清空队列 + 移出循环表，不可续跑） |
| 非阻塞投递 | `.msg(data).loop(name).handle_fn(fn).tag(t)` | `.post()` → `ResStatus`（仅入队结果）；`handle_fn`/`tag` 可省略 |
| 异步取结果 | 同上 + `.on_done(cb)` | `.post()` → `ResStatus`；事件执行完毕回调一次，参数即处理函数的 `Response`（回调在循环线程执行，约束见下表） |
| 阻塞投递 | 同上 | `.post_wait()` → `Response`（阻塞等待执行完成，**返回值即处理函数的执行结果**；与 `.on_done()` 互斥） |
| 内省 | `.loop(name).tag_count(n)` / — | `.info()` 单循环状态 + 队列头 n 条 tag 采样（n 省略 = 3）/ `.loops()` 循环名清单 / `.all()` 全量，均 → `Response` |

- **同名 `start()` 不重建**：复用既有实例并触发启动（停止后续跑），本次累积的 `handle_fn`/`msg_name` 不生效；仅新循环名创建并绑定默认处理函数。
- 投递事件未带 `handle_fn` 时回落循环默认处理函数；两者皆空则以 `Failed` "event has no handler bound" 终结（`.on_done()` / `post_wait()` 都能收到）。
- 失败契约：循环不存在 `Failed` "event loop '{n}' does not exist"；已停止未销毁时投递 `Failed` "event loop '{n}' not running, post rejected"（post_wait 同款 "...post wait rejected"）；`destroy()` 丢弃在队事件时等待者 / 回调收到 `Failed` "event loop destroyed, pending event discarded"。
- 处理函数抛出的异常由框架收敛为 `Failed` "event handler threw: <what>"（记错误日志），循环继续存活、后续事件照常执行。
- `EventLoopEntryInfo`：`loopName/running/pendingCount/hasDefaultHandleFunc/msgName/nextTags`。

**`.on_done(cb)` 四条硬约束（必须遵守）**：

| 约束 | 违反后果 |
|---|---|
| 回调在事件循环的 worker 线程执行：只做轻量处理，不得阻塞，不得在回调内对同一循环 `post_wait()`/`stop()`/`destroy()` | 阻塞即堵住整条队列；worker 线程内自等待由框架检测并降级为就地执行 |
| 回调不得抛异常（框架 try/catch 记日志，用户仍须自约） | 异常被吞只留日志，业务错误被掩盖 |
| 捕获对象生命周期须覆盖执行：成员函数用 `weakFunc`，对象用 `weak_ptr` / 值捕获 | 悬垂引用（未定义行为） |
| 不得与 `post_wait()` 同时使用 | `post_wait()` 返回 `Invalid` "post_wait() takes no on_done(), read the returned Response"，不发请求 |

## FunctionPool 域（yomk::fn_pool()）

| 场景 | 链 | 终结与返回 |
|---|---|---|
| 注册 | `.fn_name(name).fn(f).msg_name(m).description(d)` | `.install()` → `ResStatus`；`msg_name/description` 可省略；**同名重复 install 即运行时热替换**（返回 `Succeeded`，无需先注销） |
| 注销 | `.fn_name(name)` | `.uninstall()` → `ResStatus`（名字不存在 `Failed`） |
| 调用 | `.fn_name(name).msg(msg)` | `.call()` → `Response`（即函数返回值，`data` 携带结果；**阻塞**；msg 省略 = 空消息；名字不存在 `Failed`） |
| 内省 | `.fn_name(name)` / — | `.info()` / `.fn_names()` / `.all()`，均 → `Response` |

## Logger 域

### 发射链（yomk::log()）

| 链 | 行为 |
|---|---|
| `.info(args...)`（六级：`trace/debug/info/warn/error/fatal`） | 主控制台输出，tag 缺省 `"main"`（tag 即控制台日志器名，首次使用惰性创建）；参数包逐个追加无上限，`bool` 输出 `true/false`；终结返回 `ResStatus` |
| `.tag(t).info(args...)` | 指定 tag |
| `.to_file(name).info(args...)` | 写入具名**文件**日志器；`.tag(t)` 可叠加；未知名 `Failed` 不惰性创建——文件日志器须先经 `log_mgr().dir().file().create()` |

输出行格式：`[YYYY-MM-DD HH:MM:SS.mmm] [级别] [tag] [位置前缀] 内容`，级别定宽 5（`[INFO ]`），位置前缀默认仅行号 `[N]`。发射同步阻塞（经请求域投递至内置 Logger 服务）。

### 管理链（yomk::log_mgr()）

| 场景 | 链 |
|---|---|
| 级别门控 | `.console(name).level(lv).enable()/.disable()`、`.file(name).level(lv).enable()/.disable()`——`name` 省略 = 全局主闸，具名 = 仅该日志器（未命中 `Failed` 不惰性创建）；`.level()` 缺省 `Info`；控制台/文件两套完全独立，两级 AND |
| 代理拦截 | `.console().proxy(fn).apply()` / `.file().proxy(fn).apply()`——回调收 `const LogOpts&`，`false` 消费该条（不输出/不落盘）、`true` 穿透默认；`nullptr` 卸载；两侧独立 |
| 位置前缀 | `.location().show_file(on).show_line(on).show_func(on).apply()`——进程级、控制台与文件同时生效；前缀按 `[file:line:func]` 以 `:` 拼接、关断段整体省略（默认 `[N]`；三项全关无前缀） |
| 文件日志器生命周期 | `.dir(d).file(name).create()`（`.dir()` 先于 `.file()`；空名/空目录 `Invalid`，同名重复 `Failed`）；`.file(name).flush()`；`.file(name).remove()`（同名 console+file 两表一并清除、两表皆未命中 `Failed`；**不删磁盘 `.log` 文件**，释放时自动落盘） |
| 内省 | `.console().loggers()/.file().loggers()` 名清单（字典序）；`.console(name).info()/.file(name).info()` 单器 `LoggerEntryInfo`（两表允许同名须按类型精确查）；`.console().status()/.file().status()` 全局主闸 `LoggerStatus`；`.all()` 全量 LoggerEntryInfoList（每条内嵌逐器门控层真值状态段） |

内省归因：`info`/`all()` 条目报**逐器门控层**；条目 on 但无输出时查 `.status()` 确认**全局主闸**——两层各自独立。

## 常用失败契约字符串（触发场景 → 处置，断言/排障用）

| 契约字符串 | 触发场景 | 处置方向 |
|---|---|---|
| `"context key '{k}' does not exist"` | get/set/destroy 或 checker·monitor 注册时键未创建 | 先 `create()` 再操作（键级回调只能注册到已存在键） |
| `"context key '{k}' already exists"` | `create()` 时键已存在 | 改用 `set()` 整体替换 |
| `"context type not match: ..."` | 类型化读 `msg<T>()` 的 T 与入库类型不一致 | 核对 T 与 create/set 时的载荷类型（kTypeName 运行期比对） |
| `"set context key '{k}' rejected by checker"` | 组开关 ON 且该键 checker 结论 Reject | 检查 checker 逻辑与本次写入值 |
| `"group name is empty"` | `.group("")` 空组名 | 补组名或省略 `.group()`（缺省 `"main"`） |
| `"event loop '{n}' does not exist"` | post/post_wait/stop/destroy 指向未创建的循环名 | 先 `start()`；核对循环名拼写 |
| `"event loop '{n}' not running, post rejected"` | 循环已 stop 未 destroy 时投递 | 重新 `start()`（队列保留，停止后续跑）或调整设计 |
| `"logger '{n}' already exists"` | 文件日志器 `.create()` 同名重复 | 换名或先 `.remove()` |
| `"service has been deleted or unregistered, callback ignored"` | weakFunc 包装的回调触发时服务已删除 | 正常丢弃语义（排障时核对服务生命周期是否符合预期） |

（`{k}`/`{n}` 为实际名值）
