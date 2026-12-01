"""
TestYomkContextCRUD.py —— YomkContext CRUD 与边界值白盒测试（Context 模块 MC1）

覆盖内容：
1. create：正常创建（String/Int 消息值）、空 key、空 value（None）、重复 key
2. get：正常 get、不存在 key（返回默认 value）、空 key（返回默认 value）
3. set：正常 set、不存在 key、空 key、类型不匹配
4. keys/keyInfo/listAll：随增删变化、空 key、不存在 key、keyInfo 结构化包字段与 listAll 结构化列表
5. destroy：正常销毁、重复销毁、不存在 key、空 key（独立 Invalid 分支）、销毁后 keys 计数
6. 类型契约：ctx 写值/读类型/默认值传裸值时入口 TypeError

语言机制说明（非功能缺口）：
- 上下文值必须是 YomkMsg 实例：读写链一律以消息承载，裸 Python 值只在消息载荷内部
- 内置服务注册校验以 server.service_names() 承载
- keyInfo 命中为结构化返回：msg 恒 "ok"，data 为 ContextEntryInfo 包（字段 type_name
  为值消息的 TYPE_NAME（全限定，如 "yomk.msgs.String"），value 为 None 时空串）；
  listAll 命中同为结构化返回：msg 恒 "ok"，data 为 ContextEntryInfo 列表（键序为字典序）

风格：纯 main() + 失败计数，退出码非 0 表示存在失败用例（零第三方依赖）
全程使用门面单例；
不触发 checker/monitor，不触发 shutdown 排空（归 MC2/MC3）
"""

import sys

from yomk.msgs.server import ResStatus
from yomk.msgs import Int, String
from yomk.msgs.ctx import ContextOpts, ContextGroupInfo, ContextLocator, ContextEntryInfo
from yomk.server import server
from yomk.ctx import ctx


def raw_ctx(endpoint, msg):
    # 写路径链式终结收敛为 ResStatus（无 msg）；契约消息断言经 server 域
    # url/msg/request 裸链直取 Response（端点行为与链式终结一致）
    return server().url("/YomkContext/" + endpoint).msg(msg).request()

g_failed = 0

def check(cond, msg):
    global g_failed
    line = sys._getframe(1).f_lineno
    if cond:
        print(f"[ OK ] [line {line}] {msg}")
    else:
        print(f"[FAIL] [line {line}] {msg}")
        g_failed += 1


def check_type_error(fn, text, msg):
    # 入口类型契约违例：必须当场 TypeError 且文案一致
    try:
        fn()
    except TypeError as e:
        check(str(e) == text, msg)
        return
    check(False, msg + "（未抛 TypeError）")

