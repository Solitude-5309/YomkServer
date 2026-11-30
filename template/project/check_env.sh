#!/bin/bash
# 环境检查脚本
# 用法: bash check_env.sh（在任意目录执行均可）
# 检查 YomkServerPy 运行环境（PYTHONPATH 由框架安装环节配置，本脚本只做检查）

# 工程根 = 本脚本所在目录（绝对路径，供结尾启动命令整行复制，不依赖调用方 cwd）
PROJECT_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

echo "== YomkServerPy 环境检查 =="

if ! command -v python3 >/dev/null 2>&1; then
    echo "错误: 未找到 python3"
    exit 1
fi
echo "-- python3: $(python3 --version 2>&1)"

if python3 -c "import yomk.server" 2>/dev/null; then
    echo "-- yomk 命名空间锚点: yomk.__file__ = $(python3 -c 'import yomk; print(getattr(yomk, "__file__", None))')（None 即 PEP 420 命名空间包正常形态）"
    echo "-- 框架版本: $(python3 -c 'import yomk.server; print(yomk.server.__version__)')"
    echo "环境检查通过，复制以下整行启动工程（在任意目录均可执行）："
    echo "    python3 ${PROJECT_ROOT}/main.py"
else
    echo "错误: 无法导入 yomk.server（PYTHONPATH 未指向 YomkServerPy 安装路径下的 site-packages）"
    echo "提示: 确认框架已安装；若 YOMK_PREFIX_PATH 已配置，检查 PYTHONPATH 是否包含:"
    echo "  ${YOMK_PREFIX_PATH:-/opt/yomk}/lib/pythonX.Y/site-packages"
    exit 1
fi
