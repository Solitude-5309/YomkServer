# YomkServer

C++ Modular Fast Development Framework (C++17)

## 简介

YomkServer 是一个基于现代 C++17 标准构建的模块化、高性能服务开发框架。它采用"一切皆服务，一切皆请求"的设计理念，通过标准化的通信接口和灵活的模块机制，实现系统组件的高度解耦和动态组合。

- **进程内服务总线**：服务（`YomkService`）注册到服务器（`YomkServer`），通过 URL 格式 `"/服务名/功能函数名"` 进行同步或异步调用。
- **强类型化消息包**：业务数据通过 `YomkMsg` 及其派生类安全封装与传递，支持移动语义与动态类型转换。
- **开箱即用的内置能力**：框架初始化即自动装配日志系统、共享上下文、隔离事件循环、动态函数池与服务自省机制。
- **链式域入口**：七个域入口——`yomk::server()` / `yomk::srv_info()` / `yomk::log()` / `yomk::log_mgr()` / `yomk::ctx()` / `yomk::event_loop()` / `yomk::fn_pool()`——以"前置累积 + 无参终结"的链式形态暴露全部能力，屏蔽底层 URL 路由；API 是壳而非墙，需要时可直接取 `yomk::server().instance()` 裸调 `request()`。

### 按场景进入（跳跃阅读入口）

文档各分片自包含，带着目标直接跳转即可，无需按顺序阅读：

