// YomkLogger 日志系统示例：机械臂产线背景的 6 个场景小示例（面向初学者）
//
// 日志系统提供开箱即用的双路输出：控制台日志（四级级别 + tag 分层 + 代理拦截）
// 与文件日志（内存缓冲 + 显式刷盘 + 级别门控 + 代理拦截），并附带日志器内省。
// 随 yomk::server().init() 自动启动。
// 机械臂产线中运行足迹走控制台（班前点检、班中预警、班后清档），关键事件另存
// 黑匣子与班次存档（文件日志），运维班前班后用内看点检日志系统本身。
//
// 控制台输出格式四段：[时间] [级别] [tag] [行号] 内容——tag 即控制台日志器名，
// 首次使用自动创建；域入口自动捕获调用行位置，把 [行号] 拼进内容开头，方便定位调用处。
// 级别开关两级并联：无参作用于全局主闸（框架全局）、具名逐器门控单个日志器，
// 输出/落盘取两层 AND；控制台开关与文件开关两套相互独立，文件开关只影响写入。
//
// 本示例用"机械臂产线一次班次"贯穿 6 个场景：每个场景是一个 showXXX 小函数，
// 形成独立小闭环（背景铺垫 -> 操作 -> 日志自证），允许组合多个接口；
// yomk::log(YOMK_LOG_LOC)/log_mgr() 链式门面 API 全量用法（发射/开关/代理/文件管理/内省）
// 无一遗漏。叙事日志统一走 arm.demo（YomkLogger 自身即演示对象）。
//
// 小示例清单（场景 / 函数 / 展示的接口 / 设计思路）：
//
// 场景 1 showArmLogLevels   [log().info/warn/error/debug + .tag(...) 版]
// 班前点检报文分级：四级日志按 DEBUG 详单 -> INFO 通报 -> WARN 预警 ->
// ERROR 告警递进；默认 tag 与自定义 tag 双填兼容，[行号] 随行定位。
// 场景 2 showArmSilentMode  [log_mgr() console 门控 enable/disable（主闸/具名）+ console().status() + info]
// 产线静默模式：全局静默四级别逐级全关（空窗由 WARN/ERROR 锚点桥接，调用仍返回
// ResStatus::Succeeded）；逐级恢复后单查 main 状态段复查五开关全 on；随后逐器静默——具名
// 关断 arm.joint 仅其报文消失（main/arm.demo 对照不受影响），
// console().status() 报主闸全 on 与条目 infoOff 两层归因唯一。
// 场景 3 showArmBlackbox    [console().proxy / file().proxy / file().create / flush]
// 安全黑匣子：代理把 WARN/ERROR 转写文件后消费、DEBUG 噪声消化、INFO
// 放行——结果行 msg 区分消费与放行；传 nullptr 卸载恢复默认。文件代理段
// 用 file().status() 复查 proxy 态并演示拦截/卸载，与控制台代理相互独立。
// 场景 4 showArmShiftLog    [log().to_file(...).info/warn/error/debug + .tag(...) 版 + log_mgr() 门控 enable/disable + file().status()]
// 班次存档：双 tag 四级写入内存缓冲，显式 WRITE 刷盘；控制台 DEBUG 全关
// 期间文件 DEBUG 照常落盘（两套开关独立）；文件具名关断期间 INFO 静默
// 吞条而文件主闸仍 on——两层归因，恢复后落盘回归。
// 场景 5 showArmLoggerDashboard [console().loggers / file().loggers / info / all + console()/file().status()]
// 运维面板：console/file 清单（字典序）、单查结构化 LoggerEntryInfo（含未
// 注册 ResStatus::Failed）、全量导出——console/file 条目各自承载逐器门控层真值与
// 对应侧代理态，再查 console().status()/file().status() 复核两套主闸态，
// 两层一起看全。
// 场景 6 showArmLogCleanup  [file().remove() + 惰性重建]
// 收班清档：remove() 同名清 console+file 两表（返回各清了几条）、磁盘
// .log 保留；main 删除后再写自动重建（按名惰性创建）。
//
// tag 规划（arm.demo 叙事之外，演示对象按业务分层）：
// main  默认 tag（未显式 .tag(...) 的日志归属）   框架预创建
// arm.joint   关节模块报文（场景 1/4 演示自定义 tag） 首次使用自动创建
// blackbox    安全黑匣子文件器（场景 3 创建/6 清档）  WARN/ERROR 转写落盘
// shiftlog    班次存档文件器（场景 4 创建/6 清档）    全级别存档落盘

#include <filesystem>
#include <fstream>
#include <functional>
#include <sstream>
#include <string>

