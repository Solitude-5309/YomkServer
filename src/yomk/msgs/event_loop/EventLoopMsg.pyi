from typing import Any, Callable, List, Optional
from yomk.msgs.YomkMsg import YomkMsg


class EventOpts(YomkMsg):
    event_loop_name: str
    msg: Optional[Any]
    service_func: Optional[Callable[[Any], Any]]
    tag: str
    on_done: Optional[Callable[[Any], None]]

    def __init__(
        self,
        event_loop_name: str = "",
        msg: Optional[Any] = None,
        func: Optional[Callable[[Any], Any]] = None,
        tag: str = "",
        on_done: Optional[Callable[[Any], None]] = None
    ) -> None: ...


class EventLoopOpts(YomkMsg):
    event_loop_name: str
    default_service_func: Optional[Callable[[Any], Any]]
    msg_name: str

    def __init__(
        self,
        event_loop_name: str = "",
        default_service_func: Optional[Callable[[Any], Any]] = None,
        msg_name: str = ""
    ) -> None: ...


class EventLoopLocator(YomkMsg):
    loop_name: str
    tag_count: int

    def __init__(self, loop_name: str = "", tag_count: int = 3) -> None: ...


class EventLoopEntryInfo(YomkMsg):
    loop_name: str
    running: bool
    pending: int
    has_default_func: bool
    msg_name: str
    next_tags: List[str]

    def __init__(self, loop_name: str = "", running: bool = False,
                 pending: int = 0, has_default_func: bool = False,
                 msg_name: str = "",
                 next_tags: Optional[List[str]] = None) -> None: ...


class EventLoopEntryInfoList(YomkMsg):
    items: List[EventLoopEntryInfo]

    def __init__(self, items: Optional[List[EventLoopEntryInfo]] = None) -> None: ...
