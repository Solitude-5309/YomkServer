# YomkServerPy API 参考

## 链式域入口（七个）

框架全部操作经七个链式域入口暴露，累积方法（`url/msg/srv/key/group/value/fn_name/fn/loop/handle_fn/msg/tag/dir` 等）前置、任意顺序组合，终结动作（`request/init/create/add/remove/set/install/uninstall/call/post/post_wait/start/stop/destroy/get/apply/run` 与内省读族）一律无参（唯一例外：log 域六级发射终端接收可变参数包）：

| 入口 | 模块 | 职责 |
|------|------|------|
| `server()` | YomkServer | 请求通信、服务器生命周期、服务管理 |
| `srv_info()` | YomkServerInfo | 拓扑内省：服务清单 / 函数清单 / 单函数元信息 / 全量拓扑 |
| `log()` | YomkLogger | 日志发射（六级） |
| `log_mgr()` | YomkLogger | 日志管理：门控 / 代理 / 位置前缀 / 文件日志器生命周期 / 内省 |
| `ctx()` | YomkContext | 跨服务强类型键值存储 + Checker/Monitor |
| `event_loop()` | YomkEventLoop | 具名单线程 FIFO 事件循环 |
| `fn_pool()` | YomkFunctionPool | 动态函数池（注册 / 调用 / 热替换） |

**术语口径（全文唯一权威出处）**：**模块** = 六个功能组件（YomkServer / YomkServerInfo / YomkLogger / YomkContext / YomkEventLoop / YomkFunctionPool，对应 `src/yomk/` 下六个功能子包）；**入口** = 七个链式域入口函数（上表；log 模块拆 `log()` 发射与 `log_mgr()` 管理两个入口）。全文统一口径为「**六模块七入口**」。

**builder 通用规则（必须遵守）**：

- 链式表达式须**单表达式内联**使用，任何域的 builder 都不要存变量跨语句缓存复用：
  - `log()` 域入口每次调用新建 builder，位置前缀（默认仅行号 `[N]`）在**调用行**经栈帧捕获——缓存 builder 复用会让位置前缀错指首次调用行。
  - 其余域（server / ctx / fn_pool / event_loop / srv_info）builder 的累积字段为实例属性，缓存复用会把上次链的 `url/msg/loop/fn_name/handle_fn` 等**累积脏状态**带进下次终结（无参终结执行的是全部累积字段），同样禁止。
- 按域显式导入（无伞门面）：`from yomk.server import server`、`from yomk.srv_info import srv_info`、`from yomk.log import log, log_mgr`、`from yomk.ctx import ctx`、`from yomk.event_loop import event_loop`、`from yomk.fn_pool import fn_pool`；消息与解包 `from yomk.msgs import YomkMsg, unpack`，标准类型见 `yomk.msgs.std_msg`。

## 状态码约定

```python
class ResStatus(Enum):
    Invalid = -1   # 无效：入参非法 / 未初始化守卫
    Succeeded = 0  # 成功
    Failed = 1     # 失败：含服务/键/函数/循环等存在性未命中

class CheckStatus(Enum):
    eAccept = 0     # 接受
    eReject = 1     # 拒绝

class Response:
    status: ResStatus   # 本次请求的状态
    msg: str            # 对状态的说明（不携带返回数据）
    data: Any           # 携带的返回数据
    def __init__(self, status=ResStatus.Invalid, msg="", data=None)
```

三态口径（全框架一致，`ResStatus` 单套命名，无别名）：

| 态 | 常量 | 语义 |
|----|----|----|
| 成功 | `Succeeded (0)` | 调用/写入成功 |
| 失败 | `Failed (1)` | 执行失败与**存在性未命中**（not-found 恒归此态，不得归 Invalid）：服务/键/函数/循环/日志器不存在、weak_func 失效丢弃、停止后投递被拒 |
| 无效 | `Invalid (-1)` | **入参非法**（空名/空值/空函数）与**服务器未初始化守卫** |

字段语义（固化口径）：`status` 表示本次请求的状态；`msg` 仅作对状态的说明（成功 `"ok"`、错误为契约消息），**返回数据一律放 `data`**。各域写路径链式终结收敛为 `ResStatus`（不带 msg），契约细节经裸链 `server().url(u).msg(msg).request()` 查 `Response.msg`。

**未初始化守卫（全框架统一约定）**：

| 入口形态 | 未初始化时行为 |
|---|---|
| `server().url(u).request()` / `.status()` / 各域写与内省终结 | `Invalid`，守卫消息 `"YomkServer is not initialized"`（裸链可查），记录错误诊断日志，不抛异常 |
| `server().srv(cls).create()` / `.add()` / `.remove()` | `-1` |
| `server().url(u).async_cb(cb).request()` | 投递被丢弃，回调不触发（记错误诊断日志） |
| `ctx().key(k)...get()` | 原样返回调用方默认值 |
| `log()...` 发射终结 | `Invalid` |
| `version()` / `instance()` / `shutdown()` | **免初始化安全**（`instance()` 未初始化返回 `None`） |

