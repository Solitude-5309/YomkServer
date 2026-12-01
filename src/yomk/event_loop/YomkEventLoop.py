from readerwriterlock import rwlock

from yomk._diag import warn as diag_warn
from yomk.event_loop.EventLoop import EventLoop
from yomk.msgs.event_loop import EventOpts, EventLoopEntryInfo, EventLoopEntryInfoList, EventLoopOpts, EventLoopLocator
from yomk.msgs.std_msg import String, StringArray
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.YomkMsg import unpack
from yomk.server import YomkService
from yomk.url.event_loop import (
    LOOP_ALL_DESC,
    LOOP_DESTROY_DESC,
    LOOP_ENTRY_INFO_DESC,
    LOOP_LOOPS_DESC,
    LOOP_POST_DESC,
    LOOP_POST_WAIT_DESC,
    LOOP_START_DESC,
    LOOP_STOP_DESC,
)


class YomkEventLoop(YomkService):
    # 事件循环内置服务：链式 builder 的全部终结都经 api_request 到达本域端点。
    # 诊断契约：not-found 一律 WARN 并携带具体循环名；unpack 失败不打诊断；
    # 循环未运行只经返回码体现；成功路径无诊断。
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/YomkEventLoop")
        self._event_loop = {}
        self._event_loop_mutex = rwlock.RWLockFair()

    def init(self):
        self.install_func("/start", self.start, EventLoopOpts.TYPE_NAME,
                          LOOP_START_DESC)
        self.install_func("/stop", self.stop, String.TYPE_NAME, LOOP_STOP_DESC)
        self.install_func("/post", self.post, EventOpts.TYPE_NAME, LOOP_POST_DESC)
        self.install_func("/post_wait", self.post_wait, EventOpts.TYPE_NAME,
                          LOOP_POST_WAIT_DESC)
        self.install_func("/destroy", self.destroy, String.TYPE_NAME,
                          LOOP_DESTROY_DESC)
        # 调试内省接口，端点挂在本服务 funcMap
        self.install_func("/loops", self.loops, "", LOOP_LOOPS_DESC)
        self.install_func("/entry_info", self.entry_info, EventLoopLocator.TYPE_NAME,
                          LOOP_ENTRY_INFO_DESC)
        self.install_func("/all", self.list_all, "", LOOP_ALL_DESC)
        return 0

    def _not_found(self, loop_name):
        # not-found 契约：WARN 携具体名 + 同串 Response（stop/destroy/post/
        # post_wait/entryInfo 五处共用）
        diag_warn("event loop '" + loop_name + "' does not exist")
        return Response(ResStatus.Failed,
                        "event loop '" + loop_name + "' does not exist")

    def start(self, msg):
        r = unpack(msg, EventLoopOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 空名是合法 map 键
        with self._event_loop_mutex.gen_wlock():
            if r.msg.event_loop_name in self._event_loop:
                # 已存在仅重启，不重设默认函数
                self._event_loop[r.msg.event_loop_name].start()
                return Response(ResStatus.Succeeded, "event loop start success")
            event_loop = EventLoop()
            event_loop.set_default_service_func(
                r.msg.default_service_func, r.msg.msg_name)
            event_loop.start()
            self._event_loop[r.msg.event_loop_name] = event_loop
            return Response(ResStatus.Succeeded, "event loop start success")

    def stop(self, msg):
        r = unpack(msg, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        with self._event_loop_mutex.gen_rlock():
            if r.msg.value in self._event_loop:
                self._event_loop[r.msg.value].stop()
                return Response(ResStatus.Succeeded, "event loop stop success")
        return self._not_found(r.msg.value)

    def destroy(self, msg):
        r = unpack(msg, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        with self._event_loop_mutex.gen_wlock():
            if r.msg.value in self._event_loop:
                # 调底层 destroy（stop+清队列+释放等待者）后出表
                self._event_loop[r.msg.value].destroy()
                del self._event_loop[r.msg.value]
                return Response(ResStatus.Succeeded, "event loop destroy success")
        return self._not_found(r.msg.value)

    def post(self, msg):
        r = unpack(msg, EventOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)
        with self._event_loop_mutex.gen_rlock():
            loop = self._event_loop.get(r.msg.event_loop_name)
            if loop is None:
                return self._not_found(r.msg.event_loop_name)
            # 内层返回码映射：0 成功；其余（实际仅 2=循环未运行被拒，
            # 事件为空不可达）统一 Failed，文案携循环名。
            # 仅表示入队结果；执行结果经 EventOpts.on_done 回调恰一次
            rc = loop.post(r.msg)
            if rc != 0:
                return Response(
                    ResStatus.Failed,
                    "event loop '" + r.msg.event_loop_name
                    + "' not running, post rejected")
            return Response(ResStatus.Succeeded, "event loop post success")

    def post_wait(self, msg):
        r = unpack(msg, EventOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)
        with self._event_loop_mutex.gen_rlock():
            loop = self._event_loop.get(r.msg.event_loop_name)
            if loop is None:
                return self._not_found(r.msg.event_loop_name)
            # 内层返回码映射：0 成功（处理函数结果已写入 response）；其余统一
            # Failed（未入队未执行，不回传），文案携循环名。
            # 处理函数的执行结果原样上送（status/msg/data 均来自 handler
            # 或框架异常包装/丢弃终结文案，语义同 request）
            rc, response = loop.post_wait(r.msg)
            if rc != 0:
                return Response(
                    ResStatus.Failed,
                    "event loop '" + r.msg.event_loop_name
                    + "' not running, post wait rejected")
            return response

    def loops(self, msg):
        # 内省：列出全部事件循环名（sorted 字典序，
        # 同 FunctionPool names / ContextOpts keys 内省先例）
        with self._event_loop_mutex.gen_rlock():
            loop_names = sorted(self._event_loop.keys())
        return Response(ResStatus.Succeeded, "ok", StringArray(loop_names))

    def entry_info(self, msg):
        # 内省：单个事件循环元信息，收结构化 EventLoopLocator：unpack 失败返回
        # Failed；名称按字面量精确匹配、不做任何切分；采样数越界回退默认 3（不抛不崩）
        r = unpack(msg, EventLoopLocator)
        if not r:
            return Response(ResStatus.Failed, r.error)
        loop_name = r.msg.loop_name
        # 归一化采样数：非 int（含 bool）或超 2^64-1 上限回退默认 3，与全量内省缺省一致
        tag_count = 3
        if isinstance(r.msg.tag_count, int) and not isinstance(r.msg.tag_count, bool) \
                and 0 <= r.msg.tag_count <= 2 ** 64 - 1:
            tag_count = r.msg.tag_count

        with self._event_loop_mutex.gen_rlock():
            event_loop = self._event_loop.get(loop_name)
        if event_loop is None:
            return self._not_found(loop_name)

        # 命中：结构化快照，明确字段承载全部返回数据（msg 恒 "ok"，数据走 data）
        info = EventLoopEntryInfo(loop_name)
        event_loop.info_snapshot(info, tag_count)
        return Response(ResStatus.Succeeded, "ok", info)

    def list_all(self, msg):
        # 内省：全部事件循环元信息，锁内拷贝快照、锁外逐循环取结构化快照
        # （msg 恒 "ok"，数据走 data；next_tags 取 3 条与单查缺省一致）
        with self._event_loop_mutex.gen_rlock():
            # key 取名序：sorted 字典序（同 loops() 先例）
            pairs = sorted(self._event_loop.items(), key=lambda kv: kv[0])
        infos = []
        for name, loop in pairs:
            info = EventLoopEntryInfo(name)
            loop.info_snapshot(info, 3)
            infos.append(info)
        return Response(ResStatus.Succeeded, "ok", EventLoopEntryInfoList(infos))

    def deinit(self):
        # 收尾残留 loop：写锁内快照并清表，锁外逐个 destroy
        # （stop+清队列+释放等待者）；锁外清理模式与 shutdown 先例一致
        with self._event_loop_mutex.gen_wlock():
            loops = list(self._event_loop.values())
            self._event_loop.clear()
        for loop in loops:
            loop.destroy()
