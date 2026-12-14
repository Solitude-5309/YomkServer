#!/usr/bin/env python3
"""YomkServerPy 示例冒烟运行器（examples/ 逐例运行，失败即停）。

用法:
  python3 test/run_examples.py              冒烟 examples/ 全部示例——默认测试环境中的 YomkServerPy
  python3 test/run_examples.py --prefix DIR 显式测试指定产物目录（双布局探测）
  python3 test/run_examples.py --timeout N  单例超时秒数（默认 300）
  python3 test/run_examples.py -h|--help    打印本说明
跨平台: Windows 直接 python test\\run_examples.py（参数一致，docstring 示例以 Linux 命令名书写）
行为:
  1. 探测测试对象加载源并打印（与 run_tests.py 统一口径，不静默）
  2. 逐例运行 EXAMPLES 清单，每例在独立临时工作目录运行（示例的 logs/ 等副产物
     落其中，不污染仓库）
  3. 任一示例失败（退出码非 0 / 超时）-> 立即停止，输出尾部日志与日志路径
     （非守护线程滞留会把崩溃表现为超时）
  4. 日志落盘: test/test_logs/<时间戳>_examples/<示例名>.log + summary.log
  5. 示例临时根 test/test_logs/tmp_examples 启动整目录重建、退出整目录删除
  6. 跨平台单实现: Windows 直接 python test\\run_examples.py
"""
import argparse
import sys
import time

from _runner_common import (
    REPO_DIR,
    TmpRootGuard,
    append_summary,
    make_log_root,
    print_fail_detail,
    print_target,
    resolve_target,
    run_item,
    setup_stdio,
)

# 示例清单（examples/<名>.py；新增示例在此登记）
EXAMPLES = [
    "ExampleYomkContext",
    "ExampleYomkFunctionPool",
    "ExampleYomkLogger",
    "ExampleYomkServerInfo",
    "ExampleYomkService",
    "ExampleYomkEventLoop",
]
DECLARED_EXAMPLE_COUNT = 6


def parse_args():
    parser = argparse.ArgumentParser(
        prog="run_examples.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument("--prefix", metavar="DIR",
                        default="", help="显式测试指定产物目录（site 目录）")
    parser.add_argument("--timeout", type=int, default=300,
                        metavar="N", help="单例超时秒数（默认 300）")
    return parser.parse_args()


def main() -> int:
    setup_stdio()
    args = parse_args()

    # 确定测试对象（与 run_tests.py 统一口径）
    site_dir, desc, origin = resolve_target(args.prefix)
    print_target(site_dir, desc, origin)

    # 登记数守卫 + 文件存在门禁
    if len(EXAMPLES) != DECLARED_EXAMPLE_COUNT:
        print(
            f"错误: EXAMPLES 登记数 {len(EXAMPLES)} 与声明总数 {DECLARED_EXAMPLE_COUNT} "
            f"不一致，新增示例须同步更新本文件声明",
            file=sys.stderr,
        )
        return 1
    missing = [e for e in EXAMPLES if not (
        REPO_DIR / "examples" / f"{e}.py").is_file()]
    if missing:
        print(
            f"错误: {REPO_DIR}/examples 缺少以下示例（共 {len(missing)} 个）:", file=sys.stderr)
        for e in missing:
            print(f"   - {e}.py", file=sys.stderr)
        return 1

    # 示例临时根：启动整目录重建、退出删除（示例的 logs/ 等副产物落其中，不污染仓库）
    guard = TmpRootGuard(REPO_DIR / "test" / "test_logs" / "tmp_examples")
    log_root = make_log_root("_examples")
    summary = log_root / "summary.log"
    append_summary(summary, f"[MODE] prefix={args.prefix}")

    print(f"-- 包根（测试对象）: {site_dir}")
    print(f"-- 日志目录:   {log_root}")
    print(f"-- 示例总数:   {len(EXAMPLES)}")
    print()

    total = len(EXAMPLES)
    start_ts = time.monotonic()
    try:
        for idx, e in enumerate(EXAMPLES, 1):
            log = log_root / f"{e}.log"
            workdir = guard.new_workdir()
            print(f"[{idx:2d}/{total:2d}] {e:<28s} ", end="", flush=True)
            t0 = time.monotonic()
            # stdin 立即 EOF（等价 </dev/null）：示例无交互输入，避免无人值守时挂起
            rc, reason = run_item(
                [sys.executable, str(REPO_DIR / "examples" / f"{e}.py")],
                cwd=workdir,
                timeout=args.timeout,
                log_path=log,
                stdin_data="",
            )
            elapsed = int(time.monotonic() - t0)
            guard.cleanup_workdir()
            if rc == 0:
                print(f"PASS ({elapsed}s)")
                append_summary(summary, f"[PASS] {e:<28s} {elapsed}s")
            else:
                print(f"FAIL ({reason}, {elapsed}s)")
                append_summary(summary, f"[FAIL] {e:<28s} {reason}")
                print_fail_detail(
                    f"示例 {e}", reason, log, tail_hint="（非守护线程滞留会把崩溃表现为超时）"
                )
                return 1
    finally:
        guard.cleanup_all()

    total_elapsed = int(time.monotonic() - start_ts)
    print()
    print("===========================================")
    print(f" YomkServerPy 示例冒烟通过: {total}/{total}（总耗时 {total_elapsed}s）")
    print(f" 日志目录: {log_root}")
    print("===========================================")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print()
        print("被用户中断")
        sys.exit(130)