类型化读 `get()` 未命中回退兜底消息（`with_default` 的值或 `None`；链式形态直接得到消息实例）：键名为空 `Invalid` `"context key is empty, return default value"`、键不存在 `Failed` `"context key '<k>' does not exist, return default value"`；`cls` **必填**且须为具体消息类（省略/体系外类 → `TypeError`），`d` 须同 `TYPE_NAME` 消息或 `None`（违例 → `TypeError`）；命中后做类型名比对，与 `msg(cls)` 声明不符记 WARN 并回退 `d`。

**两套返回体系并行**，按终结方法声明的返回类型区分：域终结类返回 `ResStatus`/`Response`（三态），服务注册类（`srv(cls).create()` / `srv_name(n).srv_ptr(s).add()` / `srv_name(n).remove()`）返回裸 `int`（0 成功 / -1 失败）。裸 `int` 的 `-1` 是独立失败值，与 `ResStatus.Invalid`（枚举值同为 -1）数值巧合但体系独立，不做换算、不混用比较。

## 并发语义总览

全部域入口可多线程并发调用，单例内部状态均有同步设施保护；builder 为栈上临时对象（单表达式内联使用，见 builder 通用规则），不得跨线程共享。

| 域 | 内部同步设施 | 多线程结论 |
|---|---|---|
| `server()` | 服务表读写锁（`RWLockFair`）；异步请求池（线程池 + 提交队列）；`init` once 标志幂等 | 同步 `request()` 在**调用方线程**直调目标服务函数；`async_cb()` 任务在池线程执行、回调也在池线程送达（生命周期约束见 weak_func 契约）；服务增删与请求并发安全 |
| `srv_info()` | 无自有状态，经 server 服务表读锁快照读取 | 只读查询，任意线程并发安全 |
| `log()` / `log_mgr()` | console/file 日志器表各持读写锁（`RWLockFair`）；代理回调独立加锁；文件日志器写缓冲内部锁 + console 行锁 | 任意线程并发发射安全；文件落盘串行化 |
| `ctx()` | 组表与键表读写锁（`RWLockFair`，读共享、写独占） | 多线程读写安全；**checker 回调在写锁内执行**——回调内重入 `set` 死锁（Context 域已述） |
| `event_loop()` | 每循环独立队列锁 + Condition + 专属线程；循环表读写锁（`RWLockFair`） | 同循环事件 FIFO 串行、不同循环并行；`post/stop/destroy` 可任意线程调用，回调与等待者约束见 EventLoop 域 |
| `fn_pool()` | 函数表读写锁（`RWLockFair`） | `install/call` 多线程安全；`call` 阻塞执行于**调用方线程** |

跨域规则：

- 弱绑定判活：`weak_func` 包装的回调经注销标志 + 服务表锁判活，服务删除后并发到达的回调安全丢弃（不会悬垂 `self`）；`install_func` 与请求并发安全（本服务函数表内部有锁）。
- `shutdown()` 假定主线程调用（拒新 → 排空 → join）；其余生命周期细节见 server() 域「shutdown 排空序列」。

## 核心类

```python
class YomkServer:                            # 底层单例类（业务代码经 server() 链消费，不直接持有）
    def add_service(self, service: YomkService) -> int   # 0 成功 / -1 失败（内部自动 init，失败回滚注销）
    def request(self, url: str, msg=None) -> Response
    def async_request(self, url: str, msg=None, callback=None) -> None

class YomkBoot(ABC):                         # 独立 boot 域：from yomk.boot import YomkBoot
    def before(self) -> int   # 服务启动前：创建资源
    def start(self) -> int    # 注册并启动服务
    def after(self) -> int    # 服务启动后：初始化调用

class YomkService:
    def __init__(self, server: YomkServer)
    def get_name(self) -> str
    def set_name(self, name: str)            # 服务名以 / 开头
    def init(self) -> int                    # 子类实现（注册时由框架调用），非 0 注册失败
    def deinit(self) -> None                 # 注销/shutdown 时由框架调用（默认空实现，可覆盖停线程/注销外部资源）
    def install_func(self, name: str, function, msg_name="", description="") -> None
        # 注册本服务功能函数（name 须以 / 开头）；第三/四参均有默认值 ""：省略与传 "" 完全等价；
        # 需要第四参描述而无期望类型时第三参须显式写 "" 占位（示例0 /load /reload /version 即此形态）；
        # msg_name/description 仅内省元数据；
        # 内置端点统一预置五章节 description（# Overview/# Inputs/# Outputs/# Behavior/# Notes，
        # 常量 <URL>_DESC 与 URL 同置 yomk.url.<域>）；自定义建议沿用；
        # 成员函数注册即自动 weak_func 弱绑定
    def weak_func(self, func, discard=None) -> callable
        # 弱绑定包装：服务删除/注销后回调自动判活失效，见下表；
        # discard=None 未显式声明时由消费槽位按 API 形态自动填充缺省
        # （checker→"check"、monitor→"none"、fn_pool/event_loop→"response"），
        # 未过槽位直调兜底 "response"；显式声明与槽位不符注册期 diag_error
    def func_infos(self) -> dict[str, FunctionEntryInfo]
        # 本服务函数表内省快照（读锁保护，键为函数名）
    def invoke(self, name: str, msg) -> Response
        # 本服务功能函数直调（name 须以 / 开头）；空名/不带 / 前缀 Failed
        # "function name parse error: {name}, please start with /"；函数不存在 Failed
    def request(self, url: str, msg=None) -> Response    # 跨服务调用（转发所属 Server）
    def async_request(self, url: str, msg=None, callback=None) -> None
```

