set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
if(MSVC)
    add_compile_options(/utf-8)
endif()


