#!/usr/bin/env python3
"""
ExampleYomkEventLoop —— YomkEventLoop 线程隔离事件循环示例：机械臂产线班次背景的 8 个场景小示例（面向初学者）

事件循环为特定业务提供一条单线程 FIFO 执行队列：投递进同一循环的
事件按入队顺序在该循环的专用线程中逐个执行，循环之间彼此并行，
适合把"必须串行"的业务（如运动指令序列、示教器操作流水）从锁竞争里解耦出来。

本示例用"机械臂产线一次班次"贯穿 8 个场景：每个场景是一个 show_arm_xxx
小函数，形成独立小闭环（背景铺垫 -> 操作 -> 日志自证），允许组合多个接口；
全部 8 个事件循环域终结动作（endpoints start/stop/post/post_wait/destroy/loops/entry_info/all）无一遗漏。

日志统一走 YomkLogger 并按 tag 分层（arm.demo 叙事与结果 / arm.motion 运动
循环线程 / arm.teach 示教循环线程），日志流即执行序、顺着读就能明白：
每个操作先打"开始执行 xxx"——操作是用户视角的业务动作（可以是一个接口
调用，也可以是多个接口调用组合成的完整动作），随后结果行标注本次接口
调用；循环线程执行的日志穿插其间，线程名自证执行位置。

小示例清单（场景 / 函数 / 展示的接口 / 设计思路）：

场景 1 show_arm_line_start      [/YomkEventLoop/start(loop+handle_fn+msg_name 全累积) / /YomkEventLoop/entry_info]
       产线开班：启动运动指令循环（默认处理函数 + msg_name 元数据），/YomkEventLoop/entry_info
       确认专用线程就绪；重复 START 同名循环为幂等重启（Succeeded 不报错）。
场景 2 show_arm_motion_queue    [/YomkEventLoop/post / /YomkEventLoop/entry_info(tag_count=n)]
       连续下发 5 条运动指令：POST 立即返回不阻塞；/YomkEventLoop/entry_info(tag_count=n) 观察队列
       积压与队首 tag 预览；第 1 条指令执行时递归投递 3 条微调指令排到
       队尾——消费顺序自证同循环 FIFO。
场景 3 show_arm_dual_loop       [/YomkEventLoop/start(loop+handle_fn) / /YomkEventLoop/post]
       双循环并行：示教器循环不带 msg_name 元数据启动（默认处理函数），
       与运动循环同时投递——两循环日志交错、线程名不同，同循环 FIFO、
       跨循环彼此并行。
场景 4 show_arm_motion_sync_wait [/YomkEventLoop/post_wait]
       回原点是关键动作：/YomkEventLoop/post_wait 阻塞至事件在循环线程执行完毕才返回，
       返回值即处理函数的执行结果（Response 原样透传，语义同 request；与 on_done 互斥）。
场景 5 show_arm_temp_handler    [/YomkEventLoop/post_wait(临时 handle_fn) / on_done]
       紧急巡检例程投递时指定临时处理函数：优先于默认函数——同一循环可混用两种
       来源，结果经 post_wait 返回值直接取用；另演示 on_done 异步完成回调
       （worker 线程执行、回调恰一次，参数即处理函数结果）。
场景 6 show_arm_line_pause      [/YomkEventLoop/stop / /YomkEventLoop/start(同名续跑) / /YomkEventLoop/post]
       班中暂停：STOP 只停线程、保留队列事件；停止后投递被拒；
       再次 START 续跑消化保留事件。
场景 7 show_arm_dashboard       [/YomkEventLoop/loops / /YomkEventLoop/entry_info / /YomkEventLoop/all]
       产线运维面板：循环名清单、单循环详情（含队列 tag 预览）、
       全量导出——框架只回结构化数据，展示格式由用户定义。
场景 8 show_arm_line_off        [/YomkEventLoop/destroy]
       收班：逐循环 DESTROY（停线程并清空队列、移出循环表，不可续跑）；
       对已销毁循环的一切操作均返回 Failed（not-found 惯例），清单确认已空。

循环规划（跨场景流转，模拟主控/示教器两模块各自专用线程）：
  motionLoop  带元数据启动（motion_handle + String.TYPE_NAME）  主控运动指令循环
  teachLoop   无元数据启动（仅默认处理函数 teach_handle）       示教器循环

运行方式：PYTHONPATH=src python3 examples/ExampleYomkEventLoop.py（Linux/macOS）
          Windows PowerShell: $env:PYTHONPATH="src"; python examples/ExampleYomkEventLoop.py
"""

