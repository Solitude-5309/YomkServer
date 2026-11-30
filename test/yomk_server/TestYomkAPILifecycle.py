"""
TestYomkAPILifecycle.py —— YomkAPI init/shutdown 单例生命周期测试

覆盖内容：
1. 单例三承诺：二次 init(n) 返回同一实例（async_thread_count 仅首次生效）；
   shutdown 后守卫回归未初始化态；关闭后 init 再调返回 None 且补 WARN
   （不支持二次初始化，对齐 C++ "server already shut down, init ignored"）
2. 内置服务：init 拉起 /YomkContext /YomkFunctionPool /YomkEventLoop
3. API 层独有守卫（已初始化态，区别于服务器层守卫）：srv_ptr(None).add() 返回 -1、
   srv_name("").remove() 返回 -1
4. API 层增删往返：两参改名注册、删除、重复删除；已初始化时守卫放行至服务器层
   （不存在的服务名按服务器层契约返回 Failed）
5. 幂等：二次 shutdown 不崩溃；进程正常退出码 0 即证退出清理幂等

覆盖边界：
- 模块便捷 API 已初始化态行为不在本文件覆盖（Logger 便捷 API 的
  全量守卫在 TestYomkAPINotInit 中覆盖）

说明：本程序验证已初始化态与关闭后态，与 TestYomkAPINotInit（未初始化态）进程
隔离；门面单例状态进程级持久，shutdown 压轴执行

风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）
"""

import io
import sys
from contextlib import redirect_stdout

from yomk.msgs.server import ResStatus
from yomk.server import YomkService, server

g_failed = 0

def check(cond, msg):
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1

class DummySrv(YomkService):
    """最小演示服务：API 层增删往返与二次初始化守卫用例载体"""

    def __init__(self, server=None):
        super().__init__(server)

    def init(self):
        return 0

def name_in(names, name):
    return name in names

def main():
    print("===== 1. init 单例承诺 =====")
    server().async_thread(1).init()
    first = server().instance()
    check(first is not None, "首次 init(1) 返回非空单例")

    server().async_thread(4).init()
    second = server().instance()
    check(second is not None and second is first,
          "二次 init(4) 返回同一实例（async_thread_count 仅首次生效）")

    inst = server().instance()
    check(inst is first, "server_instance() 与 init 返回一致")

    print("===== 2. 内置服务拉起 =====")
    names = server().instance().service_names()
    check(name_in(names, "/YomkContext"), "内置服务 /YomkContext 已拉起")
    check(name_in(names, "/YomkFunctionPool"), "内置服务 /YomkFunctionPool 已拉起")
    check(name_in(names, "/YomkEventLoop"), "内置服务 /YomkEventLoop 已拉起")
    check(name_in(names, "/YomkLogger"), "内置服务 /YomkLogger 已拉起")
    check(name_in(names, "/YomkServerInfo"), "内置服务 /YomkServerInfo 已拉起")

    print("===== 3. API 层独有守卫（已初始化态） =====")
    check(server().srv_ptr(None).add() == -1,
          "add_service(None) 返回 -1（YomkService is null）")
    check(server().srv_name("").remove() == -1,
          "del_service(\"\") 返回 -1（service name is empty）")

    print("===== 4. API 层增删往返 =====")
    check(server().srv_ptr(DummySrv(server().instance())).srv_name("/ApiSrv").add() == 0,
          "add_service 两参形式改名注册成功")
    check(server().srv_name("/ApiSrv").remove() == 0, "del_service 已注册服务返回 0")
    check(server().srv_name("/ApiSrv").remove() == -1, "重复删除已删服务返回 -1")

    # 已初始化时守卫放行至服务器层：不存在的服务名按服务器层契约返回 Failed
    resp = server().url("/Nope/x").request()
    check(resp.status == ResStatus.Failed, "request 未知服务经守卫放行至服务器层返回 Failed")

    print("===== 5. shutdown 与关闭后守卫回归 =====")
    server().shutdown()
    check(server().instance() is None, "shutdown 后单例置空")

    server().shutdown()
    check(True, "二次 shutdown 幂等不崩溃")

    resp = server().url("/Any/func").request()
    check(resp.status == ResStatus.Invalid, "关闭后 request 守卫回归 Invalid")
    check(resp.msg == "YomkServer is not initialized", f"关闭后契约消息回归: {resp.msg}")
    check(server().srv(DummySrv).create() == -1, "关闭后 new_service 守卫回归 -1")

    buf = io.StringIO()
    with redirect_stdout(buf):
        server().init()
    check(server().instance() is None,
          "关闭后 init 再调不重建单例（once 已消耗，不支持二次初始化）")
    check("server already shut down, init ignored (re-init is not supported)" in buf.getvalue(),
          "关闭后 init 补 WARN 指出实际状态（幂等语义不变）")

    print(("ALL PASSED" if g_failed == 0 else "SOME FAILED") +
          f" ({g_failed} failed)")
    return 0 if g_failed == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
