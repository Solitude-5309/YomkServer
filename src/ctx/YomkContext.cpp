#include "YomkContext.h"
#include "yomk/ctx/YomkContextUrl.h"
#include "yomk/ctx/YomkContextMsg.h"
#include "yomk/YomkDiag.h"

YomkContext::YomkContext(YomkServer* server) : YomkService(server), m_main("main")
{
    name("/YomkContext");
}

int YomkContext::init()
{
    installFunc("/create", &YomkContext::create, yomk::msgs::ContextOpts::kTypeName, yomk::url::kCtxCreateDesc);
    installFunc("/destroy", &YomkContext::destroy, yomk::msgs::ContextLocator::kTypeName, yomk::url::kCtxDestroyDesc);
    installFunc("/get", &YomkContext::get, yomk::msgs::ContextOpts::kTypeName, yomk::url::kCtxGetDesc);
    installFunc("/set", &YomkContext::set, yomk::msgs::ContextOpts::kTypeName, yomk::url::kCtxSetDesc);
    installFunc("/enable_checker", &YomkContext::enableChecker, yomk::msgs::String::kTypeName, yomk::url::kCtxEnableCheckerDesc);
    installFunc("/disable_checker", &YomkContext::disableChecker, yomk::msgs::String::kTypeName, yomk::url::kCtxDisableCheckerDesc);
    installFunc("/enable_monitor", &YomkContext::enableMonitor, yomk::msgs::String::kTypeName, yomk::url::kCtxEnableMonitorDesc);
    installFunc("/disable_monitor", &YomkContext::disableMonitor, yomk::msgs::String::kTypeName, yomk::url::kCtxDisableMonitorDesc);
    installFunc("/set_checker", &YomkContext::setChecker, yomk::msgs::ContextChecker::kTypeName, yomk::url::kCtxSetCheckerDesc);
    installFunc("/set_monitor", &YomkContext::setMonitor, yomk::msgs::ContextMonitor::kTypeName, yomk::url::kCtxSetMonitorDesc);
    installFunc("/groups", &YomkContext::groups, "", yomk::url::kCtxGroupsDesc);
    installFunc("/keys", &YomkContext::keys, yomk::msgs::String::kTypeName, yomk::url::kCtxKeysDesc);
    installFunc("/entry_info", &YomkContext::entryInfo, yomk::msgs::ContextLocator::kTypeName, yomk::url::kCtxEntryInfoDesc);
    installFunc("/all", &YomkContext::listAll, "", yomk::url::kCtxAllDesc);
    return 0;
}

void YomkContext::deinit()
{
    // 排空式停止(拒新 -> 排空 -> join):返回前存量异步监控任务已全部执行;
    // stop 幂等,重复 deinit 安全
    m_main.stop();
    // 自定义组:锁内拷出指针,锁外逐组排空停止(保持"deinit 不持锁调 stop")
    std::vector<ContextGroupPtr> customGroupList;
    {
        std::shared_lock<std::shared_mutex> lockGroups(m_customGroupMutex);
        customGroupList.reserve(m_customGroup.size());
        for (const auto& iter : m_customGroup)
        {
            customGroupList.push_back(iter.second);
        }
    }
    for (const auto& group : customGroupList)
    {
        group->stop();
    }
}

// 组路由辅助:main 组成员直取;自定义组按名惰性自动创建(不支持销毁,map 只增不减);
// 失败时 resp 携带错误响应并返回 nullptr(调用方判空即返回)
ContextGroup* YomkContext::findGroup(const std::string& groupName, yomk::payload::Response& resp)
{
    if (groupName.empty())
    {
        YOMK_DIAG_WARN("group name is empty, please check ContextOpts.group");
        resp = yomk::payload::Response(yomk::payload::ResStatus::Invalid, "group name is empty");
        return nullptr;
    }
    if (groupName == "main")
    {
        return &m_main;
    }

    // 非 main:读锁快查自定义组表
    {
        std::shared_lock<std::shared_mutex> lockGroups(m_customGroupMutex);
        auto it = m_customGroup.find(groupName);
        if (it != m_customGroup.end())
        {
            return it->second.get();
        }
    }
    // 未命中:写锁内 double-check 后惰性创建(构造 + emplace 锁内原子完成,避免并发双建);
    // map 持有强引用且只增不减,锁外裸指针长期安全
    std::unique_lock<std::shared_mutex> lockGroups(m_customGroupMutex);
    auto it = m_customGroup.find(groupName);
    if (it == m_customGroup.end())
    {
        it = m_customGroup.emplace(groupName, std::make_shared<ContextGroup>(groupName)).first;
    }
    return it->second.get();
}

