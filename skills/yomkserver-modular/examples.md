# YomkServer 工程示例

> 示例0 / 示例7 以框架仓库 `template/project/`、`template/extension/` 为蓝本，核心代码与模板一致，README 为删节版。**模板为权威源：修改模板必须同步本文对应文件段**（模板中 `TemplateProject`/`extension` 即占位符实例）。**生成工程/扩展时优先复制模板目录并替换占位符（复制时排除 `build/`、`install/` 等构建产物）**；模板目录不存在时按下文逐文件生成。

## 目录

- [示例0：标准工程模板（创建新工程时必须生成）](#示例0标准工程模板创建新工程时必须生成)
- [示例1：扩展业务服务（在已有工程中添加新服务）](#示例1扩展业务服务在已有工程中添加新服务)
- [示例2：ContextOpts Checker/Monitor](#示例2contextopts-checkermonitor)
- [示例3：EventLoopOpts 异步事件处理](#示例3eventloopopts-异步事件处理)
- [示例4：FunctionPool 公共函数池](#示例4functionpool-公共函数池)
- [示例5：服务内省（调试）](#示例5服务内省调试)
- [示例6：文件日志与门控/代理](#示例6文件日志与门控代理)
- [示例7：标准扩展模板（创建新扩展时必须生成）](#示例7标准扩展模板创建新扩展时必须生成)

## 示例0：标准工程模板（创建新工程时必须生成）

将 `ProjectName` 替换为用户指定的工程名，所有文件必须完整生成。

### 目录结构
```text
ProjectName/
├── main.cpp
├── boot/
│   ├── MyBoot.h
│   └── MyBoot.cpp
├── config/
│   └── config.txt
├── interfaces/
│   ├── ProjectPayload.h
│   ├── ProjectMsg.h
│   └── ConfigServiceUrl.h
├── services/
│   ├── ConfigService.h
│   └── ConfigService.cpp
├── typedefine/
│   └── TypeDefine.h
├── test/
├── scripts/
├── ConsoleUtf8.h
├── build_ubuntu.sh
├── build_windows.bat
├── build_windows.ps1
├── setup.bash.in
├── setup.bat.in
├── setup.ps1.in
├── CMakeLists.txt
└── README.md
```

### main.cpp
```cpp
#include <yomk/server/YomkServerApi.h>
#include <yomk/log/YomkLoggerApi.h>

#include "ConsoleUtf8.h"
#include "boot/MyBoot.h"

using namespace yomk::payload;

int main(int argc, char* argv[])
{
    ConsoleUtf8::setup();  // Windows 控制台按 UTF-8 解码中文日志（重定向输出不受影响）
    yomk::server().boot(std::make_unique<MyBoot>(std::vector<std::string>{"/ConfigService"})).run();
    yomk::log().info("running, press Enter to exit.");
    getchar();
    return 0;
}
```

### boot/MyBoot.h
```cpp
#pragma once
#include <yomk/server/YomkServerApi.h>

#include <string>
#include <vector>

class MyBoot : public YomkBoot
{
public:
    MyBoot(const std::vector<std::string>& startSrvNames = {}) : m_startSrvNames(startSrvNames) {}
    int before() override;
    int start() override;
    int after() override;

private:
    std::vector<std::string> m_startSrvNames;
};
```

### boot/MyBoot.cpp
```cpp
#include <yomk/ctx/YomkContextApi.h>
#include <yomk/event_loop/YomkEventLoopApi.h>
#include <yomk/fn_pool/YomkFunctionPoolApi.h>
#include <yomk/log/YomkLoggerApi.h>
#include <yomk/srv_info/YomkServerInfoApi.h>

#include "MyBoot.h"

#include <filesystem>

#if defined(_WIN32)
#define NOMINMAX
#include <windows.h>
#endif

#include "interfaces/ConfigServiceUrl.h"
#include "services/ConfigService.h"
#include "typedefine/TypeDefine.h"

int MyBoot::before()
{
    yomk::log().tag("MyBoot::before").info("starting...");

    // 推导可执行文件绝对路径（跨平台）：Windows 取 GetModuleFileNameW；
    // Linux 无该 API，经 /proc/self/exe 符号链接读取
#if defined(_WIN32)
    wchar_t exeBuf[MAX_PATH] = {};
    if (GetModuleFileNameW(nullptr, exeBuf, MAX_PATH) == 0)
    {
        yomk::log().tag("MyBoot::before").error("GetModuleFileNameW failed: ", static_cast<int>(GetLastError()));
        return -1;
    }
    std::filesystem::path exePath(exeBuf);
#else
    std::filesystem::path exePath = std::filesystem::read_symlink("/proc/self/exe");
#endif
    std::filesystem::path configPath = exePath.parent_path().parent_path() / "config" / "config.txt";
    yomk::ctx().key(CTX_CONFIG_PATH).value(yomk::msgs::String::shared(configPath.string())).create();
    yomk::log().tag("MyBoot::before").info("config path: ", configPath.string());
    return 0;
}

int MyBoot::start()
{
    // 服务创建器映射表
    static const std::map<std::string, std::function<YomkService*()>> serviceCreators = {
        {"/ConfigService", []() { return new ConfigService(yomk::server().instance().get()); }},
    };

    // 根据 m_startSrvNames 按需启动服务
    for (const auto& srvName : m_startSrvNames)
    {
        auto it = serviceCreators.find(srvName);
        if (it != serviceCreators.end())
        {
            if (yomk::server().srv_name(srvName).srv_ptr(it->second()).add() != 0)
                return -1;
        }
    }
    return 0;
}

int MyBoot::after()
{
    // 服务启动后加载配置文件（请求链一律引用 URL 常量，见 interfaces/ConfigServiceUrl.h）
    yomk::payload::Response resp = yomk::server().url(yomk::url::kCfgLoad).request();
    if (resp.status != yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().tag("MyBoot::after").error("load config failed: ", resp.msg);
        return -1;
    }
    yomk::log().tag("MyBoot::after").info("started successfully.");

    resp = yomk::server()
               .url(yomk::url::kCfgGet)
               .msg(yomk::msgs::prj::ConfigKey::shared(yomk::payload::prj::ConfigKey{"name"}))
               .request();
    if (resp.status != yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().tag("MyBoot::after").error("get config name failed: ", resp.msg);
        return -1;
    }

    auto name = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
    if (!name)
    {
        yomk::log().tag("MyBoot::after").error("unpack config name failed: ", name.error());
        return -1;
    }
    yomk::log().tag("MyBoot::after").info("config name: ", name->d);

    // 测试版本号接口：获取并输出工程版本号（来自 CMake project() 定义的 VERSION，编译期注入）
    resp = yomk::server().url(yomk::url::kCfgVersion).request();
    if (resp.status != yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().tag("MyBoot::after").error("get version failed: ", resp.msg);
        return -1;
    }

    auto version = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
    if (!version)
    {
        yomk::log().tag("MyBoot::after").error("unpack version failed: ", version.error());
        return -1;
    }
    yomk::log().tag("MyBoot::after").info("project version: ", version->d);

    resp = yomk::server()
               .url(yomk::url::kCfgGet)
               .msg(yomk::msgs::prj::ConfigKey::shared(yomk::payload::prj::ConfigKey{"description"}))
               .request();
    if (resp.status != yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().tag("MyBoot::after").error("get config description failed: ", resp.msg);
        return -1;
    }

    auto description = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
    if (!description)
    {
        yomk::log().tag("MyBoot::after").error("unpack config description failed: ", description.error());
        return -1;
    }
    yomk::log().tag("MyBoot::after").info("config description: ", description->d);

    // 内省演示：经 /YomkServerInfo 查询 ConfigService 函数清单——
    // 不读服务源码即可获得每个端点的期望消息类型与语义描述（installFunc 第三/四参，
    // 描述常量见 interfaces/ConfigServiceUrl.h）。agent/运维据此理解端点契约、自纠调用行为。
    resp = yomk::srv_info().srv_name("/ConfigService").functions();
    if (resp.status != yomk::payload::ResStatus::Succeeded)
    {
        yomk::log().tag("MyBoot::after").error("introspect functions failed: ", resp.msg);
        return -1;
    }
    auto funcs = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfoList>(resp.data);
    if (!funcs)
    {
        yomk::log().tag("MyBoot::after").error("introspect functions: unexpected data type");
        return -1;
    }
    yomk::log().tag("MyBoot::after").info("---- ConfigService 内省（/functions，", funcs->d.size(), " 个端点）----");
    for (const auto& fn : funcs->d)
    {
        // description 为多行语义块（五章节：# Overview / # Inputs / # Outputs / # Behavior / # Notes），原样透出
        yomk::log().tag("MyBoot::after").info(fn.funcName, "  期望消息: ", fn.msgName.empty() ? "(无)" : fn.msgName, "\n", fn.description);
    }

    // ---- 框架要素演示：异步请求 ----
    // async_cb(func).msg(msg).request()：投出后立即返回，应答在回调内处理，不阻塞启动流程
    yomk::server()
        .url(yomk::url::kCfgGet)
        .async_cb([](yomk::payload::Response r) {
            auto val = yomk::msgs::unpack<yomk::msgs::String>(r.data);
            yomk::log().tag("MyBoot::after").info("async get name: ", val ? val->d : r.msg);
        })
        .msg(yomk::msgs::prj::ConfigKey::shared(yomk::payload::prj::ConfigKey{"name"}))
        .request();

    // ---- 框架要素演示：EventLoopOpts ----
    // 线程隔离事件循环：建一个名为 work 的循环，投一条事件，处理器在循环自有线程执行
    yomk::event_loop()
        .loop("work")
        .handle_fn([](YomkConstMsgPtr msg) -> yomk::payload::Response {
            auto data = yomk::msgs::unpack<yomk::msgs::String>(msg);
            yomk::log().tag("MyBoot::after").info("event loop got: ", data ? data->d : "(unpack failed)");
            return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok");
        })
        .start();
    yomk::event_loop().msg(yomk::msgs::String::shared("hello from loop")).loop("work").post();

    // ---- 框架要素演示：FunctionPool ----
    // 动态公共函数池：运行期按名安装一个函数，随后按名调用（不经 URL 路由，供各处共享复用）
    yomk::fn_pool()
        .fn_name("concat")
        .fn([](YomkConstMsgPtr msg) -> yomk::payload::Response {
            auto data = yomk::msgs::unpack<yomk::msgs::String>(msg);
            if (!data)
                return yomk::payload::Response(yomk::payload::ResStatus::Failed, data.error());
            return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok",
                yomk::msgs::String::shared(data->d + "!"));
        })
        .install();
    resp = yomk::fn_pool().fn_name("concat").msg(yomk::msgs::String::shared("TemplateProject")).call();
    if (resp.status == yomk::payload::ResStatus::Succeeded)
    {
        auto val = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
        yomk::log().tag("MyBoot::after").info("fn_pool concat: ", val ? val->d : resp.msg);
    }

    return 0;
}
```

> 内省消费链：`yomk::srv_info()` 需包含 `<yomk/srv_info/YomkServerInfoApi.h>`；返回的 `FunctionEntryInfoList` 逐条携带 funcName / msgName / description——description 即 installFunc 第四参的多行语义块，写端点的人填、调端点的人读，无需读源码。
```cpp
#pragma once
#include <string>

/*
 *  Type Define
 *  统一存放常量定义、宏定义、类型定义等可复用公共定义
 */

// ContextOpts
constexpr const char* const CTX_CONFIG_PATH = "config_path";
```

### interfaces/ProjectPayload.h
```cpp
#pragma once
#include <string>

#include "yomk/server/YomkServerPayload.h"

namespace yomk::payload::prj
{
// ConfigService 消息包
// 配置键：用于 /get
struct ConfigKey
{
    std::string key;
};

// 配置键值：用于 /set
struct ConfigKeyValue
{
    std::string key;
    std::string value;
};
}  // namespace yomk::payload::prj
```

### interfaces/ProjectMsg.h
```cpp
#pragma once
#include <yomk/msg/YomkMsg.h>
#include "ProjectPayload.h"

YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::ConfigKey, ConfigKey, d);
// 访问: ptr->d.key
YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::ConfigKeyValue, ConfigKeyValue, d);
// 访问: ptr->d.key, ptr->d.value
```

### services/ConfigService.h
```cpp
#pragma once
#include <yomk/server/YomkServerApi.h>

#include <unordered_map>

#include "interfaces/ProjectMsg.h"

using namespace yomk::payload;

class ConfigService : public YomkService
{
public:
    ConfigService(YomkServer* server);
    virtual ~ConfigService() {}
    virtual int init() override;

private:
    yomk::payload::Response loadConfig(YomkConstMsgPtr msg);
    yomk::payload::Response getConfig(YomkConstMsgPtr msg);
    yomk::payload::Response setConfig(YomkConstMsgPtr msg);
    yomk::payload::Response reloadConfig(YomkConstMsgPtr msg);
    yomk::payload::Response version(YomkConstMsgPtr msg);

    std::string m_configPath;
    std::unordered_map<std::string, std::string> m_configMap;
};
```

### services/ConfigService.cpp
```cpp
#include <yomk/ctx/YomkContextApi.h>
#include <yomk/log/YomkLoggerApi.h>

#include "ConfigService.h"

#include "interfaces/ConfigServiceUrl.h"

#include <algorithm>
#include <fstream>

#include "typedefine/TypeDefine.h"

// 去除首尾空白符
static std::string trim(const std::string& str)
{
    auto first = str.find_first_not_of(" \t\r\n");
    if (first == std::string::npos)
        return "";
    auto last = str.find_last_not_of(" \t\r\n");
    return str.substr(first, last - first + 1);
}

ConfigService::ConfigService(YomkServer* server) : YomkService(server)
{
    name("/ConfigService");
}

int ConfigService::init()
{
    // 安装功能函数（URL 与语义描述常量见 interfaces/ConfigServiceUrl.h）
    installFunc("/load", &ConfigService::loadConfig, "", yomk::url::kCfgLoadDesc);
    installFunc("/get", &ConfigService::getConfig, yomk::msgs::prj::ConfigKey::kTypeName, yomk::url::kCfgGetDesc);
    installFunc("/set", &ConfigService::setConfig, yomk::msgs::prj::ConfigKeyValue::kTypeName, yomk::url::kCfgSetDesc);
    installFunc("/reload", &ConfigService::reloadConfig, "", yomk::url::kCfgReloadDesc);
    installFunc("/version", &ConfigService::version, "", yomk::url::kCfgVersionDesc);
    yomk::log().tag("ConfigService::init").info("install func [ /load /get /set /reload /version ] to", name());
    return 0;
}

yomk::payload::Response ConfigService::loadConfig(YomkConstMsgPtr msg)
{
    // 从 ContextOpts 获取配置文件路径
    auto ctxVal = yomk::ctx().key(CTX_CONFIG_PATH).msg<yomk::msgs::String>().with_default(nullptr).get();
    if (!ctxVal)
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "config_path not found in context");
    m_configPath = ctxVal->d;

    // 加载配置文件（纯文本 key: value 格式）
    std::ifstream ifs(m_configPath);
    if (!ifs.is_open())
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "failed to open: " + m_configPath);

    std::string line;
    while (std::getline(ifs, line))
    {
        if (line.empty())
            continue;
        // 按第一个冒号分割 key:value
        auto colonPos = line.find(':');
        if (colonPos == std::string::npos)
            continue;
        std::string key = trim(line.substr(0, colonPos));
        std::string value = trim(line.substr(colonPos + 1));
        if (!key.empty())
            m_configMap[key] = value;
    }
    ifs.close();
    yomk::log().tag("ConfigService::loadConfig").info("loaded: ", m_configPath);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok");
}

yomk::payload::Response ConfigService::getConfig(YomkConstMsgPtr msg)
{
    auto data = yomk::msgs::unpack<yomk::msgs::prj::ConfigKey>(msg);
    if (!data)
    {
        return {yomk::payload::ResStatus::Failed,
                data.error()};
    }

    auto it = m_configMap.find(data->d.key);
    if (it == m_configMap.end())
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "key not found: " + data->d.key);
    }

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::String::shared(it->second));
}

yomk::payload::Response ConfigService::setConfig(YomkConstMsgPtr msg)
{
    auto data = yomk::msgs::unpack<yomk::msgs::prj::ConfigKeyValue>(msg);
    if (!data)
    {
        return {yomk::payload::ResStatus::Failed,
                data.error()};
    }

    m_configMap[data->d.key] = data->d.value;
    yomk::log().tag("ConfigService::setConfig").info("set ", data->d.key, " = ", data->d.value);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok");
}

yomk::payload::Response ConfigService::reloadConfig(YomkConstMsgPtr msg)
{
    m_configMap.clear();
    return loadConfig(nullptr);
}

yomk::payload::Response ConfigService::version(YomkConstMsgPtr msg)
{
    // 版本号来自 CMake project() 定义的 VERSION，编译期通过 APP_VERSION 宏注入
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::String::shared(std::string(APP_VERSION)));
}
```

### config/config.txt
```text
name: ProjectName
description: Create a new project based on YomkServer
```

### ConsoleUtf8.h
```cpp
// ConsoleUtf8.h：控制台 UTF-8 输出适配（示例与测试使用，库本体不触碰全局状态）
//
// 背景：日志与演示文案以 UTF-8 字节写入 stdout（与 Linux 端一致），Windows 默认控制台
// 码页为中国区 GBK(936)，直接运行程序时中文显示为乱码。此头在"stdout 直连控制台"
// 场景把控制台输出/输入码页切到 UTF-8（chcp 65001 等价），控制台按 UTF-8 解码即正确显示。
// 输出被重定向到文件/管道时（测试运行器、日志落盘）不做任何改动，落盘仍是 UTF-8 字节，
// 与 Linux 行为完全一致。
//
// 两种接入方式：
//   1. 显式调用：main() 首行 ConsoleUtf8::setup()（examples 采用，演示 API 形态）
//   2. 静态自安装：引入本头 + 定义 CONSOLE_UTF8_AUTO_SETUP（tests 采用，main 前自动生效，
//      无需逐个修改测试 main）
//
// 注意：SetConsoleOutputCP 影响当前控制台会话（程序退出后码页保持 65001），
// 对 UTF-8 源码工程与 Windows Terminal 是无感正向改动。
#pragma once

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <stdio.h>      // stdout:保持自包含,不依赖包含方的头顺序
#include <atomic>       // fileFlag/lineFlag/funcFlag
#include <string>       // appendTo 参数
#include <windows.h>
#include <io.h>
#include <fcntl.h>

namespace ConsoleUtf8
{
inline void setup()
{
    // 仅 stdout 直连控制台时切换码页；重定向（文件/管道）保持 UTF-8 字节原样输出
    if (_isatty(_fileno(stdout)))
    {
        SetConsoleOutputCP(CP_UTF8);
        SetConsoleCP(CP_UTF8);
    }
}
}  // namespace ConsoleUtf8

#ifdef CONSOLE_UTF8_AUTO_SETUP
// 静态自安装：静态初始化先于 main 执行,SetConsoleOutputCP 为无依赖系统调用,初始化顺序安全
namespace ConsoleUtf8
{
struct AutoSetup
{
    AutoSetup()
    {
        setup();
    }
};
inline const AutoSetup g_autoSetupInstance;
}  // namespace ConsoleUtf8
#endif
#else
namespace ConsoleUtf8
{
inline void setup() {}  // Linux/类 Unix 终端默认 UTF-8，无需处理
}  // namespace ConsoleUtf8
#endif
```

### CMakeLists.txt
```cmake
cmake_minimum_required(VERSION 3.14)
project(ProjectName VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
# （对齐框架根目录 cmake/Cpp.cmake；该文件不随 YomkServer 安装分发，下游工程须自行加入）
if(MSVC)
    add_compile_options(/utf-8)
endif()

# 固定安装到工程源码目录下的 install/
set(CMAKE_INSTALL_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}/install" CACHE PATH "Install path" FORCE)

find_package(YomkServer REQUIRED)

include_directories(${CMAKE_CURRENT_SOURCE_DIR})

add_executable(${PROJECT_NAME}
    main.cpp
    boot/MyBoot.cpp
    services/ConfigService.cpp
)
# 编译期注入工程版本号（对应 project() 定义的 VERSION），供 /ConfigService/version 接口返回
target_compile_definitions(${PROJECT_NAME} PRIVATE APP_VERSION="${PROJECT_VERSION}")
target_link_libraries(${PROJECT_NAME} PRIVATE
    YomkServer::YomkServer
    $<$<AND:$<CXX_COMPILER_ID:GNU>,$<VERSION_LESS:$<CXX_COMPILER_VERSION>,9.0>>:stdc++fs>
)

# 安装可执行文件
install(TARGETS ${PROJECT_NAME}
    RUNTIME DESTINATION bin
)

# 安装配置文件
install(DIRECTORY config/
    DESTINATION config
)

# 生成 setup.bash
get_target_property(YomkServer_LIB_DIR YomkServer::YomkServer LOCATION)
get_filename_component(YomkServer_LIB_DIR ${YomkServer_LIB_DIR} DIRECTORY)
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.bash.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.bash
    @ONLY
)
# PROGRAMS 形态安装（默认 755）：FILES 形态默认 644，setup.bash 装出后无执行位无法直接执行
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.bash
    DESTINATION .
)

# 生成 setup.bat（Windows 侧环境脚本，对应 setup.bash：运行时以 PATH 定位 YomkServer.dll）。
# Windows 下 LOCATION 指向 DLL（安装前缀 bin/，与 Linux 的 lib/ 不同层级），故从 LIB_DIR
# 上溯一级得安装前缀再拼 bin/，两种落点（lib/ 或 bin/）下均正确
get_filename_component(YomkServer_PREFIX "${YomkServer_LIB_DIR}/.." ABSOLUTE)
file(TO_NATIVE_PATH "${YomkServer_PREFIX}/bin" YomkServer_BIN_DIR)
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.bat.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.bat
    @ONLY
)
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.bat
    DESTINATION .
)

# 生成 setup.ps1（setup.bat 的 PowerShell 对应物：cmd 侧 call 进的是当前会话，PS 侧
# 直接运行 .ps1 是子进程、PATH 不回传，须以点源形式加载，故单独提供）
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.ps1.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.ps1
    @ONLY
)
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.ps1
    DESTINATION .
)
```

### build_ubuntu.sh
```bash
#!/bin/bash
# 一键编译脚本（交互式）
# 用法: source build_ubuntu.sh（也兼容直接执行 ./build_ubuntu.sh，两种方式失败均正确退出）
# 交互询问 YomkServer 安装路径（前置路径），默认取环境变量 YOMK_PREFIX_PATH，可修改
# 安装路径固定为工程源码目录下的 install/（CMakeLists.txt 已强制）
# 构建统一使用 Ninja 生成器（对齐 build_windows.ps1）

# 兼容直接执行：脚本内部以 return 表达失败（source 语义），直接执行时 return 在顶层非法
# 且不会终止脚本（失败后继续打印成功横幅）——转交 source 方式运行并透传退出码
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    bash -c "source '${BASH_SOURCE[0]}'"
    exit $?
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
# 安装目录在 source setup.bash 前取快照：被 source 的脚本会覆盖同名变量 SCRIPT_DIR，
# 安装成功横幅若直接用 SCRIPT_DIR 会拼出 install/install/ 双层路径
INSTALL_DIR="${SCRIPT_DIR}/install"
_ORIG_DIR="$(pwd)"

# 交互询问 YomkServer 安装路径（前置路径），默认取环境变量 YOMK_PREFIX_PATH
if [ -z "${YOMK_PREFIX_PATH}" ]; then
    echo "警告: 未检测到环境变量 YOMK_PREFIX_PATH，可能未通过 build_ubuntu.sh 安装 YomkServer，请手动输入安装路径"
fi
read -r -p "请输入 YomkServer 安装路径 [默认: ${YOMK_PREFIX_PATH:-无}]: " _INPUT_PREFIX
YOMK_SERVER_PATH="${_INPUT_PREFIX:-${YOMK_PREFIX_PATH}}"
unset _INPUT_PREFIX

# 展开路径开头的 ~
YOMK_SERVER_PATH="${YOMK_SERVER_PATH/#\~/$HOME}"
# 非绝对路径自动补全为基于当前目录的绝对路径
if [[ -n "${YOMK_SERVER_PATH}" && "${YOMK_SERVER_PATH}" != /* ]]; then
    YOMK_SERVER_PATH="$(pwd)/${YOMK_SERVER_PATH}"
fi

if [ -z "${YOMK_SERVER_PATH}" ]; then
    echo "错误: 未指定 YomkServer 安装路径"
    return 1
fi
echo "-- YomkServer 安装路径: ${YOMK_SERVER_PATH}"

# 生成器切换防护（非破坏式）：旧 build/ 缓存为其他生成器（如 Unix Makefiles）时，
# 提示手动删除后重跑，不自动清空（对齐 build_windows.ps1 同名防护）
if [ -f "${BUILD_DIR}/CMakeCache.txt" ]; then
    _CACHE_GEN="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${BUILD_DIR}/CMakeCache.txt" | head -1)"
    if [ -n "${_CACHE_GEN}" ] && [ "${_CACHE_GEN}" != "Ninja" ]; then
        echo "错误: ${BUILD_DIR} 缓存的生成器（${_CACHE_GEN}）与本轮所需（Ninja）不一致。"
        echo "请手动删除 ${BUILD_DIR} 目录后重新运行本脚本。"
        return 1
    fi
fi

# 创建并进入 build 目录
mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}" || return 1

# 配置（统一 Ninja 生成器，对齐 build_windows.ps1）
cmake "${SCRIPT_DIR}" -G Ninja -DCMAKE_PREFIX_PATH="${YOMK_SERVER_PATH}"
if [ $? -ne 0 ]; then
    echo "cmake 配置失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 编译并安装
cmake --build . --config Release --target install
if [ $? -ne 0 ]; then
    echo "编译失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 加载运行环境
source "${INSTALL_DIR}/setup.bash"

# 恢复原始目录
cd "${_ORIG_DIR}"
unset _ORIG_DIR

echo "编译完成，运行以下命令启动（新开终端需先 source setup.bash 加载环境）："
echo "    source ${INSTALL_DIR}/setup.bash"
echo "    TemplateProject"
```

### build_windows.bat
```bat
@echo off
setlocal EnableExtensions
REM TemplateProject Windows one-shot build & install entry (interactive). Logic lives in
REM build_windows.ps1 - this shim stays pure ASCII: cmd batch parsing is unreliable for
REM long GBK lines (read-offset drift), and the Bypass invocation makes the script work
REM on any machine regardless of PowerShell execution policy. Usage mirrors
REM build_ubuntu.sh (interactive prompts inside the engine). Args pass through:
REM   build_windows.bat --toolset <ver>  (MSVC toolset version, e.g. 14.16/14.29/14.44/14.51;
REM                                       isolated build dir build-msvc-<ver>; the toolchain
REM                                       must match the one YomkServer was installed with)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
```

### build_windows.ps1

> 磁盘保存须为 UTF-8 **with BOM**（Windows PowerShell 5.1 以 BOM 识别 UTF-8，无 BOM 时脚本内非 ASCII 中文按 ANSI/GBK 解码会乱码；下方代码块无法表达 BOM，逐文件生成时写入后需补 BOM，从模板复制则自动带出）。

```powershell
# TemplateProject Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy;
# the shim also keeps the CLI habit aligned with build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（经 vcvarsall -vcvars_ver 导入，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   工具链需与 YomkServer 安装时一致（MSVC/MinGW 产物 ABI 不通用）
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake; ninja missing -> interactive winget auto-install),
#      toolchain detection (MSVC / MinGW g++ /
#      clang++), interactive selection when multiple; all toolchains build through the
#      Ninja generator (MSBuild / VS generator and MinGW Makefiles fully retired; MSVC
#      imports the compile environment via vcvarsall.bat first — Ninja does no VS
#      environment probing on its own)
#   2. Interactive YomkServer install path (default from env YOMK_PREFIX_PATH, mirroring
#      the .sh script's read -p fallback)
#   3. cmake configure (CMAKE_PREFIX_PATH points at YomkServer) -> build -> install;
#      the install prefix is forced by CMakeLists.txt to the project source dir's
#      install/ (no prompt, unlike the framework root script)
# Notes:
#   - No post-install system-level config here (unlike the framework root's
#     build_windows.ps1 + scripts\install_env.ps1): the project is a self-contained
#     executable, the environment is loaded by install\setup.bat after install
param([string]$toolset = "")
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = if ($toolset) { Join-Path $ScriptDir ("build-msvc-" + $toolset) } else { Join-Path $ScriptDir "build" }
# 安装目录由 CMakeLists.txt FORCE 固定为工程源码目录下的 install/，不可交互修改
$InstallDir = Join-Path $ScriptDir "install"
$ExeName = "TemplateProject"

# Prompt helper: interactive console -> Read-Host (nicely echoed);
# redirected stdin (CI pipes) -> [Console]::ReadLine, EOF -> default.
# Mirrors the .sh runners' `read -p ... || true` EOF tolerance.
function Read-Prompt {
    param([string]$PromptText)
    if ([Console]::IsInputRedirected) {
        $v = [Console]::ReadLine()
        if ($null -eq $v) { return "" }
        return $v.TrimEnd()
    }
    return (Read-Host $PromptText)
}

# ============ sl 1. dependency check ============
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    Write-Output "错误: 未找到 cmake，请先安装: winget install Kitware.CMake 或 https://cmake.org/download/"
    exit 1
}
Write-Output "-- 依赖检查通过: cmake"

# ============ sl 1.1 ninja dependency check（缺失经用户同意 winget 独立安装） ============
# 全部工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles），
# ninja 是硬依赖；缺失时交互询问是否 winget 安装（Ninja-build.Ninja，用户级），同意则装完
# 刷新本会话 PATH 后继续，拒绝则给出手动安装提示退出
if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
    Write-Output "未找到 ninja（本机工程统一使用 Ninja 生成器，不再依赖 MSBuild）"
    $ans = Read-Prompt "是否自动安装 ninja？将执行 winget install Ninja-build.Ninja [y/N]"
    if ($ans -match '^[yY]') {
        # --source winget: 本机 msstore 源常不可达，固定走 winget 源避免搜索失败
        & winget install Ninja-build.Ninja --source winget --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -ne 0) {
            Write-Output "错误: winget 安装 ninja 失败，可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        # winget 用户级独立安装落 WinGet Links 别名目录或包目录（用户 PATH 仅新终端生效），
        # 本会话手动叠加使当前进程立即可见；Links 别名可能缺失，兜底直接扫包目录
        $wingetDirs = @((Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links"))
        $wingetDirs += @(Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Directory -Filter "Ninja-build.Ninja_*" -ErrorAction SilentlyContinue |
                         ForEach-Object { $_.FullName })
        foreach ($p in $wingetDirs) {
            if ($p -and (Test-Path (Join-Path $p "ninja.exe")) -and ($env:PATH -notlike "*$p*")) {
                $env:PATH = "$p;$env:PATH"
            }
        }
        if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
            Write-Output "错误: 安装完成但仍找不到 ninja.exe，请新开终端重试，或手动安装: https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        Write-Output "-- ninja 安装完成: $((Get-Command ninja).Source)"
    } else {
        Write-Output "  可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
        exit 1
    }
}
Write-Output "-- 依赖检查通过: ninja"

# ============ sl 1.5 toolchain detection ============
# MSVC: native Windows toolchain, CMake locates VS on its own (no vcvars needed for
# detection). Priority: MSVC > MinGW g++ > clang++; interactive pick when several are
# present. Candidates are @{Key; Desc} records.
$Candidates = @()
$MsvcPath = ""
if (Get-Command cl -ErrorAction SilentlyContinue) {
    $MsvcPath = "(PATH 中的 cl.exe，开发者命令行环境)"
} else {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $inst = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
        # validate via vcvarsall.bat presence (filters hint text when nothing matches)
        if ($inst -and (Test-Path (Join-Path $inst "VC\Auxiliary\Build\vcvarsall.bat"))) {
            $MsvcPath = $inst
        }
    }
}
if ($MsvcPath) {
    $Candidates += @{ Key = "MSVC"; Desc = "MSVC (Visual Studio: $MsvcPath)" }
}
if (Get-Command g++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "MinGW"; Desc = "MinGW-w64 g++ (" + (Get-Command g++).Source + ")" }
}
if (Get-Command clang++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "Clang"; Desc = "clang++ (" + (Get-Command clang++).Source + ")" }
}
if ($Candidates.Count -eq 0) {
    Write-Output "错误: 未检测到任何 C++ 编译工具链，请安装其一:"
    Write-Output "   - Visual Studio 2022 (含 C++ 桌面开发工作负载): https://visualstudio.microsoft.com/"
    Write-Output "   - MinGW-w64: https://www.mingw-w64.org/ 或 MSYS2: https://www.msys2.org/"
    exit 1
}

# ============ sl 1.6 interactive toolchain selection ============
# invalid input (non-numeric / out of range) falls back to candidate 1
$Toolchain = $Candidates[0].Key
if ($Candidates.Count -gt 1) {
    Write-Output "-- 检测到多个编译工具链:"
    for ($i = 0; $i -lt $Candidates.Count; $i++) {
        Write-Output ("   {0}. {1}" -f ($i + 1), $Candidates[$i].Desc)
    }
    $idx = Read-Prompt "请选择工具链 [1-$($Candidates.Count)]，默认: 1"
    $n = 0
    if ([int]::TryParse($idx, [ref]$n) -and $n -ge 1 -and $n -le $Candidates.Count) {
        $Toolchain = $Candidates[$n - 1].Key
    }
    Write-Output "-- 已选择: $Toolchain"
} else {
    Write-Output "-- 使用工具链: $($Candidates[0].Desc)"
}
if ($Toolchain -ne "MSVC") {
    Write-Output "   - 注意: 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，须与 YomkServer 安装时使用的工具链一致"
}

# ============ sl 2. build environment detection ============
Write-Output "-- 检测编译环境..."
Write-Output "   - 系统:     Windows $env:PROCESSOR_ARCHITECTURE"
if ($Toolchain -eq "MSVC") {
    Write-Output "   - 编译器:   MSVC (cl.exe)，经 vcvarsall 导入环境后由 CMake Ninja 生成器构建"
} elseif ($Toolchain -eq "MinGW") {
    Write-Output "   - 编译器:   g++ (MinGW-w64)"
} else {
    Write-Output "   - 编译器:   clang++"
}
Write-Output ("   - " + (& cmake --version | Select-Object -First 1))

# ============ sl 2.5 interactive YomkServer install path ============
if (-not $env:YOMK_PREFIX_PATH) {
    Write-Output "警告: 未检测到环境变量 YOMK_PREFIX_PATH，可能未通过 build_windows.bat 安装 YomkServer，请手动输入安装路径"
}
$YomkServerPath = Read-Prompt "请输入 YomkServer 安装路径 [默认: ${env:YOMK_PREFIX_PATH}; 未配置则无默认]"
if (-not $YomkServerPath) { $YomkServerPath = $env:YOMK_PREFIX_PATH }
# 展开路径开头的 ~（镜像 .sh 的 ${path/#\~/$HOME}）
if ($YomkServerPath -and $YomkServerPath.StartsWith("~")) {
    $YomkServerPath = $HOME + $YomkServerPath.Substring(1)
}
# 非绝对路径自动补全为基于当前目录的绝对路径（镜像 .sh）
if ($YomkServerPath -and -not [IO.Path]::IsPathRooted($YomkServerPath)) {
    $YomkServerPath = Join-Path (Get-Location).Path $YomkServerPath
}
if (-not $YomkServerPath) {
    Write-Output "错误: 未指定 YomkServer 安装路径"
    exit 1
}
Write-Output "-- YomkServer 安装路径: $YomkServerPath"

# ============ sl 3. configure, build, install ============
Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）: 旧 build/ 缓存为其他生成器时，提示手动删除后重跑，
# 不自动清空——build/ 内可能有用户自留的产物
$cacheGenPath = Join-Path $BuildDir "CMakeCache.txt"
if (Test-Path $cacheGenPath) {
    $genLine = (Select-String -LiteralPath $cacheGenPath -Pattern "CMAKE_GENERATOR:INTERNAL=(.+)" | Select-Object -First 1).Matches[0].Groups[1].Value
    # 三种工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles）
    if ($genLine -ne "Ninja") {
        Write-Output "错误: $BuildDir 缓存的生成器（$genLine）与本轮所需（Ninja）不一致。"
        Write-Output "请手动删除 $BuildDir 目录后重新运行本脚本。"
        exit 1
    }
}
# 安装前缀已由工程 CMakeLists.txt FORCE 固定为 install/，无需传 CMAKE_INSTALL_PREFIX
$ConfigureArgs = @("-S", $ScriptDir, "-B", $BuildDir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                   "-DCMAKE_PREFIX_PATH=$YomkServerPath")
# MSVC: 经 vcvarsall 导入完整编译环境（cl.exe / INCLUDE / LIB / PATH）——Ninja 生成器
# 不做 VS 环境自动探测，须先行导入；指定工具集时以 -vcvars_ver 选中对应 MSVC 版本。
# MinGW / clang++: 显式指定编译器路径，避免多编译器共存时的选择歧义
if ($Toolchain -eq "MSVC") {
    $vsRoot = ""
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $vsRoot = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
    }
    if (-not $vsRoot -or -not (Test-Path (Join-Path $vsRoot "VC\Auxiliary\Build\vcvarsall.bat"))) {
        Write-Output "错误: 未找到 Visual Studio（含 C++ 工具链），无法配置构建"
        exit 1
    }
    # 指定工具集版本时先校验已安装（VC/Tools/MSVC/<版本前缀>），给出友好错误
    if ($toolset) {
        $installed = @(Get-ChildItem (Join-Path $vsRoot "VC\Tools\MSVC") -Directory -ErrorAction SilentlyContinue |
                       Where-Object { $_.Name -like ($toolset + "*") })
        if ($installed.Count -eq 0) {
            Write-Output "错误: 未安装 MSVC 工具集 $toolset（已安装: $((Get-ChildItem (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | ForEach-Object Name) -join ', ')）"
            Write-Output "  请经 VS 安装器『单个组件』补装对应 MSVC v141/v142/v143 生成工具后重试"
            exit 1
        }
    }
    $vcvarsVer = if ($toolset) { " -vcvars_ver=$toolset" } else { "" }
    & cmd /c "call `"$vsRoot\VC\Auxiliary\Build\vcvarsall.bat`" x64$vcvarsVer >nul 2>&1 && set" | ForEach-Object {
        # 把 vcvars 环境导入当前 PS 进程:configure/build/install 是独立进程,
        # Ninja 构建期 cl.exe 需要完整 INCLUDE/LIB/PATH 环境
        $eq = $_.IndexOf("=")
        if ($eq -gt 0 -and -not $_.StartsWith("_")) {
            $k = $_.Substring(0, $eq)
            if ($k -ne "PROMPT") { Set-Item -Path ("env:" + $k) -Value $_.Substring($eq + 1) }
        }
    }
} else {
    $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
    if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
    $ConfigureArgs += "-DCMAKE_CXX_COMPILER=$($cxx.Source)"
}
# 控制台输出码页固定为 UTF-8:cl.exe 子进程的 showIncludes/诊断输出编码随控制台 CP 走，
# conpty 终端 CP936 时中文环境会令 cmake 内部按 UTF-8 解码出不一致字节流（2026-12-15
# rules.ninja 失踪案定位，见会话级 GBK/UTF-8 差异）。幂等无害，UTF-8 终端不受影响
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# 配置失败自动重试一次: 覆盖 Windows 下瞬时文件系统抢占类故障（历史症状为 ninja 报
# CMakeFiles\rules.ninja 找不到，与重试双兜底）；仍失败则为真实配置错误
$ConfigureOk = $false
for ($attempt = 1; $attempt -le 2 -and -not $ConfigureOk; $attempt++) {
    if ($attempt -gt 1) {
        Write-Output "-- 配置失败，疑似杀软/文件系统瞬时抢占（若见 ninja 报 CMakeFiles\\rules.ninja 找不到即此症），重试一次..."
    }
    & cmake @ConfigureArgs
    $ConfigureOk = ($LASTEXITCODE -eq 0)
}
if (-not $ConfigureOk) {
    Write-Output "错误: cmake 配置失败"
    exit 1
}

Write-Output "-- 开始编译..."
# Ninja 单配置生成器忽略 --config Release，保留以兼容多配置历史的调用习惯
& cmake --build $BuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS --target install
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 编译失败"
    exit 1
}

# ============ sl 4. success banner ============
Write-Output ""
Write-Output "==========================================="
Write-Output " $ExeName 编译安装成功!"
Write-Output "-------------------------------------------"
Write-Output " 安装路径:          $InstallDir"
Write-Output " YomkServer 前置路径: $YomkServerPath"
Write-Output " 工具链:            $Toolchain (须与 YomkServer 安装时一致，MSVC/MinGW 产物 ABI 不通用)"
Write-Output " 产物:              $InstallDir\bin\$ExeName.exe"
Write-Output "==========================================="
Write-Output ""
Write-Output "运行以下命令启动（先加载环境，使 PATH 找到 YomkServer.dll；按所用 shell 二选一）:"
Write-Output "    cmd:        call ${InstallDir}\setup.bat"
Write-Output "                $ExeName"
Write-Output "    PowerShell: . ${InstallDir}\setup.ps1"
Write-Output "                $ExeName"
Write-Output "说明:"
Write-Output "  - 若 YomkServer 经其 build_windows.bat 安装，其 DLL 目录已在用户 PATH 中，"
Write-Output "    也可不经 setup 脚本直接运行 $InstallDir\bin\$ExeName.exe"
Write-Output "  - setup.bat 经 call 只对当前 cmd 会话生效；setup.ps1 必须点源（开头带空格的 .）"
Write-Output "    加载，普通运行是子进程、PATH 不回传；新开终端需重新加载"
exit 0
```

### setup.bash.in
```bash
#!/bin/bash
# 环境配置脚本
# 用法: source install/setup.bash

# 变量名带前缀：本脚本被 source 时处于调用方作用域，避免覆盖调用方的同名变量（如 SCRIPT_DIR）
YOMK_SETUP_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

export PATH="${YOMK_SETUP_DIR}/bin:$PATH"
export LD_LIBRARY_PATH="@YomkServer_LIB_DIR@:$LD_LIBRARY_PATH"

echo "environment loaded."
echo "  bin: ${YOMK_SETUP_DIR}/bin"
echo "  lib: @YomkServer_LIB_DIR@"
```

### setup.bat.in
```bat
@echo off
REM Environment setup script (Windows counterpart of setup.bash; variables are expanded
REM by CMake configure_file; do not write at-sign words in comments - configure_file
REM blanks undefined ones). Usage:
REM   cmd:        call install\setup.bat
REM   PowerShell: cmd /c "call install\setup.bat && TemplateProject"
REM Prefixed variable name: when called from a running shell the caller's same-named
REM variables are not clobbered
set "YOMK_SETUP_DIR=%~dp0"
set "PATH=%YOMK_SETUP_DIR%bin;@YomkServer_BIN_DIR@;%PATH%"
echo environment loaded.
echo   bin: %YOMK_SETUP_DIR%bin
echo   lib: @YomkServer_BIN_DIR@
```

### setup.ps1.in
```powershell
# Environment setup script (PowerShell counterpart of setup.bat; variables are expanded
# by CMake configure_file; do not write at-sign words in comments - configure_file blanks
# undefined ones).
# Usage (PowerShell, dot-source so the PATH change affects the CURRENT session):
#   . install\setup.ps1
#   TemplateProject        (or .\install\bin\TemplateProject.exe)
# Note: running this script WITHOUT the dot (.\install\setup.ps1) spawns a child process
# and its PATH change dies with it - the dot is mandatory, same as `call` semantics for
# setup.bat in cmd.
$YomkSetupDir = $PSScriptRoot
$env:PATH = "$YomkSetupDir\bin;@YomkServer_BIN_DIR@;$env:PATH"
Write-Output "environment loaded."
Write-Output "  bin: $YomkSetupDir\bin"
Write-Output "  lib: @YomkServer_BIN_DIR@"
```

### README.md
````markdown
# ProjectName

基于 [YomkServer](https://github.com/Solitude-5309/YomkServer) 模块化框架的工程。
YomkServer 是基于 C++17 的模块化高性能服务开发框架，核心设计理念：**「一切皆服务，一切皆请求」**。

## 前置条件

- C++17 编译器
- CMake >= 3.14
- YomkServer 已安装（`build_ubuntu.sh` 安装后自动配置环境变量 `YOMK_PREFIX_PATH` 指向安装路径）

## 编译与运行

```bash
source build_ubuntu.sh
ProjectName
```

## 工程结构

| 目录 | 职责 |
|------|------|
| `boot/` | 生命周期管理（before/start/after） |
| `config/` | 配置文件 |
| `interfaces/` | 载荷（ProjectPayload.h）+ 消息包注册（ProjectMsg.h）+ URL/语义描述常量（按服务分子文件） |
| `services/` | 服务实现 |
| `typedefine/` | 公共常量/宏/类型定义 |
| `test/` | 单元测试文件 |
| `scripts/` | 项目辅助脚本 |
````

**运行输出**（实测：模板工程按代理验收轨道 `cmake -S <工程> -B <工程>/build -G Ninja -DCMAKE_PREFIX_PATH="$YOMK_PREFIX_PATH" && cmake --build <工程>/build` 构建后运行，YomkServer 3.9.1；节选）：

```text
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::before] [17] starting...
[2026-12-02 15:33:57.780] [INFO ] [ConfigService::init] [36] install func [ /load /get /set /reload /version ] to /ConfigService
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [56] started successfully.
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [74] config name:  TemplateProject
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [90] project version:  0.0.1
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [108] config description:  Create a new project based on YomkServer
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [125] ---- ConfigService 内省 （/functions， 5  个端点）----
...（中略：/get /load /reload /set /version 五端点的期望消息与语义描述逐条输出）...
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [171] fn_pool concat:  TemplateProject!
[2026-12-02 15:33:57.780] [INFO ] [main] [11] running, press Enter to exit.
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [138] async get name:  TemplateProject
[2026-12-02 15:33:57.780] [INFO ] [MyBoot::after] [149] event loop got:  hello from loop
```

---

## 示例1：扩展业务服务（在已有工程中添加新服务）

演示在示例0基础上添加 `UserService`，展示完整的扩展流程。

### 1. 添加消息包（interfaces/ProjectPayload.h + interfaces/ProjectMsg.h 追加）
```cpp
// ProjectPayload.h：定义完所有的结构体后，统一在 ProjectMsg.h 注册
namespace yomk::payload::prj
{
// UserService 消息包
struct UserQuery
{
    std::string userId;
};

struct UserInfo
{
    std::string userId;
    std::string name;
    int age;
};
}  // namespace yomk::payload::prj
```
```cpp
// ProjectMsg.h
YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::UserQuery, UserQuery, d);
YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::UserInfo, UserInfo, d);
```

### 2. 创建服务（services/UserService.h）
```cpp
#pragma once
#include <yomk/server/YomkServerApi.h>

#include "interfaces/ProjectMsg.h"

using namespace yomk::payload;

class UserService : public YomkService
{
public:
    UserService(YomkServer* server);
    virtual ~UserService() {}
    virtual int init() override;

private:
    yomk::payload::Response getUser(YomkConstMsgPtr msg);
    yomk::payload::Response createUser(YomkConstMsgPtr msg);
};
```

### 3. 实现服务（services/UserService.cpp）
```cpp
#include "UserService.h"

UserService::UserService(YomkServer* server) : YomkService(server)
{
    name("/UserService");
}

int UserService::init()
{
    installFunc("/get_user", &UserService::getUser, yomk::msgs::prj::UserQuery::kTypeName, yomk::url::kUsrGetUserDesc);
    installFunc("/create_user", &UserService::createUser, yomk::msgs::prj::UserInfo::kTypeName, yomk::url::kUsrCreateUserDesc);
    yomk::log().tag("UserService::init").info("install func [ /get_user /create_user ] to", name());
    return 0;
}

yomk::payload::Response UserService::getUser(YomkConstMsgPtr msg)
{
    auto query = yomk::msgs::unpack<yomk::msgs::prj::UserQuery>(msg);
    if (!query)
    {
        return {yomk::payload::ResStatus::Failed,
            query.error()};
    }
    yomk::log().tag("UserService::getUser").info("query user: ", query->d.userId);

    // 业务逻辑...
    UserInfo info{query->d.userId, "Alice", 25};
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::UserInfo::shared(info));
}

yomk::payload::Response UserService::createUser(YomkConstMsgPtr msg)
{
    auto user = yomk::msgs::unpack<yomk::msgs::prj::UserInfo>(msg);
    if (!user)
    {
        return {yomk::payload::ResStatus::Failed,
            user.error()};
    }
    yomk::log().tag("UserService::createUser").info("create user: ", user->d.name);

    // 跨服务调用示例：读取配置（请求域链，单表达式内联；kCfgGet 见 interfaces/ConfigServiceUrl.h，需引入该头）
    yomk::payload::Response cfgResp = yomk::server().url(yomk::url::kCfgGet)
                                         .msg(yomk::msgs::prj::ConfigKey::shared(yomk::payload::prj::ConfigKey{"server.name"})).request();

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "user created");
}
```

### 4. 注册到 Boot（boot/MyBoot.cpp 修改）
```cpp
// 头部添加
#include "services/UserService.h"

