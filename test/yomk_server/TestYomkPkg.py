#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TestYomkPkg.py
@brief 数据模型层独立测试

覆盖内容（3 个 Section）：
S3. Event / EventLoopOpts（start 配置消息类，闭环 4 定名 Opts）结构契约：
    默认构造字段、带参构造透传、EventOpts 载荷字段、赋号初值
    （入队时由框架分配）、on_done_func 槽赋值执行、tag 透传
S4. Response 契约：默认构造（Invalid/空 msg/None data）、枚举值序
    （Invalid=-1/Succeeded=0/Failed=1）、双参构造、三参构造 data 透传
S5. 框架结构体默认值：FunctionOpts/FunctionCaller/ContextOpts/
    ContextChecker/ContextMonitor/FunctionEntryInfo/LogFileOpts/LogOpts/ConsoleLogProxy
    默认构造与字段

语言机制说明：
- 消息类继承 YomkMsg 得 TYPE_NAME（闭环 2 起全部框架 msg 类接入），结构契约
  本文件按类覆盖；TYPE_NAME 字面全查与 unpack/UnpackResult 语义、
  std 类 9 个由 test/yomk_msg/TestYomkMsg.py 承载，两文件分工不重叠
- 消息包一律 YomkMsg 实例（信封构造的 msg 位置传消息）；TYPE_NAME 字面全查与
  unpack/UnpackResult 语义、std 类 9 个由 test/yomk_msg/TestYomkMsg.py
  承载，两文件分工不重叠
- void* 裸指针形态为 C 系语言特有，python 无对应类型，不设对应用例；
  LogFileOpts/LogOpts/ConsoleLogProxy 已随 Logger 模块落地并覆盖断言
- EventOpts 投递载荷仅用户输入（Event 拆分后运行时状态进内部执行单元），
  默认构造全空、on_done 缺省空

风格：纯脚本 + 失败计数，退出码非 0 表示存在失败用例（零第三方依赖）
"""

import sys

from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.ctx import ContextOpts, ContextChecker, ContextMonitor
from yomk.msgs.fn_pool import FunctionCaller, FunctionEntryInfo, FunctionOpts
# start 配置消息类（与运行时 EventLoop 类显式区分，闭环 4 定名）
from yomk.msgs.event_loop import EventLoopOpts
from yomk.msgs.log import ConsoleLogProxy, LogOpts, LogFileOpts
from yomk.msgs.event_loop import EventOpts  # 投递载荷（Event 拆分后仅用户输入，运行时状态进内部执行单元）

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


# ============ S3. EventOpts / EventLoopOpts 结构契约 ============
def s3_event_and_msg():
    print("===== S3. EventOpts / EventLoopOpts 结构契约 =====")
    # EventOpts 投递载荷契约（对齐 main TestYomkMsg S3）：仅用户输入，
    # 运行时状态（eventId/合并后 handler/结果出口槽）在事件循环内部执行单元
    ev = EventOpts()
    check(ev.loop_name == "" and ev.msg is None and ev.handle_func is None,
          "EventOpts 默认构造：loop 名空/msg None/func None")
    check(ev.tag == "" and ev.on_done_func is None,
          "EventOpts 默认构造：tag 空/onDone 空")

    msg3 = String("p")
    ev3 = EventOpts("/L1", msg3, None)  # 三参形态（tag 走默认参）
    check(ev3.loop_name == "/L1" and ev3.msg is msg3 and ev3.tag == "",
          "EventOpts 三参构造：字段透传（msg 为消息实例），无运行时字段")

    ev4 = EventOpts("/L2", None, None, "tag1")  # 四参形态
    check(ev4.tag == "tag1" and ev4.handle_func is None,
          "EventOpts 四参形态：tag 透传，func 可空")

    waited = {"flag": False, "result": None}

    def on_done_cb(result):
        waited["flag"] = True
        waited["result"] = result

    ev5 = EventOpts("/L3", None, None, "", on_done_cb)  # 五参形态（on_done_func 透传）
    ev5.on_done_func("failed-result")
    check(waited["flag"] and waited["result"] == "failed-result",
          "EventOpts onDone：五参透传且可调用（异步完成回调唯一结果出口）")

    def func(msg):
        return Response(ResStatus.Succeeded, "handled")

    msg = EventLoopOpts("/LP", func, String.TYPE_NAME)
    check(msg.loop_name == "/LP" and msg.default_handle_func is func
          and msg.msg_name == String.TYPE_NAME,
          "EventLoopOpts 构造：loop 名/默认 func/msg 名（全限定 TYPE_NAME）透传")
    msg_def = EventLoopOpts()
    check(msg_def.loop_name == "" and msg_def.default_handle_func is None and msg_def.msg_name == "",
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
    # python FunctionOpts/FunctionCaller 无默认构造（参数必填），以空值构造断言默认值
    f = FunctionOpts("", None)
    check(f.name == "" and f.msg_name == "" and f.func is None,
          "FunctionOpts 空值构造：名称/消息名空、func None")
    cf = FunctionCaller("", None)
    check(cf.name == "" and cf.msg is None,
          "FunctionCaller 空值构造：名称空、msg None")
    ctx = ContextOpts()
    check(ctx.key == "" and ctx.value is None,
          "ContextOpts 默认：key 空、value None")
    cck = ContextChecker()
    check(cck.key == "" and cck.check_func is None,
          "ContextChecker 默认：key 空、check func None")
    cmo = ContextMonitor()
    check(cmo.key == "" and cmo.monitor_func is None and cmo.enable_async is False,
          "ContextMonitor 默认：key 空、func None、async False")
    fi = FunctionEntryInfo()
    check(fi.func_name == "" and fi.msg_name == "",
          "FunctionEntryInfo 默认：func_name/msg_name 空")

    # LogOpts 族三结构
    lf = LogFileOpts()
    check(lf.logger_name == "" and lf.dir == "",
          "LogFileOpts 默认：logger_name/dir 空")
    lg = LogOpts()
    check(lg.content == "" and lg.logger_name == "" and lg.tag == "",
          "LogOpts 默认：内容/logger_name/tag 空（level 无默认初始化语义不作值断言）")
    cp = ConsoleLogProxy()
    check(cp.console_log_proxy_func is None,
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
