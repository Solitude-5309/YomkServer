# YomkLogger(日志系统)

框架内置开箱即用的控制台与文件日志输出：六级级别开关（Trace / Debug / Info / Warn / Error / Fatal，严重度升序）、自定义 tag、日志代理拦截、位置前缀开关与日志器自省。随 `yomk::server().init()` 自动启动。能力分两个域入口：**发射**走 `yomk::log()`（写一条日志），**管理**走 `yomk::log_mgr()`（门控 / 代理 / 前缀 / 文件日志器生命周期 / 内省）。

## 适用与不适用

✅ 适合：
- 进程内诊断日志：控制台 + 文件双路输出、六级门控、代理拦截、调用行定位
- 按业务分层（tag）与按器管理（门控 / 内省归因）

❌ 不适合：
- 集中式/结构化日志采集（无 JSON 模板、无网络上报）
- 跨进程日志汇聚（进程内日志系统）

> 前置概念：[服务总线](YomkServer.md)——发射与管理链最终都经请求域投递至 Logger 内置服务；随 `yomk::server().init()` 自动启动。

## 发射链（yomk::log()）

`info / warn / error / debug / trace / fatal` 六个级别方法 × 模板参数包（参数逐个追加，无上限，`bool` 输出 `true/false`），终结返回三态 `ResStatus`（未初始化 `Invalid`）。域入口在**调用行**捕获位置前缀，须单表达式内联使用、不可缓存。

| 链 | 行为 |
|---|---|
| `yomk::log().info(args...)` | 主控制台输出，tag 缺省 `main`（tag 即控制台日志器名，首次使用自动创建） |
| `yomk::log().tag(t).info(args...)` | 指定 tag |
| `yomk::log().to_file(name).info(args...)` | 写入具名文件日志器（`LogOpts` 六方法同理）；`.tag(t)` 可叠加；未知名返回 `Failed`，**不惰性创建**——文件日志器须先经 `log_mgr().dir().file().create()` 创建 |

输出行格式：`[YYYY-MM-DD HH:MM:SS.mmm] [级别] [tag] [位置前缀] 内容`，级别标签定宽 5（如 `[INFO ]`）保证纵向对齐；位置前缀默认仅行号：

```text
[2026-11-06 10:00:00.000] [INFO ] [main] [42] server port: 8080
```

## 管理链（yomk::log_mgr()）速查

### 级别门控（console / file 两套完全独立；输出/落盘取两级 AND）

| 链 | 说明 |
|---|---|
| `yomk::log_mgr().console(name).level(lv).enable()` / `.disable()` | 控制台门控；`name` 省略/空 = 全局主闸（框架全局），具名 = 仅该日志器（逐器门控，未命中 `Failed`，不惰性创建）；`.level(lv)` 缺省 `Info` |
| `yomk::log_mgr().file(name).level(lv).enable()` / `.disable()` | 文件侧同理：无具名 = 文件全局主闸，具名 = 逐器门控 |

### 代理拦截与位置前缀

| 链 | 说明 |
|---|---|
| `yomk::log_mgr().console().proxy(fn).apply()` | 控制台代理：回调收 `const yomk::payload::LogOpts&`，返回 `false` 消费该条不再默认输出、`true` 穿透走框架打印；`nullptr` 卸载恢复默认 |
| `yomk::log_mgr().file().proxy(fn).apply()` | 文件代理同理（`false` 该条不落盘）；与控制台代理相互独立 |
| `yomk::log_mgr().location().show_file(on).show_line(on).show_func(on).apply()` | 位置前缀三开关（进程级，控制台与文件同时生效；初值承接当前状态，一次性落定，`apply()` 恒 `Succeeded`）。前缀按 `[file:line:func]` 以 `:` 拼接，关断的段整体省略：默认仅行号 `[N]`；开文件+行号 `[main.cpp:N]`；三项全关无前缀 |

### 文件日志器生命周期

| 链 | 说明 |
|---|---|
| `yomk::log_mgr().dir(d).file(name).create()` | 创建文件日志器；`.dir()` 须先于 `.file()` 累积；空名/空目录 `Invalid`，同名重复创建 `Failed` |
| `yomk::log_mgr().file(name).flush()` | 将该日志器内存缓冲落盘；未知名 `Failed` |
| `yomk::log_mgr().file(name).remove()` | 删除日志器（同名 console + file 两表一并清除，两表皆未命中 `Failed`；**不删除磁盘 `.log` 文件**）；释放时自动落盘 |

### 内省