// start() 映射表中添加
{"/UserService", []() { return new UserService(yomk::server().instance().get()); }},
```

### 5. 启动列表（main.cpp 修改）
```cpp
yomk::server().boot(std::make_unique<MyBoot>(std::vector<std::string>{"/ConfigService", "/UserService"})).run();
```

### 6. CMakeLists.txt 添加源文件
```cmake
add_executable(${PROJECT_NAME}
    main.cpp
    boot/MyBoot.cpp
    services/ConfigService.cpp
    services/UserService.cpp
)
```

---

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkService`，YomkServer 3.9.1，节选。该程序为框架核心 API 全景演示，与示例0/示例1 的服务编写方式互为参照）：

```text
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [478] 机械臂控制 x YomkService 示例：控制柜一次上电会话贯穿 8 个场景，覆盖服务定义与调用全部用户接口
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [479] 日志按 tag 分层：arm.demo=叙事与结果 / arm.boot=启动编排 / arm.motion=运动服务函数体 / arm.telemetry=留痕服务函数体（同步调用在调用方线程执行）
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [97] ========== 场景 1：控制柜上电与工位注册（version() / instance() / create() / run() / services()）==========
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [222] [yomk::server().version()] version=3.9.1
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [225] [yomk::server().instance()] instance=ready
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [156] 开始执行 运动工位上线：一步创建并注册 /MotionService
[2026-12-02 15:26:59.969] [INFO ] [arm.motion] [15] init: install /echo (no meta), /move [MoveCmd] + description
[2026-12-02 15:26:59.969] [INFO ] [arm.demo] [160] [create() /MotionService] ret=0(成功)
[2026-12-02 15:26:59.969] [INFO ] [arm.boot] [11] before: prepare resources before services (none needed here)
[2026-12-02 15:26:59.969] [INFO ] [arm.boot] [17] start: register services from creator map
[2026-12-02 15:26:59.970] [INFO ] [arm.boot] [46] after: post-start tasks (warmup, notify, ...)
[2026-12-02 15:26:59.970] [INFO ] [arm.demo] [160] [run() ArmBoot] ret=0(成功)
...（中略）...
[2026-12-02 15:26:59.970] [INFO ] [arm.demo] [97] ========== 场景 2：通讯自检与寻址异常（REQUEST）==========
[2026-12-02 15:26:59.970] [INFO ] [arm.motion] [28] 通讯自检回环：收到 "ping"
[2026-12-02 15:26:59.970] [INFO ] [arm.demo] [130] [REQUEST /MotionService/echo] status=0(ResStatus::Succeeded 成功), msg="echo success", data="echo: ping"
[2026-12-02 15:26:59.970] [INFO ] [arm.demo] [130] [REQUEST /GhostService/echo] status=1(ResStatus::Failed 拒绝或不存在), msg="service not found: /GhostService"
[2026-12-02 15:26:59.970] [INFO ] [arm.demo] [130] [REQUEST /MotionService/not_exist] status=1(ResStatus::Failed 拒绝或不存在), msg="function not found: /not_exist"
```

