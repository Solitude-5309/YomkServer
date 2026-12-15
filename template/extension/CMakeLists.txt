cmake_minimum_required(VERSION 3.14)
project(extension VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
# （对齐框架根目录 cmake/Cpp.cmake 与工程模板；该文件不随 YomkServer 安装分发，须自行加入）
if(MSVC)
    add_compile_options(/utf-8)
endif()

find_package(YomkServer REQUIRED)

include_directories(${CMAKE_CURRENT_SOURCE_DIR}/include)

# 编译为动态库
add_library(${PROJECT_NAME} SHARED
    src/ExtensionService.cpp
)
target_link_libraries(${PROJECT_NAME} PRIVATE YomkServer::YomkServer)
target_compile_definitions(${PROJECT_NAME} PRIVATE EXTENSION_VERSION="${PROJECT_VERSION}")

if(WIN32)
    # 对齐 Linux/GCC 的默认全符号可见行为：MSVC 默认不导出未标注 dllexport 的符号，
    # 下游程序（含 test/ 测试程序，直接链接 ExtensionService 类符号）在 Windows 下无法
    # 链接；WINDOWS_EXPORT_ALL_SYMBOLS 让 MSVC 经自动生成的 .def 导出全部符号
    # （对齐框架根 CMakeLists 对 YomkServer 的处理）
    set_target_properties(${PROJECT_NAME} PROPERTIES WINDOWS_EXPORT_ALL_SYMBOLS ON)
endif()

# 安装规则
# INCLUDE_INSTALL_DIR 是导出 target 的 INTERFACE include 根（<prefix>/include），与 YomkServer::YomkServer 同根，
# 对外引用统一 <yomk/<扩展名小写>/...>；头文件物理安装位置由下方 install(DIRECTORY) 单独定为 include/yomk/<扩展名小写>/
set(INCLUDE_INSTALL_DIR "include")
set(LIB_INSTALL_DIR "lib")

install(TARGETS ${PROJECT_NAME}
    EXPORT ${PROJECT_NAME}Targets
    LIBRARY DESTINATION ${LIB_INSTALL_DIR}
    INCLUDES DESTINATION ${INCLUDE_INSTALL_DIR}
)
install(DIRECTORY include/ DESTINATION include/yomk)

# CMake export 导出配置
include(CMakePackageConfigHelpers)

install(EXPORT ${PROJECT_NAME}Targets
    FILE ${PROJECT_NAME}Targets.cmake
    NAMESPACE ${PROJECT_NAME}::
    DESTINATION lib/cmake/${PROJECT_NAME}
)

configure_package_config_file(
    "${CMAKE_CURRENT_SOURCE_DIR}/cmake/ProjectConfig.cmake.in"
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}Config.cmake"
    INSTALL_DESTINATION lib/cmake/${PROJECT_NAME}
    PATH_VARS INCLUDE_INSTALL_DIR LIB_INSTALL_DIR
)

write_basic_package_version_file(
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}ConfigVersion.cmake"
    VERSION ${PROJECT_VERSION}
    COMPATIBILITY SameMajorVersion
)

install(FILES
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}Config.cmake"
    "${CMAKE_CURRENT_BINARY_DIR}/${PROJECT_NAME}ConfigVersion.cmake"
    DESTINATION lib/cmake/${PROJECT_NAME}
)
