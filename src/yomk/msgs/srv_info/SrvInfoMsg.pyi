from typing import List, Optional

from yomk.msgs.fn_pool import FunctionEntryInfo
from yomk.msgs.YomkMsg import YomkMsg


class ServiceInfo(YomkMsg):
    service_name: str
    funcs: List[FunctionEntryInfo]

    def __init__(self, service_name: str = "",
                 funcs: Optional[List[FunctionEntryInfo]] = None) -> None: ...


class ServiceInfoList(YomkMsg):
    items: list[ServiceInfo]

    def __init__(self, items: list[ServiceInfo] | None = None) -> None: ...