import sys
import threading
import time

from yomk.msgs import String, unpack
from yomk.msgs.server import ResStatus, Response
from yomk.server import server
from yomk.event_loop import event_loop
from yomk.log import log

# ---------------------------------------------------------------------------
# 辅助输出：全部走 YomkLogger 控制台日志（log().tag().info() 等），无 print。
# 日志是最终面向用户的输出：每条自包含（谁+做什么+结果，关键数据随行）。
# ---------------------------------------------------------------------------

# 场景横幅：编号 + 标题 + 涉及接口，随后一行场景背景；横幅前留一个空行分隔场景


def log_scene(n, title, apis, explain):
    log().tag("arm.demo").info("")
    log().tag("arm.demo").info(f"========== 场景 {n}：{title}（{apis}）==========")
    log().tag("arm.demo").info("场景背景：" + explain)

# API 结果行：打印 Response 三要素中的 status/msg（数据形态各异，由调用处按需展开）。
# status 三态：0=Succeeded 成功；1=Failed 名字不存在或被拒绝；-1=Invalid 参数无效或未初始化


def log_resp(api, resp):
    # 双形态分展：写路径链式终结收敛为 ResStatus（无 msg），只打 status 行；
    # 读路径终结给 Response，status+msg 照旧
    status = resp if isinstance(resp, ResStatus) else resp.status
    if status == ResStatus.Succeeded:
        note = "(Succeeded 成功)"
    elif status == ResStatus.Failed:
        note = "(Failed 拒绝或不存在)"
    else:
        note = "(Invalid 未初始化或参数无效)"
    if isinstance(resp, ResStatus):
        log().tag("arm.demo").info(f"[{api}] status={status.value}{note}")
    else:
        log().tag("arm.demo").info(
            f'[{api}] status={status.value}{note}, msg="{resp.msg}"')

# 操作日志（Response 版）：先打"开始执行 {操作}"，再真正调用，最后打结果行——
# 操作是用户视角的业务动作（一个接口调用，或多个接口调用组合成的完整动作），
# 结果行标注本次接口调用；循环线程执行的日志穿插其间，读者顺着日志读即可
# 理解，无需回看代码


def log_action(op, api, call):
    log().tag("arm.demo").info("开始执行 " + op)
    resp = call()
    log_resp(api, resp)
    return resp

# 操作开始行（返回值需要定制展开的动作，如 /YomkEventLoop/entry_info//YomkEventLoop/loops//YomkEventLoop/all）：
# 由调用处随后打结果行


def log_action_start(op):
    log().tag("arm.demo").info("开始执行 " + op)

# 自省结果展开：单循环 EventLoopEntryInfo 的全部字段逐行展示（循环名行 + 字段行），
# /YomkEventLoop/entry_info 与 /YomkEventLoop/all 共用；紧随其结果行输出，循环名行以 "-" 起头、字段行缩进对齐


def log_entry_info(api, info):
    log().tag("arm.demo").info(f"[{api}] - {info.loop_name}")
    log().tag("arm.demo").info(
        f"[{api}]     running: {'on' if info.running else 'off'}")
    log().tag("arm.demo").info(f"[{api}]     pending: {info.pending_count}")
    log().tag("arm.demo").info(
        f"[{api}]     defaultFunc: {'on' if info.has_default_handle_func else 'off'}")
    # msg_name 为空表示启动时未指定元数据，防御展示
    msg_text = info.msg_name if info.msg_name else "(未指定)"
    log().tag("arm.demo").info(f"[{api}]     msgName: {msg_text}")
    tags = ", ".join(t if t else "-" for t in info.next_tags)
    log().tag("arm.demo").info(f"[{api}]     nextTags: [{tags}]")

# 自证结论：期望与实际写在同一行，读者无需查源码即可确认框架行为


