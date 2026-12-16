#!/usr/bin/env python3
"""工程环境检查脚本。

用法: python3 check_yomk_server.py（在任意目录执行均可）
检查 YomkServerPy 运行环境（whl 安装后天然可达，本脚本只做检查）
跨平台: 原 bash 时代结束，Windows 直接 python check_yomk_server.py
"""
import importlib.util
import sys
from pathlib import Path

# 工程根 = 本脚本所在目录（绝对路径，供结尾启动命令整行复制，不依赖调用方 cwd）
PROJECT_ROOT = Path(__file__).resolve().parent


def setup_stdio() -> None:
    """stdout 统一 UTF-8（Windows 控制台默认代码页可能为 GBK）。"""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    setup_stdio()
    print("== YomkServerPy 环境检查 ==")
    print(f"-- python: {sys.version.split()[0]}（{sys.executable}）")

    spec = importlib.util.find_spec("yomk.server")
    if spec is None or not spec.origin:
        print("错误: 无法导入 yomk.server（当前环境未安装 YomkServerPy）")
        cmd = Path(sys.executable).stem
        print(
            f"提示: 在 YomkServerPy 源码仓库根执行 {cmd} build_whl.py --install 一键构建安装（装 yomk 体系），")
        print(f"  或 {cmd} -m pip install <yomkserverpy whl 路径>")
        return 1

    import yomk
    import yomk.server

    print(
        f"-- yomk 命名空间锚点: yomk.__file__ = {getattr(yomk, '__file__', None)}"
        "（None 即 PEP 420 命名空间包正常形态）"
    )
    print(f"-- 框架版本: {yomk.server.__version__}")
    print("环境检查通过，复制以下整行启动工程（在任意目录均可执行）：")
    print(f"    {Path(sys.executable).stem} {PROJECT_ROOT / 'main.py'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
