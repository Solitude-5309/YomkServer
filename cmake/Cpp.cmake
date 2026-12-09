set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
if(MSVC)
    add_compile_options(/utf-8)
endif()

# GCC 8 的 std::filesystem 位于独立静态库 libstdc++fs.a，须显式链接
# （GCC 9 起并入主库无需额外链接——9.5 实测：-static-libstdc++ 强制用自带主库链接 filesystem 成功）
# 顶层目录级 link_libraries 作用于后续全部目标：examples/test 经顶层 include() 在同一目录作用域引入，
# 库/示例/测试一并覆盖（消费点：src/log/FileLogger.cpp 及使用 <filesystem> 的示例与测试）
if(CMAKE_CXX_COMPILER_ID STREQUAL "GNU" AND CMAKE_CXX_COMPILER_VERSION VERSION_LESS 9.0)
    link_libraries(stdc++fs)
endif()


