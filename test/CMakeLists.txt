include_directories(${YOMK_SERVER_INCLUDE_DIR})
include_directories(${TestYomkServer_DIR})

# 测试程序控制台 UTF-8 自适配:强制注入 test/common/ConsoleUtf8.h 并启用静态自安装
# ——每个测试 TU 在 main 前自动完成控制台码页设置。Windows: 直跑测试不乱码（GBK
# 控制台切 UTF-8）;经运行器重定向时 _isatty 守卫不切码页,落盘仍为 UTF-8。
# Linux: setup 为空操作（终端默认 UTF-8）,注入无副作用,行为与 Windows 统一。
# 零源码侵入,新增测试自动覆盖。
# 注意:本文件经顶层 include() 引入,CMAKE_CURRENT_SOURCE_DIR 指向顶层源码目录,
# 路径须用 TestYomkServer_DIR（= 仓库根/test,与下方各模块引入约定一致）
add_compile_definitions(CONSOLE_UTF8_AUTO_SETUP)
# 注意:/FI 不加引号——Ninja 的引号转义与 cl 解析叠加后引号会进入文件名(C1083);
# 仓库路径不含空格,可直接裸路径。若检出路径含空格,请将仓库放到无空格目录
if(MSVC)
    add_compile_options(/FI${TestYomkServer_DIR}/common/ConsoleUtf8.h)
elseif(UNIX)
    add_compile_options(-include ${TestYomkServer_DIR}/common/ConsoleUtf8.h)
endif()

set(YomkServerLib
    YomkServer
)

# test/yomk_context：Context 模块的正式全面覆盖测试（顶层按被测模块分目录组织）
set(TestYomkContext_DIR ${TestYomkServer_DIR})
include(${TestYomkContext_DIR}/yomk_context/CMakeLists.txt)

# test/yomk_event_loop：EventLoop 模块的正式全面覆盖测试（顶层按被测模块分目录组织）
set(TestYomkEventLoop_DIR ${TestYomkServer_DIR})
include(${TestYomkEventLoop_DIR}/yomk_event_loop/CMakeLists.txt)

# test/yomk_function_pool：FunctionPool 模块的正式全面覆盖测试（顶层按被测模块分目录组织）
set(TestYomkFunctionPool_DIR ${TestYomkServer_DIR})
include(${TestYomkFunctionPool_DIR}/yomk_function_pool/CMakeLists.txt)

# test/yomk_logger：Logger 模块的正式全面覆盖测试（顶层按被测模块分目录组织）
set(TestYomkLogger_DIR ${TestYomkServer_DIR})
include(${TestYomkLogger_DIR}/yomk_logger/CMakeLists.txt)

# test/yomk_server_info：ServerInfo 模块的正式全面覆盖测试（顶层按被测模块分目录组织）
set(TestYomkServerInfo_DIR ${TestYomkServer_DIR})
include(${TestYomkServerInfo_DIR}/yomk_server_info/CMakeLists.txt)

# test/yomk_server：YomkServer 非 Modules 源文件的正式全面覆盖测试（顶层按被测模块分目录组织）
include(${TestYomkServer_DIR}/yomk_server/CMakeLists.txt)

# 测试程序仅供框架内部开发验证使用，不执行 install
