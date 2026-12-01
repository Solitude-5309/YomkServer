from typing import Any, Callable, Optional

from yomk.msgs.event_loop import EventOpts as EventOpts
from yomk.msgs.event_loop import EventLoopEntryInfo
from yomk.msgs.server import Response


class Event:
    _event_id: int
    _loop_name: str
    _msg: Optional[Any]
    _handler: Optional[Callable[[Any], Any]]
    _tag: str
    _on_done: Optional[Callable[[Response], None]]

    def __init__(self, opts: EventOpts) -> None: ...


class EventLoop:
    _event_queue: Any
    _queue_mutex: Any
    _condition: Any
    _thread: Any
    _running: bool
    _event_id: int
    _default_service_func: Optional[Callable[[Any], Any]]
    _default_msg_name: str

    def __init__(self) -> None: ...
    def set_default_service_func(self, func: Optional[Callable[[Any], Any]],
                                 msg_name: str = "") -> None: ...
    def run(self) -> None: ...
    def start(self) -> int: ...
    def stop(self) -> int: ...
    def destroy(self) -> int: ...
    def __del__(self) -> None: ...
    def post(self, opts: EventOpts) -> int: ...
    def post_wait(self, opts: EventOpts) -> "tuple[int, Optional[Response]]": ...
    def info_snapshot(self, info: EventLoopEntryInfo, tag_count: int) -> None: ...
