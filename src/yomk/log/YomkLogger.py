import threading
from typing import TYPE_CHECKING

from readerwriterlock import rwlock

from yomk._diag import error as diag_error
from yomk._diag import warn as diag_warn
from yomk.log.ConsoleLogger import ConsoleLogger
from yomk.log.FileLogger import FileLogger
from yomk.msgs.log import (
    ConsoleLogProxy,
    FileLogProxy,
    LogFileOpts,
    LogOpts,
    LoggerEntryInfo,
    LoggerEntryInfoList,
    LoggerLocator,
    LoggerStatus,
)
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.std_msg import String, StringArray
from yomk.msgs.YomkMsg import unpack
from yomk.server import YomkService
from yomk.url.log import (
    LOG_ALL_DESC,
    LOG_CONSOLE_GLOBAL_STATE_DESC,
    LOG_CONSOLE_LOG_DESC,
    LOG_CREATE_FILE_LOGGER_DESC,
    LOG_DISABLE_CONSOLE_LOG_BY_LEVEL_DESC,
    LOG_DISABLE_FILE_LOG_BY_LEVEL_DESC,
    LOG_ENABLE_CONSOLE_LOG_BY_LEVEL_DESC,
    LOG_ENABLE_FILE_LOG_BY_LEVEL_DESC,
    LOG_ENTRY_INFO_DESC,
    LOG_FILE_GLOBAL_STATE_DESC,
    LOG_FILE_LOG_DESC,
    LOG_FLUSH_FILE_LOGGER_DESC,
    LOG_LOGGERS_DESC,
    LOG_REMOVE_FILE_LOGGER_DESC,
    LOG_SET_CONSOLE_LOG_PROXY_DESC,
    LOG_SET_FILE_LOG_PROXY_DESC,
)

if TYPE_CHECKING:
    from yomk.server import YomkServer


