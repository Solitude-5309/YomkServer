#!/bin/bash
# YomkServerPy whl 打包脚本（纯 Python 面，pip 生态唯一分发形态）
# 用法: ./build_whl.sh                        仅构建
#       ./build_whl.sh --install              构建 + 安装到当前环境 + import 冒烟
#       ./build_whl.sh --install --target DIR 构建 + 安装到指定目录（直装布局）+ import 冒烟
# 说明:
#   - 直接消费 src/yomk/ 源码树；setuptools 中间产物隔离在 build_whl/；
#     版本号经 setup.py 从 pyproject.toml [project] version 解析（唯一来源）
#   - 产物: dist/yomkserverpy-<ver>-py3-none-any.whl（wheel 文件名按 PEP 503 规范化为小写），
#     pip install 即装即用
# 功能:
#   1. 依赖检查（python3 -m build 缺失时交互询问自动安装；非交互环境报错给命令）
#   2. 版本解析（pyproject.toml [project] version，与 setup.py 同源逻辑）
#   3. python3 -m build --wheel 构建
#   4. 产物校验（whl 存在且含版本号；抽查 wheel 内 7 个 _version.py 与无模板混入）
#   5. --install 模式: pip 安装到当前环境（可选 --target DIR 安装到指定目录，直装布局）
#      + 七域 import 冒烟断言；否则输出安装命令

set -e

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
# 根目录脚本：SCRIPT_DIR 即仓库根
REPO_DIR="${SCRIPT_DIR}"
DIST_DIR="${REPO_DIR}/dist"

fail() {
    echo "错误: $1" >&2
    exit 1
}

INSTALL=0
TARGET_DIR=""
while [ $# -gt 0 ]; do
    case "$1" in
        --install|-i) INSTALL=1 ;;
        --target|-t)  [ $# -ge 2 ] || fail "--target 需要目录参数"
                      TARGET_DIR="$2"; shift ;;
        "") ;;
        *) fail "未知参数: $1（用法: ./build_whl.sh [--install|-i] [--target DIR]）" ;;
    esac
    shift
done
if [ -n "${TARGET_DIR}" ] && [ ${INSTALL} -eq 0 ]; then
    fail "--target 需与 --install 同用（用法: ./build_whl.sh --install --target DIR）"
fi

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

# ------------------ 2. 版本解析（与 setup.py 同源：pyproject.toml [project] version） ------------------
VERSION=$(sed -nE 's/^version = "([0-9]+\.[0-9]+\.[0-9]+)"$/\1/p' "${REPO_DIR}/pyproject.toml" | head -1)
[ -n "${VERSION}" ] || fail "无法从 pyproject.toml 解析 [project] version——版本唯一来源缺失"
echo "-- 版本来源: pyproject.toml version ${VERSION}"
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

# ------------------ 5. 安装与完成提示 ------------------
echo ""
echo "==========================================="
echo " YomkServerPy whl 构建成功!"
echo "-------------------------------------------"
echo " 产物: ${WHL_PATH}"
if [ ${INSTALL} -eq 1 ]; then
    if [ -n "${TARGET_DIR}" ]; then
        # --target 指定目录安装（直装布局，目录下即 yomk/）
        TARGET_DIR="${TARGET_DIR/#\~/$HOME}"
        case "${TARGET_DIR}" in
            /*) ;;
            *) TARGET_DIR="$(pwd)/${TARGET_DIR}" ;;
        esac
        if [ -d "${TARGET_DIR}/yomk" ]; then
            echo "-- 清理旧安装面: ${TARGET_DIR}/yomk（pip --target 不自动清理旧文件）"
            rm -rf "${TARGET_DIR}/yomk"
        fi
        echo "-- 开始安装到指定目录（直装布局）: ${TARGET_DIR}"
        python3 -m pip install --target "${TARGET_DIR}" "${WHL_PATH}" || fail "pip 安装失败"
        echo "-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）..."
        PYTHONPATH="${TARGET_DIR}" python3 - "${VERSION}" "${TARGET_DIR}" <<'EOF'
import sys
import yomk.server, yomk.msgs.server
import yomk.boot, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info
expect, target = sys.argv[1], sys.argv[2]
origin = str(yomk.server.__file__)
assert origin.startswith(target), f"加载源未命中安装目录: {origin}"
actual = yomk.server.__version__
assert actual == expect, f"版本不符: 实际 {actual}，预期 {expect}"
print(f"安装冒烟通过: YomkServerPy {actual}（七域 import 正常）")
print(f"加载源: {origin}")
EOF
        echo "==========================================="
        echo " YomkServerPy ${VERSION} 已安装到 ${TARGET_DIR}"
        echo " 测试: ./test/run_tests.sh --prefix ${TARGET_DIR}"
        echo "==========================================="
    else
        echo "-- 开始安装到当前环境..."
        python3 -m pip install "${WHL_PATH}" || fail "pip 安装失败"
        python3 - "${VERSION}" <<'EOF'
import sys
import yomk.server, yomk.msgs.server
import yomk.boot, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info
expect = sys.argv[1]
actual = yomk.server.__version__
assert actual == expect, f"版本不符: 实际 {actual}，预期 {expect}"
print(f"安装冒烟通过: YomkServerPy {actual}（七域 import 正常）")
EOF
        echo "==========================================="
        echo " YomkServerPy 已安装到当前环境，可运行 ./test/run_tests.sh 验证"
        echo "==========================================="
    fi
else
    echo " 安装验证:"
    echo "   python3 -m pip install ${WHL_PATH}"
    echo "   或一键: ./build_whl.sh --install [--target DIR]"
    echo "==========================================="
fi
# ------------------ 5. 完成提示 ------------------