def log_verify(text):
    log().tag("arm.demo").info("[验证] " + text)

# /YomkEventLoop/loops 清单行：循环名列表逐行展示（- 无序列表风格）


def log_loop_line(api, loop_name):
    log().tag("arm.demo").info(f"[{api}] - {loop_name}")

# ---------------------------------------------------------------------------
# 事件处理函数：签名统一为 Response(msg)。
# 可作为默认处理函数（启动时指定）或临时处理函数（投递时指定）。
# ---------------------------------------------------------------------------

# 运动指令处理函数：默认处理函数（场景 1 START 时指定）。
# 模拟 200ms 运动耗时，让队列积压与 FIFO 消费顺序在日志中稳定可见；
# 第 1 条指令执行时递归投递 3 条微调指令排到队尾——同循环 FIFO 的直观证据


def motion_handle(msg) -> Response:
    # 事件载荷一律消息包：按期望类型解包，判真取 msg、判假即类型不符
    r = unpack(msg, String)
    if not r:
        return Response(ResStatus.Failed, r.error)
    log().tag("arm.motion").info(
        f"执行运动指令: {r.msg.value}（循环线程 {threading.current_thread().name}）")

    time.sleep(0.2)

    # 演示处理函数内递归投递：仅 mv1 会追加 3 条微调指令到队尾，
    # 它们排在已入队的 mv2..mv5 之后消费——同循环 FIFO 的直观证据
    if r.msg.value == "mv1":
        for i in range(1, 4):
            event_loop().msg(String("fine" + str(i))).loop("motionLoop").tag("fine" + str(i)).post()
        log().tag("arm.motion").info("指令 mv1 触发 3 条微调指令，已追加到队列尾部")

    return Response(ResStatus.Succeeded, "eventHandle success. ")

# 示教器事件处理函数：轻量打印，供双循环并行演示（场景 3 无元数据启动时指定）


def teach_handle(msg) -> Response:
    r = unpack(msg, String)
    if not r:
        return Response(ResStatus.Failed, r.error)
    log().tag("arm.teach").info(
        f"示教器事件: {r.msg.value}（循环线程 {threading.current_thread().name}）")
    return Response(ResStatus.Succeeded, "teachHandle success")

# ---------------------------------------------------------------------------
# 8 个场景小示例：每个函数独立小闭环，可单独阅读；main 按产线班次顺序编排。
# 循环流转：motionLoop 场景 1 创建、teachLoop 场景 3 创建，场景 8 一并销毁。
# ---------------------------------------------------------------------------

# 场景 1：产线开班，主控模块启动运动指令循环


def show_arm_line_start():
    log_scene(
        1,
        "产线开班启动运动循环",
        "/YomkEventLoop/start(loop+handle_fn+msg_name 全累积) / /YomkEventLoop/entry_info",
        "开班时主控模块启动运动指令循环：START 为该名称新建一条专用线程并注册默认处理函数，"
        "msg_name 仅作内省元数据；对已存在名称再次 START 是幂等重启。")

    log_action("启动运动指令循环", "/YomkEventLoop/start motionLoop",
               lambda: event_loop().loop("motionLoop").handle_fn(motion_handle).msg_name(String.TYPE_NAME).start())

    log_action_start("查看循环运行状态")
    resp = event_loop().loop("motionLoop").info()
    log_resp("/YomkEventLoop/entry_info motionLoop", resp)
    if resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", resp.data)
    log_verify("running=on、defaultFunc=on：专用线程已就绪，未指定函数的事件由 motion_handle 处理")

    # 重复启动同名循环：幂等重启，不报错也不影响线程与队列
    log_action("重复启动同名循环", "/YomkEventLoop/start motionLoop (重复)",
               lambda: event_loop().loop("motionLoop").handle_fn(motion_handle).msg_name(String.TYPE_NAME).start())
    log_verify("对已存在名称再次 START -> Succeeded：幂等重启，线程与队列不受影响")

# 场景 2：插补运动连续下发（异步投递 + 队列观察 + FIFO）


