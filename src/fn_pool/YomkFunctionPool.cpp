#include "YomkFunctionPool.h"
#include "yomk/fn_pool/YomkFunctionPoolUrl.h"

#include <iostream>
#include <vector>
#include "yomk/YomkDiag.h"
#include "yomk/fn_pool/YomkFunctionPoolMsg.h"
#include "yomk/srv_info/YomkServerInfoMsg.h"

YomkFunctionPool::YomkFunctionPool(YomkServer* server) : YomkService(server)
{
    name("/YomkFunctionPool");
}

int YomkFunctionPool::init()
{
    installFunc("/install", &YomkFunctionPool::installFunction, yomk::msgs::FunctionOpts::kTypeName, yomk::url::kFpInstallDesc);
    installFunc("/uninstall", &YomkFunctionPool::uninstallFunction, yomk::msgs::String::kTypeName, yomk::url::kFpUninstallDesc);
    installFunc("/call", &YomkFunctionPool::callFunction, yomk::msgs::FunctionCaller::kTypeName, yomk::url::kFpCallDesc);
    // 调试内省接口,端点挂在本服务 funcMap
    installFunc("/names", &YomkFunctionPool::funcNames, "", yomk::url::kFpNamesDesc);
    installFunc("/entry_info", &YomkFunctionPool::entryInfo, yomk::msgs::String::kTypeName, yomk::url::kFpEntryInfoDesc);
    installFunc("/all", &YomkFunctionPool::listAll, "", yomk::url::kFpAllDesc);
    return 0;
}

yomk::payload::Response YomkFunctionPool::installFunction(YomkConstMsgPtr msg)
{
    auto yFunc = yomk::msgs::unpack<yomk::msgs::FunctionOpts>(msg);
    if (!yFunc)
    {
        return {yomk::payload::ResStatus::Failed, yFunc.error()};
    }
    if (yFunc->d.funcName.empty() || yFunc->d.func == nullptr)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "funcName or func is empty");
    }

    std::unique_lock<std::shared_mutex> lock(m_functionsMutex);

    auto itFunc = m_functions.find(yFunc->d.funcName);
    if (itFunc != m_functions.end())
    {
        itFunc->second.m_func = yFunc->d.func;
        itFunc->second.m_msgName = yFunc->d.msgName;
        itFunc->second.m_description = yFunc->d.description;
        // C-5 已采纳:热替换即覆盖既有注册,级别 WARN(默认最小级别下 INFO 会被抑制,热替换将无感知);
        // 下一行 return 的 Response.msg 携带同串,通道不动
        YOMK_DIAG_WARN("function '" + yFunc->d.funcName + "' already exists, hot-swap to current function");
        return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "function '" + yFunc->d.funcName + "' already exists, hot-swap to current function");
    }
    m_functions.emplace(yFunc->d.funcName, PoolFuncInfo{yFunc->d.func, yFunc->d.msgName, yFunc->d.description});
    return {yomk::payload::ResStatus::Succeeded, "install function success"};
}

yomk::payload::Response YomkFunctionPool::uninstallFunction(YomkConstMsgPtr msg)
{
    auto yFuncName = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!yFuncName)
    {
        return {yomk::payload::ResStatus::Failed, yFuncName.error()};
    }
    if (yFuncName->d.empty())
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "funcName is empty");
    }

    std::unique_lock<std::shared_mutex> lock(m_functionsMutex);
    auto itFunc = m_functions.find(yFuncName->d);
    if (itFunc == m_functions.end())
    {
        // 名字有效但未注册:ResStatus::Failed(与 entryInfo/ContextLocator/EventLoopLocator 的 not-found 惯例一致;ResStatus::Invalid 仅用于参数无效)
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "function '" + yFuncName->d + "' is not registered");
    }
    m_functions.erase(itFunc);
    return {yomk::payload::ResStatus::Succeeded, "uninstall function success"};
}

yomk::payload::Response YomkFunctionPool::callFunction(YomkConstMsgPtr msg)
{
    auto yCallFunc = yomk::msgs::unpack<yomk::msgs::FunctionCaller>(msg);
    if (!yCallFunc)
    {
        return {yomk::payload::ResStatus::Failed, yCallFunc.error()};
    }
    if (yCallFunc->d.funcName.empty())
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "funcName is empty");
    }

    YomkServiceFunc copyFunc;
    {
        std::shared_lock<std::shared_mutex> lock(m_functionsMutex);
        auto itFunc = m_functions.find(yCallFunc->d.funcName);
        if (itFunc == m_functions.end())
        {
            // 未注册同 uninstall:ResStatus::Failed(not-found 框架惯例;Invalid 仅用于参数无效)
            return yomk::payload::Response(yomk::payload::ResStatus::Failed, "function '" + yCallFunc->d.funcName + "' is not registered");
        }
        copyFunc = itFunc->second.m_func;
    }

    return copyFunc(yCallFunc->d.msg);
}

// 内省:列出全部注册函数名
yomk::payload::Response YomkFunctionPool::funcNames(YomkConstMsgPtr msg)
{
    std::vector<std::string> funcNames;
    {
        std::shared_lock<std::shared_mutex> lock(m_functionsMutex);
        for (const auto& iter : m_functions)
        {
            funcNames.push_back(iter.first);
        }
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::StringArray::shared(funcNames)};
}

// 内省:单个函数元信息查询,命中返回结构化 FunctionEntryInfo 包
yomk::payload::Response YomkFunctionPool::entryInfo(YomkConstMsgPtr msg)
{
    auto yFuncName = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!yFuncName)
    {
        return {yomk::payload::ResStatus::Failed, yFuncName.error()};
    }
    if (yFuncName->d.empty())
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "funcName is empty");
    }

    std::shared_lock<std::shared_mutex> lock(m_functionsMutex);
    auto itFunc = m_functions.find(yFuncName->d);
    if (itFunc == m_functions.end())
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "function '" + yFuncName->d + "' is not registered");
    }
    // 命中:结构化包恒挂
    yomk::payload::FunctionEntryInfo info;
    info.funcName = yFuncName->d;
    info.msgName = itFunc->second.m_msgName;
    info.description = itFunc->second.m_description;
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::FunctionEntryInfo::shared(info)};
}

// 内省:全量函数元信息,锁内构造结构化快照(总数由 d.size() 承载)
yomk::payload::Response YomkFunctionPool::listAll(YomkConstMsgPtr msg)
{
    std::vector<yomk::payload::FunctionEntryInfo> infos;
    {
        std::shared_lock<std::shared_mutex> lock(m_functionsMutex);
        infos.reserve(m_functions.size());
        for (const auto& iter : m_functions)
        {
            yomk::payload::FunctionEntryInfo info;
            info.funcName = iter.first;
            info.msgName = iter.second.m_msgName;
            info.description = iter.second.m_description;
            infos.push_back(std::move(info));
        }
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::FunctionEntryInfoList::shared(infos)};
}