yomk::payload::Response YomkContext::create(YomkConstMsgPtr msg)
{
    auto context = yomk::msgs::unpack<yomk::msgs::ContextOpts>(msg);
    if (!context)
    {
        return {yomk::payload::ResStatus::Failed, context.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(context->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    // 返回码映射(约定见 ContextGroup::create):0 成功 / 1 key 为空 / 2 value 为空 / 3 key 已存在
    // 三态约定:入参非法(key/value 为空)= Invalid,业务冲突(已存在)= Failed
    int rc = group->create(context->d.key, context->d.value);
    if (rc == 1 || rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid,
                                       rc == 1 ? "context key is empty"
                                               : "create context key '" + context->d.key + "' failed: value is empty");
    }
    if (rc == 3)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + context->d.key + "' already exists");
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "create context success");
}

yomk::payload::Response YomkContext::destroy(YomkConstMsgPtr msg)
{
    auto groupKey = yomk::msgs::unpack<yomk::msgs::ContextLocator>(msg);
    if (!groupKey)
    {
        return {yomk::payload::ResStatus::Failed, groupKey.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(groupKey->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    // 返回码映射(约定见 ContextGroup::destroy):0 成功 / 1 key 不存在 / 2 key 为空
    // 三态约定:入参非法(键空)= Invalid,业务未命中(不存在)= Failed
    int rc = group->destroy(groupKey->d.key);
    if (rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "context key is empty");
    }
    if (rc == 1)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + groupKey->d.key + "' does not exist");
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "destroy context success");
}

yomk::payload::Response YomkContext::get(YomkConstMsgPtr msg)
{
    auto context = yomk::msgs::unpack<yomk::msgs::ContextOpts>(msg);
    if (!context)
    {
        return {yomk::payload::ResStatus::Failed, context.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(context->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    YomkConstMsgPtr value;
    // 返回码映射(约定见 ContextGroup::get):0 命中 / 1 key 为空 / 2 key 不存在;未命中时 value 已被填为默认值
    int rc = group->get(context->d.key, context->d.value, value);
    if (rc == 1)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "context key is empty, return default value", value);
    }
    if (rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + context->d.key + "' does not exist, return default value", value);
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "get context success", value);
}

yomk::payload::Response YomkContext::set(YomkConstMsgPtr msg)
{
    auto context = yomk::msgs::unpack<yomk::msgs::ContextOpts>(msg);
    if (!context)
    {
        return {yomk::payload::ResStatus::Failed, context.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(context->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    // 失败文案经 detail 透传(ContextGroup::set 失败时已携带 key 值与期望/实际类型名,此处无需再分支拼装)
    // 三态约定:入参非法(kSetEmptyKey/kSetValueEmpty)= Invalid,业务未命中/冲突(kSetKeyNotExist/kSetTypeMismatch/kSetCheckerReject)= Failed
    std::string detail;
    int rc = group->set(context->d.key, context->d.value, detail);
    if (rc == ContextGroup::kSetEmptyKey || rc == ContextGroup::kSetValueEmpty)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, detail);
    }
    if (rc != 0)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, detail);
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "set context success");
}

yomk::payload::Response YomkContext::enableChecker(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(str->d, fail);
    if (group == nullptr)
    {
        return fail;
    }

    group->enableChecker();
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "enable checker success");
}

yomk::payload::Response YomkContext::disableChecker(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(str->d, fail);
    if (group == nullptr)
    {
        return fail;
    }

    group->disableChecker();
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "disable checker success");
}

yomk::payload::Response YomkContext::enableMonitor(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(str->d, fail);
    if (group == nullptr)
    {
        return fail;
    }

    group->enableMonitor();
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "enable monitor success");
}

yomk::payload::Response YomkContext::disableMonitor(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(str->d, fail);
    if (group == nullptr)
    {
        return fail;
    }

    group->disableMonitor();
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "disable monitor success");
}

yomk::payload::Response YomkContext::setChecker(YomkConstMsgPtr msg)
{
    auto checker = yomk::msgs::unpack<yomk::msgs::ContextChecker>(msg);
    if (!checker)
    {
        return {yomk::payload::ResStatus::Failed, checker.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(checker->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    // 返回码映射(约定见 ContextGroup::setChecker):0 成功 / 1 key 为空 / 2 checkFunc 为空 / 3 key 不存在
    // 三态约定:入参非法(键空/回调空)= Invalid
    int rc = group->setChecker(checker->d.key, checker->d.checkFunc);
    if (rc == 1 || rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid,
                                       rc == 1 ? "set checker key is empty"
                                               : "set checker key '" + checker->d.key + "' failed: checkFunc is empty");
    }
    if (rc == 3)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + checker->d.key + "' does not exist");
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "set checker success");
}

