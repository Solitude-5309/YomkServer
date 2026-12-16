---
name: yomkserver-modular
description: 基于 YomkServer 框架（一切皆服务，一切皆请求）的模块化 C++17 开发。触发场景：创建 YomkServer 工程（"创建工程"、"新建项目"、"create a project"）、创建扩展库、编写服务、Context 全局状态、EventLoop 事件循环、FunctionPool 公共函数、Logger 日志、内省调试（yomk::server/srv_info/log/log_mgr/ctx/event_loop/fn_pool）。仅用于基于 YomkServer 框架的开发，不适用于与 YomkServer 无关的普通 C++ 工程或问题。
---

# YomkServer 模块化编程框架

## 分发与适用版本

- 本 skill 面向基于 YomkServer 开发的下游用户（人类开发者与 AI 助手），**可被下游工程携带使用**：`template/`、`examples/`、`test/run_*.sh` 质量工具均属框架仓库（YomkServer 仓库），下游仓库中不存在属正常现象，不影响本 skill 的使用（生成工程时按 examples.md 逐文件生成即可）。
- **适用 YomkServer ≥ 3.9.1**（verified 2026-12-02）；框架破坏性变更时本 skill 随框架版本同步升级。
- **前置条件**：Ubuntu 22.04、C++17 编译器、CMake ≥ 3.14、YomkServer 已安装且环境变量 `YOMK_PREFIX_PATH` 已指向安装路径（由框架 `build_ubuntu.sh` 安装时自动配置）；`sudo` 仅安装阶段需要（写 `/etc/ld.so.conf.d` 与 `ldconfig`）。
- **已验证编译器**：GCC 9~13 / Clang 11~15（Ubuntu 22.04）、MSVC v141 / v142 / v143 / v145（Windows，VS2017~VS2026），均通过完整构建 + 全量测试；下游任选其一即可，构建指定方式与完整矩阵见框架仓库 README「跨平台编译测试矩阵」。
- frontmatter description 中的英文片段为 AI 检索触发词，正文知识均为中文。

## 文档导读

三文件分工：**SKILL.md**（本文件）= 工作流与约定（做什么、按什么规则做）；**[reference.md](reference.md)** = API 契约速查（签名/返回/失败契约/并发语义）；**[examples.md](examples.md)** = 完整文件内容与运行输出（照抄可编译、对照可核验）。按下方「需求导航」直达对应章节。

## 框架概述

基于 C++17 的模块化服务框架，核心理念：**「一切皆服务，一切皆请求」**。

| 组件 | 职责 | 域入口 |
|------|------|--------|
| **YomkServer** | 服务容器，管理生命周期 | `yomk::server()` |
| **YomkServerInfo** | 服务拓扑内省（服务/函数元信息查询） | `yomk::srv_info()` |
| **YomkService** | 功能模块单元，通过 URL `/服务名/功能名` 访问 | （经 server 域注册/请求） |
| **YomkContext** | 全局 K-V 状态管理（Checker 防非法迁移、Monitor 监听变更） | `yomk::ctx()` |
| **YomkEventLoop** | 线程隔离事件循环（同循环顺序执行、不同循环并行） | `yomk::event_loop()` |
| **YomkFunctionPool** | 动态函数池（运行时注册/热替换） | `yomk::fn_pool()` |
| **YomkLogger** | 多级别、多输出日志 | 发射 `yomk::log()` / 管理 `yomk::log_mgr()` |

- 按模块头导入（无伞形聚合头）：`<yomk/server/YomkServerApi.h>`（`yomk::server()`）、`<yomk/srv_info/YomkServerInfoApi.h>`（`yomk::srv_info()`）、`<yomk/log/YomkLoggerApi.h>`（`yomk::log()` / `yomk::log_mgr()`）、`<yomk/ctx/YomkContextApi.h>`（`yomk::ctx()`）、`<yomk/event_loop/YomkEventLoopApi.h>`（`yomk::event_loop()`）、`<yomk/fn_pool/YomkFunctionPoolApi.h>`（`yomk::fn_pool()`）
- 消息：`<yomk/msg/YomkMsg.h>` 提供 `YOMK_DEFINE_MSG` 与 `yomk::msgs::unpack`；标准类型见 `<yomk/msg/YomkStdMsg.h>`，核心载荷消息见 `<yomk/server/YomkServerMsg.h>`，模块专属消息/载荷见 `<yomk/{ctx,event_loop,fn_pool,log,srv_info}/Yomk{Module}Msg.h>` / `Yomk{Module}Payload.h`
- API 形态为**链式调用**：累积环节返回 builder 自身、终结环节执行并返回结果；单条链在一个表达式内内联使用（builder 持 `string_view`，缓存跨语句即悬垂）
- 命名空间：载荷类型（`Response`/`ResStatus`/`LogLevel` 等）位于 `yomk::payload`，服务实现内惯用 `using namespace yomk::payload;`；`YOMK_DEFINE_MSG` 生成类型位于 `yomk::msgs`

各环节完整签名、返回值与失败契约见 [reference.md](reference.md)。

## 快速上手（端到端）

从零到跑通的最短路径（人类用户线性走完即完成首次集成；AI 生成代理按任务一/二/三的执行指令工作）：

