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
