// YomkService 命名/函数注册/调用白盒单元测试
//
// 覆盖内容：
// 1. 命名：注册前设置/读取、空名拒绝、yomk::server().add() 两参形式注册前改名
// 2. 注册锁定：add() 成功后改名被拒（名字与注册键一致承诺）
// 3. installFunc：合法名、非法名（空串/无 / 开头）拒绝、空函数拒绝、
// 三参元数据（msgName）、四参函数说明（description）、
// 两参覆盖清除残留信息、三参/四参覆盖恢复
// 4. funcInfos 内省
// 5. invoke：命中（自身响应 + msg 透传回显）、非法名/未安装返回 ResStatus::Failed 契约消息
// 6. 空服务器守卫：server==nullptr 构造后全部 !m_p 分支
// 7. deleted 标志位语义（写侧置位归框架，弱绑定回调丢弃语义归 TestYomkWeakFunc）
//
// 风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）

#include <iostream>
#include <map>
#include <string>

#include "yomk/server/YomkServerApi.h"
#include "yomk/srv_info/YomkServerInfoPayload.h"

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

// 内省辅助：在 funcInfos 中查找 funcName，命中可选返回其 msgName 与 description
static bool findFuncInfo(const std::map<std::string, yomk::payload::FunctionEntryInfo>& infos, const std::string& funcName,
                         std::string* msgName = nullptr, std::string* description = nullptr)
{
    auto iter = infos.find(funcName);
    if (iter == infos.end())
    {
        return false;
    }
    if (msgName)
    {
        *msgName = iter->second.msgName;
    }
    if (description)
    {
        *description = iter->second.description;
    }
    return true;
}

// 主演示服务：注册/调用/内省用例载体
class DemoService : public YomkService
{
public:
    DemoService(YomkServer* server) : YomkService(server) { name("/DemoService"); }

    // 白盒再暴露：本文件即"服务作者契约"单测，测试自由函数经实例指针驱动受测接口
    // （YomkService 框架协作面已收紧为 protected；断言与被测语义零变化）
    using YomkService::installFunc;
    using YomkService::weakFunc;
    using YomkService::funcInfos;
    using YomkService::invoke;
    using YomkService::request;
    using YomkService::asyncRequest;

public:
    virtual int init() override
    {
        installFunc("/echo", &DemoService::echo, yomk::msgs::String::kTypeName);            // 三参：内省元数据 String
        installFunc("/plain", &DemoService::plain);                                         // 两参：无元数据
        // 四参注册：含函数说明；三参注册：说明缺省为空
        installFunc("/desc", &DemoService::reinstall, yomk::msgs::String::kTypeName, "demo description");  // 四参：含函数说明
        installFunc("/desc0", &DemoService::plain, yomk::msgs::String::kTypeName);          // 三参：说明缺省为空
        installFunc("/reinstall", &DemoService::reinstall, yomk::msgs::String::kTypeName);  // 先三参
        installFunc("/reinstall", &DemoService::reinstall);                                 // 两参覆盖：清残留信息
        installFunc("/restore", &DemoService::restore);                                     // 先两参
        installFunc("/restore", &DemoService::restore, yomk::msgs::String::kTypeName);      // 三参覆盖：恢复元数据
        return 0;
    }

private:
    // String 解包回显：验证 msg 透传往返
    yomk::payload::Response echo(YomkConstMsgPtr msg)
    {
        auto data = yomk::msgs::unpack<yomk::msgs::String>(msg);
        if (!data)
        {
            return {yomk::payload::ResStatus::Failed, data.error()};
        }
        return {yomk::payload::ResStatus::Succeeded, "echo:" + data->d};
    }
    yomk::payload::Response plain(YomkConstMsgPtr msg) { return {yomk::payload::ResStatus::Succeeded, "plain"}; }
    yomk::payload::Response reinstall(YomkConstMsgPtr msg) { return {yomk::payload::ResStatus::Succeeded, "reinstall"}; }
    yomk::payload::Response restore(YomkConstMsgPtr msg) { return {yomk::payload::ResStatus::Succeeded, "restore"}; }
};

// 空服务器服务：以 nullptr 构造，验证全部空实现守卫分支（不注册）
class NullSrv : public YomkService
{
public:
    NullSrv() : YomkService(nullptr) {}

    // 白盒再暴露（同 DemoService）：空实现守卫分支经实例直驱断言
    using YomkService::installFunc;
    using YomkService::funcInfos;
    using YomkService::invoke;
    using YomkService::request;
    using YomkService::asyncRequest;

public:
    virtual int init() override { return 0; }
};

// 标志位服务：验证 deleted 判活（写侧置位归框架）
class FlagSrv : public YomkService
{
public:
    FlagSrv(YomkServer* server) : YomkService(server) {}

public:
    virtual int init() override { return 0; }
};

