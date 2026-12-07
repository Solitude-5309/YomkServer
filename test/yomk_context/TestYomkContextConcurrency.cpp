// YomkContext 多线程并发功能测试与 10 万级压力测试
//
// 覆盖内容：
// 1. 并发 get/set 共享键（m_contextsMutex 读写锁竞争）
// 2. 并发 create/destroy 独立键（map 结构变更）
// 3. 并发 setMonitor 同键（修复验证：写 monitors 须 unique_lock，否则 push_back 竞争损坏）
// 4. 并发 setChecker × keyInfo 同键（修复验证：写 checker 与读 checker/monitors 的读写竞争）
// 5. 并发 set 触发 checker（checker 在 unique_lock 内串行调用）
// 6. 并发 set 触发 sync + async monitor（同步计数确定、异步单线程池计数确定）
// 7. 同步 monitor 重入安全（monitor 在锁外执行，内层 ContextOpts API 不死锁）
// 8. N7 压力：8 线程 × 12500 ≈ 10 万级混合 ContextOpts 操作无崩溃/无挂起
// 9. 写后原句柄并发改写 × 持续读：读到的一直是入库 clone 快照（值语义隔离）
//
// 说明：yomk::server().async_thread(1).init() 拉起单例 /YomkContext，全程经 yomk::ctx() 域链式 op多线程并发路由（真实 API 路径）；
// 各 section 用独立 key 前缀，末尾 yomk::server().shutdown()（call_once 约束，shutdown 后不可再初始化）；
// 书面豁免：重入 checker（checker 内调用 ContextOpts API）自死锁，属设计约束（checker 在 unique_lock 内执行），不构造该用例
//
// 风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）

#include <atomic>
#include <chrono>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "yomk/ctx/YomkContextApi.h"

using yomk::payload::CheckStatus;

static int g_failed = 0;

#define YOMK_TEST_CHECK(cond, msg)                                                          \
    do                                                                            \
    {                                                                             \
        if (!(cond))                                                              \
        {                                                                         \
            std::cout << "[FAIL] [line " << __LINE__ << "] " << msg << std::endl; \
            ++g_failed;                                                           \
        }                                                                         \
        else                                                                      \
        {                                                                         \
            std::cout << "[ OK ] [line " << __LINE__ << "] " << msg << std::endl; \
        }                                                                         \
    } while (0)

// ---- 文件级观测变量（每节首重置） ----
static std::atomic<int> g_syncMon{0};       // 同步 monitor 调用次数
static std::atomic<int> g_asyncMon{0};      // 异步 monitor 调用次数
static std::atomic<int> g_checkerCalls{0};  // checker 调用次数
static std::atomic<int> g_reentrantOk{0};   // monitor 内重入 ContextOpts API 成功次数
static std::atomic<int> g_illegal{0};       // 非法响应计数（压力段）

static void resetGlobals()
{
    g_syncMon.store(0);
    g_asyncMon.store(0);
    g_checkerCalls.store(0);
    g_reentrantOk.store(0);
    g_illegal.store(0);
}

