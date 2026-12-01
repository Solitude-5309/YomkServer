from pathlib import Path
from typedefine.TypeDefine import CTX_CONFIG_PATH
from interfaces.ConfigServiceUrl import CFG_GET, CFG_LOAD, CFG_VERSION
from interfaces.ProjectMsg import ConfigKey
from services.ConfigService import ConfigService
from yomk.boot import YomkBoot
from yomk.server import server
from yomk.srv_info import srv_info
from yomk.event_loop import event_loop
from yomk.fn_pool import fn_pool
from yomk.ctx import ctx
from yomk.log import log
from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.YomkMsg import unpack


class MyBoot(YomkBoot):
    def __init__(self, srv_names):
        super().__init__()
        self.srv_names = srv_names

    def before(self):
        log().tag("MyBoot::before").info("starting...")

        # 通过 __file__ 推导配置文件路径
        project_dir = Path(__file__).resolve().parent.parent
        config_path = str(project_dir / "config" / "config.json")
        # 上下文值一律消息包：路径以 String 消息写入
        ctx().key(CTX_CONFIG_PATH).value(String(config_path)).create()
        log().tag("MyBoot::before").info("config path: ", config_path)
        return 0

    def start(self):
        # 服务创建器映射表
        cur_srvs = {
            "/ConfigService": lambda: ConfigService(server().instance()),
        }

        # 根据 srv_names 按需启动服务
        for srv_name in self.srv_names:
            if srv_name in cur_srvs:
                if server().srv_ptr(cur_srvs[srv_name]()).srv_name(srv_name).add() != 0:
                    return -1

        return 0

    def after(self):
        # 请求链一律引用 URL 常量（见 interfaces/ConfigServiceUrl.py）
        resp = server().url(CFG_LOAD).request()
        if resp.status != ResStatus.Succeeded:
            log().tag("MyBoot::after").error("load config failed: ", resp.msg)
            return -1
        log().tag("MyBoot::after").info("started successfully.")

        resp = server().url(CFG_GET).msg(ConfigKey("name")).request()
        if resp.status != ResStatus.Succeeded:
            log().tag("MyBoot::after").error("get config name failed: ", resp.msg)
            return -1
        log().tag("MyBoot::after").info("config name: ", resp.data.value)

        # 验证版本号接口：获取并输出工程版本号（typedefine/TypeDefine.py 定义的 APP_VERSION 常量）
        resp = server().url(CFG_VERSION).request()
        if resp.status != ResStatus.Succeeded:
            log().tag("MyBoot::after").error("get version failed: ", resp.msg)
            return -1
        log().tag("MyBoot::after").info("project version: ", resp.data.value)

        resp = server().url(CFG_GET).msg(ConfigKey("description")).request()
        if resp.status != ResStatus.Succeeded:
            log().tag("MyBoot::after").error("get config description failed: ", resp.msg)
            return -1
        log().tag("MyBoot::after").info("config description: ", resp.data.value)

        # ---- 框架要素演示：内省消费 ----
        # 经 /YomkServerInfo 查询 ConfigService 函数清单——不读服务源码即可获得每个端点的
        # 期望消息类型与语义描述（install_func 第三/四参，描述常量见 interfaces/ConfigServiceUrl.py）；
        # agent/运维据此理解端点契约、自纠调用行为
        resp = srv_info().srv_name("/ConfigService").functions()
        if resp.status != ResStatus.Succeeded:
            log().tag("MyBoot::after").error("introspect functions failed: ", resp.msg)
            return -1
        log().tag("MyBoot::after").info(
            "---- ConfigService 内省（/functions，", len(resp.data), " 个端点）----")
        for fn in resp.data:
            # description 为多行语义块（五章节：# Overview / # Inputs / # Outputs / # Behavior / # Notes），原样透出
            log().tag("MyBoot::after").info(fn.func_name, "  期望消息: ",
                                            fn.msg_name if fn.msg_name else "(无)", "\n", fn.description)

        # ---- 框架要素演示：异步请求 ----
        # async_cb(cb) 分面：投出后立即返回，应答在回调内处理，不阻塞启动流程
        server().url(CFG_GET).async_cb(
            lambda r: log().tag("MyBoot::after").info(
                "async get name: ", r.data.value if r.status == ResStatus.Succeeded else r.msg)
        ).msg(ConfigKey("name")).request()

        # ---- 框架要素演示：EventLoop ----
        # 线程隔离事件循环：建一个名为 work 的循环，投一条事件，处理器在循环自有线程执行
        def on_event(msg) -> Response:
            r = unpack(msg, String)
            if not r:
                return Response(ResStatus.Failed, r.error)
            log().tag("MyBoot::after").info("event loop got: ", r.msg.value)
            return Response(ResStatus.Succeeded, "ok")

        event_loop().loop("work").handle_fn(on_event).msg_name(String.TYPE_NAME).start()
        event_loop().msg(String("hello from loop")).loop("work").post()

        # ---- 框架要素演示：FunctionPool ----
        # 动态公共函数池：运行期按名安装一个函数，随后按名调用（不经 URL 路由，供各处共享复用）
        def concat(msg) -> Response:
            r = unpack(msg, String)
            if not r:
                return Response(ResStatus.Failed, r.error)
            return Response(ResStatus.Succeeded, "ok", String(r.msg.value + "!"))

        fn_pool().fn_name("concat").fn(concat).msg_name(String.TYPE_NAME).install()
        resp = fn_pool().fn_name("concat").msg(String("TemplateProject")).call()
        if resp.status == ResStatus.Succeeded:
            log().tag("MyBoot::after").info("fn_pool concat: ", resp.data.value)

        return 0