1. **生成工程**：按任务一生成 `MyProject/` 完整骨架（或复制框架仓库 `template/project/`，排除 `build/`、`install/` 构建产物）
2. **编译**：`source MyProject/build_ubuntu.sh`——免交互，前置路径直接取环境变量 `YOMK_PREFIX_PATH`（未检测到报错退出），编译+安装到工程 `install/`
3. **运行**：`./install/bin/MyProject`（或 `source install/setup.bash` 后直接 `MyProject`）——内置服务与 `/ConfigService` 启动日志输出即跑通（真实输出样例见 [examples.md](examples.md) 示例0「运行输出」）
4. **改一行业务**：按任务二给服务加一个端点（载荷/URL 常量/服务方法/init 安装/CMake 源文件五处），重新编译运行，新端点出现在启动日志
5. **核验理解**：对照 [examples.md](examples.md) 各示例「运行输出」块核对链式调用的实际行为

## 需求导航

| 需求 | 入口 |
|---|---|
| 创建新工程 | 任务一（examples.md 示例0） |
| 工程中添加服务/新功能 | 任务二（examples.md 示例1） |
| 全局状态（Context） | [reference.md](reference.md) Context 域（examples.md 示例2） |
| 事件循环（EventLoop） | [reference.md](reference.md) EventLoop 域（示例3） |
| 公共函数池（FunctionPool） | [reference.md](reference.md) FunctionPool 域（示例4） |
| 日志（Logger） | [reference.md](reference.md) Logger 域（示例6） |
| 调试/内省 | 任务二「服务内省」+ reference.md srv_info 域（示例5） |
| 创建独立扩展库 | 任务三（examples.md 示例7） |
| 优雅关闭/服务删除/弱绑定 | 任务二对应小节 + reference.md server 域 |
| 编译/运行报错 | 「排错速查」+ reference.md 失败契约表 |
| API 签名/返回/并发语义/失败契约 | [reference.md](reference.md) |
| 完整文件内容/运行输出 | [examples.md](examples.md) |

## 任务一：生成工程模板

**触发条件**：当用户说"创建工程"、"新建项目"、"create a project"等任何与创建工程相关的请求时。

**强制行为**：**立即**生成完整可编译的工程骨架，**不要询问需求**、**不要列选项**、**不要讨论方案**。

### 步骤

1. **确认工程名**：
   - 如果用户指定了名称（如"创建Yomk工程"），使用该名称
   - 如果用户未指定，使用 `MyProject` 作为默认名

2. **生成完整工程**：
   - 优先复制模板（见下方生成规则），目录不存在时按 [examples.md](examples.md) 示例0 逐文件生成
   - 将 `ProjectName` 替换为用户指定的名称（或 `MyProject`），替换范围见下方「占位符与替换自检清单」
   - 所有文件必须完整生成；验收采用双轨：生成代理环境（无 sudo/非交互）以 configure+build 通过为准（不安装，命令见「验证与质量」），安装运行的完整验收留给具备 sudo 与交互条件的人类用户

3. **告知用户**：
   - 工程已生成在当前位置的 `ProjectName/` 目录下
   - 如何编译：`source ProjectName/build_ubuntu.sh`（免交互，前置路径直接取环境变量 `YOMK_PREFIX_PATH`，未检测到报错退出；该变量由 YomkServer 的 `build_ubuntu.sh` 安装时自动配置）
   - 如何启动：运行 `./install/bin/ProjectName`；或先 `source install/setup.bash`（PATH 已注入 install/bin）后直接运行 `ProjectName`

### 目录结构

```text
ProjectName/
├── main.cpp              // 入口：yomk::server().boot(std::make_unique<MyBoot>(...)).run()
├── boot/
│   ├── MyBoot.h          // 生命周期：before/start/after
│   └── MyBoot.cpp
├── config/
│   └── config.txt        // 配置文件（纯文本 key: value 格式）
├── interfaces/            // 工程对外接口声明：载荷 + 消息包 + URL/描述常量
│   ├── ProjectPayload.h   // 载荷结构体（namespace yomk::payload::prj）
│   ├── ProjectMsg.h       // 消息包注册（YOMK_DEFINE_MSG_NS(prj, ...)，落 yomk::msgs::prj）
│   └── ConfigServiceUrl.h // URL 常量与语义描述常量（installFunc 第三/四参引用）
├── services/
│   └── ConfigService.h/.cpp  // 内置配置服务
├── typedefine/
│   └── TypeDefine.h      // 公共常量/宏/类型
├── test/                 // 单元测试文件
├── scripts/              // 项目辅助脚本
├── build_ubuntu.sh       // 一键编译（免交互，source执行）
├── setup.bash.in         // 环境脚本模板
├── CMakeLists.txt
└── README.md
```

### 关键约定

1. `MyBoot.before()`：推导可执行文件绝对路径（跨平台：Windows `GetModuleFileNameW` / Linux `/proc/self/exe`）得到配置路径，存入 ContextOpts（`yomk::ctx().key(CTX_CONFIG_PATH).value(...).create()`）
2. `MyBoot.start()`：服务创建器映射表 + `m_startSrvNames` 按需启动（`yomk::server().srv_name(srvName).srv_ptr(...).add()`）
3. `MyBoot.after()`：引用 URL 常量（`yomk::url::kCfgLoad` 等，不裸写字符串字面量）调用 `/ConfigService/load` 加载配置、`/get` `/version` 往返、`/YomkServerInfo` 内省消费；末尾各用几行演示异步请求、EventLoop（建循环投一条事件）、FunctionPool（安装一个函数调一次）三项框架要素
4. 安装固定到源码下 `install/`（`bin/ + config/ + setup.bash + setup.bat`）
5. Linux `build_ubuntu.sh` 用 `source` 执行、Windows `build_windows.bat` 直接执行，前置路径均直接取环境变量 `YOMK_PREFIX_PATH`（不交互询问，未检测到报错退出），自动编译+安装+加载环境
6. `setup.bash.in` 不含工程名；`build_ubuntu.sh` 仅成功横幅含 `TemplateProject` 占位（随占位符清单替换）；`CMakeLists.txt`、`main.cpp`、`README.md` 使用用户指定工程名
7. **版本号传递**：`project()` 的 `VERSION` 通过 `target_compile_definitions(${PROJECT_NAME} PRIVATE APP_VERSION="${PROJECT_VERSION}")` 编译期注入，由 `ConfigService` 的 `/version` 接口返回（不放 config.txt），`MyBoot.after()` 请求该接口并输出版本号

