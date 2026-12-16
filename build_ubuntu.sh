#!/bin/bash
# YomkServer Ubuntu 一键编译打包脚本
# 用法: ./build_ubuntu.sh [--gcc <ver> | --clang <ver>] [--install]（--gcc 与 --clang 互斥；--install 与二者正交）
#   --gcc <ver>   指定 GCC 版本（如 9/10/11/12/13，须已安装 g++-<ver>）。
#                 指定后构建目录隔离为 build-gcc-<ver>，多版本产物互不覆盖；
#                 配合测试运行器的 --bin 参数逐版本验证:
#                   ./test/run_tests.sh --bin build-gcc-<ver>/bin
#   --clang <ver> 指定 Clang 版本（如 11/12/13/14/15，须已安装 clang++-<ver>），
#                 构建目录隔离为 build-clang-<ver>，验证方式同上
#                 （22.04 官方源含 clang-11~15；更高版本走 apt.llvm.org）
#                 省略参数时使用 PATH 默认 g++（无 g++ 回退 clang++）与 build/ 目录，
#                 产物命名自动探测编译器主版本（gcc<主版本>/clang<主版本>）
#   --install     打包完成后把暂存安装树安装到本地，安装路径按 YOMK_PREFIX_PATH 决策:
#                 - 未记录 -> 默认 /opt/yomk，询问可修改；最终路径经 install_env.sh
#                   首次写入 /etc/profile.d/yomk.sh 持久生效
#                 - 已记录 -> 安装路径固定为其值，仅询问确认 [Y/n]，不支持修改；
#                   n 取消并提示手动改 YOMK_PREFIX_PATH 后重跑（不触碰持久层）
#                 缺省仅打包 deb 到 disk/，不安装、零环境写入
# 功能（对齐 build_windows.ps1“默认仅打包、--install 才安装”形态）:
#   1. 检查编译依赖(cmake/g++/ninja/dpkg-deb)，缺失时可选自动安装（构建统一 Ninja 生成器）
#   2. 交互询问是否编译内部测试（默认不编译，输入 Y 才编译；测试仅编译，不随包安装）
#   3. 编译并安装到暂存树 disk/yomk-stage-<编译器标识>（全程无需 sudo）
#   4. 组装 deb 暂存根 disk/deb-root-<编译器标识>（内容根 /opt/yomk，与源码安装树同源同参）:
#      - scripts/install_env.sh 随包分发到 /opt/yomk/share/YomkServer/scripts/，
#        postinst 一行调用它完成目标机系统级配置（与 README 手动 CMake 安装共用同一脚本，
#        保证 deb 安装与源码安装最终结果完全一致）
#   5. dpkg-deb 打包为 disk/yomkserver_<版本>_<架构>_<编译器>_<发行版>.deb 并做一致性验证
#      （版本解析自 CMakeLists.txt；编译器标识如 gcc11；发行版如 ubuntu22.04 来源 /etc/os-release）
#   6. 系统级安装交给目标机: sudo dpkg -i <deb 包>（postinst 自动完成环境变量/动态库路径配置）；
#      或本机安装: --install 把暂存树复制进 YOMK_PREFIX_PATH 并调用 scripts/install_env.sh
# 约束:
#   - 打包全程无需 sudo、不写 /etc、不修改 YOMK_PREFIX_PATH（仅 --install 分支与目标机 dpkg -i 触碰系统环境）

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
DEFAULT_INSTALL_PREFIX="/opt/yomk"

fail() {
    echo "错误: $1" >&2
    exit 1
}

# -------------sl 0. 参数解析（--gcc/--clang <ver> 多版本编译 + --install 本机安装，对齐 build_windows.ps1） ----------------
GCC_VER=""
CLANG_VER=""
INSTALL=0
while [ $# -gt 0 ]; do
    case "$1" in
        --gcc)
            [ $# -ge 2 ] || fail "参数 --gcc 需要版本号，如: ./build_ubuntu.sh --gcc 9"
            GCC_VER="$2"; shift ;;
        --clang)
            [ $# -ge 2 ] || fail "参数 --clang 需要版本号，如: ./build_ubuntu.sh --clang 15"
            CLANG_VER="$2"; shift ;;
        --install)
            INSTALL=1 ;;
        -h|--help)
            sed -n '2,32p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) fail "未知参数 '$1'，用法: ./build_ubuntu.sh [--gcc <ver> | --clang <ver>] [--install]（--help 查看说明）" ;;
    esac
    shift
