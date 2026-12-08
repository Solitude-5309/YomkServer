// Logger 模块 ConsoleLogger/FileLogger 类直连白盒测试
//
// 覆盖内容（2 个类，18 组用例 56 断言）：
// ConsoleLogger：
// 1. 默认名 "main"、setName/getName
// 2. 六级别输出（级别标签 [TRACE]/[DEBUG]/[INFO ]/[WARN ]/[ERROR]/[FATAL] + [名/tag] + 内容）
// 3. 非法级别 default 降级：log(LogLevel(99)) →
// "unknown log level 99, fallback to Info" WARN 提示 + 降级 Info 输出
// 4. 时间戳格式 [YYYY-MM-DD HH:MM:SS.mmm]
// 5. 超长名（4096）与空内容
// 5a. tag 显示语义：tag 非空显示 [tag]、空 tag 回退 [日志器名]
// 14. 级别门控（门控下沉新增）：14a 新实例六级默认全开；14b setLevelOn 关断隔离
// （isLevelOn 反查 + 关断级别无输出、其余级别不受影响）；14c 恢复输出；
// 14d unknown 级别按 Info 门控（关 Info 后 log(99) 门控层直接丢弃，无降级提示）
// FileLogger：
// 6. 默认名、setName/setDir/getDir
// 7. init 建多级目录 + 空日志文件，返回 true（bool 语义）
// 8. log 六级别入缓冲（write 前不落盘）；非法级别 default 降级 Info 入缓冲
// 9. write 追加落盘后清空流（二次 write 文件不增长）
// 10. 空流 write 不触碰文件；空内容 log 仍成行；1MB 超长内容往返
// 11. 析构自动 write（缓冲落盘）
// 12. write 打不开文件分支（dir 为普通文件路径）：错误提示 + 流保留不丢，
// setDir 恢复有效目录后补写成功
// 13. init 对不可创建目录（/proc 下嵌套路径）
// 返回 false 不抛异常，错误提示含 fs error 信息；dir 为普通文件时
// 走 ofstream 打开失败分支（false + create log file failed）
// 13a. tag 前缀语义：tag 非空行内追加 [tag] 段、空 tag 不加前缀
// 15. 级别门控（门控下沉新增）：15a 新实例六级默认全开；15b setLevelOn 关断隔离
// （isLevelOn 反查 + 关断级别不落盘、其余级别不受影响）；15c 恢复落盘；
// 15d unknown 级别按 Info 门控（关 Info 后 log(99) 门控层直接丢弃，无降级提示）
//
// 说明：ConsoleLogger/FileLogger 为库内部实现类，符号已从 libYomkServer.so 导出
// （nm -D 核实），测试侧经源码模块 include 路径直连构造，不经框架单例
// （无 yomk::server().init()，两自包含类不依赖服务器）。cout 断言用"唯一 marker +
// rdbuf 捕获"。异常安全说明：两类无裸资源（string/stringstream/mutex
// 自管理），bad_alloc 注入书面豁免。
//
// 风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <windows.h>  // getpid 等价: GetCurrentProcessId（Windows 无 unistd.h）
#else
#include <unistd.h>
#endif

#include <cstdint>

#include <cstdio>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <sstream>
#include <string>

#include "ConsoleLogger.h"
#include "FileLogger.h"
#include "yomk/YomkDiag.h"

namespace fs = std::filesystem;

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

// RAII 捕获 std::cout：构造换 rdbuf，析构还原（对库侧 std::cout 同样生效）
class CoutCapture
{
public:
    CoutCapture() : m_old(std::cout.rdbuf(m_ss.rdbuf())) {}
    ~CoutCapture() { std::cout.rdbuf(m_old); }
    std::string str() const { return m_ss.str(); }

private:
    std::stringstream m_ss;
    std::streambuf* m_old;
};

// 读取文件全部内容；打开失败以 ok 出参标记
static std::string readFile(const fs::path& path, bool& ok)
{
    std::ifstream ifs(path);
    ok = ifs.is_open();
    std::stringstream ss;
    ss << ifs.rdbuf();
    return ss.str();
}