## 示例2：ContextOpts Checker/Monitor

```cpp
// 检查函数：只允许非空字符串
yomk::payload::CheckStatus nonEmptyChecker(const yomk::payload::ContextOpts& ctx)
{
    auto val = yomk::msgs::unpack<yomk::msgs::String>(ctx.value);
    if (!val || val->d.empty())
        return yomk::payload::CheckStatus::Reject;
    return yomk::payload::CheckStatus::Accept;
}

// 监控函数：记录变更（仅通知发生了一次 set，回传该次键值快照）
void changeLogger(const yomk::payload::ContextOpts& ctx)
{
    auto val = yomk::msgs::unpack<yomk::msgs::String>(ctx.value);
    if (!val)
    {
        return;
    }
    yomk::log().tag("CtxMonitor").info("key=", ctx.key, " new_value=", val->d);
}

// 使用：键级回调只能注册到已存在的键，先 create 再注册
yomk::ctx().key("config").value(yomk::msgs::String::shared("default")).create();
yomk::ctx().key("config").checker_fn(nonEmptyChecker).apply();
yomk::ctx().key("config").monitor_fn(changeLogger).queued(true).apply();   // .queued(true) 省略 = 同步

// 组级开关建组默认关，须显式开启（缺省组名 "main"）
yomk::ctx().group("main").checker().enable();
yomk::ctx().group("main").monitor().enable();

yomk::ctx().key("config").value(yomk::msgs::String::shared("new_value")).set();  // 通过检查并触发监控
yomk::ctx().key("config").value(yomk::msgs::String::shared("")).set();            // 被拒绝（Failed "set context key '{k}' rejected by checker"）

// 类型化读（零拷贝只读快照；未命中回退 with_default 的默认值）
auto val = yomk::ctx().key("config").msg<yomk::msgs::String>().with_default(nullptr).get();  // shared_ptr<const String>

// 读-改-写（值语义）：get_copy() 取独立副本，改完 set 提交；改副本不会写穿存储
auto copy = yomk::ctx().key("config").msg<yomk::msgs::String>().get_copy();
if (copy) { copy->d = "patched"; yomk::ctx().key("config").value(copy).set(); }
```

