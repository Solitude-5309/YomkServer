// YomkService 服务定义与调用示例：机械臂控制背景的 8 个场景小示例（面向初学者）
//
// "一切皆服务"：把业务逻辑封装为 YomkService 子类，注册到框架后任意位置用
// URL "/服务名/函数名" 同步或异步调用。框架自动完成路由、弱绑定安全（服务
// 删除后回调失效不崩溃）与调用拓扑自省——机械臂控制柜里主控、运动控制、
// 留痕黑匣子正是这样协作的独立工位。
//
// 多服务工程结构（组织方式本身也是教程）：
// - msgs/ArmMsg.h             消息包定义（服务间传输的数据结构）
// - services/MotionService     运动服务（被 main 直接请求，内部跨服务调留痕）
// - services/TelemetryService  留痕服务（被 MotionService 调用，含弱绑定回调）
// - boot/ArmBoot               启动编排（before -> start -> after 三阶段）
//
// 本示例按"控制柜一次上电会话"贯穿 8 个场景：每个场景是一个 showXXX 小函数，
// 形成独立小闭环（背景铺垫 -> 操作 -> 日志自证），允许组合多个接口；服务
// 生命周期与请求类用户接口全部覆盖（自省细节另见 ExampleYomkServerInfo）。
//
// 日志统一走 YomkLogger 并按 tag 分层（arm.demo 叙事与结果 / arm.boot 启动编排 /
// arm.motion 运动服务函数体 / arm.telemetry 留痕服务函数体），日志流即执行序、
// 顺着读就能明白：每个操作先打"开始执行 xxx"——操作是用户视角的业务动作，
// 随后结果行标注本次接口调用；同步 REQUEST/call() 在调用方线程执行服务函数体，
// 服务日志被夹在开始行与结果行之间，归属一目了然。
//
// 小示例清单（场景 / 函数 / 展示的接口 / 设计思路）：
//
// 场景 1 showArmPowerOnRegister [version() / instance() / create() / run() / services()]
// 控制柜上电与工位注册：框架版本与全局单例自检；create() 一步创建
// 并注册运动服务；run() 三阶段编排注册留痕服务（arm.boot 日志夹在开始
// 行与结果行之间，before→start→after 顺序可见）；services() 复查
// 在册清单（2 个业务工位排最前 + 5 个内置服务）。
// 场景 2 showArmLinkCheck      [REQUEST]
// 通讯自检与寻址异常：REQUEST 同步回环拿到回包 data；请求不存在的
// 服务/函数分别得到 service/entry_info not found——ResStatus::Failed 是普通返回值
// 不崩溃。
// 场景 3 showArmAsyncTeach     [ASYNC_REQUEST]
// 异步下发示教任务：发送即返回不阻塞控制回路，回调稍后在框架异步
// 线程池执行——主线程与池线程 id 对比自证。
// 场景 4 showArmMoveChain      [REQUEST / 成员 request() / 强类型回包]
// 运动指令调用链：一次 REQUEST 触发 main→/move→/record 调用链
// （arm.motion/arm.telemetry 日志夹在中间），回包 data 携带强类型
// MoveResp——data 不止能传 String。
// 场景 5 showArmIntrospect     [INFO_FUNCTIONS / INFO_FUNCTION]
// 自省读取工位职能：4 参注册的 /move 带 MoveCmd 元数据与函数说明、
// 2 参注册的 /echo 双空；INFO_FUNCTION 按 URL 调阅单张函数名片
// （内省细节详见 ExampleYomkServerInfo）。
// 场景 6 showArmStationUpgrade [call() / add()]
// 留痕工位升级：同名 add() 即替换——替换前后直调钩子
// telemetry_hook（diag check V1→V2），[实例#N] 日志自证服务与
// 钩子一并换新。
// 场景 7 showArmStationOffline [remove() / call() / REQUEST]
// 留痕工位下线：remove() 删除即停——弱绑定钩子立即失效（ResStatus::Failed 不
// 悬垂）、move 因留痕缺失失败沿调用链传播；重复注销返回 -1。
// 场景 8 showArmPowerOff       [all() / shutdown()]
// 收班断电：all() 看终态拓扑；预告后 shutdown() 排空在途请求并
// 释放全部服务，关闭后任何请求统一返回 ResStatus::Invalid——日志发射随之静默，
// 静默段正是演示效果，示例日志到此为止。
//
// 涉及的 API 接口（YomkServerApi.h / YomkLoggerApi.h / YomkFunctionPoolApi.h）：
// yomk::server().init() / yomk::server().shutdown() / yomk::server().version()   框架生命周期
// yomk::server().srv<T>(name).create()                  创建并注册服务（最常用）
// yomk::server().srv_name(name).srv_ptr(ptr).add()                注册已有实例（同名即替换）
// yomk::server().srv_name(name).remove()                     注销服务（删除即停）
// yomk::server().boot(cfg).run()                                  启动编排（before -> start -> after）
// yomk::server().url(u)[.msg(m)].request() / .async_cb(cb)[.msg(m)].request()  同步 / 异步请求
// yomk::server().instance().get() / yomk::server().instance()            全局单例
// yomk::srv_info().services() / .srv_name(n).functions() / .fn_url(u).info() / .all()  调用拓扑自省
// installFunc("/x", &C::m[, yomk::msgs::Msg::kTypeName][, "desc"]) / weakFunc(&Class::Method) / 成员 request  服务侧 API

