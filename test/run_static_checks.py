#!/usr/bin/env python3
"""YomkServerPy 静态代码检查运行器（ruff + mypy 双跑，任一告警即失败）。

用法:
  python3 test/run_static_checks.py          双跑（ruff + mypy，缺省）
  python3 test/run_static_checks.py --ruff   仅 ruff
  python3 test/run_static_checks.py --mypy   仅 mypy
  python3 test/run_static_checks.py -h|--help 打印本说明
跨平台: Windows 直接 python test\\run_static_checks.py（参数一致，docstring 示例以 Linux 命令名书写）
检查对象:
  ruff: 新包 src/yomk（--isolated --select E4,E7,E9,F —— 错误级子集，
        不含风格类规则；纯 python 交付后源码即交付物，此为文本层唯一闸）
  mypy: -p yomk（MYPYPATH=src，namespace-packages + explicit-package-bases，
        --no-incremental 保证每次全量校验，cache-dir 落日志目录）
行为:
  1. 依赖检查: ruff/mypy 缺失时报安装提示退出
  2. 工具输出原样打印并落盘: test/test_logs/<时间戳>/ruff_yomk.log、
     mypy_yomk.log + summary.log（[PASS]/[FAIL] 行）
  3. 任一检出告警 -> 打印告警行摘要（至多 20 行）并以非零退出
  4. 跨平台单实现: Windows 直接 python test\\run_static_checks.py
"""
import argparse
import subprocess
import sys

from _runner_common import (
    REPO_DIR,
    append_summary,
    child_env,
    fail,
    filter_pattern_lines,
    make_log_root,
    setup_stdio,
)


def parse_args():
    parser = argparse.ArgumentParser(
        prog="run_static_checks.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument("--ruff", action="store_true", help="仅运行 ruff")
    parser.add_argument("--mypy", action="store_true", help="仅运行 mypy")
    args = parser.parse_args()
    if args.ruff and args.mypy:
        parser.error("--ruff 与 --mypy 不可同用（缺省即双跑）")
    return args


def ensure_tool(module: str) -> None:
    try:
        subprocess.run(
            [sys.executable, "-m", module, "--version"],
            capture_output=True,
            check=True,
        )
    except (subprocess.CalledProcessError, FileNotFoundError):
        fail(f"未找到 {module}，请先安装: python3 -m pip install --user {module}")


def run_ruff(log_root) -> bool:
    print("-- ruff 开始扫描新包 src/yomk ...")
    log_path = log_root / "ruff_yomk.log"
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--select",
            "E4,E7,E9,F",
            str(REPO_DIR / "src" / "yomk"),
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    output = proc.stdout + proc.stderr
    log_path.write_text(output, encoding="utf-8")
    print(output, end="" if output.endswith("\n") else "\n")
    if proc.returncode != 0:
        append_summary(log_root / "summary.log",
                       f"[FAIL] ruff 退出码 {proc.returncode}")
        print(f"[FAIL] ruff 检出告警（退出码 {proc.returncode}）:")
        for ln in filter_pattern_lines(output, r":\d+:\d+: "):
            print(ln)
        return False
    append_summary(log_root / "summary.log", "[PASS] ruff 零告警")
    print("[PASS] ruff 零告警")
    return True


def run_mypy(log_root) -> bool:
    print("-- mypy 开始扫描新包 -p yomk ...")
    log_path = log_root / "mypy_yomk.log"
    env = child_env()
    env["MYPYPATH"] = str(REPO_DIR / "src")
    proc = subprocess.run(
        [
            sys.executable,
            "-m",
            "mypy",
            "--namespace-packages",
            "--explicit-package-bases",
            "--no-incremental",
            "--cache-dir",
            str(log_root / "mypy_cache_yomk"),
            "-p",
            "yomk",
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        env=env,
    )
    output = proc.stdout + proc.stderr
    log_path.write_text(output, encoding="utf-8")
    print(output, end="" if output.endswith("\n") else "\n")
    if proc.returncode != 0:
        append_summary(log_root / "summary.log",
                       f"[FAIL] mypy 退出码 {proc.returncode}")
        print(f"[FAIL] mypy 检出告警（退出码 {proc.returncode}）:")
        for ln in filter_pattern_lines(output, r"error:"):
            print(ln)
        return False
    append_summary(log_root / "summary.log", "[PASS] mypy 零告警")
    print("[PASS] mypy 零告警")
    return True


def main() -> int:
    setup_stdio()
    args = parse_args()
    run_ruff_flag = not args.mypy
    run_mypy_flag = not args.ruff
    if run_ruff_flag:
        ensure_tool("ruff")
    if run_mypy_flag:
        ensure_tool("mypy")

    log_root = make_log_root()
    print(f"-- 日志目录: {log_root}")
    results = []
    if run_ruff_flag:
        results.append(run_ruff(log_root))
    if run_mypy_flag:
        results.append(run_mypy(log_root))

    print()
    print("===========================================")
    if all(results):
        print(f" 静态代码检查全部通过（日志目录: {log_root}）")
        print("===========================================")
        return 0
    print(f" 静态代码检查未通过（日志目录: {log_root}）")
    print("===========================================")
    return 1


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print("被用户中断")
        sys.exit(130)
