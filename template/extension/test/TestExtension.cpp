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