#include <chrono>
#include <functional>
#include <sstream>
#include <string>
#include <thread>

#include "yomk/server/YomkServerApi.h"
#include "yomk/srv_info/YomkServerInfoApi.h"
#include "yomk/log/YomkLoggerApi.h"
#include "yomk/fn_pool/YomkFunctionPoolApi.h"
#include "boot/ArmBoot.h"
#include "msgs/ArmMsg.h"
#include "services/MotionService.h"
#include "services/TelemetryService.h"
#include "ConsoleUtf8.h"

// ---------------------------------------------------------------------------
// 辅助输出：全部走 YomkLogger 控制台日志（log().tag(...).info 等），无 std::cout。
// 日志是最终面向用户的输出：每条自包含（谁+做什么+结果，关键数据随行）。
// 格式敏感的行先用 ostringstream 拼好再单参输出，避免多参数自动空格
// 把 "status=0" 拆成 "status= 0"。
// ---------------------------------------------------------------------------

// 场景横幅：编号 + 标题 + 涉及接口，随后一行场景背景；横幅前留一个空行分隔场景
static void logScene(int n, const std::string& title, const std::string& apis, const std::string& explain)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("");
    std::ostringstream oss;
    oss << "========== 场景 " << n << "：" << title << "（" << apis << "）==========";
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("场景背景：" + explain);
}

// API 结果行：打印 yomk::payload::Response 三要素中的 status/msg（数据形态各异，由调用处按需展开）。
// 回包挂 String data 时随行展示；结构化包（StringArray/FunctionEntryInfo/FunctionEntryInfoList/MoveResp）
// 形态各异，解包类型不匹配时静默不展示
// status 三态：0=ResStatus::Succeeded 成功；1=ResStatus::Failed 名字不存在或被拒绝；-1=ResStatus::Invalid 参数无效或未初始化
static void logResp(const std::string& api, const yomk::payload::Response& resp)
{
    std::ostringstream oss;
    oss << "[" << api << "] status=" << static_cast<int>(resp.status);
    if (resp.status == yomk::payload::ResStatus::Succeeded)
    {
        oss << "(ResStatus::Succeeded 成功)";
    }
    else if (resp.status == yomk::payload::ResStatus::Failed)
    {
        oss << "(ResStatus::Failed 拒绝或不存在)";
    }
    else
    {
        oss << "(ResStatus::Invalid 未初始化或参数无效)";
    }
    oss << ", msg=\"" << resp.msg << "\"";
    if (resp.status == yomk::payload::ResStatus::Succeeded && resp.data)
    {
        auto data = yomk::msgs::unpack<yomk::msgs::String>(resp.data);
        if (data)
        {
            oss << ", data=\"" << data->d << "\"";
        }
    }
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// 操作日志（yomk::payload::Response 版）：先打"开始执行 {操作}"，再真正调用，最后打结果行——
// 操作是用户视角的业务动作（一个接口调用，或多个接口调用组合成的完整动作），
// 结果行标注本次接口调用；同步 REQUEST/call() 在调用方线程执行服务函数体，
// arm.motion/arm.telemetry 等服务日志被夹在开始行与结果行之间，归属一目了然
static yomk::payload::Response logAction(const std::string& op, const std::string& api, const std::function<yomk::payload::Response()>& call)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("开始执行 " + op);
    yomk::payload::Response resp = call();
    logResp(api, resp);
    return resp;
}