### weak_func 与 discard 三形态

成员函数注册到**外部子系统**（函数池 / 事件循环 / 上下文 checker·monitor / 异步响应回调）时必须 `self.weak_func(方法)`；`install_func` 注册到**本服务**函数表已自动弱绑。**双层判活**：包装层查 `mark_deleted` 注销标志（`deleted()`），调用层查服务表命中，两层独立生效；服务删除即刻失效（删除时点框架记 WARN `"service '<名>' deleted, weak-bound callbacks discarded from now on"`）。失效时按 `discard` 声明返回契约值（三种形态均同时打错误日志）：

| discard | 失效返回值 | 适用回调 |
|---|---|---|
| `"response"`（槽位缺省/直调兜底） | `Response(Failed, "service has been deleted or unregistered, callback ignored.")` | 函数池函数、事件循环处理函数、异步响应回调 |
| `"check"` | `CheckStatus.eAccept`（放行，不拦截写入） | 上下文 checker（槽位自动填充） |
| `"none"` | `None` | 上下文 monitor（槽位自动填充）、void 语义回调 |

## 数据结构

```python
class LogOpts:                                   # 日志代理回调收的包
    level: int        # 级别：eTrace=0 / eDebug=1 / eInfo=2 / eWarn=3 / eError=4 / eFatal=5
    content: str      # 日志内容（变参拼接后的文本）
    logger_name: str  # 日志器名
    tag: str          # tag

class ContextOpts:                               # monitor 回调收的键值快照
    def __init__(self, key="", value=None, group="main")

class ContextChecker:
    def __init__(self, key="", check_func=None, group="main")   # check_func: (ContextOpts) -> CheckStatus

class ContextMonitor:
    def __init__(self, key="", monitor_func=None, enable_async=False, group="main")
        # monitor_func: (ContextOpts) -> None；enable_async=False 同步形态；
        # queued 形态经 ctx().monitor_fn(fn).queued(True).apply() 设置

class ContextEntryInfo:                        # /YomkContext/entry_info 单查数据；亦是 ContextGroupInfo.keys 元素
    key / type_name / enable_checker / monitor_count / async_monitor_count / group
    # type_name：值类型名（端点生成路径恒非空，None 归一 "null"，默认构造为空串）；group：键所属组名

class ContextLocator:                       # 组寻址载体（/destroy 与 /entry_info 请求报文）
    def __init__(self, group="main", key="")

class ContextGroupInfo:                      # /YomkContext/all 元素：组 → 键元信息清单
    group_name: str; keys: list[ContextEntryInfo]   # 键按字典序
    checker_enabled: bool; monitor_enabled: bool    # 组级门控总闸读数

class FunctionOpts:                              # 函数池条目
    def __init__(self, name, func, msg_name="", description="")  # func: (Any) -> Response

class FunctionCaller:
    def __init__(self, name, msg)

class FunctionEntryInfo:                              # 功能函数元信息（函数池/服务内省单查与清单同族）
    func_name: str      # 路由名，带 "/" 前缀
    msg_name: str       # 期望消息类型名（install_func 三参传入值；约定传 msg.TYPE_NAME，内省值即全限定 TYPE_NAME）
    description: str    # 函数说明（使用者自定义，框架透传不解析；内置端点为五章节文本）

class EventOpts:                             # 事件循环投递包（仅用户输入，运行时状态在内部执行单元）
    def __init__(self, loop_name="", msg=None, func=None, tag="", on_done_func=None)
    # 属性：loop_name, msg, handle_func, tag, on_done_func

class EventLoopOpts:                         # start 请求报文
    def __init__(self, loop_name="", default_handle_func=None, msg_name="")

class EventLoopEntryInfo:                         # /YomkEventLoop/entry_info 单查与 /all 元素
    loop_name: str      # 循环名
    running: bool       # worker 是否运行中
    pending_count: int        # 积压事件数
    has_default_handle_func: bool
    msg_name: str       # 默认处理函数期望消息类型名（可空）
    next_tags: list[str]  # 队列头起最多 tag_count 条事件 tag（存原值，空串保留）

class LoggerEntryInfo:                            # /YomkLogger/entry_info 单查与 /all 元素
    logger_name: str; type: str             # type："console" 或 "file"（两表允许同名，按类型精确单查）
    dir: str                                # file 类型的日志目录（console 时空串）
    logger_status: LoggerStatus               # 该器门控层真值（见下）

class LoggerStatus:                           # 日志器状态：六级别开关 + 代理位（共七开关）
    trace_on / debug_on / info_on / warn_on / error_on / fatal_on: bool
    proxy_on: bool                          # 对应侧（console/file）代理是否挂载

class ServiceInfo:                     # /YomkServerInfo/all 元素
    service_name: str                       # 带 "/" 前缀
    funcs: list[FunctionEntryInfo]                   # 与 /entry_info 单查同族
```

