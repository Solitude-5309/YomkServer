#!/usr/bin/env python3
"""第三方扩展 whl 打包安装脚本（模板实名: yomk-extension / extension 域）。

用法:
  python3 build_whl.py              构建 + 安装到当前环境（框架所在 site-packages）+ import 冒烟
  python3 build_whl.py --target DIR 构建 + 安装到指定目录（直装布局，DIR 须已含框架）+ import 冒烟
说明:
  - 扩展为 yomk 命名空间并入形态: whl 只含扩展自身三棵叶子树
    （yomk/extension/、yomk/msgs/extension/、yomk/url/extension/），pip 安装后
    与框架子包平级合并（不动框架文件）；卸载 pip uninstall yomk-extension 即可
  - 版本唯一来源: 本目录 pyproject.toml [project] version（与
    src/yomk/extension/__init__.py 的 __version__ 常量一致，校验断言）
  - 命名空间守卫: 构建前检查扩展源树不得含 yomk/__init__.py、yomk/msgs/__init__.py、
    yomk/url/__init__.py（会遮蔽框架其它子包，PEP 420 合并被破坏）
功能:
  1. 框架就位探测（缺省模式要求当前环境 yomk.server 可达；--target 模式要求
     DIR 下已有框架 yomk/——扩展与框架同面合并安装）
  2. 依赖检查（python -m build 缺失时交互询问自动安装）+ 版本解析
  3. 命名空间守卫 -> 构建 -> 产物校验（三棵叶子树在 whl、三层 __init__.py 不在、
     扩展 __init__.py 版本与 pyproject 一致）
  4. pip 安装（环境模式）/ whl 落盘合并（--target 直装，pip --target 无法合并
     已存在 yomk/ 面），装前清理扩展旧叶子 + 三域 import 冒烟
跨平台: 原 install.sh 时代结束，Windows 直接 python build_whl.py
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
SRC_DIR = REPO_DIR / "src"

# 与框架 build_whl.py 同源: pyproject.toml [project] version 解析
PYPROJECT_VERSION_RE = re.compile(
    r'^version = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
# [project] name 解析（下游替换项目名后，产物查找/清理 glob 随之动态化）
PYPROJECT_NAME_RE = re.compile(
    r'^name = "([^"]+)"$', re.MULTILINE)

# 扩展叶子树（模板实名 extension 域；下游替换域名时三棵同步替换）
TREES = ("yomk/extension", "yomk/msgs/extension", "yomk/url/extension")
# 命名空间守卫: 框架命名空间段三层 __init__.py（扩展源树绝不允许出现）
NAMESPACE_GUARDS = (
    SRC_DIR / "yomk" / "__init__.py",
    SRC_DIR / "yomk" / "msgs" / "__init__.py",
    SRC_DIR / "yomk" / "url" / "__init__.py",
)

# 三域 import 冒烟（环境模式: 框架 + 扩展版本双断言 + 加载源追踪）
SMOKE_ENV = """\
import sys
import yomk.server, yomk.msgs.server
import yomk.extension, yomk.msgs.extension, yomk.url.extension
expect = sys.argv[1]
origin = str(yomk.extension.__file__)
actual = yomk.extension.__version__
assert actual == expect, (
    f"扩展版本不符: 实际 {actual}，预期 {expect}"
    f"\\n扩展实际加载源: {origin}"
    f"\\nsys.path = {sys.path}"
)
print(f"扩展安装冒烟通过: yomk-extension {actual}（三域 import 正常，框架 {yomk.server.__version__}）")
print(f"扩展加载源: {origin}")
"""

# --target 直装布局冒烟: PYTHONPATH 隔离 + 加载源断言（三棵叶子树全部命中 DIR）
SMOKE_TARGET = """\
import sys
import yomk.server, yomk.msgs.server
import yomk.extension, yomk.msgs.extension, yomk.url.extension
expect, target = sys.argv[1], sys.argv[2]
origin = str(yomk.extension.__file__)
assert origin.startswith(target), f"扩展加载源未命中安装目录: {origin}"
actual = yomk.extension.__version__
assert actual == expect, f"扩展版本不符: 实际 {actual}，预期 {expect}"
print(f"扩展安装冒烟通过: yomk-extension {actual}（三域 import 正常）")
print(f"加载源: {origin}")
"""


def setup_stdio() -> None:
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
        help="安装到指定目录（直装布局，DIR 须已含框架 yomk/；缺省安装到当前环境）",
    )
    return parser.parse_args()


def ensure_framework(target: str) -> None:
    """框架就位探测: 缺省模式查当前环境，--target 模式查 DIR/yomk/server/__init__.py。"""
    if target:
        if not (Path(target) / "yomk" / "server" / "__init__.py").is_file():
            fail(
                f"--target 指向的目录未包含框架 yomk/（{target}/yomk/server/__init__.py 缺失），"
                "请先用框架仓库 build_whl.py --target 安装框架到同一目录"
            )
        print(f"-- 框架就位（直装布局）: {target}/yomk")
    else:
        probe = subprocess.run(
            [sys.executable, "-c", "import yomk.server"], capture_output=True
        )
        if probe.returncode != 0:
            fail(
                "当前环境未安装 YomkServerPy（扩展与框架同面合并安装，请先装框架）:\n"
                "  在框架源码仓库根执行 python build_whl.py 一键构建安装，\n"
                "  或 python -m pip install <yomkserverpy whl 路径>"
            )
        version_out = subprocess.run(
            [sys.executable, "-c",
                "import yomk.server; print(yomk.server.__version__)"],
            capture_output=True, text=True, check=True,
        )
        print(f"-- 框架就位（当前环境）: YomkServerPy {version_out.stdout.strip()}")


def ensure_build_dep() -> None:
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


def namespace_guard() -> None:
    """扩展源树不得含框架命名空间段三层 __init__.py（遮蔽框架其它子包）。"""
    leaked = [str(p.relative_to(REPO_DIR))
              for p in NAMESPACE_GUARDS if p.is_file()]
    if leaked:
        fail(
            f"扩展源树含框架命名空间段 __init__.py: {leaked}，违反 PEP 420 命名空间纪律，"
            "禁止打包（会遮蔽框架其它子包）"
        )
    print("-- 命名空间守卫通过: 扩展源树无 yomk/msgs/url 三层 __init__.py")


def project_version() -> str:
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    match = PYPROJECT_VERSION_RE.search(text)
    if match is None:
        fail("无法从 pyproject.toml 解析 [project] version——版本唯一来源缺失")
    return match.group(1)


def dist_name() -> str:
    """[project] name → PEP 503 规范化分发名（pip uninstall 卸载名/展示名）。"""
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    match = PYPROJECT_NAME_RE.search(text)
    if match is None:
        fail("无法从 pyproject.toml 解析 [project] name——项目名唯一来源缺失")
    return re.sub(r"[-_.]+", "-", match.group(1)).lower()


def wheel_file_name(dist: str) -> str:
    """分发名 → wheel 文件名/dist-info 目录名的包段转义（PEP 427: 分隔段转 _）。

    PEP 503 名 yomk-extension 的产物实为 yomk_extension-0.0.1-...whl 与
    yomk_extension-0.0.1.dist-info，glob 必须用转义形态，否则查找/清理失配。
    """
    return re.sub(r"[-_.]+", "_", dist)


def build_wheel() -> Path:
    print("-- 开始构建扩展 whl...")
    shutil.rmtree(REPO_DIR / "build_whl", ignore_errors=True)
    try:
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel",
                "--outdir", str(DIST_DIR), "."],
            cwd=str(REPO_DIR),
            check=True,
        )
    except subprocess.CalledProcessError:
        fail("扩展 whl 构建失败")
    name = wheel_file_name(dist_name())
    candidates = sorted(DIST_DIR.glob(f"{name}-*-py3-none-any.whl"))
    if not candidates:
        actual = " ".join(p.name for p in sorted(DIST_DIR.glob("*")))
        fail(
            f"未找到预期产物 {name}-*-py3-none-any.whl（实际产物: {actual}）")
    return candidates[-1]


def verify_wheel(whl_path: Path, version: str) -> None:
    """产物校验: 三棵叶子树在 whl + 三层 __init__.py 不在 + 版本与 __init__.py 常量一致。"""
    with zipfile.ZipFile(whl_path) as archive:
        names = archive.namelist()
        for tree in TREES:
            assert any(n.startswith(f"{tree}/")
                       for n in names), f"whl 缺失叶子树 {tree}/"
        leaked = [n for n in names if n in (
            "yomk/__init__.py", "yomk/msgs/__init__.py", "yomk/url/__init__.py")]
        assert not leaked, f"whl 混入框架命名空间段 __init__.py: {leaked}"
        init_content = archive.read(
            "yomk/extension/__init__.py").decode("utf-8")
        assert f'__version__ = "{version}"' in init_content, (
            f"pyproject version ({version}) 与 src/yomk/extension/__init__.py __version__ 不一致"
        )
    print("wheel 内容校验通过: 三棵叶子树就位、无命名空间段 __init__.py 混入、版本一致")


def pip_install(whl_path: Path, target: str) -> None:
    cmd = [sys.executable, "-m", "pip", "install"]
    if target:
        cmd += ["--target", target]
    cmd.append(str(whl_path))
    try:
        subprocess.run(cmd, check=True)
    except subprocess.CalledProcessError:
        fail("pip 安装失败")


def install_target(whl_path: Path, target: str) -> None:
    """--target 直装: whl 解压落盘合并进 DIR（同名文件覆盖、框架文件不动）。

    不用 pip --target: 该模式下 pip 以顶层目录为粒度跳过已存在目录——
    框架装入后 yomk/ 已占位，扩展文件会被整目录跳过（WARNING already exists），
    无法与框架命名空间面合并。zipfile 落盘等效 install.sh 时代的合并复制，
    dist-info 一并落盘留作安装记录。
    """
    with zipfile.ZipFile(whl_path) as archive:
        archive.extractall(target)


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
        # 冒烟目标是框架所在 site-packages；环境里杂散的 PYTHONPATH
        # （如部署面 %LOCALAPPDATA%\yomk）会遮蔽它，必须剔除。
        env.pop("PYTHONPATH", None)
        subprocess.run(
            [sys.executable, "-c", SMOKE_ENV, version], env=env, check=True
        )


def main() -> int:
    setup_stdio()
    args = parse_args()

    # --target 路径规范化（~ 展开 + 相对路径补全，对齐框架 build_whl.py）
    target = ""
    if args.target:
        target = os.path.expanduser(args.target)
        target = str(Path(target).resolve())

    # 1. 框架就位探测（扩展与框架同面合并安装）
    ensure_framework(target)
    # 2. 依赖检查 + 版本解析
    ensure_build_dep()
    version = project_version()
    print(f"-- 版本来源: pyproject.toml version {version}")
    # 3. 命名空间守卫 -> 构建 -> 产物校验
    namespace_guard()
    whl_path = build_wheel()
    verify_wheel(whl_path, version)
    # 4. 安装与完成提示
    print()
    print("===========================================")
    print(" yomk-extension whl 构建成功!")
    print("-------------------------------------------")
    print(f" 产物: {whl_path}")
    if target:
        stale = [
            Path(target) / "yomk" / "extension",
            Path(target) / "yomk" / "msgs" / "extension",
            Path(target) / "yomk" / "url" / "extension",
        ]
        for path in stale:
            if path.is_dir():
                print(f"-- 清理旧安装面: {path}（先清扩展旧叶子，落盘合并只覆盖同名文件）")
                shutil.rmtree(path)
        for dist_info in sorted(Path(target).glob(f"{wheel_file_name(dist_name())}-*.dist-info")):
            print(f"-- 清理旧安装元数据: {dist_info}")
            shutil.rmtree(dist_info)
        print(f"-- 开始安装到指定目录（直装布局）: {target}")
        install_target(whl_path, target)
        print("-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）...")
        run_smoke(version, target)
        print("===========================================")
        print(f" yomk-extension {version} 已安装到 {target}")
        print(
            f" 验证(Linux/macOS): PYTHONPATH={target} {Path(sys.executable).stem} test/test_extension.py")
        print(
            f" 验证(Windows PowerShell): $env:PYTHONPATH='{target}'; {Path(sys.executable).stem} test/test_extension.py")
        print("===========================================")
    else:
        print("-- 开始安装到当前环境（框架所在 site-packages）...")
        pip_install(whl_path, "")
        run_smoke(version, "")
        print("===========================================")
        print(
            f" yomk-extension 已安装到当前环境，"
            f"可运行 {Path(sys.executable).stem} test/test_extension.py 验证"
        )
        print("===========================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