// 时间戳格式粗校验："[dddd-dd-dd dd:dd:dd.ddd]"（不锁定具体日期值）
static bool checkTimeFormat(const std::string& line)
{
    auto isDigit = [](char c) { return c >= '0' && c <= '9'; };
    if (line.size() < 25 || line[0] != '[' || line[24] != ']')
    {
        return false;
    }
    for (int i = 1; i <= 23; ++i)
    {
        switch (i)
        {
            case 5:
            case 8:
                if (line[i] != '-')
                    return false;
                break;
            case 11:
                if (line[i] != ' ')
                    return false;
                break;
            case 14:
            case 17:
                if (line[i] != ':')
                    return false;
                break;
            case 20:
                if (line[i] != '.')
                    return false;
                break;
            default:
                if (!isDigit(line[i]))
                    return false;
                break;
        }
    }
    return true;
}

// 测试临时根：run_tests.sh 注入（test/test_logs/tmp），独立运行回退 /tmp
// 进程唯一标识（临时目录名去重用）:跨平台封装,Windows 无 unistd.h/getpid
static std::uint32_t testProcessId()
{
#ifdef _WIN32
    return ::GetCurrentProcessId();
#else
    return static_cast<std::uint32_t>(::getpid());
#endif
}

static fs::path testTmpRoot()
{
    const char* env = std::getenv("YOMK_TEST_TMP_ROOT");
    return (env && *env) ? fs::path(env) : fs::temp_directory_path();
}

