#!/usr/bin/env python3
"""YomkServerPy whl 打包脚本（纯 Python 面，pip 生态唯一分发形态）。

用法:
  python3 build_whl.py              构建 + 安装到当前环境 + import 冒烟
  python3 build_whl.py --target DIR 构建 + 安装到指定目录（直装布局）+ import 冒烟
说明:
  - 直接消费 src/yomk/ 源码树；setuptools 中间产物隔离在 build_whl/；
    版本号经 setup.py 从 pyproject.toml [project] version 解析（唯一来源）
  - 产物: dist/yomkserverpy-<ver>-py3-none-any.whl（wheel 文件名按 PEP 503 规范化为小写），
    pip install 即装即用
功能:
  1. 依赖检查（python -m build 缺失时交互询问自动安装；非交互环境报错给命令）
  2. 版本解析（pyproject.toml [project] version，与 setup.py 同源逻辑）
  3. python -m build --wheel 构建
  4. 产物校验（whl 存在且含版本号；抽查 wheel 内 7 个 _version.py 与无模板混入）
  5. pip 安装到当前环境（可选 --target DIR 安装到指定目录，直装布局）
     + 七域 import 冒烟断言
跨平台: 原 bash 时代结束，Windows 直接 python build_whl.py
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent
DIST_DIR = REPO_DIR / "dist"

# 与 setup.py 同源: pyproject.toml [project] version 解析（版本唯一来源）
PYPROJECT_VERSION_RE = re.compile(
    r'^version = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
DOMAINS = ("boot", "server", "ctx", "event_loop", "fn_pool", "log", "srv_info")

# 七域 import 冒烟（环境模式: 直接断言版本）
SMOKE_ENV = """\
import sys
import yomk.server, yomk.msgs.server
import yomk.boot, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info
expect = sys.argv[1]
origin = str(yomk.server.__file__)
actual = yomk.server.__version__
assert actual == expect, (
    f"版本不符: 实际 {actual}，预期 {expect}"
    f"\\n实际加载源: {origin}"
    f"\\nsys.path = {sys.path}"
)
print(f"安装冒烟通过: YomkServerPy {actual}（七域 import 正常）")
print(f"加载源: {origin}")
"""

# --target 直装布局冒烟: PYTHONPATH 隔离 + 加载源断言（防环境旧面干扰）
SMOKE_TARGET = """\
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
"""


def setup_stdio() -> None:
    """stdout/stderr 统一 UTF-8（Windows 控制台默认代码页可能为 GBK）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def fail(msg: str) -> None:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_args():
    parser = argparse.ArgumentParser(
        prog="build_whl.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument(
        "--target", "-t", metavar="DIR", default="",
        help="安装到指定目录（直装布局，目录下即 yomk/；缺省安装到当前环境）",
    )
    return parser.parse_args()


def ensure_build_dep() -> None:
    """依赖检查: python -m build 缺失时交互询问自动安装（非交互环境报错给命令）。"""
    probe = subprocess.run(
        [sys.executable, "-m", "build", "--version"], capture_output=True
    )
    if probe.returncode == 0:
        print("-- 依赖检查通过: python3 -m build 可用")
        return
    print("-- 检测到缺失依赖: python3 -m build (pip 包 build)")
    if not sys.stdin.isatty():
        fail("非交互环境无法自动安装，请手动执行:\n   python3 -m pip install build")
    answer = input("   是否自动安装？[Y/n]，默认: Y ").strip().lower()
    if answer.startswith("n"):
        fail("已取消自动安装，请手动执行: python3 -m pip install build")
    try:
        subprocess.run([sys.executable, "-m", "pip",
                       "install", "build"], check=True)
    except subprocess.CalledProcessError:
        fail("依赖 build 安装失败")
    recheck = subprocess.run(
        [sys.executable, "-m", "build", "--version"], capture_output=True
    )
    if recheck.returncode != 0:
        fail("依赖 build 安装后仍不可用")
    print("-- 依赖安装完成")