// 轮询等待谓词成立，超时打印并返回是否达标
static bool waitFor(std::function<bool()> pred, int timeoutMs, const std::string& desc)
{
    for (int i = 0; i < timeoutMs / 10; ++i)
    {
        if (pred())
            return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    std::cout << "[TIMEOUT] " << desc << " (timeout " << timeoutMs << " ms)" << std::endl;
    return pred();
}

int main()
{
    yomk::server().async_thread(1).init();
    auto server = yomk::server().instance();
    YOMK_TEST_CHECK(server != nullptr, "yomk::server().init() 返回非空服务器");

    // ============ Section 1: 并发 get/set 共享键（读写锁竞争）============
    std::cout << "===== 1. 并发 get/set 共享键 =====" << std::endl;
    {
        resetGlobals();
        auto cr = yomk::ctx().key("conc_rw").value(yomk::msgs::String::shared(std::string("v_init"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "1.1 创建 conc_rw 成功");

        const int T = 8, K = 500;
        std::atomic<int> okGet{0}, okSet{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&, t]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        if (i % 2 == 0)
                        {
                            auto v = yomk::ctx().key("conc_rw").msg<yomk::msgs::String>().with_default(yomk::msgs::String::shared(std::string(""))).get();
                            // conc_rw 始终存在且值为非空 String，命中 ResStatus::Succeeded 路径返回非空值
                            if (v && !v->d.empty())
                                ++okGet;
                            else
                                ++g_illegal;
                        }
                        else
                        {
                            auto r = yomk::ctx().key("conc_rw").value(yomk::msgs::String::shared(std::string("v") + std::to_string(t) + "_" + std::to_string(i))).set();
                            if (r == yomk::payload::ResStatus::Succeeded)
                                ++okSet;
                            else
                                ++g_illegal;
                        }
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        int expectEach = T * (K / 2);
        YOMK_TEST_CHECK(okGet.load() == expectEach, "1.2 并发 get 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(okSet.load() == expectEach, "1.3 并发 set 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "1.4 无非法响应");
    }

    // ============ Section 2: 并发 create/destroy 独立键（map 结构变更）============
    std::cout << "===== 2. 并发 create/destroy 独立键 =====" << std::endl;
    {
        resetGlobals();
        const int T = 8, K = 200;
        std::atomic<int> okCreate{0}, okDestroy{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&, t]
                {
                    std::string key = "conc_cd_" + std::to_string(t);
                    for (int i = 0; i < K; ++i)
                    {
                        auto c = yomk::ctx().key(key).value(yomk::msgs::String::shared(std::string("x"))).create();
                        if (c == yomk::payload::ResStatus::Succeeded)
                            ++okCreate;
                        else
                            ++g_illegal;
                        auto d = yomk::ctx().key(key).destroy();
                        if (d == yomk::payload::ResStatus::Succeeded)
                            ++okDestroy;
                        else
                            ++g_illegal;
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okCreate.load() == T * K, "2.1 并发 create 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(okDestroy.load() == T * K, "2.2 并发 destroy 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "2.3 无非法响应");

        // 各专属键最终均已销毁（无泄漏）
        bool allGone = true;
        for (int t = 0; t < T; ++t)
        {
            auto r = yomk::ctx().key("conc_cd_" + std::to_string(t)).info();
            if (r.status != yomk::payload::ResStatus::Failed)
                allGone = false;
        }
        YOMK_TEST_CHECK(allGone, "2.4 独立键全部销毁，keys 无残留");
    }

    // ============ Section 3: 并发 setMonitor 同键（修复验证）============
    std::cout << "===== 3. 并发 setMonitor 同键 =====" << std::endl;
    {
        resetGlobals();
        auto cr = yomk::ctx().key("conc_mon").value(yomk::msgs::String::shared(std::string("m0"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "3.1 创建 conc_mon 成功");
        yomk::ctx().monitor().enable();

        const int T = 8, K = 100;  // 共 T*K 个同步 monitor 并发 push_back
        std::atomic<int> okMon{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        auto r = yomk::ctx().key("conc_mon").monitor_fn([](const yomk::payload::ContextOpts&) { ++g_syncMon; }).queued(/*queued=*/false).apply();
                        if (r == yomk::payload::ResStatus::Succeeded)
                            ++okMon;
                        else
                            ++g_illegal;
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okMon.load() == T * K, "3.2 并发 setMonitor 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "3.3 无非法响应");

        // 单次 set 触发全部已注册 monitor：计数 == 注册次数，证明并发 push_back 无丢失/损坏
        g_syncMon.store(0);
        auto sr = yomk::ctx().key("conc_mon").value(yomk::msgs::String::shared(std::string("m1"))).set();
        YOMK_TEST_CHECK(sr == yomk::payload::ResStatus::Succeeded, "3.4 触发 set 返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_syncMon.load() == T * K, "3.5 并发注册的 monitor 全部落地（计数 == 注册次数）");
        yomk::ctx().monitor().disable();
    }

    // ============ Section 4: 并发 setChecker × keyInfo 同键（修复验证读写竞争）============
    std::cout << "===== 4. 并发 setChecker × keyInfo 同键 =====" << std::endl;
    {
        resetGlobals();
        auto cr = yomk::ctx().key("conc_ck").value(yomk::msgs::String::shared(std::string("c0"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "4.1 创建 conc_ck 成功");

        const int T = 16, K = 100;  // 半数写 checker、半数读 keyInfo
        std::atomic<int> okWriter{0}, okReader{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            bool writer = (t % 2 == 0);
            workers.emplace_back(
                [&, writer]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        if (writer)
                        {
                            auto r = yomk::ctx().key("conc_ck").checker_fn([](const yomk::payload::ContextOpts&) { return CheckStatus::Accept; }).apply();
                            if (r == yomk::payload::ResStatus::Succeeded)
                                ++okWriter;
                            else
                                ++g_illegal;
                        }
                        else
                        {
                            auto r = yomk::ctx().key("conc_ck").info();
                            if (r.status == yomk::payload::ResStatus::Succeeded)
                                ++okReader;
                            else
                                ++g_illegal;
                        }
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okWriter.load() == (T / 2) * K, "4.2 并发 setChecker 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(okReader.load() == (T / 2) * K, "4.3 并发 keyInfo 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "4.4 读写并发无非法响应、无崩溃");

        // 并发注册后 checker 仍有效：开启 checker 后单次 set 调用 checker 一次
        yomk::ctx().checker().enable();
        g_checkerCalls.store(0);
        yomk::ctx().key("conc_ck").checker_fn([](const yomk::payload::ContextOpts&)
            {
                ++g_checkerCalls;
                return CheckStatus::Accept;
            }).apply();
        auto sr = yomk::ctx().key("conc_ck").value(yomk::msgs::String::shared(std::string("c1"))).set();
        YOMK_TEST_CHECK(sr == yomk::payload::ResStatus::Succeeded, "4.5 并发注册后 set 仍 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_checkerCalls.load() == 1, "4.6 checker 有效并被调用 1 次");
        yomk::ctx().checker().disable();
    }

    // ============ Section 5: 并发 set 触发 checker ============
    std::cout << "===== 5. 并发 set 触发 checker =====" << std::endl;
    {
        resetGlobals();
        auto cr = yomk::ctx().key("conc_setck").value(yomk::msgs::String::shared(std::string("s0"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "5.1 创建 conc_setck 成功");
        yomk::ctx().key("conc_setck").checker_fn([](const yomk::payload::ContextOpts&)
            {
                ++g_checkerCalls;
                return CheckStatus::Accept;
            }).apply();
        yomk::ctx().checker().enable();

        const int T = 8, K = 200;
        std::atomic<int> okSet{0};
        g_checkerCalls.store(0);
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        auto r =
                            yomk::ctx().key("conc_setck").value(yomk::msgs::String::shared(std::string("s") + std::to_string(i))).set();
                        if (r == yomk::payload::ResStatus::Succeeded)
                            ++okSet;
                        else
                            ++g_illegal;
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okSet.load() == T * K, "5.2 并发 set 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_checkerCalls.load() == T * K, "5.3 checker 调用次数 == set 次数（unique_lock 内串行）");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "5.4 无非法响应");
        yomk::ctx().checker().disable();
    }

    // ============ Section 6: 并发 set 触发 sync + async monitor ============
    std::cout << "===== 6. 并发 set 触发 sync+async monitor =====" << std::endl;
    {
        resetGlobals();
        auto cr = yomk::ctx().key("conc_setmon").value(yomk::msgs::String::shared(std::string("n0"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "6.1 创建 conc_setmon 成功");
        yomk::ctx().key("conc_setmon").monitor_fn([](const yomk::payload::ContextOpts&) { ++g_syncMon; }).queued(/*queued=*/false).apply();
        yomk::ctx().key("conc_setmon").monitor_fn([](const yomk::payload::ContextOpts&) { ++g_asyncMon; }).queued(/*queued=*/true).apply();
        yomk::ctx().monitor().enable();

        const int T = 8, K = 200;
        std::atomic<int> okSet{0};
        g_syncMon.store(0);
        g_asyncMon.store(0);
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        auto r =
                            yomk::ctx().key("conc_setmon").value(yomk::msgs::String::shared(std::string("n") + std::to_string(i))).set();
                        if (r == yomk::payload::ResStatus::Succeeded)
                            ++okSet;
                        else
                            ++g_illegal;
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okSet.load() == T * K, "6.2 并发 set 全部 ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_syncMon.load() == T * K, "6.3 同步 monitor 计数 == set 次数");
        bool asyncOk = waitFor([&] { return g_asyncMon.load() == T * K; }, 10000, "async monitor count");
        YOMK_TEST_CHECK(asyncOk, "6.4 异步 monitor 计数 == set 次数（单线程池排空）");
        YOMK_TEST_CHECK(g_illegal.load() == 0, "6.5 无非法响应");
        yomk::ctx().monitor().disable();
    }

    // ============ Section 7: 同步 monitor 重入安全（锁外执行正面验证）============
    std::cout << "===== 7. 同步 monitor 重入安全 =====" << std::endl;
    {
        resetGlobals();
        auto cra = yomk::ctx().key("conc_a").value(yomk::msgs::String::shared(std::string("a0"))).create();
        auto crb = yomk::ctx().key("conc_b").value(yomk::msgs::String::shared(std::string("b0"))).create();
        YOMK_TEST_CHECK(cra == yomk::payload::ResStatus::Succeeded && crb == yomk::payload::ResStatus::Succeeded, "7.1 创建 conc_a/conc_b 成功");

        // conc_a 的同步 monitor 内重入 ContextOpts API（读 conc_b）：set 已在锁外执行 monitor，不应死锁
        yomk::ctx().key("conc_a").monitor_fn([](const yomk::payload::ContextOpts&)
            {
                auto r = yomk::ctx().key("conc_b").info();
                if (r.status == yomk::payload::ResStatus::Succeeded)
                    ++g_reentrantOk;
            }).apply();
        yomk::ctx().monitor().enable();

        g_reentrantOk.store(0);
        auto sr = yomk::ctx().key("conc_a").value(yomk::msgs::String::shared(std::string("a1"))).set();
        YOMK_TEST_CHECK(sr == yomk::payload::ResStatus::Succeeded, "7.2 set(conc_a) 返回 ResStatus::Succeeded（monitor 重入未死锁）");
        YOMK_TEST_CHECK(g_reentrantOk.load() == 1, "7.3 monitor 内重入 INFO_KEY(conc_b) 成功 1 次");
        yomk::ctx().monitor().disable();
    }

    // ============ Section 8: N7 压力（8 线程 × 12500 ≈ 10 万级混合操作）============
    std::cout << "===== 8. N7 压力（≈10 万级混合操作） =====" << std::endl;
    {
        resetGlobals();
        const int M = 64;  // 预建 keyspace 大小
        for (int n = 0; n < M; ++n)
        {
            auto cr = yomk::ctx().key("stress_" + std::to_string(n)).value(yomk::msgs::String::shared(std::string("init") + std::to_string(n))).create();
            if (cr != yomk::payload::ResStatus::Succeeded)
                ++g_illegal;
        }
        YOMK_TEST_CHECK(g_illegal.load() == 0, "8.1 预建 keyspace 成功");

        // 压力段关闭 checker/monitor：避免单线程监控池积压，聚焦锁并发与 map 一致性
        yomk::ctx().checker().disable();
        yomk::ctx().monitor().disable();

        const int T = 8, K = 12500;  // T*K = 100000 ≈ 10 万级
        std::atomic<int> okOps{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < T; ++t)
        {
            workers.emplace_back(
                [&, t]
                {
                    for (int i = 0; i < K; ++i)
                    {
                        std::string key = "stress_" + std::to_string(i % M);
                        int op = i % 8;
                        switch (op)
                        {
                            case 0:
                            {
                                auto v = yomk::ctx().key(key).msg<yomk::msgs::String>().with_default(yomk::msgs::String::shared(std::string(""))).get();
                                if (v && !v->d.empty())
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 1:
                            {
                                auto r = yomk::ctx().key(key).value(yomk::msgs::String::shared(std::string("sv"))).set();
                                if (r == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 2:
                            {
                                auto r = yomk::ctx().keys();
                                if (r.status == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 3:
                            {
                                auto r = yomk::ctx().key(key).info();
                                if (r.status == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 4:
                            {
                                auto r = yomk::ctx().all();
                                if (r.status == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 5:
                            {
                                auto r = yomk::ctx().key(key).checker_fn([](const yomk::payload::ContextOpts&) { return CheckStatus::Accept; }).apply();
                                if (r == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            case 6:
                            {
                                auto r = yomk::ctx().key(key).monitor_fn([](const yomk::payload::ContextOpts&) {}).apply();
                                if (r == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                            default:
                            {
                                std::string tk = "stress_tmp_" + std::to_string(t);
                                auto c = yomk::ctx().key(tk).value(yomk::msgs::String::shared(std::string("tmp"))).create();
                                auto d = yomk::ctx().key(tk).destroy();
                                if (c == yomk::payload::ResStatus::Succeeded && d == yomk::payload::ResStatus::Succeeded)
                                    ++okOps;
                                else
                                    ++g_illegal;
                                break;
                            }
                        }
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(g_illegal.load() == 0, "8.2 10 万级混合操作无非法响应");
        YOMK_TEST_CHECK(okOps.load() == T * K, "8.3 全部操作成功计数守恒");

        // 最终一致性：keyspace 仍存在、临时键已销毁
        bool keyspaceOk = (yomk::ctx().key("stress_0").info().status == yomk::payload::ResStatus::Succeeded) &&
                          (yomk::ctx().key("stress_" + std::to_string(M - 1)).info().status == yomk::payload::ResStatus::Succeeded);
        YOMK_TEST_CHECK(keyspaceOk, "8.4 压力后 keyspace 仍存在");
        bool tmpGone = true;
        for (int t = 0; t < T; ++t)
        {
            if (yomk::ctx().key("stress_tmp_" + std::to_string(t)).info().status != yomk::payload::ResStatus::Failed)
                tmpGone = false;
        }
        YOMK_TEST_CHECK(tmpGone, "8.5 压力后临时键全部销毁");
    }

    // ============ Section 9: 写后原句柄并发改写 × 持续读（clone 隔离）============
    std::cout << "===== 9. 写后并发改写原句柄 × 持续读 =====" << std::endl;
    {
        auto cr = yomk::ctx().key("conc_snap").value(yomk::msgs::String::shared(std::string("stable"))).create();
        YOMK_TEST_CHECK(cr == yomk::payload::ResStatus::Succeeded, "9.1 创建 conc_snap 成功");

        // 写入方句柄：提交后继续被持有，并在读线程读取的同时持续改写
        auto handle = yomk::msgs::String::shared(std::string("stable"));
        YOMK_TEST_CHECK(yomk::ctx().key("conc_snap").value(handle).set() == yomk::payload::ResStatus::Succeeded,
              "9.2 set(conc_snap) 返回 ResStatus::Succeeded");

        std::atomic<bool> stop{false};
        std::atomic<int> dirtyReads{0};
        std::atomic<int> readCount{0};
        std::thread mutator(
            [&handle, &stop]()
            {
                int i = 0;
                while (!stop.load())
                {
                    handle->d = "mutated-" + std::to_string(i++);
                }
            });
        std::vector<std::thread> readers;
        for (int t = 0; t < 4; ++t)
        {
            readers.emplace_back(
                [&dirtyReads, &readCount, &stop]()
                {
                    while (!stop.load())
                    {
                        auto v = yomk::ctx().key("conc_snap").msg<yomk::msgs::String>().get();
                        if (!v || v->d != "stable")
                        {
                            ++dirtyReads;
                        }
                        ++readCount;
                    }
                });
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        stop.store(true);
        mutator.join();
        for (auto& r : readers)
        {
            r.join();
        }

        YOMK_TEST_CHECK(readCount.load() > 0, "9.3 读线程完成若干次读取");
        YOMK_TEST_CHECK(dirtyReads.load() == 0, "9.4 原句柄并发改写期间读到的一直是入库快照（clone 隔离）");
        YOMK_TEST_CHECK(yomk::ctx().key("conc_snap").destroy() == yomk::payload::ResStatus::Succeeded, "9.5 清理 conc_snap");
    }

    yomk::server().shutdown();

    if (g_failed == 0)
    {
        std::cout << "TestYomkContextConcurrency all check passed." << std::endl;
        return 0;
    }
    else
    {
        std::cout << "TestYomkContextConcurrency FAILED (" << g_failed << " checks failed)." << std::endl;
        return 1;
    }
}
