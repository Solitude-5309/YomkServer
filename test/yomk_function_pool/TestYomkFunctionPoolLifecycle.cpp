// FunctionPool 模块生命周期与 CRUD 基线测试
//
// 覆盖内容（8 个 Section，约 55 断言）：
// 1. CRUD 闭环：install() echo 函数 → call() 解包回传消息 → uninstall() → call() not-found
// 2. 注册边界：空函数名 / null func 均 ResStatus::Invalid；重复注册为"更新"语义（call() 走新函数）
// 3. 注销边界：空名 ResStatus::Invalid / 未注册名 ResStatus::Invalid（现状契约）
// 4. 调用边界：空名 ResStatus::Invalid / 未注册 ResStatus::Invalid/ FunctionCaller.msg=nullptr 原样透传给函数
// 5. 内省：fn_names() 存活列表包含注册名（空表陷阱教训）/ info() 命中 "名 [类型]" 与
// 无类型两种格式、未注册 ResStatus::Failed、空名 ResStatus::Invalid / all() FunctionEntryInfoList 相对计数与字段断言
// 6. 注册形态：fn_name+fn 两步（无类型）/ +msg_name 三步（声明期望消息类型名）/
// +description 四步（追加函数说明，info() msg 契约保持 + 数据段可读）与同名热替换覆盖语义
// 7. 异常契约：call() 链（request→invoke→callFunction→用户函数）无任何 try/catch，
// 用户函数抛 std::exception 异常穿透直达调用方——测试侧捕获 what 验证；随后正常 call() 验证池存活
// 8. 超长名：65536 字符函数名全生命周期（install()/call()/info()/uninstall()）ResStatus::Succeeded 且完整回显
//
// 说明：YomkFunctionPool 是 YomkService 子类（构造绑定 server->weak_from_this()），无法脱离
// yomk::server().init() 单例白盒直连；全部经 API 接口测试，同时覆盖 invoke 路由链，无覆盖损失。
// 测试装置为文件级原子计数（TSan-clean 既有模式）。契约：not-found 统一返回
// ResStatus::Failed（与 ContextOpts/EventLoopOpts/路由层惯例一致）；call() 异常穿透直达调用方，
// 为显式契约（S7 固化）。
//
// 风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）

#include <atomic>
#include <iostream>
#include <memory>
#include <stdexcept>
#include <string>

#include "yomk/fn_pool/YomkFunctionPoolApi.h"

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

// ---- 文件级观测装置（TSan-clean 既有模式）----
static std::atomic<long> g_nullPkgSeen{0};

// echo：回传入参 msg（验证 call() 消息透传与解包）
static yomk::payload::Response echoFunc(YomkConstMsgPtr msg)
{
    return {yomk::payload::ResStatus::Succeeded, "echo", msg};
}

// probe：记录是否收到 nullptr 入参（验证 msg=nullptr 透传）
static yomk::payload::Response nullProbeFunc(YomkConstMsgPtr msg)
{
    if (msg == nullptr)
    {
        g_nullPkgSeen.fetch_add(1);
    }
    return {yomk::payload::ResStatus::Succeeded, "probe"};
}

// 版本函数：区分重复注册更新前后的实现
static yomk::payload::Response v1Func(YomkConstMsgPtr)
{
    return {yomk::payload::ResStatus::Succeeded, "v1"};
}

static yomk::payload::Response v2Func(YomkConstMsgPtr)
{
    return {yomk::payload::ResStatus::Succeeded, "v2"};
}

// 抛异常函数：验证 call() 链异常穿透契约
static yomk::payload::Response throwFunc(YomkConstMsgPtr)
{
    throw std::runtime_error("fp_boom");
}

// 正常存活函数
static yomk::payload::Response aliveFunc(YomkConstMsgPtr)
{
    return {yomk::payload::ResStatus::Succeeded, "alive"};
}

// 从 all() 解包 FunctionEntryInfoList 取当前函数总数（d.size() 承载）；失败返回 SIZE_MAX
static size_t poolCount()
{
    auto r = yomk::fn_pool().all();
    auto arr = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfoList>(r.data);
    if (!arr)
    {
        return SIZE_MAX;
    }
    return arr->d.size();
}