checker/monitor 使用**服务成员函数**时必须弱绑定，直接用 `weakFunc(&Class::Method)`（按目标类型自动适配），服务删除后 checker 默认放行、monitor 丢弃：

```cpp
int MyService::init() {
    // 前提：键已存在（不存在时 apply 返回 Failed "context key '{k}' does not exist"）
    yomk::ctx().key("config").value(yomk::msgs::String::shared("v")).create();
    yomk::ctx().key("config").checker_fn(weakFunc(&MyService::myChecker)).apply();
    yomk::ctx().key("config").monitor_fn(weakFunc(&MyService::myMonitor)).apply();
    return 0;
}
```

同步/排队 monitor 的值语义相同（都回传该次 set 的临时快照），区别在阻塞性与顺序保证：

- **共同语义**：
  - monitor 仅通知发生了一次 set 事件，并回传该次 set 的键值快照——**不保证快照是最新值**；快照仅回调期有效，需留存请在回调内拷贝 ctx。
  - **值对象一经 set 发布即不可变**：`get()` 返回 `shared_ptr<const T>`、monitor 回调收到的是入库 clone 快照，类型系统上即无法原地修改；需要修改请 `get_copy()` 拿独立副本，改完 `.value(copy).set()` 提交。调用方在 set/create 之后继续改写自己的句柄也不影响存储（写时 clone 入表）。`clone()`/入库快照走**载荷拷贝构造**：值成员天然隔离，裸指针/句柄成员浅拷贝共享底层，需深拷贝时先在载荷上自定义拷贝构造/拷贝赋值（见 docs/YomkMsg.md「载荷拷贝语义」）。
  - 需最新值请在回调内用 `.msg<T>().with_default(...).get()` 重读；校验/拒绝请用 checker，勿用 monitor。
- **同步（默认，`.queued()` 省略或 false）**：
  - 在 set 调用线程上锁外内联执行、通知及时；顺序 set 下按调用序通知，**并发 set 下不保证跨线程顺序**。
  - 回调内可安全调用 `get()`/`.keys()` 等，但**重入 `.set()`（含跨键环）会递归**，不收敛长链将栈溢出。
- **排队（`.queued(true)`）**：
  - 在 set 写锁内投入该组自持的单线程监控池、set 返回后延迟执行；**入队序=提交序 ⇒ 恒按 set 提交序送达（并发 set 亦然）**，随服务 deinit / `yomk::server().shutdown()` 排空停止、不丢。
  - 适合耗时回调（跨服务/落盘/通知）解耦；池线程迭代执行、平栈不溢出，**更适合会在回调内再 set 的状态机/级联回写**（仍需保证收敛，否则任务自续活锁）。

> 提示：正式工程建议 ContextOpts key 用 typedefine 常量定义（示例0 的 `CTX_CONFIG_PATH` 即范例），避免散落的裸字符串。

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkContext`，YomkServer 3.9.1，节选）：

```text
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [653] 机械臂控制 x YomkContext 示例：一次作业会话贯穿 8 个场景，覆盖全部上下文 API
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [654] 日志按 tag 分层：arm.demo=叙事与结果 / arm.guard=校验 / arm.watch=通知 / arm.telemetry=上报
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [105] ========== 场景 1：控制柜上电初始化（yomk::ctx().key().create()）==========
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [150] 开始执行 写入初始运行模式
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [138] [CREATE arm.mode] status: ResStatus::Succeeded
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [150] 开始执行 重复创建同名键
[2026-12-02 15:27:19.974] [WARN ] [Yomk] [/home/fastdds/workspace/git_store/YomkServer/src/ctx/ContextGroup.cpp:66] [create] context key 'arm.mode' already exists
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [138] [CREATE arm.mode (重复)] status: ResStatus::Failed
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [174] [验证] 重复创建同名键 -> ResStatus::Failed(key already exists)：创建排他，更新请用 SET
...（中略）...
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [105] ========== 场景 2：示教器读取状态（yomk::ctx().key().msg<T>().get()）==========
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [168] [GET] arm.speed_ratio = 0.5（命中）
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [168] [GET] arm.payload_kg = 0.0（兜底默认值）
[2026-12-02 15:27:19.974] [INFO ] [arm.demo] [174] [验证] 查询未注册的键 -> 返回兜底默认值 0.0（指针相等），调用方永不拿到空指针
```

## 示例3：EventLoopOpts 异步事件处理

```cpp
// 事件处理函数
yomk::payload::Response taskHandler(YomkConstMsgPtr msg)
{
    auto taskData = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!taskData)
    {
        return {yomk::payload::ResStatus::Failed,
            taskData.error()};
    }
    yomk::log().tag("TaskHandler").debug("processing in thread: ", std::this_thread::get_id());
    return {yomk::payload::ResStatus::Succeeded, "task done"};
}

// 启动事件循环（handle_fn = 循环默认处理函数；msg_name 可加声明期望类型，仅内省元数据）
yomk::event_loop().loop("worker_loop").handle_fn(taskHandler).msg_name(yomk::msgs::String::kTypeName).start();

// 异步投递（走默认处理函数；tag 可选，仅内省可见）
yomk::event_loop().msg(yomk::msgs::String::shared("task_1")).loop("worker_loop").post();
yomk::event_loop().msg(yomk::msgs::String::shared("task_tagged")).loop("worker_loop").tag("billing").post();

// 单次事件指定临时处理器（优先于默认处理函数）
yomk::event_loop().msg(yomk::msgs::String::shared("task_2")).loop("worker_loop")
    .handle_fn([](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, "one-shot done"}; })
    .post();

// 异步取结果：on_done 回调在事件执行完毕后调用一次，参数即处理函数的 Response
// 回调在循环线程执行：只做轻量处理、不得阻塞、不得在回调内对同一循环 post_wait/stop/destroy，
// 捕获对象生命周期须覆盖执行（成员函数用 weakFunc），且不得与 post_wait() 同时使用
yomk::event_loop().msg(yomk::msgs::String::shared("task_3")).loop("worker_loop")
    .on_done([](yomk::payload::Response result) {
        // 轻量处理 result.status / result.msg（异常与销毁丢弃也经此以 Failed 终结）
    })
    .post();

// 同步投递：阻塞等待执行完成，返回值即处理函数的执行结果（status/msg/data 原样透传，语义同 request()）
yomk::payload::Response result = yomk::event_loop().msg(yomk::msgs::String::shared("task_4"))
                                     .loop("worker_loop").post_wait();

// 内省：状态 + 队列头 5 条 tag 采样
yomk::event_loop().loop("worker_loop").tag_count(5).info();

// 停止：仅退出工作线程，未执行的排队事件保留在队列（再次 start() 续跑，事件不丢失；
// 注意同名 start() 复用既有实例，本次累积的 handle_fn/msg_name 不生效）
yomk::event_loop().loop("worker_loop").stop();

// 销毁：先停止退出工作线程、再清空未执行的排队事件（不可续跑），彻底释放
yomk::event_loop().loop("worker_loop").destroy();
```

失败契约：循环不存在 `Failed` "event loop '{n}' does not exist"；已停止（未销毁）时投递 `Failed` "event loop '{n}' not running, post rejected"（post_wait 同款 "...post wait rejected"）；`destroy()` 丢弃在队事件时等待者 / 回调收到 `Failed` "event loop destroyed, pending event discarded"；处理函数抛异常收敛为 `Failed` "event handler threw: <what>"（循环继续存活）；`.on_done()` 与 `post_wait()` 互斥（同时设置返回 `Invalid` 且不发请求）。

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkEventLoop`，YomkServer 3.9.1，节选）：

```text
[2026-12-02 15:27:39.977] [INFO ] [arm.demo] [556] 机械臂产线 x YomkEventLoop 示例：一次班次贯穿 9 个场景，覆盖全部事件循环 API
[2026-12-02 15:27:39.977] [INFO ] [arm.demo] [557] 日志按 tag 分层：arm.demo=叙事与结果 / arm.motion=运动循环线程 / arm.teach=示教循环线程
[2026-12-02 15:27:39.977] [INFO ] [arm.demo] [77] ========== 场景 1：产线开班启动运动循环（loop(name).handle_fn(fn).msg_name(m).start() / info()）==========
[2026-12-02 15:27:39.977] [INFO ] [arm.demo] [110] [loop(motionLoop).start()] status: ResStatus::Succeeded
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [100] [loop(motionLoop).info()] status=0(ResStatus::Succeeded 成功), msg="ok"
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [141] [info()] - motionLoop
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [145] [info()]     running: on
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [149] [info()]     pendingCount: 0
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [153] [info()]     defaultFunc: on
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [157] [info()]     msgName: yomk::msgs::String
[2026-12-02 15:27:39.978] [INFO ] [arm.demo] [176] [验证] running=on、defaultFunc=on：专用线程已就绪，未指定函数的事件由 motionHandle 处理
```

## 示例4：FunctionPool 公共函数池

```cpp
// 定义公共函数
yomk::payload::Response validateAmount(YomkConstMsgPtr msg)
{
    auto amountStr = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!amountStr)
    {
        return {yomk::payload::ResStatus::Failed,
            amountStr.error()};
    }
    double amount = std::stod(amountStr->d);
    if (amount <= 0)
        return {yomk::payload::ResStatus::Failed, "invalid amount"};
    return {yomk::payload::ResStatus::Succeeded, "valid"};
}

// 注册（msg_name/description 可省略，仅内省元数据）+ 调用（阻塞至函数执行完成）
yomk::fn_pool().fn_name("validate_amount").fn(validateAmount).msg_name(yomk::msgs::String::kTypeName).install();
yomk::payload::Response resp = yomk::fn_pool().fn_name("validate_amount").msg(yomk::msgs::String::shared("100.5")).call();

// 同名重复 install 即运行时热替换，无需先注销（返回 Succeeded）
yomk::fn_pool().fn_name("validate_amount").fn(newValidator).install();

// 注销（注销后调用返回 ResStatus::Failed）
yomk::fn_pool().fn_name("validate_amount").uninstall();
```

服务成员函数注册到 FunctionPool 时必须用 `weakFunc(&Class::Method)` 弱绑定，服务删除（`srv_name().remove()`）后回调自动失效（返回 `Failed`）而非悬垂 this 崩溃：

```cpp
int MyService::init() {
    yomk::fn_pool().fn_name("my_work").fn(weakFunc(&MyService::doWork)).install();
    return 0;
}

void MyService::deinit() {
    // 可选：删除服务时框架自动调用，也可主动注销外部注册的回调
    yomk::fn_pool().fn_name("my_work").uninstall();
}
```

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkFunctionPool`，YomkServer 3.9.1，节选）：

```text
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [408] 机械臂产线 x YomkFunctionPool 示例：一次班次贯穿 6 个场景，覆盖全部函数池 API
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [409] 日志按 tag 分层：arm.demo=叙事与结果 / arm.tool=工具函数体（调用方线程同步执行）
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [64] ========== 场景 1：开班登记工具函数（install()(name+fn 二步) / call()）==========
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [107] [install() tool.payloadSum] status: ResStatus::Succeeded
[2026-12-02 15:28:07.224] [INFO ] [arm.tool] [179] 负载合计工具执行：收到 3 轴负载（调用方线程同步执行）
[2026-12-02 15:28:07.224] [INFO ] [arm.tool] [189] 负载合计工具完成：payload=25kg
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [97] [call() tool.payloadSum] status=0(ResStatus::Succeeded 成功), msg="payload=25kg", data="25"
...（中略）...
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [64] ========== 场景 2：带元数据登记工具（install()(四步带元数据) / info() / call()）==========
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [107] [install() tool.handshake (4参)] status: ResStatus::Succeeded
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [138] [info()] - tool.handshake
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [142] [info()]     msgName: yomk::msgs::String
[2026-12-02 15:28:07.224] [INFO ] [arm.demo] [142] [info()]     description: 班次握手：向指定操作工回执问候
```

## 示例5：服务内省（调试）

内省类型元数据由 installFunc 第三参声明（引用 `T::kTypeName`、禁手写）、函数说明由第四参声明（多行五章节块，仅作内省元数据，不参与运行时校验）：

```cpp
int DemoService::init()
{
    installFunc("/with_type", &DemoService::withType, yomk::msgs::String::kTypeName);  // 内省可见类型 String
    installFunc("/with_desc", &DemoService::withType, yomk::msgs::String::kTypeName, "对函数的说明");  // 四参：内省可见类型 + 说明
    // 四参说明按五章节填写（某章节无内容时保留标题、正文留空）
    installFunc("/no_type", &DemoService::noType, "", R"(
# Overview
无类型演示端点：不声明期望消息类型，内省 msgName 为空串。

# Inputs
无（不带请求包）。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步纯读；幂等。

# Notes
仅演示内省元数据，无实际业务。
)");  // 不声明类型，内省无类型
    return 0;
}

// 内省查询以演示服务 /DemoService 为例；实际工程中 URL 一律引用各自 XxxUrl.h 常量，不裸写字符串字面量
// 全部服务名清单（StringArray）
yomk::payload::Response resp = yomk::srv_info().services();
auto arr = yomk::msgs::unpack<yomk::msgs::StringArray>(resp.data);
if (arr) { /* arr->d: ["/DemoService", "/YomkServerInfo", ...] */ }

// 指定服务的函数清单（FunctionEntryInfoList 结构化清单：funcName/msgName/description，msg 恒 "ok"）
resp = yomk::srv_info().srv_name("/DemoService").functions();

// 单函数元信息（结构化 FunctionEntryInfo 包，msg 恒 "ok"）
resp = yomk::srv_info().fn_url("/DemoService/with_type").info();  // Succeeded，msgName = "String"
resp = yomk::srv_info().fn_url("/DemoService/with_desc").info();  // Succeeded，msgName = "String"，description = "对函数的说明"
resp = yomk::srv_info().fn_url("/DemoService/not_exist").info();  // Failed

// 全量拓扑（ServiceInfoList 层级包：serviceName 服务名 + funcs 函数元信息列表）
resp = yomk::srv_info().all();
```

说明：FunctionPool 动态注册的函数无类型元数据时内省显示为空；模块内层内省由各模块自行实现（四个内置模块均已完成，见下）。

### Context 模块内省

```cpp
yomk::ctx().key("str_key").value(yomk::msgs::String::shared("v1")).create();
yomk::ctx().key("str_key").checker_fn(myChecker).apply();
yomk::ctx().key("str_key").monitor_fn(myMonitor).queued(true).apply();

// 键名清单（StringArray；末位可选组名，缺省 main）
yomk::payload::Response resp = yomk::ctx().keys();                // arr->d: ["str_key"]

// 单键元信息：结构化 ContextEntryInfo 包（key/typeName/enableChecker/monitorCount/asyncMonitorCount/group，msg 恒 "ok"）
resp = yomk::ctx().key("str_key").info();     // Succeeded
resp = yomk::ctx().key("not_exist").info();   // Failed

