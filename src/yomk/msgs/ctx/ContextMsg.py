"""Context domain payloads.

ctx 域消息：组名 group 恒为构造参数最后一位，缺省 "main"。
"""

from enum import Enum
from yomk.msgs.YomkMsg import YomkMsg, require_msg_instance


class ContextOpts(YomkMsg):
    """ContextOpts create/set payload: key, value and owning group.

    上下文创建/写值载荷：键、值包与所属组；值必须是消息实例或 None（空值）。
    """

    def __init__(self, key="", value=None, group="main"):
        if value is not None:
            require_msg_instance(value, "ContextOpts.value")
        self.key = key
        self.value = value
        self.group = group


class ContextEntryInfo(YomkMsg):
    """Introspection entry of one context key.

    单个上下文键的内省条目：类型名、门控与监听计数。
    """

    def __init__(self, key="", type_name="", enable_checker=False,
                 monitor_count=0, async_monitor_count=0, group="main"):
        self.key = key
        # 默认空串；生成路径 _type_name_of(None) 归一 "null"
        self.type_name = type_name
        self.enable_checker = enable_checker
        self.monitor_count = monitor_count
        self.async_monitor_count = async_monitor_count
        self.group = group


class CheckStatus(Enum):
    """Checker verdict: Accept lets the write through, Reject blocks it.

    校验裁决：Accept 放行，Reject 拒绝。
    """

    eAccept = 0
    eReject = 1


class ContextChecker(YomkMsg):
    """Key-level checker payload.

    键级校验回调载荷：键、回调与所属组。
    """

    def __init__(self, key="", check_func=None, group="main"):
        self.key = key
        self.check_func = check_func
        self.group = group


class ContextMonitor(YomkMsg):
    """Key-level monitor payload: callback plus sync/async delivery flag.

    键级监听载荷：回调与同步/异步投递标志相互正交。
    """

    def __init__(self, key="", monitor_func=None, enable_async=False, group="main"):
        self.key = key
        self.monitor_func = monitor_func
        self.enable_async = enable_async
        self.group = group


class ContextLocator(YomkMsg):
    """Group plus key addressing payload shared by destroy and key info.

    destroy 与 key 查询共用的组+键寻址载荷。
    """

    def __init__(self, group="main", key=""):
        self.group = group
        self.key = key


class ContextGroupInfo(YomkMsg):
    """One group with all its key introspection entries: gating switches and per-key entries.

    单个组及其全部键的内省条目：组级门控开关与逐键条目（元素 ContextEntryInfo）。
    """

    def __init__(self, group_name="", keys=None, checker_enabled=False,
                 monitor_enabled=False):
        self.group_name = group_name
        # 元素 ContextEntryInfo；键表显式 sorted（字典序）
        self.keys = keys if keys is not None else []
        self.checker_enabled = checker_enabled  # 组级 checker 总闸态
        self.monitor_enabled = monitor_enabled  # 组级 monitor 总闸态


class ContextEntryInfoList(YomkMsg):
    """List payload of ContextEntryInfo.

    ContextEntryInfo 清单载荷。
    """

    def __init__(self, items=None):
        self.items = items if items is not None else []


class ContextGroupInfoList(YomkMsg):
    """List payload of ContextGroupInfo.

    ContextGroupInfo 清单载荷。
    """

    def __init__(self, items=None):
        self.items = items if items is not None else []