yomk::payload::Response YomkContext::setMonitor(YomkConstMsgPtr msg)
{
    auto monitor = yomk::msgs::unpack<yomk::msgs::ContextMonitor>(msg);
    if (!monitor)
    {
        return {yomk::payload::ResStatus::Failed, monitor.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(monitor->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    // 返回码映射(约定见 ContextGroup::setMonitor):0 成功 / 1 key 为空 / 2 monitorFunc 为空 / 3 key 不存在
    // 三态约定:入参非法(键空/回调空)= Invalid
    int rc = group->setMonitor(monitor->d.key, monitor->d.contextMonitorFunc, monitor->d.enableAsync);
    if (rc == 1 || rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid,
                                       rc == 1 ? "set monitor key is empty"
                                               : "set monitor key '" + monitor->d.key + "' failed: monitor function is empty");
    }
    if (rc == 3)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + monitor->d.key + "' does not exist");
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "set context monitor success");
}

yomk::payload::Response YomkContext::groups(YomkConstMsgPtr msg)
{
    // 全部组名:main 恒在首位,自定义组按 map 字典序追加
    std::vector<std::string> groupNames;
    groupNames.push_back(m_main.name());
    {
        std::shared_lock<std::shared_mutex> lockGroups(m_customGroupMutex);
        for (const auto& iter : m_customGroup)
        {
            groupNames.push_back(iter.first);
        }
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::StringArray::shared(groupNames)};
}

yomk::payload::Response YomkContext::keys(YomkConstMsgPtr msg)
{
    auto str = yomk::msgs::unpack<yomk::msgs::String>(msg);
    if (!str)
    {
        return {yomk::payload::ResStatus::Failed, str.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(str->d, fail);
    if (group == nullptr)
    {
        return fail;
    }

    std::vector<std::string> keyList = group->keys();
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::StringArray::shared(keyList)};
}

yomk::payload::Response YomkContext::entryInfo(YomkConstMsgPtr msg)
{
    auto groupKey = yomk::msgs::unpack<yomk::msgs::ContextLocator>(msg);
    if (!groupKey)
    {
        return {yomk::payload::ResStatus::Failed, groupKey.error()};
    }
    yomk::payload::Response fail;
    ContextGroup* group = findGroup(groupKey->d.group, fail);
    if (group == nullptr)
    {
        return fail;
    }

    yomk::payload::ContextEntryInfo info;
    // 返回码映射(约定见 ContextGroup::entryInfo):0 命中 / 1 key 为空 / 2 key 不存在
    int rc = group->entryInfo(groupKey->d.key, info);
    if (rc == 1)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Invalid, "context key is empty");
    }
    if (rc == 2)
    {
        return yomk::payload::Response(yomk::payload::ResStatus::Failed, "context key '" + groupKey->d.key + "' does not exist");
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::ContextEntryInfo::shared(info)};
}

yomk::payload::Response YomkContext::listAll(YomkConstMsgPtr msg)
{
    // 跨组聚合:组 → 键元信息两层结构(对齐 srv_info().all() 的 ServiceInfo 范式);
    // main 组条目恒在首位,自定义组按 map 字典序追加(锁内拷指针,锁外取快照)
    std::vector<yomk::payload::ContextGroupInfo> groupInfos;
    yomk::payload::ContextGroupInfo mainInfo;
    mainInfo.groupName = m_main.name();
    mainInfo.checkerEnabled = m_main.checkerEnabled();
    mainInfo.monitorEnabled = m_main.monitorEnabled();
    mainInfo.keys = m_main.listAll();
    groupInfos.push_back(std::move(mainInfo));

    std::vector<ContextGroupPtr> customGroups;
    {
        std::shared_lock<std::shared_mutex> lockGroups(m_customGroupMutex);
        customGroups.reserve(m_customGroup.size());
        for (const auto& iter : m_customGroup)
        {
            customGroups.push_back(iter.second);
        }
    }
    for (const auto& group : customGroups)
    {
        yomk::payload::ContextGroupInfo info;
        info.groupName = group->name();
        info.checkerEnabled = group->checkerEnabled();
        info.monitorEnabled = group->monitorEnabled();
        info.keys = group->listAll();
        groupInfos.push_back(std::move(info));
    }
    return {yomk::payload::ResStatus::Succeeded, "ok", yomk::msgs::ContextGroupInfoList::shared(std::move(groupInfos))};
}