namespace fs = std::filesystem;

#include "yomk/log/YomkLoggerApi.h"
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
// 日志调用的结果行自带流向证据：代理消费 msg="ok"、放行 msg="success"。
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
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// ResStatus 版结果行：门面 API 发射/变更终结直接返回三态（失败原因经错误日志承载，无 msg）
static void logResp(const std::string& api, yomk::payload::ResStatus status)
{
    const char* name = status == yomk::payload::ResStatus::Succeeded ? "ResStatus::Succeeded"
                     : status == yomk::payload::ResStatus::Failed    ? "ResStatus::Failed"
                                                                    : "ResStatus::Invalid";
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("[" + api + "] status: " + name);
}

// 操作日志（模板版）：先打"开始执行 {操作}"，再真正调用，最后打结果行——
// 操作是用户视角的业务动作（一个接口调用，或多个接口调用组合成的完整动作），
// 结果行标注本次接口调用；被演示的日志行（控制台）夹在开始行与结果行之间，
// 归属一目了然，读者顺着日志读即可理解，无需回看代码。
// 门面 API 变更终结返回 ResStatus，内省查询返回 yomk::payload::Response，
// 模板使两类返回各自路由到对应 logResp 重载
template <typename F>
static auto logAction(const std::string& op, const std::string& api, F&& call)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("开始执行 " + op);
    auto resp = call();
    logResp(api, resp);
    return resp;
}

// 操作开始行（返回值需要定制展开的动作，如 LOGGER_INFO_* / 文件回读）：
// 由调用处随后打结果行
static void logAction(const std::string& op)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("开始执行 " + op);
}

// 自省结果展开：单个日志器 LoggerEntryInfo 的字段逐行展示（名称行 + type/状态行），
// info 与 all() 共用；console 条目状态段单行承载五开关
static void logLoggerInfo(const std::string& api, const yomk::payload::LoggerEntryInfo& info)
{
    std::ostringstream oss;
    oss << "[" << api << "] - " << info.loggerName;
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());

    oss.str("");
    oss << "[" << api << "]     type: " << info.type;
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());

    if (info.type == "file")
    {
        oss.str("");
        oss << "[" << api << "]     dir: " << info.dir;
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
        return;
    }
    const yomk::payload::LoggerStatus& state = info.loggerStatus;
    oss.str("");
    oss << "[" << api << "]     state: debug=" << (state.debugOn ? "on" : "off")
        << " info=" << (state.infoOn ? "on" : "off") << " warn=" << (state.warnOn ? "on" : "off")
        << " error=" << (state.errorOn ? "on" : "off") << " proxy=" << (state.proxyOn ? "on" : "off");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
}

// loggers() 清单行：日志器名列表逐行展示（" - " 无序列表风格）
static void logLoggerLine(const std::string& api, const std::string& loggerName)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("[" + api + "] - " + loggerName);
}

// 自证结论：期望与实际写在同一行，读者无需查源码即可确认框架行为
static void logVerify(const std::string& text)
{
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("[验证] " + text);
}

// 回读 .log 文件逐行输出（arm.demo tag）——眼见为实的落盘验证，零 std::cout
static void logFileContent(const fs::path& path)
{
    std::ifstream logFile(path);
    std::string line;
    while (std::getline(logFile, line))
    {
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("| " + line);
    }
}

// ---------------------------------------------------------------------------
// 控制台日志代理（场景 3）：关键事件转写黑匣子文件后消费、DEBUG 噪声消化、INFO 放行。
// 框架每写一条控制台日志先过本回调：返回 false 日志被消费（不再默认输出），
// 返回 true 放行继续框架默认打印。回调在调用方线程同步执行，内部只走文件日志
// （文件路径不经过代理，无递归），不可再打控制台日志。
// ---------------------------------------------------------------------------
bool blackboxProxy(const yomk::payload::LogOpts& log)
{
    // WARN/ERROR 关键事件：预拼一行（原文 + tag）转写黑匣子，控制台不再输出
    if (log.level == yomk::payload::LogLevel::Warn || log.level == yomk::payload::LogLevel::Error)
    {
        std::ostringstream oss;
        oss << log.content << " (tag: " << log.tag << ")";
        if (log.level == yomk::payload::LogLevel::Warn)
        {
            yomk::log(YOMK_LOG_LOC).to_file("blackbox").warn(oss.str());
        }
        else
        {
            yomk::log(YOMK_LOG_LOC).to_file("blackbox").error(oss.str());
        }
        return false;
    }
    // DEBUG 噪声：直接消费丢弃
    if (log.level == yomk::payload::LogLevel::Debug)
    {
        return false;
    }
    // 其余（INFO）：放行，继续框架默认输出
    return true;
}

