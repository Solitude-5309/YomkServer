"""
TestYomkFunctionPoolStress.py —— YomkFunctionPool 压力测试（5 节 17 断言 + 7 [BASELINE]）

节结构（S1 单线程 install/call 热路径/uninstall 吞吐 /
S2 多线程并发 call 吞吐 / S3 全生命周期 churn 四相守恒 / S4 超大函数名压力 /
S5 API 端到端混合负载五相守恒）。

实现口径：
- 全部经 fn_pool() 域六终结动作访问（覆盖 invoke 路由链）
- 跨线程计数用 list.append（GIL 原子，len() 读数）
- 计时用 time.perf_counter()
- 吞吐仅以 [BASELINE] 行记录 ops/s，不断言 timing，仅断言守恒与正确性
- 规模经 YOMK_TEST_STRESS_SCALE 环境变量参数化（缺省 100000，clamp 下限 1000），
  与 run_tests.py 快速 模式（10000）/--full（缺省 10 万级）三档惯例一致
"""

import os
import sys
import threading
import time

from yomk.msgs.server import ResStatus, Response
from yomk.server import server as server_api
from yomk.fn_pool import fn_pool

PASS = 0
FAIL = 0


def check(cond, name):
    """断言计数：[ OK ] / [FAIL] 行形态与全库测试一致。"""
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[ OK ] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}")


def stress_scale():
    """YOMK_TEST_STRESS_SCALE 参数化（缺省 100000，clamp 下限 1000）。"""
    env = os.environ.get("YOMK_TEST_STRESS_SCALE")
    n = int(env) if env else 100000
    return n if n >= 1000 else 1000


def record_baseline(section, ops, elapsed_ms):
    """[BASELINE] 吞吐记录（不断言 timing，环境相关）。"""
    ops_per_sec = (ops / (elapsed_ms / 1000.0)) if elapsed_ms > 0.0 else 0.0
    print(
        f"[BASELINE] {section}: {ops_per_sec:.0f} ops/s ({ops} ops in {elapsed_ms:.1f} ms)")

# ============================================================================
# 测试用函数
# ============================================================================


def stress_noop_func(msg):
    return Response(ResStatus.Succeeded, "ok")


s2_exec = []  # 跨线程计数用 list.append（GIL 原子）


def stress_count_func(msg):
    s2_exec.append(1)
    return Response(ResStatus.Succeeded, "ok")


def make_name(prefix, index):
    """生成唯一函数名（前缀 + 序号）。"""
    return f"{prefix}{index}"


