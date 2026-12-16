#!/usr/bin/env python3
"""YomkServerPy 安装后系统级配置（共享脚本，单一事实来源）。

用法:
  python3 scripts/install_env.py [安装前缀]   # 校验安装面 + /etc 双写 + 完成摘要
  python3 build_whl.py --install             # 安装后自动复用本模块完成环境配置

说明（对齐 main 分支 scripts/install_env.sh 与旧 python CMake 版三段式）:
  - build_whl.py --install 与本脚本独立运行共用同一套逻辑，
    保证两种安装方式的最终结果完全一致
  - 1. 校验安装结果: 探测 lib/pythonX.Y/site-packages（X.Y 跟随当前解释器）+
    yomk/ 关键文件清单 + 七域 import 冒烟（各域 __version__ 非源码树 "unknown"）
  - 2. 持久化环境变量 YOMK_PREFIX_PATH 与 PYTHONPATH:
      - /etc/profile.d/yomkpy.sh: 登录 shell（ssh/console）生效
      - /etc/bash.bashrc 追加引用: 桌面终端等非登录交互式 shell 生效
      新开任意终端即可直接 import YomkServer
  - 3. 完成摘要与当前终端 source 提示
  - /etc 写入目标可被 YOMK_PROFILE_TARGET / YOMK_BASHRC_TARGET 覆盖
    （回归传 tmp 目标不污染系统 /etc）
  - 提权: 目标不可写时交互申请 sudo（密码仅经 stdin 传递，不落盘、不进命令行参数）;
    非交互且无密码时降级警告跳过 /etc 写入（不影响安装面校验）
  - Python 扩展按完整路径 import，无需 ldconfig 注册系统库路径
"""
import argparse
import getpass
import os
import subprocess
import sys
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent.parent
DEFAULT_PREFIX = "/opt/yomk"


def default_prefix() -> str:
    """平台缺省安装前缀: POSIX /opt/yomk; Windows %LOCALAPPDATA%\\yomk。

    Windows 无 /opt 写入惯例（用户目录免提权），取 %LOCALAPPDATA%\\yomk 对位
    （LOCALAPPDATA 缺失时回落 ~/AppData/Local）。
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(
            Path.home() / "AppData" / "Local")
        return str(Path(base) / "yomk")
    return DEFAULT_PREFIX


def persist_prefix_env(prefix_str: str) -> bool:
    """持久化 YOMK_PREFIX_PATH 到用户级环境变量（新开终端永久生效）。

    Windows: setx 写用户环境变量（无 /etc 概念，以此补位）；POSIX 由 /etc
    profile 双写（ensure_profile_d）覆盖持久化，此处直接返回 True 不重复落笔。
    仅前缀首次决策（YOMK_PREFIX_PATH 原未设置）时回写——已设置路径不支持改写，
    不经此处。当前进程的生效由调用方同步 os.environ，setx 只影响后续新进程。
    失败降级警告不阻断安装（给出手动 setx 命令）。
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
        detail = ((proc.stderr or "") + (proc.stdout or "")).strip().splitlines()
        tail = detail[-1] if detail else "setx 不可用"
        print(f"-- 警告: YOMK_PREFIX_PATH 持久化失败（{tail}），不影响本次安装;")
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

# /etc 持久化双写目标与标记（引用固定文件名，不随前缀变）
PROFILE_MARK = "# >>> YomkServerPy environment >>>"

# 安装面关键文件清单（对齐旧 python CMake 版 1 段产物校验）
REQUIRED_FILES = (
    "yomk/server/__init__.py",
    "yomk/server/py.typed",
    "yomk/server/YomkServer.py",
    "yomk/server/builder.py",
    "yomk/ctx/_version.py",
    "yomk/msgs/server/ServerMsg.py",
    "yomk/msgs/ctx/ContextMsg.py",
)

