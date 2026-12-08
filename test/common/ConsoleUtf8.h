// ConsoleUtf8.h：测试程序控制台 UTF-8 输出适配（tests 专用副本，静态自安装形态）
//
// 背景：日志与断言输出以 UTF-8 字节写入 stdout（与 Linux 端一致），Windows 默认控制台
// 码页为中国区 GBK(936)，直接运行测试时中文显示为乱码。本头经 test/CMakeLists.txt
// 强制注入（MSVC /FI、GCC/Clang -include）到每个测试 TU，静态自安装在 main 前完成
// 控制台码页设置——直跑不乱码；经运行器重定向时 _isatty 守卫不切码页，落盘仍为
// UTF-8 字节，与 Linux 行为完全一致。
// 注意：与 examples/ConsoleUtf8.h（显式 setup 形态，面向教学）保持机制同步。
#pragma once

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <stdio.h>      // stdout:本头经 /FI 强制注入于 TU 最前,必须自包含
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
#else
namespace ConsoleUtf8
{
inline void setup() {}  // Linux/类 Unix 终端默认 UTF-8，无需处理
}  // namespace ConsoleUtf8
#endif

#ifdef CONSOLE_UTF8_AUTO_SETUP
// 静态自安装：静态初始化先于 main 执行,SetConsoleOutputCP 为无依赖系统调用,
// 初始化顺序安全;Linux 上 setup 为空操作,注入无副作用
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