## 链式域 API 速查

### server() 域——生命周期 / 请求 / 服务管理 / 拓扑内省

| 链 | 终结与返回 |
|-----|------|
| `server().async_thread(n)` | `.init()`：初始化单例并自动启动内置服务（Logger/Context/EventLoop/FunctionPool/ServerInfo），无返回值（取单例经 `instance()`）；`n` 异步线程池大小（省略 = 0 自动检测），仅首次生效；进程内幂等 + atexit 兜底 |
| — | `.version()` → `str` 框架版本（免初始化）；`.instance()` → `YomkServer` 单例（未初始化/shutdown 后 `None`）；`.shutdown()` → 优雅关闭（免初始化空转） |
| `server().url(u).msg(msg)` | `.request()` → `Response`（阻塞至应答）；`.status()` → 三态 `ResStatus`；`msg` 载荷任意对象（框架不校验，省略 = `None`），强类型由端点自行 `unpack` / 守卫 |
| `server().url(u).async_cb(cb)` | 切入异步分面继续 `.msg(msg).request()` → `None`：投递内置线程池立即返回，结果经 `cb` 送达；**`cb` 传 `None` 仅投递不取回**；`.msg()` 可放 `.async_cb()` 前后任意侧 |
| `server().srv(cls, name="")` | `.create()` → `int`：创建并注册派生服务（`name` 省略沿用构造默认名）；0 成功，-1 失败（未初始化 / `init()` 非 0 回滚注销） |
| `server().srv_name(n).srv_ptr(s)` | `.add()` → `int`：注册已有实例；累积非空 `srv_name` 时注册前先改名；守卫拒绝时实例仍归调用方 |
| `server().srv_name(n)` | `.remove()` → `int`：按名注销并触发 `deinit`；-1 三因：不存在 / 名称为空 / 未初始化 |
| `server().boot(boot)` | `.run()` → `int`：先 init 再 before → start → after；任一阶段非 0 立即中止并**原样传播**；`boot` 省略 = 仅 init 返回 0 |
| `srv_info()` | `.services()` 服务名清单 / `.srv_name(n).functions()` 函数清单 / `.fn_url(u).info()` 单函数元信息 / `.all()` 全量拓扑（`ServiceInfo`），均 → `Response` |

服务管理语义：

- **`add()`/`create()` 同名热替换**：同名服务被再次注册时，旧服务先置位注销标志并 `deinit`，新服务随后 `init`（任意时刻同名服务至多一次活跃生命周期；诊断 WARN `"service '<名>' already exists, replace with current service"`，旧服务侧另有删除 WARN，见 weak_func 一节）。注册成功后实例归框架服务表持有，调用方不得再复用。
- **deinit 四触发时机**：`srv_name(n).remove()`、`shutdown()`、同名被替换、进程退出 atexit 兜底。
- **shutdown 排空序列**：拒新并排空/join 异步请求池 → 清空服务表逐个 `deinit`；排空路径**不置位注销标志、不记删除 WARN**，在途回调照常执行；幂等，假定主线程调用。**关闭后不支持二次 init**（once 标志把关，全部入口回到守卫态）；`instance()` 在 shutdown 后置空返回 `None`。

拓扑内省注记：`functions()/info()/all()` 命中 `msg` 恒 `"ok"`；`functions()` 服务不存在返回**空清单**（非 Failed），`fn_url(...).info()` 未命中 `Failed`。全部内置 48 个端点的 `FunctionEntryInfo.description` 均为五章节内省文本（`# Overview/# Inputs/# Outputs/# Behavior/# Notes`，字段名按 Python 实际为无前缀 snake_case），`all()` 即可一次读全拓扑语义。

### log()/log_mgr() 域——发射 / 门控 / 代理 / 前缀 / 文件日志器 / 内省

