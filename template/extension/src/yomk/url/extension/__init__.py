# /ExtensionService/* 第三方扩展 URL 常量与内省描述（与框架 src/yomk/url/<域>/ 同构）。
# yomk.url 为纯命名空间层（与 yomk.msgs 同构，无 __init__）：扩展自带 yomk/url/extension/
# 叶子子包即可并入框架常量池，与 yomk/url/ctx 等平级共存。
#
# 使用方式（推荐优先）：统一请求接口（server 域链式形态，屏蔽 URL 之下的路由细节）
#   server().url(EXTENSION_ECHO).msg(ExtensionRequest("hello ext")).request()
# 扩展域 builder（extension().version() 等）为可选件，只封装模块自有接口。
# 内省描述（*_DESC 五章节格式）为推荐惯例而非强制（见 docs/YomkServer.md「内省描述惯例」），
# 本模板作为示例填写——第三方扩展可自行取舍。
__all__ = [
    "EXTENSION_ECHO",
    "EXTENSION_VERSION",
    "EXTENSION_ECHO_DESC",
    "EXTENSION_VERSION_DESC",
]

EXTENSION_ECHO = "/ExtensionService/echo"
EXTENSION_VERSION = "/ExtensionService/version"

EXTENSION_ECHO_DESC = """
# Overview
回显端点：接收 ExtensionRequest 请求包，将其 payload 原样回填进 ExtensionResponse 返回，演示扩展端点的标准声明/守卫/强类型回包形态。

# Inputs
ExtensionRequest 包：payload 为调用方自定义回显载荷（发送侧任意对象可直传，端点体内 unpack 自守卫）。

# Outputs
data 为 ExtensionResponse 包（status "ok"、msg "echo"、data 位为请求 payload 原样），msg "echo"；msg 非 ExtensionRequest 时 data 无负载，msg 为 unpack 生成的期望/实际类型文案。

# Behavior
同步纯读无副作用，请求载荷不落任何存储；幂等，任意次调用结果一致。

# Notes
msg 非 ExtensionRequest → Failed（unpack 判假，返回 eNo + r.error 文案，零手写报文名）；payload 本身不校验内容（任意对象透传）。
"""
EXTENSION_VERSION_DESC = """
# Overview
版本查询端点：返回扩展自身版本号字符串，演示最小端点形态（无请求包、延迟导入）。

# Inputs
无（不带请求包）。

# Outputs
data 为字符串 "extension v<版本>"；msg "ok"。版本号单一来源为 yomk.extension.__version__。

# Behavior
同步纯读，幂等；调用期延迟导入 yomk.extension 避开循环 import（本模块由 yomk.extension 导入）。

# Notes
无附加约束——请求包不校验，任何载荷均可调用；版本号以安装时 yomk/extension/__init__.py 的 __version__ 为准。
"""
