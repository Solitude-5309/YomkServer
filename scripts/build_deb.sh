#!/bin/bash
# YomkServer deb 打包脚本(Ubuntu/Debian)
# 用法: ./scripts/build_deb.sh [--gcc <ver> | --clang <ver>] [-o <dir>]
#   --gcc <ver>  指定 GCC 版本(如 9/10/11/12,须已安装 g++-<ver>)
#                省略时使用本机默认编译器:PATH 默认 g++ 优先,无 g++ 回退 clang++
#                (与 build_ubuntu.sh 行为一致;Ubuntu 22.04 默认 g++-11、24.04 默认 g++-13,
#                 不写死版本号,产物命名自动探测编译器主版本)
#   --clang <ver> 指定 Clang 版本(如 11/12/13/14/15,须已安装 clang++-<ver>;22.04 官方源含 11~15)
#                与 --gcc 互斥;Clang 产物 ABI 与 GCC 不通用,下游工程请保持同编译器
#   -o <dir>     指定产物输出根目录:deb、yomk-stage 安装树、deb-root 暂存根均落此目录
#                (支持 ~ 与相对路径,目录不存在自动创建),省略时输出到仓库 tmp/ 下
# 功能:
#   1. 本机默认编译器(或 --gcc <ver> / --clang <ver> 指定版本)编译 YomkServer
#      (构建参数与 build_ubuntu.sh --gcc <ver> 逐字一致,产物字节级可比)
#   2. 安装到 <输出目录>/yomk-stage-<编译器标识>(临时安装树,无需 sudo)
#   3. 组装 deb 暂存根 <输出目录>/deb-root-<编译器标识>(内容根 /opt/yomk,与源码安装树同源同参)
#      - scripts/install_env.sh 随包分发到 /opt/yomk/share/YomkServer/scripts/,
#        postinst 一行调用它完成系统级配置,保证目标机 dpkg -i 后体验与源码
#        安装完全一致(单一事实来源,零逻辑复制)
#   4. dpkg-deb 打包为 <输出目录>/yomkserver_<版本>_<架构>_<编译器>_<发行版>.deb
#      (版本解析自 CMakeLists.txt;编译器标识 gcc<主版本>/clang<主版本>;发行版如 ubuntu22.04 来源 /etc/os-release;多编译版本并存不覆盖)
#   5. 一致性验证:安装树 vs 暂存根 diff 零差异、deb 元数据/清单、readelf 抽查
# 约束:
#   - 打包机全程无需 sudo、不写 /etc(postinst 仅在目标机 dpkg -i 时以 root 执行)
#   - 除本脚本外不修改仓库任何文件
#   - 目标机安装要求:Ubuntu 桌面/服务器默认自带 sudo(root 下 sudo 直接放行)

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${REPO_ROOT}"

fail() {
    echo "错误: $1" >&2
    exit 1
}

# -------------sl 0. 参数解析(--gcc <ver> / --clang <ver> / -o <dir>,均可省略;--gcc 与 --clang 互斥) ----------------
GCC_VER=""
CLANG_VER=""
OUT_DIR_ARG=""
while [ $# -gt 0 ]; do
    case "$1" in
        --gcc)
            [ $# -ge 2 ] || fail "参数 --gcc 需要版本号,如: ./scripts/build_deb.sh --gcc 9"
            GCC_VER="$2"; shift ;;
        --clang)
            [ $# -ge 2 ] || fail "参数 --clang 需要版本号,如: ./scripts/build_deb.sh --clang 15"
            CLANG_VER="$2"; shift ;;
        -o|--output)
            [ $# -ge 2 ] || fail "参数 -o 需要输出目录,如: ./scripts/build_deb.sh -o /path/to/dir"
            OUT_DIR_ARG="$2"; shift ;;
        -h|--help)
            sed -n '2,23p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
            exit 0 ;;
        *) fail "未知参数 '$1',用法: ./scripts/build_deb.sh [--gcc <ver> | --clang <ver>] [-o <dir>](--help 查看说明)" ;;
    esac
    shift