// 组名清单（StringArray）与跨组聚合（ContextGroupInfoList：组名 groupName + 组级开关 checkerEnabled/monitorEnabled + 该组全部键元信息 keys）
resp = yomk::ctx().groups();
resp = yomk::ctx().all();
```

注意：`.create()` 值为空被拒绝（`Failed` "create context key '{k}' failed: value is empty"），该键不会出现在内省结果中；内省只读，取实际值走 `.msg<T>().with_default(...).get()`。

### EventLoop 模块内省

Event 可携带 tag 标记（`post` 链上 `.tag(t)` 可选，缺省空）；启动时可用 `.msg_name(yomk::msgs::String::kTypeName)` 声明默认处理函数期望的消息类型（引用 T::kTypeName 禁手写，仅内省元数据）：

```cpp
yomk::event_loop().loop("loop_a").start();
yomk::event_loop().loop("loop_b").handle_fn(defaultHandle).msg_name(yomk::msgs::String::kTypeName).start();

// 投递事件时可选打 tag（仅内省标记，不参与路由/处理）
yomk::event_loop().msg(yomk::msgs::String::shared("data")).loop("loop_a").handle_fn(myHandle).tag("tag1").post();

// 循环名清单（StringArray 字典序）
yomk::payload::Response resp = yomk::event_loop().loops();   // arr->d: ["loop_a", "loop_b"]

// 单循环元信息：EventLoopEntryInfo（loopName/running/pendingCount/hasDefaultHandleFunc/msgName/nextTags）
// nextTags 存原值取 n 条（队列不足 n 时全部列出），n 缺省 3；msg 恒 "ok"
resp = yomk::event_loop().loop("loop_a").info();
resp = yomk::event_loop().loop("loop_a").tag_count(5).info();
resp = yomk::event_loop().loop("not_exist").info();     // Failed

// 全量循环元信息（EventLoopEntryInfoList，元素为单查同款）
resp = yomk::event_loop().all();
```

注意：内省只读；观察队列积压 tag 需保持循环运行（`stop()` 保留队列，`destroy()` 清空）。

### FunctionPool 模块内省

注册时可用 `.msg_name(m)` 声明期望消息类型、`.description(d)` 追加函数说明（与 installFunc 第三/四参同款语义，仅内省元数据）：

```cpp
yomk::fn_pool().fn_name("func_a").fn(funcA).msg_name(yomk::msgs::String::kTypeName).install();
yomk::fn_pool().fn_name("func_desc").fn(funcA).msg_name(yomk::msgs::String::kTypeName).description("函数说明").install();
yomk::fn_pool().fn_name("func_b").fn(funcB).install();

// 注册函数名清单（StringArray）
yomk::payload::Response resp = yomk::fn_pool().fn_names();     // arr->d: ["func_a", "func_b", "func_desc"]

// 单函数元信息（结构化 FunctionEntryInfo 包，msg 恒 "ok"；未注册 Failed）
resp = yomk::fn_pool().fn_name("func_a").info();       // funcName="func_a" msgName="String"
resp = yomk::fn_pool().fn_name("not_exist").info();    // Failed

// 全量函数元信息（FunctionEntryInfoList）
resp = yomk::fn_pool().all();
```

注意：内省只读；注销后函数立即从内省结果中消失。

### Logger 模块内省

```cpp
yomk::log_mgr().dir("/tmp").file("info_logger").create();          // 创建文件日志器
yomk::log().tag("auto_logger").info("hello");  // tag 即控制台日志器名：按需自动创建并显示 [auto_logger]

// 日志器名清单：按类型查询（StringArray，纯名、字典序）
yomk::payload::Response resp = yomk::log_mgr().console().loggers();
// arr->d: ["auto_logger", "main"]（main 为框架预创建的默认日志器）
resp = yomk::log_mgr().file().loggers();
// arr->d: ["info_logger"]

// 单器状态（LoggerEntryInfo：loggerName/type/dir，msg 恒 "ok"；两表允许同名，须按类型精确单查）
resp = yomk::log_mgr().console("main").info();       // Succeeded，type="console"，dir 空串
resp = yomk::log_mgr().file("info_logger").info();   // Succeeded，type="file"，dir="/tmp"
resp = yomk::log_mgr().console("not_exist").info();  // Failed

// 全量清单（LoggerEntryInfoList，每条内嵌 LoggerStatus 状态段=逐器门控层真值 + proxyOn 报对应侧代理态）
resp = yomk::log_mgr().all();

// 全局主闸状态单查（LoggerStatus：六级别开关 + proxyOn；独立于逐器门控层，两层归因）
resp = yomk::log_mgr().console().status();   // 控制台侧主闸 + 控制台代理态
resp = yomk::log_mgr().file().status();      // 文件侧主闸 + 文件代理态（两套独立）

// 逐器门控（.level(lv) 缺省 Info；具名未命中 Failed 不惰性创建）
yomk::log_mgr().console("auto_logger").level(yomk::payload::LogLevel::Info).disable();  // 仅关该器 INFO
yomk::log_mgr().console("auto_logger").level(yomk::payload::LogLevel::Info).enable();   // 恢复
```

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkServerInfo`，YomkServer 3.9.1，节选）：

```text
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [502] 机械臂产线 x YomkServerInfo 示例：一次班次贯穿 6 个场景，覆盖全部服务自省 API
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [503] 日志按 tag 分层：arm.demo=叙事与结果 / arm.station=装配工位服务函数体（REQUEST 调用方线程同步执行）
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [73] ========== 场景 1：开班点名与工位上线（services() / create() / REQUEST）==========
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [106] [services()] status=0(ResStatus::Succeeded 成功), msg="ok"
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /YomkContext
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /YomkEventLoop
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /YomkFunctionPool
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /YomkLogger
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /YomkServerInfo
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [210] [验证] 5 项即内置服务（/YomkContext /YomkEventLoop /YomkFunctionPool /YomkLogger /YomkServerInfo），自省服务开箱即用无需注册
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [132] 开始执行 装配工位上线：注册 /ArmStation
[2026-12-02 15:28:47.231] [INFO ] [arm.station] [244] init: install /report (no meta), /quality_check [QualityCheckReq] + description
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [136] [create() /ArmStation] ret=0(成功)
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [125] 开始执行 复查在册服务清单
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [142] [services()] - /ArmStation
[2026-12-02 15:28:47.231] [INFO ] [arm.demo] [210] [验证] 清单多一项 /ArmStation 且排最前：服务名按字典序排列，注册即时反映到下一次查询
```

## 示例6：文件日志与门控/代理

```cpp
// 创建文件日志器（.dir() 须先于 .file() 累积），再经 to_file 写入，最后显式刷盘
yomk::log_mgr().dir("./logs").file("app").create();
yomk::log().to_file("app").info("Application started");
yomk::log().to_file("app").tag("Security").warn("Suspicious activity");   // .tag 可与 to_file 叠加
yomk::log_mgr().file("app").flush();

// 文件门控两级 AND：无具名 = 全局主闸，具名 = 仅该日志器（未命中 Failed 不惰性创建）
yomk::log_mgr().file("app").level(yomk::payload::LogLevel::Info).disable();
yomk::log().to_file("app").info("hidden while off");    // 被门控吞掉，缓冲无此行
yomk::log_mgr().file("app").level(yomk::payload::LogLevel::Info).enable();

// 删除日志器：同名 console/file 两表一并清除（均无命中才 Failed）；移除时析构自动落盘，
// 但不删除磁盘上的 .log 文件（数据保全，清理归调用方）
yomk::payload::Response del = yomk::log_mgr().file("app").remove();   // Succeeded, msg: "removed console:0 file:1"
yomk::log_mgr().file("app").remove();                                 // Failed, msg: "logger 'app' not found"
// 注：默认日志器 "main" 无特殊保护，删除后下次写控制台日志惰性重建

// 控制台日志代理
bool myLogProxy(const yomk::payload::LogOpts& log)
{
    std::cout << "[" << log.loggerName << "] " << log.content << std::endl;
    return false;   // 消费该条，不再走框架默认输出
}
yomk::log_mgr().console().proxy(myLogProxy).apply();
yomk::log_mgr().console().proxy(nullptr).apply();   // 卸载代理恢复默认输出；内省状态段 proxyOn 随之回 false

// 文件日志代理：与控制台代理相互独立，false 拦截该条不落盘、true 穿透默认落盘
yomk::log_mgr().file().proxy([](const yomk::payload::LogOpts& log) {
    return log.level != yomk::payload::LogLevel::Debug;   // 拦截 DEBUG 不落盘，其余放行
}).apply();
yomk::log_mgr().file().proxy(nullptr).apply();

// 位置前缀三开关（进程级，控制台与文件同时生效；初值承接当前状态，apply 一次性落定）
yomk::log_mgr().location().show_file(true).show_func(true).apply();   // [file:line:func] 以 ':' 拼接
yomk::log_mgr().location().show_line(false).apply();                  // 关断段整体省略
```

输出行格式：`[YYYY-MM-DD HH:MM:SS.mmm] [INFO ] [tag] [42] 内容`（级别定宽 5；默认前缀仅行号）。

**运行输出**（实测：`LD_LIBRARY_PATH=bin ./bin/ExampleYomkLogger`，YomkServer 3.9.1，节选）：

```text
[2026-12-02 15:28:27.227] [INFO ] [arm.demo] [606] 机械臂产线 x YomkLogger 示例：一次班次贯穿 6 个场景，覆盖全部日志 API
[2026-12-02 15:28:27.228] [INFO ] [arm.demo] [607] 日志按 tag 分层：arm.demo=叙事与结果 / main=默认日志器 / arm.joint=关节模块（演示自定义 tag）/ blackbox、shiftlog=文件器
[2026-12-02 15:28:27.251] [INFO ] [arm.demo] [75] ========== 场景 1：班前点检报文分级（log().info/warn/error/debug + .tag(...) 版）==========
[2026-12-02 15:28:27.251] [DEBUG] [main] [242] 插补周期 4ms，指令缓冲占用 12%
[2026-12-02 15:28:27.251] [INFO ] [main] [243] 班前点检通过：产线就绪，工单 W-1024 下发
[2026-12-02 15:28:27.251] [WARN ] [main] [244] 减速器油温 68℃，接近 70℃ 预警线
[2026-12-02 15:28:27.251] [ERROR] [main] [245] j2 轴伺服过流，已触发保护区急停
[2026-12-02 15:28:27.251] [INFO ] [arm.demo] [169] [验证] 四条日志级别字段各异、[行号] 即调用处：被演示的日志行夹在开始行与结果行之间，归属一目了然
[2026-12-02 15:28:27.251] [INFO ] [arm.joint] [250] j1 轴到位，定位偏差 0.02mm
[2026-12-02 15:28:27.251] [DEBUG] [arm.joint] [252] j1 轴电流 3.2A，力矩 12Nm
```

---

## 示例7：标准扩展模板（创建新扩展时必须生成）

将 `ExtensionName` 替换为用户指定的扩展名，所有文件必须完整生成。

### 目录结构
```text
ExtensionName/
├── include/
│   └── extension/            // 小写扩展名目录，安装后对外引用统一 <yomk/<扩展名小写>/...>
│       ├── ExtensionService.h
│       ├── ExtensionApi.h    // 模块 API：链式域入口 yomk::ext()（四件套，参考 include/yomk 各域设计）
│       ├── ExtensionMsg.h    // 模块消息包目录（YOMK_DEFINE_MSG_NS，消息落 yomk::msgs::ext）
│       ├── ExtensionPayload.h // 模块专属载荷目录（namespace yomk::payload::ext）
│       └── ExtensionUrl.h    // 模块 URL 常量与语义描述常量（namespace yomk::url::ext）
├── src/
│   └── ExtensionService.cpp
├── test/
│   ├── CMakeLists.txt
│   ├── ConsoleUtf8.h
│   └── TestExtension.cpp
├── cmake/
│   └── ProjectConfig.cmake.in
├── build_ubuntu.sh
├── build_windows.bat
├── build_windows.ps1
├── CMakeLists.txt
└── README.md
```

头文件分层（推荐规则，默认遵循，不强制）：`include/` 只放导出给下游的对外接口头文件（服务类声明）；内部头文件（辅助类、内部数据结构等实现细节）直接放 `src/`，`install(DIRECTORY include/ ...)` 只安装 `include/` 内容，内部头文件天然不安装、对下游不可见。对外头文件放 `include/<扩展名小写>/`（安装后 `<yomk/<扩展名小写>/...>` 引用，与 SDK 各域共用 `<prefix>/include` 同一 include 根）。

### include/extension/ExtensionUrl.h
```cpp
#pragma once
#include <string_view>

// /ExtensionService/* 扩展服务 URL 常量：与 SDK 内置模块同风格（参考 yomk/fn_pool/YomkFunctionPoolUrl.h），
// inline constexpr std::string_view 编译期常量，请求链全程 string_view 透传，调用路径零堆分配。
// yomk::url::ext 为扩展子命名空间：扩展的 url 常量落各自子命名空间，不占 yomk::url 根；
// 常量名一律 k 前缀 + PascalCase：域已由命名空间表达，不再自我前缀（kVersion 而非 kExtVersion）；
// 语义描述常量取同名 + Desc（kVersionDesc）。规范见 docs/yomk命名原则.md §1.4 / §5。
namespace yomk::url::ext
{
// /ExtensionService/*（语义描述与 URL 常量集中置放：URL 集中在前、Desc 集中在后，按序一一对应）
inline constexpr std::string_view kVersion = "/ExtensionService/version";
inline constexpr std::string_view kEcho = "/ExtensionService/echo";

// 语义描述常量：与上方 URL 常量按序一一对应（installFunc 第四参引用；格式惯例见 docs/YomkServer.md「内省描述惯例」）
inline constexpr const char* kVersionDesc = R"(
# Overview
返回扩展版本号，用于确认当前加载的扩展构建版本。

# Inputs
无（不带请求包）。

# Outputs
data 为 String 包（"extension v<版本号>"，版本号由编译期 EXTENSION_VERSION 注入），msg "ok"。

# Behavior
同步纯读，不修改任何状态；幂等。

# Notes
无失败分支。
)";

inline constexpr const char* kEchoDesc = R"(
# Overview
原样回显请求文本，用于演示扩展的带包请求往返（自定义消息收发与解包校验）。

# Inputs
data 为 ExtEchoReq 包（d.text 为待回显文本）。

# Outputs
成功：data 为 ExtEchoRsp 包（d.text 与请求一致），msg "ok"；
失败：data 为空，msg 为解包失败原因（"msg is not yomk::msgs::ext::ExtEchoReq, got '<实际类型>'"）。

# Behavior
同步纯读，不修改任何状态；对合法 ExtEchoReq 幂等。

# Notes
分发期不校验消息类型，错型/空包由本函数 unpack 判空兜错回 Failed。
)";
}  // namespace yomk::url::ext
```

### include/extension/ExtensionPayload.h
```cpp
#pragma once
#include <string>

#include "yomk/server/YomkServerPayload.h"

// Extension 扩展专属载荷（namespace yomk::payload::ext，扩展专属子命名空间，不占 yomk::payload 根）。
// 扩展业务的数据结构在此定义，形态参考 yomk/fn_pool/YomkFunctionPoolPayload.h：
// 模板自带 echo 业务的一对请求/应答载荷，均被 ExtensionService 实际使用；新增业务在此按同形式追加。
//
namespace yomk::payload::ext
{
struct ExtEchoReq
{
    std::string text;
};

struct ExtEchoRsp
{
    std::string text;
};
}  // namespace yomk::payload::ext
```

### include/extension/ExtensionMsg.h
```cpp
#pragma once

#include "ExtensionPayload.h"
#include "yomk/msg/YomkMsg.h"

// Extension 扩展专属消息包（成员名均为 d，与 SDK 各 Yomk{Module}Msg.h 同一设计）。
// 消息经 YOMK_DEFINE_MSG_NS 声明：类落 yomk::msgs::ext 子命名空间（不占 yomk::msgs 根），
// kTypeName 为全限定 "yomk::msgs::ext::ExtEchoReq"，命名空间隔离与运行期类型 ID 唯一由同一机制保证。
// 各处声明的期望消息类型名（installFunc 第三参 / unpack 期望类型）一律引用 T::kTypeName，禁止手写消息名字符串。
// 模板自带 echo 业务的一对请求/应答消息（与同名载荷配套，installFunc/unpack/应答构造均在用），
// 新增业务消息在此按同形式追加，参考 yomk/fn_pool/YomkFunctionPoolMsg.h：
//
YOMK_DEFINE_MSG_NS(ext, yomk::payload::ext::ExtEchoReq, ExtEchoReq, d);
YOMK_DEFINE_MSG_NS(ext, yomk::payload::ext::ExtEchoRsp, ExtEchoRsp, d);
```

