#!/usr/bin/env python3
"""YomkServerPy 全量测试运行器。

用法:
  python3 test/run_tests.py              快速模式（压测规模缩为 10000）——默认测试环境中的 YomkServerPy
  python3 test/run_tests.py --full       完整规模（测试内部默认，10 万级投递）
  python3 test/run_tests.py --prefix DIR 显式测试指定产物目录（任意安装形态的 site 目录，
                                         如 pip --target / build_whl.py --target 的安装目录）
  python3 test/run_tests.py --timeout N  单测试超时秒数（默认 300，--full 默认 900）
  python3 test/run_tests.py -h|--help    打印本说明
跨平台: Windows 直接 python test\\run_tests.py（参数一致，docstring 示例以 Linux 命令名书写）
测试对象:
  默认 = 环境中的 YomkServerPy（whl 安装后进当前环境 site-packages，天然可达）
  环境未安装时报错并给出安装命令；--prefix DIR 显式测试指定产物目录（双布局探测）
  两种模式都打印实际加载源与版本号——测试对象显式可见，
  多份产物不同步（如改源码后未同步环境）导致的测试失真一目了然
行为:
  1. 探测测试对象加载源（环境或 --prefix 产物）并打印（不静默）
  2. 逐个运行 TESTS 清单（快->慢，stress 类压尾），测试文件按模块子目录分类
     （TESTS 项带模块前缀），每个测试在独立临时工作目录运行
  3. 任一测试失败（退出码非 0 / 超时）-> 立即停止，输出 [FAIL] 行摘要与日志路径
  4. 日志落盘: test/test_logs/<时间戳>/<测试名>.log + summary.log
  5. 测试临时产物统一落 test/test_logs/tmp（经 YOMK_TEST_TMP_ROOT 注入测试进程，
     测试内取根、独立单独运行回退系统临时目录）；启动时整目录重建（兜底上次崩溃遗留），
     退出（含失败/中断/超时）时整目录删除，不留任何临时产物
  6. 跨平台单实现: 原 bash/ps1 双轨时代结束，Windows 直接 python test\\run_tests.py
测试程序风格约定: 退出码 0=全部通过，非 0=存在失败用例（[FAIL] 行输出）
"""
import argparse
import os
import sys
import time

from _runner_common import (
    TEST_DIR,
    TmpRootGuard,
    append_summary,
    make_log_root,
    print_fail_detail,
    print_target,
    resolve_target,
    run_item,
    setup_stdio,
)

# 测试清单：按模块分组、快->慢，stress 类压尾（项带模块子目录前缀，test/<模块>/<名>.py；
# 新增测试在此登记；模块轮测试追加对应模块分组与条目）
# 当前登记总数: 29 项（总数自检守卫：声明与清单漂移即报错退出，作为登记数漂移的结构性防御）
TESTS = [
    # YomkMsg 模块（标准工具层 + 标准内置集）
    "yomk_msg/TestYomkMsg",
    # YomkServer 模块（基础服务框架）
    "yomk_server/TestYomkUmbrella",
    "yomk_server/TestYomkExportSurface",
    "yomk_server/TestYomkPkg",
    "yomk_server/TestYomkService",
    "yomk_server/TestYomkServer",
    "yomk_server/TestYomkAPINotInit",
    "yomk_server/TestYomkAPILifecycle",
    "yomk_server/TestYomkBoot",
    "yomk_server/TestYomkShutdownSeq",
    "yomk_server/TestYomkWeakFunc",
    "yomk_server/TestYomkConcurrency",
    "yomk_server/TestYomkIntegration",
    # YomkContext 模块
    "yomk_context/TestYomkContextCRUD",
    "yomk_context/TestYomkContextCheckerMonitor",
    "yomk_context/TestYomkContextLifecycle",
    "yomk_context/TestYomkContextConcurrency",
    # YomkFunctionPool 模块
    "yomk_function_pool/TestYomkFunctionPoolLifecycle",
    "yomk_function_pool/TestYomkFunctionPoolConcurrency",
    "yomk_function_pool/TestYomkFunctionPoolStress",
    # YomkServerInfo 模块
    "yomk_server_info/TestYomkServerInfoLifecycle",
    # YomkEventLoop 模块
    "yomk_event_loop/TestYomkEventLoopLifecycle",
    "yomk_event_loop/TestYomkEventLoopConcurrency",
    "yomk_event_loop/TestYomkEventLoopStress",
    # YomkLogger 模块
    "yomk_logger/TestYomkLoggerDirect",
    "yomk_logger/TestYomkLoggerLoc",
    "yomk_logger/TestYomkLoggerLifecycle",
    "yomk_logger/TestYomkLoggerConcurrency",
    "yomk_logger/TestYomkLoggerStress",
]
DECLARED_TEST_COUNT = 29