class YomkLogger(YomkService):
    # 日志模块服务：16 端点装配序与契约消息为固定对外契约。端点载荷形参一律无注解
    # （Cython 会把注解编译为边界 TypeError，先于运行时守卫抛出，误用载荷须走 unpack
    # 的契约 Response）。诊断分级：WARN = 空参自愈/误用降级，ERROR = 框架/IO 失败；
    # 失败路径不再重复打诊断（Response.msg 已携带同信息）。
    # 锁序：嵌套双读仅 list_all，一律 console 表 -> file 表，全仓无反向嵌套点，
    # 新增嵌套须沿用此序；两把 proxy 锁为叶子锁，临界区内不得获取其他锁。
    # 两表为 dict（插入序），内省输出一律显式 sorted。
    def __init__(self, server: "YomkServer"):
        super().__init__(server)
        self.set_name("/YomkLogger")
        self._console_loggers = {"main": ConsoleLogger()}
        self._console_loggers_mutex = rwlock.RWLockFair()
        self._file_loggers = {}
        self._file_loggers_mutex = rwlock.RWLockFair()
        self._show_console_trace_log = True
        self._show_console_debug_log = True
        self._show_console_info_log = True
        self._show_console_warning_log = True
        self._show_console_error_log = True
        self._show_console_fatal_log = True
        # 文件日志全局主闸（第一层）：与控制台主闸相互独立，输出取主闸×逐器两层 AND；
        # 逐器门控随 FileLogger sink 自持（第二层）
        self._show_file_trace_log = True
        self._show_file_debug_log = True
        self._show_file_info_log = True
        self._show_file_warning_log = True
        self._show_file_error_log = True
        self._show_file_fatal_log = True
        # proxy 字段专属锁：锁内拷贝快照、锁外调用回调，避免持锁重入；控制台与文件
        # 两套代理互不共锁，各自独立
        self._console_log_proxy_mutex = threading.Lock()
        self._console_log_proxy = False
        self._console_log_proxy_func = None
        # 文件日志全局代理（与控制台代理相互独立，语义对称）；proxy 字段专属锁同上
        self._file_log_proxy_mutex = threading.Lock()
        self._file_log_proxy = False
        self._file_log_proxy_func = None

    def init(self):
        self.install_func("/set_console_log_proxy",
                          self.set_console_log_proxy, ConsoleLogProxy.TYPE_NAME,
                          LOG_SET_CONSOLE_LOG_PROXY_DESC)
        self.install_func("/set_file_log_proxy",
                          self.set_file_log_proxy, FileLogProxy.TYPE_NAME,
                          LOG_SET_FILE_LOG_PROXY_DESC)
        self.install_func("/console_log", self.console_log, LogOpts.TYPE_NAME,
                          LOG_CONSOLE_LOG_DESC)
        self.install_func("/create_file_logger",
                          self.create_file_logger, LogFileOpts.TYPE_NAME,
                          LOG_CREATE_FILE_LOGGER_DESC)
        self.install_func("/file_log", self.file_log, LogOpts.TYPE_NAME,
                          LOG_FILE_LOG_DESC)
        self.install_func("/flush_file_logger", self.flush_file_logger, String.TYPE_NAME,
                          LOG_FLUSH_FILE_LOGGER_DESC)
        self.install_func("/remove_file_logger", self.remove_file_logger, String.TYPE_NAME,
                          LOG_REMOVE_FILE_LOGGER_DESC)
        self.install_func("/disable_console_log_by_level",
                          self.disable_console_log_by_level, LogOpts.TYPE_NAME,
                          LOG_DISABLE_CONSOLE_LOG_BY_LEVEL_DESC)
        self.install_func("/enable_console_log_by_level",
                          self.enable_console_log_by_level, LogOpts.TYPE_NAME,
                          LOG_ENABLE_CONSOLE_LOG_BY_LEVEL_DESC)
        # 调试内省接口，端点挂在本服务 functions 表；/loggers、/entry_info 均传类型参数
        self.install_func("/loggers", self.loggers, String.TYPE_NAME,
                          LOG_LOGGERS_DESC)
        self.install_func("/entry_info", self.entry_info, LoggerLocator.TYPE_NAME,
                          LOG_ENTRY_INFO_DESC)
        self.install_func("/all", self.list_all, "", LOG_ALL_DESC)
        self.install_func("/console_global_state", self.console_global_state, "",
                          LOG_CONSOLE_GLOBAL_STATE_DESC)
        self.install_func("/disable_file_log_by_level",
                          self.disable_file_log_by_level, LogOpts.TYPE_NAME,
                          LOG_DISABLE_FILE_LOG_BY_LEVEL_DESC)
        self.install_func("/enable_file_log_by_level",
                          self.enable_file_log_by_level, LogOpts.TYPE_NAME,
                          LOG_ENABLE_FILE_LOG_BY_LEVEL_DESC)
        self.install_func("/file_global_state", self.file_global_state, "",
                          LOG_FILE_GLOBAL_STATE_DESC)
        return 0

    def console_log(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 值语义：空名兜底在副本上进行（unpack 返回的是调用方对象本体，
        # 原地改写会污染调用方句柄——对齐 main consoleLog clone 修复）
        log_msg = r.msg.clone()
        if not log_msg.logger_name:
            # 空名自愈：WARN + 兜底 main
            diag_warn("console logger name is empty, use main")
            log_msg.logger_name = "main"

        # 锁内拷贝 proxy 快照，锁外调用回调（避免用户回调持锁重入）；
        # 代理收到的是值语义副本（对齐 main：框架只向外递交只读快照）
        with self._console_log_proxy_mutex:
            proxy_enabled = self._console_log_proxy
            proxy_func = self._console_log_proxy_func
        if proxy_enabled and proxy_func and not proxy_func(log_msg):
            return Response(ResStatus.Succeeded, "ok")

        # 双检锁：读锁 miss 后升级写锁二次查找，logger 引用拷出锁外使用
        console_logger = None
        with self._console_loggers_mutex.gen_rlock():
            found = self._console_loggers.get(log_msg.logger_name)
            if found is not None:
                console_logger = found
        if console_logger is None:
            with self._console_loggers_mutex.gen_wlock():
                console_logger = self._console_loggers.get(log_msg.logger_name)
                if console_logger is None:
                    new_logger = ConsoleLogger()
                    new_logger.set_name(log_msg.logger_name)
                    self._console_loggers[log_msg.logger_name] = new_logger
                    console_logger = new_logger

        if log_msg.level == LogOpts.eTrace:
            if self._show_console_trace_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        elif log_msg.level == LogOpts.eDebug:
            if self._show_console_debug_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        elif log_msg.level == LogOpts.eInfo:
            if self._show_console_info_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        elif log_msg.level == LogOpts.eWarn:
            if self._show_console_warning_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        elif log_msg.level == LogOpts.eError:
            if self._show_console_error_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        elif log_msg.level == LogOpts.eFatal:
            if self._show_console_fatal_log:
                console_logger.log(log_msg.level, log_msg.tag, log_msg.content)
        else:
            diag_warn("unknown log level " + str(log_msg.level) +
                      ", fallback to Info")
            if self._show_console_info_log:
                console_logger.log(LogOpts.eInfo, log_msg.tag, log_msg.content)

        # 成功文案不带尾句号（机器消费惯例）
        return Response(ResStatus.Succeeded, "success")

    def set_console_log_proxy(self, msg):
        r = unpack(msg, ConsoleLogProxy)
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 与 console_log 读侧互斥；传 None 即卸载 proxy、恢复默认输出；两字段同锁一致更新
        with self._console_log_proxy_mutex:
            self._console_log_proxy_func = r.msg.console_log_proxy_func
            self._console_log_proxy = self._console_log_proxy_func is not None
        return Response(ResStatus.Succeeded, "success")

    def set_file_log_proxy(self, msg):
        r = unpack(msg, FileLogProxy)
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 与 file_log 读侧互斥；传 None 即卸载 proxy、恢复默认落盘；两字段同锁一致更新
        with self._file_log_proxy_mutex:
            self._file_log_proxy_func = r.msg.file_log_proxy_func
            self._file_log_proxy = self._file_log_proxy_func is not None
        return Response(ResStatus.Succeeded, "success")

    def create_file_logger(self, msg):
        r = unpack(msg, LogFileOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 空名/空目录拒绝：Invalid（参数无效惯例，msg 已携带信息不打诊断）
        if not r.msg.logger_name:
            return Response(ResStatus.Invalid, "logger name is empty")
        if not r.msg.dir:
            return Response(ResStatus.Invalid, "logger dir is empty")

        # 全程持独占锁
        with self._file_loggers_mutex.gen_wlock():
            if r.msg.logger_name in self._file_loggers:
                return Response(ResStatus.Failed,
                                "logger '" + r.msg.logger_name + "' already exists")

            file_logger = FileLogger()
            file_logger.set_name(r.msg.logger_name)
            file_logger.set_dir(r.msg.dir)
            if not file_logger.init():
                # 框架/IO 失败：ERROR 诊断 + Failed 同串 Response
                diag_error("init file logger '" +
                           r.msg.logger_name + "' failed")
                return Response(ResStatus.Failed,
                                "init file logger '" + r.msg.logger_name + "' failed")
            self._file_loggers[r.msg.logger_name] = file_logger

        return Response(ResStatus.Succeeded, "success")

    def file_log(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        if not r.msg.logger_name:
            return Response(ResStatus.Failed, "file logger name is empty")

        # 锁内拷贝文件代理快照，锁外调用回调（与 console_log 同款模式，避免用户回调持锁重入）；
        # 代理先于表查找、主闸与逐器门控（未知名在拦截态下同样被短路，语义与 console 一致）
        with self._file_log_proxy_mutex:
            proxy_enabled = self._file_log_proxy
            proxy_func = self._file_log_proxy_func
        if proxy_enabled and proxy_func and not proxy_func(r.msg):
            return Response(ResStatus.Succeeded, "ok")

        with self._file_loggers_mutex.gen_rlock():
            file_logger = self._file_loggers.get(r.msg.logger_name)
            if file_logger is None:
                return Response(ResStatus.Failed,
                                "file logger '" + r.msg.logger_name + "' not found")

            if r.msg.level == LogOpts.eTrace:
                if self._show_file_trace_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            elif r.msg.level == LogOpts.eDebug:
                if self._show_file_debug_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            elif r.msg.level == LogOpts.eInfo:
                if self._show_file_info_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            elif r.msg.level == LogOpts.eWarn:
                if self._show_file_warning_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            elif r.msg.level == LogOpts.eError:
                if self._show_file_error_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            elif r.msg.level == LogOpts.eFatal:
                if self._show_file_fatal_log:
                    file_logger.log(r.msg.level, r.msg.tag, r.msg.content)
            else:
                diag_warn("unknown log level " + str(r.msg.level) +
                          ", fallback to Info")
                if self._show_file_info_log:
                    file_logger.log(LogOpts.eInfo, r.msg.tag, r.msg.content)

        return Response(ResStatus.Succeeded, "success")

    def flush_file_logger(self, msg):
        r = unpack(msg, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        with self._file_loggers_mutex.gen_rlock():
            file_logger = self._file_loggers.get(r.msg.value)
            if file_logger is None:
                return Response(ResStatus.Failed,
                                "file logger '" + r.msg.value + "' not found")
            file_logger.write()

        return Response(ResStatus.Succeeded, "success")

    def remove_file_logger(self, msg):
        r = unpack(msg, String)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 空名拒绝（同 create_file_logger 惯例）
        if not r.msg.value:
            return Response(ResStatus.Invalid, "logger name is empty")

        # 分段持锁不嵌套：删除无需跨表原子快照，同时持两把写锁会阻塞全部日志写入
        deleted_console = 0
        with self._console_loggers_mutex.gen_wlock():
            if r.msg.value in self._console_loggers:
                del self._console_loggers[r.msg.value]
                deleted_console = 1

        # 锁内拷出、锁外释放最后引用：FileLogger __del__ 落盘 I/O 不阻塞日志写入
        deleted_file = 0
        removed_file = None
        with self._file_loggers_mutex.gen_wlock():
            removed_file = self._file_loggers.pop(r.msg.value, None)
            if removed_file is not None:
                deleted_file = 1
        removed_file = None   # 显式释放触发 __del__ 自动 write（缓冲内容不丢）

        if deleted_console == 0 and deleted_file == 0:
            return Response(ResStatus.Failed, "logger '" + r.msg.value + "' not found")

        # 不删除磁盘上的 .log 文件（清理归调用方）
        return Response(
            ResStatus.Succeeded,
            "removed console:" + str(deleted_console) + " file:" + str(deleted_file))

    def disable_console_log_by_level(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 具名请求：逐器门控路径（写第二层，不触碰全局主闸；未命中 Failed 不惰性创建）
        if r.msg.logger_name:
            return self.set_named_console_level(
                r.msg.logger_name, r.msg.level, False)

        # 空名 = 全局主闸路径（与既有语义一致）
        if r.msg.level == LogOpts.eTrace:
            self._show_console_trace_log = False
        elif r.msg.level == LogOpts.eInfo:
            self._show_console_info_log = False
        elif r.msg.level == LogOpts.eWarn:
            self._show_console_warning_log = False
        elif r.msg.level == LogOpts.eError:
            self._show_console_error_log = False
        elif r.msg.level == LogOpts.eFatal:
            self._show_console_fatal_log = False
        elif r.msg.level == LogOpts.eDebug:
            self._show_console_debug_log = False
        else:
            diag_warn("unknown log level " + str(r.msg.level) +
                      ", turn off ignored")

        return Response(ResStatus.Succeeded, "success")

    def enable_console_log_by_level(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 具名请求：逐器门控路径（写第二层，不触碰全局主闸；未命中 Failed 不惰性创建）
        if r.msg.logger_name:
            return self.set_named_console_level(
                r.msg.logger_name, r.msg.level, True)

        # 空名 = 全局主闸路径（与既有语义一致）
        if r.msg.level == LogOpts.eTrace:
            self._show_console_trace_log = True
        elif r.msg.level == LogOpts.eInfo:
            self._show_console_info_log = True
        elif r.msg.level == LogOpts.eWarn:
            self._show_console_warning_log = True
        elif r.msg.level == LogOpts.eError:
            self._show_console_error_log = True
        elif r.msg.level == LogOpts.eFatal:
            self._show_console_fatal_log = True
        elif r.msg.level == LogOpts.eDebug:
            self._show_console_debug_log = True
        else:
            diag_warn("unknown log level " + str(r.msg.level) +
                      ", turn on ignored")
        return Response(ResStatus.Succeeded, "success")

    def set_named_console_level(self, logger_name, level, on):
        # 具名开关唯一写入口：表读锁内查找拷引用出锁、锁外 set_level_on
        # （单锁；未命中 Failed 不惰性创建，不触碰全局主闸）
        with self._console_loggers_mutex.gen_rlock():
            console_logger = self._console_loggers.get(logger_name)
            if console_logger is None:
                return Response(ResStatus.Failed,
                                "console logger '" + logger_name +
                                "' not found")

        if level == LogOpts.eTrace:
            console_logger.set_level_on(LogOpts.eTrace, on)
        elif level == LogOpts.eInfo:
            console_logger.set_level_on(LogOpts.eInfo, on)
        elif level == LogOpts.eWarn:
            console_logger.set_level_on(LogOpts.eWarn, on)
        elif level == LogOpts.eError:
            console_logger.set_level_on(LogOpts.eError, on)
        elif level == LogOpts.eFatal:
            console_logger.set_level_on(LogOpts.eFatal, on)
        elif level == LogOpts.eDebug:
            console_logger.set_level_on(LogOpts.eDebug, on)
        else:
            diag_warn("unknown log level " + str(level) +
                      ", turn " + ("on" if on else "off") + " ignored")
        return Response(ResStatus.Succeeded, "success")

    def disable_file_log_by_level(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 具名请求：逐器门控路径（写第二层，不触碰全局主闸；未命中 Failed 不惰性创建）
        if r.msg.logger_name:
            return self.set_named_file_level(
                r.msg.logger_name, r.msg.level, False)

        # 空名 = 全局主闸路径（与控制台侧双模式语义对称）
        if r.msg.level == LogOpts.eTrace:
            self._show_file_trace_log = False
        elif r.msg.level == LogOpts.eInfo:
            self._show_file_info_log = False
        elif r.msg.level == LogOpts.eWarn:
            self._show_file_warning_log = False
        elif r.msg.level == LogOpts.eError:
            self._show_file_error_log = False
        elif r.msg.level == LogOpts.eFatal:
            self._show_file_fatal_log = False
        elif r.msg.level == LogOpts.eDebug:
            self._show_file_debug_log = False
        else:
            diag_warn("unknown log level " + str(r.msg.level) +
                      ", turn off ignored")

        return Response(ResStatus.Succeeded, "success")

    def enable_file_log_by_level(self, msg):
        r = unpack(msg, LogOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 具名请求：逐器门控路径（写第二层，不触碰全局主闸；未命中 Failed 不惰性创建）
        if r.msg.logger_name:
            return self.set_named_file_level(
                r.msg.logger_name, r.msg.level, True)

        # 空名 = 全局主闸路径（与控制台侧双模式语义对称）
        if r.msg.level == LogOpts.eTrace:
            self._show_file_trace_log = True
        elif r.msg.level == LogOpts.eInfo:
            self._show_file_info_log = True
        elif r.msg.level == LogOpts.eWarn:
            self._show_file_warning_log = True
        elif r.msg.level == LogOpts.eError:
            self._show_file_error_log = True
        elif r.msg.level == LogOpts.eFatal:
            self._show_file_fatal_log = True
        elif r.msg.level == LogOpts.eDebug:
            self._show_file_debug_log = True
        else:
            diag_warn("unknown log level " + str(r.msg.level) +
                      ", turn on ignored")
        return Response(ResStatus.Succeeded, "success")

    def set_named_file_level(self, logger_name, level, on):
        # 文件侧具名开关唯一写入口：表读锁内查找拷引用出锁、锁外 set_level_on
        # （单锁；未命中 Failed 不惰性创建，不触碰全局主闸）
        with self._file_loggers_mutex.gen_rlock():
            file_logger = self._file_loggers.get(logger_name)
            if file_logger is None:
                return Response(ResStatus.Failed,
                                "file logger '" + logger_name + "' not found")

        if level == LogOpts.eTrace:
            file_logger.set_level_on(LogOpts.eTrace, on)
        elif level == LogOpts.eInfo:
            file_logger.set_level_on(LogOpts.eInfo, on)
        elif level == LogOpts.eWarn:
            file_logger.set_level_on(LogOpts.eWarn, on)
        elif level == LogOpts.eError:
            file_logger.set_level_on(LogOpts.eError, on)
        elif level == LogOpts.eFatal:
            file_logger.set_level_on(LogOpts.eFatal, on)
        elif level == LogOpts.eDebug:
            file_logger.set_level_on(LogOpts.eDebug, on)
        else:
            diag_warn("unknown log level " + str(level) +
                      ", turn " + ("on" if on else "off") + " ignored")
        return Response(ResStatus.Succeeded, "success")

    def loggers(self, msg):
        r = unpack(msg, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        if r.msg.value == "console":
            # 单读锁遍历 console 表：纯名清单，不再嵌套双锁
            with self._console_loggers_mutex.gen_rlock():
                names = sorted(self._console_loggers)
        elif r.msg.value == "file":
            # 单读锁遍历 file 表：纯名清单，不再嵌套双锁
            with self._file_loggers_mutex.gen_rlock():
                names = sorted(self._file_loggers)
        else:
            return Response(ResStatus.Failed,
                            "unknown logger type '" + r.msg.value + "'")
        # 单表显式 sorted，字典序（python dict 为插入序，类头注释先例）
        return Response(ResStatus.Succeeded, "ok", StringArray(names))

    def current_console_state(self):
        # 取控制台全局主闸态（/console_global_state 返回体）：六个级别开关为独立
        # 原子读（组合本无原子快照保证），proxy 状态读侧与写侧互斥（叶子锁，
        # 独立作用域），不持任何表锁
        state = LoggerStatus(
            bool(self._show_console_trace_log), bool(
                self._show_console_debug_log),
            bool(self._show_console_info_log), bool(
                self._show_console_warning_log),
            bool(self._show_console_error_log), bool(self._show_console_fatal_log))
        with self._console_log_proxy_mutex:
            state.proxy_on = self._console_log_proxy
        return state

    def named_console_state(self, console_logger, proxy_on):
        # 取单条 console 条目状态：六级别为逐器门控层真值（is_level_on），
        # proxy_on 由调用点在表锁外取好传入（条目不做两层 AND 代算）
        return LoggerStatus(
            console_logger.is_level_on(LogOpts.eTrace),
            console_logger.is_level_on(LogOpts.eDebug),
            console_logger.is_level_on(LogOpts.eInfo),
            console_logger.is_level_on(LogOpts.eWarn),
            console_logger.is_level_on(LogOpts.eError),
            console_logger.is_level_on(LogOpts.eFatal),
            proxy_on)

    def current_file_state(self):
        # 取文件全局主闸态（/file_global_state 返回体）：六个级别开关为独立
        # 原子读（组合本无原子快照保证），与控制台主闸相互独立，不持任何表锁；
        # proxy 状态读侧与写侧互斥（叶子锁独立作用域，与控制台 proxy_on 各自独立）
        state = LoggerStatus(
            bool(self._show_file_trace_log), bool(self._show_file_debug_log),
            bool(self._show_file_info_log), bool(self._show_file_warning_log),
            bool(self._show_file_error_log), bool(self._show_file_fatal_log))
        with self._file_log_proxy_mutex:
            state.proxy_on = self._file_log_proxy
        return state

    def named_file_state(self, file_logger, proxy_on):
        # 取单条 file 条目状态：六级别为逐器门控层真值（is_level_on），
        # proxy_on 由调用点传入（文件代理态，条目不做两层 AND 代算）
        return LoggerStatus(
            file_logger.is_level_on(LogOpts.eTrace),
            file_logger.is_level_on(LogOpts.eDebug),
            file_logger.is_level_on(LogOpts.eInfo),
            file_logger.is_level_on(LogOpts.eWarn),
            file_logger.is_level_on(LogOpts.eError),
            file_logger.is_level_on(LogOpts.eFatal),
            proxy_on)

    def entry_info(self, msg):
        r = unpack(msg, LoggerLocator)
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 按类型单表精确查找：两表允许同名，不再先 console 后 file 双表 fallback（同名歧义由 type 消除）；
        # 命中：锁内构造结构化快照，明确字段承载全部返回数据（msg 恒 "ok"，数据走 data）
        if r.msg.type == "console":
            # 锁内查找拷引用出锁外使用（与 console_log 双检锁同款模式）
            console_logger = None
            with self._console_loggers_mutex.gen_rlock():
                console_logger = self._console_loggers.get(r.msg.logger_name)
                if console_logger is None:
                    return Response(ResStatus.Failed,
                                    "console logger '" + r.msg.logger_name +
                                    "' not found")
            # 状态段：条目报逐器门控层真值；proxyOn 在表锁外独立取（proxy 叶子锁独立作用域）
            with self._console_log_proxy_mutex:
                proxy_on = self._console_log_proxy
            return Response(
                ResStatus.Succeeded, "ok",
                LoggerEntryInfo(r.msg.logger_name, "console", "",
                                self.named_console_state(console_logger, proxy_on)))
        if r.msg.type == "file":
            # 锁内查找拷引用出锁外使用（与 console 分支同款模式）
            file_logger = None
            with self._file_loggers_mutex.gen_rlock():
                file_logger = self._file_loggers.get(r.msg.logger_name)
                if file_logger is None:
                    return Response(ResStatus.Failed,
                                    "file logger '" + r.msg.logger_name +
                                    "' not found")
            # 状态段：条目报文件逐器门控层真值；proxyOn 在表锁外独立取
            # （proxy 叶子锁独立作用域）
            with self._file_log_proxy_mutex:
                proxy_on = self._file_log_proxy
            return Response(
                ResStatus.Succeeded, "ok",
                LoggerEntryInfo(r.msg.logger_name, "file", file_logger.get_dir(),
                                self.named_file_state(file_logger, proxy_on)))
        return Response(ResStatus.Failed,
                        "unknown logger type '" + r.msg.type + "'")

    def list_all(self, msg):
        # LoggerStatus 内嵌每条 LoggerEntryInfo：console 条目报控制台逐器门控层真值
        # （named_console_state 逐条求值），file 条目报文件逐器门控层真值
        # （named_file_state 逐条求值）；
        # 全局主闸态迁出条目、由 /console_global_state 与 /file_global_state 承载
        # console/file 两个 proxy_on 各自独立取（两把 proxy 叶子锁独立作用域），随后传入逐条求值
        with self._console_log_proxy_mutex:
            proxy_on = self._console_log_proxy
        with self._file_log_proxy_mutex:
            file_proxy_on = self._file_log_proxy
        # 按锁序（console→file）嵌套双读锁取跨两表原子快照，逐条构造 LoggerEntryInfo
        # （与 entry_info 命中分支同构；console 段在前、file 段在后，各段字典序）
        with self._console_loggers_mutex.gen_rlock():
            with self._file_loggers_mutex.gen_rlock():
                loggers = [
                    LoggerEntryInfo(
                        name, "console", "",
                        self.named_console_state(
                            self._console_loggers[name], proxy_on))
                    for name in sorted(self._console_loggers)]
                loggers += [
                    LoggerEntryInfo(
                        name, "file", self._file_loggers[name].get_dir(),
                        self.named_file_state(self._file_loggers[name],
                                              file_proxy_on))
                    for name in sorted(self._file_loggers)]
        # msg 恒 "ok"，数据走 data（清单本身即 data）
        return Response(ResStatus.Succeeded, "ok", LoggerEntryInfoList(loggers))

    def console_global_state(self, msg):
        # 控制台全局主闸态内省（无参形态同 /all；msg 恒 "ok"，LoggerStatus 包走 data）
        return Response(ResStatus.Succeeded, "ok", self.current_console_state())

    def file_global_state(self, msg):
        # 文件全局主闸态内省（无参形态同 /all；msg 恒 "ok"，LoggerStatus 包走 data）
        return Response(ResStatus.Succeeded, "ok", self.current_file_state())
