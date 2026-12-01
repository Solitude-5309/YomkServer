#include "YomkEventLoop.h"
#include "yomk/event_loop/YomkEventLoopUrl.h"

#include <iostream>
#include <stdexcept>
#include <vector>
#include "yomk/YomkDiag.h"
#include "yomk/event_loop/YomkEventLoopMsg.h"

YomkEventLoop::YomkEventLoop(YomkServer* server) : YomkService(server)
{
    name("/YomkEventLoop");
}

int YomkEventLoop::init()
{
    installFunc("/start", &YomkEventLoop::start, yomk::msgs::EventLoopOpts::kTypeName, yomk::url::kLoopStartDesc);
    installFunc("/stop", &YomkEventLoop::stop, yomk::msgs::String::kTypeName, yomk::url::kLoopStopDesc);
    installFunc("/post", &YomkEventLoop::post, yomk::msgs::EventOpts::kTypeName, yomk::url::kLoopPostDesc);
    installFunc("/post_wait", &YomkEventLoop::postWait, yomk::msgs::EventOpts::kTypeName, yomk::url::kLoopPostWaitDesc);
    installFunc("/destroy", &YomkEventLoop::destroy, yomk::msgs::String::kTypeName, yomk::url::kLoopDestroyDesc);
    // 调试内省接口,端点挂在本服务 funcMap
    installFunc("/loops", &YomkEventLoop::loops, "", yomk::url::kLoopLoopsDesc);
    installFunc("/entry_info", &YomkEventLoop::entryInfo, yomk::msgs::EventLoopLocator::kTypeName, yomk::url::kLoopEntryInfoDesc);
    installFunc("/all", &YomkEventLoop::listAll, "", yomk::url::kLoopAllDesc);
    return 0;
}

yomk::payload::Response YomkEventLoop::start(YomkConstMsgPtr msg)
{
    auto eventloop = yomk::msgs::unpack<yomk::msgs::EventLoopOpts>(msg);
    if (!eventloop)
    {
        return {yomk::payload::ResStatus::Failed, eventloop.error()};
    }
    std::unique_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
    auto itEventLoop = m_eventLoop.find(eventloop->d.eventLoopName);
    if (itEventLoop != m_eventLoop.end())
    {
        itEventLoop->second->start();
        return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "event loop start success");
    }

    EventLoopPtr eventLoop = std::make_shared<EventLoop>(eventloop->d.eventLoopName);
    eventLoop->setDefaultServiceFunc(eventloop->d.defaultServiceFunc, eventloop->d.msgName);
    eventLoop->start();
    m_eventLoop.emplace(eventloop->d.eventLoopName, eventLoop);

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "event loop start success");
}

yomk::payload::Response YomkEventLoop::stop(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
    auto itEventLoop = m_eventLoop.find(str->d);
    if (itEventLoop == m_eventLoop.end())
    {
        YOMK_DIAG_WARN("event loop '" + str->d + "' does not exist");
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + str->d + "' does not exist");
    }
    itEventLoop->second->stop();

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "event loop stop success");
}

yomk::payload::Response YomkEventLoop::post(YomkConstMsgPtr msg)
{
    auto event = yomk::msgs::unpack<yomk::msgs::EventOpts>(msg);
    if (!event)
    {
        return {yomk::payload::ResStatus::Failed, event.error()};
    }
    std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
    auto itEventLoop = m_eventLoop.find(event->d.eventLoopName);
    if (itEventLoop == m_eventLoop.end())
    {
        YOMK_DIAG_WARN("event loop '" + event->d.eventLoopName + "' does not exist");
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + event->d.eventLoopName + "' does not exist");
    }
    // 内层返回码映射:0 成功;其余(实际仅 2=循环未运行被拒)统一 ResStatus::Failed
    int rc = itEventLoop->second->post(event->d);
    if (rc != 0)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + event->d.eventLoopName + "' not running, post rejected");
    }

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "event loop post success");
}

