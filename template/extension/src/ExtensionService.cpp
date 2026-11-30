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