done
# 两参数互斥（编译器唯一）；版本号须为纯数字（对应 /usr/bin/<编译器>-<ver> 命名）
if [ -n "${GCC_VER}" ] && [ -n "${CLANG_VER}" ]; then
    fail "--gcc 与 --clang 互斥，一次只能指定一种编译器"
fi
for _argver in "--gcc:${GCC_VER}" "--clang:${CLANG_VER}"; do
    _argname="${_argver%%:*}"; _ver="${_argver#*:}"
    if [ -n "${_ver}" ] && ! [[ "${_ver}" =~ ^[0-9]+$ ]]; then
        fail "${_argname} 版本号须为纯数字，如: ./build_ubuntu.sh ${_argname} 9"
    fi
done
# 指定版本时构建目录隔离（build-gcc-<ver>/build-clang-<ver>，对应 Windows 版 build-msvc-<ver>），多版本产物互不覆盖
if [ -n "${GCC_VER}" ]; then
    BUILD_DIR="${SCRIPT_DIR}/build-gcc-${GCC_VER}"
elif [ -n "${CLANG_VER}" ]; then
    BUILD_DIR="${SCRIPT_DIR}/build-clang-${CLANG_VER}"
fi
# -------------el 0. 参数解析 ----------------

# -------------sl 1. 依赖检查 ----------------
check_dependencies() {
    local missing_pkgs=()
    local missing_cmds=()
    # 依赖命令 -> apt 包名
    declare -A cmd_pkg_map=(
        [cmake]="cmake"
        [g++]="g++"
        [ninja]="ninja-build"
        [dpkg-deb]="dpkg"
    )

    # 依赖检查通过后的描述文案（默认检查四件套；指定版本时编译器已单独校验）
    local passed_desc="cmake, g++, ninja, dpkg-deb"
    if [ -n "${GCC_VER}" ]; then
        passed_desc="cmake, ninja, dpkg-deb（编译器 g++-${GCC_VER} 已单独校验）"
        # 指定版本时校验 g++-<ver>：缺失不自动安装（apt 源可能无此版本，如 GCC 13 走 PPA），
        # 直接报错并列出本机已装版本与对应安装途径
        if ! command -v "g++-${GCC_VER}" >/dev/null 2>&1; then
            echo "错误: 未安装 g++-${GCC_VER}，本机已安装:"
            ls /usr/bin/g++-* 2>/dev/null | sed 's|.*/||' | grep -E '^g\+\+-[0-9]+$' | sort -uV | sed 's/^/   - /'
            echo "   安装提示（Ubuntu 22.04）:"
            echo "     - GCC 9/10/12: sudo apt install g++-<ver>"
            echo "     - GCC 13: 常规走 PPA: sudo add-apt-repository ppa:ubuntu-toolchain-r/test &&"
            echo "       sudo apt update && sudo apt install g++-13"
            echo "       （PPA 网络受限或 jammy 无对应包时，可用 xPack 独立工具链，GitHub release 解压即用）:"
            echo "         sudo ln -sf <xpack目录>/bin/g++ /usr/local/bin/g++-13（接入本脚本的 g++-<ver> 约定）"
            echo "         产物运行时需自带 13.2 运行库: 跑产物前 LD_LIBRARY_PATH=<xpack目录>/lib64"
            echo "         若编译报 cc1plus 定位失败，将链接改为 wrapper 脚本 exec xpack 真实 g++ 路径"
            echo "     - GCC 8: 22.04 无官方包，建议经 Docker 容器（ubuntu:20.04 自带 g++-8）验证"
            exit 1
        fi
        for cmd in cmake ninja dpkg-deb; do
            if ! command -v "${cmd}" >/dev/null 2>&1; then
                missing_pkgs+=("${cmd_pkg_map[${cmd}]}")
                missing_cmds+=("${cmd}")
            fi
        done
    elif [ -n "${CLANG_VER}" ]; then
        passed_desc="cmake, ninja, dpkg-deb（编译器 clang++-${CLANG_VER} 已单独校验）"
        # 指定版本时校验 clang++-<ver>：缺失不自动安装（版本可能超出官方源支持范围），
        # 直接报错并列出本机已装版本与对应安装途径
        if ! command -v "clang++-${CLANG_VER}" >/dev/null 2>&1; then
            echo "错误: 未安装 clang++-${CLANG_VER}，本机已安装:"
            ls /usr/bin/clang++-* 2>/dev/null | sed 's|.*/||' | grep -E '^clang\+\+-[0-9]+$' | sort -uV | sed 's/^/   - /'
            echo "   安装提示（Ubuntu 22.04）:"
            echo "     - Clang 11~15（官方源均含）: sudo apt install clang-<ver>"
            echo "     - 更高版本（16+）走 LLVM 官方源: curl -fsSL https://apt.llvm.org/llvm.sh -o llvm.sh"
            echo "       && chmod +x llvm.sh && sudo ./llvm.sh <ver>"
            exit 1
        fi
        for cmd in cmake ninja dpkg-deb; do
            if ! command -v "${cmd}" >/dev/null 2>&1; then
                missing_pkgs+=("${cmd_pkg_map[${cmd}]}")
                missing_cmds+=("${cmd}")
            fi
        done
    else
        for cmd in cmake g++ ninja dpkg-deb; do
            if ! command -v "${cmd}" >/dev/null 2>&1; then
                missing_pkgs+=("${cmd_pkg_map[${cmd}]}")
                missing_cmds+=("${cmd}")
            fi
        done
    fi

    if [ ${#missing_pkgs[@]} -eq 0 ]; then
        echo "-- 依赖检查通过: ${passed_desc}"
        return 0
    fi

    echo "-- 检测到缺失以下依赖:"
    for pkg in "${missing_pkgs[@]}"; do
        echo "   - ${pkg}"
    done

    # 非交互环境无法询问，按「否」处理
    if [ ! -t 0 ]; then
        echo "错误: 非交互环境无法自动安装依赖，请手动执行:" >&2
        echo "   sudo apt-get install -y ${missing_pkgs[*]}" >&2
        exit 1
    fi

    read -r -p "是否自动安装缺失依赖？[Y/n]，默认: Y " answer
    case "${answer}" in
        [nN]*)
            echo "已取消自动安装，请手动执行以下命令后重新运行本脚本:"
            echo "   sudo apt-get install -y ${missing_pkgs[*]}"
            exit 1
            ;;
        *)
            echo "-- 开始自动安装依赖: ${missing_pkgs[*]}"
            sudo apt-get update || fail "apt-get update 失败"
            sudo apt-get install -y "${missing_pkgs[@]}" || fail "依赖安装失败"
            # 安装后再次校验（仅校验本轮缺失过的命令）
            for cmd in "${missing_cmds[@]}"; do
                command -v "${cmd}" >/dev/null 2>&1 || fail "依赖 ${cmd_pkg_map[${cmd}]} 安装后仍不可用"
            done
            echo "-- 依赖安装完成"
            ;;
    esac
}
# -------------el 1. 依赖检查 ----------------

