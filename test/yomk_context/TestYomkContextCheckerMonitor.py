"""
TestYomkContextCheckerMonitor.py —— YomkContext checker 与 monitor（同步/异步）白盒测试（Context 模块 MC2）

覆盖内容：
1. set_checker 边界：空 key、None checkFunc、不存在 key、正常设置
2. enable_checker/disable_checker 开关语义
3. checker accept/reject：accept 放行、reject 拦截且 value 不变
4. 空 checker 守卫（对应前置修复）：全局开启 checker 后对未设 checker 的 key set 视为 accept，不崩溃
5. checker 关闭后不生效
6. set_monitor 边界：空 key、None func、不存在 key、正常设置
7. enable_monitor/disable_monitor 开关语义
8. 同步 monitor 触发（拿到最新数据）、关闭后不触发
9. 同步 monitor 异常吞掉（异常后后续 monitor 继续执行）
10. 多同步 monitor 按注册顺序触发
11. 异步 monitor 触发与顺序（单线程池保序）
12. 并发 set 异步保序：锁内入队 ⇒ 末条异步通知收敛到最终值（C1 回归）+ 每线程子序列严格递增（python 附加强化）
13. 异步 monitor 排空（deinit）：shutdown 前排空全部异步任务

语言机制说明（非功能缺口）：
- "抛非 Exception 类型"病态变体不构造：python 服务端以 except Exception 兜底
  （覆盖 python 惯例全部异常类型）；
  KeyboardInterrupt/SystemExit 等
  BaseException 按 python 惯例不被 except Exception 捕获（有意设计：
  保持 Ctrl-C 中断语义）
- 异步 monitor 经门面
  context_set_monitor(key, func, enable_async=True) 设置（门面把用户回调
  投递到异步位、同步位以 no-op 占位，见 ctx().key(...).monitor_fn(...).apply()）

风格：纯 main() + 失败计数，退出码非 0 表示存在失败用例（零第三方依赖）
全程使用门面单例拉起内置 /YomkContext；异步排空用例置于末尾并调用 shutdown
（python 门面 shutdown 后 g_server 置 None、init 不再重建）；
服务删除后重新注册/池重建归 MC3
"""

import sys
import time

from yomk.msgs.server import ResStatus
from yomk.msgs.ctx import CheckStatus, ContextOpts, ContextChecker, ContextMonitor
from yomk.msgs.std_msg import String
from yomk.server import server
from yomk.ctx import ctx


g_failed = 0


def check(cond, msg):
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1


def wait_for_count(bucket, target, timeout_s):
    # 10ms 步进轮询等待计数达到 target
    for _ in range(int(timeout_s / 0.01)):
        if len(bucket) >= target:
            return True
        time.sleep(0.01)
    return len(bucket) >= target


# ---- 文件级观测变量（每节首重置；计数用 list.append 原子承载，读取用 len） ----
g_checker_calls = []       # checker 被调用计数
g_sync_monitor_calls = []  # 同步 monitor 被调用计数
g_throw_a_calls = []       # 抛 RuntimeError 的 monitor 调用计数
g_throw_b_calls = []       # 抛自定义异常的 monitor 调用计数
g_async_calls = []         # 异步 monitor（顺序/并发用例）调用计数
g_drain_calls = []         # 异步 monitor（排空用例）调用计数
g_last_sync_value = [""]   # 最近一次同步 monitor 看到的 value（单元素容器）
g_order = []               # 多同步 monitor 触发顺序（单次 set 内串行 append）
g_async_order = []         # 异步 monitor 到达顺序（单线程池 worker 内 append，序即执行序）


def reset_globals():
    g_checker_calls.clear()
    g_sync_monitor_calls.clear()
    g_throw_a_calls.clear()
    g_throw_b_calls.clear()
    g_async_calls.clear()
    g_drain_calls.clear()
    g_last_sync_value[0] = ""
    g_order.clear()
    g_async_order.clear()


def raw_ctx(endpoint, msg):
    # 写路径链式终结收敛为 ResStatus（无 msg）；契约消息断言经 server 域
    # url/msg/request 裸链直取 Response（端点行为与链式终结一致）
    return server().url("/YomkContext/" + endpoint).msg(msg).request()