// 操作开始行（返回值需要定制展开的动作，如清单/拓扑类查询与异步请求）：
// 由调用处随后打结果行
static void logAction(const std::string& op)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("开始执行 " + op);
}

// 操作日志（int 返回版）：create()/add()/remove()/run() 等框架管理
// 接口返回 int（0=成功，-1=失败），先打开始行再调用，结果行标注返回值
static void logActionInt(const std::string& op, const std::string& api, const std::function<int()>& call)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("开始执行 " + op);
    int ret = call();
    std::ostringstream oss;
    oss << "[" << api << "] ret=" << ret << (ret == 0 ? "(成功)" : "(失败)");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// 服务清单行：StringArray 逐行展示（" - " 无序列表风格）
static void logStringLine(const std::string& api, const std::string& line)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("[" + api + "] - " + line);
}

// 自省结果展开：单个函数 FunctionEntryInfo 的全部字段逐行展示（函数名行 + 字段行），
// functions() 清单与 info() 单查共用；紧随其结果行输出，函数名行以 "-" 起头、
// 字段行缩进对齐，元数据为空时兜底"(未指定)"
static void logFuncInfo(const std::string& api, const yomk::payload::FunctionEntryInfo& info)
{
    std::ostringstream oss;
    oss << "[" << api << "] - " << info.funcName;
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());

    oss.str("");
    oss << "[" << api << "]     msgName: " << (info.msgName.empty() ? "(未指定)" : info.msgName);
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());

    oss.str("");
    oss << "[" << api << "]     description: " << (info.description.empty() ? "(未指定)" : info.description);
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// 拓扑摘要行：服务名 + 函数计数（收班终态用，拓扑全量展开详见 ExampleYomkServerInfo）
static void logSrvBrief(const std::string& api, const std::string& srvName, std::size_t funcCount)
{
    std::ostringstream oss;
    oss << "[" << api << "] - " << srvName << "（" << funcCount << " 个功能函数）";
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// 自证结论：期望与实际写在同一行，读者无需查源码即可确认框架行为
static void logVerify(const std::string& text)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("[验证] " + text);
}

// ---------------------------------------------------------------------------
// 8 个场景小示例：每个函数独立小闭环，可单独阅读；main 按上电会话顺序编排。
// 工位流转：/MotionService 场景 1 注册，场景 2/3/4/5 请求与自省读它；
// /TelemetryService 场景 1 经 run() 注册，场景 6 同名替换、场景 7 下线；
// 场景 8 断电。
// ---------------------------------------------------------------------------

// 场景 1：控制柜上电与工位注册（自检 + create() + run() + 在册清单）
static void showArmPowerOnRegister()
{
    logScene(
        1,
        "控制柜上电与工位注册",
        "version() / instance() / create() / run() / services()",
        "控制柜上电先自检（框架版本、全局单例就绪），再把业务工位注册进框架："
        "create() 一步创建并注册运动服务；run() 按 before→start→after 三阶段"
        "编排注册留痕服务；services() 复查在册清单。");

    logAction("控制柜上电自检：读取框架版本与全局单例");
    std::ostringstream oss;
    oss << "[yomk::server().version()] version=" << yomk::server().version();
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    oss.str("");
    oss << "[yomk::server().instance()] instance=" << (yomk::server().instance() ? "ready" : "null");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    logVerify("yomk::server().init() 后单例就绪：yomk::server().instance() 可判空，yomk::server().instance().get() 供服务构造时取 server 指针");

    logActionInt(
        "运动工位上线：一步创建并注册 /MotionService", "create() /MotionService",
        [] { return yomk::server().srv<MotionService>().create(); });
    logVerify("返回 0 即注册成功：URL 前缀 /MotionService 生效，init() 已被框架调用（arm.motion 的 init 日志为证）");

    logActionInt(
        "启动编排注册留痕工位 /TelemetryService", "run() ArmBoot",
        [] { return yomk::server().boot(std::make_unique<ArmBoot>(std::vector<std::string>{"/TelemetryService"})).run(); });
    logVerify("arm.boot 三段日志夹在开始行与结果行之间：run() 按 before→start→after 顺序执行");

    logAction("复查控制柜在册服务清单");
    yomk::payload::Response namesResp = yomk::srv_info().services();
    logResp("services()", namesResp);
    auto nameArr = yomk::msgs::unpack<yomk::msgs::StringArray>(namesResp.data);
    if (nameArr)
    {
        for (const auto& srvName : nameArr->d)
        {
            logStringLine("services()", srvName);
        }
    }
    logVerify("清单 7 项 = 2 个业务工位（排最前）+ 5 个内置服务，按字典序排列");
}

