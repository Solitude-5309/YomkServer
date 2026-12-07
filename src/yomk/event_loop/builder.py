"""Event loop domain chained builder: lifecycle, post and introspection.

事件循环域链式 Builder：生命周期、投递与内省。
"""

from yomk.msgs.event_loop import EventLoopEntryInfoList, EventLoopOpts, EventLoopLocator, EventOpts
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.std_msg import String, StringArray
from yomk.msgs.YomkMsg import unpack
from yomk.server import _facade
from yomk.server.YomkService import _yomk_weak_slot_fill
from yomk.url.event_loop import (
    LOOP_ALL,
    LOOP_DESTROY,
    LOOP_ENTRY_INFO,
    LOOP_LOOPS,
    LOOP_POST,
    LOOP_POST_WAIT,
    LOOP_START,
    LOOP_STOP,
)


class EventLoopBuilder:
    """Event loop domain builder: lifecycle, post and introspection.

    事件循环域链式 Builder：生命周期、投递与内省。

    Usage:
        Start:  event_loop().loop(n).handle_fn(fn).msg_name(m).start()
        Post:   event_loop().msg(d).loop(n).handle_fn(fn).tag(t).post() / .post_wait()
        Query:  loops() / loop(n).tag_count(k).info() / all()

        start 对同名循环只重启、不更换默认函数；post 异步入队并立即返回（执行
        结果经 on_done(cb) 回调一次，未注册则丢弃），post_wait 阻塞至执行完成
        并直接返回处理函数结果（与 on_done 互斥）；handle_fn 为单次临时处理器，
        优先于默认函数。
    """

    def __init__(self):
        self._name = ""
        self._fn = None
        self._msg_name = ""
        self._data = None
        self._tag = ""
        self._on_done = None
        self._tag_count = 3

    def loop(self, name):
        self._name = name
        return self

    def handle_fn(self, fn):
        # 槽期望 Response（供 post_wait 等待者读取）；缺省按 "response" 填充
        self._fn = _yomk_weak_slot_fill(fn, "event_loop", "response")
        return self

    def msg_name(self, msg_name):
        self._msg_name = msg_name
        return self

    def msg(self, data):
        # 载荷任意类型；事件处理器自行决定是否 unpack / 守卫
        self._data = data
        return self

    def tag(self, t):
        self._tag = t
        return self

    def on_done(self, cb):
        """Accumulate an optional completion callback for the asynchronous post().

        累积异步 post() 的可选完成回调（post_wait 拒绝，结果经返回值）。cb 空 = 无人
        关心结果（缺省）。硬约束：在事件循环 worker 线程执行、不得阻塞、不得同步等待
        同一循环（自锁）；回调抛异常由框架捕获记诊断不传播；捕获对象生命周期须覆盖
        执行（成员函数用弱绑定，引用用 weakref 或值捕获）；仅对 post 生效。
        """
        self._on_done = cb
        return self

    def tag_count(self, n):
        self._tag_count = n
        return self

    def start(self):
        """Start the named loop, or restart it if it already exists.

        启动具名循环；同名已存在时只重启，不更换默认函数，返回三态 ResStatus。
        """
        return _facade.chain_status(_facade.api_request(
            LOOP_START,
            EventLoopOpts(self._name, self._fn, self._msg_name)))

    def stop(self):
        """Stop the loop thread; queued events are kept.

        停止循环线程，队列保留，返回三态 ResStatus；循环不存在返回 Failed。
        """
        return _facade.chain_status(
            _facade.api_request(LOOP_STOP, String(self._name)))

    def post(self):
        """Enqueue an event asynchronously and return immediately.

        异步投递事件并立即返回入队三态（仅表示入队结果，非执行结果）；
        循环未运行或不存在返回 Failed。执行结果经 on_done(cb) 回调恰一次，
        未注册回调则丢弃。
        """
        return _facade.chain_status(_facade.api_request(
            LOOP_POST,
            EventOpts(self._name, self._data, self._fn, self._tag, self._on_done)))

    def post_wait(self):
        """Enqueue an event and block until it has been executed.

        同步投递事件，阻塞至执行完成并返回处理函数的执行结果 Response
        （语义同 request()；status/msg/data 原样透传）；循环未运行或不存在返回
        Failed。与 on_done() 互斥：同时设置时不发请求，直接返回 Invalid
        "post_wait() takes no on_done(), read the returned Response"。
        """
        if self._on_done is not None:
            return Response(ResStatus.Invalid,
                            "post_wait() takes no on_done(), read the returned Response")
        return _facade.api_request(
            LOOP_POST_WAIT,
            EventOpts(self._name, self._data, self._fn, self._tag))

    def destroy(self):
        """Destroy the loop: stop, drop queued events and release waiters.

        销毁循环并移出注册表：停止线程、清空队列、释放等待者，返回三态 ResStatus。
        """
        return _facade.chain_status(
            _facade.api_request(LOOP_DESTROY, String(self._name)))

    def loops(self):
        """Return all loop names as a plain list.

        返回全部循环名（裸 list）；未初始化返回 Invalid，类型不符返回 Failed。
        """
        res = _facade.api_request(LOOP_LOOPS, None)
        if res.status == ResStatus.Succeeded:
            r = unpack(res.data, StringArray)
            if not r:
                return Response(ResStatus.Failed, r.error)
            res.data = r.msg.items
        return res

    def info(self):
        """Return introspection metadata of the target loop.

        返回指定循环的内省元信息；循环不存在返回 Failed。
        """
        return _facade.api_request(
            LOOP_ENTRY_INFO, EventLoopLocator(self._name, self._tag_count))

    def all(self):
        """Return introspection metadata of all loops as a plain list.

        返回全部循环的内省元信息（裸 list）；未初始化返回 Invalid，类型不符返回 Failed。
        """
        res = _facade.api_request(LOOP_ALL, None)
        if res.status == ResStatus.Succeeded:
            r = unpack(res.data, EventLoopEntryInfoList)
            if not r:
                return Response(ResStatus.Failed, r.error)
            res.data = r.msg.items
        return res

    def version(self):
        """Return the event_loop module version string.

        返回 event_loop 模块版本号。
        """
        from yomk.event_loop import __version__
        return __version__


def event_loop():
    """Return the event loop domain chained entry.

    返回事件循环域链式入口。
    """
    return EventLoopBuilder()