yomk::payload::Response YomkEventLoop::postWait(YomkConstMsgPtr msg)
{
    auto event = yomk::msgs::unpack<yomk::msgs::EventOpts>(msg);
    if (!event)
    {
        return {yomk::payload::ResStatus::Failed, event.error()};
    }
    std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
    auto itEventLoop = m_eventLoop.find(event->d.eventLoopName);
    if (itEventLoop == m_eventLoop.end())
    {
        YOMK_DIAG_WARN("event loop '" + event->d.eventLoopName + "' does not exist");
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + event->d.eventLoopName + "' does not exist");
    }
    // 内层返回码映射:0 成功(处理函数结果已写入 result);其余(循环未运行被拒)统一 ResStatus::Failed
    yomk::payload::Response result;
    int rc = itEventLoop->second->postWait(event->d, result);
    if (rc != 0)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + event->d.eventLoopName + "' not running, post wait rejected");
    }

    // 处理函数的执行结果原样上送(status/msg/data 均来自 handler 或框架异常包装)
    return result;
}

yomk::payload::Response YomkEventLoop::destroy(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    std::unique_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
    auto itEventLoop = m_eventLoop.find(str->d);
    if (itEventLoop == m_eventLoop.end())
    {
        YOMK_DIAG_WARN("event loop '" + str->d + "' does not exist");
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + str->d + "' does not exist");
    }

    itEventLoop->second->destroy();
    m_eventLoop.erase(itEventLoop);

    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "event loop destroy success");
}

// 内省:列出全部事件循环名
yomk::payload::Response YomkEventLoop::loops(YomkConstMsgPtr msg)
{
    std::vector<std::string> loopNames;
    {
        std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
        for (auto& item : m_eventLoop)
        {
            loopNames.push_back(item.first);
        }
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::StringArray::shared(loopNames)};
}

// 内省:单个事件循环元信息,入参 EventLoopLocator(循环名精确匹配 + tag 采样数,缺省 3)
yomk::payload::Response YomkEventLoop::entryInfo(YomkConstMsgPtr msg)
{
    auto query = yomk::msgs::unpack<yomk::msgs::EventLoopLocator>(msg);
    if (!query)
    {
        return {yomk::payload::ResStatus::Failed, query.error()};
    }
    // 名称按字面量精确匹配,采样数为类型化字段
    const std::string& loopName = query->d.loopName;
    size_t tagCount = query->d.tagCount;

    EventLoopPtr eventLoop;
    {
        std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
        auto itEventLoop = m_eventLoop.find(loopName);
        if (itEventLoop == m_eventLoop.end())
        {
            YOMK_DIAG_WARN("event loop '" + loopName + "' does not exist");
            return yomk::payload::Response(yomk::payload::ResStatus::Failed, "event loop '" + loopName + "' does not exist");
        }
        eventLoop = itEventLoop->second;
    }

    // 命中:结构化快照
    yomk::payload::EventLoopEntryInfo info;
    info.loopName = loopName;
    eventLoop->infoSnapshot(info, tagCount);
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::EventLoopEntryInfo::shared(info)};
}

// 内省:全部事件循环元信息,锁内拷贝快照,锁外逐循环取结构化快照
yomk::payload::Response YomkEventLoop::listAll(YomkConstMsgPtr msg)
{
    std::vector<EventLoopPtr> eventLoops;
    std::vector<std::string> loopNames;
    {
        std::shared_lock<std::shared_mutex> lockEventLoop(m_eventLoopMutex);
        for (auto& item : m_eventLoop)
        {
            loopNames.push_back(item.first);
            eventLoops.push_back(item.second);
        }
    }

    std::vector<yomk::payload::EventLoopEntryInfo> infos;
    infos.reserve(eventLoops.size());
    for (size_t i = 0; i < eventLoops.size(); ++i)
    {
        yomk::payload::EventLoopEntryInfo info;
        info.loopName = loopNames[i];
        eventLoops[i]->infoSnapshot(info, 3);
        infos.push_back(std::move(info));
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::EventLoopEntryInfoList::shared(infos)};
}