### 生成规则（本节为生成代理的执行指令；其余章节面向开发者阅读）

- 优先复制模板：若框架仓库存在 `template/project/`（创建工程）或 `template/extension/`（创建扩展）目录，复制并替换占位符（见下方「占位符与替换自检清单」）——与模板零漂移且省时；**复制时排除 `build/`、`install/` 等构建产物目录**；模板目录不存在时按 [examples.md](examples.md) 逐文件生成
- 完整文件内容参见 [examples.md](examples.md) 示例0
- 将 `ProjectName` 替换为用户指定名称
- 所有文件必须完整生成；验收双轨同步骤 2：代理环境以 configure+build 通过为准，完整验收留给人类用户

### 占位符与替换自检清单（工程）

| 占位符 | 出现位置 | 替换为 |
|---|---|---|
| `ProjectName` / `TemplateProject` | 目录名、`CMakeLists.txt` 的 `project()`、README 标题、`build_ubuntu.sh` 成功横幅 | 工程名（PascalCase） |
| `prj` 命名空间 | `yomk::payload::prj` / `yomk::msgs::prj`（ProjectPayload.h、ProjectMsg.h 及业务代码） | 工程名蛇形全小写 |
| `/ConfigService` 等路由名 | 服务 `name(...)`、启动列表、URL 常量 | 实际服务名（保留 `/` 前缀） |
| `XxxService` / `Xxx` | 新增业务服务的文件名、类名、路由名 | 业务名（PascalCase） |

替换完成后自检（应零命中）：`grep -rn "ProjectName\\|TemplateProject" <工程目录>/`

## 任务二：扩展业务服务

**触发条件**：当用户要求在已有工程中添加服务或新功能时。

在已有工程中添加新服务的标准步骤：

### 步骤

1. **定义载荷与消息包**（`interfaces/ProjectPayload.h` + `interfaces/ProjectMsg.h`）：
```cpp
// ProjectPayload.h：载荷结构体，落 yomk::payload::prj（工程本地，非 SDK 头）
namespace yomk::payload::prj
{
struct MyData { std::string field1; int field2; };
}  // namespace yomk::payload::prj

// ProjectMsg.h：统一注册消息包，类落 yomk::msgs::prj（kTypeName 全限定 "yomk::msgs::prj::MyData"）
YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::MyData, MyData, d);  // 参数: NS, 数据类, 消息名称, 成员变量名
```

2. **定义 URL 与语义描述常量**（`interfaces/XxxServiceUrl.h`，与 SDK 各域 XxxUrl.h 同风格）：
```cpp
namespace yomk::url
{
inline constexpr std::string_view kCfgMyFunc = "/XxxService/my_func";
inline constexpr const char* kCfgMyFuncDesc = R"(
# Overview
端点做什么：一句话语义 + 与相邻端点的边界。

# Inputs
请求包类型与字段；前置参数（路径/缺省值）。

# Outputs
data 负载包类型（无负载写 data 无负载）；成功 msg。

# Behavior
同步/异步、是否阻塞、可观察副作用、执行线程。

# Notes
前置条件、线程安全、生命周期陷阱、失败归因（Invalid=入参非法；Failed=业务未命中/冲突）。
)";
}  // namespace yomk::url
```
3. **创建服务文件**（`services/XxxService.h` + `services/XxxService.cpp`）：
```cpp
// .h
class XxxService : public YomkService {
public:
    XxxService(YomkServer *server);
    virtual ~XxxService() {}
    virtual int init() override;
private:
    yomk::payload::Response myFunc(YomkConstMsgPtr msg);
};

// .cpp
XxxService::XxxService(YomkServer *server) : YomkService(server) { name("/XxxService"); }
int XxxService::init() {
    installFunc("/my_func", &XxxService::myFunc, yomk::msgs::prj::MyData::kTypeName, yomk::url::kCfgMyFuncDesc);
    yomk::log().tag("XxxService::init").info("install func [ /my_func ] to", name());
    return 0;
}
yomk::payload::Response XxxService::myFunc(YomkConstMsgPtr msg) {
    auto data = yomk::msgs::unpack<yomk::msgs::MyData>(msg);  // 解包（失败时结果判假，失败原因经 error() 读取）
    if (!data) { return {yomk::payload::ResStatus::Failed, data.error()}; }
    // 业务逻辑...
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "success");
}
```

4. **注册到 Boot**（`boot/MyBoot.cpp` 的 `start()` 映射表中添加）：
```cpp
{"/XxxService", []() { return new XxxService(yomk::server().instance().get()); }},
```

