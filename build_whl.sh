#!/bin/bash
# YomkServerPy whl 一键打包脚本（纯 Python 面，pip 生态分发入口）
# 用法: ./build_whl.sh
# 说明:
#   - 打包完全独立于 CMake 编排：直接消费 src/yomk/ 源码树，不依赖 build/ 目录
#     与 build_ubuntu.sh；setuptools 中间产物隔离在 build_whl/（不与 CMake build/
#     构建树冲突）；版本号经 setup.py 从 CMakeLists project(VERSION) 解析，
#     与 CMake 构建同源（双形态产物版本一致）
#   - 产物: dist/yomkserverpy-<ver>-py3-none-any.whl（wheel 文件名按 PEP 503 规范化为小写），
#     pip install 即装即用，无需 YOMK_PREFIX_PATH（该环境变量仅 CMake 前缀安装形态使用）
# 功能:
#   1. 依赖检查（python3 -m build 缺失时交互询问自动安装；非交互环境报错给命令）
#   2. 版本解析（CMakeLists project(VERSION)，与 setup.py 同源逻辑）
#   3. python3 -m build --wheel 构建
#   4. 产物校验（whl 存在且含版本号；抽查 wheel 内 7 个 _version.py 与无模板混入）
#   5. 输出 whl 路径与 pip install 验证命令

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 根目录脚本：SCRIPT_DIR 即仓库根
REPO_DIR="${SCRIPT_DIR}"
DIST_DIR="${REPO_DIR}/dist"

fail() {
    echo "错误: $1" >&2
    exit 1
}

# ------------------ 1. 依赖检查 ------------------
if ! python3 -m build --version >/dev/null 2>&1; then
    echo "-- 检测到缺失依赖: python3 -m build (pip 包 build)"
    if [ ! -t 0 ]; then
        echo "错误: 非交互环境无法自动安装，请手动执行:" >&2
        echo "   python3 -m pip install build" >&2
        exit 1
    fi
    read -r -p "   是否自动安装？[Y/n]，默认: Y " answer
    case "${answer}" in
        [nN]*)
            echo "已取消自动安装，请手动执行: python3 -m pip install build"
            exit 1
            ;;
        *)
            python3 -m pip install build || fail "依赖 build 安装失败"
            python3 -m build --version >/dev/null 2>&1 || fail "依赖 build 安装后仍不可用"
            echo "-- 依赖安装完成"
            ;;
    esac
fi
echo "-- 依赖检查通过: python3 -m build 可用"
# ------------------ 1. 依赖检查 ------------------

# ------------------ 2. 版本解析（与 setup.py 同源：CMakeLists project(VERSION)） ------------------
VERSION=$(sed -nE 's/^project\(YomkServerPy[[:space:]]+VERSION[[:space:]]+([0-9]+\.[0-9]+\.[0-9]+)\).*/\1/p' "${REPO_DIR}/CMakeLists.txt" | head -1)
[ -n "${VERSION}" ] || fail "无法从 CMakeLists.txt 解析 project(VERSION)——版本唯一来源缺失"
echo "-- 版本来源: CMakeLists.txt project(VERSION ${VERSION})"
# ------------------ 2. 版本解析 ------------------

# ------------------ 3. whl 构建 ------------------
echo "-- 开始构建 whl..."
cd "${REPO_DIR}"
rm -rf build_whl
python3 -m build --wheel --outdir "${DIST_DIR}" . || fail "whl 构建失败"
# ------------------ 3. whl 构建 ------------------

# ------------------ 4. 产物校验 ------------------
WHL_PATH="${DIST_DIR}/yomkserverpy-${VERSION}-py3-none-any.whl"
[ -f "${WHL_PATH}" ] || fail "未找到预期产物 ${WHL_PATH}（实际产物: $(ls "${DIST_DIR}" 2>/dev/null | tr '\n' ' ')）"

python3 - "${WHL_PATH}" "${VERSION}" <<'EOF'
import sys, zipfile
whl, version = sys.argv[1], sys.argv[2]
with zipfile.ZipFile(whl) as z:
    names = z.namelist()
    domains = ("boot", "server", "ctx", "event_loop", "fn_pool", "log", "srv_info")
    for d in domains:
        name = f"yomk/{d}/_version.py"
        assert name in names, f"缺失 {name}"
        assert f'__version__ = "{version}"' in z.read(name).decode("utf-8"), f"{name} 版本注入不符"
    stray = [n for n in names if n.endswith(".py.in")]
    assert not stray, f"混入模板文件: {stray}"
print("wheel 内容校验通过: 7 域 _version.py 注入正确，无模板混入")
EOF
echo "-- 产物校验通过: ${WHL_PATH}"
# ------------------ 4. 产物校验 ------------------

# ------------------ 5. 完成提示 ------------------
echo ""
echo "==========================================="
echo " YomkServerPy whl 构建成功!"
echo "-------------------------------------------"
echo " 产物: ${WHL_PATH}"
echo " 验证安装:"
echo "   python3 -m pip install ${WHL_PATH}"
echo "   python3 -c 'import yomk.server; import yomk.msgs.server; print(\"YomkServerPy\", yomk.server.__version__)'"
echo "==========================================="
# ------------------ 5. 完成提示 ------------------
