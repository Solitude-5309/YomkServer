// ConsoleUtf8.h：控制台 UTF-8 输出适配（示例与测试使用，库本体不触碰全局状态）
//
// 背景：日志与演示文案以 UTF-8 字节写入 stdout（与 Linux 端一致），Windows 默认控制台
// 码页为中国区 GBK(936)，直接运行程序时中文显示为乱码。此头在"stdout 直连控制台"
// 场景把控制台输出/输入码页切到 UTF-8（chcp 65001 等价），控制台按 UTF-8 解码即正确显示。
// 输出被重定向到文件/管道时（测试运行器、日志落盘）不做任何改动，落盘仍是 UTF-8 字节，
// 与 Linux 行为完全一致。
//
// 两种接入方式：
//   1. 显式调用：main() 首行 ConsoleUtf8::setup()（examples 采用，演示 API 形态）
//   2. 静态自安装：引入本头 + 定义 CONSOLE_UTF8_AUTO_SETUP（tests 采用，main 前自动生效，
//      无需逐个修改测试 main）
//
// 注意：SetConsoleOutputCP 影响当前控制台会话（程序退出后码页保持 65001），
// 对 UTF-8 源码工程与 Windows Terminal 是无感正向改动。
#pragma once

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <stdio.h>      // stdout:保持自包含,不依赖包含方的头顺序
#include <atomic>       // fileFlag/lineFlag/funcFlag
#include <string>       // appendTo 参数
#include <windows.h>
#include <io.h>
#include <fcntl.h>

namespace ConsoleUtf8
{
inline void setup()
{
    // 仅 stdout 直连控制台时切换码页；重定向（文件/管道）保持 UTF-8 字节原样输出
    if (_isatty(_fileno(stdout)))
    {
        SetConsoleOutputCP(CP_UTF8);
        SetConsoleCP(CP_UTF8);
    }
}
}  // namespace ConsoleUtf8

#ifdef CONSOLE_UTF8_AUTO_SETUP
// 静态自安装：静态初始化先于 main 执行,SetConsoleOutputCP 为无依赖系统调用,初始化顺序安全
namespace ConsoleUtf8
{
struct AutoSetup
{
    AutoSetup()
    {
        setup();
    }
};
inline const AutoSetup g_autoSetupInstance;
}  // namespace ConsoleUtf8
#endif
#else
namespace ConsoleUtf8
{
inline void setup() {}  // Linux/类 Unix 终端默认 UTF-8，无需处理
}  // namespace ConsoleUtf8
#endif
