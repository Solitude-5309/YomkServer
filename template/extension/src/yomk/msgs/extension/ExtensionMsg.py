# 扩展消息类型定义（标准形态：继承 YomkMsg 免费得 TYPE_NAME——运行期类型名
# 自动生成、随类重命名跟随，禁止手写；unpack 精确比对 / install_func 声明
# / 错误文案统一消费它，无需任何手写报文名）

from yomk.msgs import YomkMsg


class ExtEchoReq(YomkMsg):
    """Echo request message: text is echoed back verbatim.

    回显请求包：text 为调用方待回显文本（发送侧任意载荷可直传，
    端点体内 unpack 自守卫）。同型回显只是示例逻辑，类型本身按真实业务替换。
    """

    def __init__(self, text):
        self.text = text

    def __repr__(self):
        return f"ExtEchoReq(text={self.text!r})"


class ExtEchoRsp(YomkMsg):
    """Echo response message: strong-typed payload carried at Response.data.

    回显应答包：作为 Response.data 承载强类型回包（强类型回包形态）。
    """

    def __init__(self, text):
        self.text = text

    def __repr__(self):
        return f"ExtEchoRsp(text={self.text!r})"