def parse_args():
    parser = argparse.ArgumentParser(
        prog="run_tests.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument("--full", action="store_true",
                        help="完整规模（测试内部默认，10 万级投递）")
    parser.add_argument("--prefix", metavar="DIR",
                        default="", help="显式测试指定产物目录（site 目录）")
    parser.add_argument("--timeout", type=int, default=None,
                        metavar="N", help="单测试超时秒数（默认 300，--full 默认 900）")
    return parser.parse_args()


def main() -> int:
    setup_stdio()
    args = parse_args()
    timeout = args.timeout if args.timeout is not None else (
        900 if args.full else 300)

    # 确定测试对象（环境或 --prefix 产物，双模式统一口径）
    site_dir, desc, origin = resolve_target(args.prefix)
    print_target(site_dir, desc, origin)

    # 总数自检守卫
    if len(TESTS) != DECLARED_TEST_COUNT:
        print(
            f"错误: TESTS 登记数 {len(TESTS)} 与声明总数 {DECLARED_TEST_COUNT} 不一致，"
            f"登记新测试时须同步更新本文件声明",
            file=sys.stderr,
        )
        return 1
    # 文件存在门禁
    missing = [t for t in TESTS if not (TEST_DIR / f"{t}.py").is_file()]
    if missing:
        print(f"错误: {TEST_DIR} 缺少以下测试文件（共 {len(missing)} 个）:", file=sys.stderr)
        for t in missing:
            print(f"   - {t}.py", file=sys.stderr)
        return 1

    # 压测规模
    if args.full:
        os.environ.pop("YOMK_TEST_STRESS_SCALE", None)
        print(f"-- 模式: 完整规模（--full），单测试超时 {timeout}s")
    else:
        os.environ["YOMK_TEST_STRESS_SCALE"] = "10000"
        print(
            f"-- 模式: 快速（YOMK_TEST_STRESS_SCALE=10000，--full 可切完整规模），"
            f"单测试超时 {timeout}s"
        )

    # 日志根保持在脚本目录（test/）下
    log_root = make_log_root()
    summary = log_root / "summary.log"
    append_summary(
        summary, f"[MODE] prefix={args.prefix} scale={os.environ.get('YOMK_TEST_STRESS_SCALE', 'full')}"
    )

    print(f"-- 包根（测试对象）: {site_dir}")
    print(f"-- 日志目录:   {log_root}")
    print(f"-- 测试总数:   {len(TESTS)}")
    print()

    total = len(TESTS)
    start_ts = time.monotonic()
    # 测试临时根: 启动整目录重建、退出整目录删除（YOMK_TEST_TMP_ROOT 注入契约不变）
    guard = TmpRootGuard(TEST_DIR / "test_logs" / "tmp")
    try:
        for idx, t in enumerate(TESTS, 1):
            # 显示名/日志名取纯测试名，路径按模块前缀定位
            name = t.rsplit("/", 1)[-1]
            log = log_root / f"{name}.log"
            workdir = guard.new_workdir()
            print(f"[{idx:2d}/{total:2d}] {name:<32s} ", end="", flush=True)
            t0 = time.monotonic()
            # stdin 喂入换行：兼容演示型测试中的 input() 人工暂停交互（无人值守时自动继续）
            rc, reason = run_item(
                [sys.executable, str(TEST_DIR / f"{t}.py")],
                cwd=workdir,
                timeout=timeout,
                log_path=log,
                stdin_data="\n\n",
            )
            elapsed = int(time.monotonic() - t0)
            guard.cleanup_workdir()
            if rc == 0:
                print(f"PASS ({elapsed}s)")
                append_summary(summary, f"[PASS] {name:<32s} {elapsed}s")
            else:
                print(f"FAIL ({reason}, {elapsed}s)")
                append_summary(summary, f"[FAIL] {name:<32s} {reason}")
                print_fail_detail(f"测试 {t}", reason, log)
                return 1
    finally:
        guard.cleanup_all()

    total_elapsed = int(time.monotonic() - start_ts)
    append_summary(summary, f"YomkServerPy 全量测试通过: {total}/{total}")
    print()
    print("===========================================")
    print(f" YomkServerPy 全量测试通过: {total}/{total}")
    print(f" 总耗时: {total_elapsed}s")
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
