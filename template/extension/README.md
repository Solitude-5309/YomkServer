# extension 扩展

基于 [YomkServer](https://github.com/Solitude-5309/YomkServer) 框架的扩展模板，以最小业务（版本查询 + 回显）演示扩展框架的核心要素，可作为新扩展的开发起点。

## 功能

| URL | 功能 | 说明 |
|-----|------|------|
| `/ExtensionService/version` | 版本查询 | 返回扩展版本信息（无请求包） |
| `/ExtensionService/echo` | 回显 | 原样回显请求文本（带包请求，错型回 Failed） |

## 演示的框架要素

| 要素 | 框架机制 | 演示落点 |
| --- | --- | --- |
| 服务生命周期 | 派生 `YomkService`，构造期 `name()`，`init()` 内 installFunc（非 0 回滚）、`deinit()` 清理钩子 | `ExtensionService` |
| URL 路由与内省 | url = 服务名 + funcName；installFunc 第三参 `T::kTypeName`、第四参 Desc 描述常量 | version（无包）+ echo（带包） |
| 自定义消息收发 | `YOMK_DEFINE_MSG_NS` 声明、`shared(...)` 构造、`unpack<T>` 判空取 `->d` | echo |
| 标准消息 | `yomk::msgs::String` | version |
| 失败分支 | unpack 未命中 → `ResStatus::Failed` + `result.error()` | echo 错型请求 |
| 四件套链式 API | Url/Payload/Msg/Api；`yomk::ext()` 终结方法是统一请求链上的薄封装 | 四件套头文件 |
| 同步与异步请求 | `yomk::server().url().msg().request()` / `.async_cb(func)` | 测试程序 |
| 注册与所有权 | `yomk::server().srv<T>().create()`；weakFunc 短路语义 | 测试程序 |

> `invoke()` 服务内直调、服务端侧 asyncRequest、event_loop/boot 域属于框架能力而非扩展接入要素，模板不演示，见 docs/ 各文档。

## 前置条件

- C++17 编译器
- CMake >= 3.14
- YomkServer 已安装

## 编译

```bash
source build_ubuntu.sh     # 安装路径免交互，前置路径与安装路径均直接取环境变量 $YOMK_PREFIX_PATH
```

> 扩展库需与 YomkServer 安装到一起：头文件统一安装到 `include/yomk/extension/`，对外引用统一走 `<yomk/extension/...>`，与 YomkServer 各域共用同一 include 根（`<prefix>/include`）。
> 构建产物统一落在模板目录下的单棵构建树 `build/`，测试程序编译到其中 `build/test`，可在该目录直接运行 `TestExtension` 验证；`test/` 下不生成 build 目录。
> `YOMK_PREFIX_PATH` 为前置条件：脚本未检测到它时直接报错退出（不再交互输入），请先完成 YomkServer 安装并新开终端（新写入的环境变量配置对已开终端不生效）后重试。

### Windows

```bat
build_windows.bat                  :: 机器默认工具链
build_windows.bat --toolset 14.44  :: 指定 MSVC 工具集版本（vcvarsall -vcvars_ver 导入），须与 YomkServer 安装时一致
build\test\TestExtension.exe       :: 编译完成后运行测试程序验证
```

`build_windows.bat` 是包装 `build_windows.ps1` 的 ASCII 垫片（免执行策略限制），逻辑与 Linux `build_ubuntu.sh` 基本对应（安装路径处理两侧一致：均直接读取 `YOMK_PREFIX_PATH`，未检测到即报错；扩展库与框架安装到一起）：依赖检查（cmake；ninja 缺失时交互询问是否 `winget install Ninja-build.Ninja` 自动安装）与工具链探测（MSVC / MinGW g++ / clang++，多个时交互选择）→ 定位 YomkServer 安装路径（取 `YOMK_PREFIX_PATH`）→ cmake 配置（Ninja 生成器，MSVC 先经 `vcvarsall.bat` 导入编译环境，并将控制台输出码页固定为 UTF-8——conpty 终端 CP936 下 cl 子进程输出 GBK 字节流会令 cmake 内部出错）→ 编译安装 → 确认扩展 DLL 目录在用户 PATH（Windows 无 ldconfig，DLL 运行时查找依赖 PATH；随框架布局落 `bin\`，框架安装时已注册则跳过）→ 可选编译测试程序到 `build\test`。

> 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，须与 YomkServer 安装时使用的工具链一致。
> 运行 `TestExtension.exe` 需 `extension.dll`（随框架布局落扩展安装目录 `bin\`，脚本已确认其注册用户 PATH）与 `YomkServer.dll`（框架 bin 目录，随框架安装注册）均在 PATH 中；当前终端可按脚本结束横幅手动叠加。

## 工程结构

```
extension/
├── include/
│   └── extension/
│       ├── ExtensionService.h   # 对外接口头文件（服务类声明，落 yomk::service::ext；内部头文件放 src/）
│       ├── ExtensionApi.h       # 模块 API：链式域入口 yomk::ext()（四件套，参考 include/yomk 各域设计）
│       ├── ExtensionMsg.h       # 模块消息包目录（YOMK_DEFINE_MSG_NS，消息落 yomk::msgs::ext）
│       ├── ExtensionPayload.h   # 模块专属载荷目录（namespace yomk::payload::ext）
│       └── ExtensionUrl.h       # 模块 URL 常量与语义描述常量（namespace yomk::url::ext，URL 集中在前、描述集中在后按序一一对应）
├── src/
│   └── ExtensionService.cpp # 服务实现
├── test/
│   ├── CMakeLists.txt       # 测试构建配置（测试程序编译到 build/test，不随扩展安装）
│   ├── ConsoleUtf8.h        # 控制台 UTF-8 输出适配（main 首行 setup()；Windows 直连控制台时切码页，重定向不受影响）
│   └── TestExtension.cpp
├── cmake/
│   └── ProjectConfig.cmake.in
├── CMakeLists.txt           # CMake 构建配置
├── build_ubuntu.sh          # 一键编译脚本（安装路径免交互）
├── build_windows.bat        # Windows 一键编译入口（ASCII 垫片，包装 build_windows.ps1）
├── build_windows.ps1        # Windows 一键编译引擎（逻辑与 build_ubuntu.sh 一一对应）
└── README.md
```

## 模块四件套

扩展的对外头文件按 SDK `include/yomk/` 各域的同一设计组织为四件套（`ExtensionApi.h` / `ExtensionMsg.h` / `ExtensionPayload.h` / `ExtensionUrl.h`）：

| 头文件 | 职责 | 参考 |
|--------|------|------|
| `ExtensionUrl.h` | URL 常量（`namespace yomk::url::ext` 下的 `kVersion`/`kEcho` 等，`inline constexpr std::string_view`，常量名 `k` 前缀 + PascalCase） | `yomk/fn_pool/YomkFunctionPoolUrl.h` |
| `ExtensionPayload.h` | 扩展专属载荷类型（`namespace yomk::payload::ext`） | `yomk/fn_pool/YomkFunctionPoolPayload.h` |
| `ExtensionMsg.h` | 扩展专属消息包（`YOMK_DEFINE_MSG_NS`，消息落 `yomk::msgs::ext`，kTypeName 全限定） | `yomk/fn_pool/YomkFunctionPoolMsg.h` |
| `ExtensionApi.h` | 链式域入口 `yomk::ext()`：无参终结 `version()`、带参终结 `echo(req)`（通用 url/msg/request 请求链走 `yomk::server()`，不重复封装） | `yomk/fn_pool/YomkFunctionPoolApi.h` |

`ExtensionApi.h` 的设计约定：

1. Api 头是模块自己的 API，只写本模块业务的终结方法（如 `yomk::ext().version()`、`yomk::ext().echo(req)`），不重复封装通用请求链；
2. 也可以完全不写 API 方法，但须在 Api 文件注释中写清统一调用方式及 url 的功能作用，如 `yomk::server().url(yomk::url::ext::kVersion).request()`（`/ExtensionService/version` 版本查询）、`yomk::server().url(yomk::url::ext::kEcho).msg(...).request()`（`/ExtensionService/echo` 回显）；
3. 请求一律优先使用统一请求接口 `yomk::server().url(<url>).msg(<msg>).request()`，扩展终结方法仅是其上的薄封装，屏蔽裸 URL、不另造请求通道。

新增业务时先补 Url 常量与 Payload/Msg 类型，再按需在 `ExtBuilder` 上追加终结方法（如 `yomk::ext().task(req).submit()` 形态）。

## 使用示例

将以下完整程序拷贝为 main.cpp，安装扩展后可直接编译运行：

```cpp
#include <yomk/server/YomkServerApi.h>
#include <yomk/extension/ExtensionApi.h>
#include <yomk/log/YomkLoggerApi.h>

using namespace yomk;

int main(int argc, char *argv[])
{
    yomk::server().init();

    // 注册 ExtensionService（扩展服务需先注册才能使用）
    yomk::server().srv<yomk::service::ext::ExtensionService>().create();

    // 版本查询：扩展链式域入口（推荐）与裸 URL 请求等价
    yomk::payload::Response resp = yomk::ext().version();
    if (resp.status == yomk::payload::ResStatus::Succeeded)
    {
        auto version = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
        if (!version)
        {
            yomk::log().error("unpack version failed: ", version.error());
            return 1;
        }
        yomk::log().info("version: ", version->d); // 输出: extension v0.0.1
    }

    // 回显：带包请求（自定义消息 ExtEchoReq 进、ExtEchoRsp 出）
    yomk::payload::Response echo = yomk::ext().echo({"hello"});
    if (echo.status == yomk::payload::ResStatus::Succeeded)
    {
        auto rsp = yomk::msgs::unpack<yomk::msgs::ext::ExtEchoRsp>(echo.data);
        if (!rsp)
        {
            yomk::log().error("unpack echo response failed: ", rsp.error());
            return 1;
        }
        yomk::log().info("echo: ", rsp->d.text); // 输出: hello
    }

    // 异步请求：async_cb(func).msg(msg).request()，回调内拿应答
    yomk::server()
        .url(yomk::url::ext::kEcho)
        .async_cb([](yomk::payload::Response r) { /* 应答处理 */ })
        .msg(yomk::msgs::ext::ExtEchoReq::shared(yomk::payload::ext::ExtEchoReq{"async"}))
        .request();

    return 0;
}
```
