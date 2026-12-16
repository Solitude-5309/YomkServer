# TemplateProject

基于 [YomkServer](https://github.com/Solitude-5309/YomkServer) 模块化框架的空白工程模板。

YomkServer 是基于 C++17 的模块化高性能服务开发框架，核心设计理念：**「一切皆服务，一切皆请求」**。

## 前置条件

- C++17 编译器
- CMake >= 3.14
- YomkServer 已安装到系统

### 安装 YomkServer

```bash
# 在 YomkServer 源码目录下，一键编译安装（默认安装到 /opt/yomk，可交互自定义路径）
./build_ubuntu.sh
```

```bat
:: Windows 下对应入口（默认安装到 %LOCALAPPDATA%\yomk）
build_windows.bat
```

安装后会自动配置环境变量 `YOMK_PREFIX_PATH` 指向安装路径，并将安装路径暴露到系统（任意终端可找到 `libYomkServer.so` / `YomkServer.dll`）。

## 工程结构

```
TemplateProject/
├── main.cpp                // 程序入口
├── boot/
│   ├── MyBoot.h            // 生命周期管理
│   └── MyBoot.cpp
├── config/
│   └── config.txt          // 配置文件
├── interfaces/             // 工程对外接口声明：载荷 + 消息包 + URL/描述常量
│   ├── ProjectPayload.h    // 载荷结构体（namespace yomk::payload::prj）
│   ├── ProjectMsg.h        // 消息包注册（YOMK_DEFINE_MSG_NS(prj, ...)，落 yomk::msgs::prj）
│   └── ConfigServiceUrl.h  // URL 常量与语义描述常量（installFunc 第三/四参引用，惯例见 docs/YomkServer.md）
├── services/               // 服务实现（按业务分子目录）
│   └── ConfigService.h/.cpp
├── typedefine/
│   └── TypeDefine.h        // 公共常量/宏/类型定义
├── ConsoleUtf8.h           // 控制台 UTF-8 输出适配（main 首行 setup()；Windows 直连控制台时切码页，重定向不受影响）
├── test/                   // 单元测试文件
├── scripts/                // 项目辅助脚本
├── build_ubuntu.sh         // 一键编译脚本（免交互，Linux）
├── build_windows.bat       // Windows 一键编译入口（ASCII 垫片，包装 build_windows.ps1）
├── build_windows.ps1       // Windows 一键编译引擎（逻辑与 build_ubuntu.sh 一一对应）
├── setup.bash.in           // 环境脚本模板（Linux）
├── setup.bat.in            // 环境脚本模板（Windows cmd，call 加载）
├── setup.ps1.in            // 环境脚本模板（Windows PowerShell，点源加载）
├── CMakeLists.txt
└── README.md
```

| 目录 | 职责 |
|------|------|
| `boot/` | 程序生命周期管理（before/start/after），路径推导、ContextOpts 创建、按需启动服务 |
| `config/` | 配置文件目录，安装后与 bin/ 同级 |
| `interfaces/` | 工程对外接口声明集中管理：载荷（ProjectPayload.h，`yomk::payload::prj`）+ 消息包注册（ProjectMsg.h，`YOMK_DEFINE_MSG_NS(prj, ...)`）+ URL/语义描述常量（按服务分子文件，installFunc 第三/四参引用） |
| `services/` | 所有服务实现，按业务类别分子目录存放 |
| `typedefine/` | 常量定义、宏定义、类型别名等公共定义 |

## Linux 编译与运行

```bash
source build_ubuntu.sh     # 前置路径直接取环境变量 $YOMK_PREFIX_PATH，未检测到报错退出
TemplateProject
```

> `YOMK_PREFIX_PATH` 为前置条件：脚本未检测到它时直接报错退出（不再交互输入），请先完成 YomkServer 安装并新开终端（新写入的环境变量配置对已开终端不生效）后重试。

`build_ubuntu.sh` 自动完成：读取前置路径（环境变量 `YOMK_PREFIX_PATH`）→ 创建 build 目录 → cmake 配置 → 编译安装 → 加载运行环境。

安装到工程源码目录下的 `install/`，`setup.bash` 会自动配置 `PATH` 和 `LD_LIBRARY_PATH`。

## Windows 编译与运行

```bat
build_windows.bat                  :: 机器默认工具链
build_windows.bat --toolset 14.44  :: 指定 MSVC 工具集版本（vcvarsall -vcvars_ver 导入），须与 YomkServer 安装时一致
install\setup.bat                  :: 编译安装完成后加载环境
TemplateProject
```

> `YOMK_PREFIX_PATH` 为前置条件：Windows 脚本未检测到它时直接报错退出（不再交互输入），请先完成 YomkServer 安装并新开终端（setx 写入对已开终端不生效）后重试。
> PowerShell 用户加载环境用 `. install\setup.ps1`（点源加载），cmd 用户用 `call install\setup.bat`。

`build_windows.bat` 是包装 `build_windows.ps1` 的 ASCII 垫片（免执行策略限制），逻辑与 Linux `build_ubuntu.sh` 基本对应（YomkServer 安装路径处理两侧一致：均直接读取 `YOMK_PREFIX_PATH`，未检测到即报错）：依赖检查（cmake；ninja 缺失时交互询问是否 `winget install Ninja-build.Ninja` 自动安装）与工具链探测（MSVC / MinGW g++ / clang++，多个时交互选择）→ 定位 YomkServer 安装路径（取 `YOMK_PREFIX_PATH`）→ cmake 配置（Ninja 生成器，MSVC 先经 `vcvarsall.bat` 导入编译环境；`CMAKE_PREFIX_PATH` 指向前置路径）→ 编译安装。安装到工程源码目录下的 `install\`，`setup.bat` 会将 `bin` 与 YomkServer DLL 目录追加到 `PATH`。指定 `--toolset` 后构建目录隔离为 `build-msvc-<ver>`，多版本产物互不覆盖。

> 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，须与 YomkServer 安装时使用的工具链一致。
> 若 YomkServer 经其 `build_windows.bat` 安装，其 DLL 目录已注册到用户 `PATH`，也可不经 `setup.bat` 直接运行 `install\bin\TemplateProject.exe`。

## 演示的框架要素

main.cpp → boot/MyBoot.cpp 一条线读完全部要素，启动运行即可在日志中看到各项真实跑通：

| 要素 | 框架机制 | 演示落点 |
|------|------|------|
| Boot 三段式生命周期 | `YomkBoot` before/start/after，任一阶段返回非 0 即中止 | `MyBoot` |
| 服务注册 | 创建器映射表 + `srv_name(n).srv_ptr(p).add()` 按需启动 | `MyBoot::start` |
| 服务与路由 | 派生 `YomkService`，`init()` 内 installFunc；url = 服务名 + funcName | `ConfigService` |
| 语义描述与内省 | Desc 五章节描述常量（installFunc 第四参）+ `yomk::srv_info().functions()` 消费 | `ConfigServiceUrl.h` / `MyBoot::after` |
| 自定义消息收发 | `YOMK_DEFINE_MSG_NS` 声明、`shared(...)` 构造、`unpack<T>` 判空取 `->d` | `/get` `/set` |
| ContextOpts 全局 K-V | `yomk::ctx().key(k).value(msg).create()` 写、`.msg<T>().with_default(d).get()` 读 | 配置文件路径 |
| 同步与异步请求 | `url(<常量>).msg(m).request()` / `.async_cb(func).msg(m).request()` | `MyBoot::after` |
| EventLoopOpts | `yomk::event_loop().loop(n).handle_fn(fn).start()` / `.msg(m).loop(n).post()` | `MyBoot::after` |
| FunctionPool | `yomk::fn_pool().fn_name(n).fn(f).install()` / `.msg(m).call()` | `MyBoot::after` |
| 日志 | `yomk::log().tag(t).info(...)` / `.error(...)` | 全程 |

> 更多框架能力（invoke 服务内直调、日志代理与文件日志、EventLoopOpts 内省/stop/destroy、FunctionPool 卸载与元信息查询等）模板不演示，见 docs/ 各文档。