check_dependencies

# -------------sl 1.5 编译环境检测（ABI 指纹） ----------------
detect_environment() {
    echo "-- 检测编译环境..."

    # 发行版检测（/etc/os-release，覆盖 Ubuntu/Debian/CentOS/openEuler 等）
    if [ -r /etc/os-release ]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        echo "   - 发行版:   ${PRETTY_NAME:-${ID:-未知}} (ID=${ID:-unknown}${VERSION_ID:+, VERSION_ID=${VERSION_ID}})"
        case "${ID:-unknown}" in
            ubuntu|debian|linuxmint) ;;
            *) echo "   - 注意: 当前发行版非 Debian/Ubuntu 系，本脚本依赖自动安装走 apt，其他发行版请手动安装依赖" ;;
        esac
    else
        echo "   - 发行版:   未知（未找到 /etc/os-release）"
    fi
    echo "   - 内核:     $(uname -r)"
    echo "   - 架构:     $(uname -m)"

    # 编译器选择：--gcc/--clang <ver> 指定版本优先；否则 g++ 优先，clang++ 回退（与 cmake/AbiInfo.cmake 逻辑一致）
    CXX_KIND="gcc"
    if [ -n "${GCC_VER}" ]; then
        CXX_COMPILER_BIN="$(command -v "g++-${GCC_VER}")"
        CXX_VER="${GCC_VER}"
        echo "   - 版本指定: --gcc ${GCC_VER} → g++-${GCC_VER}（构建目录 build-gcc-${GCC_VER}，多版本产物互不覆盖）"
    elif [ -n "${CLANG_VER}" ]; then
        CXX_COMPILER_BIN="$(command -v "clang++-${CLANG_VER}")"
        CXX_KIND="clang"
        CXX_VER="${CLANG_VER}"
        echo "   - 版本指定: --clang ${CLANG_VER} → clang++-${CLANG_VER}（构建目录 build-clang-${CLANG_VER}，多版本产物互不覆盖）"
        echo "   - ABI 提示: Clang 产物与 GCC 产物不通用，下游工程请使用相同编译器"
    elif command -v g++ >/dev/null 2>&1; then
        CXX_COMPILER_BIN="$(command -v g++)"
    elif command -v clang++ >/dev/null 2>&1; then
        CXX_COMPILER_BIN="$(command -v clang++)"
        CXX_KIND="clang"
        echo "   - 注意: 未找到 g++，回退使用 clang++（ABI 与 g++ 产物不通用，请下游保持一致）"
    else
        fail "未找到 g++ 或 clang++，请先安装: sudo apt-get install g++"
    fi
    # 省略版本参数时探测主版本号用于产物命名（-dumpfullversion 兼容取法；clang 仅支持 -dumpversion）
    if [ -z "${GCC_VER}" ] && [ -z "${CLANG_VER}" ]; then
        CXX_VER=$(bash -c "${CXX_COMPILER_BIN} -dumpfullversion -dumpversion 2>/dev/null || ${CXX_COMPILER_BIN} -dumpversion")
        CXX_VER="${CXX_VER%%.*}"
        [[ "${CXX_VER}" =~ ^[0-9]+$ ]] || fail "无法探测编译器主版本号(${CXX_COMPILER_BIN})"
    fi
    echo "   - 编译器:   ${CXX_COMPILER_BIN} ($("${CXX_COMPILER_BIN}" --version | head -1))，产物标识 ${CXX_KIND}${CXX_VER}"
    echo "   - CMake:    $(cmake --version | head -1)"
    echo "   - Ninja:    $(ninja --version)"
    echo "-- 完整环境指纹将在 cmake 配置阶段输出，并生成 abi_report.txt 随库安装"
}
detect_environment
# -------------el 1.5 编译环境检测（ABI 指纹） ----------------