// 1. 命名：注册前设置/读取一致、空名拒绝
static void testNameBeforeRegister(DemoService* demo)
{
    YOMK_TEST_CHECK(demo->name() == "/DemoService", "注册前 name() 读取与构造设置一致");
    demo->name("");  // 空名设置应被拒绝
    YOMK_TEST_CHECK(demo->name() == "/DemoService", "空名设置被拒，名字保持不变");
}

// 2. 注册与注册锁定：add() 成功返回 0，注册后改名被拒
static void testRegisterAndLockName(DemoService* demo)
{
    YOMK_TEST_CHECK(yomk::server().srv_ptr(demo).add() == 0, "add() 注册成功返回 0");
    demo->name("/NewName");  // 注册后改名应被拒绝
    YOMK_TEST_CHECK(demo->name() == "/DemoService", "注册后改名被拒，名字与注册键一致（锁名承诺）");
}

// 3. yomk::server().add() 两参形式：注册前改名生效
static void testAddServiceWithName()
{
    auto* renamed = new DemoService(yomk::server().instance().get());
    YOMK_TEST_CHECK(yomk::server().srv_name("/RenamedDemo").srv_ptr(renamed).add() == 0, "两参 yomk::server().add() 注册成功返回 0");
    YOMK_TEST_CHECK(renamed->name() == "/RenamedDemo", "注册前经两参形式改名生效");
}

// 4. installFunc：正常/非法名/空函数 + 三参元数据/四参说明 + 覆盖安装信息清除/恢复
static void testInstallFunc(DemoService* demo)
{
    // 正常路径：运行时追加安装合法名
    demo->installFunc("/manual", [](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, "manual"}; });

    // 非法名：空串与无 / 开头均被拒
    demo->installFunc("", [](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, ""}; });
    demo->installFunc("no_slash", [](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, ""}; });

    // 空函数对象：安装被拒（空函数对象守卫）
    demo->installFunc("/null_func", nullptr);

    std::map<std::string, yomk::payload::FunctionEntryInfo> infos = demo->funcInfos();
    std::string msgName;

    YOMK_TEST_CHECK(findFuncInfo(infos, "/manual"), "合法 / 开头名安装成功，funcInfos 命中");
    YOMK_TEST_CHECK(!findFuncInfo(infos, ""), "空串函数名安装被拒，funcInfos 不含");
    YOMK_TEST_CHECK(!findFuncInfo(infos, "no_slash"), "无 / 开头函数名安装被拒，funcInfos 不含");
    YOMK_TEST_CHECK(!findFuncInfo(infos, "/null_func"), "空函数对象安装被拒，funcInfos 不含");

    // 三参元数据与覆盖安装
    YOMK_TEST_CHECK(findFuncInfo(infos, "/echo", &msgName) && msgName == yomk::msgs::String::kTypeName, "三参安装声明元数据 msgName == String");
    YOMK_TEST_CHECK(findFuncInfo(infos, "/plain", &msgName) && msgName.empty(), "两参安装无元数据");
    YOMK_TEST_CHECK(findFuncInfo(infos, "/reinstall", &msgName) && msgName.empty(), "两参覆盖安装清除残留信息");
    YOMK_TEST_CHECK(findFuncInfo(infos, "/restore", &msgName) && msgName == yomk::msgs::String::kTypeName, "三参覆盖安装恢复元数据");

    // 四参函数说明：/desc 声明说明，/desc0 说明缺省为空
    std::string description;
    YOMK_TEST_CHECK(
        findFuncInfo(infos, "/desc", &msgName, &description) && msgName == yomk::msgs::String::kTypeName
            && description == "demo description",
        "四参安装声明 msgName == String 与 description == demo description");
    YOMK_TEST_CHECK(findFuncInfo(infos, "/desc0", &msgName, &description) && msgName == yomk::msgs::String::kTypeName && description.empty(),
          "三参安装说明缺省 description 为空");

    // 覆盖语义：四参注册后接两参覆盖 → 类型名与说明均清除；再四参恢复
    demo->installFunc("/desc", [](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, "manual"}; });
    infos = demo->funcInfos();
    YOMK_TEST_CHECK(findFuncInfo(infos, "/desc", &msgName, &description) && msgName.empty() && description.empty(),
          "两参覆盖四参注册清除类型名与说明");
    demo->installFunc("/desc", [](YomkConstMsgPtr msg) { return yomk::payload::Response{yomk::payload::ResStatus::Succeeded, "manual"}; }, yomk::msgs::String::kTypeName,
                      "demo description");
    infos = demo->funcInfos();
    YOMK_TEST_CHECK(
        findFuncInfo(infos, "/desc", &msgName, &description) && msgName == yomk::msgs::String::kTypeName
            && description == "demo description",
        "四参覆盖恢复类型名与说明");
}