def _accept(c): return CheckStatus.eAccept
def _noop(c): return None


def main():

    reset_globals()

    server().async_thread(1).init()
    srv = server().instance()
    check(srv is not None, "init 返回非空服务器")

    # ============ Section 1: set_checker 边界 ============
    resp = ctx().key("ck_key").value(String("init")).create()
    check(resp == ResStatus.Succeeded, "创建 ck_key 成功")

    resp = raw_ctx("set_checker", ContextChecker("", _accept, "main"))
    check(resp.status == ResStatus.Invalid, "set_checker 空 key 返回 Invalid")
    check(resp.msg == "set checker key is empty", "set_checker 空 key 消息一致")

    resp = raw_ctx("set_checker", ContextChecker("ck_key", None, "main"))
    check(resp.status == ResStatus.Invalid,
          "set_checker None checkFunc 返回 Invalid")
    check(resp.msg == "set checker key 'ck_key' failed: checkFunc is empty",
          "set_checker None checkFunc 消息一致")

    resp = raw_ctx("set_checker", ContextChecker(
        "no_such_key", _accept, "main"))
    check(resp.status == ResStatus.Failed, "set_checker 不存在 key 返回 Failed")
    check(resp.msg == "context key 'no_such_key' does not exist",
          "set_checker 不存在 key 消息一致")

    resp = raw_ctx("set_checker", ContextChecker("ck_key", _accept, "main"))
    check(resp.status == ResStatus.Succeeded, "set_checker 正常设置返回 Succeeded")
    check(resp.msg == "set checker success", "set_checker 成功消息一致")

    # ============ Section 2: checker 开关 ============
    resp = raw_ctx("enable_checker", String("main"))
    check(resp.status == ResStatus.Succeeded, "enable_checker 返回 Succeeded")
    check(resp.msg == "enable checker success", "enable_checker 消息一致")

    resp = raw_ctx("disable_checker", String("main"))
    check(resp.status == ResStatus.Succeeded, "disable_checker 返回 Succeeded")
    check(resp.msg == "disable checker success", "disable_checker 消息一致")

    # ============ Section 3: checker accept/reject ============
    # accept-checker，全局开启
    ctx().key("ck_key").checker_fn(lambda c: (
        g_checker_calls.append(1), CheckStatus.eAccept)[1]).apply()
    ctx().checker().enable()

    g_checker_calls.clear()
    resp = ctx().key("ck_key").value(String("accepted")).set()
    check(resp == ResStatus.Succeeded, "accept-checker 下 set 返回 Succeeded")
    check(len(g_checker_calls) == 1, "accept-checker 被调用 1 次")

    # reject-checker 覆盖
    ctx().key("ck_key").checker_fn(lambda c: (
        g_checker_calls.append(1), CheckStatus.eReject)[1]).apply()
    g_checker_calls.clear()
    resp = raw_ctx("set", ContextOpts("ck_key", String("rejected"), "main"))
    check(resp.status == ResStatus.Failed, "reject-checker 下 set 返回 Failed")
    check(resp.msg == "set context key 'ck_key' rejected by checker",
          "reject-checker 消息一致")
    check(len(g_checker_calls) == 1, "reject-checker 被调用 1 次")

    # value 未变（仍为 accepted）
    check(ctx().key("ck_key").msg(String).with_default(String("default")).get().value == "accepted",
          "reject 后 value 保持不变")

    # ============ Section 4: 空 checker 守卫（对应前置修复）============
    # checker 仍全局开启；ck_nochecker 从未设置 checker
    resp = ctx().key("ck_nochecker").value(String("v0")).create()
    check(resp == ResStatus.Succeeded, "创建 ck_nochecker 成功")

    resp = ctx().key("ck_nochecker").value(String("v1")).set()
    check(resp == ResStatus.Succeeded,
          "全局开启 checker 但未设 checker 的 key set 视为 accept（不崩溃）")

    check(ctx().key("ck_nochecker").msg(String).with_default(String("default")).get().value == "v1",
          "空 checker 守卫下 value 正常更新")

    # ============ Section 5: checker 关闭后不生效 ============
    ctx().checker().disable()
    # ck_key 当前为 reject-checker，但 checker 已关闭，set 应成功
    resp = ctx().key("ck_key").value(String("after_off")).set()
    check(resp == ResStatus.Succeeded,
          "checker 关闭后 reject-checker 不生效，set 成功")

    check(ctx().key("ck_key").msg(String).with_default(String("default")).get().value == "after_off",
          "checker 关闭后 value 更新成功")

    # ============ Section 6: set_monitor 边界 ============
    resp = ctx().key("mon_bound").value(String("m0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_bound 成功")

    resp = raw_ctx("set_monitor", ContextMonitor("", _noop, False, "main"))
    check(resp.status == ResStatus.Invalid, "set_monitor 空 key 返回 Invalid")
    check(resp.msg == "set monitor key is empty", "set_monitor 空 key 消息一致")

    resp = raw_ctx("set_monitor", ContextMonitor(
        "mon_bound", None, False, "main"))
    check(resp.status == ResStatus.Invalid, "set_monitor None func 返回 Invalid")
    check(resp.msg == "set monitor key 'mon_bound' failed: monitor function is empty",
          "set_monitor None func 消息一致")

    resp = raw_ctx("set_monitor", ContextMonitor(
        "no_such_key", _noop, False, "main"))
    check(resp.status == ResStatus.Failed, "set_monitor 不存在 key 返回 Failed")
    check(resp.msg == "context key 'no_such_key' does not exist",
          "set_monitor 不存在 key 消息一致")

    resp = raw_ctx("set_monitor", ContextMonitor(
        "mon_bound", _noop, False, "main"))
    check(resp.status == ResStatus.Succeeded, "set_monitor 正常设置返回 Succeeded")
    check(resp.msg == "set context monitor success", "set_monitor 成功消息一致")

    # ============ Section 7: monitor 开关 ============
    resp = raw_ctx("enable_monitor", String("main"))
    check(resp.status == ResStatus.Succeeded, "enable_monitor 返回 Succeeded")
    check(resp.msg == "enable monitor success", "enable_monitor 消息一致")

    resp = raw_ctx("disable_monitor", String("main"))
    check(resp.status == ResStatus.Succeeded, "disable_monitor 返回 Succeeded")
    check(resp.msg == "disable monitor success", "disable_monitor 消息一致")

    # ============ Section 8: 同步 monitor 触发 ============
    resp = ctx().key("mon_sync").value(String("s0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_sync 成功")

    def on_sync(ctx_obj):
        g_sync_monitor_calls.append(1)
        g_last_sync_value[0] = ctx_obj.value.value

    ctx().key("mon_sync").monitor_fn(on_sync).apply()

    ctx().monitor().enable()
    g_sync_monitor_calls.clear()
    g_last_sync_value[0] = ""

    resp = ctx().key("mon_sync").value(String("s1")).set()
    check(resp == ResStatus.Succeeded, "开启 monitor 后 set 返回 Succeeded")
    check(len(g_sync_monitor_calls) == 1, "同步 monitor 被调用 1 次")
    check(g_last_sync_value[0] == "s1", "同步 monitor 拿到最新 value s1")

    ctx().monitor().disable()
    g_sync_monitor_calls.clear()
    resp = ctx().key("mon_sync").value(String("s2")).set()
    check(resp == ResStatus.Succeeded, "关闭 monitor 后 set 仍返回 Succeeded")
    check(len(g_sync_monitor_calls) == 0, "关闭 monitor 后同步 monitor 不触发")

    # ============ Section 9: 同步 monitor 异常吞掉 ============
    # （非 Exception 变体说明见文件头）
    ctx().monitor().enable()
    resp = ctx().key("mon_throw").value(String("t0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_throw 成功")

    # monitor A：抛 RuntimeError
    ctx().key("mon_throw").monitor_fn(lambda c: (g_throw_a_calls.append(1),
                                                 (_ for _ in ()).throw(RuntimeError("sync monitor exception")))[0]).apply()
    # monitor B：抛自定义 Exception 子类
    ctx().key("mon_throw").monitor_fn(lambda c: (g_throw_b_calls.append(1),
                                                 (_ for _ in ()).throw(ValueError("sync monitor custom exception")))[0]).apply()
    # monitor C：正常，验证异常不影响后续 monitor
    ctx().key("mon_throw").monitor_fn(lambda c: g_sync_monitor_calls.append(1)).apply()

    g_throw_a_calls.clear()
    g_throw_b_calls.clear()
    g_sync_monitor_calls.clear()

    resp = ctx().key("mon_throw").value(String("t1")).set()
    check(resp == ResStatus.Succeeded, "同步 monitor 抛异常被吞掉，set 仍返回 Succeeded")
    check(len(g_throw_a_calls) == 1, "抛 RuntimeError 的 monitor 被调用")
    check(len(g_throw_b_calls) == 1, "抛自定义异常的 monitor 被调用")
    check(len(g_sync_monitor_calls) == 1, "异常 monitor 之后的正常 monitor 继续执行")
    ctx().monitor().disable()

    # ============ Section 10: 多同步 monitor 顺序 ============
    ctx().monitor().enable()
    resp = ctx().key("mon_multi").value(String("u0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_multi 成功")

    g_order.clear()
    ctx().key("mon_multi").monitor_fn(lambda c: g_order.append("1")).apply()
    ctx().key("mon_multi").monitor_fn(lambda c: g_order.append("2")).apply()
    ctx().key("mon_multi").monitor_fn(lambda c: g_order.append("3")).apply()

    resp = ctx().key("mon_multi").value(String("u1")).set()
    check(resp == ResStatus.Succeeded, "多 monitor set 返回 Succeeded")
    check(len(g_order) == 3, "3 个同步 monitor 全部触发")
    check(g_order == ["1", "2", "3"], "多同步 monitor 按注册顺序触发")
    ctx().monitor().disable()

    # ============ Section 11: 异步 monitor 触发与顺序 ============
    ctx().monitor().enable()
    resp = ctx().key("mon_async").value(String("a0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_async 成功")

    g_async_calls.clear()
    g_async_order.clear()

    def on_async(ctx_obj):
        g_async_order.append(ctx_obj.value.value)
        g_async_calls.append(1)

    ctx().key("mon_async").monitor_fn(on_async).queued(True).apply()

    ctx().key("mon_async").value(String("a1")).set()
    ctx().key("mon_async").value(String("a2")).set()
    ctx().key("mon_async").value(String("a3")).set()

    reached = wait_for_count(g_async_calls, 3, 2.0)
    check(reached, "异步 monitor 在等待窗口内全部触发（计数 == 3）")
    check(g_async_order == ["a1", "a2", "a3"],
          "异步 monitor 按 set 顺序到达（单线程池保序）")
    ctx().monitor().disable()

    # ============ Section 12: 并发 set 异步保序（末条收敛真值，C1 回归）============
    ctx().monitor().enable()
    resp = ctx().key("mon_conc").value(String("c_init")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_conc 成功")

    g_async_calls.clear()
    g_async_order.clear()

    def on_async_conc(ctx_obj):
        g_async_order.append(ctx_obj.value.value)
        g_async_calls.append(1)

    ctx().key("mon_conc").monitor_fn(on_async_conc).queued(True).apply()

    # N 个线程并发 set（各值可辨识）；C1 下异步入队在写锁内完成 ⇒ 入队序=提交序，
    # 单线程 FIFO 池 ⇒ 末条异步通知 = 最后一次提交的值 = 最终 CONTEXT_GET 值；
    # 且每线程子序列严格递增（python 附加强化断言，锁内入队 + FIFO 的确定性推论）
    import threading

    k_threads = 8
    k_iters = 20
    workers = []

    def conc_worker(t):
        for i in range(k_iters):
            ctx().key("mon_conc").value(String(f"t{t}_i{i}")).set()

    for t in range(k_threads):
        workers.append(threading.Thread(target=conc_worker, args=(t,)))
    for w in workers:
        w.start()
    for w in workers:
        w.join()

    k_total = k_threads * k_iters
    reached = wait_for_count(g_async_calls, k_total, 15.0)
    check(reached, "并发 set 后异步 monitor 在等待窗口内全部触发（计数 == 总提交数）")

    # 所有写线程已 join，终值稳定
    final_val = ctx().key("mon_conc").msg(
        String).with_default(String("default")).get()
    check(final_val.value != "default" and final_val.value != "", "读取 mon_conc 终值成功")

    check(len(g_async_order) == k_total, "异步顺序记录条数 == 总提交数")
    check(len(g_async_order) > 0 and g_async_order[-1] == final_val.value,
          "并发 set 下异步末条 == 最终值（锁内入队 ⇒ 末条收敛真值）")

    # 每线程子序列严格递增且恰好完整（确定性断言：入队序=提交序 + 单线程 FIFO）
    per_thread = {t: [] for t in range(k_threads)}
    for v in g_async_order:
        body = v.split("_")
        per_thread[int(body[0][1:])].append(int(body[1][1:]))
    seq_ok = all(per_thread[t] == list(range(k_iters))
                 for t in range(k_threads))
    check(seq_ok, "每线程子序列严格递增且完整（入队序=提交序 + 单线程 FIFO）")
    ctx().monitor().disable()

    # ============ 只读快照（对齐 main clone 快照契约）============
    print("===== 只读快照：checker/monitor 收入库快照，与调用方句柄隔离 =====")

    snap_handle = String("snap1")
    resp = ctx().key("snap_key").value(snap_handle).create()
    check(resp == ResStatus.Succeeded, "RS.1 创建 snap_key 成功")

    seen = {}
    resp = ctx().key("snap_key").checker_fn(
        lambda c: (seen.__setitem__("checker", c.value), CheckStatus.eAccept)[1]).apply()
    check(resp == ResStatus.Succeeded, "RS.2 注册 checker 成功")
    resp = ctx().key("snap_key").monitor_fn(
        lambda c: seen.__setitem__("monitor", c.value)).apply()
    check(resp == ResStatus.Succeeded, "RS.3 注册 monitor 成功")
    ctx().group().checker().enable()
    ctx().group().monitor().enable()

    snap_handle.value = "DIRTY-BEFORE-SUBMIT"   # 提交前改句柄
    set_resp = ctx().key("snap_key").value(String("snap2")).set()
    check(set_resp == ResStatus.Succeeded, "RS.4 set snap_key 成功")

    check("checker" in seen and seen["checker"].value == "snap2",
          "RS.5 checker 收到入库快照 snap2（非被污染句柄）")
    check("monitor" in seen and seen["monitor"] is seen["checker"],
          "RS.6 monitor 收到与 checker 同一入库快照")

    snap_handle.value = "DIRTY-AFTER-SUBMIT"
    got = ctx().key("snap_key").msg(String).get()
    check(got.value == "snap2" and got is seen["checker"],
          "RS.7 set 后改写句柄不影响存储；get 返回 == 入库快照（零拷贝同一对象）")

    # 旧快照冻结：二次 set 后先前快照仍为旧内容
    ctx().key("snap_key").value(String("snap3")).set()
    frozen = got
    check(frozen.value == "snap2" and frozen is not ctx().key("snap_key").msg(String).get(),
          "RS.8 二次 set 后旧快照冻结（内容仍 snap2，整体替换非原地改）")

    check(ctx().key("snap_key").destroy() ==
          ResStatus.Succeeded, "RS.9 清理 snap_key")

    # ============ Section 13: 异步 monitor 排空（deinit），末尾调用 shutdown ============
    ctx().monitor().enable()
    resp = ctx().key("mon_drain").value(String("d0")).create()
    check(resp == ResStatus.Succeeded, "创建 mon_drain 成功")

    g_drain_calls.clear()
    ctx().key("mon_drain").monitor_fn(
        lambda c: g_drain_calls.append(1)).queued(True).apply()

    n = 50
    for i in range(n):
        ctx().key("mon_drain").value(String(f"d{i}")).set()

    # 立即 shutdown，触发 ContextOpts deinit 排空 monitor 池
    server().shutdown()

    # shutdown 返回后排空已完成，计数应等于投递次数
    check(len(g_drain_calls) == n,
          "shutdown 排空后异步 monitor 计数 == 投递次数（无迟到、无丢失）")

    print(("ALL PASSED" if g_failed == 0 else "SOME FAILED")
          + f" ({g_failed} failed)")
    return 0 if g_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
