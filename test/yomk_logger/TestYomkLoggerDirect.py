#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
TestYomkLoggerDirect.py —— ConsoleLogger / FileLogger 类直连测试

覆盖内容：
1. ConsoleLogger 直连：默认名 main、setName/getName 往返、四级别输出行格式 +
   时间戳格式、非法级别 99 default 错误提示 + 降级 Info、4096 超长名 + 空内容、
   tag 显示语义（非空 [tag] 优先 / 空 tag 回退 [日志器名]）、级别门控（默认全开 /
   关断隔离 / 恢复 / unknown 按 Info 门控直接丢弃无降级提示）
2. FileLogger 直连：默认名/setter、init 建多级目录 + 空 .log 返 bool、log 四级别
   内存缓冲（write 前文件 0 字节）、write 追加落盘 + 清缓冲 + 二次 write no-op、
   空内容成行、1MB 超长内容、tag 前缀语义、write 打不开文件保留缓冲恢复补写、
   析构自动 write、init 不可创建目录 false 不抛、init 目录为普通文件 false、
   级别门控（默认全开 / 关断隔离落盘实证 / 恢复 / unknown 按 Info 门控直接
   丢弃无降级提示、恢复后降级行为回归）

实现机制说明：
- stdout 捕获用 contextlib.redirect_stdout(io.StringIO)；
  diag 通道直写 stdout 可被捕获，CHECK 断言在捕获作用域外
- 析构触发依赖 CPython 引用计数：holder 容器持唯一引用 + del +
  gc.collect() 显式触发 __del__（无引用环即刻归零，确定性析构）
- 级别参数直接传 int 99（python 无枚举底层类型约束）