def main():
    global PASS, FAIL
    print("=== TestYomkFunctionPoolStress ===")

    n = stress_scale()
    print(f"[CONFIG] YOMK_TEST_STRESS_SCALE = {n}")

    server_api().async_thread(1).init()
    server = server_api().instance()
    check(server is not None, "init(1) 返回 server 实例")

    # ========================================================================
    # S1: 单线程 install/call/uninstall 吞吐
    # ========================================================================
    print("\n--- S1: 单线程 install/call/uninstall 吞吐 ---")

    # Phase A: install N unique names
    reg_ok = 0
    t0 = time.perf_counter()
    for i in range(n):
        resp = fn_pool().fn_name(make_name("s1_func_", i)).fn(stress_noop_func).install()
        if resp == ResStatus.Succeeded:
            reg_ok += 1
    t1 = time.perf_counter()
    reg_ms = (t1 - t0) * 1000.0
    record_baseline("S1_install", n, reg_ms)

    check(reg_ok == n, f"S1: install 守恒 {reg_ok}/{n}")

    # Phase B: call one pre-installed hot function N times
    call_ok = 0
    t2 = time.perf_counter()
    for _ in range(n):
        resp = fn_pool().fn_name("s1_func_0").call()
        if resp.status == ResStatus.Succeeded:
            call_ok += 1
    t3 = time.perf_counter()
    call_ms = (t3 - t2) * 1000.0
    record_baseline("S1_call_hotpath", n, call_ms)

    check(call_ok == n, f"S1: call 热路径守恒 {call_ok}/{n}")

    # Phase C: uninstall N unique names
    unreg_ok = 0
    t4 = time.perf_counter()
    for i in range(n):
        resp = fn_pool().fn_name(make_name("s1_func_", i)).uninstall()
        if resp == ResStatus.Succeeded:
            unreg_ok += 1
    t5 = time.perf_counter()
    unreg_ms = (t5 - t4) * 1000.0
    record_baseline("S1_uninstall", n, unreg_ms)

    check(unreg_ok == n, f"S1: uninstall 守恒 {unreg_ok}/{n}")

    # ========================================================================
    # S2: 多线程并发 call 吞吐
    # ========================================================================
    print("\n--- S2: 多线程并发 call 吞吐 ---")

    k_threads = 8
    per_thread = n // k_threads
    total_calls = per_thread * k_threads

    del s2_exec[:]
    fn_pool().fn_name("s2_hot").fn(stress_count_func).install()

    workers = []
    t0 = time.perf_counter()
    for _ in range(k_threads):
        def worker():
            for _ in range(per_thread):
                fn_pool().fn_name("s2_hot").call()
        t = threading.Thread(target=worker)
        workers.append(t)
        t.start()
    for t in workers:
        t.join()
    t1 = time.perf_counter()
    elapsed = (t1 - t0) * 1000.0
    record_baseline("S2_concurrent_call", total_calls, elapsed)

    check(len(s2_exec) == total_calls,
          f"S2: 并发 call 守恒 {len(s2_exec)}/{total_calls}")

    fn_pool().fn_name("s2_hot").uninstall()

    # ========================================================================
    # S3: 全生命周期 churn（install→call→uninstall→call(Failed) x N）
    # ========================================================================
    print("\n--- S3: 全生命周期 churn ---")

    reg_ok = 0
    call_ok = 0
    unreg_ok = 0
    post_no = 0

    t0 = time.perf_counter()
    for i in range(n):
        name = make_name("s3_churn_", i)
        if fn_pool().fn_name(name).fn(stress_noop_func).install() == ResStatus.Succeeded:
            reg_ok += 1
        if fn_pool().fn_name(name).call().status == ResStatus.Succeeded:
            call_ok += 1
        if fn_pool().fn_name(name).uninstall() == ResStatus.Succeeded:
            unreg_ok += 1
        if fn_pool().fn_name(name).call().status == ResStatus.Failed:
            post_no += 1
    t1 = time.perf_counter()
    elapsed = (t1 - t0) * 1000.0
    record_baseline("S3_churn_4ops", n * 4, elapsed)

    check(reg_ok == n, f"S3: churn install 守恒 {reg_ok}/{n}")
    check(call_ok == n, f"S3: churn call 守恒 {call_ok}/{n}")
    check(unreg_ok == n, f"S3: churn uninstall 守恒 {unreg_ok}/{n}")
    check(post_no == n, f"S3: churn post-uninstall Failed 守恒 {post_no}/{n}")

    # ========================================================================
    # S4: 超大函数名压力（65536 字节）
    # ========================================================================
    print("\n--- S4: 超大函数名压力 ---")

    rounds = n // 100  # 降低轮次避免内存压力
    big_name = "X" * 65536

    reg_ok = 0
    call_ok = 0
    unreg_ok = 0

    t0 = time.perf_counter()
    for _ in range(rounds):
        if fn_pool().fn_name(big_name).fn(stress_noop_func).install() == ResStatus.Succeeded:
            reg_ok += 1
        if fn_pool().fn_name(big_name).call().status == ResStatus.Succeeded:
            call_ok += 1
        if fn_pool().fn_name(big_name).uninstall() == ResStatus.Succeeded:
            unreg_ok += 1
    t1 = time.perf_counter()
    elapsed = (t1 - t0) * 1000.0
    record_baseline("S4_bigname_3ops", rounds * 3, elapsed)

    check(reg_ok == rounds, f"S4: 大名 install 守恒 {reg_ok}/{rounds}")
    check(call_ok == rounds, f"S4: 大名 call 守恒 {call_ok}/{rounds}")
    check(unreg_ok == rounds, f"S4: 大名 uninstall 守恒 {unreg_ok}/{rounds}")

    # 最终确认已清理
    r = fn_pool().fn_name(big_name).call()
    check(r.status == ResStatus.Failed, "S4: 大名最终已注销（Failed）")

    # ========================================================================
    # S5: API 端到端混合负载
    # ========================================================================
    print("\n--- S5: API 端到端混合负载 ---")

    k_group_size = 10
    groups = n // k_group_size

    reg_ok = 0
    call_ok = 0
    info_names_ok = 0
    info_all_ok = 0
    unreg_ok = 0

    t0 = time.perf_counter()
    for g in range(groups):
        # install 10
        for k in range(k_group_size):
            resp = fn_pool().fn_name(make_name("s5_mix_", g * k_group_size + k)
                                     ).fn(stress_noop_func).install()
            if resp == ResStatus.Succeeded:
                reg_ok += 1
        # call 10
        for k in range(k_group_size):
            resp = fn_pool().fn_name(make_name("s5_mix_", g * k_group_size + k)).call()
            if resp.status == ResStatus.Succeeded:
                call_ok += 1
        # introspect
        if fn_pool().fn_names().status == ResStatus.Succeeded:
            info_names_ok += 1
        if fn_pool().all().status == ResStatus.Succeeded:
            info_all_ok += 1
        # uninstall 10
        for k in range(k_group_size):
            resp = fn_pool().fn_name(make_name("s5_mix_", g * k_group_size + k)).uninstall()
            if resp == ResStatus.Succeeded:
                unreg_ok += 1
    t1 = time.perf_counter()
    elapsed = (t1 - t0) * 1000.0
    # 每组 10+10+1+1+10 = 32 ops
    record_baseline("S5_mixed_32ops_per_group", groups * 32, elapsed)

    expected_per_type = groups * k_group_size
    check(reg_ok == expected_per_type,
          f"S5: 混合 install 守恒 {reg_ok}/{expected_per_type}")
    check(call_ok == expected_per_type,
          f"S5: 混合 call 守恒 {call_ok}/{expected_per_type}")
    check(info_names_ok == groups,
          f"S5: INFO_NAMES 守恒 {info_names_ok}/{groups}")
    check(info_all_ok == groups,
          f"S5: INFO_ALL 守恒 {info_all_ok}/{groups}")
    check(unreg_ok == expected_per_type,
          f"S5: 混合 uninstall 守恒 {unreg_ok}/{expected_per_type}")

    print(f"\n=== Result: {PASS}/{PASS + FAIL} passed, {FAIL} failed ===")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
