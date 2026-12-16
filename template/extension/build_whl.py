#!/usr/bin/env python3
"""第三方扩展 whl 打包安装脚本（模板实名: yomk-extension / extension 域）。

用法:
  python3 build_whl.py              仅构建扩展 whl（产物 dist/，不安装）
  python3 build_whl.py --install    构建 + 安装到 $YOMK_PREFIX_PATH（与框架同面合并）+ import 冒烟
说明:
  - 扩展为 yomk 命名空间并入形态: whl 只含扩展自身三棵叶子树
    （yomk/extension/、yomk/msgs/extension/、yomk/url/extension/），pip 安装后
    与框架子包平级合并（不动框架文件）；卸载 pip uninstall yomk-extension 即可
  - 自定义安装直接 pip 安装产物（装到框架所在环境/任意环境，PEP 420 命名空间自动合并）；
    本脚本安装行为仅限 yomk 体系（$YOMK_PREFIX_PATH）
  - --install 安装目标 = $YOMK_PREFIX_PATH 前缀 + site 子目录自动拼接
    （POSIX/Windows 双平台统一 lib/pythonX.Y/site-packages，版本取构建解释器——
    多 Python 版本打包安装并存时按版本区分安装面）；
    前缀决策两态: 未设置 → 交互询问安装路径（回车取平台缺省: POSIX /opt/yomk;
    Windows %LOCALAPPDATA%\\yomk），选中值持久写入 YOMK_PREFIX_PATH（Windows setx
    用户级 / POSIX 由框架安装面 /etc 双写覆盖），新开终端永久生效;
    已设置 → 直接安装不询问（只读不回写; 框架侧为 [Y/n] 确认，模板侧零交互）；
    安装方式为 whl 落盘合并（pip --target 会整目录
    跳过已存在 yomk/ 面，无法与框架合并；仅装扩展自身文件，无需装依赖——依赖
    回落运行环境，打包前检查已保证就位）；目标须已含框架（框架守卫统一前置:
    入口探测前缀面与当前解释器环境，双无框架构建与安装都直接报错退出，
    孤立产物不允许产出；先装框架再装扩展；框架装在当前解释器环境而非前缀面时，
    fail 提示引导 pip 自定义安装同环境）
  - 安装目标不可写时交互申请 sudo 权限（密码仅经 stdin 传递，不落盘、不回显）
  - 版本唯一来源: 本目录 pyproject.toml [project] version（与
    src/yomk/extension/__init__.py 的 __version__ 常量一致，校验断言）
  - 命名空间守卫: 构建前检查扩展源树不得含 yomk/__init__.py、yomk/msgs/__init__.py、
    yomk/url/__init__.py（会遮蔽框架其它子包，PEP 420 合并被破坏）
功能:
  1. 依赖检查（python -m build 缺失时交互询问自动安装；运行时依赖 = 本扩展
     pyproject dependencies + 框架顶层依赖动态解析，缺失时交互询问自动安装——
     装当前解释器环境，传递闭包由 pip 自动带出；非交互环境报错给命令）+ 版本解析
  2. 命名空间守卫 -> 构建 -> 产物校验（三棵叶子树在 whl、三层 __init__.py 不在、
     扩展 __init__.py 版本与 pyproject 一致）
  3. --install 时安装到 $YOMK_PREFIX_PATH（site 子目录自动拼接，装前清理扩展旧叶子）+
     三域 import 冒烟断言；缺省仅构建不安装
跨平台: 原 install.sh 时代结束，Windows 直接 python build_whl.py
"""
import argparse
import getpass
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

# --install 安装冒烟: PYTHONPATH 隔离 + 加载源断言（三棵叶子树全部命中 site 子目录）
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
        "--install", action="store_true",
        help="构建后安装到 $YOMK_PREFIX_PATH（site 子目录自动拼接，须已含框架；缺省仅构建）",
    )
    return parser.parse_args()


def prefix_site_dir(target: Path) -> Path:
    """前缀目录 → site 子目录自动拼接（对齐框架 build_whl.py 与 test 探测口径）。

    双平台统一 lib/pythonX.Y/site-packages（X.Y 取构建解释器版本）——
    多 Python 版本打包安装并存时按版本区分安装面; Windows 侧 lib 小写为项目风格。
    """
    return (target / "lib" / f"python{sys.version_info.major}."
            f"{sys.version_info.minor}" / "site-packages")