def show_arm_motion_queue():
    log_scene(
        2,
        "连续下发运动指令",
        "/YomkEventLoop/post / /YomkEventLoop/entry_info(tag_count=n)",
        "插补运动连续下发：POST 把事件放进循环队列后立即返回，不阻塞运动控制线程；"
        "tag 仅内省可见，用于观察队列积压；同循环内事件按入队顺序（FIFO）执行。")

    # 连续 5 条指令（每条处理 200ms）：POST 立即返回，指令在循环线程排队执行
    for i in range(1, 6):
        cmd = "mv" + str(i)
        log_action("下发运动指令 " + cmd, "/YomkEventLoop/post motionLoop",
                   lambda cmd=cmd: event_loop().msg(String(cmd)).loop("motionLoop").tag(cmd).post())

    log_action_start("立即观察队列积压")
    resp = event_loop().loop("motionLoop").tag_count(5).info()
    log_resp("/YomkEventLoop/entry_info motionLoop(5)", resp)
    if resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", resp.data)
    log_verify("正在执行的事件不计入 pending，nextTags 列出待处理指令的 tag——POST 已返回而指令仍在排队")

    log().tag("arm.demo").info("等待队列排空，观察 arm.motion 日志的消费顺序：mv2..mv5 之后才是 fine1..fine3...")
    time.sleep(1.8)

    log_action_start("排空后复查")
    resp = event_loop().loop("motionLoop").tag_count(5).info()
    log_resp("/YomkEventLoop/entry_info motionLoop(5)", resp)
    if resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", resp.data)
    log_verify("mv1 执行中触发的 fine1..fine3 排到已入队指令之后消费——同循环 FIFO，递归投递不插队")

# 场景 3：双循环并行（示教器独立于主控）


def show_arm_dual_loop():
    log_scene(
        3,
        "双循环并行",
        "/YomkEventLoop/start(loop+handle_fn) / /YomkEventLoop/post",
        "示教器模块独立于主控：teachLoop 不带 msg_name 元数据启动（默认处理函数）；"
        "两个循环各自专用线程，同循环内 FIFO、跨循环彼此并行。")

    log_action("启动示教器循环", "/YomkEventLoop/start teachLoop",
               lambda: event_loop().loop("teachLoop").handle_fn(teach_handle).start())

    log().tag("arm.demo").info(f"主线程 id: {threading.current_thread().name}")

    # 两循环交错投递：各自专用线程并行消费，日志交错出现；
    # 操作行带指令名，与循环线程的消费日志一一对应
    log_action("主控下发轨迹指令 track1", "/YomkEventLoop/post motionLoop",
               lambda: event_loop().msg(String("track1")).loop("motionLoop").tag("track1").post())
    log_action("示教器记录示教点 point1", "/YomkEventLoop/post teachLoop",
               lambda: event_loop().msg(String("point1")).loop("teachLoop").tag("point1").post())
    log_action("主控下发轨迹指令 track2", "/YomkEventLoop/post motionLoop",
               lambda: event_loop().msg(String("track2")).loop("motionLoop").tag("track2").post())
    log_action("示教器记录示教点 point2", "/YomkEventLoop/post teachLoop",
               lambda: event_loop().msg(String("point2")).loop("teachLoop").tag("point2").post())

    log().tag("arm.demo").info("等待两循环消费（各 2 条 x 200ms）...")
    time.sleep(0.6)
    log_verify("arm.motion 与 arm.teach 日志交错出现且线程名均不同于主线程——跨循环彼此并行")

# 场景 4：关键指令同步等待（/YomkEventLoop/post_wait）


def show_arm_motion_sync_wait():
    log_scene(
        4,
        "关键指令同步等待",
        "/YomkEventLoop/post_wait",
        "回原点是关键动作，必须确认执行完毕才能继续：/YomkEventLoop/post_wait 阻塞至事件在循环线程"
        "执行完毕——返回即已执行，且返回值就是处理函数的执行结果（Response 原样透传，语义同 request）。")

    def go_home_wait():
        resp = event_loop().msg(String("goHome")).loop("motionLoop").post_wait()
        log().tag("arm.motion").info("post_wait 返回处理函数结果: ", resp.msg)
        return resp.status

    log_action("下发回原点指令并等待完成",
               "/YomkEventLoop/post_wait motionLoop", go_home_wait)
    log_verify(
        "/YomkEventLoop/post_wait 返回时回原点已在循环线程执行完毕（耗时 200ms）——返回即已执行，结果经返回值直取")