def project_version() -> str:
    """版本解析（与 setup.py 同源逻辑: pyproject.toml [project] version）。"""
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    match = PYPROJECT_VERSION_RE.search(text)
    if match is None:
        fail("无法从 pyproject.toml 解析 [project] version——版本唯一来源缺失")
    return match.group(1)


def build_wheel(version: str) -> Path:
    print("-- 开始构建 whl...")
    shutil.rmtree(REPO_DIR / "build_whl", ignore_errors=True)
    try:
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel",
                "--outdir", str(DIST_DIR), "."],
            cwd=str(REPO_DIR),
            check=True,
        )
    except subprocess.CalledProcessError:
        fail("whl 构建失败")
    whl_path = DIST_DIR / f"yomkserverpy-{version}-py3-none-any.whl"
    if not whl_path.is_file():
        actual = " ".join(p.name for p in sorted(DIST_DIR.glob("*")))
        fail(f"未找到预期产物 {whl_path}（实际产物: {actual}）")
    return whl_path


def verify_wheel(whl_path: Path, version: str) -> None:
    """产物校验: 7 域 _version.py 版本注入正确 + 无 .py.in 模板混入。"""
    with zipfile.ZipFile(whl_path) as archive:
        names = archive.namelist()
        for domain in DOMAINS:
            name = f"yomk/{domain}/_version.py"
            assert name in names, f"缺失 {name}"
            content = archive.read(name).decode("utf-8")
            assert f'__version__ = "{version}"' in content, f"{name} 版本注入不符"
        stray = [n for n in names if n.endswith(".py.in")]
        assert not stray, f"混入模板文件: {stray}"
    print("wheel 内容校验通过: 7 域 _version.py 注入正确，无模板混入")


def pip_install(whl_path: Path, target: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install"]
    if target:
        cmd += ["--target", target]
    cmd.append(str(whl_path))
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError:
        fail("pip 安装失败")


def run_smoke(version: str, target: str) -> None:
    if target:
        env = os.environ.copy()
        env["PYTHONPATH"] = target
        subprocess.run(
            [sys.executable, "-c", SMOKE_TARGET, version, target],
            env=env,
            check=True,
        )
    else:
        env = os.environ.copy()
        # 冒烟目标是 pip 装出的官方 site-packages；环境里杂散的 PYTHONPATH
        # （如部署面 %LOCALAPPDATA%\yomk）会遮蔽它，必须剔除。
        env.pop("PYTHONPATH", None)
        subprocess.run([sys.executable, "-c", SMOKE_ENV, version], env=env, check=True)


def main() -> int:
    setup_stdio()
    args = parse_args()

    # 1. 依赖检查
    ensure_build_dep()
    # 2. 版本解析（与 setup.py 同源）
    version = project_version()
    print(f"-- 版本来源: pyproject.toml version {version}")
    # 3. whl 构建
    whl_path = build_wheel(version)
    # 4. 产物校验
    verify_wheel(whl_path, version)
    # 5. 安装与完成提示
    print()
    print("===========================================")
    print(" YomkServerPy whl 构建成功!")
    print("-------------------------------------------")
    print(f" 产物: {whl_path}")
    if args.target:
        # --target 指定目录安装（直装布局，目录下即 yomk/）
        target = os.path.expanduser(args.target)
        target = str(Path(target).resolve())
        stale = Path(target) / "yomk"
        if stale.is_dir():
            print(f"-- 清理旧安装面: {stale}（pip --target 不自动清理旧文件）")
            shutil.rmtree(stale)
        print(f"-- 开始安装到指定目录（直装布局）: {target}")
        pip_install(whl_path, target)
        print("-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）...")
        run_smoke(version, target)
        print("===========================================")
        print(f" YomkServerPy {version} 已安装到 {target}")
        print(
            f" 测试: {Path(sys.executable).stem} test/run_tests.py --prefix {target}")
        print("===========================================")
    else:
        print("-- 开始安装到当前环境...")
        pip_install(whl_path, "")
        run_smoke(version, "")
        print("===========================================")
        print(
            f" YomkServerPy 已安装到当前环境，可运行 {Path(sys.executable).stem} test/run_tests.py 验证")
        print("===========================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
