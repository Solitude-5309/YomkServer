#!/usr/bin/env python3
"""YomkServerPy whl 打包脚本（纯 Python 面，pip 生态唯一分发形态）。

用法:
  python3 build_whl.py              仅构建 whl（产物 dist/，不安装）
  python3 build_whl.py --install    构建 + 增量安装到 $YOMK_PREFIX_PATH（yomk 体系前缀）+ import 冒烟
说明:
  - 直接消费 src/yomk/ 源码树；setuptools 中间产物隔离在 build_whl/；
    版本号经 setup.py 从 pyproject.toml [project] version 解析（唯一来源）
  - 产物: dist/yomkserverpy-<ver>-py3-none-any.whl（wheel 文件名按 PEP 503 规范化为小写），
    pip install 即装即用；自定义安装直接 pip 安装该产物，本脚本安装行为仅限 yomk 体系
  - --install 安装目标 = $YOMK_PREFIX_PATH 前缀 + site 子目录自动拼接
    （POSIX/Windows 双平台统一 lib/pythonX.Y/site-packages，版本取构建解释器——
    多 Python 版本打包安装并存时按版本区分安装面），
    与 test 运行器 resolve_target 探测口径对齐。前缀决策两态:
    未设置 → 交互询问安装路径（回车取平台缺省: POSIX /opt/yomk;
    Windows %LOCALAPPDATA%\\yomk），选中值持久写入 YOMK_PREFIX_PATH
    （Windows setx 用户级 / POSIX 由下方 /etc 双写覆盖），新开终端永久生效;
    已设置 → [Y/n] 询问确认（只读不回写），Y 安装 / n 取消退出
  - --install 固定增量安装（pip --no-deps）: 仅装 yomk 自身，依赖闭包不入前缀面
    （零第三方库遮蔽；运行环境需自备 pyproject 声明的依赖——缺依赖的环境可用
    pip 自定义安装产物补全闭包，或直接 pip install 进现有环境）
  - 安装目标或 /etc 持久化位置不可写时交互申请 sudo 权限
    （密码仅经 stdin 传递，不落盘、不回显；非交互环境降级跳过 /etc 写入）
  - --install 幂等双写 /etc（对齐旧 python CMake 版 yomkpy 生成逻辑）:
    /etc/profile.d/yomkpy.sh（YOMK_PREFIX_PATH + PYTHONPATH 注入 site 子目录）+
    /etc/bash.bashrc 标记块引用（桌面终端等非登录 shell 生效）——
    安装后开启任意新终端 import yomk 即可用
    （环境配置共享自 scripts/install_env.py，亦可独立运行配置既有安装面）;
    Windows 无 /etc 概念，前缀持久化由 setx 补位（见上），PYTHONPATH 不持久化
功能:
  1. 依赖检查（python -m build 缺失时交互询问自动安装；运行时依赖 = pyproject
     dependencies 动态解析，缺失时交互询问自动安装——传递闭包由 pip 自动带出；
     非交互环境报错给命令——增量安装依赖回落本环境，构建前保证就位则安装后一定可运行）
  2. 版本解析（pyproject.toml [project] version，与 setup.py 同源逻辑）
  3. python -m build --wheel 构建
  4. 产物校验（whl 存在且含版本号；抽查 wheel 内 7 个 _version.py 与无模板混入）
  5. --install 时增量安装到 $YOMK_PREFIX_PATH（未设置时交互询问安装路径，
     回车取平台缺省；site 子目录自动拼接，pip --no-deps 仅装 yomk 自身，
     前缀面零第三方库遮蔽）+ 七域 import 冒烟断言；缺省仅构建不安装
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

# 环境配置共享实现（scripts/install_env.py: 独立 CLI，本脚本 --install 分支复用）


def load_install_env():
    """延迟加载 scripts/install_env.py 共享模块（仅构建形态不依赖其存在）。

    顶层 from import 会被 IDE import 重排挪到 sys.path.insert 之前执行
    （import 时 sys.path 尚未含 scripts/ → ModuleNotFoundError），故把加载
    延迟到函数内完成（IDE 重排不触碰函数内语句）。
    """
    scripts_dir = str(REPO_DIR / "scripts")
    if scripts_dir not in sys.path:
        sys.path.insert(0, scripts_dir)
    import install_env

    return install_env


# 与 setup.py 同源: pyproject.toml [project] version 解析（版本唯一来源）
PYPROJECT_VERSION_RE = re.compile(
    r'^version = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
DOMAINS = ("boot", "server", "ctx", "event_loop", "fn_pool", "log", "srv_info")

# --install 安装冒烟: PYTHONPATH 隔离 + 加载源断言（防环境旧面干扰）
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
        "--install", action="store_true",
        help="构建后增量安装到 $YOMK_PREFIX_PATH（固定 --no-deps 仅装 yomk 自身；缺省仅构建不安装）",
    )
    return parser.parse_args()


def ensure_build_dep() -> None:
    """依赖检查: python -m build 缺失时交互询问自动安装（非交互环境报错给命令）。"""
    probe = subprocess.run(
        [sys.executable, "-m", "build", "--version"], check=False,
        capture_output=True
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
        [sys.executable, "-m", "build", "--version"], check=False,
        capture_output=True
    )
    if recheck.returncode != 0:
        fail("依赖 build 安装后仍不可用")
    print("-- 依赖安装完成")


# 依赖声明包名提取（版本约束/extras/环境标记全部剥离，仅留分发名）
DEP_NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)")


def runtime_deps() -> list[str]:
    """运行时依赖动态解析: pyproject [project] dependencies 包名（分发名）。

    依赖声明变更检查自动跟上（不硬编码包名）；传递闭包（如 readerwriterlock
    的 typing_extensions）不入清单，由 pip 安装闭包自动带出。依赖包名与
    导入名按 yomk 生态惯例一致（探测用 import 包名）。
    """
    deps: list[str] = []
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(
        r"^dependencies\s*=\s*\[(.*?)\]", text, re.DOTALL | re.MULTILINE)
    if block:
        for decl in re.findall(r'"([^"]*)"', block.group(1)):
            match = DEP_NAME_RE.match(decl.strip())
            if match:
                deps.append(match.group(1))
    return deps


def ensure_runtime_deps() -> None:
    """运行时依赖检查: 缺失时交互询问自动安装（非交互环境报错给命令）。"""
    wanted = runtime_deps()
    if not wanted:
        print("-- 运行时依赖检查通过: 无依赖声明")
        return
    missing = []
    for mod in wanted:
        probe = subprocess.run(
            [sys.executable, "-c", f"import {mod}"], check=False,
            capture_output=True
        )
        if probe.returncode != 0:
            missing.append(mod)
    if not missing:
        print("-- 运行时依赖检查通过: " + "、".join(wanted) + " 可用")
        return
    print(f"-- 检测到缺失运行时依赖: {', '.join(missing)}")
    if not sys.stdin.isatty():
        fail("非交互环境无法自动安装，请手动执行:\n   "
             f"{sys.executable} -m pip install {' '.join(missing)}")
    answer = input("   是否自动安装？[Y/n]，默认: Y ").strip().lower()
    if answer.startswith("n"):
        fail("已取消自动安装，运行时依赖不完整，请手动执行: "
             f"{sys.executable} -m pip install {' '.join(missing)}")
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", *missing], check=True)
    except subprocess.CalledProcessError:
        fail("运行时依赖安装失败")
    for mod in missing:
        probe = subprocess.run(
            [sys.executable, "-c", f"import {mod}"], check=False,
            capture_output=True
        )
        if probe.returncode != 0:
            fail(f"运行时依赖 {mod} 安装后仍不可用")
    print("-- 运行时依赖安装完成")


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


def prefix_site_dir(target: Path) -> Path:
    """前缀布局 site 子目录拼接（与 test/_runner_common.py resolve_target 探测口径对齐）。

    双平台统一 lib/pythonX.Y/site-packages（X.Y 取构建解释器版本）——
    多 Python 版本打包安装并存时按版本区分安装面，互不遮蔽。
    Windows 侧 lib 小写为项目风格; pip 装 whl 进 venv/环境落大写 Lib
    属环境自身布局，不归本脚本管辖（NTFS 大小写不敏感，字面差异不影响
    探测互认）。
    """
    return (target / "lib" / f"python{sys.version_info.major}."
            f"{sys.version_info.minor}" / "site-packages")


def pip_install(
        whl_path: Path, target: str, sudo_password: str = "") -> None:
    # 固定增量安装（--no-deps）: 依赖闭包不入前缀面，回落运行时环境（零第三方库遮蔽）
    cmd = [sys.executable, "-m", "pip", "install", "--no-deps"]
    if target:
        cmd += ["--target", target]
    cmd.append(str(whl_path))
    if sudo_password:
        cmd = ["sudo", "-S", "-p", ""] + cmd
    try:
        subprocess.run(
            cmd, check=True,
            input=(sudo_password + "\n") if sudo_password else None,
            text=True,
        )
    except subprocess.CalledProcessError:
        fail("pip 安装失败")


def run_smoke(version: str, site_dir: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = site_dir
    subprocess.run(
        [sys.executable, "-c", SMOKE_TARGET, version, site_dir],
        env=env,
        check=True,
    )


def ask_install_path(install_env) -> str:
    """--install 目标前缀决策（两态）:
    - 未设置: 交互询问安装路径（回车取平台缺省，支持修改）→ 选中值持久写入
      YOMK_PREFIX_PATH（Windows setx 用户级 / POSIX 由 /etc 双写覆盖），
      新开终端永久生效
    - 已设置: 安装路径固定为其值，[Y/n] 询问确认（不支持修改、不重写
      环境变量）; Y 安装，n 取消退出（exit 1）并提示——更换路径须手动修改
      YOMK_PREFIX_PATH 后重跑
    读取顺序: Windows 用户级注册表（setx 持久层）优先，回落当前进程环境。
    未设置且非交互环境不打扰: 直接取平台缺省（仍持久化）。
    输入流 EOF（Ctrl+Z/Ctrl+D 或控制台提前关闭）等同回车（询问态取缺省，
    确认态等同 Y）。
    """
    existing = install_env.read_prefix_env()
    if existing is not None:
        if sys.stdin.isatty():
            print(f"-- 检测到已记录的安装路径: YOMK_PREFIX_PATH={existing}")
            try:
                answer = input(
                    "确认安装到该路径?（已记录路径不支持修改）[Y/n]，默认: Y "
                ).strip().lower()
            except EOFError:
                answer = ""
            if answer.startswith("n"):
                print("已取消。本脚本不修改已存在的 YOMK_PREFIX_PATH：")
                print("如需更换安装路径，请手动修改用户环境变量 "
                      "YOMK_PREFIX_PATH 后重新运行。")
                sys.exit(1)
        return existing
    default = install_env.default_prefix()
    if sys.stdin.isatty():
        try:
            answer = input(f"请输入安装路径 [默认: {default}]: ").strip()
        except EOFError:
            answer = ""
        value = answer.strip('"').strip("'") or default
    else:
        value = default
    os.environ["YOMK_PREFIX_PATH"] = value
    print(f"-- YOMK_PREFIX_PATH = {value}")
    install_env.persist_prefix_env(value)
    return value


def main() -> int:
    setup_stdio()
    args = parse_args()

    # 1. 依赖检查
    ensure_build_dep()
    ensure_runtime_deps()
    # 2. 版本解析（与 setup.py 同源）
    version = project_version()
    print(f"-- 版本来源: pyproject.toml version {version}")
    # 3. whl 构建
    whl_path = build_wheel(version)
    # 4. 产物校验
    verify_wheel(whl_path, version)
    # 5. 完成提示（--install 时含安装、/etc 持久化与冒烟）
    print()
    print("===========================================")
    print(" YomkServerPy whl 构建成功!")
    print("-------------------------------------------")
    print(f" 产物: {whl_path}")
    if not args.install:
        # 仅构建: 自定义安装由用户 pip 自行完成（本脚本安装行为仅限 yomk 体系）
        print(
            f" 自定义安装: {Path(sys.executable).stem} -m pip install {whl_path}")
        print("===========================================")
        return 0
    install_env = load_install_env()
    # --install: 目标 = $YOMK_PREFIX_PATH 前缀（未设置时交互询问，回车取平台缺省）
    prefix = str(Path(os.path.expanduser(ask_install_path(install_env))).resolve())
    site_dir = prefix_site_dir(Path(prefix))
    stale = site_dir / "yomk"
    # 提权需求统一探测: 安装侧与 /etc 双写侧共用一次 sudo 密码申请
    # （提权面仅限安装与 /etc 写入，构建产物仍归当前用户）
    need_install_elevate = not install_env.dir_writable(site_dir) or (
        stale.is_dir() and not os.access(stale, os.W_OK))
    need_etc_elevate = install_env.etc_needs_elevation(prefix)
    sudo_password = ""
    if need_install_elevate:
        print(f"-- 安装目标: {site_dir}（需要 sudo 权限）")
        sudo_password = install_env.sudo_acquire()
    elif need_etc_elevate and sys.stdin.isatty():
        sudo_password = install_env.sudo_acquire()
    if stale.is_dir():
        print(f"-- 清理旧安装面: {stale}（pip --target 不自动清理旧文件）")
        if sudo_password:
            if install_env.run_sudo(["rm", "-rf", str(stale)],
                                    sudo_password).returncode != 0:
                fail("清理旧安装面失败")
        else:
            shutil.rmtree(stale)
    print(f"-- 开始安装到指定前缀的 site 子目录: {site_dir}")
    pip_install(whl_path, str(site_dir), sudo_password)
    # /etc 双写持久化（幂等; 安装成功后落笔，无提权且不可写时降级警告跳过）
    profile_target = install_env.ensure_profile_d(prefix, sudo_password)
    print("-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）...")
    run_smoke(version, str(site_dir))
    print("===========================================")
    print(f" YomkServerPy {version} 已安装到 {site_dir}")
    print(" 增量安装: 依赖未入前缀面（零遮蔽），运行环境需自备: "
          + "、".join(runtime_deps()))
    print(
        f" 测试: {Path(sys.executable).stem} test/run_tests.py --prefix {prefix}")
    if profile_target is not None:
        print(f" 当前终端立即生效请执行: source {profile_target}")
    print("===========================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