### include/extension/ExtensionApi.h
```cpp
#pragma once
#include "ExtensionMsg.h"
#include "ExtensionPayload.h"
#include "ExtensionUrl.h"
#include "yomk/server/YomkServerApi.h"

// Extension 模块 API 头（四件套之 Api，与 SDK 各 Yomk{Module}Api.h 同一链式域入口设计）。
// 设计约定：
// 1. Api 头是模块自己的 API，只写本模块业务的终结方法（模板为 version() 与 echo(req)），
//    不重复封装通用请求链（url/msg/request 归 yomk::server()）；
// 2. 也可以完全不写 API 方法，但须在本文件注释写清统一调用方式及 url 的功能作用，
//    如：yomk::server().url(yomk::url::ext::kVersion).request() —— version 即 /ExtensionService/version 版本查询；
//    yomk::server().url(yomk::url::ext::kEcho).msg(<msg>).request() —— echo 即 /ExtensionService/echo 回显；
// 3. 请求一律优先使用统一请求接口 yomk::server().url(<url>).msg(<msg>).request()，
//    扩展终结方法只是其上的薄封装（如 yomk::ext().version()、yomk::ext().echo(req)），屏蔽裸 URL、不另造请求通道。
// Builder 落 yomk::detail::ext 子命名空间，域入口 yomk::ext() 保持不变。
namespace yomk::detail::ext
{
class ExtBuilder
{
public:
    /**
     * @brief Version query terminal call
     * @return Response packet; Invalid if not initialized
     */
    // @zh: 版本查询终结
    // @zh: return Response 应答包; 未初始化返回 Invalid
    yomk::payload::Response version()
    {
        return yomk::server().url(yomk::url::ext::kVersion).request();
    }

    /**
     * @brief Echo terminal call
     * @param req Echo request payload (d.text echoed verbatim)
     * @return Response packet; data is ExtEchoRsp on success, Failed on wrong type or empty message; Invalid if not initialized
     */
    // @zh: 回显终结
    // @zh: param req 回显请求载荷（原样回显 d.text）
    // @zh: return Response 应答包; 成功 data 为 ExtEchoRsp，错型/空包回 Failed; 未初始化返回 Invalid
    yomk::payload::Response echo(const yomk::payload::ext::ExtEchoReq& req)
    {
        return yomk::server().url(yomk::url::ext::kEcho).msg(yomk::msgs::ext::ExtEchoReq::shared(req)).request();
    }
};
}  // namespace yomk::detail::ext

namespace yomk
{
/**
 * @brief Extension domain chained entry
 * @return ExtBuilder (by value, for single-expression chained calls only)
 */
// @zh: Extension 扩展域链式入口
// @zh: return ExtBuilder（按值, 仅用于单表达式链式调用）
inline detail::ext::ExtBuilder ext()
{
    return detail::ext::ExtBuilder{};
}
}  // namespace yomk
```

### include/extension/ExtensionService.h
```cpp
#pragma once
#include <yomk/server/YomkServerApi.h>

using namespace yomk::payload;

// 扩展服务类落 yomk::service::ext 子命名空间，不占各根命名空间；
// yomk::ext 为链式入口函数（函数/命名空间不可同名），故服务域取 yomk::service::ext。
namespace yomk::service::ext
{
class ExtensionService : public YomkService
{
public:
    ExtensionService(YomkServer* server);
    virtual ~ExtensionService() {}
    virtual int init() override;

private:
    yomk::payload::Response version(YomkConstMsgPtr msg);
    yomk::payload::Response echo(YomkConstMsgPtr msg);
};
}  // namespace yomk::service::ext
```

### src/ExtensionService.cpp
```cpp
#include <yomk/log/YomkLoggerApi.h>

#include "extension/ExtensionService.h"

#include "extension/ExtensionApi.h"

namespace yomk::service::ext
{
ExtensionService::ExtensionService(YomkServer* server) : YomkService(server)
{
    name("/ExtensionService");
}

int ExtensionService::init()
{
    installFunc("/version", &ExtensionService::version, "", yomk::url::ext::kVersionDesc);
    installFunc("/echo", &ExtensionService::echo, yomk::msgs::ext::ExtEchoReq::kTypeName, yomk::url::ext::kEchoDesc);
    yomk::log().tag("ExtensionService::init").info("install func [ /version /echo ] to", name());
    return 0;
}

yomk::payload::Response ExtensionService::version(YomkConstMsgPtr msg)
{
    std::string version = "extension v" EXTENSION_VERSION;
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::String::shared(version));
}

yomk::payload::Response ExtensionService::echo(YomkConstMsgPtr msg)
{
    // 分发期不校验消息类型，错型/空包由 unpack 判空在此兜错回 Failed
    auto req = yomk::msgs::unpack<yomk::msgs::ext::ExtEchoReq>(msg);
    if (!req)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, req.error());
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "ok",
        yomk::msgs::ext::ExtEchoRsp::shared(yomk::payload::ext::ExtEchoRsp{req->d.text}));
}
}  // namespace yomk::service::ext
```

### test/CMakeLists.txt
```cmake
cmake_minimum_required(VERSION 3.14)
project(TestExtension LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC /utf-8：UTF-8 源码中的中文注释/字符串字面量按系统码页解码会被截断（对齐扩展主
# CMakeLists 与工程模板的处理）
if(MSVC)
    add_compile_options(/utf-8)
endif()

find_package(YomkServer REQUIRED)
find_package(extension REQUIRED)

message(STATUS "extension version: ${extension_VERSION}")
message(STATUS "extension include dirs: ${extension_INCLUDE_DIRS}")
message(STATUS "extension lib dir: ${extension_LIB_DIR}")
message(STATUS "extension libraries: ${extension_LIBRARIES}")

add_executable(TestExtension TestExtension.cpp)
# ConsoleUtf8.h（控制台 UTF-8 输出适配，与主目录同层放置于 test/）
target_include_directories(TestExtension PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(TestExtension PRIVATE extension::extension YomkServer::YomkServer)
```

### test/TestExtension.cpp
```cpp
#include <yomk/extension/ExtensionApi.h>
#include <yomk/extension/ExtensionService.h>
#include <yomk/server/YomkServerApi.h>

#include "ConsoleUtf8.h"

#include <atomic>
#include <chrono>
#include <iostream>
#include <string>
#include <thread>

using namespace yomk::payload;

static int g_pass = 0;
static int g_fail = 0;

static void check(bool ok, const std::string& name, const std::string& detail)
{
    if (ok)
    {
        std::cout << "[PASS] " << name << ": " << detail << std::endl;
        g_pass++;
    }
    else
    {
        std::cout << "[FAIL] " << name << ": " << detail << std::endl;
        g_fail++;
    }
}

int main(int argc, char* argv[])
{
    ConsoleUtf8::setup();  // Windows 控制台按 UTF-8 解码中文输出（重定向输出不受影响）
    yomk::server().init();

    // 注册 ExtensionService（扩展服务需先注册才能使用；实例所有权移交 server）
    yomk::server().srv<yomk::service::ext::ExtensionService>().create();

    // 1. 无包同步请求：裸 URL 常量 + unpack String（url 常量见 ExtensionUrl.h，经 ExtensionApi.h 已引入）
    Response resp = yomk::server().url(yomk::url::ext::kVersion).request();
    if (resp.status == ResStatus::Succeeded)
    {
        auto version = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
        check(static_cast<bool>(version), "version request", version ? version->d : "");
    }
    else
    {
        check(false, "version request", resp.msg);
    }

    // 2. 链式域入口等价性（四件套 ExtensionApi.h 的 yomk::ext()）
    Response extResp = yomk::ext().version();
    check(extResp.status == ResStatus::Succeeded, "ext().version()",
        extResp.status == ResStatus::Succeeded ? "succeeded" : extResp.msg);

    // 3. 带包请求正常路径：自定义消息往返（ExtEchoReq 进 ExtEchoRsp 出）
    Response echoResp = yomk::ext().echo({"hello"});
    if (echoResp.status == ResStatus::Succeeded)
    {
        auto rsp = yomk::msgs::unpack<yomk::msgs::ext::ExtEchoRsp>(echoResp.data);
        check(static_cast<bool>(rsp) && rsp->d.text == "hello", "echo round-trip",
            rsp ? rsp->d.text : echoResp.msg);
    }
    else
    {
        check(false, "echo round-trip", echoResp.msg);
    }

    // 4. 中文往返：顺带验证消息编解码无编码假设
    Response utf8Resp = yomk::ext().echo({"你好，扩展"});
    if (utf8Resp.status == ResStatus::Succeeded)
    {
        auto rsp = yomk::msgs::unpack<yomk::msgs::ext::ExtEchoRsp>(utf8Resp.data);
        check(static_cast<bool>(rsp) && rsp->d.text == "你好，扩展", "echo utf-8 round-trip",
            rsp ? rsp->d.text : utf8Resp.msg);
    }
    else
    {
        check(false, "echo utf-8 round-trip", utf8Resp.msg);
    }

    // 5. 异步请求：async_cb(func).msg(msg).request()，回调内拿到应答
    std::atomic<bool> done{false};
    Response asyncResp;
    yomk::server()
        .url(yomk::url::ext::kEcho)
        .async_cb([&done, &asyncResp](Response r) { asyncResp = r; done = true; })
        .msg(yomk::msgs::ext::ExtEchoReq::shared(yomk::payload::ext::ExtEchoReq{"async"}))
        .request();
    for (int i = 0; !done && i < 100; ++i)
        std::this_thread::sleep_for(std::chrono::milliseconds(50));
    if (done && asyncResp.status == ResStatus::Succeeded)
    {
        auto rsp = yomk::msgs::unpack<yomk::msgs::ext::ExtEchoRsp>(asyncResp.data);
        check(static_cast<bool>(rsp) && rsp->d.text == "async", "echo async request",
            rsp ? rsp->d.text : asyncResp.msg);
    }
    else
    {
        check(false, "echo async request", done ? asyncResp.msg : "callback timeout");
    }

    // 6. 失败路径：对 /echo 发错型消息（String），期望 Failed 且 msg 携带 unpack 不符文案
    Response badResp = yomk::server()
                           .url(yomk::url::ext::kEcho)
                           .msg(yomk::msgs::String::shared("wrong type"))
                           .request();
    check(badResp.status == ResStatus::Failed && badResp.msg.find("msg is not") != std::string::npos,
        "echo wrong-type failure", badResp.msg);

    std::cout << "\n========== Test Summary ==========" << std::endl;
    std::cout << "PASS: " << g_pass << std::endl;
    std::cout << "FAIL: " << g_fail << std::endl;

    return g_fail > 0 ? 1 : 0;
}
```

### test/ConsoleUtf8.h
```cpp
// ConsoleUtf8.h：控制台 UTF-8 输出适配（示例与测试使用，库本体不触碰全局状态）
//
// 背景：日志与演示文案以 UTF-8 字节写入 stdout（与 Linux 端一致），Windows 默认控制台
// 码页为中国区 GBK(936)，直接运行程序时中文显示为乱码。此头在"stdout 直连控制台"
// 场景把控制台输出/输入码页切到 UTF-8（chcp 65001 等价），控制台按 UTF-8 解码即正确显示。
// 输出被重定向到文件/管道时（测试运行器、日志落盘）不做任何改动，落盘仍是 UTF-8 字节，
// 与 Linux 行为完全一致。
//
// 两种接入方式：
//   1. 显式调用：main() 首行 ConsoleUtf8::setup()（examples 采用，演示 API 形态）
//   2. 静态自安装：引入本头 + 定义 CONSOLE_UTF8_AUTO_SETUP（tests 采用，main 前自动生效，
//      无需逐个修改测试 main）
//
// 注意：SetConsoleOutputCP 影响当前控制台会话（程序退出后码页保持 65001），
// 对 UTF-8 源码工程与 Windows Terminal 是无感正向改动。
#pragma once

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <stdio.h>      // stdout:保持自包含,不依赖包含方的头顺序
#include <atomic>       // fileFlag/lineFlag/funcFlag
#include <string>       // appendTo 参数
#include <windows.h>
#include <io.h>
#include <fcntl.h>

namespace ConsoleUtf8
{
inline void setup()
{
    // 仅 stdout 直连控制台时切换码页；重定向（文件/管道）保持 UTF-8 字节原样输出
    if (_isatty(_fileno(stdout)))
    {
        SetConsoleOutputCP(CP_UTF8);
        SetConsoleCP(CP_UTF8);
    }
}
}  // namespace ConsoleUtf8

#ifdef CONSOLE_UTF8_AUTO_SETUP
// 静态自安装：静态初始化先于 main 执行,SetConsoleOutputCP 为无依赖系统调用,初始化顺序安全
namespace ConsoleUtf8
{
struct AutoSetup
{
    AutoSetup()
    {
        setup();
    }
};
inline const AutoSetup g_autoSetupInstance;
}  // namespace ConsoleUtf8
#endif
#else
namespace ConsoleUtf8
{
inline void setup() {}  // Linux/类 Unix 终端默认 UTF-8，无需处理
}  // namespace ConsoleUtf8
#endif
```

### cmake/ProjectConfig.cmake.in
```cmake
@PACKAGE_INIT@

# 立即固化安装路径：find_dependency() 递归加载的依赖包(如 YomkServer)会覆盖全局
# 变量 PACKAGE_PREFIX_DIR 及 set_and_check 宏，导致后续路径计算/检查出错。
set(_@PROJECT_NAME@_INCLUDE_DIR "@PACKAGE_INCLUDE_INSTALL_DIR@")
set(_@PROJECT_NAME@_LIB_DIR "@PACKAGE_LIB_INSTALL_DIR@")

include(CMakeFindDependencyMacro)
find_dependency(YomkServer)

include("${CMAKE_CURRENT_LIST_DIR}/@PROJECT_NAME@Targets.cmake")

set(@PROJECT_NAME@_INCLUDE_DIRS "${_@PROJECT_NAME@_INCLUDE_DIR}")
set(@PROJECT_NAME@_LIB_DIR "${_@PROJECT_NAME@_LIB_DIR}")

# 路径存在性检查：内联实现，不依赖可能被依赖包覆盖的 set_and_check 宏
foreach(_@PROJECT_NAME@_dir ${@PROJECT_NAME@_INCLUDE_DIRS} ${@PROJECT_NAME@_LIB_DIR})
    if(NOT EXISTS "${_@PROJECT_NAME@_dir}")
        message(FATAL_ERROR "File or directory ${_@PROJECT_NAME@_dir} does not exist !")
    endif()
endforeach()
unset(_@PROJECT_NAME@_dir)

set(@PROJECT_NAME@_LIBRARIES @PROJECT_NAME@::@PROJECT_NAME@)
set(@PROJECT_NAME@_VERSION "@PROJECT_VERSION@")
```

> **补充第三方依赖**：模板默认只有 YomkServer 一个依赖。扩展以 PUBLIC 链接的额外第三方库分两类——自带 CMake 包的：必须在 `find_dependency(YomkServer)` 之后（同样处于路径固化之后的区域）追加 `find_dependency(<第三方包>)`，使下游的裸库名解析为带全路径的导入 target，否则任何下游工程链接 `extension::extension`（导出 target 名 = 包名蛇形小写）都会因找不到库而失败；不带包、仅以裸库名 `-l` 链接的（如 fastddsgen 生成库，测试工程以裸名链接）：导出配置不记录它，由测试工程用 `link_directories(${extension_LIB_DIR})` 补库搜索路径。

