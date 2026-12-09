import os
import threading

from yomk._diag import error as diag_error
from yomk._diag import warn as diag_warn
from yomk.log._logSourceLoc import _yomk_log_local_time_formatted
from yomk.msgs.log import LogOpts


class FileLogger:
    # 文件日志器：log 入内存缓冲，write 追加落盘；逐器门控关断的级别在入口丢弃
    def __init__(self):
        self._name = "main"
        self._dir = ""
        # 逐器门控：与文件全局主闸取 AND，默认全开
        self._show_trace_log = True
        self._show_debug_log = True
        self._show_info_log = True
        self._show_warn_log = True
        self._show_error_log = True
        self._show_fatal_log = True
        self._log_buffer = ""
        self._log_buffer_mutex = threading.Lock()

    def __del__(self):
        # 析构兜底：缓冲未落盘内容不丢；
        # try 防护解释器关闭期属性缺失
        try:
            self.write()
        except Exception:
            pass

    def get_name(self):
        return self._name

    def set_name(self, name):
        self._name = name

    def get_dir(self):
        return self._dir

    def set_dir(self, dir):
        self._dir = dir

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

    def init(self):
        log_file_path = self._dir + "/" + self._name + ".log"
        dir_path = os.path.dirname(log_file_path)
        try:
            if dir_path and not os.path.exists(dir_path):
                os.makedirs(dir_path)   # 多级递归创建
        except OSError as e:
            # 建目录 IO 失败
            diag_error("init file logger fs error: " +
                       log_file_path + ", " + str(e))
            return False
        try:
            with open(log_file_path, "w"):
                pass   # 建空文件（ofstream 默认 truncate 语义）
        except OSError:
            diag_error("create log file failed: " + log_file_path)
            return False
        return True

    def log(self, log_level, tag, log_msg):
        # 门控在缓冲锁外判定：关断级别不入缓冲；unknown 级别按 Info 处理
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

        # tag 由日志器统一拼接：空 tag 不加前缀
        tag_prefix = ("[" + tag + "] ") if tag else ""

        with self._log_buffer_mutex:
            if log_level == LogOpts.eTrace:
                self._append_line(time_str, tag_prefix, log_msg, " [TRACE] ")
            elif log_level == LogOpts.eDebug:
                self._append_line(time_str, tag_prefix, log_msg, " [DEBUG] ")
            elif log_level == LogOpts.eInfo:
                self._append_line(time_str, tag_prefix, log_msg, " [INFO ] ")
            elif log_level == LogOpts.eWarn:
                self._append_line(time_str, tag_prefix, log_msg, " [WARN ] ")
            elif log_level == LogOpts.eError:
                self._append_line(time_str, tag_prefix, log_msg, " [ERROR] ")
            elif log_level == LogOpts.eFatal:
                self._append_line(time_str, tag_prefix, log_msg, " [FATAL] ")
            else:
                diag_warn("unknown log level " + str(log_level) +
                          ", fallback to Info")
                self._append_line(time_str, tag_prefix, log_msg, " [INFO ] ")

    def _append_line(self, time_str, tag_prefix, log_msg, level_tag):
        # 缓冲行格式时间戳 + " [级别] " + tag 前缀 + 内容 + 换行
        self._log_buffer += time_str + level_tag + tag_prefix + log_msg + "\n"

    def write(self):
        with self._log_buffer_mutex:
            # 空缓冲不触碰文件
            if not self._log_buffer:
                return
            try:
                with open(self._dir + "/" + self._name + ".log", "a",
                      encoding="utf-8") as log_file:  # 钉 UTF-8:Windows locale 默认 GBK，跨平台读侧口径一致
                    log_file.write(self._log_buffer)
            except OSError:
                diag_error("open log file failed: " +
                           self._dir + "/" + self._name + ".log")
                return
            self._log_buffer = ""