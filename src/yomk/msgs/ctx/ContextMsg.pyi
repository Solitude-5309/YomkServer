from enum import Enum
from typing import Callable, List, Optional
from yomk.msgs.YomkMsg import YomkMsg


class ContextOpts(YomkMsg):
    key: str
    value: Optional[YomkMsg]
    group: str

    def __init__(self, key: str = "", value: Optional[YomkMsg] = None,
                 group: str = "main") -> None: ...


class ContextEntryInfo(YomkMsg):
    key: str
    type_name: str
    enable_checker: bool
    monitor_count: int
    async_monitor_count: int
    group: str

    def __init__(self, key: str = "", type_name: str = "",
                 enable_checker: bool = False, monitor_count: int = 0,
                 async_monitor_count: int = 0,
                 group: str = "main") -> None: ...


class CheckStatus(Enum):
    eAccept = 0
    eReject = 1


class ContextChecker(YomkMsg):
    key: str
    check_func: Optional[Callable[[ContextOpts], CheckStatus]]
    group: str

    def __init__(self, key: str = "",
                 check_func: Optional[Callable[[ContextOpts], CheckStatus]] = None,
                 group: str = "main") -> None: ...


class ContextMonitor(YomkMsg):
    key: str
    monitor_func: Optional[Callable[[ContextOpts], None]]
    enable_async: bool
    group: str

    def __init__(self, key: str = "",
                 monitor_func: Optional[Callable[[ContextOpts], None]] = None,
                 enable_async: bool = False,
                 group: str = "main") -> None: ...


class ContextLocator(YomkMsg):
    group: str
    key: str

    def __init__(self, group: str = "main", key: str = "") -> None: ...


class ContextGroupInfo(YomkMsg):
    group_name: str
    keys: List[ContextEntryInfo]
    checker_enabled: bool
    monitor_enabled: bool

    def __init__(self, group_name: str = "",
                 keys: Optional[List[ContextEntryInfo]] = None,
                 checker_enabled: bool = False,
                 monitor_enabled: bool = False) -> None: ...


class ContextEntryInfoList(YomkMsg):
    items: list[ContextEntryInfo]

    def __init__(self, items: list[ContextEntryInfo] | None = None) -> None: ...


class ContextGroupInfoList(YomkMsg):
    items: list[ContextGroupInfo]

    def __init__(self, items: list[ContextGroupInfo] | None = None) -> None: ...
