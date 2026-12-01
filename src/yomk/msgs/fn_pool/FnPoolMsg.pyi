from typing import Any, Callable, Optional
from yomk.msgs.YomkMsg import YomkMsg


class FunctionEntryInfo(YomkMsg):
    func_name: str
    msg_name: str
    description: str

    def __init__(
        self,
        func_name: str = "",
        msg_name: str = "",
        description: str = "",
    ) -> None: ...


class FunctionOpts(YomkMsg):
    name: str
    func: Optional[Callable[[Any], Any]]
    msg_name: str
    description: str

    def __init__(self, name: str, func: Optional[Callable[[Any], Any]],
                 msg_name: str = "", description: str = "") -> None: ...


class FunctionCaller(YomkMsg):
    name: str
    msg: Optional[YomkMsg]

    def __init__(self, name: str, msg: Optional[YomkMsg]) -> None: ...


class FunctionEntryInfoList(YomkMsg):
    items: list[FunctionEntryInfo]

    def __init__(self, items: list[FunctionEntryInfo] | None = None) -> None: ...