def main():
    # 拉起内置服务 /YomkContext
    server().async_thread(1).init()
    srv = server().instance()
    check(srv is not None, "init 返回非空服务器")

    # 验证 /YomkContext 已注册
    check("/YomkContext" in srv.service_names(),
          "serviceNames 包含 /YomkContext")

    # create：正常创建 String 类型 value
    resp = raw_ctx("create", ContextOpts("str_key", String("hello"), "main"))
    check(resp.status == ResStatus.Succeeded, "create 正常 String value 返回 Succeeded")
    check(resp.msg == "create context success", "create 成功消息一致")

    # create：正常创建 Int 类型 value
    resp = ctx().key("int_key").value(Int(42)).create()
    check(resp == ResStatus.Succeeded, "create 正常 Int value 返回 Succeeded")

    # create：空 key
    resp = raw_ctx("create", ContextOpts("", String("value"), "main"))
    check(resp.status == ResStatus.Invalid, "create 空 key 返回 Invalid")
    check(resp.msg == "context key is empty", "create 空 key 错误消息一致")

    # create：空 value（None）
    resp = raw_ctx("create", ContextOpts("null_value_key", None, "main"))
    check(resp.status == ResStatus.Invalid, "create None value 返回 Invalid")
    check(resp.msg == "create context key 'null_value_key' failed: value is empty",
          "create None value 错误消息一致")

    # create：重复 key
    resp = raw_ctx("create", ContextOpts("str_key", String("dup"), "main"))
    check(resp.status == ResStatus.Failed, "create 重复 key 返回 Failed")
    check(resp.msg == "context key 'str_key' already exists",
          "create 重复 key 错误消息一致")

    # get：正常 get（返回消息，载荷取值）
    check(ctx().key("str_key").msg(String).with_default(String("default")).get().value == "hello",
          "get 正常返回原始 value")

    # get：不存在 key，返回默认 value
    check(ctx().key("no_such_key").msg(String).with_default(String("default")).get().value == "default",
          "get 不存在 key 返回默认值")

    # get：空 key，返回默认 value
    check(ctx().key("").msg(String).with_default(String("default")).get().value == "default",
          "get 空 key 返回默认值")

    # set：正常 set 同类型 value
    resp = raw_ctx("set", ContextOpts("str_key", String("world"), "main"))
    check(resp.status == ResStatus.Succeeded, "set 正常同类型返回 Succeeded")
    check(resp.msg == "set context success", "set 成功消息一致")
    check(ctx().key("str_key").msg(String).with_default(String("default")).get().value == "world",
          "set 后 get 返回新 value")

    # set：不存在 key
    resp = raw_ctx("set", ContextOpts("no_such_key", String("x"), "main"))
    check(resp.status == ResStatus.Failed, "set 不存在 key 返回 Failed")
    check(resp.msg == "context key 'no_such_key' does not exist",
          "set 不存在 key 错误消息一致")

    # set：空 key
    resp = raw_ctx("set", ContextOpts("", String("x"), "main"))
    check(resp.status == ResStatus.Invalid, "set 空 key 返回 Invalid")
    check(resp.msg == "set context key is empty", "set 空 key 错误消息一致")

    # set：类型不匹配
    resp = raw_ctx("set", ContextOpts("str_key", Int(100), "main"))
    check(resp.status == ResStatus.Failed, "set 类型不匹配返回 Failed")
    check(resp.msg == "context type not match: key 'str_key', "
                      "msg is not yomk.msgs.String, got 'yomk.msgs.Int'",
          "set 类型不匹配错误消息一致")

    # 类型契约：裸值写入/读类型/默认值在入口当场 TypeError
    check_type_error(lambda: ctx().key("bare").value("bare"),
                     "value() requires a YomkMsg instance, got 'str'",
                     "value() 裸值 TypeError 文案一致")
    check_type_error(lambda: ctx().key("str_key").msg(str),
                     "context typed read class requires a concrete YomkMsg subclass, got 'str'",
                     "msg(str) TypeError 文案一致")
    check_type_error(lambda: ctx().key("str_key").msg(String).with_default("fallback"),
                     "with_default requires a YomkMsg instance, got 'str'",
                     "with_default 裸值 TypeError 文案一致")
    check_type_error(lambda: ctx().key("str_key").msg(String).with_default(Int(0)),
                     "with_default: msg is not yomk.msgs.String, got 'yomk.msgs.Int'",
                     "with_default 类型不符 TypeError 文案一致")
    check(ctx().key("str_key").msg(String).with_default(None).get().value == "world",
          "with_default(None) 合法，命中仍返回现值")

    # keys：包含已创建 key
    resp = ctx().keys()
    check(resp.status == ResStatus.Succeeded, "keys 返回 Succeeded")
    arr = resp.data
    check(isinstance(arr, list) and len(arr) == 2, "keys 返回 2 个 key")
    check("str_key" in arr, "keys 包含 str_key")
    check("int_key" in arr, "keys 包含 int_key")

    # keyInfo：正常 key（结构化返回，msg 恒 "ok"，数据走 data）
    resp = ctx().key("str_key").info()
    check(resp.status == ResStatus.Succeeded, "keyInfo 正常 key 返回 Succeeded")
    check(resp.msg == "ok", "keyInfo 命中 msg 恒为 ok")
    check(isinstance(resp.data, ContextEntryInfo),
          "keyInfo 数据为 ContextEntryInfo 包")
    check(resp.data.key == "str_key", "keyInfo 字段 key 一致")
    check(resp.data.type_name == "yomk.msgs.String", "keyInfo 字段 type_name 为全限定 TYPE_NAME")
    check(resp.data.enable_checker is False, "keyInfo 字段 enable_checker 为 False")
    check(resp.data.monitor_count == 0 and resp.data.async_monitor_count == 0,
          "keyInfo 字段 monitor 计数为 0")
    check(resp.data.group == "main", "keyInfo 字段 group 一致")

    # keyInfo：空 key
    resp = ctx().key("").info()
    check(resp.status == ResStatus.Invalid, "keyInfo 空 key 返回 Invalid")
    check(resp.msg == "context key is empty", "keyInfo 空 key 错误消息一致")

    # keyInfo：不存在 key
    resp = ctx().key("no_such_key").info()
    check(resp.status == ResStatus.Failed, "keyInfo 不存在 key 返回 Failed")
    check(resp.msg == "context key 'no_such_key' does not exist",
          "keyInfo 不存在 key 错误消息一致")

    # listAll：跨组聚合（组 → 键元信息两层结构化列表，msg 恒 "ok"）
    resp = ctx().all()
    check(resp.status == ResStatus.Succeeded, "listAll 返回 Succeeded")
    check(resp.msg == "ok", "listAll 成功消息恒为 ok")
    check(isinstance(resp.data, list) and len(resp.data) == 1,
          "listAll 返回 1 个组信息")
    check(isinstance(resp.data[0], ContextGroupInfo),
          "listAll 元素为 ContextGroupInfo 包")
    check(resp.data[0].group_name == "main", "listAll 组名为 main")
    # 组内 keys 为字典序快照：int_key < str_key；逐字段断言（均未挂 checker/monitor）
    check(len(resp.data[0].keys) == 2, "listAll 返回 2 个键信息")
    check(all(isinstance(i, ContextEntryInfo) for i in resp.data[0].keys),
          "listAll 元素为 ContextEntryInfo 包")
    check(resp.data[0].keys[0].key == "int_key" and resp.data[0].keys[1].key == "str_key",
          "listAll 键序为字典序（int_key, str_key）")
    check(resp.data[0].keys[0].type_name == "yomk.msgs.Int"
          and resp.data[0].keys[1].type_name == "yomk.msgs.String",
          "listAll 类型名为全限定 TYPE_NAME")
    check(resp.data[0].keys[0].group == "main" and resp.data[0].keys[1].group == "main",
          "listAll 键所属组一致")
    check(all(not i.enable_checker and i.monitor_count == 0
              and i.async_monitor_count == 0 for i in resp.data[0].keys),
          "listAll checker/monitor 计数为 0")

    # destroy：正常销毁
    resp = raw_ctx("destroy", ContextLocator("main", "int_key"))
    check(resp.status == ResStatus.Succeeded, "destroy 正常销毁返回 Succeeded")
    check(resp.msg == "destroy context success", "destroy 成功消息一致")

    # destroy：重复销毁
    resp = raw_ctx("destroy", ContextLocator("main", "int_key"))
    check(resp.status == ResStatus.Failed, "destroy 重复销毁返回 Failed")
    check(resp.msg == "context key 'int_key' does not exist",
          "destroy 重复销毁错误消息一致")

    # destroy：不存在 key
    resp = raw_ctx("destroy", ContextLocator("main", "no_such_key"))
    check(resp.status == ResStatus.Failed, "destroy 不存在 key 返回 Failed")
    check(resp.msg == "context key 'no_such_key' does not exist",
          "destroy 不存在 key 错误消息一致")

    # destroy：空 key（独立空键分支：Invalid，不等价于不存在）
    resp = raw_ctx("destroy", ContextLocator("main", ""))
    check(resp.status == ResStatus.Invalid, "destroy 空 key 返回 Invalid")
    check(resp.msg == "context key is empty", "destroy 空 key 错误消息一致")

    # keys：销毁后只剩一个 key
    resp = ctx().keys()
    check(resp.status == ResStatus.Succeeded, "keys 销毁后返回 Succeeded")
    arr = resp.data
    check(isinstance(arr, list) and len(arr) == 1, "keys 销毁后返回 1 个 key")
    check("str_key" in arr, "keys 销毁后仍包含 str_key")
    check("int_key" not in arr, "keys 销毁后不含 int_key")

    # 清理：销毁剩余 key
    resp = ctx().key("str_key").destroy()
    check(resp == ResStatus.Succeeded, "清理销毁 str_key 返回 Succeeded")

    # keys：全部销毁后为空
    resp = ctx().keys()
    check(resp.status == ResStatus.Succeeded, "keys 全部销毁后返回 Succeeded")
    check(resp.data == [], "keys 全部销毁后返回空数组")

    # ============ 值语义（对齐 main clone 快照契约）============
    print("===== 值语义：写时 clone / 只读快照 / get_copy 读-改-写 =====")

    handle = String("first")
    resp = ctx().key("vs_key").value(handle).create()
    check(resp == ResStatus.Succeeded, "VS.1 创建 vs_key 成功")

    g1 = ctx().key("vs_key").msg(String).get()
    g2 = ctx().key("vs_key").msg(String).get()
    check(g1 is g2, "VS.2 两次 get 返回同一只读快照（零拷贝）")

    handle.value = "MUTATED-BY-CALLER"
    g3 = ctx().key("vs_key").msg(String).get()
    check(g3.value == "first" and g3 is not handle,
          "VS.3 改写原句柄不影响存储（create 时 clone 隔离）")

    set_handle = String("second")
    ctx().key("vs_key").value(set_handle).set()
    frozen = g3  # set 之前的读快照
    after_set = ctx().key("vs_key").msg(String).get()
    check(frozen.value == "first" and frozen is not after_set,
          "VS.4 set 整体替换：先前 get 快照冻结为旧值（非新对象）")
    set_handle.value = "MUTATED-AFTER-SET"
    after_mutate = ctx().key("vs_key").msg(String).get()
    check(after_mutate.value == "second",
          "VS.5 set 后改写原句柄不影响存储（clone 隔离）")

    copy = ctx().key("vs_key").msg(String).get_copy()
    check(copy is not None and copy.value == "second" and copy is not after_mutate,
          "VS.6 get_copy 返回当前值独立副本（非存储对象）")
    copy.value = "patched-by-copy"
    still = ctx().key("vs_key").msg(String).get()
    check(still.value == "second", "VS.7 原地改副本不写穿存储")
    resp = ctx().key("vs_key").value(copy).set()
    check(resp == ResStatus.Succeeded, "VS.8 提交副本 set 成功")
    submitted = ctx().key("vs_key").msg(String).get()
    check(submitted.value == "patched-by-copy", "VS.9 提交后读取到新值")

    miss_default = String("dflt")
    miss1 = ctx().key("vs_missing").msg(String).with_default(miss_default).get()
    miss2 = ctx().key("vs_missing").msg(String).with_default(miss_default).get()
    check(miss1 is miss_default and miss2 is miss_default,
          "VS.10 未命中恒返回同一默认对象")

    check(ctx().key("vs_key").destroy() == ResStatus.Succeeded, "VS.11 清理 vs_key")
    check(ctx().key("vs_missing").destroy() in (ResStatus.Succeeded, ResStatus.Failed),
          "VS.12 清理 vs_missing（未创建过，Failed 亦可）")

    server().shutdown()

    print(("ALL PASSED" if g_failed == 0 else "SOME FAILED")
          + f" ({g_failed} failed)")
    return 0 if g_failed == 0 else 1

if __name__ == "__main__":
    sys.exit(main())