# -------------sl 2. 版本与产物路径解析（单一事实来源: 根 CMakeLists.txt + /etc/os-release） ----------------
# 项目名不做硬编码（历史上有 Yomk/YomkServer 两种命名），只锚定 VERSION 字段
YOMK_VERSION="$(sed -n 's/^project([^ ]* VERSION \([0-9][0-9.]*\) LANGUAGES CXX)$/\1/p' "${SCRIPT_DIR}/CMakeLists.txt" | head -1)"
[ -n "${YOMK_VERSION}" ] || fail "未能从 CMakeLists.txt 解析出 project(... VERSION ...) 版本号"
ARCH="$(dpkg --print-architecture)"

# 发行版标识（如 ubuntu22.04；不硬编码发行版，Debian 系机器自动得到 debian12 等）
OS_TAG="unknown"
if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    OS_TAG="${ID}${VERSION_ID:+${VERSION_ID}}"
fi

# 产物输出根固定为仓库 disk/（对齐 build_windows.ps1 的 disk\，已被 .gitignore 覆盖）；
# 安装树/暂存根/deb 均带编译器标识（gcc/clang + 主版本）：多编译版本产物并存，互不覆盖
DISK_DIR="${SCRIPT_DIR}/disk"
STAGE_DIR="${DISK_DIR}/yomk-stage-${CXX_KIND}${CXX_VER}"
DEB_ROOT="${DISK_DIR}/deb-root-${CXX_KIND}${CXX_VER}"
DEB_FILE="${DISK_DIR}/yomkserver_${YOMK_VERSION}_${ARCH}_${CXX_KIND}${CXX_VER}_${OS_TAG}.deb"
MAINTAINER="${MAINTAINER:-Yomk Maintainer <yomk@localhost>}"
mkdir -p "${DISK_DIR}"
echo "-- 版本: ${YOMK_VERSION}(解析自 CMakeLists.txt), 架构: ${ARCH}, 产物标识: ${CXX_KIND}${CXX_VER}"
echo "-- deb 输出: ${DEB_FILE}"
# -------------el 2. 版本与产物路径解析 ----------------

