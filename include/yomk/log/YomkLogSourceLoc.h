#pragma once
#include <atomic>
#include <cstring>
#include <string>

/**
 * @brief Call-site location info (aggregate + NSDMI)
 * @note Brace initialization at the call site captures file/line/func on the
 *     calling line; if evaluated inside a function body instead, the captured
 *     line is the definition site
 */
// @zh: 调用点位置信息（聚合体 + NSDMI）
// @zh: note 调用点 {} 初始化即在［调用行］完成 file/line/func 捕获；若改在函数体内求值，捕获到的是定义处行号
struct YomkSourceLoc
{
    // 源位置内建函数按编译器能力分支:GCC/Clang 与 MSVC 16.9(_MSC_VER >= 1928)起支持
    // __builtin_FILE/LINE/FUNCTION;更老的 MSVC 工具集（v141 等）默认退化为空位置信息
    // （聚合体 + NSDMI 形态保持一致）;老工具集需要位置信息时用 YOMK_LOG_LOC 宏显式捕获
#if !defined(_MSC_VER) || _MSC_VER >= 1928
    const char* filename = __builtin_FILE();
    unsigned line = __builtin_LINE();
    const char* funcname = __builtin_FUNCTION();
#else
    const char* filename = "";
    unsigned line = 0;
    const char* funcname = "";
#endif

    // 位置信息输出开关(进程级配置,atomic 保证线程安全),log_mgr().location() 分面的
    // show_* 开关转发到这里
    static std::atomic<bool>& fileFlag() { static std::atomic<bool> v(false); return v; }
    static std::atomic<bool>& lineFlag() { static std::atomic<bool> v(true); return v; } // 缺省开
    static std::atomic<bool>& funcFlag() { static std::atomic<bool> v(false); return v; }

    // 取路径 basename(兼容 '/' 与 '\'),与主流日志风格一致
    static const char* baseName(const char* path)
    {
        const char* slash = std::strrchr(path, '/');
        const char* bslash = std::strrchr(path, '\\');
        const char* sep = slash > bslash ? slash : bslash;
        if (sep == nullptr)
        {
            return path;
        }
        // NOLINTNEXTLINE(cppcoreguidelines-pro-bounds-pointer-arithmetic)
        return sep + 1;
    }

    /**
     * @brief Append the "[file:line:func]" location prefix in place to out per the switches; no prefix when all three are off
     * @note Default configuration (line number only) outputs "[123]"
     */
    // @zh: 按开关将位置前缀 "[file:line:func]" 原地追加到 out；三项全关不追加
    // @zh: note 默认配置（仅行号）输出 "[123]"
    void appendTo(std::string& out) const
    {
        // 未捕获到位置信息时按开关短路:老工具集 yomk::log() 默认路径捕获为空,
        // 照常拼接会输出误导性的 "[0]" 假行号（lineFlag 缺省开）;YOMK_LOG_LOC
        // 显式捕获的 loc 各字段非空,不受影响
        const bool hasFile = fileFlag().load(std::memory_order_relaxed) && filename[0] != '\0';
        const bool hasLine = lineFlag().load(std::memory_order_relaxed) && line != 0;
        const bool hasFunc = funcFlag().load(std::memory_order_relaxed) && funcname[0] != '\0';
        if (!hasFile && !hasLine && !hasFunc)
        {
            return; // 三项全关:无位置前缀
        }

        out += "[";
        bool first = true;
        auto append = [&out, &first](const std::string& part) {
            if (!first)
            {
                out += ":";
            }
            out += part;
            first = false;
        };
        if (hasFile)
        {
            append(baseName(filename)); // 取 basename,主流日志风格
        }
        if (hasLine)
        {
            append(std::to_string(line));
        }
        if (hasFunc)
        {
            append(funcname);
        }
        out += "]";
    }
};

/**
 * @brief Call-site location capture macro (spdlog-style): expands __FILE__/__LINE__/__FUNCTION__
 *     at the invocation site via plain C89 preprocessing, works on every toolset including
 *     MSVC v141 where the __builtin_* default-argument path cannot capture
 * @note Use as yomk::log(YOMK_LOG_LOC).tag("t").info(...). On toolsets with builtin
 *     support, yomk::log() (default argument) captures identically; the macro is the
 *     universal fallback. "__LINE__" refers to the macro invocation line, matching the
 *     builtin behavior
 */
// @zh: 调用点位置捕获宏（spdlog 同款机制）:__FILE__/__LINE__/__FUNCTION__ 经普通预处理
// @zh: 在调用点展开，任意工具集可用（含无源位置内建函数的 MSVC v141）
// @zh: note 用法 yomk::log(YOMK_LOG_LOC).tag("t").info(...)；支持内建函数的工具集上
// @zh: yomk::log() 默认参数捕获与之等价，本宏是跨工具集的通用兜底
// @zh: note __LINE__ 指宏调用所在行，与内建函数行为一致
#define YOMK_LOG_LOC YomkSourceLoc{__FILE__, __LINE__, __FUNCTION__}
