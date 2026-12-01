"""Function pool domain payloads.

函数池域消息：注册载荷、调用载荷与内省条目。
"""

from yomk.msgs.YomkMsg import YomkMsg


class FunctionEntryInfo(YomkMsg):
    """FunctionOpts introspection entry.

    函数内省条目：函数名、期望消息类型与说明。
    """

    def __init__(self, func_name="", msg_name="", description=""):
        self.func_name = func_name
        self.msg_name = msg_name
        self.description = description


class FunctionOpts(YomkMsg):
    """FunctionOpts registration payload.

    函数注册载荷：名、回调、期望消息类型与说明。
    """

    def __init__(self, name, func, msg_name="", description=""):
        self.name = name
        self.func = func
        self.msg_name = msg_name
        self.description = description


class FunctionCaller(YomkMsg):
    """FunctionOpts call payload.

    函数调用载荷：函数名与入参。
    """

    def __init__(self, name, msg):
        # 调用入参任意类型；被调函数自行决定是否 unpack / 守卫
        self.name = name
        self.msg = msg


class FunctionEntryInfoList(YomkMsg):
    """List payload of FunctionEntryInfo.

    FunctionEntryInfo 清单载荷。
    """

    def __init__(self, items=None):
        self.items = items if items is not None else []
