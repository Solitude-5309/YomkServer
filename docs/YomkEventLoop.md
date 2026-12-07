# YomkEventLoop（线程隔离事件循环）

为特定业务提供具名单线程 FIFO 执行队列，避免锁竞争。同一循环内事件按入队顺序在专用线程中执行，不同循环之间彼此并行。支持停启续跑与队列积压观测。随 `server().init()` 自动启动。全部操作经链式域入口 `event_loop()`：循环名由 `.loop(name)` 定位，回调 / 消息名 / 事件数据 / tag / 完成回调一律前置累积，终结动作全部无参；事件数据可为任意对象（处理器自行决定是否 `unpack` / 守卫，契约见 [YomkMsg.md](YomkMsg.md#载荷契约任意载荷端点自守卫)）。

## 链式语法速查

| 场景 | 链 | 终结与返回 |
|---|---|---|
| 启动 | `event_loop().loop(name).handle_fn(fn).msg_name(m)` | `.start()` → `ResStatus`；`handle_fn` 为循环默认处理函数（投递未携带回调时执行），`msg_name` 为期望消息类型名（**一律传 `msg.TYPE_NAME`**，内省值为全限定 TYPE_NAME），均可省略 |
| 停止 | `event_loop().loop(name)` | `.stop()` → `ResStatus`（停线程但**保留队列事件**） |
| 销毁 | `event_loop().loop(name)` | `.destroy()` → `ResStatus`（停线程 + 清空队列 + 以 Failed 终结被丢弃事件的 on_done，移出循环表，不可续跑） |
| 非阻塞投递 | `event_loop().msg(msg).loop(name).handle_fn(fn).tag(t)` | `.post()` → `ResStatus`（**仅表示入队结果，非执行结果**）；`msg` 可为任意对象（推荐消息实例，便于处理器 `unpack`）；`handle_fn`/`tag` 可省略；执行结果经 `.on_done(cb)` 回调恰一次，未注册则丢弃 |
| 异步取结果 | 同上 + `.on_done(cb)` | 链 `.on_done(cb)` 后 `.post()` → 事件执行完毕回调一次，参数即处理函数返回的 `Response`（回调在循环线程执行，四条硬约束见「异步完成回调 `.on_done()`」） |
| 阻塞投递 | 同上 | `.post_wait()` → `Response`（阻塞等待执行完成，**返回值即处理函数的执行结果**，语义同 `request()`；与 `.on_done()` 互斥） |
| 内省 | `event_loop().loop(name).tag_count(n)` / — | `.info()` 单循环状态 + 队列头 n 条 tag 采样（n 省略 = 缺省 3，`EventLoopLocator` 结构化请求包）/ `.loops()` 循环名清单 / `.all()` 全量状态，均 → `Response` |
| 版本号 | — | `event_loop().version()` → 模块版本号字符串（免初始化可用，不经请求通道；与 `yomk.event_loop.__version__` 同源） |

> 投递载荷为 `EventOpts`（`yomk.msgs.event_loop.EventOpts`）：仅用户输入（循环名 / 数据 / 单次处理器 / tag / 可选完成回调）；运行时状态（事件 id、合并后处理器、结果出口槽）在事件循环内部执行单元，不上 wire。

## 使用示例

```python
from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.server import server
from yomk.event_loop import event_loop

server().init()

# 启动事件循环，绑定默认处理函数
event_loop().loop("TaskLoop").handle_fn(
    lambda msg: Response(ResStatus.Succeeded, "done: " + msg.value)
).start()

# 非阻塞投递（走循环默认处理函数；tag 可选，仅内省可见，用于观察队列）
event_loop().msg(String("task1")).loop("TaskLoop").tag("billing").post()

# 异步取结果：on_done 在事件执行完毕后回调一次，参数即处理函数返回的 Response
# 回调在循环线程执行：只做轻量处理，不得阻塞、不得在回调内对同一循环 post_wait()/stop()/destroy()
event_loop().msg(String("task2")).loop("TaskLoop").tag("billing").on_done(
    lambda result: print("async result:", result.msg)
).post()

# 单次事件指定临时处理器（优先于默认处理函数）
event_loop().msg(String("task3")).loop("TaskLoop").handle_fn(
    lambda msg: Response(ResStatus.Succeeded)
).post()

# 阻塞投递：返回值即处理函数的执行结果（status/msg/data 原样透传，语义同 request()）
result = event_loop().msg(String("task4")).loop("TaskLoop").post_wait()

# 查询状态与队列积压（携带队列头 5 条 tag 采样）
event_loop().loop("TaskLoop").tag_count(5).info()

# 停止（保留队列）→ 再次 start() 续跑；销毁（清空队列）不可续跑
event_loop().loop("TaskLoop").stop()
event_loop().loop("TaskLoop").start()
event_loop().loop("TaskLoop").destroy()
```

## 异步完成回调 `.on_done()`

`post()` 默认丢弃执行结果（只回入队三态）；需要异步获知结果时链 `.on_done(cb)`：事件执行完毕后回调**恰好调用一次**，参数即处理函数返回的 `Response`。处理函数抛出的异常、以及循环销毁时被丢弃的排队事件，也经该回调以 `Failed` 终结（分别为 `"event handler threw: ..."` 与 `"event loop destroyed, pending event discarded"`）。`cb` 可空（空 = 不关心结果），仅 `post()` 路径生效。

四条硬约束（违反后果同样是契约的一部分）：

| 约束 | 违反后果 |
|---|---|
| 回调在事件循环的工作线程执行：只做轻量处理，不得阻塞，不得在回调内对同一循环 `post_wait()` / `stop()` / `destroy()` | 阻塞即堵住整条队列（同循环其余事件全部等待）；worker 线程内 `post_wait()` 自等待由框架检测并降级为就地执行 |
| 回调不得抛异常（框架已 try/catch 并记错误日志 `"onDone threw, what: ..."`，用户仍须自约） | 异常被吞掉只留日志，业务错误可能被掩盖 |
| 回调捕获的对象生命周期须覆盖执行：成员函数推荐 `self.weak_func(...)` 弱绑定，对象引用用 `weakref` 或值捕获 | 对象先于回调销毁即为悬垂引用（未定义行为） |
| 不得与 `post_wait()` 同时使用 | 同时设置时 `post_wait()` 不发请求，直接返回 `Invalid` `"post_wait() takes no on_done(), read the returned Response"` |

## 注意事项

- 同一循环内事件按 FIFO 顺序执行，不同循环之间彼此并行。
- **同名 `start()` 不重建**：复用既有实例并触发其启动（用于停止后续跑），本次累积的 `handle_fn`/`msg_name` **不生效**；仅新循环名会创建循环并绑定默认处理函数。
- 投递事件未携带 `handle_fn` 时回落到循环默认处理函数；两者皆空则结果为 `Failed` `"event has no handler bound"`（经 `on_done` 回传或 `post_wait` 返回）。
- 失败契约（`Failed`）：循环不存在 `"event loop '<name>' does not exist"`（stop/destroy/post/post_wait/info 五处，伴随同文案 WARN 诊断日志）；已停止（未销毁）时投递 `"event loop '<name>' not running, post rejected"`，`post_wait` 同族消息 `"event loop '<name>' not running, post wait rejected"`；处理器 `unpack` 判假时返回 `"msg is not <类型名>, got '<实际类型>'"`（无诊断日志；发送侧不校验，见 [YomkMsg.md](YomkMsg.md#载荷契约任意载荷端点自守卫)）。
- `post()` 收敛为三态 `ResStatus`（仅入队标记）；执行结果经 `.on_done(cb)` 交付；`post_wait()` 返回处理函数的 `Response` 原样透传（无包装层），或裸链 `server().url("/YomkEventLoop/post_wait").msg(EventOpts(...)).request()` 直取同一 Response。
- 单查 `info()` 的 `data` 为 `EventLoopEntryInfo`：`loop_name`、`running`（worker 运行中）、`pending_count`（积压事件数）、`has_default_handle_func`、`msg_name`、`next_tags`（队列头起最多 n 条 tag，空串保留）。
- 工作线程内调用 `post_wait` 会触发死锁自检：直接在本线程执行当前事件并就地返回结果（诊断日志 `"EventLoop: <loop名> post wait in worker thread detected deadlock..."`，携带循环名）。
- 服务成员函数注册为事件处理函数或 `on_done` 回调时须用 `self.weak_func(...)` 弱绑定，见 [YomkServer.md](YomkServer.md) 弱绑定一节。
- URL 常量池：裸链端点建议用 `yomk.url.event_loop` 的 `LOOP_START/LOOP_STOP/LOOP_POST/LOOP_POST_WAIT/LOOP_DESTROY/LOOP_LOOPS/LOOP_ENTRY_INFO/LOOP_ALL`（与 C++ `YomkEventLoopUrl.h` 逐字一致），如 `server().url(LOOP_POST_WAIT).msg(EventOpts(...)).request()`。
- 诊断契约（对齐 C++）：not-found 为 WARN；同名 `start()` 在循环**已运行**时为 INFO（`"event loop already running, start is idempotent"`），停止后续跑（复用停启续跑场景）不记诊断；工作线程异常为 ERROR（`"EventLoop: <name> exec event id: <id> caught, ..."`）；on_done 回调异常为 ERROR（`"onDone threw, what: ..."`）；循环未运行仅由返回码承载，无诊断日志。

## 完整示例

完整可运行演示见 `examples/ExampleYomkEventLoop.py`（机械臂产线场景组合覆盖 start/post/on_done/post_wait/stop/destroy 全生命周期与内省，读运行输出即可理解每个调用）。