| 我想要… | 去哪里 |
|---|---|
| 5 分钟跑通最小可运行程序 | 本页 [快速上手](#快速上手) |
| 服务间同步/异步调用、注册与优雅关闭 | [服务总线](docs/YomkServer.md) |
| 输出日志 / 文件落盘 / 门控与代理拦截 | [日志系统](docs/YomkLogger.md) |
| 跨服务共享强类型键值、变更校验与联动 | [共享上下文](docs/YomkContext.md) |
| 单队列串行执行任务、多队列并行 | [事件循环](docs/YomkEventLoop.md) |
| 按名调用函数、运行期热替换 | [函数池](docs/YomkFunctionPool.md) |
| 运行期查询服务拓扑与函数元信息 | [服务自省](docs/YomkServerInfo.md) |
| 自定义强类型消息包 | [消息包](docs/YomkMsg.md) |
| 编译安装 / 下游项目集成 | 本页 [编译与安装](#编译与安装) / [CMake 项目集成](#cmake-项目集成) |
| 为下游提供免编译 deb 安装包 | 本页 [编译与安装](#编译与安装) · Linux 方式 3 |
| 二次扩展模块开发 | 本页 [扩展开发](#扩展开发)（含 [template/extension/](template/extension/)） |
| 编写注释 / 文档 | [注释原则](docs/yomk注释原则.md) / [文档原则](docs/yomk文档原则.md) |

### 模块清单

| 模块 | 简述 |
|---|---|
| [YomkServer / YomkService](docs/YomkServer.md) | 服务总线核心：服务注册与 `"/服务名/函数名"` URL 路由、同步/异步请求分发、服务生命周期管理（deinit / 优雅关闭） |
| [YomkMsg](docs/YomkMsg.md) | 强类型消息包：`YOMK_DEFINE_MSG` 宏声明自定义消息（宏、基类与 `unpack` 见 `YomkMsg.h`，标准类型见 `YomkStdMsg.h`，核心载荷消息见 `YomkServerMsg.h`，模块专属消息/载荷见各 `Yomk{Module}Msg.h` / `Yomk{Module}Payload.h`），内置 30 种标量/数组类型，支持移动语义与动态类型转换 |
| [YomkBoot](docs/YomkServer.md#启动编排yomkboot) | 启动编排：before / start / after 三段式引导，封装从框架初始化到业务就绪的完整流程（`yomk::server().boot(cfg).run()`） |
| [YomkLogger](docs/YomkLogger.md) | 日志系统：控制台与文件双输出、六级级别开关、自定义 tag、日志代理拦截、位置前缀开关与日志器自省 |
| [YomkContext](docs/YomkContext.md) | 共享上下文：跨服务强类型键值存储，内置变更前校验门控（Checker）与变更后监听（Monitor，同步/异步） |
| [YomkEventLoop](docs/YomkEventLoop.md) | 线程隔离事件循环：具名单线程 FIFO 执行队列，循环间彼此并行，支持停启续跑与队列积压观测 |
| [YomkFunctionPool](docs/YomkFunctionPool.md) | 动态函数池：跨服务扁平函数注册中心，同名重注册即运行时热替换，按名直接调用 |
| [YomkServerInfo](docs/YomkServerInfo.md) | 服务自省：运行期查询服务拓扑、功能函数清单与期望消息类型 |

核心层（YomkServer / YomkService / YomkMsg / YomkBoot）构成框架骨架；YomkLogger、YomkContext、YomkEventLoop、YomkFunctionPool、YomkServerInfo 均以内置服务形式随 `yomk::server().init()` 自动启动、开箱即用，能力分别经对应域入口链式调用。

---

## 快速上手

### 1. 最小完整示例

```cpp
#include <yomk/server/YomkServerApi.h>
#include <yomk/log/YomkLoggerApi.h>

// 自定义服务
class MyService : public YomkService
{
public:
    MyService(YomkServer *server) : YomkService(server)
    {
        name("/MyService"); // 设定服务名称（URL 前缀）
    }

    int init() override
    {
        // 注册功能函数；第三个参数可选，声明期望消息类型名供自省识别
        installFunc("/hello", &MyService::hello, yomk::msgs::String::kTypeName);
        return 0; // 返回 0 表示服务初始化成功
    }

    // 功能函数统一签名：yomk::payload::Response(YomkConstMsgPtr msg)（交给框架的消息一律只读）
    yomk::payload::Response hello(YomkConstMsgPtr msg)
    {
        auto data = yomk::msgs::unpack<yomk::msgs::String>(msg); // 类型校验与解包；失败时结果判假，失败原因经 error() 读取
        if (!data)
        {
            return {yomk::payload::ResStatus::Failed, data.error()};
        }
        return {yomk::payload::ResStatus::Succeeded, "hello " + data->d};
    }
};

int main()
{
    // 1. 初始化框架单例（自动启动内置服务：Logger、Context、EventLoop、FunctionPool、ServerInfo）
    yomk::server().init();

    // 2. 创建并注册自定义服务（名字省略则沿用构造函数内的 name）
    yomk::server().srv<MyService>().create();

    // 3. 同步请求：url/msg 累积，request() 终结
    yomk::payload::Response ret = yomk::server().url("/MyService/hello").msg(yomk::msgs::String::shared("yomk")).request();
    if (ret.status == yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().info("Response received:", ret.msg);
    }

    // 4. 优雅关闭框架
    yomk::server().shutdown();
    return 0;
}
```

预期控制台输出（时间戳与行号按实际运行变化）：

```text
[2026-11-06 10:00:00.000] [INFO ] [main] [52] Response received: hello yomk
```

异步请求只需在链中插入 `.async_cb(回调)` 分面，投递后立即返回、结果经回调送达：

```cpp
yomk::server().url("/MyService/hello").async_cb([](yomk::payload::Response resp) {
    yomk::log().info("Async result:", resp.msg);
}).msg(yomk::msgs::String::shared("yomk")).request();
```

---

## 核心概念

以下概念贯穿框架各模块，便于快速建立整体认知；每个模块的完整链式语法、使用示例与注意事项见 [docs](docs/) 目录对应文档，逐个参数与返回码的精确规格以头文件 Doxygen 注释为准（`include/yomk/`）。

### 1. 链式调用形态（累积 → 终结）

所有域入口返回一个按值传递的 builder，参数方法（`url()`、`msg()`、`key()` 等）**累积**状态，无参动作（`request()`、`create()`、`get()` 等）**终结**并真正执行；分面方法（`async_cb()`、`to_file()`、`msg<T>()` 等）切换到子形态继续链。

```cpp
yomk::ctx().key("config").value(yomk::msgs::String::shared("v")).create();  // 累积 key/value → create() 终结
```

- builder 全程用 `auto` 接收，**仅限单表达式内联使用、禁止缓存复用**（内部持有 `string_view`，缓存即悬垂）。
- **未初始化守卫**：`init()` 之前调用任何终结动作不抛异常——返回 `ResStatus::Invalid`（或整型 `-1`、类型化读的调用方默认值）、异步请求静默丢弃，并打错误诊断日志；`version()` 除外，免初始化可用。另一例外是 `yomk::log_mgr().location().apply()`：它不经请求通道，未初始化时也直接生效并恒返回 `ResStatus::Succeeded`。

### 2. 请求与响应模型 (Request / Response)

- **URL 寻址**：格式为 `"/服务名/函数名"`，如 `"/MyService/hello"`；内置服务 URL 常量见 `yomk::url` 命名空间（命名 `k` + 域名驼峰 + 端点驼峰，如 `kFpCall`；自定义服务常量按同风格追加），请求链一律引用常量、不裸写 URL 字符串字面量。
- **返回值 `yomk::payload::Response`**：`status`（`ResStatus::Succeeded (0)` 调用成功；`ResStatus::Failed (1)` 服务端执行失败，含服务/函数不存在等 not-found；`ResStatus::Invalid (-1)` 入参非法或服务器未初始化）、`msg` 状态描述文本、`data` 可选负载消息包。
- **同步调用** `.request()` 阻塞返回完整应答；`.status()` 只保留三态收敛（细节进诊断日志）；**异步调用** `.async_cb(func).request()` 投递到框架内置线程池并发执行，不阻塞当前线程，`func` 传 `nullptr` 即只投递不取回。

详见 [服务总线](docs/YomkServer.md)。

### 3. 消息包 (YomkMsg)

服务与事件循环间传递强类型数据：`YOMK_DEFINE_MSG(DataType, MsgName, VarName)` 宏声明自定义消息（宏、基类与 `unpack` 位于 `<yomk/msg/YomkMsg.h>`；生成类位于 `yomk::msgs`，载荷成员名约定为 `d`），`yomk::msgs::消息名::shared(...)` 构造消息包，`yomk::msgs::unpack<yomk::msgs::消息名>(msg)` 解包模板返回 `UnpackResult`（msg 为空或类型名不匹配时结果判假，`error()` 给出标准文案 `"msg is not <期望类型>, got '<实际类型>'"`，空包报 `"null"`；失败处理由调用方完成）；内置 30 种标量/数组类型位于 `<yomk/msg/YomkStdMsg.h>`，核心载荷消息包位于 `<yomk/server/YomkServerMsg.h>`；模块专属载荷/消息位于 `Yomk{Module}Payload.h` / `Yomk{Module}Msg.h`（对应模块 `*Api.h` 已按需包含）。

详见 [消息包](docs/YomkMsg.md)。

### 4. 日志系统 (YomkLogger)

发射与管理分域：`yomk::log().info(...)` 等六级发射（控制台），`yomk::log().to_file(name).info(...)` 写具名文件日志器；`yomk::log_mgr()` 承担级别两级门控（全局主闸 × 逐器）、控制台/文件代理拦截、位置前缀开关与日志器自省。

详见 [日志系统](docs/YomkLogger.md)。

### 5. 共享上下文 (YomkContext)

跨服务强类型键值存储：`yomk::ctx().key(k).value(msg).create()/set()` 写、`.key(k).msg<T>().with_default(d).get()` 类型化读；内置变更前校验门控（Checker，`CheckStatus::Accept` 放行 / `Reject` 拦截）与变更后监听（Monitor，同步/异步），支持分组与运行期内省。

详见 [共享上下文](docs/YomkContext.md)。

### 6. 线程隔离事件循环 (YomkEventLoop)

具名单线程 FIFO 执行队列：`yomk::event_loop().loop(name).start()` 启动，`.msg(data).loop(name).post()` 非阻塞投递（可链 `.on_done(cb)` 异步取执行结果）/ `.post_wait()` 阻塞等待并**返回处理函数的执行结果**（二者互斥）；同一循环内事件按入队顺序在专用线程中执行，不同循环之间彼此并行；支持停止后续跑与队列积压观测。

详见 [事件循环](docs/YomkEventLoop.md)。

### 7. 动态函数池 (YomkFunctionPool)

跨服务扁平函数注册中心：`yomk::fn_pool().fn_name(name).fn(func).install()` 注册、`.fn_name(name).msg(msg).call()` 调用，同名重注册即运行时热替换，无需注销。

详见 [函数池](docs/YomkFunctionPool.md)。

### 8. 运行期内省 (YomkServerInfo)

`yomk::srv_info().services()` / `.srv_name(name).functions()` / `.fn_url(url).info()` / `.all()` 查询服务拓扑、功能函数清单与期望消息类型；Logger / EventLoop / FunctionPool 各有清单 / 单查 / 全量内省链（清单名分别为 `loggers()` / `loops()` / `fn_names()`，单查均为 `info()`，全量均为 `all()`），Context 域的对应能力名为 `keys()` / `info()` / `groups()` / `all()`。

详见 [服务自省](docs/YomkServerInfo.md)。

### 9. 服务生命周期与弱绑定

- **deinit() 的四个触发时机**：`yomk::server().srv_name("/MyService").remove()` 删除单个服务、`yomk::server().shutdown()` 关闭全部服务、同名服务被再次 `add()` 替换（旧服务先 deinit 再装新服务）、忘记关闭时进程退出经 atexit 兜底；覆写 `virtual void deinit()` 用于停止线程、注销外部资源。
- **弱绑定（防悬垂回调）**：服务成员函数注册到**外部子系统**（函数池 / 事件循环 / Context checker·monitor / 异步响应回调）时必须用 `weakFunc(&Class::Method)` 弱绑定——服务删除后回调自动判活失效；`installFunc("/x", &Class::Method)` 注册到本服务 funcMap 已自动弱绑定，无需手动处理。

详见 [服务总线](docs/YomkServer.md)。

---

## 编译与安装

### Linux

#### 方式 1：自动安装脚本（推荐）

```bash
./build_ubuntu.sh                # 机器默认编译器（g++，无 g++ 回退 clang++）
./build_ubuntu.sh --gcc 13       # 指定 GCC 版本（须已安装 g++-<ver>）
./build_ubuntu.sh --clang 15     # 指定 Clang 版本（须已安装 clang++-<ver>）
```

脚本将自动检查依赖并交互式完成配置、编译、安装（默认安装路径 `/opt/yomk`），并设置环境变量 `YOMK_PREFIX_PATH`。`--gcc` 与 `--clang` 互斥、省略时使用所在机器默认编译器；指定版本后构建目录隔离为 `build-gcc-<ver>` / `build-clang-<ver>`，多版本产物互不覆盖，配合测试运行器的 `--bin` 参数逐版本验证（见[跨平台编译测试矩阵](#跨平台编译测试矩阵)）。

#### 方式 2：手动 CMake 构建

与方式 1 产生完全一致的安装结果（同一套 install 规则 + 同一份安装后配置脚本）：

```bash
mkdir build && cd build
cmake .. -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/opt/yomk
cmake --build . -j
sudo cmake --install .
cd ..
./scripts/install_env.sh /opt/yomk   # 安装校验 + YOMK_PREFIX_PATH 持久化 + 动态库搜索路径注册（与方式 1 共用）
```

说明：

- `-DCMAKE_BUILD_TYPE=Release` 必须显式传入：Linux Ninja 单配置生成器不识别 `--config Release`，缺失时将以无优化参数编译，产物与方式 1 不同
- 构建目录使用 `build`（如上命令所示）：示例程序的 GNU build-id 与构建目录路径相关，两种方式使用同一 `<仓库>/build` 时产物字节级一致；核心库 `libYomkServer.so` 不受构建目录影响
- 请勿设置 `$CXX` 环境变量：方式 1 固定选用 g++（手动构建在未设置时同样自动预选 g++），设置了 `$CXX` 的产物与方式 1 存在 ABI 分叉风险；可比对安装产物 `share/YomkServer/abi_report.txt` 确认编译环境一致
- `abi_report.txt` 的"生成时间"行每次构建必然不同，属预期差异；其余内容两种方式完全一致

#### 方式 3：deb 包安装（免编译目标机）

把编译产物打成 deb 分发给不想编译源码的用户：打包机一条命令产出 deb，目标机 `apt install` 即可，免编译、免装 CMake。

打包机（产出 deb）：

```bash
./scripts/build_deb.sh                 # 本机默认编译器（g++，无 g++ 回退 clang++）
./scripts/build_deb.sh --gcc 13        # 指定 GCC 版本（须已安装 g++-<ver>，与 --clang 互斥）
./scripts/build_deb.sh --clang 15      # 指定 Clang 版本（须已安装 clang++-<ver>）
./scripts/build_deb.sh -o /path/to/dir # 指定产物输出根目录（deb、yomk-stage 安装树、deb-root 暂存根均落此目录，自动创建），省略为仓库 tmp/
```

说明：

- 产物命名 `yomkserver_<版本>_<架构>_<编译器>_<发行版>.deb`（版本解析自根 `CMakeLists.txt`，编译器标识如 `gcc11` / `clang14`，发行版取自 `/etc/os-release` 如 `ubuntu22.04`），多编译版本产物并存互不覆盖
- 构建参数与方式 1 的自动构建逐字一致（Release / 安装前缀 / 指定编译器版本），不注入 RPATH，deb 内文件与源码安装产物字节级一致；可比对安装产物 `share/YomkServer/abi_report.txt` 确认编译环境一致
- `scripts/install_env.sh` 随包分发：目标机安装时由 dpkg 的 postinst 自动调用，完成与方式 1 完全相同的安装校验 + `YOMK_PREFIX_PATH` 持久化 + 动态库搜索路径注册——目标机装完与源码安装体验完全一致，无需任何手动配置

目标机（安装 / 卸载，Ubuntu/Debian）：

```bash
sudo apt install ./yomkserver_<版本>_<架构>_<编译器>_<发行版>.deb   # 推荐：自动补依赖（libc6 / libgcc-s1 / libstdc++6）
ExampleYomkService                                                # 新开终端直接运行验证
sudo dpkg -r yomkserver                                           # 卸载，prerm 自动清理 /etc 配置
```

注意：deb 包名与版本固定，同一台机器只能安装一个编译器变体，后装替换先装——按目标机环境分发对应编译器的 deb。

#### 编译内部单元测试（可选）

默认仅编译核心库与 Examples 示例程序。如需编译内部测试，见下文[测试](#测试)章节。

### Windows

#### 方式 1：自动构建打包脚本（合并原便携 zip 打包脚本）

```bat
build_windows.bat                  :: 构建 + 打包便携 zip 到仓库 disk\（不安装）
build_windows.bat --install        :: 打包后把安装树装到 YOMK_PREFIX_PATH 并注册用户环境
build_windows.bat --toolset 14.29  :: 指定 MSVC 工具集版本（vcvarsall -vcvars_ver 导入）
```

`build_windows.bat` 是包装 `build_windows.ps1` 的 ASCII 垫片（免执行策略限制），逻辑与 Linux `build_ubuntu.sh` 基本对应（差异：安装不再直接写系统前缀，而是落 `disk\zip-stage` 暂存树后组包）：依赖检查（cmake；ninja 缺失时交互询问是否 `winget install Ninja-build.Ninja` 自动安装，同意后装完刷新会话 PATH 继续构建）与工具链探测（MSVC / MinGW g++ / clang++，多个时交互选择）、交互询问是否编译内部测试（默认不编译，测试仅供开发验证不随包部署）→ 构建安装到暂存树 → 组包（解析 `abi_report.txt` 指纹、MSVC 构建固定捆绑 VC++ 运行时、生成 setup/install/uninstall 加载器）→ 压缩出 `disk\yomkserver_<版本>_<架构>_<工具集>_win.zip`。全部工具链统一走 Ninja 生成器（不依赖 MSBuild），MSVC 构建前先经 `vcvarsall.bat` 导入编译环境，指定 `--toolset` 以 `-vcvars_ver` 选中对应版本；构建目录隔离为 `build-msvc-<ver>`，多版本产物互不覆盖。

`--install` 时先交互确定安装路径：`YOMK_PREFIX_PATH` 未设置则默认 `%LOCALAPPDATA%\yomk` 且允许修改，最终路径写入 `YOMK_PREFIX_PATH` 永久生效；已设置则安装路径固定为该值、仅询问确认（不支持修改，n 取消），不重写环境变量（更换路径须手动修改该变量）。随后把暂存安装树复制到所选路径并调用 `scripts/install_env.ps1` 完成注册（安装校验 + 安装 bin 目录追加用户 PATH）。

注意：MSVC 与 MinGW/g++ 产物 ABI 不通用，下游工程须使用与本次安装相同的工具链（zip 包同样与其构建工具集绑定，见包名与 `abi_report.txt` 指纹）。

#### 方式 2：手动 CMake 构建

```powershell
mkdir build
cd build
cmake .. -G Ninja -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX="C:/YomkServer/install"
cmake --build . --target install
```

> 手动构建同样统一走 Ninja 生成器（需已安装 ninja）；MSVC 工具链须先在 VS 开发者命令行（或经 `vcvarsall.bat x64`）中完成环境导入再执行 cmake。

#### 方式 3：便携 zip 分发（对应 Linux 方式 3 的 deb 打包）

由方式 1 的 `build_windows.bat`（不带 `--install`）产出：

```bat
build_windows.bat                  :: 构建 + 打包便携 zip，产物落仓库 disk\
build_windows.bat --toolset 14.51  :: 指定 MSVC 工具集版本打包
```

产物 `yomkserver_<版本>_<架构>_<工具集>_win.zip` 为**自包含分发包**：目标机无需任何编译工具链，解压后双击 `install.bat` 完成安装（`YOMK_PREFIX_PATH` setx 持久化 + 安装 bin 目录追加用户 PATH + 安装校验），双击 `setup.bat`（或 PowerShell 点源 `. .\setup.ps1`）仅做当前会话试用。

- **VC++ 运行时自动补**：包内 `redist\vc_redist.x64.exe` 捆绑官方安装包（微软可再分发许可允许随包分发），`install` 检测到目标机缺失运行时（msvcp140 等）时静默安装（一次 UAC 确认）——对应 deb 侧 apt 自动补依赖，目标机零手工且离线可装
- **ABI 注意**：zip 由构建所用 MSVC 工具集绑定（包名与 `yomk\share\YomkServer\abi_report.txt` 注明指纹），下游工程须使用相同工具链；各编译器变体分别打包分发
- 卸载：删除解压目录 + 移除用户环境变量中由 `install` 写入的条目（见包内 `README.md`）

### 跨平台编译测试矩阵

框架在以下编译器组合上完成「完整构建 + 全量测试 29/29」验证：

| 平台 | 编译器 | 构建指定方式 |
|---|---|---|
| Ubuntu 22.04 | GCC 9 / 10 / 11 / 12 / 13 | `./build_ubuntu.sh --gcc <ver>` |
| Ubuntu 22.04 | Clang 11 / 12 / 13 / 14 / 15 | `./build_ubuntu.sh --clang <ver>` |
| Windows | MSVC v141（VS2017）/ v142（VS2019）/ v143（VS2022）/ v145（VS2026） | `build_windows.bat --toolset <MSVC 版本号，如 14.16/14.29/14.44/14.51>` |

说明：

- 多版本构建目录隔离（`build-gcc-<ver>` / `build-clang-<ver>` / `build-msvc-<ver>`），产物互不覆盖；测试运行器 `--bin`（Linux / Windows 均同）指定对应产物目录即可逐版本回归
- 编译器版本省略时使用所在机器默认编译器，不绑定特定版本
- Linux 各版本产物链接系统 libstdc++，运行时免额外注入
- deb 打包脚本 `scripts/build_deb.sh` 与 `build_ubuntu.sh` 编译器口径一致（`--gcc` / `--clang` / 省略默认），可同样逐版本产出对应编译器的 deb 包，见 Linux 方式 3

---

## 测试

### 1. 编译测试

默认仅编译核心库与 Examples，测试需显式开启：

```bash
mkdir build && cd build
cmake .. -G Ninja -DYOMK_BUILD_TESTS=ON -DCMAKE_BUILD_TYPE=Release
cmake --build . -j
```

构建产物为 29 个测试可执行（输出到 `<构建目录>/bin/`，默认构建即 `build/bin/`），按模块划分：

| 模块 | 测试目标 |
|---|---|
| YomkServer (13) | TestYomkSimpleThreadPool、TestYomkWeakFunc、TestYomkAPINotInit、TestYomkAPILifecycle、TestYomkBoot、TestYomkServer、TestYomkService、TestYomkShutdownSeq、TestYomkConcurrency、TestYomkMsg、TestYomkIntegration、TestYomkExitPath、TestYomkExitPathShutdown |
| YomkServerInfo (1) | TestYomkServerInfoLifecycle |
| FunctionPool (3) | TestYomkFunctionPoolLifecycle、TestYomkFunctionPoolConcurrency、TestYomkFunctionPoolStress |
| Context (4) | TestYomkContextCRUD、TestYomkContextCheckerMonitor、TestYomkContextLifecycle、TestYomkContextConcurrency |
| EventLoop (3) | TestYomkEventLoopLifecycle、TestYomkEventLoopConcurrency、TestYomkEventLoopStress |
| Logger (5) | TestYomkLoggerLifecycle、TestYomkLoggerDirect、TestYomkLoggerLoc、TestYomkLoggerConcurrency、TestYomkLoggerStress |

### 2. 一键运行全量测试

```bash
./test/run_tests.sh                        # 快速模式：压测规模缩为 10000，约 10s
./test/run_tests.sh --full                 # 完整规模（10 万级投递）
./test/run_tests.sh --bin DIR              # 指定测试可执行目录（默认 <构建目录>/bin，相对路径自动归一化）
./test/run_tests.sh --timeout N            # 单测试超时秒数（默认 300，--full 默认 900）
./test/run_tests.sh --sanitizer asan,tsan  # ASan/TSan 插桩回归（Linux 专属，自动构建插桩变体并切至 build-asan|tsan/bin）
```

运行器行为：

- **失败即停**：任一测试退出码非 0（含超时被杀）立即终止，终端输出该测试的 `[FAIL]` 用例摘要与完整日志路径
- **日志落盘**：`test/test_logs/<时间戳>/` 下每个测试一份日志 + `summary.log` 汇总
- **现场清理**：每个测试在独立临时目录运行（隔离 CWD，防意外写文件污染仓库）；测试临时产物统一落 `test/test_logs/tmp`（经 `YOMK_TEST_TMP_ROOT` 注入测试进程，独立单独运行时回退 `/tmp`），启动时整目录重建（兜底上次崩溃遗留）、退出时整目录删除（含失败/中断/超时路径，经 EXIT trap 兜底）
- **超时保护**：每个测试由 `timeout` 包裹，防卡死

### 3. 单独运行与压测规模

每个测试为独立可执行（纯 `main()` + `CHECK` 断言，返回 0 = 全部通过，非 0 = 存在失败用例），可直接单独运行：

```bash
./build/bin/TestYomkLoggerLifecycle
```

3 个 stress 测试（EventLoop / FunctionPool / Logger）规模由环境变量 `YOMK_TEST_STRESS_SCALE` 参数化（缺省 100000，下限 1000）；`run_tests.sh` 快速模式自动设为 10000，`--full` 用缺省值。单独运行时可自行指定：

```bash
YOMK_TEST_STRESS_SCALE=50000 ./build/bin/TestYomkEventLoopStress
```

### 4. 一键运行全部示例

默认构建即产出 6 个 Examples 示例可执行（输出到 `<构建目录>/bin/`），`run_example.sh` 与 `run_tests.sh` 同一套运转逻辑，一键跑完全部示例：

```bash
./test/run_example.sh                            # 全部 6 个示例
./test/run_example.sh ExampleYomkService         # 只跑指定示例（可多个，拼错名字报错退出）
./test/run_example.sh --bin DIR                  # 指定示例可执行目录（默认 <构建目录>/bin，相对路径自动归一化）
./test/run_example.sh --timeout N                # 单示例超时秒数（默认 300）
```

运行器行为与 `run_tests.sh` 一致：

- **失败即停**：任一示例退出码非 0（含超时被杀）立即终止，终端输出日志末尾 30 行与完整日志路径
- **日志落盘**：`test/test_logs/<时间戳>_example/` 下每个示例一份日志 + `summary.log` 汇总
- **现场清理**：每个示例在独立临时目录运行（隔离 CWD）；临时产物统一落 `test/test_logs/tmp`，退出时整目录删除（含失败/中断/超时路径，经 EXIT trap 兜底）
- **无人值守**：示例均以 `getchar()` 等回车退出，运行器统一以 `</dev/null` 供其立即 EOF 正常返回

### 5. 一键静态代码检查

cppcheck + clang-tidy 双工具零告警门禁（任一告警即非零退出），全量扫描 `src`（含全部 Modules）与 `include`：

```bash
./test/run_static_checks.sh              # 默认双跑
./test/run_static_checks.sh --cppcheck   # 仅跑 cppcheck
./test/run_static_checks.sh --tidy       # 仅跑 clang-tidy
```

- **日志落盘**：`test/test_logs/<时间戳>/` 下每次运行一份 `cppcheck.log` + `clang-tidy.log` + `summary.log` 汇总

依赖：cppcheck、clang-tidy，以及仓库根 `compile_commands.json`（CMake 配置阶段自动导出，缺失时脚本会给出构建提示）。检查集与 `test/yomk_server/CMakeLists.txt` 的 `YOMK_TEST_STATIC_ANALYZE` CMake 目标口径一致，可配合 `cmake .. -G Ninja -DYOMK_TEST_STATIC_ANALYZE=ON` 在构建侧运行同名 target。

---

## CMake 项目集成

在下游业务项目的 `CMakeLists.txt` 中引入：

```cmake
find_package(YomkServer REQUIRED)

message(STATUS "YomkServer version: ${YomkServer_VERSION}")
message(STATUS "YomkServer include dirs: ${YomkServer_INCLUDE_DIRS}")
message(STATUS "YomkServer libraries: ${YomkServer_LIBRARIES}")

add_executable(my_app main.cpp)
target_link_libraries(my_app PRIVATE YomkServer::YomkServer)
```

在源码中按模块引用公共头文件（不提供伞形聚合头，按需导入）：

```cpp
#include <yomk/server/YomkServerApi.h>     // 服务总线：yomk::server()
#include <yomk/srv_info/YomkServerInfoApi.h> // 拓扑内省：yomk::srv_info()
#include <yomk/log/YomkLoggerApi.h>        // 日志：yomk::log() / yomk::log_mgr()
#include <yomk/ctx/YomkContextApi.h>    // 共享上下文：yomk::ctx()
#include <yomk/event_loop/YomkEventLoopApi.h>  // 事件循环：yomk::event_loop()
#include <yomk/fn_pool/YomkFunctionPoolApi.h> // 函数池：yomk::fn_pool()
#include <yomk/msg/YomkMsg.h>           // 消息基类 + YOMK_DEFINE_MSG + unpack
```

## 扩展开发

独立业务扩展编译为共享库（`.so`），支持 `find_package()` 被其他工程引用；对外头文件按 SDK 各域同一设计组织为**模块四件套**（`XxxApi.h` 链式域入口 / `XxxUrl.h` URL 常量 / `XxxPayload.h` 专属载荷 / `XxxMsg.h` 专属消息包），请求链一律引用 `yomk::url` 常量、不裸写 URL 字符串字面量。完整可编译扩展模板见 [`template/extension/`](template/extension/)（`yomk::ext().version()` / `yomk::ext().echo(req)` 形态，覆盖消息收发与失败分支等核心要素），设计与模块化编程规范详见 [skills/yomkserver-modular](skills/yomkserver-modular/SKILL.md)。
