#!/usr/bin/env python3
"""YomkServerPy 测试运行器共享层（run_tests.py / run_examples.py / run_static_checks.py）。

职责（收敛三 .sh 时代的重复段，单实现跨平台——Windows 直接 python test\\run_tests.py）:
- 测试对象定位: --prefix 多布局（直装 <DIR>/yomk、前缀 lib/pythonX.Y/site-packages 或
  Windows venv Lib\site-packages）与环境模式（find_spec 探测），PYTHONPATH 注入后运行器进程内 import yomk.server
- 日志落盘约定: test/test_logs/<时间戳><tag>/summary.log
- 临时根管理: 启动整目录重建、退出（含失败/中断/超时，atexit 兜底）整目录删除，
  per-item mkdtemp 独立工作目录；YOMK_TEST_TMP_ROOT 注入契约不变
  （env 有则用，无则回退系统临时目录）
- 子进程执行: sys.executable 调用（python3 命令名硬编码消除——Windows 无 python3）、
  超时语义对齐 bash timeout 124、PYTHONIOENCODING=utf-8 强制
  （吸收原 ps1 Windows 机制：控制台默认代码页 GBK 下的 UTF-8 输出）
"""
import atexit
import importlib.util
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

TEST_DIR = Path(__file__).resolve().parent
REPO_DIR = TEST_DIR.parent

# 提示命令名动态跟随当前解释器（Linux python3 / Windows python——照抄输出即可运行）
CMD = Path(sys.executable).stem

INSTALL_HINT = (
    "环境中未找到 YomkServerPy，请先安装:\n"
    f"  {CMD} build_whl.py                                                "
    "一键构建 + pip 安装 + import 冒烟\n"
    "或用 --prefix DIR 显式指定本地产物目录测试"
)


def setup_stdio() -> None:
    """stdout/stderr 统一 UTF-8（Windows 控制台默认代码页可能为 GBK）。"""
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def fail(msg: str) -> None:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def resolve_target(prefix: str) -> tuple[Path, str, str]:
    """定位测试对象，返回 (site_dir, target_desc, origin)。

    prefix 非空: --prefix 显式产物目录模式，双布局探测（直装/前缀），
    命中后 PYTHONPATH 注入（site 前置），无环境回退。
    prefix 为空: 环境模式（默认），探测当前环境可达的 YomkServerPy，
    不注入本地产物（环境原样）。
    """
    if prefix:
        p = Path(os.path.expanduser(prefix)).resolve()
        site_dir = None
        if (p / "yomk").is_dir():
            site_dir = p  # 直装布局（pip --target / build_whl.py --target，目录下即 yomk/）
        else:
            found = sorted(p.glob("lib/python*[0-9].[0-9]*/site-packages"))
            site_dir = found[0] if found else None  # 前缀布局（如 venv，Linux/macOS）
            if site_dir is None:
                win_site = p / "Lib" / "site-packages"
                if win_site.is_dir():
                    site_dir = win_site  # Windows venv 前缀布局（无 lib/pythonX.Y 中间层）
        if site_dir is None:
            fail(
                f"未在 {p} 找到安装面（直装布局 yomk/ 或前缀布局 "
                f"lib/pythonX.Y/site-packages），请先安装: python build_whl.py"
            )
        existing = os.environ.get("PYTHONPATH", "")
        os.environ["PYTHONPATH"] = (
            os.pathsep.join((str(site_dir), existing)
                            ) if existing else str(site_dir)
        )
        # 运行器进程内立即生效（os.environ 改动只影响子进程，sys.path 是启动时快照）
        sys.path.insert(0, str(site_dir))
        desc = f"--prefix 产物: {site_dir}"
    else:
        spec = None
        try:
            spec = importlib.util.find_spec("yomk.server")
        except (ImportError, ValueError):
            spec = None
        if spec is None or not spec.origin:
            fail(INSTALL_HINT)
        # yomk/server/__init__.py -> site 根
        site_dir = Path(spec.origin).parent.parent.parent
        desc = f"环境安装: {site_dir}"
    # 对象就位后取加载源（prefix 分支须在 PYTHONPATH 注入之后）
    spec = importlib.util.find_spec("yomk.server")
    origin = spec.origin if spec is not None and spec.origin else ""
    return site_dir, desc, origin


