#!/bin/bash
# 一键编译脚本（免交互）
# 用法: source build_ubuntu.sh（也兼容直接执行 ./build_ubuntu.sh，两种方式失败均正确退出）
# YomkServer 安装路径（前置路径）直接取环境变量 YOMK_PREFIX_PATH：检测到即用、检测不到报错退出
# 安装路径固定为工程源码目录下的 install/（CMakeLists.txt 已强制）
# 构建统一使用 Ninja 生成器（对齐 build_windows.ps1）

# 兼容直接执行：脚本内部以 return 表达失败（source 语义），直接执行时 return 在顶层非法
# 且不会终止脚本（失败后继续打印成功横幅）——转交 source 方式运行并透传退出码
if [[ "${BASH_SOURCE[0]}" == "${0}" ]]; then
    bash -c "source '${BASH_SOURCE[0]}'"
    exit $?
fi

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
# 安装目录在 source setup.bash 前取快照：被 source 的脚本会覆盖同名变量 SCRIPT_DIR，
# 安装成功横幅若直接用 SCRIPT_DIR 会拼出 install/install/ 双层路径
INSTALL_DIR="${SCRIPT_DIR}/install"
_ORIG_DIR="$(pwd)"

# 直接读取 YOMK_PREFIX_PATH（框架安装时持久化的安装路径记录，由安装器写入恒为绝对路径）：
# 检测到即用、检测不到说明框架未安装，报错退出，不再交互输入（对齐 build_windows.ps1 同名防护）
if [ -z "${YOMK_PREFIX_PATH}" ]; then
    echo "错误: 未检测到环境变量 YOMK_PREFIX_PATH。请先运行 YomkServer 的 build_ubuntu.sh 完成安装，"
    echo "并新开终端后重试（新写入的环境变量配置对已开终端不生效）。"
    return 1
fi
YOMK_SERVER_PATH="${YOMK_PREFIX_PATH}"
echo "-- YomkServer 安装路径: ${YOMK_SERVER_PATH}"

# 生成器切换防护（非破坏式）：旧 build/ 缓存为其他生成器（如 Unix Makefiles）时，
# 提示手动删除后重跑，不自动清空（对齐 build_windows.ps1 同名防护）
if [ -f "${BUILD_DIR}/CMakeCache.txt" ]; then
    _CACHE_GEN="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${BUILD_DIR}/CMakeCache.txt" | head -1)"
    if [ -n "${_CACHE_GEN}" ] && [ "${_CACHE_GEN}" != "Ninja" ]; then
        echo "错误: ${BUILD_DIR} 缓存的生成器（${_CACHE_GEN}）与本轮所需（Ninja）不一致。"
        echo "请手动删除 ${BUILD_DIR} 目录后重新运行本脚本。"
        return 1
    fi
fi

# 创建并进入 build 目录
mkdir -p "${BUILD_DIR}"
cd "${BUILD_DIR}" || return 1

# 配置（统一 Ninja 生成器，对齐 build_windows.ps1）
cmake "${SCRIPT_DIR}" -G Ninja -DCMAKE_PREFIX_PATH="${YOMK_SERVER_PATH}"
if [ $? -ne 0 ]; then
    echo "cmake 配置失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 编译并安装
cmake --build . --config Release --target install
if [ $? -ne 0 ]; then
    echo "编译失败"
    cd "${_ORIG_DIR}"
    return 1
fi

# 加载运行环境
source "${INSTALL_DIR}/setup.bash"

# 恢复原始目录
cd "${_ORIG_DIR}"
unset _ORIG_DIR

echo "编译完成，运行以下命令启动（新开终端需先 source setup.bash 加载环境）："
echo "    source ${INSTALL_DIR}/setup.bash"
echo "    TemplateProject"