int main()
{
    yomk::server().async_thread(1).init();
    auto server = yomk::server().instance();
    YOMK_TEST_CHECK(server != nullptr, "yomk::server().init() 返回非空服务器");

    // ============ Section 1: CRUD 闭环 ============
    {
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_echo").fn(echoFunc).install() == yomk::payload::ResStatus::Succeeded, "install() 注册函数返回 ResStatus::Succeeded");
        auto resp = yomk::fn_pool().fn_name("fp_echo").msg(yomk::msgs::String::shared(std::string("hello_fp"))).call();
        YOMK_TEST_CHECK(resp.status == yomk::payload::ResStatus::Succeeded, "call() 已注册函数返回 ResStatus::Succeeded");
        auto echoMsg = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
        YOMK_TEST_CHECK(echoMsg && echoMsg->d == "hello_fp", "call() 回传消息解包一致（echo 语义）");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_echo").uninstall() == yomk::payload::ResStatus::Succeeded, "uninstall() 注销函数返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_echo").msg(yomk::msgs::String::shared(std::string("x"))).call().status == yomk::payload::ResStatus::Failed,
            "注销后 call() 返回 ResStatus::Failed（FPC2 契约：not-found 统一 ResStatus::Failed）");
    }

    // ============ Section 2: 注册边界与重复注册更新语义 ============
    {
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("").fn(echoFunc).install() == yomk::payload::ResStatus::Invalid,
            "install() 空函数名返回 ResStatus::Invalid");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_null").fn(nullptr).install() == yomk::payload::ResStatus::Invalid,
            "install() null 函数返回 ResStatus::Invalid");

        // 重复注册 = 更新：call() 走新实现
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_upd").fn(v1Func).install() == yomk::payload::ResStatus::Succeeded, "install() v1 返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_upd").msg(nullptr).call().msg.find("v1") != std::string::npos, "call() 走 v1 实现");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_upd").fn(v2Func).install() == yomk::payload::ResStatus::Succeeded,
              "重复 install() 返回 ResStatus::Succeeded（更新语义）");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_upd").msg(nullptr).call().msg.find("v2") != std::string::npos, "更新后 call() 走 v2 实现");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_upd").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_upd");
    }

    // ============ Section 3: 注销边界 ============
    {
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("").uninstall() == yomk::payload::ResStatus::Invalid, "uninstall() 空函数名返回 ResStatus::Invalid");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_never_installed").uninstall() == yomk::payload::ResStatus::Failed,
            "uninstall() 未注册名返回 ResStatus::Failed（FPC2 契约：not-found 统一 ResStatus::Failed）");
    }

    // ============ Section 4: 调用边界与 msg=nullptr 透传 ============
    {
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("").msg(yomk::msgs::String::shared(std::string("x"))).call().status == yomk::payload::ResStatus::Invalid,
            "call() 空函数名返回 ResStatus::Invalid");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_never_installed").msg(yomk::msgs::String::shared(std::string("x"))).call().status ==
                yomk::payload::ResStatus::Failed,
            "call() 未注册名返回 ResStatus::Failed（FPC2 契约：not-found 统一 ResStatus::Failed）");

        g_nullPkgSeen.store(0);
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_probe").fn(nullProbeFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 探针函数返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_probe").msg(nullptr).call().status == yomk::payload::ResStatus::Succeeded, "call() msg=nullptr 正常执行");
        YOMK_TEST_CHECK(g_nullPkgSeen.load() == 1, "函数收到 nullptr 入参（msg 原样透传）");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_probe").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_probe");
    }

    // ============ Section 5: 内省三接口 ============
    {
        // 准备：一个无类型、一个有类型（经 3 参注册，见 S6 前置）
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_plain").fn(aliveFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 无类型函数 fp_plain");

        // fn_names()：存活列表包含已注册名（空表陷阱教训：必须有存活条目时调用）
        auto namesResp = yomk::fn_pool().fn_names();
        YOMK_TEST_CHECK(namesResp.status == yomk::payload::ResStatus::Succeeded, "fn_names() 返回 ResStatus::Succeeded");
        auto namesArr = yomk::msgs::unpack<yomk::msgs::StringArray>(namesResp.data);
        bool namesFound = false;
        if (namesArr)
        {
            for (const auto& n : namesArr->d)
            {
                if (n == "fp_plain")
                {
                    namesFound = true;
                }
            }
        }
        YOMK_TEST_CHECK(namesArr && namesFound, "fn_names() 列表包含 fp_plain");

        // info()：结构化返回（FunctionEntryInfo 包恒挂）与未注册/空名
        auto infoResp = yomk::fn_pool().fn_name("fp_plain").info();
        YOMK_TEST_CHECK(infoResp.status == yomk::payload::ResStatus::Succeeded, "info() 已注册名返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(infoResp.msg == "ok", "info() 命中 msg 恒为 ok");
        auto infoPlainResp = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(infoResp.data);
        YOMK_TEST_CHECK(infoPlainResp, "info() 数据为 FunctionEntryInfo 包");
        YOMK_TEST_CHECK(infoPlainResp && infoPlainResp->d.funcName == "fp_plain", "info() 字段 funcName 一致");
        YOMK_TEST_CHECK(infoPlainResp && infoPlainResp->d.msgName.empty() && infoPlainResp->d.description.empty(),
              "2 参注册 msgName/description 均为空");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_never_installed").info().status == yomk::payload::ResStatus::Failed,
            "info() 未注册名返回 ResStatus::Failed（与 uninstall/call 一致——FPC2 后全接口统一）");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("").info().status == yomk::payload::ResStatus::Invalid, "info() 空函数名返回 ResStatus::Invalid");

        // all()：结构化 FunctionEntryInfoList 相对计数（新注册一个 → size +1）与字段断言
        size_t before = poolCount();
        YOMK_TEST_CHECK(before != SIZE_MAX, "all() FunctionEntryInfoList 可解包");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_count_probe").fn(aliveFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 计数探针函数");
        size_t after = poolCount();
        YOMK_TEST_CHECK(after == before + 1, "all() 计数随注册 +1（共享池相对计数）");
        auto allResp = yomk::fn_pool().all();
        YOMK_TEST_CHECK(allResp.msg == "ok", "all() 成功消息恒为 ok");
        auto allArr = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfoList>(allResp.data);
        bool allFound = false;
        if (allArr)
        {
            for (const auto& fi : allArr->d)
            {
                if (fi.funcName == "fp_plain")
                {
                    allFound = fi.msgName.empty() && fi.description.empty();
                }
            }
        }
        YOMK_TEST_CHECK(allArr && allFound, "all() 列表包含 fp_plain（msgName/description 均空）");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_count_probe").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_count_probe");
    }

    // ============ Section 6: install() 2 参 / 3 参形态 ============
    {
        // 2 参：无类型声明
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_two").fn(aliveFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 2 参（无类型）返回 ResStatus::Succeeded");
        auto twoResp = yomk::fn_pool().fn_name("fp_two").info();
        auto twoInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(twoResp.data);
        YOMK_TEST_CHECK(twoResp.msg == "ok" && twoInfo && twoInfo->d.funcName == "fp_two" &&
                  twoInfo->d.msgName.empty() && twoInfo->d.description.empty(),
              "2 参注册 info() 结构化字段（纯名无类型无说明）");

        // 3 参：声明期望消息类型名，info() 显示 [类型]
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_three").fn(echoFunc).msg_name(yomk::msgs::String::kTypeName).install() == yomk::payload::ResStatus::Succeeded,
            "install() 3 参（String 类型）返回 ResStatus::Succeeded");
        auto threeResp = yomk::fn_pool().fn_name("fp_three").info();
        auto threeInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(threeResp.data);
        YOMK_TEST_CHECK(threeResp.msg == "ok" && threeInfo && threeInfo->d.funcName == "fp_three" &&
                  threeInfo->d.msgName == yomk::msgs::String::kTypeName,
              "3 参注册 info() 字段 msgName == \"String\"");

        // 4 参：追加函数说明，info() msg 契约保持、说明挂数据段
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_desc").fn(echoFunc).msg_name(yomk::msgs::String::kTypeName).description("fp description").install() == yomk::payload::ResStatus::Succeeded,
              "install() 4 参（String 类型 + 说明）返回 ResStatus::Succeeded");
        auto infoDesc = yomk::fn_pool().fn_name("fp_desc").info();
        YOMK_TEST_CHECK(infoDesc.status == yomk::payload::ResStatus::Succeeded && infoDesc.msg == "ok",
              "4 参注册 info() 命中 msg 恒为 ok");
        auto descInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(infoDesc.data);
        YOMK_TEST_CHECK(descInfo, "4 参注册 info() 结构化包恒挂");
        YOMK_TEST_CHECK(descInfo && descInfo->d.funcName == "fp_desc" && descInfo->d.msgName == yomk::msgs::String::kTypeName,
              "4 参注册字段 funcName/msgName 一致");
        YOMK_TEST_CHECK(descInfo && descInfo->d.description == "fp description", "字段 description 承载函数说明");
        auto threeData = yomk::fn_pool().fn_name("fp_three").info();
        auto threeDescInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(threeData.data);
        YOMK_TEST_CHECK(threeDescInfo && threeDescInfo->d.description.empty(),
              "3 参注册（无说明）description 为空（结构化包恒挂）");

        // 覆盖语义：4 参后接 2 参同名热替换 → 类型后缀与说明均清除
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_desc").fn(echoFunc).install() == yomk::payload::ResStatus::Succeeded, "2 参覆盖 4 参注册返回 ResStatus::Succeeded");
        auto infoPlain = yomk::fn_pool().fn_name("fp_desc").info();
        auto plainInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(infoPlain.data);
        YOMK_TEST_CHECK(infoPlain.status == yomk::payload::ResStatus::Succeeded && infoPlain.msg == "ok" && plainInfo &&
                  plainInfo->d.funcName == "fp_desc" && plainInfo->d.msgName.empty() &&
                  plainInfo->d.description.empty(),
              "2 参热替换清除类型与说明（结构化字段为空）");

        // 清理
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_two").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_two");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_three").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_three");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_desc").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_desc");
    }

    // ============ Section 7: call() 异常穿透契约（显式契约）============
    {
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_throw").fn(throwFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 抛异常函数返回 ResStatus::Succeeded");

        // call() 链五层（request→invoke→callFunction→用户函数）无 try/catch：
        // 异常穿透直达调用方（区别于 EventLoopOpts run() 的吞噬设计）
        bool caught = false;
        try
        {
            yomk::fn_pool().fn_name("fp_throw").msg(nullptr).call();
        }
        catch (const std::runtime_error& e)
        {
            caught = (std::string(e.what()) == "fp_boom");
        }
        YOMK_TEST_CHECK(caught, "用户函数异常穿透 call() 链直达调用方（what 一致）——契约行为");

        // 穿透后池存活：正常注册与调用不受影响
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_alive").fn(aliveFunc).install() == yomk::payload::ResStatus::Succeeded,
            "异常穿透后 install() 仍正常");
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name("fp_alive").msg(nullptr).call().msg.find("alive") != std::string::npos,
            "异常穿透后 call() 正常函数执行");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_throw").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_throw");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_alive").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_alive");
    }

    // ============ Section 8: 超长函数名边界 ============
    {
        std::string longName(65536, 'F');
        YOMK_TEST_CHECK(
            yomk::fn_pool().fn_name(longName).fn(aliveFunc).install() == yomk::payload::ResStatus::Succeeded,
            "install() 65536 字节函数名返回 ResStatus::Succeeded");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name(longName).msg(nullptr).call().status == yomk::payload::ResStatus::Succeeded, "call() 超长函数名返回 ResStatus::Succeeded");
        auto longInfo = yomk::fn_pool().fn_name(longName).info();
        YOMK_TEST_CHECK(longInfo.status == yomk::payload::ResStatus::Succeeded, "info() 超长函数名返回 ResStatus::Succeeded");
        auto longFuncInfo = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(longInfo.data);
        YOMK_TEST_CHECK(longFuncInfo && longFuncInfo->d.funcName == longName, "info() 完整回显超长函数名");
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name(longName).uninstall() == yomk::payload::ResStatus::Succeeded, "uninstall() 超长函数名返回 ResStatus::Succeeded");
    }

    // ============ 收尾清理（不污染后续闭环/其他测试的共享池）============
    {
        YOMK_TEST_CHECK(yomk::fn_pool().fn_name("fp_plain").uninstall() == yomk::payload::ResStatus::Succeeded, "清理 fp_plain");
    }

    yomk::server().shutdown();

    if (g_failed == 0)
    {
        std::cout << "TestYomkFunctionPoolLifecycle all check passed." << std::endl;
        return 0;
    }
    std::cout << "TestYomkFunctionPoolLifecycle FAILED (" << g_failed << " checks failed)." << std::endl;
    return 1;
}
