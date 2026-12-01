"""Event loop domain payloads.

事件循环域消息：投递事件、启动配置、单查与内省条目。
"""

from yomk.msgs.YomkMsg import YomkMsg


class EventOpts(YomkMsg):
    """Event post payload: user-supplied inputs only.

    事件投递载荷：仅用户输入（循环名 / 数据 / 单次处理器 / tag / 可选完成回调）；
    运行时状态（事件 id、合并后处理器）存放于事件循环内部执行单元，不上 wire。
    """

    def __init__(self, loop_name="", msg=None, func=None, tag="", on_done_func=None):
        # 事件数据任意类型；处理器自行决定是否 unpack / 守卫。
        # on_done_func 仅为异步 post 的完成回调（可空 = 丢弃结果）；与 post_wait 互斥
        self.loop_name = loop_name
        self.msg = msg
        self.handle_func = func
        self.tag = tag
        self.on_done_func = on_done_func


class EventLoopOpts(YomkMsg):
    """Start options payload: loop name, default handler and expected message type.

    启动配置载荷：循环名、默认处理函数与期望消息类型。
    """

    def __init__(self, loop_name="", default_handle_func=None, msg_name=""):
        self.loop_name = loop_name
        self.default_handle_func = default_handle_func
        self.msg_name = msg_name


class EventLoopLocator(YomkMsg):
    """Single loop query payload: name plus head-tag sample count.

    单循环查询载荷：循环名与队头 tag 采样数。
    """

    def __init__(self, loop_name="", tag_count=3):
        self.loop_name = loop_name   # 字面量精确匹配
        self.tag_count = tag_count   # 队头采样条数，缺省 3


class EventLoopEntryInfo(YomkMsg):
    """Loop introspection entry: running state, backlog, default handler and head tags.

    循环内省条目：运行态、积压数、默认函数与队头 tag。
    """

    def __init__(self, loop_name="", running=False, pending_count=0,
                 has_default_handle_func=False, msg_name="", next_tags=None):
        self.loop_name = loop_name
        self.running = running
        self.pending_count = pending_count
        self.has_default_handle_func = has_default_handle_func
        self.msg_name = msg_name
        self.next_tags = next_tags if next_tags is not None else []  # 空串保留原值


class EventLoopEntryInfoList(YomkMsg):
    """List payload of EventLoopEntryInfo.

    EventLoopEntryInfo 清单载荷。
    """

    def __init__(self, items=None):
        self.items = items if items is not None else []