| 链 | 说明 |
|---|---|
| `yomk::log_mgr().console().loggers()` / `.file().loggers()` | 该类型全部日志器名（StringArray 字典序） |
| `yomk::log_mgr().console(name).info()` / `.file(name).info()` | 单器状态 `LoggerEntryInfo`（两表允许同名，须按类型精确单查；未注册 `Failed`） |
| `yomk::log_mgr().console().status()` / `.file().status()` | 全局主闸状态 `LoggerStatus`（六级别开关 + `proxyOn`；与逐器门控层相互独立） |
| `yomk::log_mgr().all()` | 全部日志器及逐器门控状态（LoggerEntryInfoList；每条内嵌 `LoggerStatus` 状态段为该器门控层真值） |

版本号：`yomk::log_mgr().version()` → log 模块版本串（编译期常量，不经请求通道）。

> 以下为用法片段（假设框架已 `init()`）；完整可编译、带 main 的程序见文末「完整示例」。

## 使用示例

```cpp
yomk::server().init();

// 控制台发射
yomk::log().info("server port:", 8080);
yomk::log().tag("Network").warn("resource running low");
yomk::log().error("failed to connect:", false);        // bool 输出 false

// 文件日志：先创建，再经 to_file 写入，最后显式刷盘
yomk::log_mgr().dir("./logs").file("app").create();
yomk::log().to_file("app").info("app started");
yomk::log_mgr().file("app").flush();

// 门控：关控制台全局 DEBUG，再单独恢复 Network 器的 DEBUG（两级 AND 都开才输出）
yomk::log_mgr().console().level(yomk::payload::LogLevel::Debug).disable();
yomk::log_mgr().console("Network").level(yomk::payload::LogLevel::Debug).enable();

// 代理：拦截全部 Debug 不进控制台
yomk::log_mgr().console().proxy([](const yomk::payload::LogOpts& log) {
    return log.level != yomk::payload::LogLevel::Debug;   // false 消费该条
}).apply();
yomk::log_mgr().console().proxy(nullptr).apply();           // 卸载代理，恢复默认

// 位置前缀：文件+行号+函数
yomk::log_mgr().location().show_file(true).show_func(true).apply();

// 清理
yomk::log_mgr().file("app").remove();
```

## 注意事项

> ⚠️ **Warning**：发射链同步阻塞至该条受理完成；高频路径先门控再发射。

- 门控/代理在受理内生效；返回 `ResStatus` 表示该条已被受理。
- 两级门控并联：全局主闸（`console()/file()` 空名形态）与逐器门控（具名形态）做 AND；控制台开关只影响控制台、文件开关只影响文件。具名门控未命中日志器返回 `Failed`，不惰性创建。
- 内省归因：`info`/`all()` 条目报**逐器门控层**真值（未做具名开关恒全 on）；条目 on 但无输出/未落盘时，查 `console()/file().status()` 确认对应侧**全局主闸**——两层状态各自独立，可唯一归因。
- tag 即控制台日志器名、首次使用自动创建；文件日志器必须先 `create()`，向未知名发射返回 `Failed`。
- 代理回调返回 `false` = 消费该条（控制台不再输出 / 文件不落盘），`true` = 穿透走框架默认行为；控制台与文件代理各自独立，`nullptr` 卸载。
- `log()` 域入口在调用行捕获位置信息，链须单表达式内联，缓存 builder 会导致位置前缀记录在缓存行而非使用行。

## 常见问题 FAQ

- **日志没输出/没落盘怎么排查？** 两级门控 AND 归因：`info()` / `all()` 条目报逐器门控层真值，`console()/file().status()` 报对应侧全局主闸，两层独立、唯一归因；另确认该条未被代理消费（代理返回 `false` 即不再输出/落盘）。
- **`to_file()` 未知名为什么返回 `Failed`？** 文件日志器不惰性创建——须先 `log_mgr().dir().file().create()`，向未知名发射直接失败。
- **tag 需要预先创建吗？** 控制台 tag 首次使用自动创建；文件日志器必须显式 `create()`。

## 相关跳转

- [服务总线](YomkServer.md)：发射/管理链底层的请求通道与弱绑定（代理、monitor 类回调同样注意弱绑定）
- [共享上下文](YomkContext.md)：需要"日志事件触发业务联动"时，可在代理回调内写上下文/发请求

## 完整示例

完整可运行演示见 `examples/ExampleYomkLogger.cpp`（6 个机械臂产线场景小示例 showArmXXX 覆盖全部日志 API——含两级开关与双代理演示，读运行输出即可理解每个调用）。
