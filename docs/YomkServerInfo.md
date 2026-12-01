# YomkServerInfo(服务自省)

服务自省：运行期查询服务拓扑、功能函数清单与期望消息类型，方便调试与运维。内置服务，随 `yomk::server().init()` 自动启动、开箱即用；查询全部经内省域入口 `yomk::srv_info()`（`YomkServerInfoApi.h`）的读终结链发出。

## 适用与不适用

✅ 适合：
- 调试与运维期查询：服务清单、函数清单、期望消息类型名、函数说明
- 运维脚本/工具对接：返回结构化 `Response`，数据在 `data`，可程序化消费

❌ 不适合：
- 修改运行状态（纯只读域，无任何写终结）
- 期望消息类型名作访问控制（仅元数据，不拦截调用）

> 前置概念：`installFunc` 第三参、函数池 `msg_name` / `description` 等声明处元数据如何进入内省，见下文「说明」；服务总线概念见 [YomkServer.md](YomkServer.md)。

## 链式语法速查

| 场景 | 链 | 返回 |
|---|---|---|
| 全部服务名 | `yomk::srv_info().services()` | `Response`，`data` 为 StringArray 名清单 |
| 指定服务的函数清单 | `yomk::srv_info().srv_name("/服务名").functions()` | `Response` 携带 FunctionEntryInfoList 结构化清单（`msg` 恒 "ok"；服务不存在时为空清单） |
| 单函数元信息 | `yomk::srv_info().fn_url("/服务名/函数名").info()` | `Response` 携带结构化 FunctionEntryInfo 包（`msg` 恒 "ok"，数据在 `data`） |
| 全量服务拓扑 | `yomk::srv_info().all()` | `Response` 携带 ServiceInfoList 层级包（`msg` 恒 "ok"）：每项 `serviceName` 服务名 + `funcs` 函数元信息列表 |
| 版本号 | `yomk::srv_info().version()` | 模块版本串（编译期常量，不经请求通道，返回 `std::string`） |

结构化函数元信息 `FunctionEntryInfo` 字段：`funcName`（路由名，带 `/` 前缀）、`msgName`（期望消息类型名，未声明为空）、`description`（函数说明，未声明为空）。

> 以下为用法片段（假设框架已 `init()`）；完整可编译、带 main 的程序见文末「完整示例」。

## 使用示例

```cpp
yomk::server().init();
yomk::server().srv<MyService>().create();

yomk::srv_info().services();                                   // 全部服务名清单
yomk::srv_info().srv_name("/MyService").functions();           // 指定服务的函数清单（FunctionEntryInfoList）
yomk::srv_info().fn_url("/MyService/hello").info();             // 单个函数元信息（FunctionEntryInfo）
yomk::srv_info().all();                                        // 全量服务拓扑（服务 → 函数）
```

## 说明

- 期望消息类型名通过声明处元数据进入内省：`installFunc("/x", &C::m, yomk::msgs::Msg::kTypeName)` 第三参、`yomk::fn_pool().msg_name(m)`、`yomk::event_loop().msg_name(m)`，一律引用 `T::kTypeName`（禁止手写字符串），仅作内省元数据，不影响调用。
- 函数说明通过 `installFunc` 第四参或 `yomk::fn_pool().description(d)` 声明（自由字符串，内容使用者自定义，框架透传不解析）；`fn_url(...).info()` 与函数池单查 `fn_pool().fn_name(name).info()` 命中均返回结构化 FunctionEntryInfo 包。
- 各内置模块另有模块级自省链：

| 模块 | 自省链 |
|---|---|
| 日志 | `yomk::log_mgr().console()/file().loggers()`、`.console(name)/.file(name).info()`、`.status()`、`yomk::log_mgr().all()`（见 [YomkLogger.md](YomkLogger.md)） |
| 上下文 | `yomk::ctx().keys()`、`.key(k).info()`、`.groups()`、`.all()`（见 [YomkContext.md](YomkContext.md)） |
| 事件循环 | `yomk::event_loop().loops()`、`.loop(name).info()`、`.all()`（见 [YomkEventLoop.md](YomkEventLoop.md)） |
| 函数池 | `yomk::fn_pool().fn_names()`、`.fn_name(name).info()`、`.all()`（见 [YomkFunctionPool.md](YomkFunctionPool.md)） |

## 常见问题 FAQ

- **服务不存在时 `functions()` 返回什么？** `msg` 恒 "ok"、清单为空——不区分"服务不存在"与"服务存在但未注册函数"，需要精确归因请配合 `services()` 先查服务名。
- **为什么查不到 `msgName` / `description`？** 声明处未提供（均为可选元数据）：`installFunc` 第三/四参、函数池 `msg_name()` / `description()`、事件循环 `msg_name()`。

## 相关跳转

- [服务总线](YomkServer.md)：`installFunc` 声明期望消息类型名与函数说明的来源
- [函数池](YomkFunctionPool.md) / [事件循环](YomkEventLoop.md)：`msg_name()` / `description()` 元数据声明

## 完整示例

完整可运行演示见 `examples/ExampleYomkServerInfo.cpp`（6 个机械臂产线场景小示例 showArmXXX 覆盖全部服务自省 API，读运行输出即可理解每个调用）。
