#include "YomkServerPrivate.h"

#include <iostream>
#include <mutex>

#include "yomk/server/YomkServer.h"
#include "YomkServicePrivate.h"
#include "yomk/YomkDiag.h"

void YomkServerPrivate::addService(YomkService* srv)
{
    if (!srv)
    {
        YOMK_DIAG_WARN("service is null, please check the service");
        return;
    }
    std::shared_ptr<YomkService> oldSrv;
    {
        std::unique_lock<std::shared_mutex> lock(m_serviceMapMtx);
        auto iter = m_serviceMap.find(srv->name());
        if (iter != m_serviceMap.end())
        {
            // C-5 已采纳:同名替换即覆盖既有注册,级别 WARN(默认最小级别下 INFO 会被抑制,热替换将无感知);
            // 可见性另由旧服务 markDeleted 的删除 WARN(C-3)与本 WARN 双重承担
            YOMK_DIAG_WARN("service '" + srv->name() + "' already exists, replace with current service");
            oldSrv = std::move(iter->second);
        }
        m_serviceMap[srv->name()].reset(srv);
        // 入表即锁定服务名:注册后改名被拒绝,保证服务名与 service map 键一致
        if (srv->m_p)
        {
            srv->m_p->markRegistered();
        }
    }

    // 同名替换:锁外对旧服务 deinit,与 delService 一致;在途请求持有的 shared_ptr 副本保证不与 invoke 并发析构.
    // 顺序为旧服务先 deinit,新服务随后由 YomkServer::addService 调 init(),同名服务任意时刻至多一次活跃生命周期.
    // 替换前先置位注销标志:旧服务的弱绑定回调立即失效,删除即停语义与 delService 一致
    if (oldSrv)
    {
        if (oldSrv->m_p)
        {
            oldSrv->m_p->markDeleted();
        }
        oldSrv->deinit();
    }
}

int YomkServerPrivate::delService(const std::string& srvName)
{
    std::shared_ptr<YomkService> srv;
    {
        std::unique_lock<std::shared_mutex> lock(m_serviceMapMtx);
        auto iter = m_serviceMap.find(srvName);
        if (iter == m_serviceMap.end())
        {
            YOMK_DIAG_WARN("service not found: " + srvName + ", delete ignored");
            return -1;
        }
        srv = std::move(iter->second);
        m_serviceMap.erase(iter);
    }

    // 锁外执行 deinit 与析构:在途请求持有的 shared_ptr 副本保证不会与 invoke 并发析构.
    // 先置位注销标志:删除即停,弱绑定回调立即丢弃,不等到引用归零;
    // shutdown 路径不置位(排空语义,排空期回调照常执行)
    if (srv->m_p)
    {
        srv->m_p->markDeleted();
    }
    srv->deinit();
    return 0;
}

void YomkServerPrivate::shutdown()
{
    // 幂等:重复调用直接返回,析构兜底与显式 yomk::server().shutdown() 不会双重 deinit
    if (m_shutdown.exchange(true))
    {
        return;
    }

    // 先停异步请求池(拒新 -> 排空 -> join):服务 deinit 前保证无任何异步请求在执行,
    // 消除回调打到已 deinit 服务的功能性竞态;排空中嵌套发起的 asyncRequest 因 m_shutdown 已置位被拒绝,不会无限排空.
    // 请求池排空期触发的迟到异步监控任务投给尚存活的 ContextOpts 监控池,随后由 YomkContext::deinit 排空停止
    m_requestPool.stop();

    std::vector<std::shared_ptr<YomkService>> srvs;
    {
        std::unique_lock<std::shared_mutex> lock(m_serviceMapMtx);
        srvs.reserve(m_serviceMap.size());
        for (auto& iter : m_serviceMap)
        {
            srvs.push_back(std::move(iter.second));
        }
        m_serviceMap.clear();
    }

    // 锁外逐个 deinit,与 delService 保持一致的锁外清理模式,避免阻塞其他请求路径
    for (auto& srv : srvs)
    {
        srv->deinit();
    }
}

bool YomkServerPrivate::postRequestTask(std::function<void()> task)
{
    // 服务器已关闭直接拒绝,池已停止时 post 同样返回 false
    if (m_shutdown.load())
    {
        return false;
    }
    return m_requestPool.post(std::move(task));
}

yomk::payload::Response YomkServerPrivate::request(std::string_view srvName, std::string_view funcName, YomkConstMsgPtr msg)  // cppcheck-suppress passedByValue ; string_view 16B trivially copyable, by-value is faster
{
    std::shared_ptr<YomkService> srv;
    {
        std::shared_lock<std::shared_mutex> lock(m_serviceMapMtx);
        auto iter = m_serviceMap.find(srvName);
        if (iter == m_serviceMap.end())
        {
            YOMK_DIAG_WARN("service not found: " + std::string(srvName) + ", please start the service");
            return yomk::payload::Response(yomk::payload::ResStatus::Failed, "service not found: " + std::string(srvName));
        }
        srv = iter->second;
    }
    return srv->invoke(funcName, msg);
}

std::vector<std::string> YomkServerPrivate::serviceNames()
{
    std::vector<std::string> names;
    names.reserve(m_serviceMap.size());
    std::shared_lock<std::shared_mutex> lock(m_serviceMapMtx);
    for (const auto& iter : m_serviceMap)
    {
        names.push_back(iter.first);
    }
    return names;
}

std::map<std::string, yomk::payload::FunctionEntryInfo> YomkServerPrivate::serviceFuncInfos(const std::string& srvName)
{
    std::shared_ptr<YomkService> srv;
    {
        std::shared_lock<std::shared_mutex> lock(m_serviceMapMtx);
        auto iter = m_serviceMap.find(srvName);
        if (iter == m_serviceMap.end())
        {
            YOMK_DIAG_WARN("service not found: " + srvName + ", please start the service");
            return {};
        }
        srv = iter->second;
    }
    return srv->funcInfos();
}
