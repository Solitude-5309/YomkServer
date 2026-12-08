#pragma once
#include <atomic>
#include <map>
#include <memory>
#include <shared_mutex>
#include <string>
#include <string_view>

#include "yomk/YomkDiag.h"
#include "yomk/srv_info/YomkServerInfoPayload.h"
#include "yomk/server/YomkServerPayload.h"

class YomkServer;
class YomkServicePrivate
{
public:
    YomkServicePrivate(std::weak_ptr<YomkServer> server) : m_weakServer(server) {}
    ~YomkServicePrivate() {}

public:
    void name(const std::string& name);
    const std::string& name() { return m_name; }
    // 框架内部使用:入表注册后锁定服务名,此后 name() 改名被拒绝(保证与 service map 键一致)
    void markRegistered() { m_registered = true; }
    // 框架内部使用:服务被删除/同名替换时置位(deinit 之前,拦截迟到回调);弱绑定判活为双层
    // (弱引用 + 此标志),置位后在途回调立即丢弃.例外:shutdown 排空期不置位,回调照常执行
    // C-3 已采纳:删除时点补 WARN,框架层不再静默;shutdown 排空路径不经过本方法。
    // 此后弱绑定调用走 weakFunc 判活丢弃(YomkService.h 弱绑定 lambda 内 diag ERROR + 契约返回值),
    // 与本 WARN 构成"删除时点 WARN + 调用时点 ERROR"两级可见性
    void markDeleted()
    {
        m_deleted.store(true);
        YOMK_DIAG_WARN("service '" + m_name + "' deleted, weak-bound callbacks discarded from now on");
    }
    bool deleted() const { return m_deleted.load(); }

public:
    void installFunc(const std::string& funcName, YomkServiceFunc func, const std::string& msgName = "",
                     const std::string& description = "");
    yomk::payload::Response invoke(std::string_view funcName, YomkConstMsgPtr msg = nullptr);
    std::map<std::string, yomk::payload::FunctionEntryInfo> funcInfos();
    yomk::payload::Response request(std::string_view url, YomkConstMsgPtr msg = nullptr);
    void asyncRequest(std::string_view url, YomkConstMsgPtr msg = nullptr, YomkResponseFunc func = nullptr);

protected:
    std::weak_ptr<YomkServer> m_weakServer;
    std::string m_name;
    // 入表注册后为 true,锁定服务名避免与 service map 键不一致
    bool m_registered = false;
    // 删除/同名替换后为 true,weakFunc 判活叠加此标志(删除即停)
    std::atomic<bool> m_deleted{false};
    std::map<std::string, YomkServiceFunc, std::less<>> m_funcMap;
    std::map<std::string, yomk::payload::FunctionEntryInfo, std::less<>> m_funcInfoMap; // funcName -> 函数信息(类型名 + 说明)
    std::shared_mutex m_funcMapMtx;
};