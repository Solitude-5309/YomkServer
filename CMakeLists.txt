cmake_minimum_required(VERSION 3.14)
# 版本号策略：YomkServerPy 使用独立号段，发布节奏自成一贯；
# 版本机制为构建期注入的单一来源链：
# project(VERSION) → 各域 set(YOMK_<域>_VERSION) → configure_file 生成
# yomk/<域>/_version.py 的 __version__ → yomk.<域>.__version__
# （server().version() 经 yomk.server.__version__ 暴露；构建期注入，无运行时读取）。
# 本行即版本唯一来源，发布时手动 bump。
# whl 打包面（pyproject.toml/setup.py）经构建期解析本行共享同一来源，双形态产物版本一致。
project(YomkServerPy VERSION 2.6.11)

# ---------- 各运行时域版本号 ----------
# 集中定义，当前全部取项目版本号；若某域需要独立版本，只改对应行。
# 第 11 节据此 configure_file 生成各域 _version.py。
set(YOMK_BOOT_VERSION "${PROJECT_VERSION}")
set(YOMK_SERVER_VERSION "${PROJECT_VERSION}")
set(YOMK_CTX_VERSION "${PROJECT_VERSION}")
set(YOMK_EVENT_LOOP_VERSION "${PROJECT_VERSION}")
set(YOMK_FN_POOL_VERSION "${PROJECT_VERSION}")
set(YOMK_LOG_VERSION "${PROJECT_VERSION}")
set(YOMK_SRV_INFO_VERSION "${PROJECT_VERSION}")

# ---------- 1. 查找 Python ----------
# Interpreter 组件提供 Python_EXECUTABLE 与版本号（决定 site-packages 布局路径）
find_package(Python REQUIRED COMPONENTS Interpreter)

string(REPLACE "." ";" PYTHON_VERSION_LIST ${Python_VERSION})
list(GET PYTHON_VERSION_LIST 0 PYTHON_MAJOR)
list(GET PYTHON_VERSION_LIST 1 PYTHON_MINOR)
set(PYTHON_SITE_PACKAGES "lib/python${PYTHON_MAJOR}.${PYTHON_MINOR}/site-packages")

# ---------- 2.6 Windows 默认安装前缀（对齐 Linux /opt/yomk ↔ %LOCALAPPDATA%\yomk） ----------
# 仅当用户未通过 -DCMAKE_INSTALL_PREFIX 显式指定时生效。
# CMake 启动时已将该缓存预置为内置默认（Windows: c:/Program Files/<project>），
# 不带 FORCE 的 set(CACHE) 遇已有缓存值不会覆盖，故必须用 FORCE + INITIALIZED_TO_DEFAULT 守卫。
if(WIN32)
    if(CMAKE_INSTALL_PREFIX_INITIALIZED_TO_DEFAULT)
        set(CMAKE_INSTALL_PREFIX "$ENV{LOCALAPPDATA}/yomk" CACHE PATH "Installation path" FORCE)
    endif()
endif()

# ---------- 3. 构建树产物目录 ----------
# 构建期即产出测试可用产物（构建期产物目录设计，测试无需 install 即可运行）：
# 新包纯 Python 面直接落 build/prefix/<PYTHON_SITE_PACKAGES>；
# run_tests.sh 默认消费该目录——构建即可测，不依赖 install 步骤，
# 测试产物与安装产物同源同版本（install 仅负责部署到安装前缀）
set(BUILD_SITE_DIR "${CMAKE_BINARY_DIR}/prefix/${PYTHON_SITE_PACKAGES}")
file(MAKE_DIRECTORY "${BUILD_SITE_DIR}")

# ---------- 5. 示例不安装（Python 脚本源码即可运行，示例位于源码树 examples/，直接在源码树下运行） ----------

# ---------- 6. 新包纯 Python staging + 每域版本 + 安装（唯一 Python 面） ----------
# - 源码树纯 Python 面直接落 build/prefix/.../site-packages/yomk/<域>/；
# - 每域由 configure_file 生成 _version.py（各域版本号集中定义于 project() 之后）；
# - staging 把源码树与生成的 _version.py 合并到构建树，安装规则同步落盘。
set(YOMK_PY_PACKAGE_DIR "${CMAKE_CURRENT_SOURCE_DIR}/src/yomk")
set(YOMK_GEN_DIR "${CMAKE_CURRENT_BINARY_DIR}/yomk")
set(YOMK_VERSIONED_PACKAGES boot server ctx event_loop fn_pool log srv_info)

foreach(pkg IN LISTS YOMK_VERSIONED_PACKAGES)
    string(TOUPPER "${pkg}" pkg_upper)
    set(YOMK_MODULE_VERSION "${YOMK_${pkg_upper}_VERSION}")
    file(MAKE_DIRECTORY "${YOMK_GEN_DIR}/${pkg}")
    configure_file(
        "${YOMK_PY_PACKAGE_DIR}/${pkg}/_version.py.in"
        "${YOMK_GEN_DIR}/${pkg}/_version.py"
        @ONLY
    )
endforeach()

# 纯 Python staging：源码树（.py/.pyi/py.typed）→ 构建树；
# 随后覆盖生成的 _version.py，并清理源码树带出的 .py.in 与 __pycache__
set(YOMK_STAGE_CLEANUP)
foreach(pkg IN LISTS YOMK_VERSIONED_PACKAGES)
    list(APPEND YOMK_STAGE_CLEANUP
        COMMAND ${CMAKE_COMMAND} -E remove_directory
            "${BUILD_SITE_DIR}/yomk/${pkg}/__pycache__"
        COMMAND ${CMAKE_COMMAND} -E remove_directory
            "${BUILD_SITE_DIR}/yomk/msgs/${pkg}/__pycache__"
        COMMAND ${CMAKE_COMMAND} -E remove -f
            "${BUILD_SITE_DIR}/yomk/${pkg}/_version.py.in")
endforeach()

add_custom_target(yomk_stage_python ALL
    COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${YOMK_PY_PACKAGE_DIR}"
            "${BUILD_SITE_DIR}/yomk"
    COMMAND ${CMAKE_COMMAND} -E copy_directory
            "${YOMK_GEN_DIR}"
            "${BUILD_SITE_DIR}/yomk"
    ${YOMK_STAGE_CLEANUP}
    COMMENT "Staging pure-python yomk package"
)

# 安装：源码树按扩展名过滤（不含 .py.in），生成版本单独安装。
install(DIRECTORY "${YOMK_PY_PACKAGE_DIR}/"
    DESTINATION "${PYTHON_SITE_PACKAGES}/yomk"
    FILES_MATCHING
        PATTERN "*.py"
        PATTERN "*.pyi"
        PATTERN "py.typed"
    PATTERN "__pycache__" EXCLUDE
)

install(DIRECTORY "${YOMK_GEN_DIR}/"
    DESTINATION "${PYTHON_SITE_PACKAGES}/yomk"
    FILES_MATCHING PATTERN "_version.py"
)