// 5. invoke：命中（含 msg 透传）与异常路径契约
static void testInvoke(DemoService* demo)
{
    // 命中：返回函数自身响应
    yomk::payload::Response resp = demo->invoke("/plain");
    YOMK_TEST_CHECK(resp.status == yomk::payload::ResStatus::Succeeded && resp.msg == "plain", "invoke 命中，返回函数自身响应");

    // 命中：msg 透传与解包回显（数据往返）
    resp = demo->invoke("/echo", yomk::msgs::String::shared(std::string("hi")));
    YOMK_TEST_CHECK(resp.status == yomk::payload::ResStatus::Succeeded && resp.msg == "echo:hi", "invoke 命中，msg 透传解包回显正确");

    // 命中：函数内解包失败（msg 为 nullptr）返回 ResStatus::Failed
    resp = demo->invoke("/echo", nullptr);
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg.find(std::string("msg is not ") + yomk::msgs::String::kTypeName + ", got 'null'") != std::string::npos,
        "invoke 命中但 msg 为空，函数解包守卫返回 ResStatus::Failed + got 'null'");

    // 异常路径：空名/无 / 开头返回 ResStatus::Failed + parse error 契约消息
    resp = demo->invoke("");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg.find("parse error") != std::string::npos,
        "invoke 空函数名返回 ResStatus::Failed 且 msg 含 parse error");
    resp = demo->invoke("no_slash");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg.find("parse error") != std::string::npos,
        "invoke 无 / 开头函数名返回 ResStatus::Failed 且 msg 含 parse error");

    // 异常路径：未安装函数返回 ResStatus::Failed + not found 契约消息
    resp = demo->invoke("/not_exist");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg.find("not found") != std::string::npos,
        "invoke 未安装函数返回 ResStatus::Failed 且 msg 含 not found");

    // 空函数被拒后按未安装处理（对应守卫修复）
    resp = demo->invoke("/null_func");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg.find("not found") != std::string::npos,
        "invoke 被拒安装的空函数按未安装返回 ResStatus::Failed");
}

// 6. 空服务器守卫：server==nullptr 构造后全部空实现分支
static void testNullServerGuards()
{
    NullSrv srv;
    srv.name("x");                                                         // 不应崩溃（空实现分支）
    srv.installFunc("/x", [](YomkConstMsgPtr msg) { return yomk::payload::Response{}; });  // 不应崩溃
    srv.asyncRequest("/SomeService/func");                                 // 不应崩溃

    YOMK_TEST_CHECK(srv.name().empty(), "空实现 name() 返回空串");
    YOMK_TEST_CHECK(srv.isDeleted() == true, "空实现 isDeleted() 返回 true（视同已失效）");
    YOMK_TEST_CHECK(srv.funcInfos().empty(), "空实现 funcInfos() 返回空表");

    yomk::payload::Response resp = srv.invoke("/x");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg == "service is null",
        "空实现 invoke 返回 ResStatus::Failed + service is null");
    resp = srv.request("/SomeService/func");
    YOMK_TEST_CHECK(
        resp.status == yomk::payload::ResStatus::Failed && resp.msg == "service is null",
        "空实现 request 返回 ResStatus::Failed + service is null");
}

// 7. deleted 标志位语义（写侧置位归框架，弱绑定回调丢弃语义归 TestYomkWeakFunc）
static void testDeletedFlag()
{
    auto* raw = new FlagSrv(yomk::server().instance().get());
    YOMK_TEST_CHECK(yomk::server().srv_name("/FlagDemo").srv_ptr(raw).add() == 0, "注册成功返回 0");
    // 经 shared_from_this 与框架共享所有权：删除后本副本使服务对象仍存活
    std::shared_ptr<YomkService> srv = raw->shared_from_this();
    YOMK_TEST_CHECK(srv->isDeleted() == false, "新构造服务 isDeleted() 初始为 false");
    // 框架删除在 deinit 前置位注销标志，本副本保持引用未归零
    YOMK_TEST_CHECK(yomk::server().srv_name("/FlagDemo").remove() == 0, "删除成功返回 0");
    YOMK_TEST_CHECK(srv->isDeleted() == true, "框架删除后 isDeleted() 为 true（标志层独立于引用计数）");
}

int main()
{
    yomk::server().init();

    auto* demo = new DemoService(yomk::server().instance().get());
    testNameBeforeRegister(demo);
    testRegisterAndLockName(demo);
    testAddServiceWithName();
    testInstallFunc(demo);
    testInvoke(demo);
    testNullServerGuards();
    testDeletedFlag();

    if (g_failed > 0)
    {
        std::cout << "TestYomkService failed, count: " << g_failed << std::endl;
        return 1;
    }
    std::cout << "TestYomkService all check passed." << std::endl;
    return 0;
}