done
# --gcc 与 --clang 互斥(编译器唯一);指定版本时版本号须为纯数字;空值(用本机默认编译器)放行
if [ -n "${GCC_VER}" ] && [ -n "${CLANG_VER}" ]; then
    fail "--gcc 与 --clang 互斥,一次只能指定一种编译器"
fi
if [ -n "${GCC_VER}" ]; then
    [[ "${GCC_VER}" =~ ^[0-9]+$ ]] || fail "gcc 版本号须为纯数字,如: ./scripts/build_deb.sh --gcc 9"
fi
if [ -n "${CLANG_VER}" ]; then
    [[ "${CLANG_VER}" =~ ^[0-9]+$ ]] || fail "clang 版本号须为纯数字,如: ./scripts/build_deb.sh --clang 15"
fi
# -------------el 0. 参数解析 ----------------

# -------------sl 1. 依赖检查与编译器选择 ----------------
for cmd in cmake ninja dpkg-deb; do
    if ! command -v "${cmd}" >/dev/null 2>&1; then
        if [ "${cmd}" = "ninja" ]; then
            fail "未安装 ninja,请先安装: sudo apt install ninja-build"
        fi
        fail "未安装 ${cmd},请先安装"
    fi
done

# 编译器选择:--gcc <ver> 指定 g++-<ver>;--clang <ver> 指定 clang++-<ver>;省略时 PATH 默认 g++ 优先、clang++ 回退(与 build_ubuntu.sh 一致)
CXX_KIND="gcc"
if [ -n "${GCC_VER}" ]; then
    command -v "g++-${GCC_VER}" >/dev/null 2>&1 \
        || fail "未安装 g++-${GCC_VER},请先安装(Ubuntu: sudo apt install g++-${GCC_VER})"
    CXX_BIN="$(command -v "g++-${GCC_VER}")"
    CXX_VER="${GCC_VER}"
elif [ -n "${CLANG_VER}" ]; then
    command -v "clang++-${CLANG_VER}" >/dev/null 2>&1 \
        || fail "未安装 clang++-${CLANG_VER},本机已装: $(ls /usr/bin/clang++-* 2>/dev/null | sed 's|.*/||' | sort -uV | tr '\n' ' ');安装提示(Ubuntu 22.04): Clang 11~15 官方源均含,sudo apt install clang-${CLANG_VER};更高版本走 apt.llvm.org"
    CXX_BIN="$(command -v "clang++-${CLANG_VER}")"
    CXX_KIND="clang"
    CXX_VER="${CLANG_VER}"
    echo "-- ABI 提示: Clang 产物与 GCC 产物不通用,下游工程请使用相同编译器"
else
    if command -v g++ >/dev/null 2>&1; then
        CXX_BIN="$(command -v g++)"
    elif command -v clang++ >/dev/null 2>&1; then
        CXX_BIN="$(command -v clang++)"
        CXX_KIND="clang"
        echo "-- 注意: 未找到 g++,回退使用 clang++(ABI 与 g++ 产物不通用,下游工程请保持一致)"
    else
        fail "未找到 g++ 或 clang++,请先安装"
    fi
    # 探测主版本号用于产物命名(-dumpfullversion 兼容取法;clang 仅支持 -dumpversion)
    CXX_VER=$(bash -c "${CXX_BIN} -dumpfullversion -dumpversion 2>/dev/null || ${CXX_BIN} -dumpversion")
    CXX_VER="${CXX_VER%%.*}"
    [[ "${CXX_VER}" =~ ^[0-9]+$ ]] || fail "无法探测编译器主版本号(${CXX_BIN})"
fi
echo "-- 依赖检查通过: ${CXX_BIN}($("${CXX_BIN}" --version | head -1)), cmake, ninja, dpkg-deb"
# -------------el 1. 依赖检查与编译器选择 ----------------

# -------------sl 2. 版本解析(单一事实来源:根 CMakeLists.txt) ----------------
# 项目名不做硬编码(历史上有 Yomk/YomkServer 两种命名),只锚定 VERSION 字段
YOMK_VERSION="$(sed -n 's/^project([^ ]* VERSION \([0-9][0-9.]*\) LANGUAGES CXX)$/\1/p' CMakeLists.txt | head -1)"
[ -n "${YOMK_VERSION}" ] || fail "未能从 CMakeLists.txt 解析出 project(... VERSION ...) 版本号"
ARCH="$(dpkg --print-architecture)"

