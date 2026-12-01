from typing import Callable, Optional
from yomk.msgs.YomkMsg import YomkMsg


class LogFileOpts(YomkMsg):
    logger_name: str
    dir: str

    def __init__(self, logger_name: str = "", dir: str = "") -> None: ...


class LogOpts(YomkMsg):
    eTrace: int
    eDebug: int
    eInfo: int
    eWarn: int
    eError: int
    eFatal: int

    level: int
    content: str
    logger_name: str
    tag: str

    def __init__(self, level: int = 2, content: str = "",
                 logger_name: str = "", tag: str = "") -> None: ...


class ConsoleLogProxy(YomkMsg):
    console_log_proxy_func: Optional[Callable[[LogOpts], bool]]

    def __init__(self, console_log_proxy_func: Optional[Callable[[LogOpts], bool]] = None) -> None: ...


class FileLogProxy(YomkMsg):
    file_log_proxy_func: Optional[Callable[[LogOpts], bool]]

    def __init__(self, file_log_proxy_func: Optional[Callable[[LogOpts], bool]] = None) -> None: ...


class LoggerLocator(YomkMsg):
    logger_name: str
    type: str

    def __init__(self, logger_name: str = "", type: str = "") -> None: ...


class LoggerStatus(YomkMsg):
    trace_on: bool
    debug_on: bool
    info_on: bool
    warn_on: bool
    error_on: bool
    fatal_on: bool
    proxy_on: bool

    def __init__(self, trace_on: bool = False, debug_on: bool = False,
                 info_on: bool = False, warn_on: bool = False,
                 error_on: bool = False, fatal_on: bool = False,
                 proxy_on: bool = False) -> None: ...


class LoggerEntryInfo(YomkMsg):
    logger_name: str
    type: str
    dir: str
    logger_status: LoggerStatus

    def __init__(self, logger_name: str = "", type: str = "",
                 dir: str = "",
                 logger_status: Optional[LoggerStatus] = None) -> None: ...


class LoggerEntryInfoList(YomkMsg):
    items: list[LoggerEntryInfo]

    def __init__(self, items: list[LoggerEntryInfo] | None = None) -> None: ...
