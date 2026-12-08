#pragma once

#include "ContextGroup.h"
#include "yomk/server/YomkServer.h"
#include <map>
#include <shared_mutex>
class YomkContext : public YomkService
{
public:
    YomkContext(YomkServer* server);
    ~YomkContext() override {}

public:
    virtual int init() override;
    // 停止 main 组监控池(拒新 -> 排空 -> join):保证关闭/删除返回前存量异步监控任务已全部执行;
    // stop 幂等,重复 deinit 安全
    virtual void deinit() override;

private:
    yomk::payload::Response create(YomkConstMsgPtr msg);
    yomk::payload::Response destroy(YomkConstMsgPtr msg);
    yomk::payload::Response get(YomkConstMsgPtr msg);
    yomk::payload::Response set(YomkConstMsgPtr msg);
    yomk::payload::Response enableChecker(YomkConstMsgPtr msg);
    yomk::payload::Response disableChecker(YomkConstMsgPtr msg);
    yomk::payload::Response enableMonitor(YomkConstMsgPtr msg);
    yomk::payload::Response disableMonitor(YomkConstMsgPtr msg);
    yomk::payload::Response setChecker(YomkConstMsgPtr msg);
    yomk::payload::Response setMonitor(YomkConstMsgPtr msg);
    yomk::payload::Response groups(YomkConstMsgPtr msg);
    yomk::payload::Response keys(YomkConstMsgPtr msg);
    yomk::payload::Response entryInfo(YomkConstMsgPtr msg);
    yomk::payload::Response listAll(YomkConstMsgPtr msg);

private:
    // 组路由辅助:main 组成员直取;自定义组按名惰性自动创建(不支持销毁);
    // 失败时 resp 携带错误响应并返回 nullptr
    ContextGroup* findGroup(const std::string& groupName, yomk::payload::Response& resp);

    // 默认组 main:成员直取,不进组表,免查找;承载 ContextOpts 全部功能
    ContextGroup m_main;

    // 自定义组表:按组名惰性自动创建,不支持销毁(map 只增不减);
    // 组名唯一由 map key 天然保证,同名寻址即复用同组
    std::map<std::string, ContextGroupPtr> m_customGroup;
    std::shared_mutex m_customGroupMutex;
};
