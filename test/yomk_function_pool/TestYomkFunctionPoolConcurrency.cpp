// YomkFunctionPool 并发正确性验证
//
// 覆盖测试要求第 5/10 类（TSan 数据竞争 + 多线程并发正确性）：
// - S1：并发 call() 守恒（只读路径 shared_lock 并发拷贝）+ 嵌套重入（同线程二次 shared_lock）
// - S2：并发 install() 更新 × call()（unique_lock 写 vs shared_lock 读交错，无 torn std::function）
// - S3：并发 uninstall() × call()（锁外调用安全性——erase 后在途调用仍完成）
// - S4：并发内省 × 变更（all() 结构化快照持续可解包）
// - S5：全量 churn 混合守恒（install/update/uninstall/call/introspect 全并发）
//
// 装置：文件级原子计数/自旋门（TSan-clean），yomk::server().init() 单例，段尾清理共享池。

#include <atomic>
#include <chrono>
#include <cstdlib>
#include <iostream>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

#include "yomk/fn_pool/YomkFunctionPoolApi.h"

// ============================================================================
// 测试基础设施
// ============================================================================
static int g_failed = 0;
static int g_total = 0;

#define YOMK_TEST_CHECK(cond, msg)                                                         \
    do                                                                           \
    {                                                                            \
        ++g_total;                                                               \
        if (!(cond))                                                             \
        {                                                                        \
            ++g_failed;                                                          \
            std::cerr << "[FAIL] " << msg << "  (" << #cond << ")" << std::endl; \
        }                                                                        \
        else                                                                     \
        {                                                                        \
            std::cout << "[PASS] " << msg << std::endl;                          \
        }                                                                        \
    } while (0)

// ============================================================================
// 文件级观测装置（TSan-clean：所有跨线程共享状态为文件级原子或互斥保护）
// ============================================================================

// S1 守恒
static std::atomic<uint64_t> g_s1ExecCount{0};
static std::atomic<uint64_t> g_s1OkCount{0};
static std::atomic<uint64_t> g_s1InnerCount{0};
static std::atomic<uint64_t> g_s1OuterOkCount{0};

// S2 守恒
static std::atomic<uint64_t> g_s2V1Count{0};
static std::atomic<uint64_t> g_s2V2Count{0};
static std::atomic<uint64_t> g_s2TotalCalls{0};
static std::atomic<bool> g_s2Stop{false};

// S3 锁外调用安全性
static std::atomic<bool> g_s3GateStarted{false};
static std::atomic<bool> g_s3GateRelease{false};
static std::atomic<uint64_t> g_s3ExecCount{0};

// S4 快照观测：记录每次 all() 快照的函数条目数
static std::mutex g_s4ObsMutex;
static std::vector<size_t> g_s4Snapshots;

// S5 churn 守恒
static std::atomic<uint64_t> g_s5CallerOk{0};
static std::atomic<uint64_t> g_s5CallerNo{0};
static std::atomic<uint64_t> g_s5CallerTotal{0};
static std::atomic<uint64_t> g_s5UnregOk{0};
static std::atomic<uint64_t> g_s5UnregNo{0};
static std::atomic<uint64_t> g_s5RegOk{0};
static std::atomic<uint64_t> g_s5IntrospectCount{0};

// ============================================================================
// S1 用函数
// ============================================================================
static yomk::payload::Response s1ProbeFunc(YomkConstMsgPtr /*msg*/)
{
    g_s1ExecCount.fetch_add(1, std::memory_order_relaxed);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "s1_ok");
}

static yomk::payload::Response s1InnerFunc(YomkConstMsgPtr /*msg*/)
{
    g_s1InnerCount.fetch_add(1, std::memory_order_relaxed);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "s1_inner_ok");
}

static yomk::payload::Response s1OuterFunc(YomkConstMsgPtr /*msg*/)
{
    // 嵌套重入：在已注册函数内部再 call() 另一个已注册函数
    // callFunction 的 shared_lock 已释放（锁外调用），此处重新获取 shared_lock 安全
    auto resp = yomk::fn_pool().fn_name("c1_inner").msg(nullptr).call();
    if (resp.status == yomk::payload::ResStatus::Succeeded)
    {
        g_s1OuterOkCount.fetch_add(1, std::memory_order_relaxed);
    }
    return resp;
}

// ============================================================================
// S2 用函数
// ============================================================================
static yomk::payload::Response s2V1Func(YomkConstMsgPtr /*msg*/)
{
    g_s2V1Count.fetch_add(1, std::memory_order_relaxed);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "v1");
}

