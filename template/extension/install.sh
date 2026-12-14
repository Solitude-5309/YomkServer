#!/bin/bash
# 第三方扩展安装脚本（交互式）
# 用法: bash install.sh
# 交互询问 YomkServerPy 安装路径（site 目录或前缀路径），默认动态探测当前环境 yomk 包所在位置，可修改
# 扩展源树布局为 src/yomk/msgs/extension/（消息）+ src/yomk/extension/（运行时）
# + src/yomk/url/extension/（URL 常量池，并入框架 yomk.url 常量池），按 PEP 420 命名空间
# 并入框架 site-packages/yomk/（与框架子包平级共存，合并安装，不动框架文件）
# 安装后任意终端可 import yomk.extension / yomk.msgs.extension / yomk.url.extension

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# 路径规范化：展开 ~ 、相对路径补全
_normalize_path() {
    local p="$1"
    p="${p/#\~/$HOME}"
    if [[ -n "${p}" && "${p}" != /* ]]; then
        p="$(pwd)/${p}"
    fi
    echo "${p}"
}

# 默认框架安装路径：动态探测当前环境 yomk 包所在的 site 目录（whl 安装天然可达），
# 探测失败回退交互输入
DETECTED_SITE="$(python3 -c "import yomk.server, os; print(os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(yomk.server.__file__)))))" 2>/dev/null || true)"
if [ -n "${DETECTED_SITE}" ]; then
    echo "-- 探测到框架安装目录（当前环境 yomk 包所在 site）: ${DETECTED_SITE}"
else
    echo "提示: 当前环境未检测到 yomk.server，请手动输入框架安装路径"
fi

read -r -p "请输入 YomkServerPy 安装路径 [默认: ${DETECTED_SITE:-无}]: " _INPUT_PREFIX
YOMK_SERVER_PATH="$(_normalize_path "${_INPUT_PREFIX:-${DETECTED_SITE}}")"
unset _INPUT_PREFIX
if [ -z "${YOMK_SERVER_PATH}" ]; then
    echo "错误: 未指定 YomkServerPy 安装路径"
    exit 1
fi
echo "-- YomkServerPy 安装路径: ${YOMK_SERVER_PATH}"

# 探测 site-packages 目录：兼容两种布局——
#   a) 直装布局（whl 安装 / pip --target，路径下即 yomk/）
#   b) 前缀布局（<prefix>/lib/pythonX.Y/site-packages，如 venv）
SITE_PACKAGES=""
if [ -d "${YOMK_SERVER_PATH}/yomk" ]; then
    SITE_PACKAGES="${YOMK_SERVER_PATH}"
else
    SITE_PACKAGES="$(ls -d "${YOMK_SERVER_PATH}"/lib/python*/site-packages 2>/dev/null | head -n 1)"
fi
if [ -z "${SITE_PACKAGES}" ] || [ ! -d "${SITE_PACKAGES}/yomk" ]; then
    echo "错误: 未找到 site-packages 目录（尝试过直装布局 ${YOMK_SERVER_PATH} 与前缀布局 ${YOMK_SERVER_PATH}/lib/pythonX.Y/site-packages）"
    exit 1
fi

# 校验框架新包（PEP 420 命名空间包：yomk/ 顶层无 __init__.py，域入口就位）
if [ ! -f "${SITE_PACKAGES}/yomk/server/__init__.py" ] || [ ! -d "${SITE_PACKAGES}/yomk/msgs" ]; then
    echo "错误: site-packages 中未找到 yomk 命名空间包: ${SITE_PACKAGES}"
    exit 1
fi
echo "-- 框架新包校验通过: ${SITE_PACKAGES}/yomk"

# 命名空间守卫：扩展仓库自身不得带 yomk/__init__.py、yomk/msgs/__init__.py 或 yomk/url/__init__.py
# （会破坏 PEP 420 合并，遮蔽框架其它子包）
if [ -f "${SCRIPT_DIR}/src/yomk/__init__.py" ] || [ -f "${SCRIPT_DIR}/src/yomk/msgs/__init__.py" ] \
   || [ -f "${SCRIPT_DIR}/src/yomk/url/__init__.py" ]; then
    echo "错误: 扩展源树含 yomk/__init__.py / yomk/msgs/__init__.py / yomk/url/__init__.py，违反命名空间包纪律，禁止安装"
    exit 1
fi

# 安装目录不可写时（如系统级 site-packages）使用 sudo 执行安装
SUDO=""
if [ ! -w "${SITE_PACKAGES}" ]; then
    SUDO="sudo"
fi

# 合并安装（幂等覆盖：仅落扩展自身文件，不删框架文件）
if [ -d "${SITE_PACKAGES}/yomk/extension" ]; then
    echo "-- 移除旧版本: ${SITE_PACKAGES}/yomk/extension"
    ${SUDO} rm -rf "${SITE_PACKAGES}/yomk/extension"
fi
if [ -d "${SITE_PACKAGES}/yomk/msgs/extension" ]; then
    echo "-- 移除旧版本: ${SITE_PACKAGES}/yomk/msgs/extension"
    ${SUDO} rm -rf "${SITE_PACKAGES}/yomk/msgs/extension"
fi
if [ -d "${SITE_PACKAGES}/yomk/url/extension" ]; then
    echo "-- 移除旧版本: ${SITE_PACKAGES}/yomk/url/extension"
    ${SUDO} rm -rf "${SITE_PACKAGES}/yomk/url/extension"
fi
${SUDO} cp -R "${SCRIPT_DIR}/src/yomk/extension" "${SITE_PACKAGES}/yomk/"
${SUDO} cp -R "${SCRIPT_DIR}/src/yomk/msgs/extension" "${SITE_PACKAGES}/yomk/msgs/"
${SUDO} cp -R "${SCRIPT_DIR}/src/yomk/url/extension" "${SITE_PACKAGES}/yomk/url/"

# 安装后验证：新终端等价环境（仅 PYTHONPATH 指向 site-packages）下导入扩展域与 URL 常量池
if PYTHONPATH="${SITE_PACKAGES}" python3 -c "import yomk.extension, yomk.msgs.extension, yomk.url.extension; print('扩展版本:', yomk.extension.__version__)" 2>/dev/null; then
    echo "-- 扩展导入验证通过"
else
    echo "错误: 扩展安装后无法导入，错误详情:"
    PYTHONPATH="${SITE_PACKAGES}" python3 -c "import yomk.extension, yomk.msgs.extension, yomk.url.extension"
    exit 1
fi

echo "安装完成，扩展已并入框架 yomk 命名空间，新开任意终端即可 import yomk.extension / yomk.msgs.extension / yomk.url.extension"
echo "运行以下命令验证："
echo "    python3 ${SCRIPT_DIR}/test/test_extension.py"
