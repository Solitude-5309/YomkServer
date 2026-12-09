#!/bin/bash
# YomkServerPy Ubuntu 一键编译安装脚本
# 用法: ./build_ubuntu.sh [--gcc <ver> | --clang <ver>]（两参数互斥）
#   --gcc <ver>   指定 GCC 版本（如 9/10/11/12/13，须已安装 gcc-<ver>）。
#                 指定后构建目录隔离为 build-gcc-<ver>，多版本产物互不覆盖；
#                 配合测试运行器的 --prefix 参数逐版本验证:
#                   ./test/run_tests.sh --prefix build-gcc-<ver>/prefix
#   --clang <ver> 指定 Clang 版本（如 11/12/13/14/15，须已安装 clang-<ver>），
#                 构建目录隔离为 build-clang-<ver>，验证方式同上
#                 （22.04 官方源含 clang-11~15；更高版本走 apt.llvm.org）
#                 省略参数时使用 PATH 默认 gcc（CC 环境变量可覆盖）与 build/ 目录
# 功能:
#   1. 检查编译依赖(cmake/gcc/python3/cython + Python.h + readerwriterlock)，缺失时可选自动安装
#   2. 交互输入安装路径(默认 /opt/yomk)，固定 Release 编译并安装
#   3. 安装后调用 scripts/install_env.sh 完成系统级配置（与 README 手动 CMake 安装共用同一脚本，
#      保证两种安装方式最终结果完全一致）:
#      - 创建环境变量 YOMK_PREFIX_PATH 记录安装路径
#      - 创建 PYTHONPATH 指向安装产物 lib/pythonX.Y/site-packages
#   4. 将安装路径暴露到系统:
#      - /etc/profile.d/yomkpy.sh: 登录 shell（ssh/console）生效
#      - /etc/bash.bashrc 追加引用: 桌面终端等非登录交互式 shell 生效
#      新开任意终端即可直接 import yomk.*（无需手动 export PYTHONPATH）

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
BUILD_DIR="${SCRIPT_DIR}/build"
DEFAULT_INSTALL_PREFIX="/opt/yomk"
PROFILE_SCRIPT="/etc/profile.d/yomkpy.sh"

fail() {
    echo "错误: $1" >&2
    exit 1
}