### build_ubuntu.sh
```bash
#!/bin/bash
# 一键编译脚本（交互式）
# 用法: source build_ubuntu.sh（也兼容直接执行 ./build_ubuntu.sh，两种方式失败均正确退出）
# 依次交互询问 YomkServer 安装路径（前置路径）与扩展安装路径，默认均取环境变量 YOMK_PREFIX_PATH，可修改
# 扩展库与 YomkServer 安装到一起（头文件由 YomkServer::YomkServer 的 INTERFACE include 统一提供）
# 构建产物只落扩展根下一棵构建树 build/（测试程序在其内 build/test），test/ 下不生成 build 目录
# 安装后将扩展 lib 注册到系统动态库搜索路径（复用 yomk.conf）并刷新 ldconfig 缓存，新开任意终端即可找到扩展 so
# 构建统一使用 Ninja 生成器（对齐 build_windows.ps1）

# 兼容直接执行：脚本内部以 return 表达失败（source 语义），直接执行时 return 在顶层非法
# 且不会终止脚本（失败后继续打印成功横幅）——转交 source 方式运行并透传退出码
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    bash -c "source '${BASH_SOURCE[0]}'"
    exit $?
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_NAME="extension"
BUILD_DIR="${SCRIPT_DIR}/build"
TEST_DIR="${SCRIPT_DIR}/test"
# 测试程序复用扩展根下唯一的构建目录（build/test），test/ 下不再生成 build/
TEST_BUILD_DIR="${BUILD_DIR}/test"
_ORIG_DIR="$(pwd)"

# 路径规范化：展开 ~ 、相对路径补全
_normalize_path() {
    local p="$1"
    p="${p/#\~/$HOME}"
    if [[ -n "${p}" && "${p}" != /* ]]; then
        p="$(pwd)/${p}"
    fi
    echo "${p}"
}

# 生成器切换防护（非破坏式）：目标构建树缓存为其他生成器（如 Unix Makefiles）时，
# 提示手动删除后重跑，不自动清空（对齐 build_windows.ps1 同名防护）
_check_ninja_cache() {
    local dir="$1"
    [ -f "${dir}/CMakeCache.txt" ] || return 0
    local gen
    gen="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${dir}/CMakeCache.txt" | head -1)"
    if [ -n "${gen}" ] && [ "${gen}" != "Ninja" ]; then
        echo "错误: ${dir} 缓存的生成器（${gen}）与本轮所需（Ninja）不一致。"
        echo "请手动删除 ${dir} 目录后重新运行本脚本。"
        return 1
    fi
    return 0
}

if [ -z "${YOMK_PREFIX_PATH}" ]; then
    echo "警告: 未检测到环境变量 YOMK_PREFIX_PATH，可能未通过 build_ubuntu.sh 安装 YomkServer，请手动输入安装路径"
fi

# 交互询问 YomkServer 安装路径（前置路径），默认取环境变量 YOMK_PREFIX_PATH
read -r -p "请输入 YomkServer 安装路径 [默认: ${YOMK_PREFIX_PATH:-无}]: " _INPUT_PREFIX
YOMK_SERVER_PATH="$(_normalize_path "${_INPUT_PREFIX:-${YOMK_PREFIX_PATH}}")"
if [ -z "${YOMK_SERVER_PATH}" ]; then
    echo "错误: 未指定 YomkServer 安装路径"
    return 1
fi
echo "-- YomkServer 安装路径: ${YOMK_SERVER_PATH}"

# 交互询问扩展安装路径，默认装入 YomkServer 安装目录（与 YomkServer 安装到一起）
read -r -p "请输入扩展安装路径 [默认: ${YOMK_PREFIX_PATH:-无}]: " _INPUT_INSTALL
INSTALL_DIR="$(_normalize_path "${_INPUT_INSTALL:-${YOMK_PREFIX_PATH}}")"
unset _INPUT_PREFIX _INPUT_INSTALL
if [ -z "${INSTALL_DIR}" ]; then
    echo "错误: 未指定扩展安装路径"
    return 1
fi
echo "-- 扩展安装路径: ${INSTALL_DIR}"

# 安装目录不可写时（如 /opt/yomk）使用 sudo 执行安装
SUDO=""
if [ ! -w "${INSTALL_DIR}" ]; then
    SUDO="sudo"
fi

# 询问是否编译 test
read -p "编译测试程序? [Y/n]: " BUILD_TEST
BUILD_TEST=${BUILD_TEST:-y}
if [[ "${BUILD_TEST}" =~ ^[Yy]$ ]]; then
    BUILD_TEST="ON"
else
    BUILD_TEST="OFF"
fi

# 编译安装主库
_check_ninja_cache "${BUILD_DIR}"
if [ $? -ne 0 ]; then
    return 1
fi
mkdir -p "${BUILD_DIR}"
# 清除历史运行可能遗留的暂存安装目录（如 build/install/）——其中陈旧的包配置/头文件
# 会经 find_package 缓存（extension_DIR）或目录搜索遮蔽真实安装路径，导致用旧 API 编译
rm -rf "${BUILD_DIR}/install"
cd "${BUILD_DIR}" || return 1

cmake "${SCRIPT_DIR}" -G Ninja -DCMAKE_INSTALL_PREFIX="${INSTALL_DIR}" -DCMAKE_PREFIX_PATH="${YOMK_SERVER_PATH}"
if [ $? -ne 0 ]; then
    echo "cmake 配置失败"
    cd "${_ORIG_DIR}"
    return 1
fi

${SUDO} cmake --build . --config Release --target install
if [ $? -ne 0 ]; then
    echo "编译失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 注册扩展库路径到系统动态库搜索路径（扩展属于 yomk，复用 yomk.conf，幂等追加）
YOMK_LDCONF_FILE="/etc/ld.so.conf.d/yomk.conf"
if ! grep -qxF "${INSTALL_DIR}/lib" "${YOMK_LDCONF_FILE}" 2>/dev/null; then
    echo "-- 注册动态库搜索路径: ${YOMK_LDCONF_FILE}"
    if ! echo "${INSTALL_DIR}/lib" | sudo tee -a "${YOMK_LDCONF_FILE}" >/dev/null; then
        echo "错误: 动态库搜索路径注册失败"
        cd "${_ORIG_DIR}"
        return 1
    fi
fi
# 刷新动态库缓存：新增的 so 不会自动进入 ld.so.cache，必须重新执行 ldconfig
echo "-- 刷新动态库缓存 (ldconfig)..."
sudo ldconfig
if [ $? -ne 0 ]; then
    echo "ldconfig 执行失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 编译测试程序
if [ "${BUILD_TEST}" = "ON" ]; then
    # 测试构建树（build/test）同样统一 Ninja 生成器，切换防护与主库一致
    _check_ninja_cache "${TEST_BUILD_DIR}"
    if [ $? -ne 0 ]; then
        return 1
    fi
    mkdir -p "${TEST_BUILD_DIR}"
    cd "${TEST_BUILD_DIR}" || return 1

    # -U 清除上次运行缓存下来的包定位（extension_DIR/YomkServer_DIR），
    # 强制按本次 CMAKE_PREFIX_PATH 重新查找，避免 find_package 钉死在陈旧安装目录
    cmake "${TEST_DIR}" -G Ninja -DCMAKE_PREFIX_PATH="${INSTALL_DIR};${YOMK_SERVER_PATH}" \
        -Uextension_DIR -UYomkServer_DIR
    if [ $? -ne 0 ]; then
        echo "测试程序 cmake 配置失败"
        cd "${_ORIG_DIR}"
        return 1
    fi

    ${SUDO} cmake --build . --config Release
    if [ $? -ne 0 ]; then
        echo "测试程序编译失败"
        cd "${_ORIG_DIR}"
        return 1
    fi
fi

cd "${_ORIG_DIR}"
unset _ORIG_DIR

echo "编译完成，扩展库已注册到系统动态库缓存，新开任意终端即可使用"
ldconfig -p | grep -i "${PROJECT_NAME}" || true
if [ "${BUILD_TEST}" = "ON" ]; then
    echo "测试程序已编译到 ${TEST_BUILD_DIR}，运行以下命令验证："
    echo "    ${TEST_BUILD_DIR}/TestExtension"
fi
```

### build_windows.bat
```bat
@echo off
setlocal EnableExtensions
REM ExtensionTemplate Windows one-shot build & install entry (interactive). Logic lives in
REM build_windows.ps1 - this shim stays pure ASCII: cmd batch parsing is unreliable for
REM long GBK lines (read-offset drift), and the Bypass invocation makes the script work
REM on any machine regardless of PowerShell execution policy. Usage mirrors
REM build_ubuntu.sh (interactive prompts inside the engine). Args pass through:
REM   build_windows.bat --toolset <ver>  (MSVC toolset version, e.g. 14.16/14.29/14.44/14.51;
REM                                       isolated build dir build-msvc-<ver>; the toolchain
REM                                       must match the one YomkServer was installed with)
powershell -NoProfile -ExecutionPolicy Bypass -File "%~dp0build_windows.ps1" %*
exit /b %ERRORLEVEL%
```

### build_windows.ps1

> 磁盘保存须为 UTF-8 **with BOM**（Windows PowerShell 5.1 以 BOM 识别 UTF-8，无 BOM 时脚本内非 ASCII 中文按 ANSI/GBK 解码会乱码；下方代码块无法表达 BOM，逐文件生成时写入后需补 BOM，从模板复制则自动带出）。

```powershell
# ExtensionTemplate Windows one-shot build & install engine (Windows port of build_ubuntu.sh -
# one-to-one logic translation; save as UTF-8 with BOM for Windows PowerShell 5.1).
# Entry point is build_windows.bat (ASCII shim wrapping this script with
# -ExecutionPolicy Bypass, so it works on any machine regardless of execution policy;
# the shim also keeps the CLI habit aligned with build_ubuntu.sh).
# Usage: build_windows.bat [--toolset <ver>]   (interactive; prompts below)
#   --toolset <ver> 指定 MSVC 工具集版本（经 vcvarsall -vcvars_ver 导入，如 14.29/14.44/14.51）。
#                   指定后构建目录隔离为 build-msvc-<ver>，多版本产物互不覆盖；
#                   工具链需与 YomkServer 安装时一致（MSVC/MinGW 产物 ABI 不通用）
# Steps (mirroring build_ubuntu.sh):
#   1. Dependency check (cmake; ninja missing -> interactive winget auto-install),
#      toolchain detection (MSVC / MinGW g++ /
#      clang++), interactive selection when multiple; all toolchains build through the
#      Ninja generator (MSBuild / VS generator and MinGW Makefiles fully retired; MSVC
#      imports the compile environment via vcvarsall.bat first — Ninja does no VS
#      environment probing on its own)
#   2. Interactive YomkServer install path (default from env YOMK_PREFIX_PATH) and
#      extension install path (default = YomkServer prefix: the extension installs
#      together with the framework, mirroring the .sh script's two prompts)
#   3. cmake configure (CMAKE_PREFIX_PATH points at YomkServer) -> build --target install;
#      then registers the extension lib dir to the user PATH (Windows counterpart of the
#      .sh's ld.so.conf append + ldconfig refresh; the framework's bin dir is already
#      registered by its own install_env.ps1 when the extension shares the prefix)
#   4. Interactive test-program choice (default ON, mirroring the .sh's [Y/n]); the test
#      builds in a nested tree build\test (parity with the .sh's TEST_BUILD_DIR,
#      build-only, never installed)
# Notes:
#   - MSVC and MinGW/g++ products are ABI-incompatible; downstream must use the same
#     toolchain as the YomkServer install
#   - Windows has no ldconfig; runtime lookup of extension.dll depends on the user PATH
#     (registered in step 3), so downstream programs find it without manual setup
param([string]$toolset = "")
$ErrorActionPreference = "Stop"

$ScriptDir = Split-Path -Parent $MyInvocation.MyCommand.Path
$BuildDir = if ($toolset) { Join-Path $ScriptDir ("build-msvc-" + $toolset) } else { Join-Path $ScriptDir "build" }
# 测试程序复用扩展根下唯一的构建目录（build\test），test\ 下不再生成 build/
$TestBuildDir = Join-Path $BuildDir "test"

# Prompt helper: interactive console -> Read-Host (nicely echoed);
# redirected stdin (CI pipes) -> [Console]::ReadLine, EOF -> default.
# Mirrors the .sh runners' `read -p ... || true` EOF tolerance.
function Read-Prompt {
    param([string]$PromptText)
    if ([Console]::IsInputRedirected) {
        $v = [Console]::ReadLine()
        if ($null -eq $v) { return "" }
        return $v.TrimEnd()
    }
    return (Read-Host $PromptText)
}

# 路径规范化（镜像 .sh 的 _normalize_path）：展开 ~ 开头、相对路径补全为绝对路径
function Resolve-UserPath {
    param([string]$Path)
    if (-not $Path) { return "" }
    if ($Path.StartsWith("~")) { $Path = $HOME + $Path.Substring(1) }
    if (-not [IO.Path]::IsPathRooted($Path)) { $Path = Join-Path (Get-Location).Path $Path }
    return $Path.TrimEnd('\')
}

# ============ sl 1. dependency check ============
if (-not (Get-Command cmake -ErrorAction SilentlyContinue)) {
    Write-Output "错误: 未找到 cmake，请先安装: winget install Kitware.CMake 或 https://cmake.org/download/"
    exit 1
}
Write-Output "-- 依赖检查通过: cmake"

# ============ sl 1.1 ninja dependency check（缺失经用户同意 winget 独立安装） ============
# 全部工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles），
# ninja 是硬依赖；缺失时交互询问是否 winget 安装（Ninja-build.Ninja，用户级），同意则装完
# 刷新本会话 PATH 后继续，拒绝则给出手动安装提示退出
if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
    Write-Output "未找到 ninja（本机工程统一使用 Ninja 生成器，不再依赖 MSBuild）"
    $ans = Read-Prompt "是否自动安装 ninja？将执行 winget install Ninja-build.Ninja [y/N]"
    if ($ans -match '^[yY]') {
        # --source winget: 本机 msstore 源常不可达，固定走 winget 源避免搜索失败
        & winget install Ninja-build.Ninja --source winget --accept-source-agreements --accept-package-agreements
        if ($LASTEXITCODE -ne 0) {
            Write-Output "错误: winget 安装 ninja 失败，可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        # winget 用户级独立安装落 WinGet Links 别名目录或包目录（用户 PATH 仅新终端生效），
        # 本会话手动叠加使当前进程立即可见；Links 别名可能缺失，兜底直接扫包目录
        $wingetDirs = @((Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Links"))
        $wingetDirs += @(Get-ChildItem (Join-Path $env:LOCALAPPDATA "Microsoft\WinGet\Packages") -Directory -Filter "Ninja-build.Ninja_*" -ErrorAction SilentlyContinue |
                         ForEach-Object { $_.FullName })
        foreach ($p in $wingetDirs) {
            if ($p -and (Test-Path (Join-Path $p "ninja.exe")) -and ($env:PATH -notlike "*$p*")) {
                $env:PATH = "$p;$env:PATH"
            }
        }
        if (-not (Get-Command ninja -ErrorAction SilentlyContinue)) {
            Write-Output "错误: 安装完成但仍找不到 ninja.exe，请新开终端重试，或手动安装: https://github.com/ninja-build/ninja/releases"
            exit 1
        }
        Write-Output "-- ninja 安装完成: $((Get-Command ninja).Source)"
    } else {
        Write-Output "  可手动安装: winget install Ninja-build.Ninja 或 https://github.com/ninja-build/ninja/releases"
        exit 1
    }
}
Write-Output "-- 依赖检查通过: ninja"

# ============ sl 1.5 toolchain detection ============
# MSVC: native Windows toolchain. Priority: MSVC > MinGW g++ > clang++; interactive pick
# when several are present. Candidates are @{Key; Desc} records.
$Candidates = @()
$MsvcPath = ""
if (Get-Command cl -ErrorAction SilentlyContinue) {
    $MsvcPath = "(PATH 中的 cl.exe，开发者命令行环境)"
} else {
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $inst = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
        # validate via vcvarsall.bat presence (filters hint text when nothing matches)
        if ($inst -and (Test-Path (Join-Path $inst "VC\Auxiliary\Build\vcvarsall.bat"))) {
            $MsvcPath = $inst
        }
    }
}
if ($MsvcPath) {
    $Candidates += @{ Key = "MSVC"; Desc = "MSVC (Visual Studio: $MsvcPath)" }
}
if (Get-Command g++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "MinGW"; Desc = "MinGW-w64 g++ (" + (Get-Command g++).Source + ")" }
}
if (Get-Command clang++ -ErrorAction SilentlyContinue) {
    $Candidates += @{ Key = "Clang"; Desc = "clang++ (" + (Get-Command clang++).Source + ")" }
}
if ($Candidates.Count -eq 0) {
    Write-Output "错误: 未检测到任何 C++ 编译工具链，请安装其一:"
    Write-Output "   - Visual Studio 2022 (含 C++ 桌面开发工作负载): https://visualstudio.microsoft.com/"
    Write-Output "   - MinGW-w64: https://www.mingw-w64.org/ 或 MSYS2: https://www.msys2.org/"
    exit 1
}

# ============ sl 1.6 interactive toolchain selection ============
# invalid input (non-numeric / out of range) falls back to candidate 1
$Toolchain = $Candidates[0].Key
if ($Candidates.Count -gt 1) {
    Write-Output "-- 检测到多个编译工具链:"
    for ($i = 0; $i -lt $Candidates.Count; $i++) {
        Write-Output ("   {0}. {1}" -f ($i + 1), $Candidates[$i].Desc)
    }
    $idx = Read-Prompt "请选择工具链 [1-$($Candidates.Count)]，默认: 1"
    $n = 0
    if ([int]::TryParse($idx, [ref]$n) -and $n -ge 1 -and $n -le $Candidates.Count) {
        $Toolchain = $Candidates[$n - 1].Key
    }
    Write-Output "-- 已选择: $Toolchain"
} else {
    Write-Output "-- 使用工具链: $($Candidates[0].Desc)"
}
if ($Toolchain -ne "MSVC") {
    Write-Output "   - 注意: 非 MSVC 工具链产物与 MSVC 产物 ABI 不通用，须与 YomkServer 安装时使用的工具链一致"
}

# ============ sl 2. build environment detection ============
Write-Output "-- 检测编译环境..."
Write-Output "   - 系统:     Windows $env:PROCESSOR_ARCHITECTURE"
if ($Toolchain -eq "MSVC") {
    Write-Output "   - 编译器:   MSVC (cl.exe)，经 vcvarsall 导入环境后由 CMake Ninja 生成器构建"
} elseif ($Toolchain -eq "MinGW") {
    Write-Output "   - 编译器:   g++ (MinGW-w64)"
} else {
    Write-Output "   - 编译器:   clang++"
}
Write-Output ("   - " + (& cmake --version | Select-Object -First 1))

# ============ sl 2.5 interactive YomkServer install path ============
if (-not $env:YOMK_PREFIX_PATH) {
    Write-Output "警告: 未检测到环境变量 YOMK_PREFIX_PATH，可能未通过 build_windows.bat 安装 YomkServer，请手动输入安装路径"
}
$YomkServerPath = Read-Prompt "请输入 YomkServer 安装路径 [默认: ${env:YOMK_PREFIX_PATH}; 未配置则无默认]"
if (-not $YomkServerPath) { $YomkServerPath = $env:YOMK_PREFIX_PATH }
$YomkServerPath = Resolve-UserPath $YomkServerPath
if (-not $YomkServerPath) {
    Write-Output "错误: 未指定 YomkServer 安装路径"
    exit 1
}
Write-Output "-- YomkServer 安装路径: $YomkServerPath"

# ============ sl 2.7 interactive extension install path ============
# 扩展库与 YomkServer 安装到一起（镜像 .sh 的第二个询问，默认同取 YOMK_PREFIX_PATH）
$InstallDir = Read-Prompt "请输入扩展安装路径 [默认: ${env:YOMK_PREFIX_PATH}; 未配置则无默认]"
if (-not $InstallDir) { $InstallDir = $env:YOMK_PREFIX_PATH }
$InstallDir = Resolve-UserPath $InstallDir
if (-not $InstallDir) {
    Write-Output "错误: 未指定扩展安装路径"
    exit 1
}
Write-Output "-- 扩展安装路径: $InstallDir"

# ============ sl 2.9 interactive test-program choice ============
# 默认编译（镜像 .sh 的 BUILD_TEST=${BUILD_TEST:-y}）；non-interactive (EOF) 答案 "" 亦落 ON
$answer = Read-Prompt "是否编译测试程序？直接回车默认编译，输入 n 跳过 [Y/n]"
$BuildTests = if ($answer -match '^[nN]') { "OFF" } else { "ON" }
Write-Output "-- 编译测试程序: $BuildTests"

# ============ sl 3. configure, build, install ============
# 清除历史运行可能遗留的暂存安装目录（镜像 .sh 的 rm -rf build/install）——其中陈旧的
# 包配置/头文件会经 find_package 缓存（extension_DIR）或目录搜索遮蔽真实安装路径
$StagedInstall = Join-Path $BuildDir "install"
if (Test-Path $StagedInstall) { Remove-Item $StagedInstall -Recurse -Force }

Write-Output "-- 开始配置..."
# 生成器切换防护（非破坏式）: 旧 build\ 缓存为其他生成器时，提示手动删除后重跑，
# 不自动清空——build\ 内可能有用户自留的产物
$cacheGenPath = Join-Path $BuildDir "CMakeCache.txt"
if (Test-Path $cacheGenPath) {
    $genLine = (Select-String -LiteralPath $cacheGenPath -Pattern "CMAKE_GENERATOR:INTERNAL=(.+)" | Select-Object -First 1).Matches[0].Groups[1].Value
    # 三种工具链统一走 Ninja 生成器（彻底弃用 MSBuild/VS 生成器与 MinGW Makefiles）
    if ($genLine -ne "Ninja") {
        Write-Output "错误: $BuildDir 缓存的生成器（$genLine）与本轮所需（Ninja）不一致。"
        Write-Output "请手动删除 $BuildDir 目录后重新运行本脚本。"
        exit 1
    }
}
# MSVC: 经 vcvarsall 导入完整编译环境（cl.exe / INCLUDE / LIB / PATH）——Ninja 生成器
# 不做 VS 环境自动探测，须先行导入；指定工具集时以 -vcvars_ver 选中对应 MSVC 版本。
# MinGW / clang++: 显式指定编译器路径，避免多编译器共存时的选择歧义
$ConfigureArgs = @("-S", $ScriptDir, "-B", $BuildDir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                   "-DCMAKE_INSTALL_PREFIX=$InstallDir", "-DCMAKE_PREFIX_PATH=$YomkServerPath")
if ($Toolchain -eq "MSVC") {
    $vsRoot = ""
    $vswhere = Join-Path ${env:ProgramFiles(x86)} "Microsoft Visual Studio\Installer\vswhere.exe"
    if (Test-Path $vswhere) {
        $vsRoot = & $vswhere -latest -products * -requires Microsoft.VisualStudio.Component.VC.Tools.x86.x64 -property installationPath 2>$null | Select-Object -First 1
    }
    if (-not $vsRoot -or -not (Test-Path (Join-Path $vsRoot "VC\Auxiliary\Build\vcvarsall.bat"))) {
        Write-Output "错误: 未找到 Visual Studio（含 C++ 工具链），无法配置构建"
        exit 1
    }
    # 指定工具集版本时先校验已安装（VC/Tools/MSVC/<版本前缀>），给出友好错误
    if ($toolset) {
        $installed = @(Get-ChildItem (Join-Path $vsRoot "VC\Tools\MSVC") -Directory -ErrorAction SilentlyContinue |
                       Where-Object { $_.Name -like ($toolset + "*") })
        if ($installed.Count -eq 0) {
            Write-Output "错误: 未安装 MSVC 工具集 $toolset（已安装: $((Get-ChildItem (Join-Path $vsRoot 'VC\Tools\MSVC') -Directory | ForEach-Object Name) -join ', ')）"
            Write-Output "  请经 VS 安装器『单个组件』补装对应 MSVC v141/v142/v143 生成工具后重试"
            exit 1
        }
    }
    $vcvarsVer = if ($toolset) { " -vcvars_ver=$toolset" } else { "" }
    & cmd /c "call `"$vsRoot\VC\Auxiliary\Build\vcvarsall.bat`" x64$vcvarsVer >nul 2>&1 && set" | ForEach-Object {
        # 把 vcvars 环境导入当前 PS 进程:configure/build/install 是独立进程,
        # Ninja 构建期 cl.exe 需要完整 INCLUDE/LIB/PATH 环境
        $eq = $_.IndexOf("=")
        if ($eq -gt 0 -and -not $_.StartsWith("_")) {
            $k = $_.Substring(0, $eq)
            if ($k -ne "PROMPT") { Set-Item -Path ("env:" + $k) -Value $_.Substring($eq + 1) }
        }
    }
} else {
    $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
    if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
    $ConfigureArgs += "-DCMAKE_CXX_COMPILER=$($cxx.Source)"
}
# 控制台输出码页固定为 UTF-8:cl.exe 子进程的 showIncludes/诊断输出编码随控制台 CP 走，
# conpty 终端 CP936 时中文环境会令 cmake 内部按 UTF-8 解码出不一致字节流（2026-12-15
# rules.ninja 失踪案定位，见会话级 GBK/UTF-8 差异）。幂等无害，UTF-8 终端不受影响
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8
# 配置失败自动重试一次: 覆盖 Windows 下瞬时文件系统抢占类故障（历史症状为 ninja 报
# CMakeFiles\rules.ninja 找不到，与重试双兜底）；仍失败则为真实配置错误。
# 环境变量 YOMK_DEBUG_TRYCOMPILE=1 时追加 --debug-trycompile，保留 try_compile 暂存目录
# 供诊断（正常使用不受影响）
$DebugTryCompileArgs = if ($env:YOMK_DEBUG_TRYCOMPILE -eq "1") { @("--debug-trycompile") } else { @() }
$ConfigureOk = $false
for ($attempt = 1; $attempt -le 2 -and -not $ConfigureOk; $attempt++) {
    if ($attempt -gt 1) {
        Write-Output "-- 配置失败，疑似杀软/文件系统瞬时抢占（若见 ninja 报 CMakeFiles\\rules.ninja 找不到即此症），重试一次..."
    }
    # 合并成单数组再调用（PS 5.1 对原生命令双数组 splat 会碎参）
    & cmake @($ConfigureArgs + $DebugTryCompileArgs)
    $ConfigureOk = ($LASTEXITCODE -eq 0)
}
if (-not $ConfigureOk) {
    Write-Output "错误: cmake 配置失败"
    exit 1
}