发射链（终结返回三态 `ResStatus`；六级别方法 `debug/info/warn/error/trace/fatal(*args)` 变参逐个拼接，`bool` 输出 `true/false`）：

| 链 | 行为 |
|---|---|
| `log().info(*args)` | 主控制台输出，tag 缺省 `"main"`；**tag 即控制台日志器名，首次使用惰性创建** |
| `log().tag(t).info(*args)` | 指定 tag |
| `log().to_file(name).info(*args)` | 写具名文件日志器（`.tag(t)` 可叠加）；未知名 `Failed`、**不惰性创建**——须先 `log_mgr().dir(d).file(name).create()` |

发射链同步阻塞：内部经 `/YomkLogger` 以请求域投递至 Logger 内置服务，返回态表示该条已被受理（门控/代理在受理内生效）。输出行格式 `[YYYY-MM-DD HH:MM:SS.mmm] [级别] [tag] [位置] 内容`（级别标签定宽 5，如 `[INFO ]`；位置前缀默认仅行号）。

管理链：

| 链 | 终结与说明 |
|---|---|
| `log_mgr().console(name="").level(lv)` | `.enable()` / `.disable()` → `ResStatus`；控制台级别门控，`.level(lv)` 缺省 `LogOpts.eInfo`（六级之一）；`name` 省略/空 = **全局主闸**，具名 = 逐器门控（未命中 `Failed` `"console logger '<名>' not found"`，不惰性创建、不触碰主闸） |
| `log_mgr().file(name="").level(lv)` | `.enable()` / `.disable()`；文件侧同构（未命中 `"file logger '<名>' not found"`）；控制台与文件两套主闸**相互独立**，输出/落盘取**主闸 × 逐器两层 AND** |
| `log_mgr().console()/file().proxy(fn)` | `.apply()`；代理回调收 `LogOpts` 包：返回 `False` 消费该条（控制台不输出/文件不落盘）、`True` 穿透默认行为；传 `None` 卸载恢复默认；两侧代理各自独立 |
| `log_mgr().location().show_file(b).show_line(b).show_func(b)` | `.apply()` 恒 `Succeeded`；位置前缀三开关（进程级、默认关/开/关 = 仅行号），前缀按 `[file:line:func]` 以 `:` 拼接、关断段整体省略 |
| `log_mgr().dir(d).file(name)` | `.create()` → `ResStatus`（落盘 `d/name.log`）；`.dir()` 须先于 `.file()` 累积；空名/空目录 `Invalid`，同名重复创建 `Failed` |
| `log_mgr().file(name)` | `.flush()` 缓冲落盘（未知名 `Failed`）；`.remove()` 删除日志器：同名 console+file **两表一并清除**（两表皆未命中 `Failed`），释放时未落盘缓冲自动落盘，**不删除磁盘 `.log` 文件** |
| `log_mgr().console()/file()` | `.loggers()` 该类型日志器名（字典序）/ `.console(name).info()` / `.file(name).info()` 单器 `LoggerEntryInfo` / `.console().status()` / `.file().status()` 全局主闸 `LoggerStatus`；`log_mgr().all()` 全部日志器（每条内嵌 `LoggerStatus` 门控层真值，**仅 `log_mgr()` 直调可达**），均 → `Response` |
| — | `log_mgr().version()` → `str` 模块版本号（免初始化，不经请求通道；与 `yomk.log.__version__` 同源） |

内省归因：`info`/`all()` 报**逐器门控层**真值（未具名门控恒全 on）；条目 on 但无输出时查 `status()` 确认对应侧**全局主闸**——两层独立、可唯一归因。空名 console 具名门控回退缺省名（诊断 `"console logger name is empty, use main"`）。未知级别数值降级 Info 输出。

### ctx() 域——创建 / 读写 / 回调 / 组开关 / 内省

