# 扩展运行时服务（第三方运行时扩展示例）
# 纪律：第三方服务不做隐式发现——使用方须显式 server().srv(ExtensionService).create()
# 注册（见 test/test_extension.py）；框架只拉起 5 个内置服务。
# 调用方推荐优先使用框架封装好的统一请求接口访问本服务：
#   server().url(EXTENSION_ECHO).msg(ExtEchoReq("hello ext")).request()
from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.YomkMsg import unpack
from yomk.msgs.extension import ExtEchoReq, ExtEchoRsp
from yomk.url.extension import EXTENSION_ECHO_DESC, EXTENSION_VERSION_DESC
from yomk.log import log
from yomk.server import YomkService


class ExtensionService(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/ExtensionService")

    def init(self):
        # 第三参传 msg.TYPE_NAME（禁止手写字面量，与框架服务同规）；
        # 第四参内省描述为推荐惯例而非强制，常量与 URL 同置 yomk.url.extension 常量池
        self.install_func("/echo", self.echo, ExtEchoReq.TYPE_NAME, EXTENSION_ECHO_DESC)
        self.install_func("/version", self.version, "", EXTENSION_VERSION_DESC)
        log().tag("ExtensionService::init").info(
            "install func [ /echo /version ] to ", self.get_name())
        return 0

    def echo(self, msg):
        # 端点体内 unpack 判真取消息、判假取 r.error（责任在端点作者，框架不做分发校验）；
        # 失败文案已由 unpack 生成——期望/实际双侧均为 TYPE_NAME，零手写报文名；
        # 返回框架 Response，强类型回包以 ExtEchoRsp 承载在 data 位（req/rsp 分型惯例形态）
        r = unpack(msg, ExtEchoReq)
        if not r:
            return Response(ResStatus.Failed, r.error)
        return Response(ResStatus.Succeeded, "echo", ExtEchoRsp(r.msg.text))

    def version(self, msg):
        # 版本查询终结（对齐 C++ ExtensionService::version）：版本号单一来源为
        # yomk.extension.__init__.__version__，调用期延迟导入避开循环 import；
        # 回包用标准消息 String 承载（无包只读查询 + 标准消息回包形态）
        from yomk.extension import __version__
        return Response(ResStatus.Succeeded, "ok", String(f"extension v{__version__}"))