# 七域 import 冒烟（对齐旧版: 可导入且各域 __version__ 非源码树 "unknown"）
SMOKE_CODE = """\
import yomk.boot, yomk.server, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info
mods = (yomk.boot, yomk.server, yomk.ctx, yomk.event_loop, yomk.fn_pool, yomk.log, yomk.srv_info)
bad = [m.__name__ for m in mods if getattr(m, "__version__", "unknown") == "unknown"]
assert not bad, bad
print("ok")
"""


def setup_stdio() -> None:
    """stdout/stderr 统一 UTF-8（Windows 控制台默认代码页可能为 GBK）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def fail(msg: str) -> None:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def resolve_prefix(raw: str | None) -> str:
    """解析安装前缀（对齐旧版 0 段）: argv > $YOMK_PREFIX_PATH > 平台缺省。

    ~ 展开、相对路径基于 cwd 绝对化、去尾 /（根目录除外）。
    """
    prefix = raw or os.environ.get("YOMK_PREFIX_PATH") or default_prefix()
    prefix = os.path.expanduser(prefix)
    if not os.path.isabs(prefix):
        prefix = str(Path.cwd() / prefix)
    return prefix.rstrip("/") or "/"


def find_site_dir(prefix: Path) -> Path | None:
    """探测前缀内 site-packages（对齐旧版 ls -d glob 探测; Windows 走 Lib/site-packages）。"""
    if os.name == "nt":
        site = prefix / "Lib" / "site-packages"
        return site if site.is_dir() else None
    matches = sorted(prefix.glob("lib/python[0-9]*.[0-9]*/site-packages"))
    return matches[0] if matches else None


def verify_installation(prefix: Path) -> Path:
    """校验安装结果（对齐旧版 1 段）: site 探测 + 关键文件 + 七域 import 冒烟。

    返回 site 目录供后续配置与摘要引用; 校验失败直接退出。
    """
    site_dir = find_site_dir(prefix)
    if site_dir is None:
        fail(f"未找到 {prefix}/lib/pythonX.Y/site-packages，请先完成安装:\n"
             "   python3 build_whl.py --install")
    missing = [f for f in REQUIRED_FILES if not (site_dir / f).is_file()]
    if missing:
        fail(f"安装面关键文件缺失（请先完成安装）: {missing}")
    env = {**os.environ, "PYTHONPATH": str(site_dir)}
    proc = subprocess.run(
        [sys.executable, "-c", SMOKE_CODE], env=env, check=False,
        capture_output=True, text=True)
    if proc.returncode != 0 or proc.stdout.strip() != "ok":
        detail = (proc.stderr or proc.stdout).strip().splitlines()
        tail = detail[-1] if detail else f"returncode={proc.returncode}"
        fail(f"新包 yomk 七域 import 冒烟失败（{tail}）")
    print(f"-- 新包 yomk 七域 import 冒烟: {proc.stdout.strip()}")
    print(f"-- 安装结果校验通过: {site_dir}")
    return site_dir


def dir_writable(target: Path) -> bool:
    """目标目录可写性探测（mkdir -p + 试写探针，pip --target 的真实前置条件）。"""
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
    """申请 sudo 权限: 交互读密码并经 sudo -S 验证，返回密码供提权命令复用。

    密码仅经 stdin 传递（-p '' 清空 prompt 防回显），不落盘、不进命令行参数。
    """
    if not sys.stdin.isatty():
        fail("目标目录不可写且当前为非交互环境，无法申请 sudo 权限;\n"
             "   请改用可写目录，或在交互终端重跑")
    for _ in range(3):
        password = getpass.getpass(
            "   目标目录不可写，需要安装权限，请输入 sudo 密码: ")
        proc = subprocess.run(
            ["sudo", "-S", "-p", "", "-v"], check=False,
            input=password + "\n", text=True,
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        )
        if proc.returncode == 0:
            print("-- sudo 权限验证通过")
            return password
        print("-- sudo 密码验证失败，请重试")
    fail("sudo 密码连续 3 次验证失败")


def run_sudo(cmd: list[str], password: str) -> subprocess.CompletedProcess:
    """以 sudo 执行命令（密码经 stdin 喂入，输出透传）。"""
    return subprocess.run(
        ["sudo", "-S", "-p", ""] + cmd, check=False,
        input=password + "\n", text=True,
    )


def _etc_targets() -> tuple[Path, Path]:
    return (Path(os.environ.get("YOMK_PROFILE_TARGET",
                                "/etc/profile.d/yomkpy.sh")),
            Path(os.environ.get("YOMK_BASHRC_TARGET", "/etc/bash.bashrc")))


def profile_script_content(prefix_str: str) -> str:
    """生成 /etc/profile.d/yomkpy.sh 内容（形态对齐旧 python CMake 版 install_env.sh）。"""
    py_ver = f"{sys.version_info.major}.{sys.version_info.minor}"
    return (
        "# YomkServerPy 安装后环境配置（scripts/install_env.py 幂等生成; "
        "桌面终端经 bash.bashrc 引用块同样生效）\n"
        f'export YOMK_PREFIX_PATH="{prefix_str}"\n'
        "\n"
        f'_yomk_site="$YOMK_PREFIX_PATH/lib/python{py_ver}/site-packages"\n'
        'case ":$PYTHONPATH:" in\n'
        '    *":$_yomk_site:"*) ;;                                # 已存在则跳过\n'
        '    *) export PYTHONPATH="$_yomk_site:$PYTHONPATH" ;;\n'
        "esac\n"
        "unset _yomk_site\n"
    )


def etc_needs_elevation(prefix_str: str) -> bool:
    """探测 /etc 双写是否需要提权（存在待写入项且目标父目录不可写）。"""
    if os.name == "nt":
        return False
    profile_target, bashrc_target = _etc_targets()
    content = profile_script_content(prefix_str)
    current = ""
    if profile_target.is_file():
        current = profile_target.read_text(encoding="utf-8")
    if current != content and not dir_writable(profile_target.parent):
        return True
    bashrc_text = ""
    if bashrc_target.is_file():
        bashrc_text = bashrc_target.read_text(encoding="utf-8")
    return PROFILE_MARK not in bashrc_text and not dir_writable(
        bashrc_target.parent)


def _write_file_elevated(target: Path, content: str,
                         sudo_password: str) -> bool:
    """写单文件: 目标可写直接写; 否则提权 install -m 644; 提权不可得降级警告返回 False。"""
    tmp = REPO_DIR / "build_whl" / (target.name + ".tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(content, encoding="utf-8")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return True
    except PermissionError:
        pass
    if not sudo_password:
        if not sys.stdin.isatty():
            print("-- 警告: /etc 写入需要提权且当前非交互环境，跳过（不影响本次安装）;")
            print(f"   交互终端重跑，或手工执行: sudo install -m 644 {tmp} {target}")
            return False
        sudo_password = sudo_acquire()
    proc = run_sudo(["install", "-m", "644", str(tmp), str(target)],
                    sudo_password)
    if proc.returncode != 0:
        fail("写入环境配置失败（sudo install）")
    return True


def _append_file_elevated(target: Path, block: str,
                          sudo_password: str) -> bool:
    """追加文本块: 目标可写直接追加; 否则提权 cat>>; 提权不可得降级警告返回 False。"""
    tmp = REPO_DIR / "build_whl" / (target.name + ".append.tmp")
    tmp.parent.mkdir(parents=True, exist_ok=True)
    tmp.write_text(block, encoding="utf-8")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        with open(target, "a", encoding="utf-8") as fh:
            fh.write(block)
        return True
    except PermissionError:
        pass
    if not sudo_password:
        if not sys.stdin.isatty():
            print("-- 警告: /etc 写入需要提权且当前非交互环境，跳过（不影响本次安装）;")
            print(f"   交互终端重跑，或手工追加引用块到 {target}")
            return False
        sudo_password = sudo_acquire()
    proc = run_sudo(["sh", "-c", f"cat '{tmp}' >> '{target}'"], sudo_password)
    if proc.returncode != 0:
        fail("追加环境引用块失败（sudo）")
    return True


def ensure_profile_d(prefix_str: str, sudo_password: str = "") -> Path | None:
    """幂等双写 /etc 持久化（对齐旧 python CMake 版 yomkpy 生成逻辑）。

    /etc/profile.d/yomkpy.sh 整文件覆盖（内容级幂等）+ /etc/bash.bashrc 标记块追加
    （引用固定文件名，不随前缀变）。profile.d 已就位或写入成功时返回目标路径
    供完成摘要引用；写入被降级跳过或 Windows 无 /etc 概念时返回 None
    （摘要不再提示 source 未指向本次安装面的文件）。
    """
    if os.name == "nt":
        return None
    profile_target, bashrc_target = _etc_targets()
    content = profile_script_content(prefix_str)
    current = ""
    if profile_target.is_file():
        current = profile_target.read_text(encoding="utf-8")
    profile_ok = False
    if current == content:
        print(f"-- 环境配置已就位: {profile_target}")
        profile_ok = True
    elif _write_file_elevated(profile_target, content, sudo_password):
        action = "更新" if current else "写入"
        print(f"-- {action}环境配置: {profile_target}（YOMK_PREFIX_PATH={prefix_str}）")
        profile_ok = True
    bashrc_text = ""
    if bashrc_target.is_file():
        bashrc_text = bashrc_target.read_text(encoding="utf-8")
    if PROFILE_MARK in bashrc_text:
        print(f"-- bash 引用块已就位: {bashrc_target}")
        return profile_target if profile_ok else None
    block = (
        f"\n{PROFILE_MARK}\n"
        f'[ -f "{profile_target}" ] && . "{profile_target}"\n'
        f"# <<< YomkServerPy environment <<<\n"
    )
    if _append_file_elevated(bashrc_target, block, sudo_password):
        print(f"-- 追加环境引用块: {bashrc_target}")
    return profile_target if profile_ok else None


def main(argv: list[str] | None = None) -> int:
    """三段式编排（对齐旧 python CMake 版）: 路径解析 → 安装校验 → /etc 双写 → 完成摘要。"""
    parser = argparse.ArgumentParser(
        prog="install_env.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument(
        "prefix", nargs="?", default=None,
        help="安装前缀（缺省依次取 $YOMK_PREFIX_PATH、平台缺省: POSIX /opt/yomk; Windows %LOCALAPPDATA%\\yomk）",
    )
    args = parser.parse_args(argv)

    prefix = Path(resolve_prefix(args.prefix))
    print(f"-- 安装前缀: {prefix}")
    site_dir = verify_installation(prefix)

    # 提权统一探测: /etc 双写需要提权且交互终端时先申请（密码供全部写入复用;
    # 非交互或密码为空时由写入函数降级警告跳过）
    sudo_password = ""
    if etc_needs_elevation(str(prefix)) and sys.stdin.isatty():
        sudo_password = sudo_acquire()
    profile_target = ensure_profile_d(str(prefix), sudo_password)

    print("-- 安装后配置完成:")
    print(f"   - 环境变量:   YOMK_PREFIX_PATH={prefix}")
    print(f"   - PYTHONPATH: {site_dir}")
    print("   - 新包目录:   "
          f"{site_dir}/yomk/{{server,ctx,event_loop,fn_pool,log,srv_info,msgs/*}}")
    if profile_target is not None:
        print("   - 生效范围:   新开任意终端免 source 直接 import YomkServer")
        print(f"   - 当前终端立即生效请执行: source {profile_target}")
    else:
        print("   - /etc 写入被跳过（无提权），环境配置未持久化")
    return 0


if __name__ == "__main__":
    setup_stdio()
    sys.exit(main())
