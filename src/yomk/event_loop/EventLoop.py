import queue
import threading

from yomk._diag import error as diag_error
from yomk._diag import info as diag_info
from yomk.msgs.server import ResStatus, Response


class Event:
    """Internal execution unit of one posted event (plain class, never on the wire).

    事件循环内部执行单元：仅运行时状态——eventId 与 handler 在入队锁内定稿；
    on_done 是唯一结果出口槽：异步 post 搬运 EventOpts.on_done_func（可空），
    同步 post_wait 由框架改绑内部等待闭包占用该槽。普通类，非消息不序列化。
    """

    def __init__(self, opts):
        self._event_id = 0                    # 入队锁内赋号
        self._loop_name = opts.loop_name
        self._msg = opts.msg
        self._handler = opts.handle_func    # 入队锁内定稿（已合并默认函数）
        self._tag = opts.tag
        self._on_done = None                  # 结果出口槽：由 post/post_wait 填充


class EventLoop:
    def __init__(self):
        self._event_queue = queue.Queue()
        self._queue_mutex = threading.Lock()
        self._condition = threading.Condition(self._queue_mutex)
        self._thread = None
        self._running = False
        self._event_id = 1
        self._default_service_func = None
        self._default_msg_name = ""

    def set_default_service_func(self, func, msg_name=""):
        # 双参 msg_name 同存，entry_info 内省依赖
        self._default_service_func = func
        self._default_msg_name = msg_name

    @staticmethod
    def _execute(event):
        # 执行入口：结果统一以 Response 交付（含框架异常包装），交付方式由 finish 决定
        if not event or event._handler is None:
            return Response(ResStatus.Failed, "event has no handler bound")
        try:
            return event._handler(event._msg)
        except Exception as e:
            diag_error(
                f"EventLoop: {event._loop_name} exec event id: {event._event_id} caught, what: {e}")
            return Response(ResStatus.Failed, "event handler threw: " + str(e))
        except BaseException:
            diag_error("EventLoop: unknown exception caught")
            return Response(ResStatus.Failed, "event handler threw an unknown exception")

    @staticmethod
    def _finish(event, result):
        # 终结分离：on_done 空 = 丢弃结果（默认异步投递语义）；非空调用恰一次，
        # 回调抛异常由框架捕获记诊断不传播；调用方保证锁外执行（ABBA 防护）
        if not event or event._on_done is None:
            return
        try:
            event._on_done(result)
        except Exception as e:
            diag_error(
                f"EventLoop: {event._loop_name} onDone threw, what: {e}")
        except BaseException:
            diag_error(
                f"EventLoop: {event._loop_name} onDone threw an unknown exception")

    def run(self):
        while self._running:
            with self._queue_mutex:
                self._condition.wait_for(
                    lambda: not self._event_queue.empty() or not self._running)

                if not self._running:
                    break

                try:
                    event = self._event_queue.get_nowait()
                except queue.Empty:
                    continue

            if not event:
                # 空事件静默跳过，不打诊断
                continue
            # 执行与终结分离：结果统一经 finish 交付（锁外，回调不持队列锁）
            result = self._execute(event)
            self._finish(event, result)

    def start(self):
        if self._running:
            # 重复 start 幂等：INFO 级，非错误
            diag_info("event loop already running, start is idempotent")
            return 0
        # 持队列锁创建线程
        with self._queue_mutex:
            self._running = True
            self._thread = threading.Thread(target=self.run)
            self._thread.start()
        return 0

    def stop(self):
        if not self._running:
            return 0
        self._running = False
        # 仅退线程不清队列：未执行事件保留，待 start 续跑
        with self._queue_mutex:
            self._condition.notify_all()
        if self._thread and self._thread.is_alive():
            self._thread.join()
        return 0

    def destroy(self):
        # stop 后锁内清空队列，锁外逐个以 Failed 终结被丢弃事件——等待者拿到明确
        # 失败（而非"成功但无结果"）；锁外调回调避免与 post_wait 持临时锁回调构成
        # ABBA 死锁；停止态下调用幂等（stop 早退 + 空队列清空为无害空操作）
        self.stop()
        discarded = []
        with self._queue_mutex:
            while not self._event_queue.empty():
                discarded.append(self._event_queue.get_nowait())
        for event in discarded:
            self._finish(event, Response(
                ResStatus.Failed, "event loop destroyed, pending event discarded"))
        return 0

    def __del__(self):
        # 析构兜底：与显式 destroy 共享释放契约（丢弃事件以 Failed 终结其 on_done 槽）；
        # try 防护解释器关闭期属性缺失；引用环场景需 gc.collect() 显式触发析构
        try:
            self.destroy()
        except Exception:
            pass

    def _enqueue(self, event):
        # 入队锁内定稿：赋号 + 合并默认处理函数；通知持锁（丢失唤醒防护，对齐 stop 先例）；
        # TOCTOU 前置：期间循环被停止/销毁则拒绝，避免等待永不被终结的事件
        if not self._running:
            return 2

        with self._queue_mutex:
            self._event_id += 1
            event._event_id = self._event_id
            if event._handler is None:
                event._handler = self._default_service_func
            self._event_queue.put(event)
            self._condition.notify_all()

        return 0

    def post(self, opts):
        # 先判运行态再判事件：返 2（未运行）/ 1（事件为空）/ 0（已入队），
        # 供上层映射错误码；两种失败均无诊断。仅表示入队结果，非执行结果——
        # 执行结果经 opts.on_done_func 回调恰一次，未注册则丢弃
        if not self._running:
            return 2

        if not opts:
            return 1

        event = Event(opts)
        event._on_done = opts.on_done_func   # 异步：搬运用户完成回调（可空=丢弃结果）
        return self._enqueue(event)

    def post_wait(self, opts):
        # 前置检查与 post 全同（未运行/事件为空均无诊断）；返回 (rc, response)，
        # response 为处理函数执行结果（语义同 request，含框架异常包装与丢弃终结文案）
        if not self._running:
            return 2, None

        if not opts:
            return 1, None

        # 自 join 防护读取持队列锁：与 start 持锁创建线程互斥串行，避免无锁并发读写
        with self._queue_mutex:
            in_worker = self._thread is not None and threading.get_ident() == self._thread.ident

        event = Event(opts)
        if in_worker:
            # worker 线程内直接执行当前事件，结果就地返回（解开自等死锁；
            # on_done 槽保持空，结果经返回值交付）
            diag_error(
                "EventLoop: " + event._loop_name +
                " post wait in worker thread detected deadlock, directly execute current event to resolve deadlock")
            return 0, self._execute(event)

        # 同步结果槽：on_done 改绑内部等待闭包（不搬 opts.on_done_func），写结果并唤醒等待者；
        # 闭包引用在 wait 期间始终有效——事件必被 execute+finish 或 destroy 丢弃终结，两条路径都会调 finish
        tmp_mutex = threading.Lock()
        tmp_condition = threading.Condition(tmp_mutex)
        done = [False]
        result_slot = [None]

        def _wait_slot(result):
            with tmp_mutex:
                done[0] = True
                result_slot[0] = result
                tmp_condition.notify_all()

        event._on_done = _wait_slot
        # TOCTOU 防护：仅在实际入队成功后才等待——检查与入队之间循环被停止/销毁时
        # _enqueue 返回非零，直接返回避免等待一个永不被执行/终结的回调
        rc = self._enqueue(event)
        if rc != 0:
            return rc, None
        with tmp_condition:
            while not done[0]:
                tmp_condition.wait()

        return 0, result_slot[0]

    def info_snapshot(self, info, tag_count):
        # 结构化内省快照：填充事件循环元信息（/YomkEventLoop/loop 返回数据）；
        # 队列锁内取数；队列头起最多 tag_count 条事件 tag，存原值（空串保留，
        # 展示层 "-" 占位等拼行格式由用户侧定义，框架只回结构化数据）
        with self._queue_mutex:
            info.running = self._running
            info.pending_count = self._event_queue.qsize()
            info.has_default_handle_func = self._default_service_func is not None
            info.msg_name = self._default_msg_name
            for event in list(self._event_queue.queue)[:tag_count]:
                info.next_tags.append(event._tag if event else "")
