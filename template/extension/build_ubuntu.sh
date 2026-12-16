#!/bin/bash
# 一键编译脚本（安装路径免交互，仅询问是否编译测试程序）
# 用法: source build_ubuntu.sh（也兼容直接执行 ./build_ubuntu.sh，两种方式失败均正确退出）
# YomkServer 安装路径（前置路径）与扩展安装路径均直接取环境变量 YOMK_PREFIX_PATH：检测到即用、检测不到报错退出
# 扩展库与 YomkServer 安装到一起（头文件由 YomkServer::YomkServer 的 INTERFACE include 统一提供）
# 构建产物只落扩展根下一棵构建树 build/（测试程序在其内 build/test），test/ 下不生成 build 目录
# 安装后将扩展 lib 注册到系统动态库搜索路径（复用 yomk.conf）并刷新 ldconfig 缓存，新开任意终端即可找到扩展 so
# 构建统一使用 Ninja 生成器（对齐 build_windows.ps1）

# 兼容直接执行：脚本内部以 return 表达失败（source 语义），直接执行时 return 在顶层非法
# 且不会终止脚本（失败后继续打印成功横幅）——转交 source 方式运行并透传退出码
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    bash -c "source '${BASH_SOURCE[0]}'"
    exit $?
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
PROJECT_NAME="extension"
BUILD_DIR="${SCRIPT_DIR}/build"
TEST_DIR="${SCRIPT_DIR}/test"
# 测试程序复用扩展根下唯一的构建目录（build/test），test/ 下不再生成 build/
TEST_BUILD_DIR="${BUILD_DIR}/test"
_ORIG_DIR="$(pwd)"

# 生成器切换防护（非破坏式）：目标构建树缓存为其他生成器（如 Unix Makefiles）时，
# 提示手动删除后重跑，不自动清空（对齐 build_windows.ps1 同名防护）
_check_ninja_cache() {
    local dir="$1"
    [ -f "${dir}/CMakeCache.txt" ] || return 0
    local gen
    gen="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${dir}/CMakeCache.txt" | head -1)"
    if [ -n "${gen}" ] && [ "${gen}" != "Ninja" ]; then
        echo "错误: ${dir} 缓存的生成器（${gen}）与本轮所需（Ninja）不一致。"
        echo "请手动删除 ${dir} 目录后重新运行本脚本。"
        return 1
    fi
    return 0
}

# 直接读取 YOMK_PREFIX_PATH（框架安装时持久化的安装路径记录，由安装器写入恒为绝对路径）：
# 检测到即用、检测不到说明框架未安装，报错退出，不再交互输入（对齐 build_windows.ps1 同名防护）
if [ -z "${YOMK_PREFIX_PATH}" ]; then
    echo "错误: 未检测到环境变量 YOMK_PREFIX_PATH。请先运行 YomkServer 的 build_ubuntu.sh 完成安装，"
    echo "并新开终端后重试（新写入的环境变量配置对已开终端不生效）。"
    return 1
fi
YOMK_SERVER_PATH="${YOMK_PREFIX_PATH}"
# 扩展库与 YomkServer 安装到一起，零询问直接取同一路径（对齐 build_windows.ps1 的 2.7 节）；
# 分离安装属高级场景，改用 CMake 参数或手动调整本值
INSTALL_DIR="${YOMK_PREFIX_PATH}"
echo "-- YomkServer 安装路径: ${YOMK_SERVER_PATH}"
echo "-- 扩展安装路径: ${INSTALL_DIR}"

# 安装目录不可写时（如 /opt/yomk）使用 sudo 执行安装
SUDO=""
if [ ! -w "${INSTALL_DIR}" ]; then
    SUDO="sudo"
fi

# 询问是否编译 test
read -p "编译测试程序? [Y/n]: " BUILD_TEST
BUILD_TEST=${BUILD_TEST:-y}
if [[ "${BUILD_TEST}" =~ ^[Yy]$ ]]; then
    BUILD_TEST="ON"
else
    BUILD_TEST="OFF"
fi

# 编译安装主库
_check_ninja_cache "${BUILD_DIR}"
if [ $? -ne 0 ]; then
    return 1
fi
mkdir -p "${BUILD_DIR}"
# 清除历史运行可能遗留的暂存安装目录（如 build/install/）——其中陈旧的包配置/头文件
# 会经 find_package 缓存（extension_DIR）或目录搜索遮蔽真实安装路径，导致用旧 API 编译
rm -rf "${BUILD_DIR}/install"
cd "${BUILD_DIR}" || return 1

cmake "${SCRIPT_DIR}" -G Ninja -DCMAKE_INSTALL_PREFIX="${INSTALL_DIR}" -DCMAKE_PREFIX_PATH="${YOMK_SERVER_PATH}"
if [ $? -ne 0 ]; then
    echo "cmake 配置失败"
    cd "${_ORIG_DIR}"
    return 1
fi

${SUDO} cmake --build . --config Release --target install
if [ $? -ne 0 ]; then
    echo "编译失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 注册扩展库路径到系统动态库搜索路径（扩展属于 yomk，复用 yomk.conf，幂等追加）
YOMK_LDCONF_FILE="/etc/ld.so.conf.d/yomk.conf"
if ! grep -qxF "${INSTALL_DIR}/lib" "${YOMK_LDCONF_FILE}" 2>/dev/null; then
    echo "-- 注册动态库搜索路径: ${YOMK_LDCONF_FILE}"
    if ! echo "${INSTALL_DIR}/lib" | sudo tee -a "${YOMK_LDCONF_FILE}" >/dev/null; then
        echo "错误: 动态库搜索路径注册失败"
        cd "${_ORIG_DIR}"
        return 1
    fi
fi
# 刷新动态库缓存：新增的 so 不会自动进入 ld.so.cache，必须重新执行 ldconfig
echo "-- 刷新动态库缓存 (ldconfig)..."
sudo ldconfig
if [ $? -ne 0 ]; then
    echo "ldconfig 执行失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 编译测试程序
if [ "${BUILD_TEST}" = "ON" ]; then
    # 测试构建树（build/test）同样统一 Ninja 生成器，切换防护与主库一致
    _check_ninja_cache "${TEST_BUILD_DIR}"
    if [ $? -ne 0 ]; then
        return 1
    fi
    mkdir -p "${TEST_BUILD_DIR}"
    cd "${TEST_BUILD_DIR}" || return 1

    # -U 清除上次运行缓存下来的包定位（extension_DIR/YomkServer_DIR），
    # 强制按本次 CMAKE_PREFIX_PATH 重新查找，避免 find_package 钉死在陈旧安装目录
    cmake "${TEST_DIR}" -G Ninja -DCMAKE_PREFIX_PATH="${INSTALL_DIR};${YOMK_SERVER_PATH}" \
        -Uextension_DIR -UYomkServer_DIR
    if [ $? -ne 0 ]; then
        echo "测试程序 cmake 配置失败"
        cd "${_ORIG_DIR}"
        return 1
    fi

    ${SUDO} cmake --build . --config Release
    if [ $? -ne 0 ]; then
        echo "测试程序编译失败"
        cd "${_ORIG_DIR}"
        return 1
    fi
fi

cd "${_ORIG_DIR}"
unset _ORIG_DIR

echo "编译完成，扩展库已注册到系统动态库缓存，新开任意终端即可使用"
ldconfig -p | grep -i "${PROJECT_NAME}" || true
if [ "${BUILD_TEST}" = "ON" ]; then
    echo "测试程序已编译到 ${TEST_BUILD_DIR}，运行以下命令验证："
    echo "    ${TEST_BUILD_DIR}/TestExtension"
fi