// ---------------------------------------------------------------------------
// 文件日志代理（场景 3）：拦截 DEBUG 噪声不落盘、其余放行走默认落盘。
// 框架每写一条文件日志先过本回调（先于文件器查找与级别门控）：返回 false 该条
// 不写入内存缓冲，返回 true 穿透继续默认落盘。回调在调用方线程同步执行，
// 内部不要再写文件日志（会重入本代理），语义与控制台代理对称、相互独立。
// ---------------------------------------------------------------------------
bool fileDebugProxy(const yomk::payload::LogOpts& log)
{
    return log.level != yomk::payload::LogLevel::Debug;  // 仅拦截 DEBUG，其余放行
}

// ---------------------------------------------------------------------------
// 6 个场景小示例：每个函数独立小闭环，可单独阅读；main 按产线班次顺序编排。
// 文件器流转：blackbox/shiftlog 场景 3/4 创建，场景 6 一并清档。
// ---------------------------------------------------------------------------

// 场景 1：班前点检报文分级（四级 + tag 分层）
static void showArmLogLevels()
{
    logScene(
        1,
        "班前点检报文分级",
        "log().info/warn/error/debug + .tag(...) 版",
        "班前点检报文按紧迫度分级：DEBUG 轨迹详单、INFO 流程通报、WARN 隐患预警、"
        "ERROR 故障告警——输出格式 [时间] [级别] [tag] [行号] 内容，[行号] 由域入口自动捕获定位调用处。");

    // 默认 tag：main（框架预创建，未显式 .tag(...) 的日志均归属它）
    logAction("记录轨迹详单（DEBUG）", "log().debug", [&] { return yomk::log(YOMK_LOG_LOC).debug("插补周期 4ms，指令缓冲占用 12%"); });
    logAction("记录流程通报（INFO）", "log().info", [&] { return yomk::log(YOMK_LOG_LOC).info("班前点检通过：产线就绪，工单 W-1024 下发"); });
    logAction("上报隐患预警（WARN）", "log().warn", [&] { return yomk::log(YOMK_LOG_LOC).warn("减速器油温 68℃，接近 70℃ 预警线"); });
    logAction("上报故障告警（ERROR）", "log().error", [&] { return yomk::log(YOMK_LOG_LOC).error("j2 轴伺服过流，已触发保护区急停"); });
    logVerify("四条日志级别字段各异、[行号] 即调用处：被演示的日志行夹在开始行与结果行之间，归属一目了然");

    // 自定义 tag：arm.joint（tag 兼容双填兼作日志器名，首次使用自动创建）
    logAction("关节模块记录到位通报（tag 版 INFO）", "log().tag(...).info arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").info("j1 轴到位，定位偏差 0.02mm"); });
    logAction("关节模块记录电流详单（tag 版 DEBUG）", "log().tag(...).debug arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").debug("j1 轴电流 3.2A，力矩 12Nm"); });
    logAction("关节模块上报温升预警（tag 版 WARN）", "log().tag(...).warn arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").warn("j2 轴温升 15℃/min，建议降速"); });
    logAction("关节模块上报通信故障（tag 版 ERROR）", "log().tag(...).error arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").error("j3 轴编码器通信超时 200ms"); });
    logVerify("tag 随记录显示且兼作日志器名（首次使用自动创建）：arm.joint 报文与叙事 arm.demo 按分层阅读");
}

