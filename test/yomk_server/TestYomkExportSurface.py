#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TestYomkExportSurface.py —— 新包按域导出面快照守卫（L12 起）

背景：
    yomk/ 下各域子包各自定型导出面（各 __init__.py 的 __all__）。
    后续搬移/重导出若漏导出或多导出，运行期测试未必覆盖，
    故在此冻结各域 __all__ 快照。

口径：
    - 快照 = 各域包的 sorted(__all__)（含 __version__ 与域入口函数）；
    - 缺失（missing）与新增（added）分别断言，便于定向排障；
    - 附加断言：__all__ 中每个名字均可 getattr 解析（无悬空导出），
      且各域 __version__ 为构建期注入（非源码树 "unknown"）；
    - 新增导出属有意变更时，须同步更新 EXPECTED 清单。

风格：纯 main() + 失败计数，返回非 0 表示存在失败用例。
"""

import importlib
import sys

import yomk
import yomk.msgs

g_failed = 0

DOMAINS = ["server", "boot", "ctx", "fn_pool", "event_loop", "log", "srv_info",
           "url.fn_pool", "url.log", "url.srv_info", "url.ctx", "url.event_loop"]

# 域名 → __all__ 快照（与各域 src/yomk/<域>/__init__.py 定型清单一致；
# 公开面对齐 C++ 口径：仅域入口 + builder + payload + YomkService 基类，
# 服务类/内部类不导出，__version__ 保留）
EXPECTED = {
    "server": [
        "__version__",
        "server", "ServerBuilder", "AsyncRequestBuilder",
        "YomkServer", "YomkService",
    ],
    "boot": [
        "__version__",
        "YomkBoot",
    ],
    "ctx": [
        "__version__",
        "ctx", "ContextBuilder", "ContextValueBuilder", "GroupSwitch",
    ],
    "fn_pool": [
        "__version__",
        "fn_pool", "FnPoolBuilder",
    ],
    "event_loop": [
        "__version__",
        "event_loop", "EventLoopBuilder",
        "EventOpts",
    ],
    "log": [
        "__version__",
        "log", "log_mgr",
        "LogBuilder", "SinkLogBuilder", "ConsoleMgrBuilder", "FileMgrBuilder",
        "LocBuilder", "LogMgrBuilder",
    ],
    "srv_info": [
        "__version__",
        "srv_info", "SrvInfoBuilder",
    ],
    # url 常量池（yomk.url 命名空间 + 各域子包，与 msg 同构）：无 __version__（非版本化域），
    # 每域导出 URL 常量 + 与之一一对应的 *_DESC 内省描述常量
    "url.fn_pool": [
        "FP_ALL", "FP_CALL", "FP_ENTRY_INFO", "FP_INSTALL", "FP_NAMES",
        "FP_UNINSTALL",
        "FP_ALL_DESC", "FP_CALL_DESC", "FP_ENTRY_INFO_DESC", "FP_INSTALL_DESC",
        "FP_NAMES_DESC", "FP_UNINSTALL_DESC",
    ],
    "url.log": [
        "LOG_ALL", "LOG_CONSOLE_GLOBAL_STATE", "LOG_CONSOLE_LOG",
        "LOG_CREATE_FILE_LOGGER",
        "LOG_DISABLE_CONSOLE_LOG_BY_LEVEL", "LOG_DISABLE_FILE_LOG_BY_LEVEL",
        "LOG_ENABLE_CONSOLE_LOG_BY_LEVEL", "LOG_ENABLE_FILE_LOG_BY_LEVEL",
        "LOG_ENTRY_INFO", "LOG_FILE_GLOBAL_STATE", "LOG_FILE_LOG",
        "LOG_FLUSH_FILE_LOGGER", "LOG_LOGGERS", "LOG_REMOVE_FILE_LOGGER",
        "LOG_SET_CONSOLE_LOG_PROXY", "LOG_SET_FILE_LOG_PROXY",
        "LOG_ALL_DESC", "LOG_CONSOLE_GLOBAL_STATE_DESC", "LOG_CONSOLE_LOG_DESC",
        "LOG_CREATE_FILE_LOGGER_DESC",
        "LOG_DISABLE_CONSOLE_LOG_BY_LEVEL_DESC", "LOG_DISABLE_FILE_LOG_BY_LEVEL_DESC",
        "LOG_ENABLE_CONSOLE_LOG_BY_LEVEL_DESC", "LOG_ENABLE_FILE_LOG_BY_LEVEL_DESC",
        "LOG_ENTRY_INFO_DESC", "LOG_FILE_GLOBAL_STATE_DESC", "LOG_FILE_LOG_DESC",
        "LOG_FLUSH_FILE_LOGGER_DESC", "LOG_LOGGERS_DESC", "LOG_REMOVE_FILE_LOGGER_DESC",
        "LOG_SET_CONSOLE_LOG_PROXY_DESC", "LOG_SET_FILE_LOG_PROXY_DESC",
    ],
    "url.srv_info": [
        "SRV_ALL", "SRV_ENTRY_INFO", "SRV_FUNCTIONS", "SRV_SERVICES",
        "SRV_ALL_DESC", "SRV_ENTRY_INFO_DESC", "SRV_FUNCTIONS_DESC",
        "SRV_SERVICES_DESC",
    ],
    "url.ctx": [
        "CTX_ALL", "CTX_CREATE", "CTX_DESTROY", "CTX_DISABLE_CHECKER",
        "CTX_DISABLE_MONITOR", "CTX_ENABLE_CHECKER", "CTX_ENABLE_MONITOR",
        "CTX_ENTRY_INFO", "CTX_GET", "CTX_GROUPS", "CTX_KEYS", "CTX_SET",
        "CTX_SET_CHECKER", "CTX_SET_MONITOR",
        "CTX_ALL_DESC", "CTX_CREATE_DESC", "CTX_DESTROY_DESC",
        "CTX_DISABLE_CHECKER_DESC", "CTX_DISABLE_MONITOR_DESC",
        "CTX_ENABLE_CHECKER_DESC", "CTX_ENABLE_MONITOR_DESC",
        "CTX_ENTRY_INFO_DESC", "CTX_GET_DESC", "CTX_GROUPS_DESC",
        "CTX_KEYS_DESC", "CTX_SET_DESC", "CTX_SET_CHECKER_DESC",
        "CTX_SET_MONITOR_DESC",
    ],
    "url.event_loop": [
        "LOOP_ALL", "LOOP_DESTROY", "LOOP_ENTRY_INFO", "LOOP_LOOPS", "LOOP_POST",
        "LOOP_POST_WAIT", "LOOP_START", "LOOP_STOP",
        "LOOP_ALL_DESC", "LOOP_DESTROY_DESC", "LOOP_ENTRY_INFO_DESC",
        "LOOP_LOOPS_DESC", "LOOP_POST_DESC", "LOOP_POST_WAIT_DESC",
        "LOOP_START_DESC", "LOOP_STOP_DESC",
    ],
}


def check(cond, msg):
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1


def main():
    check(yomk.__file__ is None,
          "命名空间锚点: yomk 顶层无 __init__（__file__ is None）")
    # yomk.msgs 为标准工具层常规包：标准工具 + std 类顶层导出
    check(yomk.msgs.__file__ is not None,
          "命名空间锚点: yomk.msgs 层有 __init__（标准工具层顶层导出）")

    for domain in DOMAINS:
        mod = importlib.import_module(f"yomk.{domain}")
        actual = sorted(getattr(mod, "__all__", []))
        expected = sorted(EXPECTED[domain])

        missing = [n for n in expected if n not in actual]
        added = [n for n in actual if n not in expected]
        check(not missing, f"{domain}: 导出面无缺失（missing={missing}）")
        check(not added, f"{domain}: 导出面无新增（added={added}）")
        check(len(actual) == len(expected),
              f"{domain}: 导出面数量一致（expected={len(expected)}, "
              f"actual={len(actual)}）")

        dangling = [n for n in actual if not hasattr(mod, n)]
        check(not dangling, f"{domain}: __all__ 无悬空名字（dangling={dangling}）")

        # __version__ 为版本化域专属断言；url 常量池对齐 C++ 纯头文件命名空间，无版本
        if not domain.startswith("url."):
            ver = getattr(mod, "__version__", "unknown")
            check(ver != "unknown", f"{domain}: __version__ 构建期注入（={ver}）")

    print("ALL PASSED" if g_failed == 0 else "SOME FAILED")
    return g_failed


if __name__ == "__main__":
    sys.exit(main())
