# YomkContext（共享上下文）

跨服务强类型键值存储，内置变更前校验门控（Checker）与变更后监听（Monitor，同步/异步），支持分组隔离与运行期内省。随 `server().init()` 自动启动。全部操作经链式域入口 `ctx()`：`key/group/value` 累积定位目标，写路径终结（`create/set/destroy` 等）返回三态 `ResStatus`，类型化读终结 `get()` 返回消息实例。**值一律是具体 `YomkMsg` 子类实例（或 `None` 空载荷）**，裸值在 `value()` / `with_default()` 入口当场 `TypeError`（ctx 是强类型存储，属于“接收侧自行决定要强类型”的例外，总体载荷契约见 [YomkMsg.md](YomkMsg.md#载荷契约任意载荷端点自守卫)）。

## 链式语法速查

| 场景 | 链 | 终结与返回 |
|---|---|---|
| 创建 | `ctx().key(k).group(g).value(msg)` | `.create()` → `ResStatus`（g 省略 = 缺省 `"main"`；`msg` 为具体消息实例） |
| 设置（整体替换） | `ctx().key(k).group(g).value(msg)` | `.set()` → `ResStatus`（新值 TYPE_NAME 须与存量一致） |
| 类型化读 | `ctx().key(k).group(g).msg(cls)` | `.with_default(d).get()` → 消息实例（字段经 `.value` / `.items` 读取）；`.with_default` 可省略（未命中回退 `None`）；`cls` **必填**且须为具体消息类（省略或体系外类 → `TypeError`）；`d` 须是同 `TYPE_NAME` 的消息实例或 `None`（违例 → `TypeError`）；`get()` 按 TYPE_NAME 精确比对（对齐 C++ `msg<T>()` 类型名语义）：不符记 WARN `typed read context key '<key>' type mismatch, expect '<期望>', got '<实际>', return default value` 并回退 `d` |
| 读-改-写 | 同上（`msg(cls)`） | `.get_copy()` → 独立副本消息实例（`get()` 结果的 `clone()`，命中含 default 回退；无 default 未命中返回 `None`）：改副本不写穿存储，改完经 `.value(copy).set()` 提交 |
| 销毁键 | `ctx().key(k).group(g)` | `.destroy()` → `ResStatus` |
| 键级校验门控 | `ctx().key(k).group(g).checker_fn(fn)` | `.apply()` → `ResStatus` |
| 键级变更监听 | `ctx().key(k).group(g).monitor_fn(fn).queued(on)` | `.apply()` → `ResStatus`；`.queued(on)` 可省略 = 同步 |
| 组级开关 | `ctx().group(g).checker()` / `.monitor()` | `.enable()` / `.disable()` → `ResStatus`（**建组默认关**，须显式开启才生效；回调保留不删除） |
| 内省 | `ctx().group(g)` / `.key(k).group(g)` / — | `.keys()` 组内键名 / `.info()` 单键元信息 / `.groups()` 全部组名 / `.all()` 跨组聚合，均 → `Response` |
| 版本号 | — | `ctx().version()` → 模块版本号字符串（免初始化可用，不经请求通道；与 `yomk.ctx.__version__` 同源） |

键级回调（`checker_fn` / `monitor_fn`）与组级开关分面（`checker()` / `monitor()`）按命名分层，`apply()` 未累积任何回调时返回 `Invalid`。

## 使用示例

```python
from yomk.msgs import String
from yomk.msgs.ctx import CheckStatus
from yomk.server import server
from yomk.ctx import ctx
from yomk.log import log

server().init()

# 1. 创建与设置（值一律消息实例）
ctx().key("config").value(String("init_value")).create()
ctx().key("config").value(String("new_value")).set()

# 2. 类型化读（只读快照；未命中/未初始化回退兜底消息）
val = ctx().key("config").msg(String).with_default(String("fallback")).get()
log().info("config:", val.value)

# 2.1 读-改-写：get_copy() 取独立副本，改完 set 提交（改副本不写穿存储）
copy = ctx().key("config").msg(String).get_copy()
if copy:
    copy.value = "patched"
    ctx().key("config").value(copy).set()

# > ℹ️ 读出口是只读快照（python 无 const 类型系统，框架以契约承载——对齐 C++
# > shared_ptr<const T>）：get() 返回的是存储对象本体（零拷贝），原地修改即违约
# > （写穿存储、绕过门控）；需要修改用 get_copy() 取独立副本（值语义）。

# 3. 变更前校验门控：只能注册到已存在的键；组开关默认关，注册后须显式 enable
ctx().key("config").checker_fn(
    lambda ctx: CheckStatus.eAccept   # Accept 放行；Reject 拦截 set
).apply()
ctx().group("main").checker().enable()

# 4. 变更后监听（可注册多个，追加式）；ctx.value 是本次 set 的消息快照
ctx().key("config").monitor_fn(
    lambda ctx: log().info("changed:", ctx.value.value)
).apply()                                            # 缺省同步执行
ctx().group("main").monitor().enable()

# 5. 内省与销毁
ctx().keys()                           # 组内键名清单（缺省 main 组）
ctx().key("config").info()             # 单键元信息 ContextEntryInfo（含所属组 group）
ctx().groups()                         # 全部组名
ctx().all()                            # 跨组聚合：组 → 键元信息
ctx().key("config").destroy()          # 删除键
```

## 注意事项

- **写路径失败契约**（终结收敛为 `ResStatus`，msg 经裸链 `server().url("/YomkContext/...").msg(msg).request()` 可查；入参非法 `Invalid`、业务未命中/冲突 `Failed`）：键名为空 `Invalid "context key is empty"`（`set` 为 `Invalid "set context key is empty"`）；`create` 时 value 为 `None`（空载荷）`Invalid "create context key '<key>' failed: value is empty"`、键已存在 `Failed "context key '<key>' already exists"`；`set` 时键不存在 `Failed "context key '<key>' does not exist"`、值类型与现值不一致（两侧 TYPE_NAME 不同）`Failed "context type not match: key '<key>', msg is not <存量 TYPE_NAME>, got '<提交>'"`、value 为 `None` `Invalid`、被 checker 拦截 `Failed "set context key '<key>' rejected by checker"`；`destroy` 空 key `Invalid "context key is empty"`、键不存在 `Failed "context key '<key>' does not exist"`。
- **组名约定**：`.group()` 省略即缺省 `"main"`；空组名 `Invalid "group name is empty"`（WARN 诊断）。非 main 组首次寻址即惰性自动创建（组名唯一、同名寻址复用同组、**不支持销毁组**，组表只增不减），异步监控池每组自持（单线程）。
- **诊断契约**（经 `yomk._diag` 输出，与 C++ 对齐）：空组名/空键/空值/键不存在/类型错配/checker 拒绝/监控池停止后投递丢弃走 `WARN`（文案携具体键值与期望/实际类型名）；同步 monitor 回调异常 `ERROR`；端点收错类型包不打诊断，统一返 `Failed "msg is not <期望 TYPE_NAME>, got '<实际>'"`（期望类型按端点而定：create/set/get 解 `ContextOpts`、destroy/entry_info 解 `ContextLocator`、set_checker/set_monitor 解对应回调包、keys/组开关解 `String`，文案由 `unpack` 内联生成；调用入口传裸值则是 `TypeError`，见 [YomkMsg.md](YomkMsg.md#载荷契约任意载荷端点自守卫)）。
- **URL 常量**：ctx 域 14 个端点常量与 C++ `YomkContextUrl.h` 一一对应，从 `yomk.url.ctx` 导入（`CTX_CREATE`/`CTX_GET`/`CTX_SET`/`CTX_DESTROY`/`CTX_KEYS`/`CTX_ENTRY_INFO`/`CTX_GROUPS`/`CTX_ALL`/`CTX_ENABLE_CHECKER` 等）；builder 内部即用这些常量组链，用户自定义注册亦可直接复用。
- **读终结未初始化守卫**：`get()`/`keys()`/`info()`/`groups()`/`all()` 在 server 未初始化时记 `ERROR` 诊断，`get()` 回退兜底消息（`with_default` 的值或 `None`）、其余返回 `Invalid "YomkServer is not initialized"`；写路径未初始化由请求域收敛（`Invalid "YomkServer is not initialized"`）。
- **值语义（写时 clone / 只读快照）**：`create`/`set` 在锁外 `clone()` 出独立快照存入表内，调用方提交后继续改写自己的句柄不影响存储，也不可能绕过 checker/monitor；checker/monitor 收到的 `ctx.value` 就是入库快照，与调用方句柄物理隔离（checker 与 monitor 所见为同一对象）。`get()` 返回存储对象本体（零拷贝，与存储同一对象），set 整体替换后先前 `get()`/monitor 持有者冻结为旧快照（无撕裂读）。
- **只读契约（python 无 const，以约定承载）**：`get()` 出口按只读约定使用——python 无 `const` 类型系统（对齐 C++ `shared_ptr<const T>` 的语义而非机制），原地修改即违约（写穿存储、绕过门控）。合法修改路径是读-改-写三段式：`get()` 拿只读视图 → `get_copy()` 取独立副本并修改 → `.value(copy).set()` 提交；`get_copy()` 未命中回退 default 副本、无 default 时返回 `None`。
- **键级回调注册前提**：`checker_fn`/`monitor_fn` 只能注册到**已存在**的键（键不存在返回 `Failed "context key '<key>' does not exist"`），即先 `create()` 再注册。
- **Checker 生效条件**：组级开关 ON **且**该键已注册 checker 才参与门控；门控在写锁内执行，**回调内重入 set 会死锁**。
- **Monitor 执行语义**：`.queued(True)` 经该组单线程池按 set 提交序保序送达；同步形态在写锁外即时执行，并发 set 下不保证跨线程顺序。仅通知"发生了一次 set"并回传该次键值快照（`ContextOpts` 包，`key/value/group` 字段，`value` 为**入库 clone 快照**，与调用方句柄物理隔离），**不保证快照实时性**（读最新值请再走 `get()`）。
- 服务成员函数注册为 checker/monitor 时须用 `self.weak_func(...)` 弱绑定，`discard` 可省略——消费槽位注册期按 API 形态自动填充缺省（checker→`"check"`、monitor→`"none"`）；也可显式声明，误配注册期即诊断。见 [YomkServer.md](YomkServer.md) 弱绑定一节。

## 内部结构

上下文状态承载在 `ContextGroup`（底层实例组，不继承 `YomkService`）上：键存储、checker/monitor 组级开关与单线程异步监控池均为每组自持，内省快照携带所属组名（`ContextEntryInfo.group`）。`YomkContext` 服务持默认组成员 `_main`（组名 "main"，成员直取免查找）与自定义组表（dict + 读写锁），负责 14 个端点的装配与组路由：处理函数统一"解出组名 → `find_group` 定位 → 组实例委托"。`find_group` 三段式：空组名返回 `Invalid "group name is empty"`；main 成员直取；非 main 读锁快查自定义组表、未命中写锁内惰性自动创建（组不销毁、表只增不减，裸引用长期安全）。

## 完整示例

完整可运行演示见 `examples/ExampleYomkContext.py`（机械臂场景组合覆盖创建/读取/更新/销毁、checker 拒绝/接受、同步/异步监控、分组与内省，读运行输出即可理解每个调用）。