5. **启动列表添加**（`main.cpp` 中 `run()` 的服务名参数）：
```cpp
yomk::server().boot(std::make_unique<MyBoot>(std::vector<std::string>{"/ConfigService", "/XxxService"})).run();
```

6. **CMakeLists.txt 添加源文件**：
```cmake
add_executable(${PROJECT_NAME}
    ...
    services/XxxService.cpp
)
```

### 跨服务调用

```cpp
// 同步：url → msg → request，单表达式内联
yomk::payload::Response resp = yomk::server().url("/XxxService/my_func")
                                     .msg(yomk::msgs::MyData::shared(MyData{"hello", 1})).request();
// 异步：.async_cb(cb) 切入异步分面，.request() 返回 void，结果经 cb 送达
yomk::server().url("/XxxService/my_func").async_cb([](yomk::payload::Response resp) { })
              .msg(yomk::msgs::MyData::shared(MyData{"hello", 1})).request();
```

### 服务删除与弱绑定回调

```cpp
// 删除服务：后续请求返回 service not found，在途请求安全执行完毕后才析构
int ret = yomk::server().srv_name("/XxxService").remove();   // -1 = 不存在/名称为空/未初始化
```

服务成员函数注册到**外部子系统**（FunctionPool / EventLoop / Context checker·monitor / 异步响应回调）时，**必须**用 `weakFunc(&Class::Method)` 弱绑定，否则服务删除后回调悬垂 this 崩溃；弱绑定判活机制与各回调签名的适配细节见 [reference.md](reference.md) "installFunc / weakFunc"：

```cpp
int XxxService::init() {
    installFunc("/my_func", &XxxService::myFunc, yomk::msgs::prj::MyData::kTypeName, yomk::url::kCfgMyFuncDesc);  // 本服务 funcMap 已自动弱绑定
    // 注册到 FunctionPool：弱绑定，服务删除后回调自动失效
    yomk::fn_pool().fn_name("my_work").fn(weakFunc(&XxxService::myFunc)).install();
    // Context checker/monitor 签名不同，同一 weakFunc 自动适配（键须已存在）：
    // 服务删除后 checker 默认放行（CheckStatus::Accept），monitor 丢弃
    yomk::ctx().key("key").checker_fn(weakFunc(&XxxService::myCheck)).apply();
    yomk::ctx().key("key").monitor_fn(weakFunc(&XxxService::myMonitor)).apply();
    // 异步响应回调同样适用
    yomk::server().url("/OtherService/func").async_cb(weakFunc(&XxxService::onResp)).msg(msg).request();
    return 0;
}
```

- 丢弃语义与判活细节（引用计数 + 注销标志双层判活、`remove()`/同名替换置位注销标志即停、`shutdown()` 走排空不置位）见 [reference.md](reference.md) "installFunc / weakFunc" 与 server 域 `.remove()`/`.shutdown()` 行
- 覆写 `virtual void deinit()` 停止非弱绑定路径的生产者（线程/定时器/外部注册），删除服务时由框架自动调用
- **异步响应回调的生命周期要求**：`.async_cb(cb)` 的 `cb` 框架不自动弱绑定（区别于 `installFunc`），优先用服务成员函数配合 `weakFunc(&Class::Method)`（见上例）；若必须用普通 lambda，捕获对象的生命周期必须覆盖整个异步执行期，不得捕获即将销毁的局部对象引用/指针，尽量值捕获自包含数据

### 优雅关闭（shutdown）

```cpp
// 退出前优雅关闭（幂等，假定主线程）：先停请求池（拒新→排空→join）再逐服务 deinit、清空服务表；
// 关闭后请求返回 service not found，且不支持二次初始化（init 依赖 std::call_once）
yomk::server().shutdown();
```

- `deinit()` 的四个触发时机：`.srv_name(n).remove()` 删除单个服务、`.shutdown()` 关闭全部服务、忘记关闭时服务器析构兜底（避免服务持有的 joinable 线程随析构触发 `std::terminate`）、同名服务被 `.srv_name(n).srv_ptr(s).add()` 替换（旧服务先被锁外 `deinit`，再安装新服务）
- shutdown 返回后无任何异步任务在执行，之后再提交的异步请求被拒绝
- 异步任务应保持轻量，重活经 EventLoopOpts 或业务自建线程处理；请求池大小经 `yomk::server().async_thread(n).init()` 配置（仅首次初始化生效）
- 未显式关闭时退出经 atexit 兜底——排空语义、双池分离与单例清理细节见 [reference.md](reference.md) server 域生命周期表
- 覆写了 `deinit()` 的服务需保证幂等语义友好（重复触发只来自异常使用，但停止线程/释放资源应可重复执行不崩溃）

### 服务内省（调试）

框架内置 `/YomkServerInfo` 服务（随 `.init()` 自动启动），提供调试内省：服务列表、函数列表、单函数类型查询。功能函数安装时第三参声明期望消息类型（引用 `T::kTypeName`，规则见「编程规范」，唯一权威出处为 [reference.md](reference.md)「YOMK_DEFINE_MSG 与解包」），**第四参写功能语义描述**——非强制约束，是让内省消费者不读源码即可理解端点行为的语义澄清。描述常量与 URL 常量同置各自 `XxxUrl.h`（URL 集中在前、描述集中在后按序一一对应，命名对称如 `kCtxCreate`/`kCtxCreateDesc`），installFunc 第四参仅引用常量：

