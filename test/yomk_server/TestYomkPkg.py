#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TestYomkPkg.py
@brief 数据模型层独立测试

覆盖内容（3 个 Section）：
S3. Event / EventLoopOpts（start 配置消息类，闭环 4 定名 Opts）结构契约：
    默认构造字段、带参构造透传、handle() 有无 serviceFunc、m_eventId 初值
    （入队时由框架分配）、m_waitCallback 赋值执行、tag 透传
S4. Response 契约：默认构造（Invalid/空 msg/None data）、枚举值序
    （Invalid=-1/Succeeded=0/Failed=1）、双参构造、三参构造 data 透传
S5. 框架结构体默认值：Function/CallFunction/Context/
    ContextChecker/ContextMonitor/FuncInfo/LogFile/Log/ConsoleLogProxy
    默认构造与字段

语言机制说明：
- 消息类继承 YomkMsg 得 TYPE_NAME（闭环 2 起全部框架 msg 类接入），结构契约
  本文件按类覆盖；TYPE_NAME 字面全查与 unpack/UnpackResult 语义、
  std 类 9 个由 test/yomk_msg/TestYomkMsg.py 承载，两文件分工不重叠
- 消息包一律 YomkMsg 实例（信封构造的 msg 位置传消息）；TYPE_NAME 字面全查与
  unpack/UnpackResult 语义、std 类 9 个由 test/yomk_msg/TestYomkMsg.py
  承载，两文件分工不重叠
- void* 裸指针形态为 C 系语言特有，python 无对应类型，不设对应用例；
  LogFile/Log/ConsoleLogProxy 已随 Logger 模块落地并覆盖断言
- Event 默认构造 m_response 初始为 None，语义为"未执行时 response 为空"

风格：纯脚本 + 失败计数，退出码非 0 表示存在失败用例（零第三方依赖）
"""

import sys

from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.ctx import Context, ContextChecker, ContextMonitor
from yomk.msgs.fn_pool import CallFunction, FuncInfo, Function
from yomk.msgs.event_loop import EventLoopOpts  # start 配置消息类（与运行时 EventLoop 类显式区分，闭环 4 定名）
from yomk.msgs.log import ConsoleLogProxy, Log, LogFile
from yomk.event_loop import Event

g_failed = 0


def check(cond, msg):
    # [ OK ]/[FAIL] [行号] 行输出 + 失败计数
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1


# ============ S3. Event / EventLoopOpts 结构契约 ============
def s3_event_and_msg():
    print("===== S3. Event / EventLoopOpts 结构契约 =====")
    ev = Event()
    check(ev.m_eventLoopName == "" and ev.m_msg is None and ev.m_serviceFunc is None,
          "Event 默认构造：loop 名空/msg None/func None")
    check(ev.m_eventId == 0 and ev.m_tag == "" and ev.m_response is None and ev.m_waitCallback is None,
          "Event 默认构造：eventId 0/tag 空/response None/waitCallback None")

    handled = {"count": 0}

    def func(msg):
        handled["count"] += 1
        return Response(ResStatus.Succeeded, "handled")

    msg3 = String("p")
    ev3 = Event("/L1", msg3, func)  # 三参形态（tag 走默认参）
    check(ev3.m_eventLoopName == "/L1" and ev3.m_msg is msg3 and ev3.m_eventId == 0 and ev3.m_tag == "",
          "Event 三参构造：字段透传（msg 为消息实例），eventId 保持 0（入队时由框架分配）")
    ev3.handle()
    check(handled["count"] == 1 and ev3.m_response.status == ResStatus.Succeeded and ev3.m_response.msg == "handled",
          "Event handle：执行 serviceFunc 并填充 response")

    ev4 = Event("/L2", None, None, "tag1")  # 四参形态
    check(ev4.m_tag == "tag1" and ev4.m_serviceFunc is None,
          "Event 四参形态：tag 透传，func 可空")

    ev_silent = Event()
    ev_silent.handle()
    check(ev_silent.m_response is None,
          "Event 默认 handle：无 serviceFunc 静默，response 不变")

    waited = {"flag": False}

    def wait_cb():
        waited["flag"] = True

    ev3.m_waitCallback = wait_cb
    ev3.m_waitCallback()
    check(waited["flag"], "Event waitCallback：可赋值并执行")

    msg = EventLoopOpts("/LP", func, String.TYPE_NAME)
    check(msg.m_eventLoopName == "/LP" and msg.m_defaultServiceFunc is func
          and msg.m_msgName == String.TYPE_NAME,
          "EventLoopOpts 构造：loop 名/默认 func/msg 名（全限定 TYPE_NAME）透传")
    msg_def = EventLoopOpts()
    check(msg_def.m_eventLoopName == "" and msg_def.m_defaultServiceFunc is None and msg_def.m_msgName == "",
          "EventLoopOpts 默认构造：loop 名空/func None/msg 名空")


# ============ S4. Response 契约 ============
def s4_yomk_response():
    print("===== S4. Response 契约 =====")
    r = Response()
    check(r.status == ResStatus.Invalid and r.msg == "" and r.data is None,
          "Response 默认构造：Invalid/msg 空/data None")
    check(ResStatus.Invalid.value == -1 and ResStatus.Succeeded.value == 0 and ResStatus.Failed.value == 1,
          "枚举值序契约：Invalid=-1/Succeeded=0/Failed=1")
    two = Response(ResStatus.Failed, "no msg")
    check(two.status == ResStatus.Failed and two.msg == "no msg" and two.data is None,
          "双参构造：status/msg 透传，data 默认 None")
    payload = {"k": "v"}
    three = Response(ResStatus.Succeeded, "ok", payload)
    check(three.status == ResStatus.Succeeded and three.msg == "ok" and three.data is payload,
          "三参构造：status/msg/data 透传")


# ============ S5. 框架结构体默认值 ============
def s5_struct_defaults():
    print("===== S5. 框架结构体默认值 =====")
    # python Function/CallFunction 无默认构造（参数必填），以空值构造断言默认值
    f = Function("", None)
    check(f.name == "" and f.msg_name == "" and f.func is None,
          "Function 空值构造：名称/消息名空、func None")
    cf = CallFunction("", None)
    check(cf.name == "" and cf.msg is None,
          "CallFunction 空值构造：名称空、msg None")
    ctx = Context()
    check(ctx.key == "" and ctx.value is None,
          "Context 默认：key 空、value None")
    cck = ContextChecker()
    check(cck.key == "" and cck.check_func is None,
          "ContextChecker 默认：key 空、check func None")
    cmo = ContextMonitor()
    check(cmo.key == "" and cmo.monitor_func is None and cmo.async_monitor is False,
          "ContextMonitor 默认：key 空、func None、async False")
    fi = FuncInfo()
    check(fi.func_name == "" and fi.msg_name == "",
          "FuncInfo 默认：func_name/msg_name 空")

    # Log 族三结构
    lf = LogFile()
    check(lf.m_logger == "" and lf.m_dir == "",
          "LogFile 默认：logger/dir 空")
    lg = Log()
    check(lg.m_log == "" and lg.m_logger == "" and lg.m_tag == "",
          "Log 默认：内容/logger/tag 空（m_level 无默认初始化语义不作值断言）")
    cp = ConsoleLogProxy()
    check(cp.m_consoleLogProxyFunc is None,
          "ConsoleLogProxy 默认：代理 func None")


def main():
    s3_event_and_msg()
    s4_yomk_response()
    s5_struct_defaults()

    print(("ALL PASSED" if g_failed == 0 else "SOME FAILED") +
          f" ({g_failed} failed)")
    return 0 if g_failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
