from enum import Enum
from typing import Any
from yomk.msgs.YomkMsg import YomkMsg


class ResStatus(Enum):
    Succeeded = 0
    Failed = 1
    Invalid = -1


class Response(YomkMsg):
    status: ResStatus
    msg: str
    data: Any

    def __init__(
        self,
        status: ResStatus = ResStatus.Invalid,
        msg: str = "",
        data: Any = None,
    ) -> None: ...
