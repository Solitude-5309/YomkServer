import sys
import threading

from yomk._diag import warn as diag_warn
from yomk.log._logSourceLoc import _yomk_log_local_time_formatted
from yomk.msgs.log import LogOpts

# 跨实例行级共享锁：全部实例共用一把，保证任意实例间逐行原子输出、多器行不交错
_LINE_LOCK = threading.Lock()


class ConsoleLogger:
    # 控制台日志器：六级 stdout 输出；空 tag 回退日志器名，非法级别降级 Info；
    # 逐器门控关断的级别在 log 入口直接丢弃
    def __init__(self):
        self._name = "main"
        # 逐器门控：与 YomkLogger 全局主闸取 AND，默认全开
        self._show_trace_log = True
        self._show_debug_log = True
        self._show_info_log = True
        self._show_warn_log = True
        self._show_error_log = True
        self._show_fatal_log = True

    def get_name(self):
        return self._name

    def set_name(self, name):
        self._name = name

    def set_level_on(self, log_level, on):
        # 按器级别门控：关断的级别在 log() 入口直接丢弃；unknown 级别按 Info 门控
        if log_level == LogOpts.eTrace:
            self._show_trace_log = on
        elif log_level == LogOpts.eDebug:
            self._show_debug_log = on
        elif log_level == LogOpts.eInfo:
            self._show_info_log = on
        elif log_level == LogOpts.eWarn:
            self._show_warn_log = on
        elif log_level == LogOpts.eError:
            self._show_error_log = on
        elif log_level == LogOpts.eFatal:
            self._show_fatal_log = on
        else:
            # unknown 级别按 Info 门控（与 log() 降级语义一致）
            self._show_info_log = on

    def is_level_on(self, log_level):
        # 反查级别门控状态；unknown 级别返回 Info 门控值
        if log_level == LogOpts.eTrace:
            return self._show_trace_log
        elif log_level == LogOpts.eDebug:
            return self._show_debug_log
        elif log_level == LogOpts.eInfo:
            return self._show_info_log
        elif log_level == LogOpts.eWarn:
            return self._show_warn_log
        elif log_level == LogOpts.eError:
            return self._show_error_log
        elif log_level == LogOpts.eFatal:
            return self._show_fatal_log
        else:
            return self._show_info_log

    def log(self, log_level, tag, log_msg):
        # 门控在行锁外判定：关断级别直接丢弃；unknown 级别按 Info 处理
        if log_level == LogOpts.eTrace:
            if not self._show_trace_log:
                return
        elif log_level == LogOpts.eDebug:
            if not self._show_debug_log:
                return
        elif log_level == LogOpts.eInfo:
            if not self._show_info_log:
                return
        elif log_level == LogOpts.eWarn:
            if not self._show_warn_log:
                return
        elif log_level == LogOpts.eError:
            if not self._show_error_log:
                return
        elif log_level == LogOpts.eFatal:
            if not self._show_fatal_log:
                return
        else:
            if not self._show_info_log:
                return

        time_str = _yomk_log_local_time_formatted()

        with _LINE_LOCK:
            # tag 优先显示；空 tag 回退日志器名，保持旧行为
            tag_shown = tag if tag else self._name
            if log_level == LogOpts.eTrace:
                self._emit(time_str, "[TRACE]", tag_shown, log_msg)
            elif log_level == LogOpts.eDebug:
                self._emit(time_str, "[DEBUG]", tag_shown, log_msg)
            elif log_level == LogOpts.eInfo:
                self._emit(time_str, "[INFO ]", tag_shown, log_msg)
            elif log_level == LogOpts.eWarn:
                self._emit(time_str, "[WARN ]", tag_shown, log_msg)
            elif log_level == LogOpts.eError:
                self._emit(time_str, "[ERROR]", tag_shown, log_msg)
            elif log_level == LogOpts.eFatal:
                self._emit(time_str, "[FATAL]", tag_shown, log_msg)
            else:
                diag_warn("unknown log level " + str(log_level) +
                          ", fallback to Info")
                self._emit(time_str, "[INFO ]", tag_shown, log_msg)

    @staticmethod
    def _emit(time_str, level_tag, tag_shown, log_msg):
        # 直写 stdout 并 flush
        sys.stdout.write(time_str + " " + level_tag +
                         " [" + tag_shown + "] " + log_msg + "\n")
        sys.stdout.flush()