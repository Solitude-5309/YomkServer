cmake_minimum_required(VERSION 3.14)
project(TestExtension LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC /utf-8：UTF-8 源码中的中文注释/字符串字面量按系统码页解码会被截断（对齐扩展主
# CMakeLists 与工程模板的处理）
if(MSVC)
    add_compile_options(/utf-8)
endif()

find_package(YomkServer REQUIRED)
find_package(extension REQUIRED)

message(STATUS "extension version: ${extension_VERSION}")
message(STATUS "extension include dirs: ${extension_INCLUDE_DIRS}")
message(STATUS "extension lib dir: ${extension_LIB_DIR}")
message(STATUS "extension libraries: ${extension_LIBRARIES}")

add_executable(TestExtension TestExtension.cpp)
# ConsoleUtf8.h（控制台 UTF-8 输出适配，与主目录同层放置于 test/）
target_include_directories(TestExtension PRIVATE ${CMAKE_CURRENT_SOURCE_DIR})
target_link_libraries(TestExtension PRIVATE extension::extension YomkServer::YomkServer)