| 链 | 终结与返回 |
|---|---|
| `ctx().key(k).group(g="main").value(msg)` | `.create()` → `ResStatus`；`msg` 为具体消息实例（裸值 `TypeError`） |
| `ctx().key(k).group(g).value(msg)` | `.set()` → `ResStatus`（整体替换；新值 TYPE_NAME 须与存量一致） |
| `ctx().key(k).group(g)` | `.destroy()` → `ResStatus` |
| `ctx().key(k).group(g).msg(cls)` | 切入类型化读分面，`.with_default(d).get()` → 消息实例（字段经 `.value` / `.items` 读取；`with_default` 省略回退 `None`）；`cls` **必填**且须为具体消息类（违例 → `TypeError`），`d` 须同 `TYPE_NAME` 消息或 `None`（违例 → `TypeError`）；**命中后做类型名比对**，不符记 WARN `"typed read context key '<k>' type mismatch, expect '<期望>', got '<实际>', return default value"` 并回退 `d` |
| 同上 + `.get_copy()` | → 独立副本消息实例（读-改-写第二段：`get()` 结果的 `clone()`，命中含 default 回退；无 default 未命中返回 `None`）——改副本不写穿存储，改完经 `.value(copy).set()` 提交 |
| `ctx().key(k).group(g).checker_fn(fn)` | `.apply()` → `ResStatus`；fn: `(ContextOpts) -> CheckStatus`；未累积任何回调直接 `apply()` 返回 `Invalid` |
| `ctx().key(k).group(g).monitor_fn(fn).queued(on=True)` | `.apply()` → `ResStatus`；`.queued(on)` 可省略 = 同步 |
| `ctx().group(g).checker()` / `.monitor()` | 组级开关分面 `GroupSwitch`：`.enable()` / `.disable()` → `ResStatus`（**建组默认关**，须显式开启；开关只关断不删回调） |
| `ctx().group(g)` / `.key(k).group(g)` / — | `.keys()` 组内键名 / `.info()` 单键 `ContextEntryInfo` / `.groups()` 全部组名 / `.all()` 跨组聚合 `ContextGroupInfo`，均 → `Response` |
| — | `ctx().version()` → `str` 模块版本号（免初始化，不经请求通道；与 `yomk.ctx.__version__` 同源） |

语义注记：

- **写路径失败契约**（裸链查 msg）：入参非法 `Invalid`——键名为空 `"context key is empty"`、set 时键空 `"set context key is empty"`、set 时 value 为空 `"set context key '<k>' failed: value is empty"`、create 时 value 为空 `"create context key '<k>' failed: value is empty"`、回调注册时键空/回调空 `"set checker/monitor key is empty"` / `"set checker key '<k>' failed: checkFunc is empty"` / `"set monitor key '<k>' failed: monitor function is empty"`、组名为空 `"group name is empty"`；业务未命中/冲突 `Failed`——键不存在 `"context key '<k>' does not exist"`、键已存在 `"context key '<k>' already exists"`、类型不匹配 `"context type not match: key '<k>', msg is not <期望 TYPE_NAME>, got '<实际>'"`、被门控拦截 `"set context key '<k>' rejected by checker"`。
- **键级回调前提**：`checker_fn`/`monitor_fn` 只能注册到**已存在**的键（先 `create()` 再注册，未命中 `"context key '<k>' does not exist"`）。
- **Checker 生效条件**：组开关 ON **且**该键已注册 checker 才参与门控；门控在**写锁内**执行，回调内重入 set 会死锁。
- **Monitor 执行语义**：`queued(True)` 经该组单线程池按 set 提交序**保序**送达并排空；同步形态在写锁外即时执行（并发 set 不保证跨线程顺序）。回调收本次 set 的 `ContextOpts` 键值快照，**不保证快照实时性**（读最新值请再 `get()`）；原地修改快照与并发读竞争，禁止。
- **组约定**：`.group()` 省略 = 缺省 `"main"`；非 main 组首次寻址惰性自动创建（组名唯一、同名复用、**不支持销毁组**、组表只增不减）；异步监控池每组自持（单线程）。
- **值语义**：`create`/`set` 锁外 `clone()` 入表——调用方提交后改写自己句柄不影响存储、不绕过 checker/monitor；checker/monitor 收到的 `ctx.value` 即入库快照（checker 与 monitor 同一对象，与调用方句柄物理隔离）；`get()` 返回存储对象本体（零拷贝），set 后旧快照冻结（无撕裂读）。**只读契约**：python 无 const，get 出口按只读约定使用（原地修改即违约），合法修改路径是 `get_copy()` 三段式。
- 内省：`info()` 命中 `msg` 恒 `"ok"`、`data` 为 `ContextEntryInfo`（含所属 `group`）；空 key 返回 `Invalid`、不存在 key 返回 `Failed`。

### event_loop() 域——启停 / 投递 / 内省

| 链 | 终结与返回 |
|---|---|
| `event_loop().loop(name).handle_fn(fn).msg_name(m)` | `.start()` → `ResStatus`；`handle_fn` 循环默认处理函数、`msg_name` 期望类型名（内省元数据），均可省略；**同名 start 不重建**：复用既有实例触发启动（停止后续跑），本次累积的 `handle_fn`/`msg_name` **不生效** |
| `event_loop().loop(name)` | `.stop()` → `ResStatus`（停线程、**保留队列事件**）；`.destroy()` → `ResStatus`（停线程 + 清空队列 + 以 Failed 终结被丢弃事件的 on_done，移出循环表，不可续跑） |
| `event_loop().msg(msg).loop(name).handle_fn(fn).tag(t)` | `.post()` → `ResStatus`（**仅入队结果，非执行结果**；执行结果经 `.on_done(cb)` 回调恰一次，未注册则丢弃）；`.post_wait()` → `Response`（阻塞至执行完成，**返回值即处理函数的执行结果**，语义同 `request()`；与 `.on_done()` 互斥）；`msg` 载荷任意对象（框架不校验，省略 = 空载荷 `None`），强类型由处理函数自行 `unpack` / 守卫；`handle_fn`/`tag` 可省略 |
| `event_loop().msg(m).loop(n).handle_fn(f).tag(t).on_done(cb)` | 仅 `post()` 生效：执行完毕回调恰一次，参数即处理函数返回的 `Response`（异常/丢弃事件同样经其以 `Failed` 终结）；worker 线程执行、不得阻塞、异常框架捕获、捕获对象须弱绑定；与 `post_wait()` 互斥（同设时不发请求返回 `Invalid`） |
| `event_loop().loop(name).tag_count(n)` / — | `.info()` 单循环 `EventLoopEntryInfo`（含队列头 n 条 tag 采样，n 省略 = 3）/ `.loops()` 循环名清单 / `.all()` 全量，均 → `Response` |
| — | `event_loop().version()` → `str` 模块版本号（免初始化，不经请求通道；与 `yomk.event_loop.__version__` 同源） |