Write-Output "-- 开始编译安装..."
& cmake --build $BuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS --target install
if ($LASTEXITCODE -ne 0) {
    Write-Output "错误: 编译失败"
    exit 1
}

# ============ sl 3.5 register extension DLL dir to user PATH ============
# Windows 无 ldconfig 机制（对应 .sh 的 /etc/ld.so.conf.d/yomk.conf 追加 + ldconfig 刷新）:
# 扩展 DLL 的运行时查找依赖用户 PATH。扩展 DLL 随框架布局落 bin\（框架安装时该目录已由
# 其 install_env.ps1 注册）；lib\ 仅含导入库与 CMake 包配置，无需注册
$BinDir = Join-Path $InstallDir "bin"
if (Test-Path (Join-Path $BinDir "extension.dll")) {
    $userPath = [Environment]::GetEnvironmentVariable("PATH", "User")
    if ($userPath -notlike "*$BinDir*") {
        [Environment]::SetEnvironmentVariable("PATH", "$BinDir;$userPath", "User")
        Write-Output "-- 扩展 DLL 目录已写入用户 PATH（新终端生效）: $BinDir"
    } else {
        Write-Output "-- 用户 PATH 已包含扩展 DLL 目录，跳过: $BinDir"
    }
    # setx/PATH 写入不回传本会话，手动叠加使当前进程立即可用
    if ($env:PATH -notlike "*$BinDir*") { $env:PATH = "$BinDir;$env:PATH" }
} else {
    Write-Output "警告: 未找到 $BinDir\extension.dll，跳过 PATH 注册（安装布局可能变化，请检查）"
}

# ============ sl 4. optional test-program build (build\test) ============
if ($BuildTests -eq "ON") {
    Write-Output "-- 编译测试程序..."
    # -U 清除上次运行缓存下来的包定位（extension_DIR/YomkServer_DIR），强制按本次
    # CMAKE_PREFIX_PATH 重新查找，避免 find_package 钉死在陈旧安装目录（镜像 .sh）
    $TestArgs = @("-S", (Join-Path $ScriptDir "test"), "-B", $TestBuildDir, "-G", "Ninja", "-DCMAKE_BUILD_TYPE=Release",
                  "-DCMAKE_PREFIX_PATH=$InstallDir;$YomkServerPath", "-Uextension_DIR", "-UYomkServer_DIR")
    if ($Toolchain -ne "MSVC") {
        # 非 MSVC 工具链同样显式指定编译器（MSVC 沿用 vcvars 导入的 cl.exe 环境）
        $cxx = (Get-Command g++ -ErrorAction SilentlyContinue)
        if ($Toolchain -eq "Clang") { $cxx = (Get-Command clang++ -ErrorAction SilentlyContinue) }
        $TestArgs += "-DCMAKE_CXX_COMPILER=$($cxx.Source)"
    }
    & cmake @TestArgs
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 测试程序 cmake 配置失败"
        exit 1
    }
    & cmake --build $TestBuildDir --config Release --parallel $env:NUMBER_OF_PROCESSORS
    if ($LASTEXITCODE -ne 0) {
        Write-Output "错误: 测试程序编译失败"
        exit 1
    }
}

# ============ sl 5. success banner ============
Write-Output ""
Write-Output "==========================================="
Write-Output " extension 编译安装成功!"
Write-Output "-------------------------------------------"
Write-Output " 安装路径:           $InstallDir"
Write-Output " YomkServer 前置路径: $YomkServerPath"
Write-Output " 工具链:             $Toolchain (须与 YomkServer 安装时一致，MSVC/MinGW 产物 ABI 不通用)"
Write-Output " 产物:               $InstallDir\lib\extension.dll"
Write-Output "==========================================="
Write-Output ""
if ($BuildTests -eq "ON") {
    Write-Output "运行测试程序验证（新终端 PATH 已注册扩展 DLL 与框架 bin；当前终端可手动叠加后直接运行）:"
    Write-Output "    cmd:        set PATH=$BinDir;%PATH%"
    Write-Output "                $TestBuildDir\TestExtension.exe"
    Write-Output "    PowerShell: `$env:PATH = `"$BinDir;`$env:PATH`""
    Write-Output "                $TestBuildDir\TestExtension.exe"
}
Write-Output "说明:"
Write-Output "  - 下游工程 CMake 引用: find_package(extension REQUIRED) 后链接 extension::extension，"
Write-Output "    需设置 CMAKE_PREFIX_PATH=$InstallDir（扩展头文件与 YomkServer 共用 include 根 <prefix>/include）"
Write-Output "  - Windows 无 ldconfig，extension.dll 的运行时查找依赖用户 PATH（本脚本已注册 lib 目录，"
Write-Output "    新开终端生效）"
exit 0
```

### CMakeLists.txt
```cmake
cmake_minimum_required(VERSION 3.14)
project(extension VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
# （对齐框架根目录 cmake/Cpp.cmake 与工程模板；该文件不随 YomkServer 安装分发，须自行加入）
if(MSVC)
    add_compile_options(/utf-8)
endif()

find_package(YomkServer REQUIRED)

include_directories(${CMAKE_CURRENT_SOURCE_DIR}/include)

# 编译为动态库
add_library(${PROJECT_NAME} SHARED
    src/ExtensionService.cpp
)
target_link_libraries(${PROJECT_NAME} PRIVATE YomkServer::YomkServer)
target_compile_definitions(${PROJECT_NAME} PRIVATE EXTENSION_VERSION="${PROJECT_VERSION}")

if(WIN32)
    # 对齐 Linux/GCC 的默认全符号可见行为：MSVC 默认不导出未标注 dllexport 的符号，
    # 下游程序（含 test/ 测试程序，直接链接 ExtensionService 类符号）在 Windows 下无法
    # 链接；WINDOWS_EXPORT_ALL_SYMBOLS 让 MSVC 经自动生成的 .def 导出全部符号
    # （对齐框架根 CMakeLists 对 YomkServer 的处理）
    set_target_properties(${PROJECT_NAME} PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
endif()

# 安装规则
# INCLUDE_INSTALL_DIR 是导出 target 的 INTERFACE include 根（<prefix>/include），与 YomkServer::YomkServer 同根，
# 对外引用统一 <yomk/<扩展名小写>/...>；头文件物理安装位置由下方 install(DIRECTORY) 单独定为 include/yomk/<扩展名小写>/
set(INCLUDE_INSTALL_DIR "include")
set(LIB_INSTALL_DIR "lib")

install(TARGETS ${PROJECT_NAME}
    EXPORT ${PROJECT_NAME}Targets
    LIBRARY DESTINATION ${LIB_INSTALL_DIR}
    INCLUDES DESTINATION ${INCLUDE_INSTALL_DIR}
)
install(DIRECTORY include/ DESTINATION include/yomk)

# CMake export 导出配置
include(CMakePackageConfigHelpers)

install(EXPORT ${PROJECT_NAME}Targets
    FILE ${PROJECT_NAME}Targets.cmake
    NAMESPACE ${PROJECT_NAME}::
    DESTINATION lib/cmake/${PROJECT_NAME}
)

configure_package_config_file(
    "${CMAKE_CURRENT_SOURCE_DIR}/cmake/ProjectConfig.cmake.in"
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}Config.cmake"
    INSTALL_DESTINATION lib/cmake/${PROJECT_NAME}
    PATH_VARS INCLUDE_INSTALL_DIR LIB_INSTALL_DIR
)

write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}ConfigVersion.cmake"
    VERSION ${PROJECT_VERSION}
    COMPATIBILITY SameMajorVersion
)

install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}Config.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}ConfigVersion.cmake"
    DESTINATION lib/cmake/${PROJECT_NAME}
)
```

### README.md
````markdown
# ExtensionName 扩展

基于 [YomkServer](https://github.com/Solitude-5309/YomkServer) 框架的扩展服务。

## 功能

| URL | 功能 | 说明 |
|-----|------|------|
| `/ExtensionService/version` | 版本查询 | 返回扩展版本信息（无请求包） |
| `/ExtensionService/echo` | 回显 | 原样回显请求文本（带包请求，错型回 Failed） |

## 前置条件

- C++17 编译器
- CMake >= 3.14
- YomkServer 已安装（通过 `build_ubuntu.sh` 安装后会自动配置环境变量 `YOMK_PREFIX_PATH` 指向安装路径）

## 编译

```bash
source build_ubuntu.sh
```

> 交互式编译：依次询问 YomkServer 安装路径（前置路径）与扩展安装路径，默认均取 `$YOMK_PREFIX_PATH`，可修改。扩展库与 YomkServer 安装到一起（头文件由 `YomkServer::YomkServer` 的 INTERFACE include 统一提供）。构建产物只落扩展根下一棵构建树 `build/`，测试程序编译到其中 `build/test/` 供验证，不随扩展安装。

## 工程结构

```
ExtensionName/
├── include/
│   └── extension/           # 小写扩展名目录（安装后对外引用统一 <yomk/<扩展名小写>/...>）
│       ├── ExtensionService.h  # 对外接口头文件（服务类声明，落 yomk::service::ext；内部头文件放 src/）
│       ├── ExtensionApi.h      # 模块 API：链式域入口 yomk::ext()（四件套，参考 include/yomk 各域设计）
│       ├── ExtensionMsg.h      # 模块消息包目录（YOMK_DEFINE_MSG_NS，消息落 yomk::msgs::ext）
│       ├── ExtensionPayload.h  # 模块专属载荷目录（namespace yomk::payload::ext）
│       └── ExtensionUrl.h      # 模块 URL 常量与语义描述常量（namespace yomk::url::ext，URL 集中在前、描述集中在后按序一一对应）
├── src/
│   └── ExtensionService.cpp
├── test/
│   ├── CMakeLists.txt      # 测试程序构建
│   └── TestExtension.cpp
├── cmake/
│   └── ProjectConfig.cmake.in
├── CMakeLists.txt
├── build_ubuntu.sh         # 一键编译脚本（交互式）
└── README.md
```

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
````

**运行输出**（实测：扩展主库与测试程序构建后运行 `TestExtension`，YomkServer 3.9.1；测试程序只编译不安装，运行验证见上方 build_ubuntu.sh 结尾提示）：

```text
[2026-12-02 15:34:33.793] [INFO ] [ExtensionService::init] [18] install func [ /version /echo ] to /ExtensionService
[PASS] version request: extension v0.0.1
[PASS] ext().version(): succeeded
[PASS] echo round-trip: hello
[PASS] echo utf-8 round-trip: 你好，扩展
[PASS] echo async request: async
[PASS] echo wrong-type failure: msg is not yomk::msgs::ext::ExtEchoReq, got 'yomk::msgs::String'

========== Test Summary ==========
PASS: 6
FAIL: 0
```