# 发行版标识(如 ubuntu22.04;来源 /etc/os-release,不硬编码发行版,Debian 系机器自动得到 debian12 等)
OS_TAG="unknown"
if [ -r /etc/os-release ]; then
    # shellcheck disable=SC1091
    . /etc/os-release
    OS_TAG="${ID}${VERSION_ID:+${VERSION_ID}}"
fi

BUILD_DIR="${REPO_ROOT}/build-${CXX_KIND}-${CXX_VER}"

# 产物输出根目录:-o <dir> 指定(自动创建),省略时输出到仓库 tmp/ 下(与 build_ubuntu.sh 同样的 ~ 展开/相对路径规范化)
OUT_DIR="${REPO_ROOT}/tmp"
if [ -n "${OUT_DIR_ARG}" ]; then
    OUT_DIR="${OUT_DIR_ARG/#\~/$HOME}"
    [[ "${OUT_DIR}" != /* ]] && OUT_DIR="$(pwd)/${OUT_DIR}"
    OUT_DIR="${OUT_DIR%/}"
fi
mkdir -p "${OUT_DIR}"

# 安装树/暂存根/deb 均带编译器标识(gcc/clang + 主版本):多编译版本产物并存,互不覆盖
STAGE_DIR="${OUT_DIR}/yomk-stage-${CXX_KIND}${CXX_VER}"
DEB_ROOT="${OUT_DIR}/deb-root-${CXX_KIND}${CXX_VER}"
DEB_FILE="${OUT_DIR}/yomkserver_${YOMK_VERSION}_${ARCH}_${CXX_KIND}${CXX_VER}_${OS_TAG}.deb"
MAINTAINER="${MAINTAINER:-Yomk Maintainer <yomk@localhost>}"
echo "-- 版本: ${YOMK_VERSION}(解析自 CMakeLists.txt), 架构: ${ARCH}"
echo "-- deb 输出: ${DEB_FILE}"
# -------------el 2. 版本解析 ----------------

# -------------sl 3. 配置与编译(参数与 build_ubuntu.sh --gcc <ver> 逐字一致) ----------------
# 不注入任何源码安装不会有的额外参数(如 CMAKE_INSTALL_RPATH),保证 deb 产物
# 与源码 gcc<ver> 安装产物字节级一致;示例程序找 lib 与源码安装同路径(ldconfig)
# 生成器切换防护（非破坏式）：旧构建目录缓存为其他生成器时提示手动删除后重跑（对齐 build_ubuntu.sh）
if [ -f "${BUILD_DIR}/CMakeCache.txt" ]; then
    CACHE_GEN="$(sed -n 's/^CMAKE_GENERATOR:INTERNAL=\(.*\)$/\1/p' "${BUILD_DIR}/CMakeCache.txt" | head -1)"
    if [ -n "${CACHE_GEN}" ] && [ "${CACHE_GEN}" != "Ninja" ]; then
        fail "${BUILD_DIR} 缓存的生成器（${CACHE_GEN}）与本轮所需（Ninja）不一致,请手动删除 ${BUILD_DIR} 目录后重新运行本脚本"
    fi
fi
echo "-- 配置: ${CXX_BIN}, Release, Ninja, 安装前缀 ${STAGE_DIR}"
cmake -S "${REPO_ROOT}" -B "${BUILD_DIR}" -G Ninja \
    -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_INSTALL_PREFIX="${STAGE_DIR}" \
    -DCMAKE_CXX_COMPILER="${CXX_BIN}" \
    -DYOMK_BUILD_TESTS=OFF || fail "cmake 配置失败"

echo "-- 编译: $(nproc) 并行"
cmake --build "${BUILD_DIR}" -j"$(nproc)" || fail "编译失败"
# -------------el 3. 配置与编译 ----------------

# -------------sl 4. 安装到 tmp 安装树 ----------------
rm -rf "${STAGE_DIR}"
cmake --install "${BUILD_DIR}" || fail "安装失败"
echo "-- 安装树: ${STAGE_DIR}"
# -------------el 4. 安装到 tmp 安装树 ----------------

# -------------sl 5. 组装 deb 暂存根(内容根 = /opt/yomk) ----------------
rm -rf "${DEB_ROOT}"
mkdir -p "${DEB_ROOT}/DEBIAN"
cmake --install "${BUILD_DIR}" --prefix "${DEB_ROOT}/opt/yomk" || fail "暂存根安装失败"

# 分发 install_env.sh:仅进 deb 暂存根,不进 tmp 安装树(后者保持与源码 cmake --install 树一致)
mkdir -p "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts"
cp -a "${SCRIPT_DIR}/install_env.sh" "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts/"
chmod 755 "${DEB_ROOT}/opt/yomk/share/YomkServer/scripts/install_env.sh"

# DEBIAN/control(heredoc 无引号,展开版本/架构/维护者变量)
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

# DEBIAN/postinst(heredoc 带引号防展开):调用随包 install_env.sh,与源码安装共用同一脚本
cat > "${DEB_ROOT}/DEBIAN/postinst" <<'EOF'
#!/bin/sh
# 调用随包分发的 install_env.sh(与源码安装共享同一脚本,单一事实来源)
# postinst 以 root 运行;脚本内部 sudo 在 root 身份下直接放行(Ubuntu 默认 sudoers)
set -e
/opt/yomk/share/YomkServer/scripts/install_env.sh /opt/yomk
EOF

# DEBIAN/prerm(heredoc 带引号防展开):卸载时清理 /etc 配置,文件由 dpkg 自行删除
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
# -------------el 5. 组装 deb 暂存根 ----------------

# -------------sl 6. dpkg-deb 打包 ----------------
dpkg-deb --build --root-owner-group "${DEB_ROOT}" "${DEB_FILE}" || fail "dpkg-deb 打包失败"
# -------------el 6. dpkg-deb 打包 ----------------

# -------------sl 7. 一致性验证 ----------------
# 7.1 安装树 vs 暂存根:除 scripts/(deb 独有分发物)外零差异 → 实证 deb 内容 = 源码安装树
diff -r --exclude=scripts "${STAGE_DIR}" "${DEB_ROOT}/opt/yomk" \
    || fail "安装树与 deb 暂存根不一致"

# 7.2 维护脚本语法
sh -n "${DEB_ROOT}/DEBIAN/postinst" || fail "postinst 语法错误"
sh -n "${DEB_ROOT}/DEBIAN/prerm" || fail "prerm 语法错误"

# 7.3 deb 元数据与清单
dpkg-deb --info "${DEB_FILE}" >/dev/null || fail "deb 元数据异常"
dpkg-deb --contents "${DEB_FILE}" >/dev/null || fail "deb 清单异常"

# 7.4 readelf 抽查:示例程序无 RPATH(与源码安装产物一致)、NEEDED 为对应编译器 ABI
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

echo "-- 一致性验证通过: 安装树与暂存根 diff 零差异(除随包分发的 install_env.sh)"
# -------------el 7. 一致性验证 ----------------

# -------------sl 8. 完成摘要 ----------------
echo ""
echo "==========================================="
echo " YomkServer deb 打包成功!"
echo "-------------------------------------------"
echo " deb 包:       ${DEB_FILE}"
echo " 版本/架构:    ${YOMK_VERSION} / ${ARCH}(${CXX_KIND}${CXX_VER}, ${CXX_BIN})"
echo " tmp 安装树:   ${STAGE_DIR}"
echo " 库文件指纹:   $(md5sum "${STAGE_DIR}/lib/libYomkServer.so" | awk '{print $1}')"
echo ""
echo "目标机安装/验证/卸载:"
echo "   sudo dpkg -i ${DEB_FILE}   # 安装(postinst 自动完成系统级配置)"
echo "   ExampleYomkService                                        # 新开终端直接运行验证"
echo "   dpkg -r yomkserver                                        # 卸载(prerm 自动清理 /etc 配置)"
echo "==========================================="
# -------------el 8. 完成摘要 ----------------
