#pragma once
#include <cstddef>
#include <functional>
#include <string>
#include <vector>

#include "yomk/server/YomkServerPayload.h"

namespace yomk::payload
{

/**
 * @brief ContextOpts checker gating verdict: the checker callback return value, decides whether set passes
 * @note The checker callback bound via weakFunc falls back to Accept (pass by default) after the service is deregistered
 */
// @zh: ContextOpts 校验门控结论：checker 回调返回值，决定 set 是否放行
// @zh: note weakFunc 绑定的 checker 回调在服务注销后兜底返回 Accept（默认放行）
enum class CheckStatus
{
    Accept,
    Reject
};

/**
 * @brief ContextOpts key-value payload (create/set write value, get carries the fallback default)
 * @note value is a read-only message view: the framework clones it on write and returns a
 *       frozen snapshot on read, so the caller handle never aliases the stored object
 */
// @zh: 上下文键值载荷（create/set 携带写入值，get 携带兜底默认值）
// @zh: note value 为只读消息视图：框架写入时 clone 入表，读取时返回冻结快照，调用方句柄与存储不互为别名
struct ContextOpts
{
    std::string key;
    YomkConstMsgPtr value;
    std::string group = "main";  // key 所属组名(缺省 main)
};

/** @brief Key-level checker registration payload */
// @zh: 键级 checker 注册载荷
struct ContextChecker
{
    std::string key;
    std::function<CheckStatus(const yomk::payload::ContextOpts& ctx)> checkFunc;
    std::string group = "main";  // 目标 key 所属组名(缺省 main)
};

/** @brief Key-level monitor registration payload */
// @zh: 键级 monitor 注册载荷
struct ContextMonitor
{
    std::string key;
    std::function<void(ContextOpts ctx)> contextMonitorFunc;
    bool enableAsync = false;
    std::string group = "main";  // 目标 key 所属组名(缺省 main)
};

/** @brief In-group key locator payload (group + key) */
// @zh: 组内键定位载荷（group + key）
struct ContextLocator
{
    std::string group = "main";  // 组名(缺省 main)
    std::string key;             // 键名
};

/** @brief Single-key introspection snapshot */
// @zh: 单键内省快照
struct ContextEntryInfo
{
    std::string key;                    // 键名
    std::string typeName;               // 值消息包类型名(值为空时为空串)
    bool enableChecker = false;         // 该键是否已注册 checker(非组总闸态)
    std::size_t monitorCount = 0;       // monitor 总数
    std::size_t asyncMonitorCount = 0;  // 其中 async monitor 数
    std::string group = "main";         // key 所属组名
};

/** @brief Single-group introspection snapshot (group name, checker/monitor switches, metadata of all keys) */
// @zh: 单组内省快照（组名 + 组级开关状态 + 全键元信息）
struct ContextGroupInfo
{
    std::string groupName;               // 组名
    bool checkerEnabled = false;         // 组级门控是否开启
    bool monitorEnabled = false;         // 组级监听是否开启
    std::vector<ContextEntryInfo> keys;  // 该组全部键的内省元信息(map 字典序)
};

}  // namespace yomk::payload

/**
 * @brief ContextOpts change monitor callback: only notifies that a set occurred and passes back that snapshot
 * @param ctx The key-value snapshot of that set
 * @note Snapshot timeliness is not guaranteed; the asynchronous form preserves submission order, the synchronous form does not guarantee ordering under concurrency. See ctx().monitor_fn(fn).apply() for details
 */
// @zh: Context 变更监听回调：仅通知发生了 set 并回传该次快照
// @zh: ctx 该次 set 的键值只读快照（与存储同一对象，不可写）
// @zh: note 不保证快照实时性；异步形态按提交序保序，同步形态并发下不保证序。详见 ctx().monitor_fn(fn).apply()
using YomkContextMonitorFunc = std::function<void(const yomk::payload::ContextOpts& ctx)>;
/**
 * @brief ContextOpts checker gating callback: gates whether set passes
 * @param ctx The key-value to be written
 * @return Accept to pass / Reject to deny
 * @note See ctx().checker_fn(fn).apply() for details
 */
// @zh: ContextOpts 校验门控回调：门控 set 是否放行
// @zh: ctx 待写入的键值只读快照（不可篡改待提交值）
// @zh: return Accept 放行 / Reject 拒绝
// @zh: note 详见 ctx().checker_fn(fn).apply()
using YomkContextCheckerFunc = std::function<yomk::payload::CheckStatus(const yomk::payload::ContextOpts& ctx)>;