风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）
"""

import contextlib
import gc
import io
import os
import re
import shutil
import sys
import tempfile

from yomk.msgs.log import LogOpts
from yomk.log.ConsoleLogger import ConsoleLogger  # 白盒测试直用内部类，非公开面
from yomk.log.FileLogger import FileLogger

g_failed = 0
TIME_RE = re.compile(r"\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3}\]")


def check(cond, msg):
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1


def capture(func):
    buf = io.StringIO()
    with contextlib.redirect_stdout(buf):
        func()
    return buf.getvalue()


def check_time_format(content):
    # 每条日志行行首时间戳 [YYYY-MM-DD HH:MM:SS.mmm]
    for line in content.splitlines():
        if "[DEBUG]" in line or "[INFO ]" in line or "[WARN ]" in line or "[ERROR]" in line:
            if not TIME_RE.match(line):
                return False
    return True


def read_file(path):
    with open(path, encoding="utf-8") as f:
        return f.read()


def test_tmp_root():
    # 测试临时根：run_tests.py 注入（test/test_logs/tmp），独立运行回退系统临时目录
    return os.environ.get("YOMK_TEST_TMP_ROOT") or tempfile.gettempdir()


def main():
    tmp_dir = os.path.join(test_tmp_root(),
                           "yomk_logger_direct_lg1_" + str(os.getpid()))
    os.makedirs(tmp_dir, exist_ok=True)
    check(os.path.isdir(tmp_dir), f"临时目录创建成功: {tmp_dir}")

    # ============ ConsoleLogger 直连 ============
    logger = ConsoleLogger()
    check(logger.get_name() == "main", "ConsoleLogger 默认名 main")
    logger.set_name("lg1_direct_console")
    check(logger.get_name() == "lg1_direct_console", "setName/getName 往返一致")

    # 四级别输出：级别标签 + [名] + 内容
    out = capture(lambda: (logger.log(LogOpts.eDebug, "", "lg1_dc_debug_marker"),
                           logger.log(LogOpts.eInfo, "", "lg1_dc_info_marker"),
                           logger.log(LogOpts.eWarn, "", "lg1_dc_warn_marker"),
                           logger.log(LogOpts.eError, "", "lg1_dc_error_marker")))
    check("[DEBUG] [lg1_direct_console] lg1_dc_debug_marker" in out,
          "eDebug 输出行格式（[DEBUG] [名] 内容）")
    check("[INFO ] [lg1_direct_console] lg1_dc_info_marker" in out, "eInfo 输出行格式")
    check("[WARN ] [lg1_direct_console] lg1_dc_warn_marker" in out, "eWarn 输出行格式")
    check("[ERROR] [lg1_direct_console] lg1_dc_error_marker" in out, "eError 输出行格式")
    check(check_time_format(out), "控制台行首时间戳格式 [YYYY-MM-DD HH:MM:SS.mmm]")

    # 非法级别 default 降级：diag WARN 直写 stdout 可被捕获（CHECK 在捕获外）
    out = capture(lambda: logger.log(99, "", "lg1_dc_badlevel_marker"))
    check("unknown log level 99, fallback to Info" in out,
          "非法级别 99 走 default 错误提示")
    check("[INFO ] [lg1_direct_console] lg1_dc_badlevel_marker" in out,
          "非法级别降级 Info 输出 marker")

    # 超长名（4096）与空内容
    long_logger = ConsoleLogger()
    long_name = "L" * 4096
    long_logger.set_name(long_name)
    check(long_logger.get_name() == long_name, "4096 字符超长名 setName/getName 一致")
    out = capture(lambda: long_logger.log(LogOpts.eInfo, "", ""))
    check(("[INFO ] [" + long_name + "] ") in out, "超长名 + 空内容日志正常输出")

    # tag 显示语义：tag 非空显示 [tag]，空 tag 回退 [日志器名]
    out = capture(lambda: (logger.log(LogOpts.eInfo, "lg1_dc_tag", "lg1_dc_tagged_marker"),
                           logger.log(LogOpts.eInfo, "", "lg1_dc_fallback_marker")))
    check("[INFO ] [lg1_dc_tag] lg1_dc_tagged_marker" in out,
          "tag 非空显示 [tag]（tag 优先于日志器名）")
    check("[INFO ] [lg1_direct_console] lg1_dc_fallback_marker" in out,
          "空 tag 回退显示 [日志器名]")

    # 级别门控：默认全开 → 关断隔离 → 恢复 → unknown 按 Info 门控
    gate_logger = ConsoleLogger()
    gate_logger.set_name("lg1_dc_gate")
    check(gate_logger.is_level_on(LogOpts.eDebug) and
          gate_logger.is_level_on(LogOpts.eInfo) and
          gate_logger.is_level_on(LogOpts.eWarn) and
          gate_logger.is_level_on(LogOpts.eError),
          "14a: 新实例四级门控默认全开")

    # 14b 关断隔离：Info 关断后自身无输出，其余级别不受影响
    gate_logger.set_level_on(LogOpts.eInfo, False)
    check(not gate_logger.is_level_on(LogOpts.eInfo),
          "14b: is_level_on 反查 Info 关断生效")
    check(gate_logger.is_level_on(LogOpts.eWarn), "14b: 关断 Info 不影响其他级别")
    # check 须在捕获作用域外（否则断言输出被重定向吞没，下同）
    out_gate_off = capture(lambda: (
        gate_logger.log(LogOpts.eInfo, "", "lg1_dc_gate_off_marker"),
        gate_logger.log(LogOpts.eWarn, "", "lg1_dc_gate_warn_marker")))
    check("lg1_dc_gate_off_marker" not in out_gate_off, "14b: 关断级别无输出")
    check("[WARN ] [lg1_dc_gate] lg1_dc_gate_warn_marker" in out_gate_off,
          "14b: 未关断级别输出不受影响")

    # 14c 恢复：重开后输出恢复
    gate_logger.set_level_on(LogOpts.eInfo, True)
    check(gate_logger.is_level_on(LogOpts.eInfo), "14c: is_level_on 反查恢复生效")
    out_gate_on = capture(
        lambda: gate_logger.log(LogOpts.eInfo, "", "lg1_dc_gate_on_marker"))
    check("[INFO ] [lg1_dc_gate] lg1_dc_gate_on_marker" in out_gate_on,
          "14c: 恢复后输出正常")

    # 14d unknown 级别按 Info 门控：关 Info 后 log(99) 在门控层直接丢弃
    # （不进入 default 降级分支，无 unknown level 提示）；恢复后降级行为回归
    gate_logger.set_level_on(LogOpts.eInfo, False)
    out_gate_bad = capture(
        lambda: gate_logger.log(99, "", "lg1_dc_gate_bad_marker"))
    check("lg1_dc_gate_bad_marker" not in out_gate_bad and
          "unknown log level" not in out_gate_bad,
          "14d: unknown 级别随 Info 门控直接丢弃（无降级提示）")
    gate_logger.set_level_on(LogOpts.eInfo, True)
    out_gate_bad2 = capture(
        lambda: gate_logger.log(99, "", "lg1_dc_gate_bad2_marker"))
    check("unknown log level 99, fallback to Info" in out_gate_bad2 and
          "[INFO ] [lg1_dc_gate] lg1_dc_gate_bad2_marker" in out_gate_bad2,
          "14d: 恢复后 unknown 级别回归 default 降级 Info 输出")

    # ============ FileLogger 直连 ============
    fl = FileLogger()
    check(fl.get_name() == "main", "FileLogger 默认名 main")
    fl.set_name("lg1_direct_file")
    fl.set_dir(os.path.join(tmp_dir, "fl_basic"))
    check(fl.get_name() == "lg1_direct_file" and
          fl.get_dir() == os.path.join(tmp_dir, "fl_basic"),
          "setName/setDir/getDir 往返一致")

    # init：多级目录 + 空日志文件，返回 True（bool 返回值语义）
    check(fl.init() is True, "init 成功返回 True")
    log_file = os.path.join(tmp_dir, "fl_basic", "lg1_direct_file.log")
    check(os.path.isdir(os.path.join(tmp_dir, "fl_basic")) and
          os.path.isfile(log_file) and os.path.getsize(log_file) == 0,
          "init 建多级目录与空日志文件")

    # log 四级别：入缓冲不落盘
    fl.log(LogOpts.eDebug, "", "lg1_df_debug_marker")
    fl.log(LogOpts.eInfo, "", "lg1_df_info_marker")
    fl.log(LogOpts.eWarn, "", "lg1_df_warn_marker")
    fl.log(LogOpts.eError, "", "lg1_df_error_marker")
    # 非法级别 default 降级 Info 入缓冲（CHECK 在捕获作用域外）
    out_bad = capture(lambda: fl.log(99, "", "lg1_df_badlevel_marker"))
    check("unknown log level 99, fallback to Info" in out_bad,
          "FileLogger 非法级别 99 走 default 错误提示")
    check(os.path.getsize(log_file) == 0, "write 前缓冲内容不落盘（文件仍空）")

    # write：5 行落盘（四级别各一 + 非法级别降级 Info 一行）
    fl.write()
    content = read_file(log_file)
    check("[DEBUG] lg1_df_debug_marker" in content and
          "[INFO ] lg1_df_info_marker" in content and
          "[WARN ] lg1_df_warn_marker" in content and
          "[ERROR] lg1_df_error_marker" in content,
          "四级别行格式（时间戳+[级别]+内容）落盘")
    check("[INFO ] lg1_df_badlevel_marker" in content,
          "非法级别降级 Info 行落盘")
    check(check_time_format(content), "文件日志行首时间戳格式")

    # 缓冲已清空：二次 write 文件不增长
    size_after = os.path.getsize(log_file)
    fl.write()
    check(os.path.getsize(log_file) == size_after,
          "二次 write 无重复内容（缓冲已清空）")

    # 空内容 log 仍成行（追加 1 行）
    fl.log(LogOpts.eInfo, "", "")
    fl.write()
    content2 = read_file(log_file)
    check(len(content2) > size_after and "[INFO ] " in content2[size_after:],
          "空内容日志追加成行（[INFO ] 空内容）")

    # 1MB 超长内容往返
    big = "B" * (1024 * 1024)
    fl.log(LogOpts.eInfo, "", big)
    fl.write()
    content3 = read_file(log_file)
    check(big in content3, "1MB 超长内容完整落盘")

    # tag 前缀语义：tag 非空行内追加 [tag] 段，空 tag 不加前缀
    fl.log(LogOpts.eInfo, "lg1_df_tag", "lg1_df_tagged_marker")
    fl.log(LogOpts.eInfo, "", "lg1_df_untagged_marker")
    fl.write()
    content_tag = read_file(log_file)
    check("[INFO ] [lg1_df_tag] lg1_df_tagged_marker" in content_tag,
          "tag 非空行格式（[级别] [tag] 内容）")
    check("[INFO ] lg1_df_untagged_marker" in content_tag, "空 tag 不加 [tag] 前缀")

    # write 打不开文件分支：dir 指向普通文件路径 -> 错误提示 + 缓冲保留不丢
    regular_file = os.path.join(tmp_dir, "fl_regular")
    with open(regular_file, "w") as f:
        f.write("x")
    fail_fl = FileLogger()
    fail_fl.set_name("lg1_writefail")
    fail_fl.set_dir(regular_file)   # <普通文件>/lg1_writefail.log 无法打开
    fail_fl.log(LogOpts.eInfo, "", "lg1_df_writefail_marker")
    out_fail = capture(fail_fl.write)
    check("open log file failed: " + regular_file + "/lg1_writefail.log" in out_fail,
          "write 打不开文件走错误提示分支")
    # 缓冲保留：恢复有效目录后补写成功（内容不丢）
    recover_dir = os.path.join(tmp_dir, "fl_recover")
    os.makedirs(recover_dir, exist_ok=True)
    fail_fl.set_dir(recover_dir)
    fail_fl.write()
    content4 = read_file(os.path.join(recover_dir, "lg1_writefail.log"))
    check("lg1_df_writefail_marker" in content4,
          "write 失败后缓冲保留，恢复目录补写内容不丢")

    # 析构自动 write：缓冲内容落盘（holder 唯一引用 + del + gc 显式触发）
    dtor_dir = os.path.join(tmp_dir, "fl_dtor")
    os.makedirs(dtor_dir, exist_ok=True)
    holder = []
    dtor_fl = FileLogger()
    dtor_fl.set_name("lg1_dtor")
    dtor_fl.set_dir(dtor_dir)
    dtor_fl.init()
    dtor_fl.log(LogOpts.eInfo, "", "lg1_df_dtor_marker")
    holder.append(dtor_fl)
    del dtor_fl           # 不显式 write，释放最后引用触发 __del__
    holder.clear()        # holder 同步释放，至此最后引用归零
    gc.collect()
    content5 = read_file(os.path.join(dtor_dir, "lg1_dtor.log"))
    check("lg1_df_dtor_marker" in content5, "析构自动 write，缓冲内容落盘")

    # 不可创建目录处置验证：init 返回 False 不抛异常
    # Linux /proc 下嵌套新目录（非 root 必失败 EACCES/EPERM）/ Windows 非法文件名字符路径
    # （ERROR_INVALID_NAME，不落盘即失败）：init 内部捕获转 False + 错误提示
    if sys.platform == "win32":
        impossible_dir = os.path.join(tmp_dir, "lg1_impossible<dir", "sub")
    else:
        impossible_dir = "/proc/lg1_impossible_dir/sub"
    bad_fl = FileLogger()
    bad_fl.set_name("lg1_badinit")
    bad_fl.set_dir(impossible_dir)
    init_ret_holder = []
    out = capture(lambda: init_ret_holder.append(bad_fl.init()))
    check(init_ret_holder[0] is False,
          "init 不可创建目录返回 False（异常不穿透）")
    check("init file logger fs error" in out,
          "init 失败错误提示含 fs error 信息")

    # 第二条失败路径：dir 为普通文件（exists 为 True 不走 makedirs，
    # open <普通文件>/<名>.log 必失败 ENOTDIR）-> False + create log file failed
    regular_dir = os.path.join(tmp_dir, "fl_init_regular")
    with open(regular_dir, "w") as f:
        f.write("x")
    reg_fl = FileLogger()
    reg_fl.set_name("lg1_initfail")
    reg_fl.set_dir(regular_dir)
    init_ret_holder = []
    out = capture(lambda: init_ret_holder.append(reg_fl.init()))
    check(init_ret_holder[0] is False,
          "init 目录为普通文件时返回 False（open 打开失败分支）")
    check("create log file failed: " + regular_dir + "/lg1_initfail.log" in out,
          "init 打开失败错误提示含完整日志文件路径")

    # 级别门控（门控下沉新增）：默认全开 → 关断隔离 → 恢复 → unknown 按 Info 门控
    # （与 ConsoleLogger 门控用例同口径；FileLogger 无 stdout 输出，经 write 落盘文件内容验证）
    gate_dir = os.path.join(tmp_dir, "fl_gate")
    gate_fl = FileLogger()
    gate_fl.set_name("lg1_df_gate")
    gate_fl.set_dir(gate_dir)
    check(gate_fl.init() is True, "15: 门控用例 FileLogger init 成功")
    gate_log_file = os.path.join(gate_dir, "lg1_df_gate.log")

    # 15a 新实例四级门控默认全开
    check(gate_fl.is_level_on(LogOpts.eDebug) and gate_fl.is_level_on(LogOpts.eInfo)
          and gate_fl.is_level_on(LogOpts.eWarn) and gate_fl.is_level_on(LogOpts.eError),
          "15a: 新实例四级门控默认全开")

    # 15b 关断隔离：Info 关断后 log 不入缓冲（write 落盘不增长），其余级别不受影响
    gate_fl.set_level_on(LogOpts.eInfo, False)
    check(not gate_fl.is_level_on(LogOpts.eInfo),
          "15b: is_level_on 反查 Info 关断生效")
    check(gate_fl.is_level_on(LogOpts.eWarn), "15b: 关断 Info 不影响其他级别")
    gate_fl.log(LogOpts.eInfo, "", "lg1_df_gate_off_marker")
    gate_fl.log(LogOpts.eWarn, "", "lg1_df_gate_warn_marker")
    gate_fl.write()
    gate_content = read_file(gate_log_file)
    check("lg1_df_gate_off_marker" not in gate_content, "15b: 关断级别不落盘")
    check("[WARN ] lg1_df_gate_warn_marker" in gate_content,
          "15b: 未关断级别落盘不受影响")

    # 15c 恢复：重开后输出恢复
    gate_fl.set_level_on(LogOpts.eInfo, True)
    check(gate_fl.is_level_on(LogOpts.eInfo), "15c: is_level_on 反查恢复生效")
    gate_fl.log(LogOpts.eInfo, "", "lg1_df_gate_on_marker")
    gate_fl.write()
    gate_content2 = read_file(gate_log_file)
    check("[INFO ] lg1_df_gate_on_marker" in gate_content2, "15c: 恢复后落盘正常")

    # 15d unknown 级别按 Info 门控：关 Info 后 log(99) 门控层直接丢弃
    # （不进入 default 降级分支，无 unknown level 提示）；恢复后降级行为回归
    gate_fl.set_level_on(LogOpts.eInfo, False)
    size_before_bad = os.path.getsize(gate_log_file)
    out_bad_gate = capture(lambda: gate_fl.log(
        99, "", "lg1_df_gate_bad_marker"))
    gate_fl.write()
    check("unknown log level" not in out_bad_gate,
          "15d: unknown 级别随 Info 门控直接丢弃（无降级提示）")
    check(os.path.getsize(gate_log_file) == size_before_bad,
          "15d: 关断期间 log(99) 不落盘（文件不增长）")
    gate_fl.set_level_on(LogOpts.eInfo, True)
    out_bad_gate2 = capture(lambda: gate_fl.log(
        99, "", "lg1_df_gate_bad2_marker"))
    gate_fl.write()
    gate_content3 = read_file(gate_log_file)
    check("unknown log level 99, fallback to Info" in out_bad_gate2,
          "15d: 恢复后 unknown 级别回归 default 降级提示")
    check("[INFO ] lg1_df_gate_bad2_marker" in gate_content3,
          "15d: 恢复后降级 Info 行落盘")

    # ============ 收尾清理 ============
    shutil.rmtree(tmp_dir, ignore_errors=True)

    if g_failed == 0:
        print("TestYomkLoggerDirect all check passed.")
        return 0
    print(f"TestYomkLoggerDirect FAILED ({g_failed} checks failed).")
    return 1


if __name__ == "__main__":
    sys.exit(main())
