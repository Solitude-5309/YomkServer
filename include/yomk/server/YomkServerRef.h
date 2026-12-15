#pragma once
#include <atomic>
#include <cstdint>
#include <memory>
#include <mutex>

#include "yomk/server/YomkServer.h"

// 进程级 YomkServer 持有器:epoch 失效 + thread_local 快照的单一实现.
// 独立成头:生命周期机制与表面层无耦合,可独立测试;
// server 注入与置空统一经 setServer,仅依赖 YomkServer.h,不引入 diag 依赖
//
// 单例生命周期设计注记(供框架维护者参考):
// 1. 永生单例:mtx()/holder()/destroyed() 堆分配故意泄漏,不注册析构,进程退出前
//    始终有效——退出期在途池任务的迟到快照永远拿到可用锁与空快照,根除对已销毁
//    锁加锁的挂起(实证:worker 栈卡于 serverSnapshot 内 pthread_mutex_lock)与对
//    控制块的并发拷贝段错误;函数局部 static 首用即构造,未 init 调用安全(magic statics).
// 2. 退出清理:init() 经 atexit 注册 destroy(),晚于库内普通静态析构,幂等(显式
//    shutdown 后再调仅空转).锁内置空快照并取出 server,锁外再释放:在途任务取空
//    返回,既不与排空路径(join)抢同一把锁互锁挂起,也不并发拷贝同一 shared_ptr;
//    显式调 shutdown() 同步排空而非依赖 reset 触发析构——在途快照持有者会推迟
//    delete,极端下进程消亡时 deinit sweep 被整体跳过.
// 3. 退出闸门:thread_local cached 析构早于 atexit 回调(退出链 LIFO),闸门未开时
//    快照命中缓存即在已析构 TLS 上二次 dispose(double free).故 destroy() 首步
//    置位 destroyed(),serverSnapshot() 首行短路返回空;destroyed() 亦堆分配永生
//    (普通函数局部 static 构造晚于 atexit 注册,读取前已析构,同构陷阱).
//    显式 shutdown() 走 setServer(nullptr),不置闸门(进程未退出).
struct YomkServerRef
{
    // 全局版本号:server 注入与置空统一经 setServer,写后 fetch_add(1, release)
    // 失效所有线程的 thread_local 缓存
    static std::atomic<uint64_t>& epoch()
    {
        static std::atomic<uint64_t> e(0);
        return e;
    }
    // 退出闸门:atexit destroy() 置位后,所有快照首行短路,不再触碰已析构的
    // thread_local 缓存(其析构早于 atexit 回调,残留指针悬垂).堆分配永生,
    // 与 mtx()/holder() 同风格,不参与静态析构顺序
    static std::atomic<bool>& destroyed()
    {
        static std::atomic<bool>* const d = new std::atomic<bool>(false);
        return *d;
    }
    static std::shared_ptr<YomkServer> serverSnapshot()
    {
        if (destroyed().load(std::memory_order_acquire))
        {
            return {};
        }
        // 每线程缓存快照,热路径仅 1 次 epoch acquire load + 比对;慢路径仅首调与
        // 失效后进入.!cached 使空快照永不作为有效命中:未初始化期每次调用仍走慢
        // 路径,契约消息语义不变.并发 shutdown 的陈旧窗口内至多一调用命中缓存
        // 保活的 server,返回服务级失败,无悬垂
        thread_local std::shared_ptr<YomkServer> cached;
        thread_local uint64_t cachedEpoch = 0;
        const uint64_t e = epoch().load(std::memory_order_acquire);
        if (cachedEpoch != e || !cached)
        {
            std::lock_guard<std::mutex> lock(mtx());
            cached = holder().server;
            cachedEpoch = e;
        }
        return cached;
    }
    static void setServer(std::shared_ptr<YomkServer> server)
    {
        {
            std::lock_guard<std::mutex> lock(mtx());
            holder().server = std::move(server);
        }
        epoch().fetch_add(1, std::memory_order_release); // 锁外失效全部线程缓存
    }
    // 堆上 holder:规避静态析构顺序风险,destroy 由 atexit 显式触发
    struct Holder
    {
        void destroy()
        {
            // 闸门必须先于排空置位:deinit 内的域调用必须立刻短路;release/acquire 跨线程可见
            destroyed().store(true, std::memory_order_release);
            std::shared_ptr<YomkServer> local;
            {
                std::lock_guard<std::mutex> lock(mtx());
                local = std::move(holder().server);
            }
            // 失效所有线程缓存(纵深防御):即使有路径在闸门置位前读缓存,
            // cachedEpoch != epoch() 仍强制走慢路径取到空 holder
            epoch().fetch_add(1, std::memory_order_release);
            // 显式同步排空,不依赖 reset 恰为最后引用:退出期若有在途快照持有者
            // (分离线程等),reset 不触发析构,delete 连带 deinit sweep 被推迟到其
            // 释放时——极端下进程消亡、线程被杀,deinit 整体跳过.先显式 shutdown
            // (幂等,析构兜底的再调仅空转)保证 deinit 必然在本 atexit 处理器内
            // 同步完成,reset 仅回收壳对象
            if (local)
            {
                local->shutdown();
            }
            local.reset();
        }
        std::shared_ptr<YomkServer> server;
    };
    static std::mutex& mtx()
    {
        static std::mutex* const m = new std::mutex;
        return *m;
    }
    static Holder& holder()
    {
        static Holder* const h = new Holder;
        return *h;
    }
};