def default_prefix() -> str:
    """平台缺省安装前缀: POSIX /opt/yomk; Windows %LOCALAPPDATA%\\yomk。

    Windows 无 /opt 写入惯例（用户目录免提权），取 %LOCALAPPDATA%\\yomk 对位
    （LOCALAPPDATA 缺失时回落 ~/AppData/Local）。
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(
            Path.home() / "AppData" / "Local")
        return str(Path(base) / "yomk")
    return "/opt/yomk"


def persist_prefix_env(prefix_str: str) -> bool:
    """持久化 YOMK_PREFIX_PATH 到用户级环境变量（新开终端永久生效）。

    Windows: setx 写用户环境变量；POSIX 由框架安装面的 /etc profile 双写
    覆盖持久化，此处直接返回 True 不重复落笔。仅前缀首次决策（原未设置）
    时回写——已设置路径不支持改写，不经此处。失败降级警告不阻断安装。
    """
    if os.name != "nt":
        return True
    try:
        proc = subprocess.run(
            ["setx", "YOMK_PREFIX_PATH", prefix_str],
            check=False, capture_output=True, text=True)
    except OSError:
        proc = None
    if proc is None or proc.returncode != 0:
        print("-- 警告: YOMK_PREFIX_PATH 持久化失败（不影响本次安装）;")
        print(f'   手动持久化: setx YOMK_PREFIX_PATH "{prefix_str}"')
        return False
    print(f"-- 已持久化: YOMK_PREFIX_PATH={prefix_str}"
          "（用户级环境变量，新开终端永久生效）")
    return True


def read_prefix_env() -> str | None:
    """读取 YOMK_PREFIX_PATH（对齐 install_env.ps1 读取顺序）。

    Windows 先读用户级注册表持久层（HKCU\\Environment——setx 只写注册表，
    当前会话的进程环境不刷新，直读进程环境会把「已记录路径」误判为未设置，
    回车接受缺省时 setx 将覆盖既有持久化值），回落当前进程环境
    （覆盖会话脚本注入等场景）; POSIX 直读进程环境。未设置返回 None。
    """
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, _ = winreg.QueryValueEx(key, "YOMK_PREFIX_PATH")
                if value and value.strip():
                    return value
        except OSError:
            pass
    return os.environ.get("YOMK_PREFIX_PATH")


def ask_install_path() -> str:
    """--install 目标前缀决策（两态）:
    - 未设置: 交互询问安装路径（回车取平台缺省，支持修改）→ 选中值持久写入
      YOMK_PREFIX_PATH（Windows setx 用户级 / POSIX 由框架 /etc 双写覆盖），
      新开终端永久生效
    - 已设置: 安装路径固定为其值，直接安装不询问（不重写环境变量;
      更换路径须手动修改 YOMK_PREFIX_PATH 后重跑）——与框架 build_whl.py
      的差异点: 框架侧已设置走 [Y/n] 确认，模板侧并入安装零交互
    读取顺序: Windows 用户级注册表（setx 持久层）优先，回落当前进程环境。
    未设置且非交互环境不打扰: 直接取平台缺省（仍持久化）。
    输入流 EOF（Ctrl+Z/Ctrl+D 或控制台提前关闭）等同回车（取缺省）。
    """
    existing = read_prefix_env()
    if existing is not None:
        return existing
    default = default_prefix()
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
    persist_prefix_env(value)
    return value


def framework_missing() -> bool:
    """框架可达性探测（构建/安装统一前置守卫）: 前缀面与环境双未命中。

    前缀取 $YOMK_PREFIX_PATH（Windows 注册表持久层优先），未设置取平台缺省;
    pip 自定义安装面（有框架无前缀的合法形态）由当前解释器环境探测兜住。
    两处都无框架则扩展构建与并入安装均必败，入口直接报错退出——
    扩展 whl 只在与框架同面合并后才有意义，孤立产物不允许产出。
    """
    candidate_site = prefix_site_dir(
        Path(read_prefix_env() or default_prefix()))
    if (candidate_site / "yomk" / "server" / "__init__.py").is_file():
        return False
    probe = subprocess.run(
        [sys.executable, "-c", "import yomk.server"],
        check=False, capture_output=True)
    return probe.returncode != 0


def dir_writable(target: Path) -> bool:
    """目录可写性探测（不存在时尝试创建 + 实写探针，对齐框架 build_whl.py）。"""
    try:
        target.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        return False
    probe = target / f".yomk_write_probe_{os.getpid()}"
    try:
        probe.write_text("")
        probe.unlink()
    except OSError:
        return False
    return True


def sudo_acquire() -> str:
    """交互申请 sudo 密码（密码仅经 stdin 传递，不落盘、不回显）。"""
    if not sys.stdin.isatty():
        fail("目标目录不可写且当前为非交互环境，无法申请 sudo 权限;\n   请改用可写目录，或在交互终端重跑")
    for _ in range(3):
        password = getpass.getpass("   目标目录不可写，需要安装权限，请输入 sudo 密码: ")
        proc = subprocess.run(["sudo", "-S", "-p", "", "-v"], check=False,
                              input=password + "\n", text=True,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
        if proc.returncode == 0:
            print("-- sudo 权限验证通过")
            return password
        print("-- sudo 密码验证失败，请重试")
    fail("sudo 密码连续 3 次验证失败")


def run_sudo(cmd: list[str], password: str) -> subprocess.CompletedProcess:
    """sudo -S 执行命令（密码经 stdin 传递，不进命令行）。"""
    return subprocess.run(["sudo", "-S", "-p", ""] + cmd, check=False,
                          input=password + "\n", text=True)


def ensure_framework(site_dir: str, whl_path: Path) -> None:
    """--install 框架就位探测: 安装目标 site 目录须已含框架（扩展与框架同面合并安装）。

    前缀面无框架时探测当前解释器环境（框架可能 pip 装在系统/user/venv 环境）：
    命中则 fail 提示改引导 pip 自定义安装同环境（PEP 420 命名空间自动合并），
    或先把框架装入本前缀；未命中则给通用先装框架提示。
    """
    if (Path(site_dir) / "yomk" / "server" / "__init__.py").is_file():
        print(f"-- 框架就位: {site_dir}/yomk")
        return
    probe = subprocess.run(
        [sys.executable, "-c",
            "import yomk.server; print(yomk.server.__file__)"],
        check=False, capture_output=True, text=True)
    if probe.returncode == 0:
        fail(
            f"安装目标未包含框架 yomk/（{site_dir}/yomk/server/__init__.py 缺失），"
            f"但当前解释器环境已装框架（{probe.stdout.strip()}）——扩展与框架须同面合并安装，请二选一:\n"
            f"  1. 扩展自定义安装进框架所在环境（推荐）:\n"
            f"     {Path(sys.executable).stem} -m pip install {whl_path}\n"
            f"  2. 把框架装入本前缀后再 --install:\n"
            f"     在框架仓库根执行 python3 build_whl.py --install"
            f"（装 {os.environ.get('YOMK_PREFIX_PATH', '/opt/yomk')}）")
    fail(
        f"安装目标未包含框架 yomk/（{site_dir}/yomk/server/__init__.py 缺失），"
        "请先安装框架到同一前缀:\n"
        "  在框架仓库根执行 python3 build_whl.py --install（装 $YOMK_PREFIX_PATH），\n"
        "  或将框架 whl 安装到同一 site 目录")


def ensure_build_dep() -> None:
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
    """运行时依赖闭包动态解析: 本扩展 pyproject dependencies + 框架顶层依赖。

    扩展依赖任意未知（下游自定义），不可硬编码——逐条从声明中提取包名；
    框架段取当前解释器已装 yomkserverpy 的 Requires-Dist（框架未装时跳过——
    扩展运行本就以框架就位为前提）；框架依赖的传递闭包（如 readerwriterlock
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
    try:
        from importlib.metadata import PackageNotFoundError, distribution
        for req in distribution("yomkserverpy").requires or []:
            match = DEP_NAME_RE.match(req)
            if match and match.group(1) not in deps:
                deps.append(match.group(1))
    except PackageNotFoundError:
        pass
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


