cmake_minimum_required(VERSION 3.14)
project(TemplateProject VERSION 0.0.1 LANGUAGES CXX)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# MSVC 默认按系统码页（中国区为 GBK/936）解码源文件，UTF-8 源码中的中文注释/字符串字面量
# 会被截断导致 error C2001（字符串字面量中的换行符）与大量 C4819 警告；
# /utf-8 指定源码与执行字符集均为 UTF-8，与 Linux 端 GCC/Clang 行为一致
# （对齐框架根目录 cmake/Cpp.cmake；该文件不随 YomkServer 安装分发，下游工程须自行加入）
if(MSVC)
    add_compile_options(/utf-8)
endif()

# 固定安装到工程源码目录下的 install/
set(CMAKE_INSTALL_PREFIX "${CMAKE_CURRENT_SOURCE_DIR}/install" CACHE PATH "Install path" FORCE)

find_package(YomkServer REQUIRED)

include_directories(${CMAKE_CURRENT_SOURCE_DIR})

add_executable(${PROJECT_NAME}
    main.cpp
    boot/MyBoot.cpp
    services/ConfigService.cpp
)
# 编译期注入工程版本号（对应 project() 定义的 VERSION），供 /ConfigService/version 接口返回
target_compile_definitions(${PROJECT_NAME} PRIVATE APP_VERSION="${PROJECT_VERSION}")
target_link_libraries(${PROJECT_NAME} PRIVATE
    YomkServer::YomkServer
    $<$<AND:$<CXX_COMPILER_ID:GNU>,$<VERSION_LESS:$<CXX_COMPILER_VERSION>,9.0>>:stdc++fs>
)

# 安装可执行文件
install(TARGETS ${PROJECT_NAME}
    RUNTIME DESTINATION bin
)

# 安装配置文件
install(DIRECTORY config/
    DESTINATION config
)

# 生成 setup.bash
get_target_property(YomkServer_LIB_DIR YomkServer::YomkServer LOCATION)
get_filename_component(YomkServer_LIB_DIR ${YomkServer_LIB_DIR} DIRECTORY)
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.bash.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.bash
    @ONLY
)
# PROGRAMS 形态安装（默认 755）：FILES 形态默认 644，setup.bash 装出后无执行位无法直接执行
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.bash
    DESTINATION .
)

# 生成 setup.bat（Windows 侧环境脚本，对应 setup.bash：运行时以 PATH 定位 YomkServer.dll）。
# Windows 下 LOCATION 指向 DLL（安装前缀 bin/，与 Linux 的 lib/ 不同层级），故从 LIB_DIR
# 上溯一级得安装前缀再拼 bin/，两种落点（lib/ 或 bin/）下均正确
get_filename_component(YomkServer_PREFIX "${YomkServer_LIB_DIR}/.." ABSOLUTE)
file(TO_NATIVE_PATH "${YomkServer_PREFIX}/bin" YomkServer_BIN_DIR)
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.bat.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.bat
    @ONLY
)
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.bat
    DESTINATION .
)

# 生成 setup.ps1（setup.bat 的 PowerShell 对应物：cmd 侧 call 进的是当前会话，PS 侧
# 直接运行 .ps1 是子进程、PATH 不回传，须以点源形式加载，故单独提供）
configure_file(
    ${CMAKE_CURRENT_SOURCE_DIR}/setup.ps1.in
    ${CMAKE_CURRENT_BINARY_DIR}/setup.ps1
    @ONLY
)
install(PROGRAMS ${CMAKE_CURRENT_BINARY_DIR}/setup.ps1
    DESTINATION .
)