- 文案一律多行 `R"(...)"` 块，固定五章节且顺序不变：`# Overview`（做什么）/ `# Inputs`（载荷字段与前置参数）/ `# Outputs`（status·msg·data）/ `# Behavior`（同步异步·阻塞·副作用·线程上下文）/ `# Notes`（约束·线程安全·生命周期陷阱·失败归因）；某章节无内容时保留标题、正文留空
- 文案须与实现相符，失败按三态归因写在 Notes（Invalid=入参非法，Failed=业务未命中/冲突）；五章节细则与完整惯例以 [reference.md](reference.md) "installFunc / weakFunc" 为唯一权威出处
- 框架全部内置端点均已填写，自定义服务遵循同一格式

内省数据的消费入口为 `yomk::srv_info()` 四个终结（services/functions/info/all；installFunc 第三/四参的可见性已由上文描述惯例覆盖），模板工程 `MyBoot::after()` 末尾提供完整消费演示，完整代码与运行输出见 [examples.md](examples.md) 示例5，返回包结构见 [reference.md](reference.md) srv_info 域：

```cpp
yomk::payload::Response resp = yomk::srv_info().services();                    // 服务清单（StringArray）
resp = yomk::srv_info().srv_name("/XxxService").functions();   // 指定服务函数清单（结构化）
resp = yomk::srv_info().fn_url("/XxxService/my_func").info();  // 单函数元信息
resp = yomk::srv_info().all();                                 // 全量拓扑
```

服务器层内省之外，四个内置模块（Context/EventLoop/FunctionPool/Logger）均在各域入口上提供模块内层内省（列表/单条元信息/全量——均返回结构化包），返回数据形态与示例见 [reference.md](reference.md) 对应小节与 [examples.md](examples.md) 示例5。

## 任务三：创建扩展库

当用户要求创建独立扩展时，**必须**生成完整可编译运行的扩展骨架。扩展编译为共享库（`.so`），支持 CMake `find_package()` 被其他工程引用。

### 目录结构

```text
ExtensionName/
├── include/
│   └── xxx/                 // 小写扩展名目录，安装后对外引用统一 <yomk/<扩展名小写>/...>（与 SDK 各域共用 <prefix>/include 同一 include 根）
│       ├── XxxService.h     // 对外接口头文件（服务类声明，落 yomk::service::ext；内部头文件放 src/）
│       ├── XxxApi.h         // 模块 API：链式域入口（四件套，参考 include/yomk 各域设计）
│       ├── XxxMsg.h         // 模块消息包目录（YOMK_DEFINE_MSG_NS，消息落 yomk::msgs::ext）
│       ├── XxxPayload.h     // 模块专属载荷目录（namespace yomk::payload::ext）
│       └── XxxUrl.h         // 模块 URL 常量（namespace yomk::url::ext）
├── src/
│   └── XxxService.cpp      // 服务实现
├── test/
│   ├── CMakeLists.txt      // 测试程序构建
│   └── TestXxx.cpp         // 测试程序
├── cmake/
│   └── ProjectConfig.cmake.in  // CMake 导出配置模板
├── build_ubuntu.sh         // 一键编译（安装路径免交互，支持编译测试）
├── CMakeLists.txt
└── README.md
```

### 关键约定

1. 编译为 `SHARED` 库，实现放 `src/`。**头文件分层（推荐规则，默认遵循）**：`include/` 只放导出给下游的对外接口头文件（服务类声明），内部头文件（辅助类、内部数据结构等实现细节）直接放 `src/`——`install(DIRECTORY include/ ...)` 只安装 `include/` 内容，内部细节对下游不可见；项目习惯统一放 `include/` 亦可
2. CMake 使用 `configure_package_config_file` + `install(EXPORT ...)` 导出配置。
   - **Config 模板防污染**：`ProjectConfig.cmake.in` 必须在 `find_dependency()` **之前**用 `@PACKAGE_INCLUDE_INSTALL_DIR@`/`@PACKAGE_LIB_INSTALL_DIR@` 把路径固化到私有变量；路径检查用内联 `foreach` 而非 `set_and_check` 宏。否则依赖包配置会覆盖全局 `PACKAGE_PREFIX_DIR` 与同名宏，导致 `find_package` 报路径不存在或静默指向错误前缀（模板见 examples.md 示例7）
   - **第三方依赖传递**：扩展以 PUBLIC 链接的额外第三方库分两类——自带 CMake 包的，Config 模板必须在 `find_dependency(YomkServer)` 后追加 `find_dependency(<第三方包>)`，否则下游链接扩展 target 会因找不到库而失败；不带包、仅以裸库名 `-l` 链接的，导出配置不记录它，由下游/测试工程用 `link_directories(${extension_LIB_DIR})` 补库搜索路径（变量名 = `<包名>_LIB_DIR`，包名 = `project()` 名 = 扩展名蛇形小写）
3. 安装后其他工程可通过 `find_package(extension)` 引用（包名 = `project()` 名 = 扩展名蛇形小写）。
   - **编译验证只走 `source build_ubuntu.sh`**（安装路径免交互：前置路径与安装路径均直接取 `$YOMK_PREFIX_PATH`，把扩展安装进 YomkServer 的安装目录）；README 编译章节只保留这条命令，不得提供安装到其他路径的替代命令（理由见下条 include 路径说明：双路径安装产生找不到头的第二安装态）
   - **include 路径说明**：导出 target 不含 include 路径是设计如此，头文件路径由 `YomkServer::YomkServer` 的 INTERFACE include 统一提供；若把扩展安装到扩展自己的 install/，测试程序会因 `#include <yomk/xxx/XxxService.h>`（小写扩展名目录）找不到头文件而编译失败