语义注记：

- 同循环 FIFO 单线程、跨循环并行；随 `server().init()` 内置启动。
- 事件未带 `handle_fn` 回落循环默认处理函数；两者皆空结果为 `Failed` `"event has no handler bound"`（经 on_done 或 post_wait 返回）。
- 失败契约（`Failed`）：循环不存在 `"event loop '<name>' does not exist"`；已停止（未销毁）投递 `"event loop '<name>' not running, post rejected"`、`post_wait` 同族 `"event loop '<name>' not running, post wait rejected"`；handler 异常 `"event handler threw: <e>"`；销毁丢弃 `"event loop destroyed, pending event discarded"`。
- 工作线程内 `post_wait` 触发死锁自检：直接本线程执行当前事件并就地返回结果（诊断 `"EventLoop: <loop名> post wait in worker thread detected deadlock, directly execute current event to resolve deadlock"`）。
- 服务成员函数作处理函数或 on_done 回调须 `self.weak_func(...)`。

### fn_pool() 域——注册 / 调用 / 内省

| 链 | 终结与返回 |
|---|---|
| `fn_pool().fn_name(name).fn(f).msg_name(m).description(d)` | `.install()` → `ResStatus`；`msg_name`/`description` 内省元数据可省略；**同名重复 install 即运行时热替换**（`Succeeded`，诊断 WARN 与 `Response.msg` 同串 `"function '<名>' already exists, hot-swap to current function"`） |
| `fn_pool().fn_name(name)` | `.uninstall()` → `ResStatus`（名字不存在 `Failed`） |
| `fn_pool().fn_name(name).msg(msg)` | `.call()` → `Response`（**阻塞至函数执行完成**；`msg` 载荷任意对象（框架不校验，省略 = 空载荷 `None`），强类型由被调函数自行 `unpack` / 守卫；名字不存在 `Failed`） |
| `fn_pool().fn_name(name)` / — | `.info()` 单函数 `FunctionEntryInfo` / `.fn_names()` 函数名清单 / `.all()` 全量 `FunctionEntryInfo`，均 → `Response` |
| — | `fn_pool().version()` → `str` 模块版本号（免初始化，不经请求通道；与 `yomk.fn_pool.__version__` 同源） |

语义注记：

- 入参非法（空名/空函数）`Invalid`，契约 `"funcName or func is empty"`；not-found 归 `Failed` 不归 `Invalid`（三态口径一致）。
- 函数体收到的 `msg` 即调用侧 `.msg(msg)` 累积的载荷（任意对象，省略即 `None` 空载荷）；函数返回的 `Response` 整体作为 `call()` 返回值（结果在 `data`）。
- 成员函数注册须 `self.weak_func(...)`——服务删除后 `call()` 得 `Failed` + 契约消息。
- 注册/注销的终结动词定名为 `install/uninstall`。

## URL 格式

所有请求使用统一 URL：`/服务名/功能函数名`

示例：`/ConfigService/load`、`/UserService/get_user`、`/YomkContext/create`

内置端点的 URL 常量集中于 `yomk.url.<域>` 常量池，命名 = 域前缀（`CTX_`/`LOOP_`/`FP_`/`LOG_`/`SRV_`/`EXTENSION_`）+ URL 末段大写下划线，常量名与 URL 字符串逐段一致（如 `FP_INSTALL` = `"/YomkFunctionPool/install"`、`LOG_SET_CONSOLE_LOG_PROXY` = `"/YomkLogger/set_console_log_proxy"`）；裸链与统一请求接口均可直接引用。

## 常用失败契约字符串

契约消息原文（与 `src/yomk/` 源实串一致；测试与排障以此为准）：