# -------------sl 2.5 交互确定是否编译内部测试 ----------------
# 非交互环境无法询问，默认不编译测试
if [ ! -t 0 ]; then
    BUILD_TESTS=OFF
    echo "-- 非交互环境，默认不编译内部测试"
else
    read -r -p "是否编译框架内部测试？输入 Y 编译，直接回车默认不编译 [y/N]: " answer
    case "${answer}" in
        [yY]*) BUILD_TESTS=ON ;;
        *) BUILD_TESTS=OFF ;;
    esac
fi
echo "-- 编译内部测试: ${BUILD_TESTS}"
# -------------el 2.5 交互确定是否编译内部测试 ----------------

# -------------sl 3. 配置、编译、安装到暂存树（无需 sudo） ----------------
# 生成器切换防护（非破坏式）：旧构建目录缓存为其他生成器（如 Unix Makefiles）时，
# 提示手动删除后重跑，不自动清空——build/ 内可能有用户自留的产物（对齐 build_windows.ps1 同名防护）
if [ -f "${BUILD_DIR}/CMakeCache.txt" ]; then
    CACHE_GEN="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${BUILD_DIR}/CMakeCache.txt" | head -1)"
    if [ -n "${CACHE_GEN}" ] && [ "${CACHE_GEN}" != "Ninja" ]; then
        fail "${BUILD_DIR} 缓存的生成器（${CACHE_GEN}）与本轮所需（Ninja）不一致。请手动删除 ${BUILD_DIR} 目录后重新运行本脚本"
    fi
fi
echo "-- 开始配置（安装前缀 = 暂存树 ${STAGE_DIR}）..."
cmake -S "${SCRIPT_DIR}" -B "${BUILD_DIR}" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="${STAGE_DIR}" \
    -DCMAKE_CXX_COMPILER="${CXX_COMPILER_BIN}" \
    -DYOMK_BUILD_TESTS="${BUILD_TESTS}" \
    || fail "cmake 配置失败"

echo "-- 开始编译..."
cmake --build "${BUILD_DIR}" -j"$(nproc)" || fail "编译失败"

echo "-- 安装到暂存树（无需 sudo）..."
rm -rf "${STAGE_DIR}"
# 清理历史 sudo 安装残留的 install_manifest.txt（旧脚本 sudo cmake --install 时代写入，
# root 属主会阻断无 sudo 安装；该文件为 cmake --install 每轮重新生成的纯构建产物，删除无损）
rm -f "${BUILD_DIR}/install_manifest.txt"
cmake --install "${BUILD_DIR}" || fail "安装到暂存树失败"
# -------------el 3. 配置、编译、安装到暂存树 ----------------