// 场景 2：通讯自检与寻址异常（REQUEST 回环 + not-found 分支）
static void showArmLinkCheck()
{
    logScene(
        2,
        "通讯自检与寻址异常",
        "REQUEST",
        "主控与运动工位做通讯自检：REQUEST 同步请求 /MotionService/echo，回包 "
        "data 随行；再故意请求不存在的服务与函数——not-found 是普通返回值，"
        "调用失败不崩溃。");

    logAction(
        "通讯自检：请求运动服务回环", "REQUEST /MotionService/echo",
        [&] { return yomk::server().url("/MotionService/echo").msg(yomk::msgs::String::shared("ping")).request(); });
    logVerify("arm.motion 日志夹在开始行与结果行之间——REQUEST 在调用方线程同步执行；回包 data 携带回显文本");

    logAction(
        "请求不存在的服务 /GhostService", "REQUEST /GhostService/echo",
        [&] { return yomk::server().url("/GhostService/echo").msg(yomk::msgs::String::shared("ping")).request(); });

    logAction(
        "请求运动服务不存在的函数", "REQUEST /MotionService/not_exist",
        [&] { return yomk::server().url("/MotionService/not_exist").msg(yomk::msgs::String::shared("ping")).request(); });
    logVerify("两种 not-found 均为 ResStatus::Failed 且 msg 说明原因：寻址失败是普通返回值，不报错不崩溃");
}

// 场景 3：异步下发示教任务（ASYNC_REQUEST 线程自证）
static void showArmAsyncTeach()
{
    logScene(
        3,
        "异步下发示教任务",
        "ASYNC_REQUEST",
        "示教任务走异步通道：ASYNC_REQUEST 发送即返回、不阻塞控制回路，回调"
        "稍后在框架异步线程池执行——主线程与池线程 id 对比自证。");

    std::ostringstream oss;
    oss << "主线程 id: " << std::this_thread::get_id();
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());

    // 回调先赋具名变量再传宏：函数体含逗号时直接内联进宏会被预处理器误当实参分隔符
    YomkResponseFunc onTeachDone = [](yomk::payload::Response resp)
    {
        std::ostringstream oss;
        oss << "[ASYNC_REQUEST 回调] status=" << static_cast<int>(resp.status) << ", msg=\"" << resp.msg
            << "\"（池线程 id: " << std::this_thread::get_id() << "）";
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    };

    logAction("异步下发示教点自检请求");
    yomk::server().url("/MotionService/echo").async_cb(onTeachDone).msg(yomk::msgs::String::shared("teach point #1")).request();
    logVerify("ASYNC_REQUEST 无同步结果行：发送即返回，控制回路不等回调");

    // 等待异步回调送达，保证回调日志先于下一条验证行出现、可读
    std::this_thread::sleep_for(std::chrono::milliseconds(300));
    logVerify("池线程 id 不同于主线程：请求在框架内置线程池并发执行，不阻塞控制回路");
}

