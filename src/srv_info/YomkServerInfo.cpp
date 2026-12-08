#include "YomkServerInfo.h"
#include "yomk/srv_info/YomkServerInfoUrl.h"
#include "yomk/YomkDiag.h"
#include "yomk/srv_info/YomkServerInfoMsg.h"

YomkServerInfo::YomkServerInfo(YomkServer* server) : YomkService(server)
{
    name("/YomkServerInfo");
    if (server)
    {
        m_weakServer = server->weak_from_this();
    }
}

int YomkServerInfo::init()
{
    installFunc("/services", &YomkServerInfo::listServices, "", yomk::url::kSrvServicesDesc);
    installFunc("/functions", &YomkServerInfo::listFunctions, yomk::msgs::String::kTypeName, yomk::url::kSrvFunctionsDesc);
    installFunc("/entry_info", &YomkServerInfo::entryInfo, yomk::msgs::String::kTypeName, yomk::url::kSrvEntryInfoDesc);
    installFunc("/all", &YomkServerInfo::listAll, "", yomk::url::kSrvAllDesc);
    return 0;
}

yomk::payload::Response YomkServerInfo::listServices(YomkConstMsgPtr msg)
{
    auto server = m_weakServer.lock();
    if (!server)
    {
        YOMK_DIAG_ERROR("server has been destroyed, list services ignored");
        return {yomk::payload::ResStatus::Failed, "server has been destroyed"};
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::StringArray::shared(server->serviceNames())};
}

yomk::payload::Response YomkServerInfo::listFunctions(YomkConstMsgPtr msg)
{
    auto ySrvName = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!ySrvName)
    {
        return {yomk::payload::ResStatus::Failed, ySrvName.error()};
    }
    if (ySrvName->d.empty())
    {
        YOMK_DIAG_WARN("srvName is empty, please check String.d");
        return {yomk::payload::ResStatus::Invalid, "srvName is empty"};
    }

    auto server = m_weakServer.lock();
    if (!server)
    {
        YOMK_DIAG_ERROR("server has been destroyed, list functions ignored");
        return {yomk::payload::ResStatus::Failed, "server has been destroyed"};
    }

    // 结构化清单:FunctionEntryInfo 三字段与 /entry_info 单查,/all 聚合同族(funcName 带 / 前缀 url 段)
    std::vector<yomk::payload::FunctionEntryInfo> funcs;
    for (const auto& iter : server->serviceFuncInfos(ySrvName->d))
    {
        funcs.push_back(iter.second);
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::FunctionEntryInfoList::shared(std::move(funcs))};
}

yomk::payload::Response YomkServerInfo::entryInfo(YomkConstMsgPtr msg)
{
    auto yUrl = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!yUrl)
    {
        return {yomk::payload::ResStatus::Failed, yUrl.error()};
    }
    const std::string& url = yUrl->d;
    if (url.empty() || url[0] != '/')
    {
        YOMK_DIAG_WARN("url parse error: " + url + ", please start with /");
        return {yomk::payload::ResStatus::Failed, "url parse error: " + url + ", please start with /"};
    }

    size_t posEnd = url.find('/', 1);
    if (posEnd == std::string::npos)
    {
        YOMK_DIAG_WARN("url parse error: " + url + ", no function name");
        return {yomk::payload::ResStatus::Failed, "url parse error: " + url + ", no function name"};
    }

    std::string srvName = url.substr(0, posEnd);
    std::string funcName = url.substr(posEnd);

    auto server = m_weakServer.lock();
    if (!server)
    {
        YOMK_DIAG_ERROR("server has been destroyed, function info ignored");
        return {yomk::payload::ResStatus::Failed, "server has been destroyed"};
    }

    for (const auto& name : server->serviceNames())
    {
        if (name == srvName)
        {
            auto infos = server->serviceFuncInfos(srvName);
            auto iter = infos.find(funcName);
            if (iter == infos.end())
            {
                return {yomk::payload::ResStatus::Failed, "function not found: " + url};
            }
            // 命中:复用 yomk::payload::FunctionEntryInfo 与 FunctionPool /entry_info 单查端点同族
            yomk::payload::FunctionEntryInfo info;
            info.funcName = funcName;
            info.msgName = iter->second.msgName;
            info.description = iter->second.description;
            return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::FunctionEntryInfo::shared(info)};
        }
    }

    YOMK_DIAG_WARN("service not found: " + srvName);
    return {yomk::payload::ResStatus::Failed, "service not found: " + srvName};
}

yomk::payload::Response YomkServerInfo::listAll(YomkConstMsgPtr msg)
{
    (void)msg;
    auto server = m_weakServer.lock();
    if (!server)
    {
        YOMK_DIAG_ERROR("server has been destroyed, list all ignored");
        return {yomk::payload::ResStatus::Failed, "server has been destroyed"};
    }

    // 取数锁序:serviceNames() 一次,再逐服务 serviceFuncInfos();
    // FunctionEntryInfo 三字段与 /entry_info 单查同族整体拷贝(funcName 为带 / 前缀 url 段)
    std::vector<yomk::payload::ServiceInfo> infos;
    for (auto& srvName : server->serviceNames())
    {
        yomk::payload::ServiceInfo srv;
        srv.serviceName = srvName;
        auto funcInfos = server->serviceFuncInfos(srvName);
        srv.funcs.reserve(funcInfos.size());
        for (const auto& iter : funcInfos)
        {
            srv.funcs.push_back(iter.second);
        }
        infos.push_back(std::move(srv));
    }
    // 结构化层级包:服务 → 函数元信息
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::ServiceInfoList::shared(std::move(infos))};
}
