// 多线程并发功能测试与 10 万级持续压测
//
// 覆盖内容：
// 1. 并发同步 request 守恒（服务表/函数表 shared_mutex 读锁 + 副本保活）
// 2. 并发 asyncRequest 不丢不重（请求池 + 服务表并发）
// 3. request × add/del 并发：返回值合法集合内、无崩溃无悬垂
// 4. request × installFunc 覆盖安装并发：function 副本原子替换无撕裂
// 5. shutdown × 在途异步并发：排空完成后回调数稳定、shutdown 后投递全拒
// 6. 删除即停并发形态：delService 后弱绑定回调立即丢弃、在途函数体收尾后停止
// 7. N7 持续压测：8 线程 × 12500 次 ≈ 10 万级混合操作跨两个 server 实例
//
// 说明：类级并发测试不触 yomk::server().init()（与 TestYomkShutdownSeq 同结论），单可执行文件多实例完成；
// 时序敏感用例设有限等待窗口与守护上限，失败形态为断言非挂起；零源码变更
//
// 风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）

#include <algorithm>
#include <atomic>
#include <chrono>
#include <functional>
#include <iostream>
#include <memory>
#include <string>
#include <thread>
#include <vector>

#include "yomk/server/YomkServerApi.h"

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
static std::atomic<int> g_hit{0};                         // 用户函数体真实执行计数
static std::atomic<int> g_fired{0};                       // 异步回调到达计数
static std::atomic<int> g_rejected{0};                    // 删除后弱绑定丢弃回调计数
static std::atomic<int> g_illegal{0};                     // 非法返回值计数
static std::atomic<int> g_posted{0};                      // 异步投递调用计数
static std::function<yomk::payload::Response(YomkConstMsgPtr)> g_weakCb;  // 服务 init 时存下的弱绑定回调

static void resetGlobals()
{
    g_hit.store(0);
    g_fired.store(0);
    g_rejected.store(0);
    g_illegal.store(0);
    g_posted.store(0);
    g_weakCb = nullptr;
}

static bool waitFor(std::function<bool()> pred, int timeoutMs, const std::string& desc)
{
    for (int i = 0; i < timeoutMs / 10; ++i)
    {
        if (pred())
            return true;
        std::this_thread::sleep_for(std::chrono::milliseconds(10));
    }
    std::cout << "[TIMEOUT] " << desc << " (timeout " << timeoutMs << " ms)" << std::endl;
    return false;
}

// 并发演示服务：/ping 固定响应、/echo String 回显；init 存下弱绑定回调
class ConcSrv : public YomkService
{
public:
    explicit ConcSrv(YomkServer* server = nullptr) : YomkService(server) {}

    // 白盒再暴露：4.2 并发覆盖段经实例指针反复重装 /echo（被测语义即 installFunc 并发替换），
    // 断言与竞态场景零变化
    using YomkService::installFunc;
    using YomkService::weakFunc;

    int init() override
    {
        installFunc("/ping", &ConcSrv::ping);
        installFunc("/echo", &ConcSrv::echo, yomk::msgs::String::kTypeName);
        g_weakCb = weakFunc(&ConcSrv::ping);
        return 0;
    }

    yomk::payload::Response ping(YomkConstMsgPtr)
    {
        ++g_hit;
        return {yomk::payload::ResStatus::Succeeded, "pong"};
    }

    yomk::payload::Response echo(YomkConstMsgPtr msg)
    {
        ++g_hit;
        auto sp = yomk::msgs::unpack<yomk::msgs::String>(msg);
        if (!sp)
        {
            return {yomk::payload::ResStatus::Failed, sp.error()};
        }
        return {yomk::payload::ResStatus::Succeeded, sp->d};
    }
};

static int registerConcSrv(std::shared_ptr<YomkServer> server, const std::string& name)
{
    ConcSrv* srv = new ConcSrv(server.get());
    srv->name(name);
    return server->addService(srv);
}

static bool isExpectedNoResponse(const yomk::payload::Response& r)
{
    if (r.status != yomk::payload::ResStatus::Failed)
        return false;
    // 并发注册窗口：YomkServer::addService 先入表后 init，request 可能在函数安装前命中服务，
    // 返回 function not found；这是框架设计窗口（非崩溃/悬垂缺陷），纳入可接受集合
    return r.msg.find("service not found") != std::string::npos ||
           r.msg.find("function not found") != std::string::npos ||
           r.msg.find("deleted or unregistered") != std::string::npos;
}