# 场景 5：紧急任务临时处理函数（优先于默认函数）


def show_arm_temp_handler():
    log_scene(
        5,
        "紧急任务临时处理函数",
        "/YomkEventLoop/post_wait(临时 handle_fn)",
        "安全巡检例程无需占用运动处理函数：投递时指定临时处理函数则优先于默认函数，"
        "返回临时函数的结果——同一循环可混用两种来源。")

    def temp_handle(_msg) -> Response:
        log().tag("arm.motion").info("临时处理函数在循环线程执行：返回 tempHandle result（非默认函数结果）")
        return Response(ResStatus.Succeeded, "tempHandle result")

    log_action("投递紧急巡检任务（临时函数）", "/YomkEventLoop/post_wait motionLoop (temp_handle)",
               lambda: event_loop().msg(String("safetyCheck")).loop("motionLoop").handle_fn(temp_handle).post_wait())
    log_verify("上方 arm.motion 行为临时函数自报：投递级 handle_fn 优先于循环默认函数（同一循环混用两种来源）")

    # on_done 异步完成回调（对齐 main 重设计）：worker 线程执行、回调恰一次，
    # 参数即处理函数返回的 Response；与 post_wait 互斥
    done = []
    log_action("投递巡检结果异步通知（on_done）", "/YomkEventLoop/post motionLoop (on_done)",
               lambda: event_loop().msg(String("safetyReport")).loop("motionLoop").handle_fn(temp_handle).on_done(
                   lambda r: done.append(r.msg)).post())
    log_verify("on_done 回调收到临时函数结果: " + (str(done) if done else "（等待回调中…）"))

# 场景 6：班中暂停与恢复（STOP / START 续跑）


def show_arm_line_pause():
    log_scene(
        6,
        "班中暂停与恢复",
        "/YomkEventLoop/post / /YomkEventLoop/stop / /YomkEventLoop/start(同名续跑)",
        "换班暂停：STOP 只停线程、保留队列事件；停止后投递被拒；再次 START 续跑消化保留事件。")

    # 投递 2 条积压指令后立即暂停：线程停止但事件保留在队列
    log_action("下发待消化指令 hold1", "/YomkEventLoop/post motionLoop",
               lambda: event_loop().msg(String("hold1")).loop("motionLoop").tag("hold1").post())
    log_action("下发待消化指令 hold2", "/YomkEventLoop/post motionLoop",
               lambda: event_loop().msg(String("hold2")).loop("motionLoop").tag("hold2").post())
    log_action("暂停运动循环", "/YomkEventLoop/stop motionLoop",
               lambda: event_loop().loop("motionLoop").stop())

    log_action_start("查看暂停后状态")
    resp = event_loop().loop("motionLoop").info()
    log_resp("/YomkEventLoop/entry_info motionLoop", resp)
    if resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", resp.data)
    log_verify("running=off 且积压事件保留在队列：STOP 只停线程不清队列，可续跑")

    log_action("停止态投递被拒", "/YomkEventLoop/post motionLoop (已停止)",
               lambda: event_loop().msg(String("rejected")).loop("motionLoop").post())
    log_verify(
        "停止后投递 -> Failed(event loop 'motionLoop' not running, post rejected)：循环未运行不接收新事件")

    log_action("恢复运行（续跑）", "/YomkEventLoop/start motionLoop (续跑)",
               lambda: event_loop().loop("motionLoop").handle_fn(motion_handle).msg_name(String.TYPE_NAME).start())
    log().tag("arm.demo").info("等待保留事件被续跑消化...")
    time.sleep(0.6)

    log_action_start("确认积压已消化")
    resp = event_loop().loop("motionLoop").info()
    log_resp("/YomkEventLoop/entry_info motionLoop", resp)
    if resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", resp.data)
    log_verify("续跑后保留事件按 FIFO 消化完毕，pending 归零：STOP/START 不丢事件")

# 场景 7：产线运维面板巡检