4. `build_ubuntu.sh` 支持可选编译测试程序（`test/` 有独立 CMakeLists）
5. **扩展库注册系统动态库缓存**：`build_ubuntu.sh` 安装完成后必须将 `${INSTALL_DIR}/lib` 幂等注册到 `/etc/ld.so.conf.d/yomk.conf` 并 `sudo ldconfig` 刷新缓存——写 `/etc` 与刷新缓存恒需 sudo，新增 so 不会自动进入 ld.so.cache，不注册则新终端找不到扩展 so（会话级 `export LD_LIBRARY_PATH` 新终端即失效，不可代替）；脚本细节（复用 yomk.conf、`grep -qxF` 判重）见 [examples.md](examples.md) 示例7 `build_ubuntu.sh`
6. 测试程序经 `yomk::server().init()` 初始化后，用 `yomk::server().srv<XxxService>().create()` 注册扩展服务（或 `.srv_name(n).srv_ptr(new XxxService(...)).add()`）并验证功能
7. **测试程序只编译不安装**：测试程序仅供扩展开发验证使用，由 `build_ubuntu.sh` 编译到扩展根下唯一构建树的 `build/test/`（不加 `--target install`、不设 `CMAKE_INSTALL_PREFIX`），不随扩展安装；`test/` 下不生成 build 目录，test/CMakeLists.txt 不添加 install 规则
8. **模板接口最小化**：模板服务默认只包含 `/version` 与 `/echo` 两个接口（方法名 `version`/`echo`，不带 `get` 前缀）：`/version` 演示无包只读查询，`/echo` 演示带包消息往返与 unpack 失败分支；不生成任何其他示例业务接口（如加减乘除）；业务功能通过「继续扩展」添加
9. **数据源无关原则**：扩展只负责处理逻辑，不关心数据来源。所有外部数据（如文件内容、路径等）必须通过请求参数传入，扩展内部不硬编码任何数据源
10. **版本号传递**：`project()` 的 `VERSION` 通过 `target_compile_definitions(${PROJECT_NAME} PRIVATE XXX_VERSION="${PROJECT_VERSION}")` 编译期注入版本宏，`/version` 接口内以字符串拼接返回（用小写扩展名），如 `"extension v" EXTENSION_VERSION`
11. **README 使用示例完整可复制**：README 使用示例必须提供完整的 main.cpp（含 include、`yomk::server().init()`、`yomk::server().srv<XxxService>().create()` 注册扩展服务、请求与输出），用户复制后即可编译运行；不得只提供请求代码片段
12. **模块四件套**：对外头文件按 SDK `include/yomk/` 各域同一设计组织，四件 + 服务类同落扩展专属子命名空间：
    - `XxxUrl.h`：`namespace yomk::url::ext` 子命名空间 URL 常量，`inline constexpr std::string_view`；常量名一律 `k` 前缀 + PascalCase（`kVersion`），域由命名空间表达、不再自我前缀；语义描述常量同名 + `Desc`（`kVersionDesc`）
    - `XxxPayload.h`：扩展专属载荷，`namespace yomk::payload::ext`
    - `XxxMsg.h`：扩展专属消息包，`YOMK_DEFINE_MSG_NS` 声明，消息类落 `yomk::msgs::ext` 子命名空间、kTypeName 全限定
    - `XxxApi.h`：链式域入口 `yomk::ext()` 形态，Builder 落 `yomk::detail::ext`；Api 头是模块自己的 API，只写本模块业务的终结方法，不重复封装通用请求链；可以完全不写 API 方法，但须在 Api 文件注释写清统一调用方式及 url 的功能作用（如 `yomk::server().url(yomk::url::ext::kVersion).request()`）；模板内置无参终结 `version()` 与带参终结 `echo(req)`（`yomk::ext().echo(req)` 形态）
    - 服务类落 `yomk::service::ext`（如 `yomk::service::ext::ExtensionService`）；不落 `yomk::ext`——其为链式入口函数，函数与命名空间不可同名，故服务域独立取名
    - 完整形态见框架仓库 `template/extension/include/extension/Extension{Url,Payload,Msg,Api}.h`；模板内置 echo 业务的 `ExtEchoReq`/`ExtEchoRsp` 载荷与同名消息，均在 `/echo` 业务中实际使用（零死代码，新增业务时按同形式追加）
    - 请求一律优先使用统一请求接口 `yomk::server().url(<url>).request()`，扩展终结方法仅是其上的薄封装，屏蔽裸 URL、不另造请求通道。**请求链一律引用 url 常量、不裸写 URL 字符串字面量**（含测试程序与使用示例；SDK 内置域常量在 `yomk::url` 根，扩展常量落 `yomk::url::ext` 子命名空间）

### 生成规则（本节为生成代理的执行指令；其余章节面向开发者阅读）

- 优先复制模板：若框架仓库存在 `template/extension/` 目录，复制并替换占位符（见下方「占位符与替换自检清单（扩展）」）——与模板零漂移且省时；**复制时排除 `build/`、`install/` 等构建产物目录**；模板目录不存在时按 [examples.md](examples.md) 逐文件生成
- 完整文件内容参见 [examples.md](examples.md) 示例7
- 按「占位符与替换自检清单（扩展）」替换占位符：包名/目录名/命名空间段用扩展名蛇形小写，类名/文件名/README 用扩展名 PascalCase
- 所有文件必须完整生成；验收双轨同任务一步骤 2：代理环境以 configure+build 通过为准（不安装），完整验收（安装+运行）留给具备 sudo 与交互条件的人类用户

