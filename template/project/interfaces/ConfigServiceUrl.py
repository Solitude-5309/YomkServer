# /ConfigService/* 工程自有服务 URL 常量与内省描述：与框架各域常量池同风格
# （参考 yomk/url/extension），URL 常量集中在前、五章节 DESC 常量集中在后
# （与 URL 按序一一对应，install_func 第三/四参引用；格式惯例见
# docs/YomkServer.md「内省描述惯例」，内省描述为推荐惯例而非强制）。
# 与 C++ 版 interfaces/ConfigServiceUrl.h 对应；工程自有服务的常量落工程
# 本地 interfaces/ 目录（工程是独立程序，不并入框架 yomk.url 常量池）。

# /ConfigService/* —— URL 常量
CFG_LOAD = "/ConfigService/load"
CFG_GET = "/ConfigService/get"
CFG_SET = "/ConfigService/set"
CFG_RELOAD = "/ConfigService/reload"
CFG_VERSION = "/ConfigService/version"

# /ConfigService/* —— 内省描述常量（与上方 URL 常量按序一一对应）
CFG_LOAD_DESC = """
# Overview
从 ContextOpts 指定路径加载配置文件（JSON），整体载入内存配置表。

# Inputs
无（不带请求包）；配置文件路径取自 ContextOpts 键 config_path（String 包，缺省空串）。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行：读取文件并 json 解析后整体替换内存表；dot-path 嵌套键在 /get 时逐段解析，本端点不做展平。

# Notes
ContextOpts 无路径键或值为空串 → Failed；文件打不开或 JSON 解析失败 → Failed（msg 携带路径与异常），此时内存表保留旧值不清空。
"""
CFG_GET_DESC = """
# Overview
按 dot-path 键查询内存配置值。

# Inputs
ConfigKey 包，key 为配置键（"a.b.c" 形式逐段下钻）。

# Outputs
data 为 String 包——值为字符串时原样，非字符串值 JSON 序列化（ensure_ascii=False）；msg "ok"。

# Behavior
同步纯读，不修改内存表；幂等。

# Notes
键不存在或路径中间段非 dict → Failed "key not found: <键>"；请求消息非 ConfigKey → Failed（unpack 生成期望/实际类型文案）。
"""
CFG_SET_DESC = """
# Overview
按 dot-path 键写内存配置值；不落盘。

# Inputs
ConfigKeyValue 包，key 与 value。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行：路径中间段缺失时逐级建 dict（setdefault），末段覆盖写；同值重写结果不变（幂等）；持久化需自行实现 /load 的逆操作。

# Notes
路径中间段遇非 dict → Failed "invalid key path: <键>"；请求消息非 ConfigKeyValue → Failed；不校验键值合法性。
"""
CFG_RELOAD_DESC = """
# Overview
重新从 ContextOpts 指定路径读取配置文件，整体替换内存配置表。

# Inputs
无（不带请求包）；路径取自 ContextOpts 键 config_path。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行：与 /load 同一读取逻辑；加载成功整体替换内存表，失败保留旧表（不清空后重试）。

# Notes
ContextOpts 无路径键或值为空串 → Failed；文件打不开或 JSON 解析失败 → Failed 且旧表保留。
"""
CFG_VERSION_DESC = """
# Overview
返回工程版本号。

# Inputs
无（不带请求包）。

# Outputs
data 为 String 包（版本号），msg "ok"。

# Behavior
同步纯读，不修改任何状态；幂等。

# Notes
版本号单一来源为 typedefine/TypeDefine.py 的 APP_VERSION 常量（与 C++ 版编译期注入 APP_VERSION 宏口径不同），运行期不可变。
"""