def show_arm_dashboard():
    log_scene(
        7,
        "产线运维面板",
        "/YomkEventLoop/loops / /YomkEventLoop/entry_info / /YomkEventLoop/all",
        "运维面板巡检：/YomkEventLoop/loops 拉取循环名清单；/YomkEventLoop/entry_info 单查循环详情（含队列 tag "
        "预览）；/YomkEventLoop/all 全量导出——框架只回结构化数据，展示格式由用户定义。")

    # 循环名清单（结构化列表）
    log_action_start("巡检循环名清单")
    loops_resp = event_loop().loops()
    log_resp("/YomkEventLoop/loops", loops_resp)
    if loops_resp.data:
        for loop_name in loops_resp.data:
            log_loop_line("/YomkEventLoop/loops", loop_name)

    # 单循环抽查：运动循环（含队列 tag 预览，队列空时 nextTags 为空表）
    log_action_start("抽查运动循环详情")
    loop_resp = event_loop().loop("motionLoop").tag_count(3).info()
    log_resp("/YomkEventLoop/entry_info motionLoop(3)", loop_resp)
    if loop_resp.data is not None:
        log_entry_info("/YomkEventLoop/entry_info", loop_resp.data)
    log_verify("motionLoop：running=on、defaultFunc=on（场景 1 注册的默认处理函数仍在）")

    # 全量导出（结构化列表），逐循环展开全部字段
    log_action_start("全量导出循环状态")
    all_resp = event_loop().all()
    log_resp("/YomkEventLoop/all", all_resp)
    if all_resp.data:
        for info in all_resp.data:
            log_entry_info("/YomkEventLoop/all", info)

# 场景 8：收班下线（DESTROY 与 not-found 惯例）


def show_arm_line_off():
    log_scene(
        8,
        "收班销毁",
        "/YomkEventLoop/destroy",
        "收班下线全部循环：DESTROY 停线程并清空队列、把循环移出循环表，不可续跑；"
        "对已销毁循环的一切操作均返回 Failed（not-found 惯例）。")

    log_action("销毁运动循环", "/YomkEventLoop/destroy motionLoop",
               lambda: event_loop().loop("motionLoop").destroy())
    log_action("销毁示教循环", "/YomkEventLoop/destroy teachLoop",
               lambda: event_loop().loop("teachLoop").destroy())

    log_action_start("巡检清单确认已清空")
    loops_resp = event_loop().loops()
    log_resp("/YomkEventLoop/loops", loops_resp)
    log_verify("循环清单已空：机械臂班次结束，全部专用线程已下线"
               if not loops_resp.data else "循环清单非空：存在未销毁循环")

    log_action("已销毁循环投递被拒", "/YomkEventLoop/post motionLoop (已销毁)",
               lambda: event_loop().msg(String("any")).loop("motionLoop").post())
    log_action("已销毁循环停止被拒", "/YomkEventLoop/stop motionLoop (已销毁)",
               lambda: event_loop().loop("motionLoop").stop())
    log_action_start("已销毁循环查询被拒")
    resp = event_loop().loop("motionLoop").info()
    log_resp("/YomkEventLoop/entry_info motionLoop (已销毁)", resp)
    log_verify(
        "对已销毁循环的一切操作 -> Failed(event loop 'motionLoop' does not exist)：not-found 惯例，销毁不可续跑")


def main():
    # 初始化框架（事件循环服务 /YomkEventLoop 随之自动启动）
    server().init()

    log().tag("arm.demo").info("机械臂产线 x YomkEventLoop 示例：一次班次贯穿 8 个场景，覆盖全部事件循环 API")
    log().tag("arm.demo").info(
        "日志按 tag 分层：arm.demo=叙事与结果 / arm.motion=运动循环线程 / arm.teach=示教循环线程")

    show_arm_line_start()
    show_arm_motion_queue()
    show_arm_dual_loop()
    show_arm_motion_sync_wait()
    show_arm_temp_handler()
    show_arm_line_pause()
    show_arm_dashboard()
    show_arm_line_off()

    log().tag("arm.demo").info("========== 示例结束：按回车退出 ==========")
    if sys.stdin.isatty():
        input()


if __name__ == "__main__":
    main()
