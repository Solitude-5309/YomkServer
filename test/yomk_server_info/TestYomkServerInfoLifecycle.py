"""
TestYomkServerInfoLifecycle.py —— ServerInfo 模块生命周期与四端点功能测试

（8 节）：
S0. server destroyed 分支（白盒直连）：测试自持 YomkServerInfo 实例（不经 add_service），
    server 释放后 4 端点 invoke 逐一返回 Failed + "server has been destroyed"
    （弱引用判活失败分支，invoke 为 YomkService public 方法可直连）
S1. /services：Succeeded + "ok" + 服务名列表含 5 内置服务；FmtSrv 注册后出现、删除后消失、重注册后出现
S2. /functions：FunctionEntryInfo 结构化清单（func_name/msg_name/description 三字段，四参
    安装 msg_name 承载类型、两参为空）；空 srvName Invalid；不存在服务 Succeeded 空表；
    内置 /YomkContext 与 /YomkServerInfo 自身清单
S3. /entry_info：命中返回结构化 FunctionEntryInfo 包（msg 恒 "ok"，func_name/msg_name/description）；
    四参函数 description 承载说明、无说明函数 description 为空（包恒挂）；
    URL 解析边界（空串/无 / 开头/无第二个 /）；服务不存在/函数不存在契约消息；null msg
S4. /all：ServiceInfo 层级列表（按 service_name 查条目；funcs 字典序
    /echo 在 /ping 前，字段断言替代缩进行精确串）
S5. 轻量并发快照一致性：3 churn 线程 add/del × 3 内省线程轮询 4 端点（服务表读写竞争），
    恒 Succeeded、/services 恒含存活服务、churn 后无残留
S6. 内置服务删除/重注册自举契约（对齐 Context Lifecycle S4/S5 模式）：删除后 4 端点不可路由、
    服务表快照反映删除；new_service 无参重注册（构造函数固定名生效）后自举恢复
S7. 超长名内省边界（65536 字符服务名，对齐 FPC1-S8）：/services 行完整、/functions 字段完整、
    /entry_info 长名下 URL 二段解析、/all 超长条目完整无截断

语言机制说明：
- S1 断言 5 内置服务
  （/YomkFunctionPool /YomkContext /YomkEventLoop /YomkLogger /YomkServerInfo）
- server 判活用 weakref.ref：YomkServerInfo 构造时清除
  基类对 server 的强引用仅持弱引用；测试侧 del server 后补 gc.collect() 显式触发回收
  （CPython 引用计数遇环不归零）
- 服务表快照经 server().instance().service_names()
- 内省数据解包后 Response.data 直接是 python 对象
  （/services 为 list[str]，/functions 为 FunctionEntryInfo 结构化列表，/all 为 ServiceInfo 层级列表）
- install_func 第三参承载函数消息类型元数据，第四参承载函数说明（三内置装配已补齐）
- 探针计数用 list.append（GIL 原子）
- S0 类级直连（import YomkServer 白盒），放在 init 单例之前以独立实例隔离单例交互；
  S1-S7 经门面 API 走完整路由链

风格：纯 main() + 失败计数，返回非 0 表示存在失败用例（零第三方依赖）
"""

import gc
import sys
import threading

from yomk.msgs.server import ResStatus, Response
from yomk.msgs.std_msg import String
from yomk.msgs.fn_pool import FunctionEntryInfo
from yomk.msgs.srv_info import ServiceInfo
from yomk.server import YomkServer, YomkService, server
from yomk.srv_info import srv_info
from yomk.srv_info.YomkServerInfo import YomkServerInfo  # 白盒测试直用内部类，非公开面

PASS = 0
FAIL = 0


def check(cond, name):
    global PASS, FAIL
    if cond:
        PASS += 1
        print(f"[ OK ] {name}")
    else:
        FAIL += 1
        print(f"[FAIL] {name}")


def name_in(names, srv_name):
    return srv_name in names


def unpack_string_array(resp):
    # srv_info().services() 门面已 unwrap（闭环 3 List msg 在端点边界），data 为裸 list[str]
    if resp.status != ResStatus.Succeeded or resp.data is None:
        return []
    return list(resp.data)


def unpack_func_info_list(resp):
    # /functions 的 data 为 FunctionEntryInfo 结构化列表（三字段与 /entry_info 单查同族）
    if resp.status != ResStatus.Succeeded or resp.data is None:
        return []
    return list(resp.data)


def find_func(funcs, func_name):
    # 在 FunctionEntryInfoList 清单内按函数名查找（func_name 带 / 前缀 url 段）
    if not funcs:
        return None
    for func in funcs:
        if func.func_name == func_name:
            return func
    return None