| 场景 | status | 契约 msg | 处置方向 |
|---|---|---|---|
| 任意链式终结 / 请求，服务器未初始化 | `Invalid` | `"YomkServer is not initialized"` | 先 `server().init()`（或经 `boot().run()` 启动）再消费 |
| weak_func 失效丢弃（discard="response"） | `Failed` | `"service has been deleted or unregistered, callback ignored."` | 正常丢弃语义；排障时核对服务生命周期是否符合预期 |
| 上下文 create/destroy/entry_info，键名为空 | `Invalid` | `"context key is empty"` | `.key(k)` 补非空键名 |
| 上下文 create，value 为空 | `Invalid` | `"create context key '<k>' failed: value is empty"` | `.value(msg)` 累积具体消息实例 |
| 上下文 create，键已存在 | `Failed` | `"context key '<k>' already exists"` | 改用 `.set()` 整体替换 |
| 上下文 set，键名为空 | `Invalid` | `"set context key is empty"` | `.key(k)` 补非空键名 |
| 上下文 set，value 为空 | `Invalid` | `"set context key '<k>' failed: value is empty"` | `.value(msg)` 累积新值 |
| 上下文 set / destroy / 键级回调注册，键不存在 | `Failed` | `"context key '<k>' does not exist"` | 先 `create()` 再操作；核对键名拼写 |
| 上下文 set，值类型与现值不一致 | `Failed` | `"context type not match: key '<k>', msg is not <期望 TYPE_NAME>, got '<实际>'"` | 核对 set 载荷与 create 时的消息类型一致 |
| 上下文 set，被 checker 拦截 | `Failed` | `"set context key '<k>' rejected by checker"` | 检查 checker 逻辑与本次写入值 |
| 上下文 回调注册，键名为空 / 回调为空 | `Invalid` | `"set checker key is empty"` / `"set checker key '<k>' failed: checkFunc is empty"`（monitor 侧同构 `"set monitor key ..."`） | `.key(k)` 与 `checker_fn(fn)`/`monitor_fn(fn)` 均须非空 |
| 上下文 组名为空 | `Invalid` | `"group name is empty"` | 补组名或省略 `.group()`（缺省 `"main"`） |
| 上下文 get 未命中回退（键名为空 / 键不存在） | `Invalid` / `Failed` | `"context key is empty, return default value"` / `"context key '<k>' does not exist, return default value"` | 兜底返回调用方默认值；需强判别命中与否时先 `info()` 查在册 |
| EventLoop 投递/销毁/查询，循环不存在 | `Failed` | `"event loop '<名>' does not exist"` | 先 `start()`；核对循环名拼写 |
| EventLoop 已停止时投递 | `Failed` | `"event loop '<名>' not running, post rejected"` | 重新 `start()`（队列保留，停止后续跑）或调整设计 |
| EventLoop 已停止时同步投递 | `Failed` | `"event loop '<名>' not running, post wait rejected"` | 同上（`post_wait` 返回值语义同 request） |
| FunctionPool install 空名/空函数 | `Invalid` | `"funcName or func is empty"` | `.fn_name(n)` 与 `.fn(f)` 均须非空 |
| 日志具名门控/查询未命中（console / file） | `Failed` | `"console logger '<名>' not found"` / `"file logger '<名>' not found"` | 核对日志器名；file 类须先 `dir(d).file(name).create()` |
| 日志按类型查询，type 非 `"console"/"file"` | `Failed` | `"unknown logger type '<type>'"` | 内省入参限定 `"console"`/`"file"` 二值 |
| 端点载荷类型不符（任意端点，端点体 unpack 校验） | `Failed` | `"msg is not <期望 TYPE_NAME>, got '<实际类型名>'"`——期望侧为 TYPE_NAME，实际侧由 `unpack` 内联生成（消息报 TYPE_NAME，体系外对象报宿主类名如 `"str"`） | 调用方核对 `.msg(...)` 载荷类型与 `install_func` 三参声明（写法见 docs/YomkMsg.md 端点标准形态） |

诊断日志（非返回值契约）：服务同名热替换 `"service '<名>' already exists, replace with current service"`（WARN）、函数池热替换 `"function '<名>' already exists, hot-swap to current function"`（WARN）、服务删除 `"service '<名>' deleted, weak-bound callbacks discarded from now on"`（WARN）、空 console 名回退 `"console logger name is empty, use main"`、死锁自检 `"EventLoop: <loop名> post wait in worker thread detected deadlock, directly execute current event to resolve deadlock"`。

语义细节与更多注记以框架仓库根 `docs/` 七篇为权威源：[YomkServer](../../docs/YomkServer.md)、[YomkMsg](../../docs/YomkMsg.md)、[YomkLogger](../../docs/YomkLogger.md)、[YomkContext](../../docs/YomkContext.md)、[YomkEventLoop](../../docs/YomkEventLoop.md)、[YomkFunctionPool](../../docs/YomkFunctionPool.md)、[YomkServerInfo](../../docs/YomkServerInfo.md)。