// 场景 4：运动指令调用链（跨服务调用 + 强类型回包）
static void showArmMoveChain()
{
    logScene(
        4,
        "运动指令调用链",
        "REQUEST / 成员 request() / 强类型回包",
        "下发运动指令：一次 REQUEST 触发调用链 main→/move→/record——运动服务"
        "内部用成员 request() 跨服务调留痕工位（与全局宏等价、无需单例）；"
        "到位回执用自定义 MoveResp 强类型回包。");

    // 入参先赋具名变量：聚合初始化含逗号，直接内联进宏会被预处理器误当实参分隔符
    MoveCmd moveCmd{100.0, 50.0, 200.0, 0.8};
    yomk::payload::Response moveResp = logAction(
        "下发运动指令：运动到 (100.0, 50.0, 200.0)mm", "REQUEST /MotionService/move",
        [&] { return yomk::server().url("/MotionService/move").msg(yomk::msgs::MoveCmd::shared(moveCmd)).request(); });

    logAction("展开到位回执 MoveResp");
    std::ostringstream oss;
    auto respMsg = yomk::msgs::unpack<yomk::msgs::MoveResp>(moveResp.data);
    if (respMsg)
    {
        oss << "[REQUEST /MotionService/move] | MoveResp 到位 (" << respMsg->resp.reachX << ", "
            << respMsg->resp.reachY << ", " << respMsg->resp.reachZ << ")mm";
    }
    else
    {
        oss << "[REQUEST /MotionService/move] | (no MoveResp data)";
    }
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    logVerify("arm.motion 与 arm.telemetry 日志夹在开始行与结果行之间：调用链 main→/move→/record 同步执行；data 携带强类型 MoveResp");
}

// 场景 5：自省读取工位职能（简要展示，细节见 ExampleYomkServerInfo）
static void showArmIntrospect()
{
    logScene(
        5,
        "自省读取工位职能",
        "INFO_FUNCTIONS / INFO_FUNCTION",
        "运维面板读取运动工位职能：INFO_FUNCTIONS 拉取函数清单（FunctionEntryInfoList "
        "结构化），INFO_FUNCTION 按 URL 调阅单张函数名片——4 参注册的 /move "
        "带元数据与说明，2 参注册的 /echo 双空（内省细节详见 "
        "ExampleYomkServerInfo）。");

    logAction("查阅运动工位职能清单");
    yomk::payload::Response funcsResp = yomk::srv_info().srv_name("/MotionService").functions();
    logResp("INFO_FUNCTIONS /MotionService", funcsResp);
    auto listMsg = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfoList>(funcsResp.data);
    if (listMsg)
    {
        for (const auto& func : listMsg->d)
        {
            logFuncInfo("INFO_FUNCTIONS", func);
        }
    }
    logVerify("msgName 即 installFunc 第三参声明的期望消息类型、description 即第四参函数说明；2 参注册的 /echo 两字段为(未指定)");

    logAction("调阅运动指令函数名片");
    yomk::payload::Response resp = yomk::srv_info().fn_url("/MotionService/move").info();
    logResp("INFO_FUNCTION /MotionService/move", resp);
    auto info = yomk::msgs::unpack<yomk::msgs::FunctionEntryInfo>(resp.data);
    if (info)
    {
        logFuncInfo("INFO_FUNCTION", info->d);
    }
    logVerify("命中契约：msg 恒 ok、元数据走 data");
}

// 场景 6：留痕工位升级（同名替换，服务与钩子一并热切换）
static void showArmStationUpgrade()
{
    logScene(
        6,
        "留痕工位升级",
        "call() / add()",
        "班中留痕工位升级换新：同名 add() 即替换，旧实例下线、新实例"
        "接管并重挂同名钩子——替换前后直调钩子（diag check V1→V2）自证服务"
        "与钩子一并替换。");

    logAction(
        "直调留痕钩子（替换前）", "call() telemetry_hook (V1)",
        [&] { return yomk::fn_pool().fn_name("telemetry_hook").msg(yomk::msgs::String::shared("diag check V1")).call(); });
    logVerify("留痕记录 [实例#1]：diag check V1——钩子由当前实例 init 注册、按名直调");

    logActionInt(
        "留痕工位升级：同名注册替换 /TelemetryService", "add() /TelemetryService",
        [] { return yomk::server().srv_name("/TelemetryService").srv_ptr(new TelemetryService(yomk::server().instance().get())).add(); });
    logVerify("框架直出 service already exists -> update to current service：旧实例 markDeleted+deinit，实例 #1 随即析构");
    logVerify("新实例 init 重挂 telemetry_hook，函数池直出 already exist -> update to current function：服务与钩子一并换新");

    logAction(
        "直调留痕钩子（替换后）", "call() telemetry_hook (V2)",
        [&] { return yomk::fn_pool().fn_name("telemetry_hook").msg(yomk::msgs::String::shared("diag check V2")).call(); });
    logVerify("留痕记录 [实例#2]：diag check V2——旧实例已删除而钩子仍可用，钩子确已换新");
}