# -------------sl 0. 参数解析（--gcc/--clang <ver> 多版本编译，对齐 build_windows.ps1 的 --toolset 模式） ----------------
GCC_VER=""
CLANG_VER=""
while [ $# -gt 0 ]; do
    case "$1" in
        --gcc)
            [ $# -ge 2 ] || fail "参数 --gcc 需要版本号，如: ./build_ubuntu.sh --gcc 9"
            GCC_VER="$2"; shift ;;
        --clang)
            [ $# -ge 2 ] || fail "参数 --clang 需要版本号，如: ./build_ubuntu.sh --clang 15"
            CLANG_VER="$2"; shift ;;
        -h|--help)
            sed -n '3,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) fail "未知参数 '$1'，用法: ./build_ubuntu.sh [--gcc <ver> | --clang <ver>]（--help 查看说明）" ;;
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
    local missing_pips=()
    # 依赖命令 -> apt 包名
    declare -A cmd_pkg_map=(
        [cmake]="cmake"
        [gcc]="gcc"
        [python3]="python3"
    )

    # 指定版本时校验 gcc-<ver>/clang-<ver>：缺失不自动安装（apt 源可能无此版本，如 GCC 13 走 PPA），
    # 直接报错并列出本机已装版本与对应安装途径（对齐 build_windows.ps1 --toolset 的报错口径）
    if [ -n "${GCC_VER}" ]; then
        if ! command -v "gcc-${GCC_VER}" >/dev/null 2>&1; then
            echo "错误: 未安装 gcc-${GCC_VER}，本机已安装:"
            ls /usr/bin/gcc-* 2>/dev/null | sed 's|.*/||' | grep -E '^gcc-[0-9]+$' | sort -uV | sed 's/^/   - /'
            echo "   安装提示（Ubuntu 22.04）:"
            echo "     - GCC 9/10/12: sudo apt install gcc-<ver>"
            echo "     - GCC 13: 常规走 PPA: sudo add-apt-repository ppa:ubuntu-toolchain-r/test &&"
            echo "       sudo apt update && sudo apt install gcc-13"
            echo "       （PPA 网络受限或 jammy 无对应包时，可用 xPack 独立工具链，GitHub release 解压即用）:"
            echo "         sudo ln -sf <xpack目录>/bin/gcc /usr/local/bin/gcc-13（接入本脚本的 gcc-<ver> 约定）"
            echo "         产物运行时需自带 13.2 运行库: 跑产物前 LD_LIBRARY_PATH=<xpack目录>/lib64"
            exit 1
        fi
    elif [ -n "${CLANG_VER}" ]; then
        if ! command -v "clang-${CLANG_VER}" >/dev/null 2>&1; then
            echo "错误: 未安装 clang-${CLANG_VER}，本机已安装:"
            ls /usr/bin/clang-* 2>/dev/null | sed 's|.*/||' | grep -E '^clang-[0-9]+$' | sort -uV | sed 's/^/   - /'
            echo "   安装提示（Ubuntu 22.04）:"
            echo "     - Clang 11~15（官方源均含）: sudo apt install clang-<ver>"
            echo "     - 更高版本（16+）走 LLVM 官方源: curl -fsSL https://apt.llvm.org/llvm.sh -o llvm.sh"
            echo "       && chmod +x llvm.sh && sudo ./llvm.sh <ver>"
            exit 1
        fi
    fi

    # 指定版本时编译器已单独校验，仅检查其余依赖
    local check_cmds=(cmake python3)
    if [ -z "${GCC_VER}" ] && [ -z "${CLANG_VER}" ]; then
        check_cmds+=(gcc)
    fi
    for cmd in "${check_cmds[@]}"; do
        if ! command -v "${cmd}" >/dev/null 2>&1; then
            missing_pkgs+=("${cmd_pkg_map[${cmd}]}")
        fi
    done

    # Cython 源码 -> C 转译（pip 包提供）：按解释器模块调用检测，与 CMake 侧
    # 回退形态一致——可执行入口装在 user-site 时（~/.local/bin 不在 PATH）
    # command -v 会误判缺失
    if ! python3 -m cython --version >/dev/null 2>&1; then
        missing_pips+=("cython")
    fi

    # Python 开发头文件（Python.h，编译扩展必需）
    if ! python3 -c "import sysconfig, os; assert os.path.exists(os.path.join(sysconfig.get_paths()['include'], 'Python.h'))" >/dev/null 2>&1; then
        missing_pkgs+=("python3-dev")
    fi

    # Python 运行时依赖（YomkServerPy import readerwriterlock）
    if ! python3 -c "import readerwriterlock" >/dev/null 2>&1; then
        missing_pips+=("readerwriterlock")
    fi

    if [ ${#missing_pkgs[@]} -eq 0 ] && [ ${#missing_pips[@]} -eq 0 ]; then
        if [ -n "${GCC_VER}" ]; then
            echo "-- 依赖检查通过: cmake, python3, python3-dev, cython, readerwriterlock 均已安装（编译器 gcc-${GCC_VER} 已单独校验）"
        elif [ -n "${CLANG_VER}" ]; then
            echo "-- 依赖检查通过: cmake, python3, python3-dev, cython, readerwriterlock 均已安装（编译器 clang-${CLANG_VER} 已单独校验）"
        else
            echo "-- 依赖检查通过: cmake, gcc, python3, python3-dev, cython, readerwriterlock 均已安装"
        fi
        return 0
    fi

    echo "-- 检测到缺失以下依赖:"
    for pkg in "${missing_pkgs[@]:-}"; do
        [ -n "${pkg}" ] && echo "   - ${pkg} (apt)"
    done
    for pkg in "${missing_pips[@]:-}"; do
        [ -n "${pkg}" ] && echo "   - ${pkg} (pip)"
    done

    # 非交互环境无法询问，按「否」处理
    if [ ! -t 0 ]; then
        echo "错误: 非交互环境无法自动安装依赖，请手动执行:" >&2
        [ ${#missing_pkgs[@]} -gt 0 ] && echo "   sudo apt-get install -y ${missing_pkgs[*]}" >&2
        [ ${#missing_pips[@]} -gt 0 ] && echo "   python3 -m pip install ${missing_pips[*]}" >&2
        exit 1
    fi

    read -r -p "是否自动安装缺失依赖？[Y/n]，默认: Y " answer
    case "${answer}" in
        [nN]*)
            echo "已取消自动安装，请手动执行以下命令后重新运行本脚本:"
            [ ${#missing_pkgs[@]} -gt 0 ] && echo "   sudo apt-get install -y ${missing_pkgs[*]}"
            [ ${#missing_pips[@]} -gt 0 ] && echo "   python3 -m pip install ${missing_pips[*]}"
            exit 1
            ;;
        *)
            if [ ${#missing_pkgs[@]} -gt 0 ]; then
                echo "-- 开始自动安装依赖: ${missing_pkgs[*]}"
                sudo apt-get update || fail "apt-get update 失败"
                sudo apt-get install -y "${missing_pkgs[@]}" || fail "依赖安装失败"
            fi
            if [ ${#missing_pips[@]} -gt 0 ]; then
                echo "-- 开始自动安装依赖: python3 -m pip install ${missing_pips[*]}"
                python3 -m pip install "${missing_pips[@]}" || fail "依赖安装失败"
            fi
            # 安装后再次校验（cython 与检测同语义：解释器模块调用，不受 PATH 影响）
            for cmd in "${check_cmds[@]}"; do
                command -v "${cmd}" >/dev/null 2>&1 || fail "依赖 ${cmd} 安装后仍不可用"
            done
            python3 -m cython --version >/dev/null 2>&1 || fail "依赖 cython 安装后仍不可用"
            python3 -c "import readerwriterlock" >/dev/null 2>&1 || fail "依赖 readerwriterlock 安装后仍不可用"
            echo "-- 依赖安装完成"
            ;;
    esac
}
# -------------el 1. 依赖检查 ----------------

check_dependencies

# -------------sl 1.5 编译环境检测 ----------------
detect_environment() {
    echo "-- 检测编译环境..."

    # 发行版检测（/etc/os-release，覆盖 Ubuntu/Debian/CentOS/openEuler 等）
    if [ -r /etc/os-release ]; then
        # shellcheck disable=SC1091
        . /etc/os-release
        echo "   - 发行版:   ${PRETTY_NAME:-${ID:-未知}} (ID=${ID:-unknown}${VERSION_ID:+, VERSION_ID=${VERSION_ID}})"
        case "${ID:-unknown}" in
            ubuntu|debian|linuxmint) ;;
            *) echo "   - 注意: 当前发行版非 Debian/Ubuntu 系，本脚本依赖自动安装走 apt/pip，其他发行版请手动安装依赖" ;;
        esac
    else
        echo "   - 发行版:   未知（未找到 /etc/os-release）"
    fi
    echo "   - 内核:     $(uname -r)"
    echo "   - 架构:     $(uname -m)"
    echo "   - Python:   $(python3 --version 2>&1)"
    echo "   - Cython:   $(python3 -m cython --version 2>&1)"

    # 编译器选择：--gcc/--clang <ver> 指定版本优先；CC 环境变量次之；否则 gcc 优先、clang 回退
    if [ -n "${GCC_VER}" ]; then
        C_COMPILER_BIN="$(command -v "gcc-${GCC_VER}")"
        echo "   - 版本指定: --gcc ${GCC_VER} → gcc-${GCC_VER}（构建目录 build-gcc-${GCC_VER}，多版本产物互不覆盖）"
    elif [ -n "${CLANG_VER}" ]; then
        C_COMPILER_BIN="$(command -v "clang-${CLANG_VER}")"
        echo "   - 版本指定: --clang ${CLANG_VER} → clang-${CLANG_VER}（构建目录 build-clang-${CLANG_VER}，多版本产物互不覆盖）"
        echo "   - ABI 提示: Clang 构建的扩展建议下游保持相同编译器（与 GCC 产物混用存在风险）"
    elif [ -n "${CC}" ] && command -v "${CC}" >/dev/null 2>&1; then
        C_COMPILER_BIN="$(command -v "${CC}")"
    elif command -v gcc >/dev/null 2>&1; then
        C_COMPILER_BIN="$(command -v gcc)"
    elif command -v clang >/dev/null 2>&1; then
        C_COMPILER_BIN="$(command -v clang)"
        echo "   - 注意: 未找到 gcc，回退使用 clang（下游请保持相同编译器）"
    else
        fail "未找到 gcc 或 clang，请先安装: sudo apt-get install gcc"
    fi
    echo "   - 编译器:   ${C_COMPILER_BIN} ($("${C_COMPILER_BIN}" --version | head -1))"
    echo "   - CMake:    $(cmake --version | head -1)"
    echo "-- 完整环境指纹将在 cmake 配置阶段输出，并生成 abi_report.txt 随库安装"
}
detect_environment
# -------------el 1.5 编译环境检测 ----------------

# -------------sl 2. 交互确定安装路径 ----------------
read -r -p "请输入安装路径 [默认: ${DEFAULT_INSTALL_PREFIX}]: " input_prefix
INSTALL_PREFIX="${input_prefix:-${DEFAULT_INSTALL_PREFIX}}"

# 展开 ~ 为 $HOME
INSTALL_PREFIX="${INSTALL_PREFIX/#\~/$HOME}"
# 非绝对路径自动补全为基于当前目录的绝对路径
if [[ "${INSTALL_PREFIX}" != /* ]]; then
    INSTALL_PREFIX="$(pwd)/${INSTALL_PREFIX}"
fi
# 去除末尾的 /（根目录除外）
INSTALL_PREFIX="${INSTALL_PREFIX%/}"
[ -z "${INSTALL_PREFIX}" ] && INSTALL_PREFIX="/"

echo "-- 安装路径: ${INSTALL_PREFIX}"
# -------------el 2. 交互确定安装路径 ----------------

# -------------sl 3. 配置、编译、安装 ----------------
echo "-- 开始配置..."
cmake -S "${SCRIPT_DIR}" -B "${BUILD_DIR}" \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="${INSTALL_PREFIX}" \
    -DCMAKE_C_COMPILER="${C_COMPILER_BIN}" \
    || fail "cmake 配置失败"

echo "-- 开始编译..."
cmake --build "${BUILD_DIR}" -j"$(nproc)" || fail "编译失败"

echo "-- 开始安装..."
sudo cmake --install "${BUILD_DIR}" || fail "安装失败"
# -------------el 3. 配置、编译、安装 ----------------

# -------------sl 4. 安装后系统级配置（共享脚本，与手动 CMake 安装完全一致） ----------------
# 环境变量持久化与安装校验逻辑抽至 scripts/install_env.sh，
# 由本脚本与 README 手动 CMake 安装共用，保证两种安装方式最终结果完全一致
echo "-- 执行安装后系统级配置（环境变量 / 安装校验）..."
"${SCRIPT_DIR}/scripts/install_env.sh" "${INSTALL_PREFIX}" || fail "安装后环境配置失败"
# 子进程内的 export 不会带回本脚本，此处同步当前会话变量
# （PYTHONPATH 叠加幂等：同一会话内重跑构建不叠加）
export YOMK_PREFIX_PATH="${INSTALL_PREFIX}"
PY_SITE_DIR=$(ls -d "${INSTALL_PREFIX}"/lib/python*[0-9].[0-9]*/site-packages 2>/dev/null | head -1)
if [ -n "${PY_SITE_DIR}" ]; then
    case ":${PYTHONPATH}:" in
        *":${PY_SITE_DIR}:"*) ;;
        *) export PYTHONPATH="${PY_SITE_DIR}:${PYTHONPATH}" ;;
    esac
fi
# -------------el 4. 安装后系统级配置（与手动 CMake 安装共用 scripts/install_env.sh） ----------------

# -------------sl 5. 安装成功提示 ----------------
# 安装结果校验（旧合并面 + 新 yomk/ 命名空间包 + 七域 import 冒烟）已由 scripts/install_env.sh 完成
echo ""
echo "==========================================="
echo " YomkServerPy 安装成功!"
echo "-------------------------------------------"
echo " 安装路径:         ${INSTALL_PREFIX}"
echo " YOMK_PREFIX_PATH: ${YOMK_PREFIX_PATH}"
echo " PYTHONPATH:       ${PY_SITE_DIR}"
echo " 编译器:           ${C_COMPILER_BIN} ($("${C_COMPILER_BIN}" --version | head -1))"
echo " 环境指纹报告:     ${INSTALL_PREFIX}/share/YomkServerPy/abi_report.txt"
echo " 新包命名空间包（安装于 ${PY_SITE_DIR}/yomk）:"
for d in boot server ctx event_loop fn_pool log srv_info; do
    echo "   - yomk/${d}/"
done
echo "   - yomk/msgs/{server,ctx,event_loop,fn_pool,log,srv_info}/"
echo " 示例（不随库安装，位于源码树 examples/ 目录，进入源码目录直接运行）:"
echo "   - examples/ExampleYomkService.py"
echo "   - examples/ExampleYomkContext.py"
echo "   - examples/ExampleYomkEventLoop.py"
echo "   - examples/ExampleYomkFunctionPool.py"
echo "   - examples/ExampleYomkLogger.py"
echo "   - examples/ExampleYomkServerInfo.py"
echo "==========================================="
echo ""
echo "新开任意终端即可直接使用（无需手动 source）:"
echo "  - echo \$YOMK_PREFIX_PATH 查看安装路径"
echo "  - python3 -c 'import yomk.server; import yomk.msgs.server' 验证安装"
if [ -n "${GCC_VER}" ] || [ -n "${CLANG_VER}" ]; then
    echo "  - ./test/run_tests.sh --prefix ${BUILD_DIR}/prefix 运行全量测试（隔离构建产物，多版本产物互不覆盖）"
else
    echo "  - ./test/run_tests.sh 运行全量测试"
fi
echo "当前终端立即生效请执行: source ${PROFILE_SCRIPT}"
# -------------el 5. 安装成功提示 ----------------