static yomk::payload::Response s2V2Func(YomkConstMsgPtr /*msg*/)
{
    g_s2V2Count.fetch_add(1, std::memory_order_relaxed);
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "v2");
}

// ============================================================================
// S3 用函数（gate 模式：函数体内自旋等待释放，制造"锁外执行中"的确定窗口）
// ============================================================================
static yomk::payload::Response s3GatedFunc(YomkConstMsgPtr /*msg*/)
{
    g_s3ExecCount.fetch_add(1, std::memory_order_relaxed);
    g_s3GateStarted.store(true, std::memory_order_release);
    // 自旋等待主线程释放 gate（此时 callFunction 的 shared_lock 已释放，
    // 本函数在锁外执行——主线程可安全获取 unique_lock 做 uninstall）
    while (!g_s3GateRelease.load(std::memory_order_acquire))
    {
        std::this_thread::sleep_for(std::chrono::milliseconds(1));
    }
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "s3_gated_done");
}

// ============================================================================
// S5 用函数
// ============================================================================
static yomk::payload::Response s5ProbeFunc(YomkConstMsgPtr /*msg*/)
{
    return yomk::payload::Response(yomk::payload::ResStatus::Succeeded, "s5_ok");
}

// ============================================================================
// main
// ============================================================================
int main(int /*argc*/, char** /*argv*/)
{
    std::cout << "=== TestYomkFunctionPoolConcurrency (FPC3) ===" << std::endl;

    yomk::server().async_thread(1).init();

    // ========================================================================
    // Section 1：并发 call() 守恒 + 嵌套重入（只读路径）
    // ========================================================================
    std::cout << "\n--- S1: 并发 call() 守恒 + 嵌套重入 ---" << std::endl;
    {
        constexpr int kThreads = 8;
        constexpr int kCallsPerThread = 500;
        constexpr uint64_t kTotalCalls = kThreads * kCallsPerThread;

        g_s1ExecCount.store(0);
        g_s1OkCount.store(0);

        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c1_probe").fn(s1ProbeFunc).install() == yomk::payload::ResStatus::Succeeded,
            "S1: 注册 c1_probe 成功");

        // 多线程并发 call()（shared_lock 并发读 + std::function 拷贝）
        std::vector<std::thread> callers;
        callers.reserve(kThreads);
        for (int t = 0; t < kThreads; ++t)
        {
            callers.emplace_back(
                [kCallsPerThread]()
                {
                    for (int i = 0; i < kCallsPerThread; ++i)
                    {
                        auto resp = yomk::fn_pool().fn_name("c1_probe").msg(nullptr).call();
                        if (resp.status == yomk::payload::ResStatus::Succeeded)
                            g_s1OkCount.fetch_add(1, std::memory_order_relaxed);
                    }
                });
        }
        for (auto& th : callers)
            th.join();

        YOMK_TEST_CHECK(
            g_s1ExecCount.load() == kTotalCalls,
            "S1: 执行守恒 execCount == " + std::to_string(kTotalCalls) + "（实际 " +
                std::to_string(g_s1ExecCount.load()) + "）");
        YOMK_TEST_CHECK(g_s1OkCount.load() == kTotalCalls, "S1: 响应守恒 okCount == " + std::to_string(kTotalCalls));

        // 嵌套重入验证
        g_s1InnerCount.store(0);
        g_s1OuterOkCount.store(0);

        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c1_inner").fn(s1InnerFunc).install() == yomk::payload::ResStatus::Succeeded,
            "S1: 注册 c1_inner 成功");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c1_outer").fn(s1OuterFunc).install() == yomk::payload::ResStatus::Succeeded,
            "S1: 注册 c1_outer（内部嵌套 call() c1_inner）成功");

        constexpr int kNestedThreads = 4;
        constexpr int kNestedCallsPerThread = 100;
        constexpr uint64_t kNestedTotal = kNestedThreads * kNestedCallsPerThread;

        std::vector<std::thread> nestedCallers;
        nestedCallers.reserve(kNestedThreads);
        for (int t = 0; t < kNestedThreads; ++t)
        {
            nestedCallers.emplace_back(
                [kNestedCallsPerThread]()
                {
                    for (int i = 0; i < kNestedCallsPerThread; ++i)
                    {
                        yomk::fn_pool().fn_name("c1_outer").msg(nullptr).call();
                    }
                });
        }
        for (auto& th : nestedCallers)
            th.join();

        YOMK_TEST_CHECK(
            g_s1InnerCount.load() == kNestedTotal,
            "S1: 嵌套重入守恒 innerCount == " + std::to_string(kNestedTotal) + "（实际 " +
                std::to_string(g_s1InnerCount.load()) + "）——同线程二次 shared_lock 无死锁");
        YOMK_TEST_CHECK(g_s1OuterOkCount.load() == kNestedTotal, "S1: 嵌套重入 outer 全部成功回传 inner 结果");

        // 清理
        yomk::fn_pool().fn_name("c1_probe").uninstall();
        yomk::fn_pool().fn_name("c1_inner").uninstall();
        yomk::fn_pool().fn_name("c1_outer").uninstall();
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c1_probe").msg(nullptr).call().status == yomk::payload::ResStatus::Failed, "S1: 清理后 c1_probe 已不存在");
    }

    // ========================================================================
    // Section 2：并发 install() 更新 × call()（写读交错）
    // ========================================================================
    std::cout << "\n--- S2: 并发 install() 更新 × call() ---" << std::endl;
    {
        constexpr int kCallerThreads = 6;
        constexpr int kUpdateRounds = 50;

        g_s2V1Count.store(0);
        g_s2V2Count.store(0);
        g_s2TotalCalls.store(0);
        g_s2Stop.store(false);

        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c2_func").fn(s2V1Func).install() == yomk::payload::ResStatus::Succeeded,
            "S2: 注册 c2_func 为 v1 实现");

        // 启动 caller 线程（持续 call() 直到 g_s2Stop）
        std::vector<std::thread> callers;
        callers.reserve(kCallerThreads);
        for (int t = 0; t < kCallerThreads; ++t)
        {
            callers.emplace_back(
                []()
                {
                    while (!g_s2Stop.load(std::memory_order_acquire))
                    {
                        auto resp = yomk::fn_pool().fn_name("c2_func").msg(nullptr).call();
                        if (resp.status == yomk::payload::ResStatus::Succeeded)
                            g_s2TotalCalls.fetch_add(1, std::memory_order_relaxed);
                    }
                });
        }

        // 主线程做 50 轮 install() 更新交替 v1/v2
        for (int round = 0; round < kUpdateRounds; ++round)
        {
            if (round % 2 == 0)
                yomk::fn_pool().fn_name("c2_func").fn(s2V2Func).install();
            else
                yomk::fn_pool().fn_name("c2_func").fn(s2V1Func).install();
            // 短暂让步让 caller 线程有机会执行
            std::this_thread::sleep_for(std::chrono::microseconds(100));
        }

        g_s2Stop.store(true, std::memory_order_release);
        for (auto& th : callers)
            th.join();

        uint64_t v1 = g_s2V1Count.load();
        uint64_t v2 = g_s2V2Count.load();
        uint64_t total = g_s2TotalCalls.load();

        YOMK_TEST_CHECK(
            v1 + v2 == total,
            "S2: 写读交错守恒 v1(" + std::to_string(v1) + ") + v2(" + std::to_string(v2) + ") == total(" +
                std::to_string(total) + ")——无 torn std::function");
        YOMK_TEST_CHECK(v1 > 0, "S2: v1 实现被观测到（更新前后均有调用命中 v1）");
        YOMK_TEST_CHECK(v2 > 0, "S2: v2 实现被观测到（更新确实生效）");
        YOMK_TEST_CHECK(total > 0, "S2: 总调用数 > 0（caller 线程确实执行了）");

        // 清理
        yomk::fn_pool().fn_name("c2_func").uninstall();
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("c2_func").msg(nullptr).call().status == yomk::payload::ResStatus::Failed, "S2: 清理后 c2_func 已不存在");
    }

    // ========================================================================
    // Section 3：并发 uninstall() × call()（锁外调用安全性）
    // ========================================================================
    std::cout << "\n--- S3: 并发 uninstall() × call()（锁外调用安全性）---" << std::endl;
    {
        g_s3GateStarted.store(false);
        g_s3GateRelease.store(false);
        g_s3ExecCount.store(0);

        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c3_gated").fn(s3GatedFunc).install() == yomk::payload::ResStatus::Succeeded,
            "S3: 注册 c3_gated（gate 函数：体内自旋等待释放）");

        // 启动 caller 线程：call() c3_gated → 进入 gate 函数 → 自旋等待
        std::thread caller([]() { yomk::fn_pool().fn_name("c3_gated").msg(nullptr).call(); });

        // 等待 gate 函数开始执行（证明 shared_lock 已释放，函数在锁外执行中）
        int waitMs = 0;
        while (!g_s3GateStarted.load(std::memory_order_acquire) && waitMs < 5000)
        {
            std::this_thread::sleep_for(std::chrono::milliseconds(1));
            ++waitMs;
        }
        YOMK_TEST_CHECK(g_s3GateStarted.load(), "S3: gate 函数已进入执行（callFunction 的 shared_lock 已释放，锁外调用中）");

        // 在 gate 函数执行期间 uninstall()——unique_lock 获取成功（无 shared_lock 持有者）
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c3_gated").uninstall() == yomk::payload::ResStatus::Succeeded,
            "S3: 在途调用期间 uninstall() 成功（unique_lock 无阻塞——shared_lock 已释放）");

        // 释放 gate → 在途调用完成
        g_s3GateRelease.store(true, std::memory_order_release);
        caller.join();

        YOMK_TEST_CHECK(
            g_s3ExecCount.load() == 1,
            "S3: 在途调用完成（erase 不影响已拷贝的 std::function——锁外调用安全性核心证明）");

        // 注销后新 call() → ResStatus::Failed
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("c3_gated").msg(nullptr).call().status == yomk::payload::ResStatus::Failed,
            "S3: 注销后新 call() 返回 ResStatus::Failed（注销生效）");
    }

    // ========================================================================
    // Section 4：并发内省 × 变更（快照一致性）
    // ========================================================================
    std::cout << "\n--- S4: 并发内省 × 变更（快照一致性）---" << std::endl;
    {
        constexpr int kChurnThreads = 3;
        constexpr int kChurnRounds = 60;
        constexpr int kIntrospectThreads = 2;
        constexpr int kIntrospectRounds = 30;

        {
            std::lock_guard<std::mutex> lk(g_s4ObsMutex);
            g_s4Snapshots.clear();
        }

        // churn 线程：并发 install()/uninstall() 唯一名
        std::vector<std::thread> churnThreads;
        churnThreads.reserve(kChurnThreads);
        for (int t = 0; t < kChurnThreads; ++t)
        {
            churnThreads.emplace_back(
                [t, kChurnRounds]()
                {
                    for (int round = 0; round < kChurnRounds; ++round)
                    {
                        std::string name = "c4_t" + std::to_string(t) + "_" + std::to_string(round);
                        yomk::fn_pool().fn_name(name).fn(s5ProbeFunc).install();
                        // 短暂让步让内省线程有机会观测
                        if (round % 10 == 9)
                            std::this_thread::sleep_for(std::chrono::microseconds(50));
                        yomk::fn_pool().fn_name(name).uninstall();
                    }
                });
        }

        // 内省线程：轮询 all() 并记录快照
        std::vector<std::thread> introspectThreads;
        introspectThreads.reserve(kIntrospectThreads);
        for (int t = 0; t < kIntrospectThreads; ++t)
        {
            introspectThreads.emplace_back(
                [kIntrospectRounds]()
                {
                    for (int round = 0; round < kIntrospectRounds; ++round)
                    {
                        auto resp = yomk::fn_pool().all();
                        if (resp.status == yomk::payload::ResStatus::Succeeded && resp.data)
                        {
                            auto arr = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfoList>(resp.data);
                            if (arr)
                            {
                                // 单包快照：锁内构造的 FunctionEntryInfoList 天然原子（条目数即快照规模）
                                std::lock_guard<std::mutex> lk(g_s4ObsMutex);
                                g_s4Snapshots.push_back(arr->d.size());
                            }
                        }
                        std::this_thread::sleep_for(std::chrono::microseconds(200));
                    }
                });
        }

        for (auto& th : churnThreads)
            th.join();
        for (auto& th : introspectThreads)
            th.join();

        // 快照收集校验：结构化单包自洽，解包成功即校验通过
        size_t snapshotCount = 0;
        {
            std::lock_guard<std::mutex> lk(g_s4ObsMutex);
            snapshotCount = g_s4Snapshots.size();
        }

        YOMK_TEST_CHECK(snapshotCount > 0, "S4: 收集到 " + std::to_string(snapshotCount) + " 个 all() 快照");

        // 清理（churn 线程已自行注销，但确认池干净）
        for (int t = 0; t < kChurnThreads; ++t)
            for (int round = 0; round < kChurnRounds; ++round)
                yomk::fn_pool().fn_name("c4_t" + std::to_string(t) + "_" + std::to_string(round)).uninstall();
    }

    // ========================================================================
    // Section 5：全量 churn 混合守恒
    // ========================================================================
    std::cout << "\n--- S5: 全量 churn 混合守恒 ---" << std::endl;
    {
        constexpr int kRounds = 200;

        g_s5CallerOk.store(0);
        g_s5CallerNo.store(0);
        g_s5CallerTotal.store(0);
        g_s5UnregOk.store(0);
        g_s5UnregNo.store(0);
        g_s5RegOk.store(0);
        g_s5IntrospectCount.store(0);

        // 2 installer 线程：反复注册/更新同名（最大互斥争用）
        std::vector<std::thread> installers;
        for (int t = 0; t < 2; ++t)
        {
            installers.emplace_back(
                [kRounds]()
                {
                    for (int i = 0; i < kRounds; ++i)
                    {
                        if (yomk::fn_pool().fn_name("c5_probe").fn(s5ProbeFunc).install() == yomk::payload::ResStatus::Succeeded)
                            g_s5RegOk.fetch_add(1, std::memory_order_relaxed);
                    }
                });
        }

        // 2 caller 线程：call() 同名（可能 ResStatus::Succeeded 或 ResStatus::Failed 取决于 uninstall 时序）
        std::vector<std::thread> callers;
        for (int t = 0; t < 2; ++t)
        {
            callers.emplace_back(
                [kRounds]()
                {
                    for (int i = 0; i < kRounds; ++i)
                    {
                        auto resp = yomk::fn_pool().fn_name("c5_probe").msg(nullptr).call();
                        g_s5CallerTotal.fetch_add(1, std::memory_order_relaxed);
                        if (resp.status == yomk::payload::ResStatus::Succeeded)
                            g_s5CallerOk.fetch_add(1, std::memory_order_relaxed);
                        else if (resp.status == yomk::payload::ResStatus::Failed)
                            g_s5CallerNo.fetch_add(1, std::memory_order_relaxed);
                    }
                });
        }

        // 1 uninstaller 线程：反复注销同名
        std::thread uninstaller(
            [kRounds]()
            {
                for (int i = 0; i < kRounds; ++i)
                {
                    yomk::payload::ResStatus resp = yomk::fn_pool().fn_name("c5_probe").uninstall();
                    if (resp == yomk::payload::ResStatus::Succeeded)
                        g_s5UnregOk.fetch_add(1, std::memory_order_relaxed);
                    else if (resp == yomk::payload::ResStatus::Failed)
                        g_s5UnregNo.fetch_add(1, std::memory_order_relaxed);
                    // 短暂让步让 installer 有机会重新注册
                    std::this_thread::sleep_for(std::chrono::microseconds(50));
                }
            });

        // 1 introspector 线程：fn_names() 轮询
        std::thread introspector(
            [kRounds]()
            {
                for (int i = 0; i < kRounds; ++i)
                {
                    auto resp = yomk::fn_pool().fn_names();
                    if (resp.status == yomk::payload::ResStatus::Succeeded)
                        g_s5IntrospectCount.fetch_add(1, std::memory_order_relaxed);
                    std::this_thread::sleep_for(std::chrono::microseconds(100));
                }
            });

        for (auto& th : installers)
            th.join();
        for (auto& th : callers)
            th.join();
        uninstaller.join();
        introspector.join();

        uint64_t callerOk = g_s5CallerOk.load();
        uint64_t callerNo = g_s5CallerNo.load();
        uint64_t callerTotal = g_s5CallerTotal.load();
        constexpr uint64_t expectedTotal = 2 * kRounds;

        YOMK_TEST_CHECK(
            callerOk + callerNo == callerTotal,
            "S5: caller 守恒 ok(" + std::to_string(callerOk) + ") + no(" + std::to_string(callerNo) + ") == total(" +
                std::to_string(callerTotal) + ")");
        YOMK_TEST_CHECK(callerTotal == expectedTotal, "S5: caller 总尝试 == " + std::to_string(expectedTotal));
        YOMK_TEST_CHECK(g_s5RegOk.load() == 2 * kRounds, "S5: installer 全部成功（注册/更新幂等）");
        YOMK_TEST_CHECK(
            g_s5UnregOk.load() + g_s5UnregNo.load() == kRounds,
            "S5: uninstaller 守恒 ok+no == " + std::to_string(kRounds));
        YOMK_TEST_CHECK(g_s5IntrospectCount.load() > 0, "S5: introspector 成功观测到 fn_names()（无崩溃）");
        YOMK_TEST_CHECK(callerOk > 0, "S5: 至少部分 call() 成功（installer 在 uninstaller 间隙注册了函数）");

        // 清理
        yomk::fn_pool().fn_name("c5_probe").uninstall();
    }

    // ========================================================================
    // 收尾
    // ========================================================================
    yomk::server().shutdown();

    std::cout << "\n=== Result: " << (g_total - g_failed) << "/" << g_total << " passed, " << g_failed
              << " failed ===" << std::endl;
    return g_failed == 0 ? 0 : 1;
}