// 场景 2：产线静默模式（四级别逐级全关 -> 逐级恢复）
// 注：级别关闭期间 INFO 叙事同样被抑制——空窗由 WARN/ERROR 锚点桥接，这本身
// 就是"开关只抑制输出、调用始终成功"的现场演示
static void showArmSilentMode()
{
    logScene(
        2,
        "产线静默模式",
        "log_mgr() console 门控 enable/disable（主闸/具名）+ console().status() + info",
        "夜间无人值守降噪：四级别逐级全关（调用仍返回 ResStatus::Succeeded，仅输出被抑制），"
        "空窗段无任何控制台输出；恢复后单查状态段复查五开关全 on。");

    // 先关 DEBUG 详单（最常用的降噪手段）
    logAction("关闭 DEBUG 详单（产线静默）", "console().level(Debug).disable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Debug).disable(); });
    logVerify("随后的 DEBUG 调用（静默段）仍返回 ResStatus::Succeeded 但不再输出：级别开关只抑制输出、不影响调用成功");

    yomk::log(YOMK_LOG_LOC).tag("arm.demo").warn("继续降噪：INFO/WARN/ERROR 也将逐级关闭，空窗期间操作照常执行");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").error("最后一条可见日志：ERROR 关闭后全静默，恢复后汇报空窗详情");

    logAction("关闭 INFO 流程通报", "console().level(Info).disable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Info).disable(); });
    logAction("关闭 WARN 隐患预警", "console().level(Warn).disable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Warn).disable(); });
    logAction("关闭 ERROR 故障告警", "console().level(Error).disable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Error).disable(); });

    // 全静默段：以下 4 条调用成功返回 ResStatus::Succeeded，控制台一行都不出现
    yomk::log(YOMK_LOG_LOC).info("你看不到我：INFO 已关闭");
    yomk::log(YOMK_LOG_LOC).warn("你看不到我：WARN 已关闭");
    yomk::log(YOMK_LOG_LOC).error("你看不到我：ERROR 已关闭");
    yomk::log(YOMK_LOG_LOC).debug("你看不到我：DEBUG 已关闭");

    // 恢复：ERROR/INFO 先裸调恢复（INFO 回归后叙事锚点可见），随后逐级恢复
    yomk::log_mgr().console().level(yomk::payload::LogLevel::Error).enable();
    yomk::log_mgr().console().level(yomk::payload::LogLevel::Info).enable();
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("静默解除：空窗期间已按序执行 OFF_INFO/WARN/ERROR 与 4 条演示调用，全部返回 ResStatus::Succeeded——"
        "恢复 WARN/DEBUG 后复查");
    logAction("恢复 WARN 隐患预警", "console().level(Warn).enable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Warn).enable(); });
    logAction("恢复 DEBUG 详单", "console().level(Debug).enable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Debug).enable(); });

    logAction("复查 main 开关状态");
    yomk::payload::Response resp = yomk::log_mgr().console("main").info();
    logResp("console(main).info()", resp);
    auto info = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfo>(resp.data);
    if (info)
    {
        logLoggerInfo("info", info->d);
    }
    logVerify("五开关全 on：无参 OFF/ON 作用于全局主闸，状态段报逐器门控层真值（本段未用具名开关，两者一致）");

    // 逐器静默：具名开关仅门控单个日志器，全局主闸不受影响（两层归因现场演示）
    logAction("逐器静默：仅关闭 arm.joint 的 INFO（具名关断）", "console(arm.joint).level(Info).disable()",
        [&] { return yomk::log_mgr().console("arm.joint").level(yomk::payload::LogLevel::Info).disable(); });
    logAction("关节模块上报工位动态（INFO，arm.joint 已被具名关断）", "log().tag(...).info arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").info("工位 A 首件下线（本条仅 arm.joint 静默，你看不到）"); });
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("arm.joint 已逐器静默：arm.demo 叙事与 main 输出不受影响（对照锚点）");

    logAction("复查全局主闸状态");
    yomk::payload::Response gResp = yomk::log_mgr().console().status();
    logResp("console().status()", gResp);
    auto gs = yomk::msgs::unpack<yomk::msgs::LoggerStatus>(gResp.data);
    if (gs)
    {
        std::ostringstream oss;
        oss << "[console().status()] 主闸: debug=" << (gs->d.debugOn ? "on" : "off")
            << " info=" << (gs->d.infoOn ? "on" : "off") << " warn=" << (gs->d.warnOn ? "on" : "off")
            << " error=" << (gs->d.errorOn ? "on" : "off") << " proxy=" << (gs->d.proxyOn ? "on" : "off");
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    }
    yomk::payload::Response jResp = yomk::log_mgr().console("arm.joint").info();
    auto jInfo = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfo>(jResp.data);
    if (jInfo)
    {
        logLoggerInfo("info arm.joint", jInfo->d);
    }
    logVerify("主闸 info=on 而条目 info=off——两层状态各自真实呈现：输出被关是逐器层所致，具名 ON 即恢复");
    logAction("逐器恢复：仅重开 arm.joint 的 INFO（具名恢复）", "console(arm.joint).level(Info).enable()",
        [&] { return yomk::log_mgr().console("arm.joint").level(yomk::payload::LogLevel::Info).enable(); });
    logAction("关节模块恢复上报（INFO，输出回归）", "log().tag(...).info arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).tag("arm.joint").info("arm.joint INFO 已恢复，报文重新可见"); });
}

// 场景 3：安全黑匣子（控制台日志代理：消费与放行）
static void showArmBlackbox(const std::string& logDir)
{
    logScene(
        3,
        "安全黑匣子",
        "console().proxy / file().proxy / file().create / flush",
        "关键事件不能只留控制台：安装代理后每条控制台日志先过回调——WARN/ERROR "
        "转写黑匣子文件后消费、DEBUG 噪声就地消化、INFO 放行，结果行 msg 区分"
        "消费与放行；文件代理同款语义作用于文件写入，两套代理相互独立。");

    logAction(
        "创建安全黑匣子文件器 blackbox", "dir(...).file(blackbox).create()", [&] { return yomk::log_mgr().dir(logDir).file("blackbox").create(); });
    logAction("安装控制台日志代理", "console().proxy(blackboxProxy).apply()", [&] { return yomk::log_mgr().console().proxy(blackboxProxy).apply(); });

    logAction("上报班中通报（INFO，代理放行）", "log().info", [&] { return yomk::log(YOMK_LOG_LOC).info("工位 A 完成工单 W-1024 首件下线"); });
    logAction("记录调试详单（DEBUG，代理消费）", "log().debug", [&] { return yomk::log(YOMK_LOG_LOC).debug("视觉对位耗时 320ms，阈值 500ms"); });
    logAction("上报隐患预警（WARN，代理转写黑匣子）", "log().warn", [&] { return yomk::log(YOMK_LOG_LOC).warn("工位 B 气压 0.52MPa，低于额定 0.6MPa"); });
    logAction("上报故障告警（ERROR，代理转写黑匣子）", "log().error", [&] { return yomk::log(YOMK_LOG_LOC).error("传送带电机堵转，工位 C 停机"); });
    logVerify(
        "结果行 msg 自证去向：放行 msg=success.、消费 msg=console log proxy is success.——"
        "4 条演示中仅 INFO 出现在控制台，WARN/ERROR 已转写黑匣子");

    logAction("查看代理安装状态");
    yomk::payload::Response resp = yomk::log_mgr().console("main").info();
    logResp("console(main).info()", resp);
    auto proxyInfo = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfo>(resp.data);
    if (proxyInfo)
    {
        logLoggerInfo("info", proxyInfo->d);
    }
    logVerify("state 段 proxy=on：代理是框架全局单点，接管全部控制台日志");

    logAction("刷盘安全黑匣子", "file(blackbox).flush()", [&] { return yomk::log_mgr().file("blackbox").flush(); });
    logAction("回读黑匣子文件验证转写");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("---- blackbox.log 内容 ----");
    logFileContent(fs::path(logDir) / "blackbox.log");
    logVerify("blackbox.log 仅 2 条关键事件（WARN/ERROR）：黑匣子只留关键事件，噪声就地消化");

    logAction("卸载代理恢复默认输出", "console().proxy(nullptr).apply()", [&] { return yomk::log_mgr().console().proxy(nullptr).apply(); });
    logAction("复查代理状态");
    resp = yomk::log_mgr().console("main").info();
    logResp("console(main).info()", resp);
    auto offInfo = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfo>(resp.data);
    if (offInfo)
    {
        logLoggerInfo("info", offInfo->d);
    }
    logVerify("proxy 回到 off：传 nullptr 即卸载，控制台恢复框架默认输出格式");

    // 文件代理段：同一套拦截语义作用在文件写入路径，file().status() 单查文件侧状态
    logAction("安装文件日志代理", "file().proxy(fileDebugProxy).apply()", [&] { return yomk::log_mgr().file().proxy(fileDebugProxy).apply(); });
    resp = yomk::log_mgr().file().status();
    logResp("file().status()", resp);
    auto fgs = yomk::msgs::unpack<yomk::msgs::LoggerStatus>(resp.data);
    if (fgs)
    {
        std::ostringstream oss;
        oss << "[file().status()] 文件主闸: debug=" << (fgs->d.debugOn ? "on" : "off")
            << " info=" << (fgs->d.infoOn ? "on" : "off") << " warn=" << (fgs->d.warnOn ? "on" : "off")
            << " error=" << (fgs->d.errorOn ? "on" : "off") << " proxy=" << (fgs->d.proxyOn ? "on" : "off");
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    }
    logAction("记录调试详单（DEBUG，文件代理拦截）", "log().to_file(...).debug blackbox", [&] { return yomk::log(YOMK_LOG_LOC).to_file("blackbox").debug("视觉对位耗时 350ms，阈值 500ms"); });
    logAction("卸载文件代理恢复落盘", "file().proxy(nullptr).apply()", [&] { return yomk::log_mgr().file().proxy(nullptr).apply(); });
    logAction("卸载后记录调试详单（DEBUG，穿透落盘）", "log().to_file(...).debug blackbox", [&] { return yomk::log(YOMK_LOG_LOC).to_file("blackbox").debug("卸载代理后此行正常写入缓冲"); });
    logVerify("proxy=on 时 DEBUG 被拦（msg=file log proxy is success.）、nullptr 卸载后 DEBUG 恢复写入——文件代理与控制台代理相互独立");
}

// 场景 4：班次存档（文件日志：缓冲、刷盘、与控制台独立）
static void showArmShiftLog(const std::string& logDir)
{
    logScene(
        4,
        "班次存档",
        "log().to_file(...).info/warn/error/debug + .tag(...) 版 + log_mgr() 门控 enable/disable + file().status()",
        "全级别班次存档：to_file(...) 系列写入内存缓冲，flush() 显式刷盘到 dir/name.log；"
        "文件开关与控制台开关两套相互独立——控制台 DEBUG 全关期间文件 DEBUG 照常"
        "落盘，文件具名关断期间条目静默吞条（msg 仍 success.），落盘与否回读实证。");

    logAction(
        "创建班次存档文件器 shiftlog", "dir(...).file(shiftlog).create()", [&] { return yomk::log_mgr().dir(logDir).file("shiftlog").create(); });

    // 默认 tag 写入（内容前缀仅 [行号]）
    logAction("存档流程通报（INFO）", "log().to_file(...).info shiftlog", [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").info("班次开始，工单 W-1024 就绪"); });
    logAction("存档隐患预警（WARN）", "log().to_file(...).warn shiftlog", [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").warn("工位 A 气压 0.55MPa，低于额定 0.6"); });
    logAction("存档故障告警（ERROR）", "log().to_file(...).error shiftlog", [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").error("工位 B 视觉检测连续 3 次超时"); });
    logAction("存档节拍详单（DEBUG）", "log().to_file(...).debug shiftlog", [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").debug("节拍 12.4s/件，缓存占用 31%"); });

    // 自定义 tag 写入（内容前缀 [tag] [行号]，文件内区分模块）
    logAction("关节模块存档插补通报（tag 版 INFO）", "log().to_file(...).tag(...).info shiftlog arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").tag("arm.joint").info("j1 轴完成 1200 次插补"); });
    logAction("关节模块存档温升预警（tag 版 WARN）", "log().to_file(...).tag(...).warn shiftlog arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").tag("arm.joint").warn("j2 轴温度 71℃，建议班后保养"); });
    logAction("关节模块存档力矩超限告警（tag 版 ERROR）", "log().to_file(...).tag(...).error shiftlog arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").tag("arm.joint").error("j3 轴力矩超限 118%"); });
    logAction("关节模块存档间隙补偿详单（tag 版 DEBUG）", "log().to_file(...).tag(...).debug shiftlog arm.joint",
        [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").tag("arm.joint").debug("j4 轴反向间隙补偿 0.03mm"); });

    // 交叉验证：控制台 DEBUG 全关期间，文件 DEBUG 照常落盘
    logAction("关闭 DEBUG 详单（交叉验证）", "console().level(Debug).disable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Debug).disable(); });
    logAction("开关关闭期间存档详单（DEBUG）", "log().to_file(...).debug shiftlog",
        [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").debug("交叉验证：控制台 DEBUG 已关，此行仍应落盘"); });
    logAction("恢复 DEBUG 详单", "console().level(Debug).enable()", [&] { return yomk::log_mgr().console().level(yomk::payload::LogLevel::Debug).enable(); });

    // 存档静默段：文件具名关断期间 INFO 静默吞条（msg 仍 success.），文件主闸仍 on——两层归因
    logAction("存档静默：具名关断 shiftlog 的 INFO", "file(shiftlog).level(Info).disable()", [&] { return yomk::log_mgr().file("shiftlog").level(yomk::payload::LogLevel::Info).disable(); });
    logAction("静默期间存档通报（INFO，被门控吞掉）", "log().to_file(...).info shiftlog", [&] { return yomk::log(YOMK_LOG_LOC).to_file("shiftlog").info("静默期间此行不应落盘"); });
    yomk::payload::Response resp = yomk::log_mgr().file().status();
    logResp("file().status()", resp);
    auto fgs = yomk::msgs::unpack<yomk::msgs::LoggerStatus>(resp.data);
    if (fgs)
    {
        std::ostringstream oss;
        oss << "[file().status()] 文件主闸 info=" << (fgs->d.infoOn ? "on" : "off")
            << " proxy=" << (fgs->d.proxyOn ? "on" : "off") << "（主闸仍 on：缺席归因逐器门控层）";
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    }
    logVerify("文件主闸仍全 on：INFO 缺席归因逐器门控层，两层状态各自真实呈现");
    logAction("恢复 shiftlog 的 INFO", "file(shiftlog).level(Info).enable()", [&] { return yomk::log_mgr().file("shiftlog").level(yomk::payload::LogLevel::Info).enable(); });

    logAction("显式刷盘班次存档", "file(shiftlog).flush()", [&] { return yomk::log_mgr().file("shiftlog").flush(); });
    logAction("回读班次存档文件");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("---- shiftlog.log 内容 ----");
    logFileContent(fs::path(logDir) / "shiftlog.log");
    logVerify("9 条四级双 tag 落盘、静默段 INFO 缺席：文件开关只影响文件写入，与控制台开关相互独立（写缓冲在先、显式 WRITE 落盘在后）");
}

// 场景 5：日志系统运维面板（内省三件套 + 全局主闸态单查）
static void showArmLoggerDashboard()
{
    logScene(
        5,
        "日志系统运维面板",
        "console().loggers / file().loggers / info / all + console()/file().status()",
        "班中巡检日志系统：console().loggers()/file().loggers() 按侧拉取日志器名清单（字典序）；info() 按侧"
        "单查结构化 LoggerEntryInfo（两表允许同名，须精确指定）；all() 全量导出——"
        "框架只回结构化数据，展示格式由用户定义；末尾 console().status()/file().status()"
        "分流单查控制台/文件两套主闸态，与条目逐器真值两层一起看全。");

    logAction("巡检控制台日志器清单");
    yomk::payload::Response consoleResp = yomk::log_mgr().console().loggers();
    logResp("console().loggers()", consoleResp);
    auto consoleArr = yomk::msgs::unpack<yomk::msgs::StringArray>(consoleResp.data);
    if (consoleArr)
    {
        for (const auto& loggerName : consoleArr->d)
        {
            logLoggerLine("loggers()", loggerName);
        }
    }
    logVerify("main（预创建）与 arm.demo/arm.joint（tag 惰性创建）均在列：清单按名字字典序排列");

    logAction("巡检文件日志器清单");
    yomk::payload::Response fileResp = yomk::log_mgr().file().loggers();
    logResp("file().loggers()", fileResp);
    auto fileArr = yomk::msgs::unpack<yomk::msgs::StringArray>(fileResp.data);
    if (fileArr)
    {
        for (const auto& loggerName : fileArr->d)
        {
            logLoggerLine("loggers()", loggerName);
        }
    }
    logVerify("blackbox 与 shiftlog 在列：控制台与文件是两张独立的日志器表");

    logAction("单查班次存档器 shiftlog");
    yomk::payload::Response resp = yomk::log_mgr().file("shiftlog").info();
    logResp("file(shiftlog).info()", resp);
    auto shiftInfo = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfo>(resp.data);
    if (shiftInfo)
    {
        logLoggerInfo("info", shiftInfo->d);
    }
    logVerify("type=file、dir 承载日志目录：msg 恒 \"ok\"，数据走 data 结构化包");

    logAction("单查未注册日志器 ghost");
    resp = yomk::log_mgr().console("ghost").info();
    logResp("console(ghost).info()", resp);
    logVerify("未注册名字 -> ResStatus::Failed(logger not found.)：not-found 是框架统一惯例");

    logAction("全量导出日志器状态");
    resp = yomk::log_mgr().all();
    logResp("all()", resp);
    auto allArr = yomk::msgs::unpack<yomk::msgs::LoggerEntryInfoList>(resp.data);
    if (allArr)
    {
        for (const auto& info : allArr->d)
        {
            logLoggerInfo("all()", info);
        }
    }
    logVerify("console/file 条目各自报逐器门控层真值（未做具名开关恒全 on）与对应侧代理态——两层归因的条目侧");

    // 全局主闸态单查：ALL 条目报逐器真值，主闸态经 console().status()/file().status() 分侧独立承载，两层一起看全
    logAction("复查控制台侧全局主闸状态");
    resp = yomk::log_mgr().console().status();
    logResp("console().status()", resp);
    auto gs = yomk::msgs::unpack<yomk::msgs::LoggerStatus>(resp.data);
    if (gs)
    {
        std::ostringstream oss;
        oss << "[console().status()] 主闸: debug=" << (gs->d.debugOn ? "on" : "off")
            << " info=" << (gs->d.infoOn ? "on" : "off") << " warn=" << (gs->d.warnOn ? "on" : "off")
            << " error=" << (gs->d.errorOn ? "on" : "off") << " proxy=" << (gs->d.proxyOn ? "on" : "off");
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    }
    logAction("复查文件侧全局主闸状态");
    resp = yomk::log_mgr().file().status();
    logResp("file().status()", resp);
    auto fgs = yomk::msgs::unpack<yomk::msgs::LoggerStatus>(resp.data);
    if (fgs)
    {
        std::ostringstream oss;
        oss << "[file().status()] 文件主闸: debug=" << (fgs->d.debugOn ? "on" : "off")
            << " info=" << (fgs->d.infoOn ? "on" : "off") << " warn=" << (fgs->d.warnOn ? "on" : "off")
            << " error=" << (fgs->d.errorOn ? "on" : "off") << " proxy=" << (fgs->d.proxyOn ? "on" : "off");
        yomk::log(YOMK_LOG_LOC).tag("arm.demo").info(oss.str());
    }
    logVerify("条目逐器真值 + 两侧主闸态独立单查：两套主闸/两套代理各自真实呈现，输出与落盘归因唯一（条目 off 是逐器层所致、条目 on 而无输出查对应侧主闸）");
}

// 场景 6：收班清档（DELETE 两表清理、磁盘保留、惰性重建）
static void showArmLogCleanup(const std::string& logDir)
{
    logScene(
        6,
        "收班清档",
        "file().remove() + 惰性重建",
        "收班下线文件器与默认日志器：remove() 按名同时清理 console+file 两表并返回"
        "各清了几条，磁盘 .log 文件保留（数据保全归调用方）；删除后再写自动重建。");

    logAction("清档安全黑匣子 blackbox", "file(blackbox).remove()", [&] { return yomk::log_mgr().file("blackbox").remove(); });
    logAction("清档班次存档 shiftlog", "file(shiftlog).remove()", [&] { return yomk::log_mgr().file("shiftlog").remove(); });
    logVerify("msg=removed console:0 file:1：blackbox 只在 file 表，remove() 报告两表各自清理数");

    logAction("清档未注册日志器 ghost", "file(ghost).remove()", [&] { return yomk::log_mgr().file("ghost").remove(); });
    logVerify("两表均未命中 -> ResStatus::Failed(logger not found.)：not-found 是框架统一惯例");

    logAction("清档默认日志器 main", "file(main).remove()", [&] { return yomk::log_mgr().file("main").remove(); });
    logVerify("msg=removed console:1 file:0：main 只在 console 表（框架预创建）");

    logAction("回读班次存档文件确认保留");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("---- shiftlog.log 内容（日志器已删、磁盘仍在） ----");
    logFileContent(fs::path(logDir) / "shiftlog.log");
    logVerify("remove() 只清内存表：磁盘 .log 文件保留，数据保全归调用方");

    logAction("再写默认日志（验证惰性重建）", "log().info", [&] { return yomk::log(YOMK_LOG_LOC).info("main recreated on demand"); });
    logAction("复查控制台清单确认重建");
    yomk::payload::Response resp = yomk::log_mgr().console().loggers();
    logResp("console().loggers()", resp);
    auto consoleArr = yomk::msgs::unpack<yomk::msgs::StringArray>(resp.data);
    if (consoleArr)
    {
        for (const auto& loggerName : consoleArr->d)
        {
            logLoggerLine("loggers()", loggerName);
        }
    }
    logVerify("main 回归清单：日志器按名惰性创建，无需手动注册；班次结束，arm.demo 叙事仍在");
}

int main(int argc, char* argv[])
{
    ConsoleUtf8::setup();  // Windows 控制台按 UTF-8 解码中文（重定向输出不受影响）
    // 初始化框架（内置日志服务 /YomkLogger 随之自动启动，main 预创建）
    yomk::server().init();

    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("机械臂产线 x YomkLogger 示例：一次班次贯穿 6 个场景，覆盖全部日志 API");
    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("日志按 tag 分层：arm.demo=叙事与结果 / main=默认日志器 / "
        "arm.joint=关节模块（演示自定义 tag）/ blackbox、shiftlog=文件器");

    // 日志目录：当前工作目录下的 logs/（场景 3/4 创建文件日志器使用，目录由
    // 框架自动创建；与 docs/YomkLogger.md 示例的 dir("./logs") 同名）。不解析 argv[0]——裸名/相对路径启动时 canonical 解析不到
    // 真实路径会抛 filesystem_error，直接用 cwd 即可在启动控制台所在目录落盘
    const std::string logDir = (fs::current_path() / "logs").string();

    showArmLogLevels();
    showArmSilentMode();
    showArmBlackbox(logDir);
    showArmShiftLog(logDir);
    showArmLoggerDashboard();
    showArmLogCleanup(logDir);

    yomk::log(YOMK_LOG_LOC).tag("arm.demo").info("========== 示例结束：按回车退出 ==========");
    getchar();

    return 0;
}