# -------------sl 4. 组装 deb 暂存根（内容根 = /opt/yomk） ----------------
rm -rf "${DEB_ROOT}"
mkdir -p "${DEB_ROOT}/DEBIAN"
cmake --install "${BUILD_DIR}" --prefix "${DEB_ROOT}/opt/yomk" || fail "暂存根安装失败"

# 分发 install_env.sh：仅进 deb 暂存根，不进暂存安装树（后者保持与源码 cmake --install 树一致）
mkdir -p "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts"
cp -a "${SCRIPT_DIR}/scripts/install_env.sh" "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts/"
chmod 755 "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts/install_env.sh"

# DEBIAN/control（heredoc 无引号，展开版本/架构/维护者变量）
cat > "${DEB_ROOT}/DEBIAN/control" <<EOF
Package: yomkserver
Version: ${YOMK_VERSION}
Architecture: ${ARCH}
Section: devel
Priority: optional
Maintainer: ${MAINTAINER}
Depends: libc6 (>= 2.17), libgcc-s1, libstdc++6 (>= 9)
Description: YomkServer modular C++ framework (${CXX_KIND} ${CXX_VER} build)
 Library, headers, CMake package config and example programs.
 Install root: /opt/yomk; postinst runs the bundled install_env.sh
 (same shared script as source-code install) for system-level config.
EOF

# DEBIAN/postinst（heredoc 带引号防展开）：调用随包 install_env.sh，与源码安装共用同一脚本
cat > "${DEB_ROOT}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
# 调用随包分发的 install_env.sh(与源码安装共享同一脚本,单一事实来源)
# postinst 以 root 运行;脚本内部 sudo 在 root 身份下直接放行(Ubuntu 默认 sudoers)
set -e
/opt/yomk/share/YomkServer/scripts/install_env.sh /opt/yomk
EOF

# DEBIAN/prerm（heredoc 带引号防展开）：卸载时清理 /etc 配置，文件由 dpkg 自行删除
cat > "${DEB_ROOT}/DEBIAN/prerm" <<'EOF'
#!/bin/sh
# 清理安装阶段写入的系统级配置(/opt/yomk 文件由 dpkg 自行删除)
# install_env.sh 无卸载逻辑,卸载清理为 prerm 专用逻辑
set -e
rm -f /etc/profile.d/yomk.sh /etc/ld.so.conf.d/yomk.conf
sed -i '/# >>> YomkServer environment >>>/,/# <<< YomkServer environment <<</d' /etc/bash.bashrc
ldconfig
EOF

chmod 755 "${DEB_ROOT}/DEBIAN/postinst" "${DEB_ROOT}/DEBIAN/prerm"
echo "-- 暂存根: ${DEB_ROOT}(内容根 /opt/yomk + DEBIAN)"
# -------------el 4. 组装 deb 暂存根 ----------------

# -------------sl 5. dpkg-deb 打包 ----------------
dpkg-deb --build --root-owner-group "${DEB_ROOT}" "${DEB_FILE}" || fail "dpkg-deb 打包失败"
# -------------el 5. dpkg-deb 打包 ----------------

# -------------sl 6. 一致性验证 ----------------
# 6.1 暂存安装树 vs 暂存根：除 scripts/(deb 独有分发物)外零差异 → 实证 deb 内容 = 源码安装树
diff -r --exclude=scripts "${STAGE_DIR}" "${DEB_ROOT}/opt/yomk" \
    || fail "暂存安装树与 deb 暂存根不一致"

# 6.2 维护脚本语法
sh -n "${DEB_ROOT}/DEBIAN/postinst" || fail "postinst 语法错误"
sh -n "${DEB_ROOT}/DEBIAN/prerm" || fail "prerm 语法错误"

# 6.3 deb 元数据与清单
dpkg-deb --info "${DEB_FILE}" >/dev/null || fail "deb 元数据异常"
dpkg-deb --contents "${DEB_FILE}" >/dev/null || fail "deb 清单异常"

