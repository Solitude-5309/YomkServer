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

安装后会自动配置环境变量 `YOMK_PREFIX_PATH` 指向安装路径，并将安装路径暴露到系统（任意终端可找到 `libYomkServer.so`）。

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
├── test/                   // 单元测试文件
├── scripts/                // 项目辅助脚本
├── build_ubuntu.sh         // 一键编译脚本（交互式）
├── setup.bash.in           // 环境脚本模板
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
source build_ubuntu.sh     # 交互式，前置路径默认取 $YOMK_PREFIX_PATH，可交互修改
TemplateProject
```

> 若未配置 `YOMK_PREFIX_PATH` 环境变量，脚本会提示警告，此时手动输入 YomkServer 安装路径即可。

`build_ubuntu.sh` 自动完成：询问前置路径 → 创建 build 目录 → cmake 配置 → 编译安装 → 加载运行环境。

安装到工程源码目录下的 `install/`，`setup.bash` 会自动配置 `PATH` 和 `LD_LIBRARY_PATH`。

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