int main()
{
    fs::path tmpDir = testTmpRoot() / ("yomk_logger_direct_lg1_" + std::to_string(testProcessId()));
    std::error_code ec;
    fs::create_directories(tmpDir, ec);
    YOMK_TEST_CHECK(!ec, "临时目录创建成功: " + tmpDir.string());

    // ============ ConsoleLogger 直连 ============
    {
        ConsoleLogger logger;
        YOMK_TEST_CHECK(logger.getName() == "main", "ConsoleLogger 默认名 main");
        logger.setName("lg1_direct_console");
        YOMK_TEST_CHECK(logger.getName() == "lg1_direct_console", "setName/getName 往返一致");

        // 六级别输出：级别标签 + [名] + 内容（TRACE/FATAL 为六等级扩展新增）
        {
            CoutCapture cap;
            logger.log(ConsoleLogger::LogLevel::Trace, "", "lg1_dc_trace_marker");
            logger.log(ConsoleLogger::LogLevel::Debug, "", "lg1_dc_debug_marker");
            logger.log(ConsoleLogger::LogLevel::Info, "", "lg1_dc_info_marker");
            logger.log(ConsoleLogger::LogLevel::Warn, "", "lg1_dc_warn_marker");
            logger.log(ConsoleLogger::LogLevel::Error, "", "lg1_dc_error_marker");
            logger.log(ConsoleLogger::LogLevel::Fatal, "", "lg1_dc_fatal_marker");
            std::string out = cap.str();
            YOMK_TEST_CHECK(
                out.find("[TRACE] [lg1_direct_console] lg1_dc_trace_marker") != std::string::npos,
                "LogLevel::Trace 输出行格式（[TRACE] [名] 内容）");
            YOMK_TEST_CHECK(
                out.find("[DEBUG] [lg1_direct_console] lg1_dc_debug_marker") != std::string::npos,
                "LogLevel::Debug 输出行格式（[DEBUG] [名] 内容）");
            YOMK_TEST_CHECK(out.find("[INFO ] [lg1_direct_console] lg1_dc_info_marker") != std::string::npos, "LogLevel::Info 输出行格式");
            YOMK_TEST_CHECK(out.find("[WARN ] [lg1_direct_console] lg1_dc_warn_marker") != std::string::npos, "LogLevel::Warn 输出行格式");
            YOMK_TEST_CHECK(
                out.find("[ERROR] [lg1_direct_console] lg1_dc_error_marker") != std::string::npos, "LogLevel::Error 输出行格式");
            YOMK_TEST_CHECK(
                out.find("[FATAL] [lg1_direct_console] lg1_dc_fatal_marker") != std::string::npos,
                "LogLevel::Fatal 输出行格式（[FATAL] [名] 内容）");
            YOMK_TEST_CHECK(checkTimeFormat(out), "控制台行首时间戳格式 [YYYY-MM-DD HH:MM:SS.mmm]");
        }

        // 非法级别 default 降级：枚举已加 : int，99 合法非 UB；
        // YOMK_DIAG_ERROR 直写 cout 可被捕获（YOMK_TEST_CHECK 须在捕获作用域外）
        {
            std::string out;
            {
                CoutCapture cap;
                logger.log(static_cast<ConsoleLogger::LogLevel>(99), "", "lg1_dc_badlevel_marker");
                out = cap.str();
            }
            YOMK_TEST_CHECK(
                out.find("unknown log level 99, fallback to Info") != std::string::npos,
                "非法级别 99 走 default 分支（WARN 带具体数值 + 降级 Info）");
            YOMK_TEST_CHECK(
                out.find("[INFO ] [lg1_direct_console] lg1_dc_badlevel_marker") != std::string::npos,
                "非法级别降级 Info 输出 marker");
        }

        // 超长名（4096）与空内容
        {
            ConsoleLogger longLogger;
            std::string longName(4096, 'L');
            longLogger.setName(longName);
            YOMK_TEST_CHECK(longLogger.getName() == longName, "4096 字符超长名 setName/getName 一致");
            CoutCapture cap;
            longLogger.log(ConsoleLogger::LogLevel::Info, "", "");
            YOMK_TEST_CHECK(cap.str().find("[INFO ] [" + longName + "] ") != std::string::npos, "超长名 + 空内容日志正常输出");
        }
    
        // tag 显示语义：tag 非空显示 [tag]，空 tag 回退 [日志器名]
        {
            CoutCapture cap;
            logger.log(ConsoleLogger::LogLevel::Info, "lg1_dc_tag", "lg1_dc_tagged_marker");
            logger.log(ConsoleLogger::LogLevel::Info, "", "lg1_dc_fallback_marker");
            std::string out = cap.str();
            YOMK_TEST_CHECK(
                out.find("[INFO ] [lg1_dc_tag] lg1_dc_tagged_marker") != std::string::npos,
                "tag 非空显示 [tag]（tag 优先于日志器名）");
            YOMK_TEST_CHECK(
                out.find("[INFO ] [lg1_direct_console] lg1_dc_fallback_marker") != std::string::npos,
                "空 tag 回退显示 [日志器名]");
        }

        // 级别门控（门控下沉新增）：默认全开 → 关断隔离 → 恢复 → unknown 按 Info 门控
        {
            ConsoleLogger gateLogger;
            gateLogger.setName("lg1_dc_gate");
            YOMK_TEST_CHECK(
                (gateLogger.isLevelOn(ConsoleLogger::LogLevel::Trace) && gateLogger.isLevelOn(ConsoleLogger::LogLevel::Debug) &&
                 gateLogger.isLevelOn(ConsoleLogger::LogLevel::Info) && gateLogger.isLevelOn(ConsoleLogger::LogLevel::Warn) &&
                 gateLogger.isLevelOn(ConsoleLogger::LogLevel::Error) && gateLogger.isLevelOn(ConsoleLogger::LogLevel::Fatal)),
                "14a: 新实例六级别门控默认全开");

            // 14b 关断隔离：Info 关断后自身无输出，其余级别不受影响
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Info, false);
            YOMK_TEST_CHECK(!gateLogger.isLevelOn(ConsoleLogger::LogLevel::Info), "14b: isLevelOn 反查 Info 关断生效");
            YOMK_TEST_CHECK(gateLogger.isLevelOn(ConsoleLogger::LogLevel::Warn), "14b: 关断 Info 不影响其他级别");
            // YOMK_TEST_CHECK 须在捕获作用域外（否则断言输出被 rdbuf 重定向吞没，下同）
            std::string outGateOff;
            {
                CoutCapture cap;
                gateLogger.log(ConsoleLogger::LogLevel::Info, "", "lg1_dc_gate_off_marker");
                gateLogger.log(ConsoleLogger::LogLevel::Warn, "", "lg1_dc_gate_warn_marker");
                outGateOff = cap.str();
            }
            YOMK_TEST_CHECK(outGateOff.find("lg1_dc_gate_off_marker") == std::string::npos, "14b: 关断级别无输出");
            YOMK_TEST_CHECK(
                outGateOff.find("[WARN ] [lg1_dc_gate] lg1_dc_gate_warn_marker") != std::string::npos,
                "14b: 未关断级别输出不受影响");

            // 14c 恢复：重开后输出恢复
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Info, true);
            YOMK_TEST_CHECK(gateLogger.isLevelOn(ConsoleLogger::LogLevel::Info), "14c: isLevelOn 反查恢复生效");
            std::string outGateOn;
            {
                CoutCapture cap;
                gateLogger.log(ConsoleLogger::LogLevel::Info, "", "lg1_dc_gate_on_marker");
                outGateOn = cap.str();
            }
            YOMK_TEST_CHECK(
                outGateOn.find("[INFO ] [lg1_dc_gate] lg1_dc_gate_on_marker") != std::string::npos,
                "14c: 恢复后输出正常");

            // 14c-2 Trace 关断隔离：Trace 关断后自身无输出，Fatal 等其余级别不受影响，恢复后输出回归
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Trace, false);
            YOMK_TEST_CHECK(!gateLogger.isLevelOn(ConsoleLogger::LogLevel::Trace), "14c-2: isLevelOn 反查 Trace 关断生效");
            YOMK_TEST_CHECK(gateLogger.isLevelOn(ConsoleLogger::LogLevel::Fatal), "14c-2: 关断 Trace 不影响 Fatal 等其他级别");
            std::string outGateTraceOff;
            {
                CoutCapture cap;
                gateLogger.log(ConsoleLogger::LogLevel::Trace, "", "lg1_dc_gate_trace_off_marker");
                gateLogger.log(ConsoleLogger::LogLevel::Fatal, "", "lg1_dc_gate_fatal_marker");
                outGateTraceOff = cap.str();
            }
            YOMK_TEST_CHECK(outGateTraceOff.find("lg1_dc_gate_trace_off_marker") == std::string::npos, "14c-2: 关断 Trace 后无输出");
            YOMK_TEST_CHECK(
                outGateTraceOff.find("[FATAL] [lg1_dc_gate] lg1_dc_gate_fatal_marker") != std::string::npos,
                "14c-2: Fatal 输出不受 Trace 关断影响");
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Trace, true);
            std::string outGateTraceOn;
            {
                CoutCapture cap;
                gateLogger.log(ConsoleLogger::LogLevel::Trace, "", "lg1_dc_gate_trace_on_marker");
                outGateTraceOn = cap.str();
            }
            YOMK_TEST_CHECK(
                outGateTraceOn.find("[TRACE] [lg1_dc_gate] lg1_dc_gate_trace_on_marker") != std::string::npos,
                "14c-2: Trace 恢复后输出正常");

            // 14d unknown 级别按 Info 门控：关 Info 后 log(99) 在门控层直接丢弃
            // （不进入 default 降级分支，无 unknown log level 提示）；恢复后降级行为回归
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Info, false);
            std::string outGateBad;
            {
                CoutCapture cap;
                gateLogger.log(static_cast<ConsoleLogger::LogLevel>(99), "", "lg1_dc_gate_bad_marker");
                outGateBad = cap.str();
            }
            YOMK_TEST_CHECK(
                outGateBad.find("lg1_dc_gate_bad_marker") == std::string::npos &&
                    outGateBad.find("unknown log level") == std::string::npos,
                "14d: unknown 级别随 Info 门控直接丢弃（无降级提示）");
            gateLogger.setLevelOn(ConsoleLogger::LogLevel::Info, true);
            std::string outGateBad2;
            {
                CoutCapture cap;
                gateLogger.log(static_cast<ConsoleLogger::LogLevel>(99), "", "lg1_dc_gate_bad2_marker");
                outGateBad2 = cap.str();
            }
            YOMK_TEST_CHECK(
                outGateBad2.find("unknown log level 99, fallback to Info") != std::string::npos &&
                    outGateBad2.find("[INFO ] [lg1_dc_gate] lg1_dc_gate_bad2_marker") != std::string::npos,
                "14d: 恢复后 unknown 级别回归 default 分支（WARN + 降级 Info 输出）");
        }
    }

    // ============ FileLogger 直连 ============
    {
        // 默认名与 setter/getter
        FileLogger fl;
        YOMK_TEST_CHECK(fl.getName() == "main", "FileLogger 默认名 main");
        fl.setName("lg1_direct_file");
        fl.setDir((tmpDir / "fl_basic").string());
        YOMK_TEST_CHECK(
            fl.getName() == "lg1_direct_file" && fl.getDir() == (tmpDir / "fl_basic").string(),
            "setName/setDir/getDir 往返一致");

        // init：多级目录 + 空日志文件，返回 true（bool 语义）
        YOMK_TEST_CHECK(fl.init(), "init 成功返回 true（P2-b 修复后 bool 语义）");
        fs::path logFile = tmpDir / "fl_basic" / "lg1_direct_file.log";
        YOMK_TEST_CHECK(
            fs::exists(tmpDir / "fl_basic") && fs::exists(logFile) && fs::file_size(logFile, ec) == 0,
            "init 建多级目录与空日志文件");

        // log 六级别：入缓冲不落盘（Trace/Fatal 为六等级扩展新增）
        fl.log(FileLogger::LogLevel::Trace, "", "lg1_df_trace_marker");
        fl.log(FileLogger::LogLevel::Debug, "", "lg1_df_debug_marker");
        fl.log(FileLogger::LogLevel::Info, "", "lg1_df_info_marker");
        fl.log(FileLogger::LogLevel::Warn, "", "lg1_df_warn_marker");
        fl.log(FileLogger::LogLevel::Error, "", "lg1_df_error_marker");
        fl.log(FileLogger::LogLevel::Fatal, "", "lg1_df_fatal_marker");
        // 非法级别 default 降级 Info 入缓冲（随下方 write 一并落盘；
        // YOMK_TEST_CHECK 须在捕获作用域外，否则断言输出被 rdbuf 重定向吞没）
        {
            std::string outBad;
            {
                CoutCapture cap;
                fl.log(static_cast<FileLogger::LogLevel>(99), "", "lg1_df_badlevel_marker");
                outBad = cap.str();
            }
            YOMK_TEST_CHECK(
                outBad.find("unknown log level 99, fallback to Info") != std::string::npos,
                "FileLogger 非法级别 99 走 default 分支（WARN 带具体数值 + 降级 Info）");
        }
        YOMK_TEST_CHECK(fs::file_size(logFile, ec) == 0, "write 前缓冲内容不落盘（文件仍空）");

        // write：7 行落盘（六级别各一 + 非法级别降级 Info 一行），行格式与时间戳
        fl.write();
        bool readOk = false;
        std::string content = readFile(logFile, readOk);
        YOMK_TEST_CHECK(readOk, "write 后日志文件可读");
        YOMK_TEST_CHECK(
            (content.find("[TRACE] lg1_df_trace_marker") != std::string::npos &&
             content.find("[DEBUG] lg1_df_debug_marker") != std::string::npos &&
             content.find("[INFO ] lg1_df_info_marker") != std::string::npos &&
             content.find("[WARN ] lg1_df_warn_marker") != std::string::npos &&
             content.find("[ERROR] lg1_df_error_marker") != std::string::npos &&
             content.find("[FATAL] lg1_df_fatal_marker") != std::string::npos),
            "六级别行格式（时间戳+[级别]+内容）落盘");
        YOMK_TEST_CHECK(
            content.find("[INFO ] lg1_df_badlevel_marker") != std::string::npos,
            "非法级别降级 Info 行落盘（P2-c 回填）");
        YOMK_TEST_CHECK(checkTimeFormat(content), "文件日志行首时间戳格式");

        // 流已清空：二次 write 文件不增长
        auto sizeAfter = fs::file_size(logFile, ec);
        fl.write();
        YOMK_TEST_CHECK(fs::file_size(logFile, ec) == sizeAfter, "二次 write 无重复内容（缓冲已清空）");

        // 空内容 log 仍成行（追加 1 行）
        fl.log(FileLogger::LogLevel::Info, "", "");
        fl.write();
        bool readOk2 = false;
        std::string content2 = readFile(logFile, readOk2);
        YOMK_TEST_CHECK(
            readOk2 && content2.size() > sizeAfter && content2.substr(sizeAfter).find("[INFO ] ") != std::string::npos,
            "空内容日志追加成行（[INFO ] 空内容）");

        // 1MB 超长内容往返
        {
            std::string big(1024 * 1024, 'B');
            fl.log(FileLogger::LogLevel::Info, "", big);
            fl.write();
            bool readOk3 = false;
            std::string content3 = readFile(logFile, readOk3);
            YOMK_TEST_CHECK(readOk3 && content3.find(big) != std::string::npos, "1MB 超长内容完整落盘");
        }

        // tag 前缀语义：tag 非空行内追加 [tag] 段，空 tag 不加前缀
        {
            fl.log(FileLogger::LogLevel::Info, "lg1_df_tag", "lg1_df_tagged_marker");
            fl.log(FileLogger::LogLevel::Info, "", "lg1_df_untagged_marker");
            fl.write();
            bool readOkTag = false;
            std::string contentTag = readFile(logFile, readOkTag);
            YOMK_TEST_CHECK(
                readOkTag && contentTag.find("[INFO ] [lg1_df_tag] lg1_df_tagged_marker") != std::string::npos,
                "tag 非空行格式（[级别] [tag] 内容）");
            YOMK_TEST_CHECK(
                contentTag.find("[INFO ] lg1_df_untagged_marker") != std::string::npos,
                "空 tag 不加 [tag] 前缀");
        }

        // write 打不开文件分支：dir 指向普通文件路径 → 错误提示 + 流保留不丢
        {
            fs::path regularFile = tmpDir / "fl_regular";
            std::ofstream(regularFile.string()) << "x";
            FileLogger failFl;
            failFl.setName("lg1_writefail");
            failFl.setDir(regularFile.string());  // <普通文件>/lg1_writefail.log 无法打开
            failFl.log(FileLogger::LogLevel::Info, "", "lg1_df_writefail_marker");
            // YOMK_TEST_CHECK 须在捕获作用域外（否则断言输出被 rdbuf 重定向吞没）
            std::string outFail;
            {
                CoutCapture cap;
                failFl.write();
                outFail = cap.str();
            }
            YOMK_TEST_CHECK(
                outFail.find("open log file failed: " + regularFile.string() + "/lg1_writefail.log") !=
                    std::string::npos,
                "write 打不开文件走错误提示分支");
            // 流保留：恢复有效目录后补写成功（内容不丢）
            fs::path recoverDir = tmpDir / "fl_recover";
            fs::create_directories(recoverDir, ec);
            failFl.setDir(recoverDir.string());
            failFl.write();
            bool readOk4 = false;
            std::string content4 = readFile(recoverDir / "lg1_writefail.log", readOk4);
            YOMK_TEST_CHECK(
                readOk4 && content4.find("lg1_df_writefail_marker") != std::string::npos,
                "write 失败后流保留，恢复目录补写内容不丢");
        }

        // 析构自动 write：缓冲内容落盘
        {
            fs::path dtorDir = tmpDir / "fl_dtor";
            fs::create_directories(dtorDir, ec);
            {
                FileLogger dtorFl;
                dtorFl.setName("lg1_dtor");
                dtorFl.setDir(dtorDir.string());
                dtorFl.init();
                dtorFl.log(FileLogger::LogLevel::Info, "", "lg1_df_dtor_marker");
                // 不显式 write，作用域结束析构触发
            }
            bool readOk5 = false;
            std::string content5 = readFile(dtorDir / "lg1_dtor.log", readOk5);
            YOMK_TEST_CHECK(readOk5 && content5.find("lg1_df_dtor_marker") != std::string::npos, "析构自动 write，缓冲内容落盘");
        }

        // init 对不可创建目录返回 false 不抛异常
        // 不可创建目录：非 root create_directories 必抛 fs_error（EACCES/EPERM），
        // 由 init 内部捕获并转 false + 错误提示（YOMK_TEST_CHECK 在捕获作用域外）；
        // 不可创建路径按平台语义取值:Linux 取 /proc 下路径（procfs 只读,创建必失败）;
        // Windows 无 /proc,取含保留字符（<>）的路径——任何盘符下创建均失败
        {
            FileLogger badFl;
            badFl.setName("lg1_badinit");
#ifdef _WIN32
            badFl.setDir("lg1_impossible_dir_<>_sub");
#else
            badFl.setDir("/proc/lg1_impossible_dir/sub");
#endif
            bool initRet = true;
            std::string out;
            {
                CoutCapture cap;
                initRet = badFl.init();
                out = cap.str();
            }
            YOMK_TEST_CHECK(!initRet, "init 不可创建目录返回 false（P2-b 已处置，异常不穿透）");
            YOMK_TEST_CHECK(out.find("init file logger fs error") != std::string::npos, "init 失败错误提示含 fs error 信息");
        }

        // 第二条失败路径：dir 为普通文件（exists 为 true 不走 create_directories，
        // 但 ofstream 打开 <普通文件>/<名>.log 必失败 ENOTDIR）→ false + create log file failed
        {
            fs::path regularDir = tmpDir / "fl_init_regular";
            std::ofstream(regularDir.string()) << "x";
            FileLogger regFl;
            regFl.setName("lg1_initfail");
            regFl.setDir(regularDir.string());
            bool initRet = true;
            std::string out;
            {
                CoutCapture cap;
                initRet = regFl.init();
                out = cap.str();
            }
            YOMK_TEST_CHECK(!initRet, "init 目录为普通文件时返回 false（ofstream 打开失败分支）");
            YOMK_TEST_CHECK(
                out.find("create log file failed: " + regularDir.string() + "/lg1_initfail.log") != std::string::npos,
                "init 打开失败错误提示含完整日志文件路径");
        }

        // 级别门控（门控下沉新增）：默认全开 → 关断隔离 → 恢复 → unknown 按 Info 门控
        // （对齐 ConsoleLogger 用例 14；FileLogger 无 cout，经 write 落盘文件内容验证）
        {
            fs::path gateDir = tmpDir / "fl_gate";
            fs::create_directories(gateDir, ec);
            FileLogger gateFl;
            gateFl.setName("lg1_df_gate");
            gateFl.setDir(gateDir.string());
            YOMK_TEST_CHECK(gateFl.init(), "15: 门控用例 FileLogger init 成功");
            fs::path gateLogFile = gateDir / "lg1_df_gate.log";

            // 15a 新实例六级门控默认全开
            YOMK_TEST_CHECK(
                (gateFl.isLevelOn(FileLogger::LogLevel::Trace) && gateFl.isLevelOn(FileLogger::LogLevel::Debug) &&
                 gateFl.isLevelOn(FileLogger::LogLevel::Info) && gateFl.isLevelOn(FileLogger::LogLevel::Warn) &&
                 gateFl.isLevelOn(FileLogger::LogLevel::Error) && gateFl.isLevelOn(FileLogger::LogLevel::Fatal)),
                "15a: 新实例六级门控默认全开");

            // 15b 关断隔离：Info 关断后 log 不入缓冲（write 落盘不增长），其余级别不受影响
            gateFl.setLevelOn(FileLogger::LogLevel::Info, false);
            YOMK_TEST_CHECK(!gateFl.isLevelOn(FileLogger::LogLevel::Info), "15b: isLevelOn 反查 Info 关断生效");
            YOMK_TEST_CHECK(gateFl.isLevelOn(FileLogger::LogLevel::Warn), "15b: 关断 Info 不影响其他级别");
            gateFl.log(FileLogger::LogLevel::Info, "", "lg1_df_gate_off_marker");
            gateFl.log(FileLogger::LogLevel::Warn, "", "lg1_df_gate_warn_marker");
            gateFl.write();
            bool gateReadOk = false;
            std::string gateContent = readFile(gateLogFile, gateReadOk);
            YOMK_TEST_CHECK(
                gateReadOk && gateContent.find("lg1_df_gate_off_marker") == std::string::npos,
                "15b: 关断级别不落盘");
            YOMK_TEST_CHECK(
                gateContent.find("[WARN ] lg1_df_gate_warn_marker") != std::string::npos,
                "15b: 未关断级别落盘不受影响");

            // 15c 恢复：重开后输出恢复
            gateFl.setLevelOn(FileLogger::LogLevel::Info, true);
            YOMK_TEST_CHECK(gateFl.isLevelOn(FileLogger::LogLevel::Info), "15c: isLevelOn 反查恢复生效");
            gateFl.log(FileLogger::LogLevel::Info, "", "lg1_df_gate_on_marker");
            gateFl.write();
            bool gateReadOk2 = false;
            std::string gateContent2 = readFile(gateLogFile, gateReadOk2);
            YOMK_TEST_CHECK(
                gateReadOk2 && gateContent2.find("[INFO ] lg1_df_gate_on_marker") != std::string::npos,
                "15c: 恢复后落盘正常");

            // 15d unknown 级别按 Info 门控：关 Info 后 log(99) 门控层直接丢弃
            // （不进入 default 降级分支，无 unknown log level 提示）；恢复后降级行为回归
            gateFl.setLevelOn(FileLogger::LogLevel::Info, false);
            auto sizeBeforeBad = fs::file_size(gateLogFile, ec);
            std::string outBadGate;
            {
                CoutCapture cap;
                gateFl.log(static_cast<FileLogger::LogLevel>(99), "", "lg1_df_gate_bad_marker");
                outBadGate = cap.str();
            }
            gateFl.write();
            YOMK_TEST_CHECK(
                outBadGate.find("unknown log level") == std::string::npos,
                "15d: unknown 级别随 Info 门控直接丢弃（无降级提示）");
            YOMK_TEST_CHECK(
                fs::file_size(gateLogFile, ec) == sizeBeforeBad, "15d: 关断期间 log(99) 不落盘（文件不增长）");
            gateFl.setLevelOn(FileLogger::LogLevel::Info, true);
            std::string outBadGate2;
            {
                CoutCapture cap;
                gateFl.log(static_cast<FileLogger::LogLevel>(99), "", "lg1_df_gate_bad2_marker");
                outBadGate2 = cap.str();
            }
            gateFl.write();
            bool gateReadOk3 = false;
            std::string gateContent3 = readFile(gateLogFile, gateReadOk3);
            YOMK_TEST_CHECK(
                outBadGate2.find("unknown log level 99, fallback to Info") != std::string::npos &&
                    gateContent3.find("[INFO ] lg1_df_gate_bad2_marker") != std::string::npos,
                "15d: 恢复后 unknown 级别回归 default 分支（WARN + 降级 Info 落盘）");
        }
    }

    // ============ 收尾清理 ============
    fs::remove_all(tmpDir, ec);

    if (g_failed == 0)
    {
        std::cout << "TestYomkLoggerDirect all check passed." << std::endl;
        return 0;
    }
    std::cout << "TestYomkLoggerDirect FAILED (" << g_failed << " checks failed)." << std::endl;
    return 1;
}