### 占位符与替换自检清单（扩展）

| 占位符 | 出现位置 | 替换为 |
|---|---|---|
| `ExtensionName` | 扩展根目录名、服务类名（`ExtensionService`）、服务路由（`/ExtensionService`）、README 标题 | 扩展名（PascalCase） |
| `extension` 包名 | 主 `CMakeLists.txt` 的 `project()`、下游 `find_package(extension)`、include 子目录、`build_ubuntu.sh` 的 `PROJECT_NAME`、导出 target（`extension::extension`）、`${extension_LIB_DIR}` 变量前缀 | 扩展名蛇形小写 |
| `ext` 命名空间段 | `yomk::url::ext` / `yomk::payload::ext` / `yomk::msgs::ext` / `yomk::service::ext` / `yomk::detail::ext` | 扩展名蛇形小写 |
| `TestExtension` | `test/CMakeLists.txt` 的 `project()`、测试可执行名 | `Test<扩展名>`（PascalCase） |
| `EXTENSION_VERSION` 版本宏 | `target_compile_definitions` 注入、`/version` 接口内拼接 | `<扩展名全大写>_VERSION` |

替换完成后自检（应零命中）：`grep -rn "ExtensionName" <扩展目录>/`

### 继续扩展

在已有扩展中添加新功能：

1. **模块四件套补声明**：`XxxUrl.h` 加 URL 常量与语义描述常量（URL 集中在前、描述集中在后按序一一对应，命名对称 `<常量名>` 与 `<常量名>Desc`，如 `kVersion`/`kVersionDesc`，格式见下文内省小节；请求链一律引用常量，不裸写 URL 字符串字面量）、`XxxPayload.h`/`XxxMsg.h` 加载荷/消息包（模板 echo 业务的 `ExtEchoReq`/`ExtEchoRsp` 即形态范例，按同形式追加）、`XxxApi.h` 加终结方法（如 `yomk::ext().task(req).submit()` 形态）；不写终结方法时，须在 Api 文件注释写清 `yomk::server().url(<url>).request()` 统一调用方式及 url 功能作用
2. **对外接口头文件添加方法声明**（`include/XxxService.h`，类落 `yomk::service::ext`；仅内部使用的声明放 `src/` 内部头文件）
3. **实现添加功能函数**（`src/XxxService.cpp`）：`installFunc` + 实现
4. **测试程序添加测试用例**（`test/TestXxx.cpp`）

## 编程规范

### YOMK_DEFINE_MSG 消息包

```cpp
YOMK_DEFINE_MSG(数据类, 消息名称, 成员名);  // 在命名空间外定义
```
消息名称由用户自定义（PascalCase），无固定前缀要求，可与数据类同名（如 `YOMK_DEFINE_MSG(MyData, MyData, d)`）。
- **命名空间策略**：工程自有消息（`interfaces/ProjectPayload.h` + `interfaces/ProjectMsg.h`，工程本地头）用 `YOMK_DEFINE_MSG_NS(prj, 数据类, 消息名称, d)`，载荷落 `yomk::payload::prj`、消息类落 `yomk::msgs::prj` 子命名空间（与框架消息隔离）；扩展库消息（共享 include 根，须与其他扩展隔离）用 `YOMK_DEFINE_MSG_NS(ext, 数据类, 消息名称, d)`，消息类落 `yomk::msgs::ext` 子命名空间；两种形式下声明期望消息类型名一律引用 `T::kTypeName`、禁止手写字符串
- `yomk::msgs::消息名称::shared(数据类实例)` — 创建消息包（类内静态工厂）
- `yomk::msgs::unpack<yomk::msgs::消息名称>(msg)` — 解包模板，返回 `UnpackResult`（命中时判真、`->d` 访问载荷；未命中时结果判假、`error()` 给出失败文案；不抛异常，失败处理由调用方手写）

注意：`YOMK_DEFINE_MSG` 展开生成的真实类型是独立命名空间中的 `yomk::msgs::消息名称` 与 `yomk::msgs::消息名称Ptr`，与 `yomk` 中的载荷/框架类型隔离以避免重名；引用须写全名，裸写消息名会报 not declared；解包由 `yomk::msgs::unpack<yomk::msgs::消息名称>` 模板实参承担（类型即名字）。
`shared()` 无法从花括号初始化列表推导模板参数，聚合体入参须显式构造：`shared(MyData{...})`。

内置标准类型（成员名均为 `d`）：`Bool`, `Char`, `UChar`, `Byte`, `Int8`, `Uint8`, `Int16`, `Uint16`, `Int32`, `Uint32`, `Int64`, `Uint64`, `Float32`, `Float64`, `String` 及对应 `XxxArray` 类型（完整清单见 SDK `<yomk/msg/YomkStdMsg.h>` 末段；模块专属消息包见各 `Yomk{Module}Msg.h`）。

### 设计原则