def install_target(whl_path: Path, target: str,
                   sudo_password: str = "") -> None:
    """whl 解压落盘合并进 target（同名文件覆盖、框架文件不动）。

    不用 pip --target: 该模式下 pip 以顶层目录为粒度跳过已存在目录——
    框架装入后 yomk/ 已占位，扩展文件会被整目录跳过（WARNING already exists），
    无法与框架命名空间面合并。zipfile 落盘等效合并复制，
    dist-info 一并落盘留作安装记录。目标不可写时经提权解压
    （sudo python -m zipfile，密码经 stdin 传递），无提权直写
    PermissionError 时 fail 提示重跑。
    """
    cmd = [sys.executable, "-m", "zipfile", "-e", str(whl_path), target]
    if sudo_password:
        proc = run_sudo(cmd, sudo_password)
        if proc.returncode != 0:
            fail("扩展 whl 落盘合并失败（sudo python -m zipfile）")
        return
    try:
        with zipfile.ZipFile(whl_path) as archive:
            archive.extractall(target)
    except PermissionError:
        fail("安装目标不可写且未获 sudo 权限，请在交互终端重跑（自动申请提权）")


def run_smoke(version: str, site_dir: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = site_dir
    subprocess.run(
        [sys.executable, "-c", SMOKE_TARGET, version, site_dir],
        env=env,
        check=True,
    )


def main() -> int:
    setup_stdio()
    args = parse_args()

    # 0. 框架就位统一守卫: 构建与安装均以框架可达为前提，
    #    前缀面与当前解释器环境双无框架直接报错退出（exit 1）
    if framework_missing():
        candidate_site = prefix_site_dir(
            Path(read_prefix_env() or default_prefix()))
        fail(
            f"前缀面（{candidate_site}）与当前解释器环境均未检测到框架 yomk/，"
            "扩展构建与并入安装必败——请先安装框架:\n"
            "  在框架仓库根执行 python3 build_whl.py --install"
            "（前缀决策自动创建），\n"
            "  或将框架 whl pip 安装到当前环境后重跑本脚本")

    # 1. 依赖检查 + 版本解析
    ensure_build_dep()
    ensure_runtime_deps()
    version = project_version()
    dist = dist_name()
    print(f"-- 版本来源: pyproject.toml version {version}")
    # 2. 命名空间守卫 -> 构建 -> 产物校验
    namespace_guard()
    whl_path = build_wheel()
    verify_wheel(whl_path, version)
    # 3. 完成提示（--install 时含安装与冒烟）
    print()
    print("===========================================")
    print(" yomk-extension whl 构建成功!")
    print("-------------------------------------------")
    print(f" 产物: {whl_path}")
    if not args.install:
        # 仅构建: 自定义安装由用户 pip 自行完成（PEP 420 命名空间 pip 安装自动合并）
        print(
            f" 自定义安装: {Path(sys.executable).stem} -m pip install {whl_path}（装到框架所在环境）")
        print("===========================================")
        return 0
    # 前缀决策（两态: 未设置交互询问+自动创建持久化 / 已设置直接安装不询问）
    prefix = str(Path(os.path.expanduser(ask_install_path())).resolve())
    site_dir = prefix_site_dir(Path(prefix))
    # 框架就位探测（扩展与框架同面合并安装，目标 site 目录须已含框架;
    # 前缀已设置且指向无框架面时在此拦截——只读确认不回写，无持久化污染）
    ensure_framework(str(site_dir), whl_path)
    # 提权前置探测: site 目录不可写或扩展旧叶子属主非当前用户时提权清理与安装
    # （提权面仅限清理与落盘合并，构建产物仍归当前用户）
    stale_trees = [site_dir / "yomk" / "extension",
                   site_dir / "yomk" / "msgs" / "extension",
                   site_dir / "yomk" / "url" / "extension"]
    need_elevate = not dir_writable(site_dir) or any(
        p.is_dir() and not os.access(p, os.W_OK) for p in stale_trees)
    sudo_password = ""
    if need_elevate:
        print(f"-- 安装目标: {site_dir}（需要 sudo 权限）")
        sudo_password = sudo_acquire()
    # 装前清理扩展旧叶子与 dist-info（框架文件不动）
    for path in stale_trees:
        if path.is_dir():
            print(f"-- 清理扩展旧叶子: {path}")
            if sudo_password:
                if run_sudo(["rm", "-rf", str(path)],
                            sudo_password).returncode != 0:
                    fail("清理扩展旧叶子失败")
            else:
                shutil.rmtree(path)
    for meta in sorted(site_dir.glob(
            f"{wheel_file_name(dist)}-*.dist-info")):
        print(f"-- 清理旧安装元数据: {meta}")
        if sudo_password:
            if run_sudo(["rm", "-rf", str(meta)],
                        sudo_password).returncode != 0:
                fail("清理旧安装元数据失败")
        else:
            shutil.rmtree(meta)
    # whl 落盘合并安装（pip --target 会整目录跳过已存在 yomk/ 面，无法与框架合并）
    print(f"-- 开始安装到 $YOMK_PREFIX_PATH 的 site 子目录: {site_dir}")
    install_target(whl_path, str(site_dir), sudo_password)
    print("-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）...")
    run_smoke(version, str(site_dir))
    print("===========================================")
    print(f" yomk-extension {version} 已安装到 {site_dir}")
    print(
        f" 验证(Linux/macOS): PYTHONPATH={site_dir} {Path(sys.executable).stem} test/test_extension.py")
    print(
        f" 验证(Windows PowerShell): $env:PYTHONPATH='{site_dir}'; {Path(sys.executable).stem} test/test_extension.py")
    print("===========================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