def find_service_info(all_list, srv_name):
    # 在 /all 结构化层级列表中按服务名查找条目（ServiceInfo 消费 helper）
    if not all_list:
        return None
    for srv in all_list:
        if srv.service_name == srv_name:
            return srv
    return None


def find_func_info(srv, func_name):
    # 在服务条目内按函数名查找元信息（func_name 带 / 前缀 url 段）
    if srv is None:
        return None
    for func in srv.funcs:
        if func.func_name == func_name:
            return func
    return None

# ---- 测试装置服务（FmtSrv/ChurnSrv）----


class FmtSrv(YomkService):
    # 元数据演示服务：/ping 两参安装（msg_name 为空）+
    # /echo 四参安装（msg_name "String"，附函数说明）
    def init(self):
        self.install_func("/ping", self.ping)
        self.install_func("/echo", self.echo, String.TYPE_NAME,
                          "echo demo description")
        return 0

    def ping(self, msg):
        return Response(ResStatus.Succeeded, "pong")

    def echo(self, msg):
        return Response(ResStatus.Succeeded, msg)


class ChurnSrv(YomkService):
    # churn 压力服务：最小 /hit 函数，供 S5 并发增删使用
    def init(self):
        self.install_func("/hit", self.hit)
        return 0

    def hit(self, msg):
        return Response(ResStatus.Succeeded, "hit")


# ---- S5 并发观测容器（list.append GIL 原子收集，节末单线程 check）----
g_add_fail = []     # churn add_service 失败数（应恒为 0）
g_del_fail = []     # churn del_service 失败数（应恒为 0）
g_bad_status = []   # 内省端点非法状态计数（应恒为 0）
g_miss_fmt = []     # /services 快照丢失存活服务计数（应恒为 0）
g_bad_funcs = []    # /functions("/FmtSrv") 快照非 2 条计数（应恒为 0）


