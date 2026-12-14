#!/bin/bash
# 环境检查脚本
# 用法: bash check_env.sh（在任意目录执行均可）
# 检查 YomkServerPy 运行环境（whl 安装后天然可达，本脚本只做检查）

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
    echo "错误: 无法导入 yomk.server（当前环境未安装 YomkServerPy）"
    echo "提示: 在 YomkServerPy 源码仓库根执行 ./build_whl.sh --install 一键构建安装，"
    echo "  或 python3 -m pip install <yomkserverpy whl 路径>"
    exit 1
fi