// 场景 7：留痕工位下线（删除即停与断链传播）
static void showArmStationOffline()
{
    logScene(
        7,
        "留痕工位下线",
        "remove() / call() / REQUEST",
        "班末留痕工位下线：remove() 删除即停——弱绑定钩子立即失效，运动"
        "调用链因留痕缺失断链传播；注销失败是普通返回值。");

    logActionInt(
        "留痕工位下线：注销 /TelemetryService", "remove() /TelemetryService",
        [] { return yomk::server().srv_name("/TelemetryService").remove(); });

    logActionInt(
        "重复注销已下线工位", "remove() /TelemetryService (重复)",
        [] { return yomk::server().srv_name("/TelemetryService").remove(); });
    logVerify("服务已不存在 -> ret=-1：注销失败是普通返回值，不报错不崩溃");

    logAction(
        "直调留痕钩子（已下线）", "call() telemetry_hook (已下线)",
        [&] { return yomk::fn_pool().fn_name("telemetry_hook").msg(yomk::msgs::String::shared("diag check V2")).call(); });
    logVerify("钩子返回 ResStatus::Failed(service has been deleted or unregistered)：弱绑定失效，删除即停不悬垂");

    MoveCmd moveCmd{100.0, 50.0, 200.0, 0.8};
    logAction(
        "重发运动指令（留痕缺失）", "REQUEST /MotionService/move",
        [&] { return yomk::server().url("/MotionService/move").msg(yomk::msgs::MoveCmd::shared(moveCmd)).request(); });
    logVerify("move 返回 ResStatus::Failed(move failed: ...)：留痕是运动的依赖前置，失败沿调用链传播");
}

// 场景 8：收班断电（all() 终态 + shutdown() 后守卫）
static void showArmPowerOff()
{
    logScene(
        8,
        "收班断电",
        "all() / shutdown()",
        "收班先看终态拓扑，再断电：shutdown() 先停异步请求池（拒新→排空→join），"
        "再逐个 deinit 并释放全部服务（幂等）；关闭后任何请求统一返回 ResStatus::Invalid"
        "，日志宏随之静默——静默段正是演示效果。");

    logAction("导出收班终态拓扑（摘要）");
    yomk::payload::Response allResp = yomk::srv_info().all();
    logResp("all()", allResp);
    auto list = yomk::msgs::unpack<yomk::msgs::ServiceInfoList>(allResp.data);
    if (list)
    {
        for (const auto& srv : list->d)
        {
            logSrvBrief("all()", srv.serviceName, srv.funcs.size());
        }
    }
    logVerify("6 个服务 = 5 个内置 + 1 个运动工位：留痕工位已在场景 7 下线，拓扑实时反映运行期服务表");

    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("收班预告：shutdown() 后框架已关闭，此后任何请求统一返回 ResStatus::Invalid \"YomkServer is not init\"；");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("本示例所有日志宏随之静默——下面的静默段正是演示效果，示例日志至此结束，程序停在 getchar 等待回车退出");

    logAction(
        "收班断电：优雅关闭框架", "shutdown() + REQUEST (关闭后守卫)",
        [&] {
            yomk::server().shutdown();
            return yomk::server().url("/MotionService/echo").msg(yomk::msgs::String::shared("after shutdown")).request();
        });
}

int main(int argc, char* argv[])
{
    ConsoleUtf8::setup();  // Windows 控制台按 UTF-8 解码中文（重定向输出不受影响）
    // 初始化框架（/YomkServerInfo 等 5 个内置服务随之自动启动）
    yomk::server().init();

    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("机械臂控制 x YomkService 示例：控制柜一次上电会话贯穿 8 个场景，覆盖服务定义与调用全部用户接口");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("日志按 tag 分层：arm.demo=叙事与结果 / arm.boot=启动编排 / arm.motion=运动服务函数体 / "
        "arm.telemetry=留痕服务函数体（同步调用在调用方线程执行）");

    showArmPowerOnRegister();
    showArmLinkCheck();
    showArmAsyncTeach();
    showArmMoveChain();
    showArmIntrospect();
    showArmStationUpgrade();
    showArmStationOffline();
    showArmPowerOff();

    // 场景 8 已 shutdown()：日志宏全部静默，结束横幅不再可见——
    // 结束预告已并入场景 8 的收班预告锚点，程序在此等待回车退出
    getchar();

    return 0;
}