int main()
{
    std::cout << "===== 1. 并发同步 request（读写锁 + 副本保活基线） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server, "/PingSrv") == 0, "1.1 register /PingSrv");

        const int kThreads = 8;
        const int kPerThread = 500;
        std::atomic<int> okCount{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < kThreads; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    for (int i = 0; i < kPerThread; ++i)
                    {
                        if (i % 2 == 0)
                        {
                            auto r = server->request("/PingSrv/ping");
                            if (r.status == yomk::payload::ResStatus::Succeeded && r.msg == "pong")
                                ++okCount;
                        }
                        else
                        {
                            auto r = server->request("/PingSrv/echo", yomk::msgs::String::shared("x"));
                            if (r.status == yomk::payload::ResStatus::Succeeded && r.msg == "x")
                                ++okCount;
                        }
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(okCount.load() == kThreads * kPerThread, "1.2 concurrent sync request all ResStatus::Succeeded");
        YOMK_TEST_CHECK(g_hit.load() == kThreads * kPerThread, "1.3 hit count equals total requests");
        server->shutdown();
    }

    std::cout << "===== 2. 并发 asyncRequest（请求池不丢不重） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server, "/AsyncSrv") == 0, "2.1 register /AsyncSrv");

        const int kThreads = 8;
        const int kPerThread = 125;
        std::vector<std::thread> workers;
        for (int t = 0; t < kThreads; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    for (int i = 0; i < kPerThread; ++i)
                    {
                        server->asyncRequest(
                            "/AsyncSrv/echo",
                            yomk::msgs::String::shared("a"),
                            [](yomk::payload::Response r)
                            {
                                if (r.status == yomk::payload::ResStatus::Succeeded)
                                    ++g_fired;
                            });
                    }
                });
        }
        for (auto& th : workers)
            th.join();

        bool ok = waitFor([&] { return g_fired.load() == kThreads * kPerThread; }, 5000, "async callbacks all fired");
        YOMK_TEST_CHECK(ok, "2.2 all async callbacks fired after join (no loss/dup)");
        server->shutdown();
    }

    std::cout << "===== 3. request × add/del 并发（服务表读写锁） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server, "/PingSrv") == 0, "3.1 register /PingSrv");

        const int kReqThreads = 8;
        std::atomic<int> okCount{0};
        std::atomic<bool> stop{false};
        std::vector<std::thread> workers;
        for (int t = 0; t < kReqThreads; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    while (!stop.load())
                    {
                        auto r = server->request("/PingSrv/ping");
                        if (r.status == yomk::payload::ResStatus::Succeeded)
                            ++okCount;
                        else if (!isExpectedNoResponse(r))
                            ++g_illegal;
                        std::this_thread::sleep_for(std::chrono::microseconds(100));
                    }
                });
        }

        for (int round = 0; round < 20; ++round)
        {
            server->delService("/PingSrv");
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
            registerConcSrv(server, "/PingSrv");
            std::this_thread::sleep_for(std::chrono::milliseconds(10));
        }
        stop.store(true);
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(g_illegal.load() == 0, "3.2 no illegal responses during add/del concurrency");
        YOMK_TEST_CHECK(okCount.load() > 0, "3.3 alive window served requests");
        server->shutdown();
    }

    std::cout << "===== 4. request × installFunc 覆盖安装并发（函数表读写锁） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        ConcSrv* echoSrv = new ConcSrv(server.get());
        echoSrv->name("/EchoSrv");
        YOMK_TEST_CHECK(server->addService(echoSrv) == 0, "4.1 register /EchoSrv");

        const int kReqThreads = 8;
        std::atomic<int> okCount{0};
        std::atomic<bool> stop{false};
        std::atomic<int> entered{0};
        std::vector<std::thread> workers;
        for (int t = 0; t < kReqThreads; ++t)
        {
            workers.emplace_back(
                [&]
                {
                    ++entered;
                    while (!stop.load())
                    {
                        auto r = server->request("/EchoSrv/echo", yomk::msgs::String::shared("loop"));
                        if (r.status == yomk::payload::ResStatus::Succeeded && r.msg == "loop")
                            ++okCount;
                        else
                            ++g_illegal;
                        std::this_thread::sleep_for(std::chrono::microseconds(100));
                    }
                });
        }
        // 等待全部请求线程进入循环后再开安装风暴: 200 轮 × 2 次覆盖安装全程仅约 1ms
        // （日志实测 400 条 WARN 同毫秒），主线程可能跑赢线程首次调度，worker 零参与
        // 会使 4.3 误报（4.2 与 4.3 同时为零即其指纹；5/6/7 节均有 pacing 不需此 barrier）
        while (entered.load() < kReqThreads)
            std::this_thread::sleep_for(std::chrono::milliseconds(1));

        for (int round = 0; round < 200; ++round)
        {
            echoSrv->installFunc(
                "/echo", echoSrv->weakFunc(std::bind(&ConcSrv::echo, echoSrv, std::placeholders::_1)), yomk::msgs::String::kTypeName);
            echoSrv->installFunc("/echo", echoSrv->weakFunc(std::bind(&ConcSrv::echo, echoSrv, std::placeholders::_1)));
        }
        stop.store(true);
        for (auto& th : workers)
            th.join();

        YOMK_TEST_CHECK(g_illegal.load() == 0, "4.2 no illegal responses during installFunc concurrency");
        YOMK_TEST_CHECK(okCount.load() > 0, "4.3 request survived concurrent overwrite install");
        server->shutdown();
    }

    std::cout << "===== 5. shutdown × 在途异步并发（真并发交错） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server, "/ShutdownAsyncSrv") == 0, "5.1 register /ShutdownAsyncSrv");

        g_posted.store(0);
        g_fired.store(0);
        std::atomic<bool> shutdownDone{false};
        std::thread poster(
            [&]
            {
                while (!shutdownDone.load())
                {
                    server->asyncRequest(
                        "/ShutdownAsyncSrv/echo",
                        yomk::msgs::String::shared("s"),
                        [](yomk::payload::Response r)
                        {
                            if (r.status == yomk::payload::ResStatus::Succeeded)
                                ++g_fired;
                        });
                    ++g_posted;
                    std::this_thread::sleep_for(std::chrono::milliseconds(1));
                }
            });

        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        server->shutdown();
        shutdownDone.store(true);
        poster.join();

        int last = g_fired.load();
        bool stable = waitFor(
            [&]
            {
                int cur = g_fired.load();
                if (cur == last)
                    return true;
                last = cur;
                return false;
            },
            5000,
            "async fired stable after shutdown");
        YOMK_TEST_CHECK(stable, "5.2 async callbacks stable after shutdown (drain complete)");
        YOMK_TEST_CHECK(g_fired.load() <= g_posted.load(), "5.3 no duplicate async execution");

        int before = g_fired.load();
        for (int i = 0; i < 100; ++i)
        {
            server->asyncRequest(
                "/ShutdownAsyncSrv/echo",
                yomk::msgs::String::shared("s"),
                [](yomk::payload::Response r)
                {
                    if (r.status == yomk::payload::ResStatus::Succeeded)
                        ++g_fired;
                });
        }
        std::this_thread::sleep_for(std::chrono::milliseconds(200));
        YOMK_TEST_CHECK(g_fired.load() == before, "5.4 post-shutdown async requests rejected");
    }

    std::cout << "===== 6. 删除即停并发形态（弱绑定判活） =====" << std::endl;
    {
        resetGlobals();
        auto server = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server, "/StopSrv") == 0, "6.1 register /StopSrv");
        YOMK_TEST_CHECK(g_weakCb != nullptr, "6.2 weak callback installed in init");

        g_posted.store(0);
        g_fired.store(0);
        g_rejected.store(0);
        g_hit.store(0);
        std::atomic<bool> afterDel{false};
        std::thread worker(
            [&]
            {
                while (!afterDel.load())
                {
                    yomk::payload::Response r = g_weakCb(nullptr);
                    if (r.status == yomk::payload::ResStatus::Succeeded && r.msg == "pong")
                        ++g_fired;
                    else if (
                        r.status == yomk::payload::ResStatus::Failed && r.msg.find("deleted or unregistered") != std::string::npos)
                        ++g_rejected;
                    ++g_posted;
                    std::this_thread::sleep_for(std::chrono::milliseconds(1));
                }
            });

        std::this_thread::sleep_for(std::chrono::milliseconds(100));
        server->delService("/StopSrv");
        // 给 worker 留约 500ms 窗口观测删除后的丢弃回调
        for (int i = 0; i < 100 && g_rejected.load() == 0; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(5));
        afterDel.store(true);
        worker.join();

        int lastHit = g_hit.load();
        bool stable = waitFor(
            [&]
            {
                int cur = g_hit.load();
                if (cur == lastHit)
                    return true;
                lastHit = cur;
                return false;
            },
            5000,
            "user hit count stable after delService");
        YOMK_TEST_CHECK(stable, "6.3 user function hit count stable after del (in-flight finished)");
        YOMK_TEST_CHECK(g_rejected.load() > 0, "6.4 post-del weak callbacks discarded with contract message");
        server->shutdown();
    }

    std::cout << "===== 7. N7 持续压测（8 线程 × 12500 ≈ 10 万级混合操作） =====" << std::endl;
    {
        resetGlobals();
        auto server1 = YomkServer::create(4);
        auto server2 = YomkServer::create(4);
        YOMK_TEST_CHECK(registerConcSrv(server1, "/StressSrv") == 0, "7.1 register server1 /StressSrv");
        YOMK_TEST_CHECK(registerConcSrv(server2, "/StressSrv") == 0, "7.2 register server2 /StressSrv");

        std::atomic<int> posted1{0}, posted2{0}, fired1{0}, fired2{0}, ok1{0}, ok2{0};
        std::atomic<bool> shutdown2Done{false};
        const int kThreadsPerServer = 4;
        const int kOpsPerThread = 12500;

        auto worker = [&](std::shared_ptr<YomkServer> server,
                          std::atomic<int>* posted,
                          std::atomic<int>* fired,
                          std::atomic<int>* ok)
        {
            for (int i = 0; i < kOpsPerThread; ++i)
            {
                int mod = i % 3;
                if (mod == 0)
                {
                    auto r = server->request("/StressSrv/ping");
                    if (r.status == yomk::payload::ResStatus::Succeeded)
                        ++(*ok);
                }
                else if (mod == 1)
                {
                    server->asyncRequest(
                        "/StressSrv/echo",
                        yomk::msgs::String::shared("stress"),
                        [fired](yomk::payload::Response r)
                        {
                            if (r.status == yomk::payload::ResStatus::Succeeded)
                                ++(*fired);
                        });
                    ++(*posted);
                }
                else
                {
                    (void)server->serviceNames();
                }
            }
        };

        std::vector<std::thread> workers;
        for (int t = 0; t < kThreadsPerServer; ++t)
        {
            workers.emplace_back(worker, server1, &posted1, &fired1, &ok1);
            workers.emplace_back(worker, server2, &posted2, &fired2, &ok2);
        }
        std::thread shutdownThread(
            [&]
            {
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
                server2->shutdown();
                server2->shutdown();  // 并发幂等顺带验证
                shutdown2Done.store(true);
            });

        for (auto& th : workers)
            th.join();
        shutdownThread.join();

        // server1 未 shutdown，等待所有 async 回调完成
        YOMK_TEST_CHECK(
            waitFor([&] { return fired1.load() == posted1.load(); }, 10000, "server1 async callbacks complete"),
            "7.3 server1 async callbacks all fired");

        // server2 已 shutdown，等待回调数稳定（可能小于 posted2）
        int last2 = fired2.load();
        YOMK_TEST_CHECK(
            waitFor(
                [&]
                {
                    int cur = fired2.load();
                    if (cur == last2)
                        return true;
                    last2 = cur;
                    return false;
                },
                10000,
                "server2 async callbacks stable after shutdown"),
            "7.4 server2 async callbacks stable after shutdown");

        YOMK_TEST_CHECK(ok1.load() > 0, "7.5 server1 stress requests got ResStatus::Succeeded");
        YOMK_TEST_CHECK(fired1.load() <= posted1.load(), "7.6 server1 async no duplicate execution");
        YOMK_TEST_CHECK(fired2.load() <= posted2.load(), "7.7 server2 async no duplicate execution after shutdown");
        // server1 由作用域析构兜底；server2 已显式 shutdown
    }

    std::cout << (g_failed == 0 ? "ALL PASSED" : "SOME FAILED") << " (" << g_failed << " failed)" << std::endl;
    return g_failed == 0 ? 0 : 1;
}