def main():
    # ============ S0. server destroyed 分支（类级白盒，先于单例初始化） ============
    print("===== S0. server destroyed 分支（4 端点 weakServer 判活失败） =====")
    srv = YomkServer.create(1)
    # 测试自持实例（不经 add_service），构造时绑定 server 弱引用
    info = YomkServerInfo(srv)
    check(info.init() == 0, "YomkServerInfo 独立实例 init 返回 0（4 端点已装配）")

    del srv           # server 销毁，弱引用失效；info 由测试持有仍存活
    gc.collect()      # CPython 引用计数遇环不归零，显式触发（docstring 差异记录）

    r = info.invoke("/services", None)
    check(r.status == ResStatus.Failed and r.msg == "server has been destroyed",
          "/services server destroyed: Failed + 契约消息: " + r.msg)

    # /functions 先做 unpack 校验，须传非空 String 越过前置校验到达判活失败点
    r = info.invoke("/functions", String("/Any"))
    check(r.status == ResStatus.Failed and r.msg == "server has been destroyed",
          "/functions server destroyed: Failed + 契约消息")

    # /entry_info 先做 unpack 与 URL 解析校验，须传合法 String url 越过前置校验
    r = info.invoke("/entry_info", String("/Any/f"))
    check(r.status == ResStatus.Failed and r.msg == "server has been destroyed",
          "/entry_info server destroyed: Failed + 契约消息")

    r = info.invoke("/all", None)
    check(r.status == ResStatus.Failed and r.msg == "server has been destroyed",
          "/all server destroyed: Failed + 契约消息")

    del info
    check(True, "destroyed 实例释放无崩溃（弱引用悬垂路径安全收尾）")

    # ============ 单例初始化（S1-S7 共用） ============
    server().async_thread(1).init()
    check(server().instance() is not None, "init 拉起单例与 5 个内置服务")

    srv_ref = server().instance()

    # ============ S1. /services ============
    print("===== S1. /services 端点 =====")
    resp = srv_info().services()
    check(resp.status == ResStatus.Succeeded and resp.msg ==
          "ok", "/services 返回 Succeeded + ok")

    names = unpack_string_array(resp)
    check(name_in(names, "/YomkFunctionPool"),
          "/services 含内置 /YomkFunctionPool")
    check(name_in(names, "/YomkContext"), "/services 含内置 /YomkContext")
    check(name_in(names, "/YomkEventLoop"), "/services 含内置 /YomkEventLoop")
    check(name_in(names, "/YomkLogger"), "/services 含内置 /YomkLogger")
    check(name_in(names, "/YomkServerInfo"), "/services 含内置 /YomkServerInfo")

    check(server().srv_ptr(FmtSrv(srv_ref)).srv_name(
        "/FmtSrv").add() == 0, "注册 FmtSrv 返回 0")
    check(name_in(unpack_string_array(srv_info().services()), "/FmtSrv"),
          "/services 实时反映新增服务")

    check(server().srv_name("/FmtSrv").remove() == 0, "删除 FmtSrv 返回 0")
    check(not name_in(unpack_string_array(srv_info().services()), "/FmtSrv"),
          "/services 实时反映服务删除")

    check(server().srv_ptr(FmtSrv(srv_ref)).srv_name("/FmtSrv").add()
          == 0, "重注册 FmtSrv（供 S2-S5 使用）")
    check(name_in(unpack_string_array(srv_info().services()), "/FmtSrv"),
          "/services 重注册后恢复")

    # ============ S2. /functions ============
    print("===== S2. /functions 端点 =====")
    resp = srv_info().srv_name("/FmtSrv").functions()
    check(resp.status == ResStatus.Succeeded,
          "/functions(FmtSrv) 返回 Succeeded")
    funcs = unpack_func_info_list(resp)
    check(len(funcs) == 2, f"FmtSrv 恰 2 个功能函数: {len(funcs)}")
    check(find_func(funcs, "/echo") is not None and
          find_func(funcs, "/echo").msg_name == "yomk.msgs.String",
          "四参安装元数据 \"/echo\" msg_name == String.TYPE_NAME（全限定）")
    check(find_func(funcs, "/ping") is not None and
          find_func(funcs, "/ping").msg_name == "",
          "两参安装元数据 \"/ping\" msg_name 为空")

    empty = srv_info().srv_name("").functions()
    check(empty.status == ResStatus.Invalid and empty.msg == "srvName is empty",
          "空 srvName 返回 Invalid + 契约消息: " + empty.msg)

    no_srv = srv_info().srv_name("/NoSuchSrv").functions()
    check(no_srv.status == ResStatus.Succeeded and unpack_func_info_list(no_srv) == [],
          "不存在服务返回 Succeeded + 空列表（现状契约）")

    ctx = srv_info().srv_name("/YomkContext").functions()
    ctx_funcs = unpack_func_info_list(ctx)
    check(ctx.status == ResStatus.Succeeded and
          find_func(ctx_funcs, "/create") is not None and
          find_func(ctx_funcs, "/create").msg_name == "yomk.msgs.ctx.ContextOpts",
          "内置 /YomkContext 含 \"/create\" 且 msg_name == ContextOpts.TYPE_NAME（全限定）")
    check(find_func(ctx_funcs, "/keys") is not None and
          find_func(ctx_funcs, "/keys").msg_name == "yomk.msgs.String",
          "内置 /YomkContext \"/keys\" 闭环 3 补声明 String.TYPE_NAME")

    self_resp = srv_info().srv_name("/YomkServerInfo").functions()
    self_funcs = unpack_func_info_list(self_resp)
    check(self_resp.status == ResStatus.Succeeded and len(self_funcs) == 4,
          "/YomkServerInfo 自身恰 4 个端点")
    check(find_func(self_funcs, "/entry_info") is not None and
          find_func(self_funcs, "/entry_info").msg_name == "yomk.msgs.String" and
          find_func(self_funcs, "/all") is not None,
          "自身清单含带类型与无类型两种端点")

    # ============ S3. /entry_info ============
    print("===== S3. /entry_info 端点 =====")
    hit_typed = srv_info().fn_url("/FmtSrv/echo").info()
    check(hit_typed.status == ResStatus.Succeeded and hit_typed.msg == "ok",
          "命中四参函数：Succeeded 且 msg 恒为 ok")
    check(isinstance(hit_typed.data, FunctionEntryInfo),
          "命中四参函数：数据为 FunctionEntryInfo 包")
    check(hit_typed.data is not None and hit_typed.data.func_name == "/echo"
          and hit_typed.data.msg_name == "yomk.msgs.String",
          "命中四参函数字段 func_name/msg_name 一致")
    check(hit_typed.data is not None and hit_typed.data.description == "echo demo description",
          "四参函数 description 承载函数说明")

    hit_plain = srv_info().fn_url("/FmtSrv/ping").info()
    check(hit_plain.status == ResStatus.Succeeded and hit_plain.msg == "ok",
          "命中两参函数：Succeeded 且 msg 恒为 ok")
    check(hit_plain.data is not None and hit_plain.data.func_name == "/ping"
          and hit_plain.data.msg_name == "",
          "命中两参函数字段 func_name 一致且 msg_name 为空")
    check(hit_plain.data is not None and hit_plain.data.description == "",
          "无说明函数 description 为空（结构化包恒挂）")

    empty_url = srv_info().fn_url("").info()
    check(empty_url.status == ResStatus.Failed and "please start with /" in empty_url.msg,
          "空 url 返回 Failed + please start with /: " + empty_url.msg)

    no_slash = srv_info().fn_url("abc").info()
    check(no_slash.status == ResStatus.Failed and "please start with /" in no_slash.msg,
          "无 / 开头返回 Failed + please start with /")

    no_func_part = srv_info().fn_url("/FmtSrv").info()
    check(no_func_part.status == ResStatus.Failed
          and no_func_part.msg == "url parse error: /FmtSrv, no function name",
          "无第二个 / 返回 Failed + url parse error（no function name）: " + no_func_part.msg)

    no_srv = srv_info().fn_url("/NoSuchSrv/f").info()
    check(no_srv.status == ResStatus.Failed and no_srv.msg == "service not found: /NoSuchSrv",
          "服务不存在契约消息精确匹配: " + no_srv.msg)

    no_func = srv_info().fn_url("/FmtSrv/nope").info()
    check(no_func.status == ResStatus.Failed and no_func.msg == "function not found: /FmtSrv/nope",
          "函数不存在契约消息精确匹配: " + no_func.msg)

    null_msg = server().url("/YomkServerInfo/entry_info").request()
    check(null_msg.status == ResStatus.Failed
          and null_msg.msg == "msg is not yomk.msgs.String, got 'null'",
          "null msg 返回 Failed + unpack 契约消息（体系外对象报 null）")

    # ============ S4. /all ============
    print("===== S4. /all 端点 =====")
    resp = srv_info().all()
    check(resp.status == ResStatus.Succeeded and resp.msg ==
          "ok", "/all 返回 Succeeded + ok")

    all_list = resp.data
    check(isinstance(all_list, list) and len(all_list) > 0 and
          all(isinstance(srv, ServiceInfo) for srv in all_list),
          "/all 输出非空且为 ServiceInfo 层级列表")

    # FmtSrv 段：按 service_name 查条目，段内字典序 /echo 在 /ping 前
    fmt = find_service_info(all_list, "/FmtSrv")
    check(fmt is not None, "/all 含 FmtSrv 服务条目")
    check(fmt is not None and len(fmt.funcs) == 2 and
          fmt.funcs[0].func_name == "/echo" and fmt.funcs[0].msg_name == "yomk.msgs.String" and
          fmt.funcs[1].func_name == "/ping" and fmt.funcs[1].msg_name == "",
          "FmtSrv 段：/echo [String] 与 /ping 字段齐全（字典序）")

    # 内置 /YomkServerInfo 段：4 端点齐全（/services、/all 无类型，/functions 带 [String]）
    self_srv = find_service_info(all_list, "/YomkServerInfo")
    check(self_srv is not None, "/all 含 /YomkServerInfo 服务条目")
    check(find_func_info(self_srv, "/services") is not None,
          "内置段含 \"/services\" 条目")
    check(find_func_info(self_srv, "/functions") is not None and
          find_func_info(
              self_srv, "/functions").msg_name == "yomk.msgs.String",
          "内置段含 \"/functions\" 条目且 msg_name == \"String\"")
    check(find_func_info(self_srv, "/all") is not None,
          "内置段含 \"/all\" 条目")

    # ============ S5. 轻量并发快照一致性 ============
    print("===== S5. 并发 churn × 内省快照一致性 =====")

    def churn_fn(tid):
        for rnd in range(50):
            name = f"/Churn{tid}_{rnd}"
            if server().srv_ptr(ChurnSrv(srv_ref)).srv_name(name).add() != 0:
                g_add_fail.append(1)
            if server().srv_name(name).remove() != 0:
                g_del_fail.append(1)

    def introspect_fn():
        for _ in range(200):
            services = srv_info().services()
            if services.status != ResStatus.Succeeded:
                g_bad_status.append(1)
            elif not name_in(unpack_string_array(services), "/FmtSrv"):
                g_miss_fmt.append(1)   # FmtSrv 恒存活，快照不得丢失

            functions = srv_info().srv_name("/FmtSrv").functions()
            if functions.status != ResStatus.Succeeded or len(unpack_func_info_list(functions)) != 2:
                g_bad_funcs.append(1)

            if srv_info().fn_url("/FmtSrv/ping").info().status != ResStatus.Succeeded:
                g_bad_status.append(1)

            if srv_info().all().status != ResStatus.Succeeded:
                g_bad_status.append(1)

    threads = [threading.Thread(target=churn_fn, args=(tid,))
               for tid in range(3)]
    threads += [threading.Thread(target=introspect_fn) for _ in range(3)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    check(len(g_add_fail) == 0 and len(g_del_fail)
          == 0, "churn 150 轮 add/del 全部成功")
    check(len(g_bad_status) == 0, "并发内省 4 端点状态全部合法")
    check(len(g_miss_fmt) == 0, "/services 快照恒含存活服务 /FmtSrv")
    check(len(g_bad_funcs) == 0, "/functions(\"/FmtSrv\") 快照恒为 2 条")

    # churn 收尾：无残留、存活服务仍可调用
    names = unpack_string_array(srv_info().services())
    churn_left = [n for n in names if n.startswith("/Churn")]
    check(not churn_left, "churn 后服务表无 /Churn 残留")
    check(server().url("/FmtSrv/ping").request().status == ResStatus.Succeeded,
          "并发结束后 FmtSrv 仍可正常调用")

    # ============ S6. 内置服务删除/重注册自举契约 ============
    print("===== S6. 内置服务删除/重注册自举契约 =====")
    check(server().srv_name("/YomkServerInfo").remove()
          == 0, "删除内置 /YomkServerInfo 返回 0")

    deleted = srv_info().services()
    check(deleted.status == ResStatus.Failed and deleted.msg == "service not found: /YomkServerInfo",
          "删除后内省端点不可路由: " + deleted.msg)

    check(not name_in(srv_ref.service_names(), "/YomkServerInfo"),
          "服务表快照不再含 /YomkServerInfo")

    # 无参重注册：new_service 不改名，构造函数固定名 "/YomkServerInfo" 生效
    check(server().srv(YomkServerInfo).create() == 0,
          "new_service 无参重注册返回 0（构造函数固定名生效）")

    restored = srv_info().services()
    check(restored.status == ResStatus.Succeeded and name_in(unpack_string_array(restored), "/YomkServerInfo"),
          "重注册后自举恢复：/services Succeeded 且含自身")
    check(find_service_info(srv_info().all().data, "/YomkServerInfo") is not None,
          "重注册后 /all 含自身段（自举查询成功）")

    # ============ S7. 超长名内省边界（65536 字符服务名，对齐 FPC1-S8） ============
    print("===== S7. 超长名内省边界（65536 字符服务名） =====")
    long_name = "/Long" + "x" * 65531
    check(len(long_name) == 65536, "超长服务名长度 65536")

    check(server().srv_ptr(FmtSrv(srv_ref)).srv_name(
        long_name).add() == 0, "超长名服务注册返回 0")
    check(name_in(unpack_string_array(srv_info().services()), long_name),
          "/services 行完整包含超长服务名（无截断）")

    long_funcs = srv_info().srv_name(long_name).functions()
    long_func_list = unpack_func_info_list(long_funcs)
    check(long_funcs.status == ResStatus.Succeeded and len(long_func_list) == 2,
          "超长名服务 /functions 返回 2 条")
    check(find_func(long_func_list, "/echo") is not None and
          find_func(long_func_list, "/echo").msg_name == "yomk.msgs.String" and
          find_func(long_func_list, "/ping") is not None,
          "超长名下函数元数据字段完整")

    long_function = srv_info().fn_url(long_name + "/ping").info()
    check(long_function.status == ResStatus.Succeeded and long_function.msg == "ok",
          "超长名下 /entry_info URL 二段解析正确（msg 恒为 ok）")
    check(long_function.data is not None and long_function.data.func_name == "/ping",
          "超长名下 URL 二段解析正确（func_name == \"/ping\"）")

    long_srv = find_service_info(srv_info().all().data, long_name)
    check(long_srv is not None, "/all 含超长服务名条目（无截断）")
    check(long_srv is not None and len(long_srv.funcs) == 2 and
          long_srv.funcs[0].func_name == "/echo" and
          long_srv.funcs[0].msg_name == "yomk.msgs.String" and
          long_srv.funcs[1].func_name == "/ping",
          "/all 超长条目函数字段完整（echo [String] 与 ping，无截断）")

    check(server().srv_name(long_name).remove() == 0, "超长名服务删除返回 0")
    check(not name_in(unpack_string_array(srv_info().services()), long_name),
          "删除后 /services 不再含超长名")

    # ============ 单例收尾 ============
    server().shutdown()
    check(server().instance() is None, "shutdown 后单例清空")

    print(("ALL PASSED" if FAIL == 0 else "SOME FAILED") + f" ({FAIL} failed)")
    sys.exit(0 if FAIL == 0 else 1)


if __name__ == "__main__":
    main()