def print_target(site_dir: Path, desc: str, origin: str) -> None:
    """实际加载源与版本显式打印（两模式统一口径，不静默）。"""
    try:
        import yomk.server  # noqa: F401  必须在 PYTHONPATH 注入之后 import
    except ImportError as exc:
        fail(f"导入 yomk.server 失败（环境不完整，如依赖 readerwriterlock 缺失）: {exc}")
    ver = yomk.server.__version__
    print(f"-- 测试对象: YomkServerPy {ver}（{desc}）")
    print(f"   加载源: {origin}")


def make_log_root(tag: str = "") -> Path:
    """日志根: test/test_logs/<时间戳><tag>/（run_examples 传 _examples tag）。"""
    ts = time.strftime("%Y%m%d_%H%M%S")
    root = TEST_DIR / "test_logs" / f"{ts}{tag}"
    root.mkdir(parents=True, exist_ok=True)
    return root


def append_summary(summary: Path, line: str) -> None:
    with open(summary, "a", encoding="utf-8") as fp:
        fp.write(line + "\n")


class TmpRootGuard:
    """测试临时根: 启动整目录重建（兜底上次崩溃遗留），退出整目录删除（幂等）。

    per-item 独立工作目录经 new_workdir() 创建；YOMK_TEST_TMP_ROOT 注入契约
    与 .sh 时代一致（测试内取根，独立单独运行回退系统临时目录）。
    """

    def __init__(self, root: Path):
        self.root = root
        self._current: Path | None = None
        shutil.rmtree(root, ignore_errors=True)
        root.mkdir(parents=True)
        os.environ["YOMK_TEST_TMP_ROOT"] = str(root)
        atexit.register(self.cleanup_all)

    def new_workdir(self) -> Path:
        self.root.mkdir(parents=True, exist_ok=True)
        workdir = Path(tempfile.mkdtemp(dir=self.root))
        self._current = workdir
        return workdir

    def cleanup_workdir(self) -> None:
        if self._current is not None:
            shutil.rmtree(self._current, ignore_errors=True)
            self._current = None

    def cleanup_all(self) -> None:
        self.cleanup_workdir()
        shutil.rmtree(self.root, ignore_errors=True)


def child_env() -> dict:
    """子进程环境: 强制 UTF-8 输出（Windows 控制台默认代码页 GBK）。"""
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def run_item(
    cmd_args: list, cwd: Path, timeout: int, log_path: Path, stdin_data: str | None = None
) -> tuple[int, str]:
    """执行子进程并落盘日志（stdout/stderr 合流），返回 (rc, reason)。

    rc=0 通过；超时对齐 bash timeout 语义（124 -> reason=超时(>Ns)）。
    """
    with open(log_path, "w", encoding="utf-8") as log:
        try:
            proc = subprocess.run(
                cmd_args,
                cwd=str(cwd),
                env=child_env(),
                input=stdin_data,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=timeout,
                text=True,
            )
        except subprocess.TimeoutExpired:
            return 124, f"超时(>{timeout}s)"
    return proc.returncode, f"退出码 {proc.returncode}"


def print_fail_detail(title: str, reason: str, log_path: Path, tail_hint: str = "") -> None:
    """失败即停的 [FAIL] 行摘要输出（无 [FAIL] 行时视为崩溃/超时，尾 30 行）。"""
    print("-------------------------------------------")
    print(f"{title}失败: {reason}{tail_hint}")
    print(f"完整日志: {log_path}")
    text = log_path.read_text(encoding="utf-8", errors="replace")
    fail_lines = [ln for ln in text.splitlines() if "[FAIL]" in ln]
    if fail_lines:
        print(f"失败用例（共 {len(fail_lines)} 行 [FAIL]，摘要如下）:")
        for ln in fail_lines[:20]:
            print(ln)
    else:
        print("（无 [FAIL] 行，可能为崩溃/超时，请查看完整日志）")
        for ln in text.splitlines()[-30:]:
            print(ln)
    print("-------------------------------------------")


def filter_pattern_lines(text: str, pattern: str, limit: int = 20) -> list:
    """从工具输出中筛选告警行（ruff '行:列: ' 形态 / mypy 'error:' 形态）。"""
    compiled = re.compile(pattern)
    return [ln for ln in text.splitlines() if compiled.search(ln)][:limit]