# 6.4 readelf 抽查：示例程序无 RPATH（与源码安装产物一致）、NEEDED 为对应编译器 ABI
if command -v readelf >/dev/null 2>&1; then
    if readelf -d "${STAGE_DIR}/bin/ExampleYomkService" | grep -Eq 'RPATH|RUNPATH'; then
        fail "示例程序意外包含 RPATH(与源码安装产物不一致)"
    fi
    echo "-- readelf 抽查通过: 示例程序无 RPATH(与源码安装一致)"
    echo "   libYomkServer.so 依赖:"
    readelf -d "${STAGE_DIR}/lib/libYomkServer.so" | grep NEEDED | sed 's/^/   /' || true
else
    echo "-- 未安装 readelf,跳过 ELF 抽查"
fi

echo "-- 一致性验证通过: 暂存安装树与暂存根 diff 零差异(除随包分发的 install_env.sh)"
# -------------el 6. 一致性验证 ----------------

# -------------sl 6.5 本机安装（--install）：YOMK_PREFIX_PATH 单一事实来源 ----------------
# 缺省（无 --install）不进入本段：纯打包路径零环境写入（对齐 build_windows.ps1 默认形态）
if [ "${INSTALL}" = "1" ]; then
    # 路径决策（镜像 build_windows.ps1 sl 5）。读取顺序: 持久层 /etc/profile.d/yomk.sh
    # （install_env.sh 写入的 export YOMK_PREFIX_PATH= 行）优先，回落当前进程环境
    # （对齐 ps1 侧“用户级注册表持久层优先、回落进程环境”的行为）
    PREFIX_PRE_EXISTED=0
    INSTALL_PREFIX=""
    if [ -r /etc/profile.d/yomk.sh ]; then
        INSTALL_PREFIX="$(sed -n 's/^\(export \)\{0,1\}YOMK_PREFIX_PATH=//p' /etc/profile.d/yomk.sh | tail -1)"
        INSTALL_PREFIX="${INSTALL_PREFIX%\"}"
        INSTALL_PREFIX="${INSTALL_PREFIX#\"}"
    fi
    if [ -z "${INSTALL_PREFIX}" ]; then
        INSTALL_PREFIX="${YOMK_PREFIX_PATH:-}"
    fi
    if [ -n "${INSTALL_PREFIX}" ]; then
        PREFIX_PRE_EXISTED=1
        INSTALL_PREFIX="${INSTALL_PREFIX%/}"
        echo "-- 检测到已记录的安装路径: YOMK_PREFIX_PATH=${INSTALL_PREFIX}"
        # 非交互/EOF 时空答案按确认处理（对齐 ps1 Read-Prompt EOF→默认语义）
        read -r -p "确认安装到该路径?（已记录路径不支持修改）[Y/n]: " answer || true
        if [ -n "${answer:-}" ] && [[ "${answer}" =~ ^[nN] ]]; then
            echo "已取消安装（deb 包已产出: ${DEB_FILE}，可分发或目标机 sudo dpkg -i 手动安装）。"
            echo "本脚本不修改已存在的 YOMK_PREFIX_PATH：更换安装路径请手动修改该环境变量后重新运行 --install。"
            exit 1
        fi
    else
        echo "-- 未检测到 YOMK_PREFIX_PATH，所选安装路径将写入该变量持久生效"
        read -r -p "请输入安装路径 [默认: ${DEFAULT_INSTALL_PREFIX}]: " input_prefix || true
        INSTALL_PREFIX="${input_prefix:-${DEFAULT_INSTALL_PREFIX}}"
        # 展开 ~ 为 $HOME；非绝对路径自动补全为基于当前目录的绝对路径（沿用旧版 sl 2 路径规范化）
        INSTALL_PREFIX="${INSTALL_PREFIX/#\~/$HOME}"
        if [[ "${INSTALL_PREFIX}" != /* ]]; then
            INSTALL_PREFIX="$(pwd)/${INSTALL_PREFIX}"
        fi
    fi
    # 去除末尾的 /（根目录除外）
    INSTALL_PREFIX="${INSTALL_PREFIX%/}"
    [ -z "${INSTALL_PREFIX}" ] && INSTALL_PREFIX="/"
    echo "-- 安装到: ${INSTALL_PREFIX}"

    # 覆盖式复制（与 cmake --install 同语义：只增改，不清理前缀内陈旧文件）；不可创建/不可写时 sudo
    mkdir -p "${INSTALL_PREFIX}" 2>/dev/null || sudo mkdir -p "${INSTALL_PREFIX}" || fail "无法创建安装目录 ${INSTALL_PREFIX}"
    if [ -w "${INSTALL_PREFIX}" ]; then
        cp -rf "${STAGE_DIR}/." "${INSTALL_PREFIX}/" || fail "安装复制失败"
    else
        sudo cp -rf "${STAGE_DIR}/." "${INSTALL_PREFIX}/" || fail "安装复制失败"
    fi

    # 系统级注册（环境变量持久层 / 动态库路径 / 安装校验）：与 README 手动 CMake 安装共用同一脚本；
    # 已记录分支写同值幂等，保证 --install 与源码安装最终结果完全一致
    "${SCRIPT_DIR}/scripts/install_env.sh" "${INSTALL_PREFIX}" || fail "安装后环境配置失败"
    # 子进程内的 export 不会带回本脚本，此处同步当前会话变量（PATH 叠加幂等，同一会话内重跑不叠加）
    export YOMK_PREFIX_PATH="${INSTALL_PREFIX}"
    case ":${PATH}:" in
        *":${YOMK_PREFIX_PATH}/bin:"*) ;;
        *) export PATH="${YOMK_PREFIX_PATH}/bin:${PATH}" ;;
    esac
fi
# -------------el 6.5 本机安装 ----------------

# -------------sl 7. 打包成功提示 ----------------
echo ""
echo "==========================================="
echo " YomkServer deb 打包成功!"
echo "-------------------------------------------"
echo " deb 包:        ${DEB_FILE}"
echo " 版本/架构:     ${YOMK_VERSION} / ${ARCH}(${CXX_KIND}${CXX_VER}, ${CXX_COMPILER_BIN})"
echo " 暂存安装树:    ${STAGE_DIR}"
echo " 库文件指纹:    $(md5sum "${STAGE_DIR}/lib/libYomkServer.so" | awk '{print $1}')"
echo " ABI 提示:      下游工程请使用相同编译器版本（完整环境指纹见 abi_report.txt，随包安装至目标机 /opt/yomk/share/YomkServer/）"
echo ""
echo "目标机安装/验证/卸载:"
echo "   sudo dpkg -i ${DEB_FILE}   # 安装(postinst 自动完成系统级配置)"
echo "   ExampleYomkService         # 新开终端直接运行验证"
echo "   dpkg -r yomkserver         # 卸载(prerm 自动清理 /etc 配置)"
if [ "${INSTALL}" = "1" ]; then
    echo "-------------------------------------------"
    echo " 本机安装:       ${INSTALL_PREFIX}"
    # 注记与 sl 6.5 分支对应: 已存在仅确认不改写 / 首次安装写入持久层
    if [ "${PREFIX_PRE_EXISTED}" = "1" ]; then
        echo " YOMK_PREFIX_PATH: ${YOMK_PREFIX_PATH} (已存在，未修改)"
    else
        echo " YOMK_PREFIX_PATH: ${YOMK_PREFIX_PATH} (首次写入 /etc/profile.d，新终端生效)"
    fi
    echo " 验证:           新开终端直接运行 ExampleYomkService 等示例程序"
fi
if [ "${BUILD_TESTS}" = "ON" ]; then
    echo "内部测试程序已编译于 ${BUILD_DIR}/bin（仅供开发验证，不随包安装）"
    echo "逐版本运行验证: ./test/run_tests.sh --bin ${BUILD_DIR}/bin"
fi
echo "==========================================="
# -------------el 7. 打包成功提示 ----------------