1. 每个 Service 只负责单一业务域
2. 服务间通过 `yomk::server().url(...).request()` 通信，不直接引用
3. 共享状态用 Context，耗时操作用 EventLoop（异步结果用 `.on_done(cb)`、同步结果用 `.post_wait()` 返回值，二者互斥；回调四条硬约束见 [reference.md](reference.md) EventLoop 域），公共函数用 FunctionPool
4. 服务成员函数注册到外部子系统（FunctionPool/EventLoop/Context checker·monitor/异步响应）**必须**用 `weakFunc(&Class::Method)` 弱绑定，服务删除后回调自动失效；本服务 funcMap（`installFunc`）已自动弱绑定——判活机制与各回调签名适配见任务二「服务删除与弱绑定回调」与 [reference.md](reference.md) "installFunc / weakFunc"，此处不重复
5. 载荷/消息包/URL 常量集中 `interfaces/`（ProjectPayload.h + ProjectMsg.h + 按服务分子文件的 XxxUrl.h，installFunc 第三/四参引用），服务实现放 `services/`（按业务分子目录）
6. 配置路径通过 ContextOpts 传递，不用构造参数
7. 扩展库只负责处理逻辑，不关心数据来源，所有外部数据必须通过请求参数传入
8. 返回值语义遵循框架状态码约定：not-found/拒绝用 ResStatus::Failed，参数非法用 ResStatus::Invalid（详见 [reference.md](reference.md) "状态码约定"）

## 验证与质量

生成或修改工程/扩展后，必须自证可编译可运行：

1. **编译验证**：`source build_ubuntu.sh` 走通配置 → 编译 → 安装；运行可执行文件确认内置服务与业务服务日志正常
2. **测试程序**：扩展模板自带 `test/`（独立 main + `[PASS]/[FAIL]` 断言 + Test Summary 汇总，退出码 0/1）；新增业务接口时同步在测试程序中追加用例，`build_ubuntu.sh` 选择编译测试后在 `build/test/` 运行验证
3. **框架质量工具**（框架仓库内，可为生成的工程参考搭建同类能力）：`test/run_tests.sh`（一键全量测试，`--sanitizer asan[,tsan]` 插桩回归、CMake 变量 `-DYOMK_TEST_SANITIZER=off|asan|tsan` 构建期插桩）、`test/run_example.sh`（一键运行 examples/ 全部示例）、`test/run_static_checks.sh`（cppcheck + clang-tidy 零告警门禁）；测试组织范式：`test/` 按模块分子目录，每个被测主题一个独立可执行程序（纯 main + CHECK 断言）。各脚本参数细节见框架仓库 `test/` 内脚本头注释

## 排错速查

报错特征 → 原因 → 修复（运行期契约字符串逐条见 [reference.md](reference.md)「常用失败契约字符串」表）：

| 报错特征 | 原因 | 修复 |
|---|---|---|
| `find_package(YomkServer)` 报路径不存在或静默指向错误前缀 | 第三方包配置覆盖全局 `PACKAGE_PREFIX_DIR`（Config 模板防污染被破坏） | 核对 `ProjectConfig.cmake.in`：路径在 `find_dependency()` 前固化到私有变量、检查用内联 foreach（任务三关键约定 2） |
| `#include <yomk/<扩展名小写>/...>` 找不到头 | 扩展装到扩展自己 install/ 产生第二安装态，头文件不在统一 include 根 | 扩展只安装进 YomkServer 安装目录（任务三关键约定 3） |
| `find_package` 指向陈旧安装目录 | CMake 缓存钉死 `<包>_DIR` | `cmake -U<包>_DIR` 清缓存项，或删 `build/` 重配 |
| 新终端找不到扩展 `.so` | 未注册系统动态库缓存 / 仅会话级 `LD_LIBRARY_PATH`（新终端即失效） | 核对 `/etc/ld.so.conf.d/yomk.conf` 注册与 `sudo ldconfig`（任务三关键约定 5） |
| 运行报 `service not found: ...` | 服务未启动/未注册/名称不符 | 核对 `run()` 启动列表、Boot 映射表与服务 `name()`；用 `/YomkServerInfo` 内省列服务 |
| 运行报 `msg is not ...` | unpack 期望类型与实际消息类型不符 | 核对 `installFunc` 第三参与消息注册（kTypeName 全限定名规则见「编程规范」） |
| 服务删除后回调崩溃 | 成员函数注册到外部子系统未用 `weakFunc` | 按「服务删除与弱绑定回调」改弱绑定 |
| 复制模板后构建报缓存路径失效 | `build/` 内 CMakeCache 钉死原位置路径 | 复制时排除 `build/`/`install/`（生成规则）；已复制的删 `build/` 重配 |
| `build_ubuntu.sh` 在 CI/沙箱中立即退出 | 未检测到 `YOMK_PREFIX_PATH` 即报错退出（安装路径已免交互，环境变量为强制前置） | 先完成 YomkServer 安装并新开终端再运行（完整验收属人类用户轨道）；代理环境用 configure+build 双轨判据（见「验证与质量」） |

## 详细参考

- 完整工程代码与场景示例：[examples.md](examples.md)（顶部目录：示例0 工程模板 / 示例1 添加服务 / 示例2 Context / 示例3 EventLoop / 示例4 FunctionPool / 示例5 内省 / 示例6 Logger / 示例7 扩展库）
- 六模块七入口链式 API 速查（签名/返回值/失败契约；术语口径见 reference.md 开头「术语口径」节）：[reference.md](reference.md)
- 可运行示例程序（框架仓库）：`examples/ExampleYomk{Service,Context,EventLoop,FunctionPool,Logger,ServerInfo}.cpp`（分步覆盖各模块全部 API），配套运行输出样例见 [examples.md](examples.md) 各示例的「运行输出」块
