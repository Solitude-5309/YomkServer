# YomkServerPy 工程示例

> 示例0 / 示例7 以框架仓库（YomkServerPy 仓库）`template/project/`、`template/extension/` 为蓝本，核心代码与模板一致，README 为删节版。**模板为权威源：修改模板必须同步本文对应文件段**（模板中 `TemplateProject`/`extension` 即占位符实例）。**生成工程/扩展时优先复制模板目录并替换占位符（复制时排除 `__pycache__` 等构建产物）**；模板目录不存在时按下文逐文件生成。所有 API 均为六模块七入口链式形态（`server()/ctx()/fn_pool()/event_loop()/log()/log_mgr()/srv_info()`，累积前置、无参终结；术语口径唯一权威出处见 [reference.md](reference.md) 开头「术语口径」节）。

## 目录

- [示例0：标准工程模板（创建新工程时必须生成）](#示例0标准工程模板创建新工程时必须生成)
- [示例1：扩展业务服务（在已有工程中添加新服务）](#示例1扩展业务服务在已有工程中添加新服务)
- [示例2：上下文 Checker/Monitor](#示例2上下文-checkermonitor)
- [示例3：EventLoop 异步事件处理](#示例3eventloop-异步事件处理)
- [示例4：FunctionPool 公共函数池](#示例4functionpool-公共函数池)
- [示例5：服务内省（调试）](#示例5服务内省调试)
- [示例6：日志](#示例6日志)
- [示例7：创建扩展库（yomk 命名空间并入形态）](#示例7创建扩展库yomk-命名空间并入形态)

## 示例0：标准工程模板（创建新工程时必须生成）

将 `TemplateProject` 替换为用户指定的工程名，所有文件必须完整生成。本节与框架仓库根 `template/project/` 逐文件零漂移（漂移即以模板为准修正本节）。

### 目录结构
```text
TemplateProject/
├── main.py
├── boot/
│   └── MyBoot.py
├── config/
│   └── config.json
├── interfaces/
│   ├── ProjectMsg.py
│   └── ConfigServiceUrl.py
├── services/
│   └── ConfigService.py
├── typedefine/
│   └── TypeDefine.py
├── test/
├── scripts/
├── check_yomk_server.py
└── README.md
```

### main.py
```python
from yomk.server import server
from yomk.log import log
from boot.MyBoot import MyBoot

server().boot(MyBoot(["/ConfigService"])).run()
log().tag("main").info("running, press Enter to exit.")
try:
    input()
except (EOFError, KeyboardInterrupt):
    pass  # Ctrl-D/Ctrl-C（Windows: Ctrl-Z+Enter / Ctrl-C）同样走优雅关闭（不接住则异常冲垮主线程后依旧挂死）
# 优雅关闭是生命周期最后一环：不停服则进程退出时解释器先 join 非守护线程
# （事件循环 worker 永不被 notify），进程挂死——atexit 兜底晚于该 join
server().shutdown()
```

### boot/MyBoot.py
```python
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
```

### typedefine/TypeDefine.py
```python
"""
Type Define
统一存放常量定义、类型定义等可复用公共定义
"""

# 上下文键名（ctx 域 /YomkContext）
CTX_CONFIG_PATH = "config_path"

# 工程版本号（单一来源：本文件）
APP_VERSION = "0.0.1"
```

### interfaces/ProjectMsg.py
```python
# ConfigService 消息包（标准形态：继承 YomkMsg 免费得 TYPE_NAME——运行期类型名
# 自动生成、随类重命名跟随，禁止手写；unpack 精确比对 / install_func 声明 /
# 错误文案统一消费它，无需任何手写报文名）
# 与 C++ 版 interfaces/ProjectMsg.h + ProjectPayload.h 对应：Python 无独立
# Payload 层——YomkMsg 子类字段即载荷，声明即完成 C++ 侧 Payload struct +
# YOMK_DEFINE_MSG_NS 两步

from yomk.msgs import YomkMsg


class ConfigKey(YomkMsg):
    def __init__(self, key: str):
        self.key = key


class ConfigKeyValue(YomkMsg):
    def __init__(self, key: str, value: str):
        self.key = key
        self.value = value
```

### interfaces/ConfigServiceUrl.py
```python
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
从上下文指定路径加载配置文件（JSON），整体载入内存配置表。

# Inputs
无（不带请求包）；配置文件路径取自上下文键 config_path（String 包，缺省空串）。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行：读取文件并 json 解析后整体替换内存表；dot-path 嵌套键在 /get 时逐段解析，本端点不做展平。

# Notes
上下文无路径键或值为空串 → Failed；文件打不开或 JSON 解析失败 → Failed（msg 携带路径与异常），此时内存表保留旧值不清空。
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
重新从上下文指定路径读取配置文件，整体替换内存配置表。

# Inputs
无（不带请求包）；路径取自上下文键 config_path。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行：与 /load 同一读取逻辑；加载成功整体替换内存表，失败保留旧表（不清空后重试）。

# Notes
上下文无路径键或值为空串 → Failed；文件打不开或 JSON 解析失败 → Failed 且旧表保留。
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
```

### services/ConfigService.py
```python
import json
from typedefine.TypeDefine import CTX_CONFIG_PATH, APP_VERSION
from interfaces.ConfigServiceUrl import (CFG_GET_DESC, CFG_LOAD_DESC,
                                         CFG_RELOAD_DESC, CFG_SET_DESC,
                                         CFG_VERSION_DESC)
from interfaces.ProjectMsg import ConfigKey, ConfigKeyValue
from yomk.server import YomkService
from yomk.ctx import ctx
from yomk.log import log
from yomk.msgs import String
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.YomkMsg import unpack


class ConfigService(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/ConfigService")
        self.config_path = ""
        self.config_json = {}

    def init(self):
        # 端点声明第三参传 msg.TYPE_NAME（禁止手写字面量，与框架服务同规）；
        # 第四参内省描述为推荐惯例而非强制，常量与 URL 同置 interfaces/ConfigServiceUrl.py
        self.install_func("/load", self.load_config, "", CFG_LOAD_DESC)
        self.install_func("/get", self.get_config, ConfigKey.TYPE_NAME, CFG_GET_DESC)
        self.install_func("/set", self.set_config, ConfigKeyValue.TYPE_NAME, CFG_SET_DESC)
        self.install_func("/reload", self.reload_config, "", CFG_RELOAD_DESC)
        self.install_func("/version", self.version, "", CFG_VERSION_DESC)
        log().tag("ConfigService::init").info("install func [ /load /get /set /reload /version ] to ", self.get_name())

    def load_config(self, msg):
        # 类型化读：msg(String) 声明期望类型，with_default 传同类型消息或 None
        cfg = ctx().key(CTX_CONFIG_PATH).msg(String).with_default(String("")).get()
        self.config_path = cfg.value
        if not self.config_path:
            return Response(ResStatus.Failed, "config_path not found in context")
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_json = json.load(f)
        except Exception as e:
            return Response(ResStatus.Failed, f"failed to open: {self.config_path}, {e}")
        log().tag("ConfigService::load_config").info("loaded: ", self.config_path)
        return Response(ResStatus.Succeeded, "ok")

    def get_config(self, msg):
        # 端点体内 unpack 判真取消息、判假取 r.error（责任在端点作者，框架不做分发校验）；
        # 失败文案由 unpack 生成——期望/实际双侧均为 TYPE_NAME，零手写报文名
        r = unpack(msg, ConfigKey)
        if not r:
            return Response(ResStatus.Failed, r.error)
        tokens = r.msg.key.split('.')
        current = self.config_json
        for token in tokens:
            if not isinstance(current, dict) or token not in current:
                return Response(ResStatus.Failed, "key not found: " + r.msg.key)
            current = current[token]

        if isinstance(current, str):
            value = current
        else:
            value = json.dumps(current, ensure_ascii=False)
        return Response(ResStatus.Succeeded, "ok", String(value))

    def set_config(self, msg):
        r = unpack(msg, ConfigKeyValue)
        if not r:
            return Response(ResStatus.Failed, r.error)
        tokens = r.msg.key.split('.')
        current = self.config_json
        for token in tokens[:-1]:
            if not isinstance(current, dict):
                return Response(ResStatus.Failed, "invalid key path: " + r.msg.key)
            current = current.setdefault(token, {})
        current[tokens[-1]] = r.msg.value
        log().tag("ConfigService::set_config").info("set ", r.msg.key, " = ", r.msg.value)
        return Response(ResStatus.Succeeded, "ok")

    def reload_config(self, msg):
        # reload 先回取 context 中的 config_path，缺失即 Failed
        cfg = ctx().key(CTX_CONFIG_PATH).msg(String).with_default(String("")).get()
        self.config_path = cfg.value
        if not self.config_path:
            return Response(ResStatus.Failed, "config_path not found in context")
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_json = json.load(f)
        except Exception as e:
            return Response(ResStatus.Failed, f"failed to reload: {self.config_path}, {e}")
        log().tag("ConfigService::reload_config").info("reloaded: ", self.config_path)
        return Response(ResStatus.Succeeded, "ok")

    def version(self, msg):
        # 版本号来自 typedefine/TypeDefine.py 定义的 APP_VERSION 常量；标准消息 String 包承载
        return Response(ResStatus.Succeeded, "ok", String(APP_VERSION))
```

### config/config.json
```json
{
    "name": "TemplateProject",
    "description": "Create a new project based on YomkServerPy"
}
```

### check_yomk_server.py
```python
#!/usr/bin/env python3
"""工程环境检查脚本。

用法: python3 check_yomk_server.py（在任意目录执行均可）
检查 YomkServerPy 运行环境（whl 安装后天然可达，本脚本只做检查）
跨平台: 原 bash 时代结束，Windows 直接 python check_yomk_server.py
"""
import importlib.util
import sys
from pathlib import Path

# 工程根 = 本脚本所在目录（绝对路径，供结尾启动命令整行复制，不依赖调用方 cwd）
PROJECT_ROOT = Path(__file__).resolve().parent


def setup_stdio() -> None:
    """stdout 统一 UTF-8（Windows 控制台默认代码页可能为 GBK）。"""
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")


def main() -> int:
    setup_stdio()
    print("== YomkServerPy 环境检查 ==")
    print(f"-- python: {sys.version.split()[0]}（{sys.executable}）")

    spec = importlib.util.find_spec("yomk.server")
    if spec is None or not spec.origin:
        print("错误: 无法导入 yomk.server（当前环境未安装 YomkServerPy）")
        cmd = Path(sys.executable).stem
        print(f"提示: 在 YomkServerPy 源码仓库根执行 {cmd} build_whl.py --install 一键构建安装（装 yomk 体系），")
        print(f"  或 {cmd} -m pip install <yomkserverpy whl 路径>")
        return 1

    import yomk
    import yomk.server

    print(
        f"-- yomk 命名空间锚点: yomk.__file__ = {getattr(yomk, '__file__', None)}"
        "（None 即 PEP 420 命名空间包正常形态）"
    )
    print(f"-- 框架版本: {yomk.server.__version__}")
    print("环境检查通过，复制以下整行启动工程（在任意目录均可执行）：")
    print(f"    {Path(sys.executable).stem} {PROJECT_ROOT / 'main.py'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### README.md
````markdown
# TemplateProject

基于 [YomkServerPy](https://github.com/Solitude-5309/YomkServerPy) 模块化框架的空白工程模板。

YomkServerPy 是基于 Python 的模块化服务开发框架，核心设计理念：**「一切皆服务，一切皆请求」**。

## 前置条件

- Python >= 3.10
- YomkServerPy 已安装到系统

### 安装 YomkServerPy

```bash
# 在 YomkServerPy 源码目录下，一键构建并装入 yomk 体系（$YOMK_PREFIX_PATH）
python3 build_whl.py --install
# 或分步: python3 -m build --wheel --outdir dist . && python3 -m pip install dist/yomkserverpy-*.whl
```

安装后进当前环境 site-packages，任意终端可 `import yomk.server`，无需额外环境变量配置。

## 工程结构

```
TemplateProject/
├── main.py                 # 程序入口
├── boot/
│   └── MyBoot.py           # 生命周期管理
├── config/
│   └── config.json         # 配置文件
├── interfaces/             # 工程对外接口声明集中管理：消息包 + URL/描述常量
│   ├── ProjectMsg.py       # 消息包定义（继承 YomkMsg，Python 无独立 Payload 层——消息类字段即载荷）
│   └── ConfigServiceUrl.py # URL 常量与内省描述常量（install_func 第三/四参引用，惯例见 docs/YomkServer.md）
├── services/               # 服务实现（按业务分子目录）
│   └── ConfigService.py
├── typedefine/
│   └── TypeDefine.py       # 公共常量定义（含工程版本号 APP_VERSION）
├── test/                   # 单元测试文件
├── scripts/                # 项目辅助脚本
├── check_yomk_server.py     # 环境检查脚本
└── README.md
```

| 目录 | 职责 |
|------|------|
| `boot/` | 程序生命周期管理（before/start/after），路径推导、上下文键创建、按需启动服务 |
| `config/` | 配置文件目录 |
| `interfaces/` | 工程对外接口声明集中管理：消息包（ProjectMsg.py）+ URL/语义描述常量（ConfigServiceUrl.py，按服务分子文件，install_func 第三/四参引用） |
| `services/` | 所有服务实现，按业务类别分子目录存放 |
| `typedefine/` | 常量定义、类型别名等公共定义 |

## Linux 运行

```bash
python3 check_yomk_server.py # 检查 YomkServerPy 运行环境（whl 安装后天然可达），
                             # 通过时输出可直接复制的启动命令
python3 main.py
```

`check_yomk_server.py` 验证 `import yomk.server` 可达（含命名空间锚点），输出框架版本与解释器信息；失败时提示安装命令。

## 演示的框架要素

main.py → boot/MyBoot.py 一条线读完全部要素，启动运行即可在日志中看到各项真实跑通：

| 要素 | 框架机制 | 演示落点 |
|------|------|------|
| Boot 三段式生命周期 | `YomkBoot` before/start/after，任一阶段返回非 0 即中止 | `MyBoot` |
| 服务注册 | 创建器映射表 + `srv_ptr/srv_name().add()` 按需启动 | `MyBoot.start` |
| 服务与路由 | 派生 `YomkService`，`init()` 内 `install_func`；url = 服务名 + funcName | `ConfigService` |
| 语义描述与内省 | DESC 五章节描述常量（`install_func` 第四参）+ `srv_info().functions()` 消费 | `interfaces/ConfigServiceUrl.py` / `MyBoot.after` |
| 自定义消息收发 | 继承 `YomkMsg`（TYPE_NAME 自动全限定）、`unpack` 判真假 | `/get` `/set` |
| 上下文全局 K-V（/YomkContext） | `ctx().key(k).value(msg).create()` 写、`.msg(cls).with_default(d).get()` 读 | 配置文件路径 |
| 同步与异步请求 | `url(<常量>).msg(m).request()` / `.async_cb(cb).msg(m).request()` | `MyBoot.after` |
| EventLoop | `event_loop().loop(n).handle_fn(fn).start()` / `.msg(m).loop(n).post()` | `MyBoot.after` |
| FunctionPool | `fn_pool().fn_name(n).fn(f).install()` / `.msg(m).call()` | `MyBoot.after` |
| 日志 | `log().tag(t).info(...)` / `.error(...)` | 全程 |

> 版本号口径：Python 版单一来源为 `typedefine/TypeDefine.py` 的 `APP_VERSION` 常量（C++ 版为 CMake 编译期注入宏；Python 版无构建期注入机制）。
> 更多框架能力（call 服务内直调、日志代理与文件日志、EventLoop 内省/stop/destroy、FunctionPool 卸载与元信息查询等）模板不演示，见 docs/ 各文档。
````

**运行输出**（实测：临时目录复制模板工程后运行 `python3 main.py`（stdin=/dev/null，EOF 触发优雅关闭自动退出），YomkServerPy 2.6.2；节选）：

```text
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::before] [24] starting...
[2026-12-04 16:16:15.020] [INFO ] [ConfigService::init] [30] install func [ /load /get /set /reload /version ] to  /ConfigService
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::after] [54] started successfully.
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::after] [60] config name:  TemplateProject
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::after] [67] project version:  0.0.1
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::after] [73] config description:  Create a new project based on YomkServerPy
[2026-12-04 16:16:15.020] [INFO ] [MyBoot::after] [83] ---- ConfigService 内省（/functions， 5  个端点）----
...（中略：/get /load /reload /set /version 五端点的期望消息与语义描述逐条输出）...
[2026-12-04 16:16:15.021] [INFO ] [MyBoot::after] [93] async get name:  TemplateProject
[2026-12-04 16:16:15.021] [INFO ] [MyBoot::after] [120] fn_pool concat:  TemplateProject!
[2026-12-04 16:16:15.021] [INFO ] [main] [6] running, press Enter to exit.
[2026-12-04 16:16:15.022] [INFO ] [MyBoot::after] [103] event loop got:  hello from loop
```

## 示例1：扩展业务服务（在已有工程中添加新服务）

演示在示例0基础上添加 `UserService`，展示完整的扩展流程。

### 1. 添加消息包（interfaces/ProjectMsg.py 追加；继承 YomkMsg，TYPE_NAME 自动生成禁止手写）
```python
# UserService 消息包
from yomk.msgs import YomkMsg

class UserQuery(YomkMsg):
    def __init__(self, user_id: str):
        self.user_id = user_id

class UserInfo(YomkMsg):
    def __init__(self, user_id: str, name: str, age: int):
        self.user_id = user_id
        self.name = name
        self.age = age
```

### 2. 创建服务（services/UserService.py）
```python
from interfaces.ProjectMsg import *
from interfaces.ConfigServiceUrl import CFG_GET   # URL 常量（请求链一律引用常量，不裸写字符串字面量）

class UserService(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/UserService")

    def init(self):
        # 声明一律传 msg.TYPE_NAME（禁止手写报文串）
        self.install_func("/get_user", self.get_user, UserQuery.TYPE_NAME)
        self.install_func("/create_user", self.create_user, UserInfo.TYPE_NAME)
        log().tag("UserService::init").info("install func [ /get_user /create_user ] to ", self.get_name())
        return 0

    def get_user(self, msg):
        # 端点体精确校验：unpack 判真取 r.msg、判假取 r.error（框架不做分发校验，责任在端点作者）
        r = unpack(msg, UserQuery)
        if not r:
            return Response(ResStatus.Failed, r.error)
        log().tag("UserService").info("query user: ", r.msg.user_id)   # 服务体内走日志通道，不用 print
        # 业务逻辑...
        info = UserInfo(r.msg.user_id, "Alice", 25)
        return Response(ResStatus.Succeeded, "ok", info)

    def create_user(self, msg):
        log().tag("UserService").info("create user: ", msg.name)
        # 跨服务调用示例：读取配置（请求链一律引用 URL 常量，不裸写字符串字面量）
        cfg_resp = server().url(CFG_GET).msg(ConfigKey("name")).request()
        return Response(ResStatus.Succeeded, "user created")
```

> 服务体内的运行信息一律走日志链（`log().tag(...).info(...)`），`print` 只用于测试驱动程序与叙事横幅。

### 3. 注册到 Boot（boot/MyBoot.py 修改）
```python
# 头部添加
from services.UserService import UserService

# start() 映射表中添加（lambda 惰性创建 server().instance()，与示例0一致）
cur_srvs = {
    "/ConfigService": lambda: ConfigService(server().instance()),
    "/UserService": lambda: UserService(server().instance()),
}
```

### 4. 启动列表（main.py 修改）
```python
server().boot(MyBoot(["/ConfigService", "/UserService"])).run()
```

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkService.py`（stdin=/dev/null，末尾按回车退出），YomkServerPy 2.6.2，节选。该程序为框架核心 API 全景演示，与示例1 的服务编写方式互为参照）：

```text
[2026-12-04 16:22:14.837] [INFO ] [arm.demo] [384] 机械臂控制 x YomkService 示例：控制柜一次上电会话贯穿 8 个场景，覆盖服务定义与调用全部用户接口
[2026-12-04 16:22:14.837] [INFO ] [arm.demo] [385] 日志按 tag 分层：arm.demo=叙事与结果 / arm.boot=启动编排 / arm.motion=运动服务函数体 / arm.telemetry=留痕服务函数体（同步调用在调用方线程执行）
[2026-12-04 16:22:14.837] [INFO ] [arm.demo] [98] ========== 场景 1：控制柜上电与工位注册（server().version() / server().instance() / server().create() / server().boot().run() / srv_info().services()）==========
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [182] [server().version()] version=2.6.2
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [183] [server().instance()] instance=ready
[2026-12-04 16:22:14.838] [INFO ] [arm.motion] [30] init: install /echo (no meta), /move [msgs.MoveCmd] + description
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [142] [server().create() /MotionService] ret=0(成功)
[2026-12-04 16:22:14.838] [INFO ] [arm.boot] [33] before: prepare resources before services (none needed here)
[2026-12-04 16:22:14.838] [INFO ] [arm.boot] [38] start: register services from creator map
[2026-12-04 16:22:14.838] [INFO ] [arm.telemetry] [33] 留痕服务实例 #1 创建
[2026-12-04 16:22:14.838] [INFO ] [arm.telemetry] [52] init: install /record, register telemetry_hook
[2026-12-04 16:22:14.838] [INFO ] [arm.boot] [51] after: post-start tasks (warmup, notify, ...)
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [142] [server().boot().run() ArmBoot] ret=0(成功)
...（中略）...
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [98] ========== 场景 2：通讯自检与寻址异常（server().url().request()）==========
[2026-12-04 16:22:14.838] [INFO ] [arm.demo] [120] [server().url().request() /MotionService/echo] status=0(Succeeded 成功), msg="echo success", data="echo: ping"
[2026-12-04 16:22:14.839] [INFO ] [arm.demo] [120] [server().url().request() /GhostService/echo] status=1(Failed 拒绝或不存在), msg="service not found: /GhostService"
```

---

## 示例2：上下文 Checker/Monitor

```python
from yomk.msgs import String
from yomk.msgs.ctx import CheckStatus
from yomk.msgs.YomkMsg import unpack

# 检查函数：只允许非空字符串（ctx.value 是消息实例；unpack 结果判真假——判真取 r.msg.value）
def non_empty_checker(ctx) -> CheckStatus:
    r = unpack(ctx.value, String)
    if not r or r.msg.value.strip() == "":
        return CheckStatus.eReject
    return CheckStatus.eAccept

# 监控函数：记录变更（收到的是本次 set 的消息快照，不保证实时——读最新值请再 get()）
def change_logger(ctx):
    log().tag("monitor").info("key=", ctx.key, " new_value=", ctx.value.value)

server().init()

# 键级回调只能注册到已存在的键：先 create 再注册（键不存在 Failed "context key '<k>' does not exist"）
ctx().key("config").value(String("default")).create()
ctx().key("config").checker_fn(non_empty_checker).apply()          # 同步 checker
ctx().key("config").monitor_fn(change_logger).apply()              # 同步 monitor（写锁外即时执行）
ctx().key("config").monitor_fn(change_logger).queued(True).apply() # 异步 monitor：该组单线程池按提交序保序送达

# 组开关：建组默认关，注册回调后必须显式 enable 才生效（disable 只关断、回调保留不删除）
ctx().group("main").checker().enable()
ctx().group("main").monitor().enable()

ctx().key("config").value(String("new_value")).set()   # checker 放行 + monitor 触发
ctx().key("config").value(String("")).set()            # 被拒：Failed（契约 "set context key 'config' rejected by checker"）

# 自定义组：非 main 组首次寻址即惰性自动创建（组不支持销毁、组表只增不减；异步监控池每组自持单线程）
ctx().group("motion").key("state").value(String("idle")).create()
ctx().group("motion").key("state").monitor_fn(change_logger).queued(True).apply()
ctx().group("motion").monitor().enable()                          # 自定义组同样默认关，须显式开
ctx().group("motion").key("state").value(String("running")).set()

# 类型化读（msg(cls) 必填；with_default 传同 TYPE_NAME 消息或 None；不符记 WARN 回退兜底消息）
val = ctx().key("config").msg(String).with_default(String("fallback")).get()
# 读-改-写三段式：get_copy 取独立副本，改完 set 提交（改副本不写穿存储；ctx 写入为值语义——框架 clone 入表）
copy = ctx().key("config").msg(String).get_copy()
if copy:
    copy.value = "patched"
    ctx().key("config").value(copy).set()
print(val.value)

# 写路径失败契约（裸链可查 msg）：入参非法 Invalid——
# "context key is empty"（键空）/ "create context key '<k>' failed: value is empty"（create 时 value 为 None）
# "set context key '<k>' failed: value is empty"（set 时 value 为 None）/ "group name is empty"（空组名）；
# 业务未命中/冲突 Failed——
# "context key '<k>' already exists"（create）/ "context key '<k>' does not exist"（set/destroy/回调注册）
# "context type not match: key '<k>', msg is not ..., got ..." / "set context key '<k>' rejected by checker"（set）
```

服务成员函数作 checker/monitor 时必须弱绑定（服务删除后 checker 自动放行、monitor 自动丢弃，不影响他人）：

```python
class GuardService(YomkService):
    def init(self):
        ctx().key("guard").value(String("on")).create()
        ctx().key("guard").checker_fn(
            self.weak_func(self.check, discard="check")).apply()          # 失效形态：放行 CheckStatus.eAccept
        ctx().key("guard").monitor_fn(
            self.weak_func(self.on_change, discard="none")).apply()       # 失效形态：返回 None（void）
        ctx().group("main").checker().enable()
        return 0

    def check(self, ctx):
        return CheckStatus.eAccept

    def on_change(self, ctx):
        log().info("guard changed:", ctx.value)
```

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkContext.py`（stdin=/dev/null），YomkServerPy 2.6.2，节选）：

```text
[2026-12-04 16:22:15.187] [INFO ] [arm.demo] [550] 机械臂控制 x YomkContext 示例：一次作业会话贯穿 8 个场景，覆盖全部上下文 API
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [551] 日志按 tag 分层：arm.demo=叙 事与结果 / arm.guard=校验 / arm.watch=通知 / arm.telemetry=上报
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [91] ========== 场景 1：控制柜上电 初始化（/YomkContext/create）==========
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [109] [/YomkContext/create arm.mode] status=0(Succeeded 成功)
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [109] [/YomkContext/create arm.speed_ratio] status=0(Succeeded 成功)
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [109] [/YomkContext/create arm.servo_power] status=0(Succeeded 成功)
[2026-12-04 16:22:15.187] [WARN ] [Yomk] [/home/fastdds/workspace/git_store/YomkServerPython/examples/ExampleYomkContext.py:122] [log_action] context key 'arm.mode' already exists
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [109] [/YomkContext/create arm.mode (重复)] status=1(Failed 拒绝或不存在)
[2026-12-04 16:22:15.188] [INFO ] [arm.demo] [144] [验证] 重复创建同名键 -> Failed(context key 'arm.mode' already exists)：创建排他，更新请用 SET
...（中略）...
[2026-12-04 16:22:15.492] [INFO ] [arm.demo] [144] [验证] 键值表已空：机械臂会话结束，共享状态全部下线
[2026-12-04 16:22:15.493] [INFO ] [arm.demo] [563] ========== 示例结束：按回车退出 ==========
```

---

## 示例3：EventLoop 异步事件处理

```python
import threading
from yomk.msgs import String
from yomk.msgs.YomkMsg import unpack

def task_handler(msg) -> Response:
    text = unpack(msg, String)
    log().tag("worker").info("processing: ", text.msg.value if text else "<non-String>",
                             " in thread ", threading.get_ident())
    return Response(ResStatus.Succeeded, "task done")

server().init()

# 启动事件循环（msg_name 为默认处理函数期望消息类型，仅内省元数据；同名再次 start = 续跑不重建，
# 本次累积的 handle_fn/msg_name 不生效）
event_loop().loop("worker_loop").handle_fn(task_handler).msg_name(String.TYPE_NAME).start()

# 非阻塞投递（走默认处理函数；tag 仅内省可见，用于观察队列积压）
event_loop().msg(String("task_1")).loop("worker_loop").tag("billing").post()

# 单次事件临时 handler（优先于默认处理函数）+ 同步投递（阻塞至执行完成）
(event_loop().msg(String("task_2")).loop("worker_loop")
    .handle_fn(lambda msg: Response(ResStatus.Succeeded, "ad-hoc done")).post_wait())

# 异步取结果：on_done 回调恰一次，参数即处理函数返回的 Response（worker 线程执行，
# 只做轻量处理；与 post_wait 互斥）
(event_loop().msg(String("task_3")).loop("worker_loop")
    .on_done(lambda r: log().tag("worker").info("async result: ", r.msg)).post())

# 同步取结果：post_wait 返回值即处理函数的执行结果（语义同 request，无包装层）
resp = (event_loop().msg(String("task_4")).loop("worker_loop")
        .handle_fn(task_handler).post_wait())
if resp.status == ResStatus.Succeeded:
    log().info("event result: ", resp.msg)

# 内省：单循环状态 + 队列头 n 条 tag 采样（EventLoopEntryInfo：loop_name/running/pending_count/has_default_handle_func/msg_name/next_tags）
event_loop().loop("worker_loop").tag_count(5).info()
event_loop().loops()            # 全部循环名

# 停止：停线程但保留队列事件 → 再次 start() 续跑（仅续跑停止前已在队列中的事件）；期间投递被拒（契约 Failed）：
# "event loop '<名>' does not exist"（循环不存在）；"event loop '<名>' not running, post rejected" / "post wait rejected"（已停止）
event_loop().loop("worker_loop").stop()
event_loop().msg(String("task_5")).loop("worker_loop").post()   # Failed "event loop '<名>' not running, post rejected"——被拒不入队
event_loop().loop("worker_loop").start()                # 续跑停止前的存量事件；task_4 不会补跑，如需执行须 start() 后重新 post

# 销毁：停线程 + 清空队列 + 移出循环表，不可续跑
event_loop().loop("worker_loop").destroy()
```

注：`post()` 三态仅表示入队结果，执行结果经 `.on_done(cb)` 回调恰一次（未注册则丢弃；handler 异常/销毁丢弃同样经其以 Failed 终结）；`post_wait()` 返回值即处理函数的执行结果（语义同 request）；事件未带 handler 回落默认处理函数，两者皆空结果为 Failed "event has no handler bound"；工作线程内调用 `post_wait` 触发死锁自检（本线程直接执行该事件就地返回，诊断 `"EventLoop: <loop名> post wait in worker thread detected deadlock, directly execute current event to resolve deadlock"`）；服务成员函数作处理函数或 on_done 回调须 `self.weak_func(...)`。

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkEventLoop.py`（stdin=/dev/null），YomkServerPy 2.6.2，节选）：

```text
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [445] 机械臂产线 x YomkEventLoop 示例：一次班次贯穿 8 个场景，覆盖全部事件循环 API
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [446] 日志按 tag 分层：arm.demo=叙 事与结果 / arm.motion=运动循环线程 / arm.teach=示教循环线程
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [76] ========== 场景 1：产线开班启 动运动循环（/YomkEventLoop/start(loop+handle_fn+msg_name 全累积) / /YomkEventLoop/entry_info）==========
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [94] [/YomkEventLoop/start motionLoop] status=0(Succeeded 成功)
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [96] [/YomkEventLoop/entry_info motionLoop] status=0(Succeeded 成功), msg="ok"
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [123] [/YomkEventLoop/entry_info] - motionLoop
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [124] [/YomkEventLoop/entry_info]     running: on
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [126] [/YomkEventLoop/entry_info]     pending: 0
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [127] [/YomkEventLoop/entry_info]     defaultFunc: on
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [131] [/YomkEventLoop/entry_info]     msgName: yomk.msgs.String
[2026-12-04 16:22:15.540] [INFO ] [arm.demo] [139] [验证] running=on、defaultFunc=on：专用线程已就绪，未指定函数的事件由 motion_handle 处理
...（中略）...
[2026-12-04 16:22:18.752] [INFO ] [arm.demo] [96] [/YomkEventLoop/entry_info motionLoop (已销毁)] status=1(Failed 拒绝或不存在), msg="event loop 'motionLoop' does not exist"
[2026-12-04 16:22:18.752] [INFO ] [arm.demo] [139] [验证] 对已销毁循环的一切操作 -> Failed(event loop 'motionLoop' does not exist)：not-found 惯例，销毁不可续跑
[2026-12-04 16:22:18.752] [INFO ] [arm.demo] [458] ========== 示例结束：按回车退出 ==========
```

---

## 示例4：FunctionPool 公共函数池

```python
from yomk.msgs import IntArray, String, unpack

def validate_amount(msg) -> Response:
    r = unpack(msg, String)
    if not r:
        return Response(ResStatus.Failed, r.error)
    try:
        amount = float(r.msg.value)
        if amount <= 0:
            return Response(ResStatus.Failed, "invalid amount")
        return Response(ResStatus.Succeeded, "valid")
    except Exception:
        return Response(ResStatus.Failed, "invalid amount")

def calc_sum(msg) -> Response:
    r = unpack(msg, IntArray)
    if not r:
        return Response(ResStatus.Failed, r.error)
    return Response(ResStatus.Succeeded, "ok", sum(r.msg.items))

def calc_sum_v2(msg) -> Response:      # 热替换后的新版本实现
    return calc_sum(msg)

server().init()

# 注册（msg_name/description 仅内省元数据）+ 调用（call 阻塞至函数执行完成，返回值整体进 data）
fn_pool().fn_name("validate_amount").fn(validate_amount).install()
fn_pool().fn_name("calc_sum").fn(calc_sum).msg_name(IntArray.TYPE_NAME).description("对整数列表求和").install()
resp = fn_pool().fn_name("validate_amount").msg(String("100.5")).call()

# 同名重复 install = 运行时热替换（返回 Succeeded，无需先注销；诊断 WARN 与 Response.msg 同串 "function '<名>' already exists, hot-swap to current function"）
fn_pool().fn_name("calc_sum").fn(calc_sum_v2).install()

# 单函数内省：命中 msg 恒 "ok"，data 为 FunctionEntryInfo 包（func_name/msg_name/description）
resp = fn_pool().fn_name("calc_sum").info()   # msg_name=IntArray.TYPE_NAME, description="对整数列表求和"

# 注销与未命中口径（not-found 归 Failed 不归 Invalid）
fn_pool().fn_name("calc_sum").uninstall()          # Succeeded
fn_pool().fn_name("calc_sum").uninstall()          # Failed（已注销）
fn_pool().fn_name("calc_sum").msg(IntArray([1, 2])).call()   # Failed（名字不存在）

# 入参非法归 Invalid：空名/空函数（契约 "funcName or func is empty"）
fn_pool().fn_name("").fn(validate_amount).install()     # Invalid
fn_pool().fn_name("bad").fn(None).install()             # Invalid
```

服务成员函数注册进函数池必须弱绑定，并在 `deinit` 主动注销外部登记：

```python
class PoolUserService(YomkService):
    def init(self):
        fn_pool().fn_name("pool_task").fn(self.weak_func(self.pool_task)).install()
        return 0

    def pool_task(self, msg):
        return Response(ResStatus.Succeeded, "done")

    def deinit(self):
        # 服务删除后弱绑定自动失效（call 得 Failed + "service has been deleted or unregistered, callback ignored."）；
        # 如需即刻清理表项，可主动注销
        fn_pool().fn_name("pool_task").uninstall()
```

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkFunctionPool.py`（stdin=/dev/null），YomkServerPy 2.6.2，节选）：

```text
[2026-12-04 16:22:18.799] [INFO ] [arm.demo] [342] 机械臂产线 x YomkFunctionPool 示例：一次班次贯穿 6 个场景，覆盖全部函数池 API
[2026-12-04 16:22:18.799] [INFO ] [arm.demo] [343] 日志按 tag 分层：arm.demo=叙 事与结果 / arm.tool=工具函数体（调用方线程同步执行）
[2026-12-04 16:22:18.799] [INFO ] [arm.demo] [66] ========== 场景 1：开班登记工 具函数（/YomkFunctionPool/install(name+fn) / /YomkFunctionPool/call）==========
[2026-12-04 16:22:18.800] [INFO ] [arm.demo] [86] [/YomkFunctionPool/install tool.payloadSum] status=0(Succeeded 成功)
[2026-12-04 16:22:18.800] [INFO ] [arm.tool] [152] 负载合计工具执行：收到 3 轴负载（调用方线程同步执行）
[2026-12-04 16:22:18.800] [INFO ] [arm.tool] [157] 负载合计工具完成：payload=25kg
[2026-12-04 16:22:18.800] [INFO ] [arm.demo] [91] [/YomkFunctionPool/call tool.payloadSum] status=0(Succeeded 成功), msg="payload=25kg", data="25"
...（中略）...
[2026-12-04 16:22:18.802] [INFO ] [arm.demo] [134] [验证] 函数清单已空：班次结束，工具柜清空，班次闭环
[2026-12-04 16:22:18.802] [INFO ] [arm.demo] [352] ========== 示例结束：按回车退出 ==========
```

---

## 示例5：服务内省（调试）

期望消息类型由 `install_func` 三参形式声明（**一律传 `msg.TYPE_NAME`**，内省值为全限定 TYPE_NAME）、函数说明由四参声明（均仅作内省元数据，框架不做分发校验——类型校验由端点体内 unpack 的结果承担（判真取 `r.msg`、判假取 `r.error`），见 docs/YomkMsg.md；说明经 `srv_info().fn_url(...).info()` 结构化包透出；两参写法兼容，内省无类型）。**全部内置 48 个端点均已预置五章节内省文本**（`# Overview/# Inputs/# Outputs/# Behavior/# Notes`，常量 `<URL>_DESC` 与 URL 同置 `yomk.url.<域>`，字段名按 Python 实际为无前缀 snake_case），`srv_info().all()` 即可读完端点语义；自定义服务建议沿用同一格式。内省查询走独立域入口 `srv_info()`（`from yomk.srv_info import srv_info`）：

```python
# 五章节内省描述：常量与 URL 常量同置 yomk.url.<域> 常量池
WITH_DESC = """
# Overview
带说明的示例端点。

# Inputs
MyData 包。

# Outputs
data 无负载，msg "ok"。

# Behavior
同步执行，纯读无副作用。

# Notes
msg 非 MyData → Failed。
"""

class DemoService(YomkService):
    def init(self):
        self.install_func("/with_type", self.with_type, MyData.TYPE_NAME)  # 三参：内省可见类型（TYPE_NAME 全限定）
        self.install_func("/with_desc", self.with_desc, MyData.TYPE_NAME, WITH_DESC)  # 四参：类型 + 五章节描述
        self.install_func("/no_type", self.no_type)                # 兼容写法，内省无类型
        return 0

server().init()

# 服务列表（data 为字符串列表，字典序）
resp = srv_info().services()
# resp.data: ["/DemoService", "/YomkContext", "/YomkEventLoop", ...]

# 指定服务的函数结构化清单（data 为 FunctionEntryInfo 列表，与单查同族；服务不存在返回空清单）
resp = srv_info().srv_name("/DemoService").functions()
# resp.data: [FunctionEntryInfo("/no_type"), FunctionEntryInfo("/with_type", "MyData"),
#             FunctionEntryInfo("/with_desc", "MyData", WITH_DESC)]

# 单函数元信息（命中 msg 恒 "ok"，data 为 FunctionEntryInfo 包：func_name/msg_name/description）
srv_info().fn_url("/DemoService/with_desc").info()  # ok, msg_name="MyData", description=WITH_DESC
srv_info().fn_url("/DemoService/with_type").info()  # ok, msg_name="MyData"
srv_info().fn_url("/DemoService/no_type").info()    # ok, msg_name 空串（未声明）
srv_info().fn_url("/DemoService/not_exist").info()  # Failed

# 全量拓扑：ServiceInfo 层级列表（service_name 服务名 + funcs 函数元信息列表，与单查同族）
resp = srv_info().all()
```

说明：自省读的是运行期服务表，注册/删除即时反映到下一次查询；函数池动态注册函数的类型元数据由 `fn_pool().msg_name(m)` 声明，未声明内省显示为空。四个内置模块另提供模块内层内省链（上下文的 `ctx().keys()/key(k).info()/groups()/all()`、EventLoop 的 `event_loop().loops()/loop(n).tag_count(n).info()/all()`、FunctionPool 的 `fn_pool().fn_names()/fn_name(n).info()/all()`、Logger 的 `log_mgr().console()/file().loggers()/info()/status()` 与 `log_mgr().all()`），API 见 [reference.md](reference.md)。完整可运行示例见仓库 `examples/ExampleYomkServerInfo.py`。

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkServerInfo.py`（stdin=/dev/null），YomkServerPy 2.6.2，节选）：

```text
[2026-12-04 16:22:18.909] [INFO ] [arm.demo] [429] 机械臂产线 x YomkServerInfo  示例：一次班次贯穿 6 个场景，覆盖全部服务自省 API
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [430] 日志按 tag 分层：arm.demo=叙 事与结果 / arm.station=装配工位服务函数体（request 调用方线程同步执行）
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [73] ========== 场景 1：开班点名与 工位上线（srv_info().services() / server().create() / server().url().request()）==========
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [97] [srv_info().services()] status=0(Succeeded 成功), msg="ok"
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /YomkContext
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /YomkEventLoop
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /YomkFunctionPool
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /YomkLogger
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /YomkServerInfo
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [181] [验证] 5 项即内置服务（/YomkContext /YomkEventLoop /YomkFunctionPool /YomkLogger /YomkServerInfo），自省服务 开箱即用无需注册
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [123] 开始执行 装配工位上线：注册 /ArmStation
[2026-12-04 16:22:18.910] [INFO ] [arm.station] [211] init: install /report (no meta), /quality_check [__main__.QualityCheckReq] + description
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [125] [server().create() /ArmStation] ret=0(成功)
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [125] 开始执行 复查在册服务清单
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [97] [srv_info().services()] status=0(Succeeded 成功), msg="ok"
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [132] [srv_info().services()] - /ArmStation
[2026-12-04 16:22:18.910] [INFO ] [arm.demo] [181] [验证] 清单多一项 /ArmStation 且排最前：服务名按字典序排列，注册即时反映到下一次查询
```

## 示例6：日志

六级别 `debug/info/warn/error/trace/fatal`（枚举 `LogOpts.eTrace=0 … eFatal=5`）；**tag 即控制台日志器名，首次使用惰性创建，缺省名 `main`**。

```python

server().init()

# 控制台发射（六级别 × 变参；无 tag 归属缺省日志器 "main"；tag 版兼作日志器名，惰性创建）
log().info("application started")
log().tag("Security").warn("suspicious activity")
log().tag("Security").trace("enter scan")     # trace/fatal 六级齐全
log().error("failed to connect:", False)      # bool 输出 false

# 输出行格式：[YYYY-MM-DD HH:MM:SS.mmm] [级别(定宽5)] [tag] [位置] 内容（位置默认仅行号）
# [2026-11-07 10:00:00.000] [INFO ] [main] [42] application started

# 级别门控两级主闸并联（AND）：无具名 = 全局主闸，具名 = 逐器门控（未命中 Failed 不惰性创建、不触碰主闸）；
# 控制台与文件两套主闸/两套开关完全独立
log_mgr().console().level(LogOpts.eDebug).disable()             # 控制台主闸关 DEBUG
log_mgr().console("biz").level(LogOpts.eInfo).disable()         # 逐器：仅 biz 的 INFO 无输出
log_mgr().console("biz").level(LogOpts.eInfo).enable()          # 恢复（info_on 回归 true）

# 内省：单查/清单/全局主闸（info/all 条目报逐器门控层真值；条目 on 但无输出 → 查 status() 主闸层归因）
resp = log_mgr().console("main").info()    # LoggerEntryInfo：logger_name/type/dir/logger_status
resp = log_mgr().console().loggers()              # 控制台日志器名清单（字典序）
resp = log_mgr().console().status()            # 全局主闸 LoggerStatus：trace_on…fatal_on 六开关 + proxy_on
resp = log_mgr().file().status()               # 文件侧主闸（proxy_on 报文件代理态；与控制台独立）
resp = log_mgr().all()                         # 全部日志器及逐器门控状态

# 文件日志器生命周期：dir 须先于 file 累积；同名重复创建 Failed；remove 两表并清、不删磁盘 .log
log_mgr().dir("/var/log/myapp").file("app").create()
log().to_file("app").info("application started")     # 写具名文件日志器；未知名 Failed 不惰性创建
log_mgr().file("app").flush()                         # 显式落盘 d/name.log
log_mgr().file("app").remove()                        # 删除（console+file 两表一并清除，缓冲自动落盘）
log_mgr().file("app").remove()                        # Failed（两表皆未命中）
# 注：缺省 "main" 无特殊保护，删除后下次写控制台日志会惰性重建

# 控制台代理：每条先过代理，收 LogOpts 包（level/content/logger_name/tag），False 消费不再输出、True 穿透；None 卸载
def my_log_proxy(log: LogOpts) -> bool:
    print(f"[{log.tag}] {log.content}")
    return False

log_mgr().console().proxy(my_log_proxy).apply()
log_mgr().console().proxy(None).apply()      # 卸载；status()/all() 的 proxy_on 随之回到 False

# 文件代理与控制台代理相互独立：False 该条不落盘、True 穿透默认落盘
log_mgr().file().proxy(lambda log: log.level != LogOpts.eDebug).apply()   # 拦 DEBUG
log_mgr().file().proxy(None).apply()

# 位置前缀三开关（进程级，控制台与文件同时生效；默认关/开/关 = 仅行号；apply() 恒 Succeeded）
log_mgr().location().show_file(True).show_func(True).apply()   # [main.py:42:<module>] 形态
```

完整可运行示例见仓库 `examples/ExampleYomkLogger.py`（六级别、两级开关、代理消费/放行、文件日志回读与删除后惰性重建）。

**运行输出**（实测：`PYTHONPATH=<框架 site-packages> python3 examples/ExampleYomkLogger.py`（stdin=/dev/null），YomkServerPy 2.6.2，节选）：

```text
[2026-12-04 16:22:18.854] [INFO ] [arm.demo] [561] 机械臂产线 x YomkLogger 示例 ：一次班次贯穿 6 个场景，覆盖全部日志 API
[2026-12-04 16:22:18.854] [INFO ] [arm.demo] [562] 日志按 tag 分层：arm.demo=叙 事与结果 / main=默认日志器 / arm.joint=关节模块（演示自定义 tag）/ blackbox、shiftlog=文件器
[2026-12-04 16:22:18.854] [INFO ] [arm.demo] [78] ========== 场景 1：班前点检报 文分级（log().info/warn/error/debug（六级发射，演示常用四级）+ tag 形态）==========
[2026-12-04 16:22:18.854] [DEBUG] [main] [220] 插补周期 4ms，指令缓冲占用 12%
[2026-12-04 16:22:18.854] [INFO ] [main] [222] 班前点检通过：产线就绪，工单 W-1024 下发
[2026-12-04 16:22:18.854] [WARN ] [main] [224] 减速器油温 68℃，接近 70℃ 预警线
[2026-12-04 16:22:18.854] [ERROR] [main] [226] j2 轴伺服过流，已触发保护区急停
[2026-12-04 16:22:18.854] [INFO ] [arm.demo] [159] [验证] 四条日志级别字段各异、[行号] 即调用处：被演示的日志行夹在开始行与结果行之间，归属一目了然
[2026-12-04 16:22:18.854] [INFO ] [arm.joint] [231] j1 轴到位，定位偏差 0.02mm
[2026-12-04 16:22:18.854] [DEBUG] [arm.joint] [233] j1 轴电流 3.2A，力矩 12Nm
```

---

## 示例7：创建扩展库（yomk 命名空间并入形态）

扩展为 yomk 命名空间并入形态：独立仓库源树只写 `src/yomk/<域>/`（运行时服务 + 可选 builder）、`src/yomk/msgs/<域>/`（消息类型）与 `src/yomk/url/<域>/`（URL 常量池，并入框架 `yomk.url` 常量池）三个叶子目录，通过扩展自带 pyproject.toml 打包面 + build_whl.py 构建 whl 并装入 YomkServerPy 所在环境（pip 合并安装，PEP 420 命名空间与框架子包平级合并，不动框架文件），安装后任意终端可 `from yomk.<域> import ExtensionService`。占位符替换：域名 `extension` → 用户指定名（snake_case；域目录、import、服务类 `ExtensionService`、消息类 `ExtEchoReq`/`ExtEchoRsp` 同步替换）。纪律：**不得创建或覆盖** `yomk/__init__.py`、`yomk/msgs/__init__.py` 或 `yomk/url/__init__.py`；扩展服务由使用方**显式注册**（框架不做隐式发现）；调用方**推荐优先**使用统一请求接口 `server().url(EXTENSION_ECHO).msg(ExtEchoReq("hello ext")).request()`（builder 为模块自有 API 的可选件）。内省描述（五章节 `*_DESC`）为推荐惯例而非强制，模板作为示例填写。

### 目录结构（模板实名）

```text
ExtensionName/
├── src/yomk/
│   ├── msgs/extension/      # 消息子包（并入框架 yomk.msgs 包）
│   │   ├── __init__.py              #   re-export 扩展消息类
│   │   ├── ExtensionMsg.py          #   消息类型定义
│   │   └── py.typed
│   ├── extension/           # 运行时域子包（并入框架 yomk 命名空间段）
│   │   ├── __init__.py              #   __version__ + re-export 服务类与 builder
│   │   ├── __init__.pyi             #   类型桩
│   │   ├── builder.py               #   extension 域 builder（可选件：无参 version() + 带参 echo(req)）
│   │   ├── builder.pyi              #   类型桩
│   │   ├── ExtensionService.py      #   服务（YomkService 子类，/echo 与 /version 端点）
│   │   └── py.typed
│   └── url/extension/       # URL 常量池子包（并入框架 yomk.url 常量池，与 yomk/url/ctx 同构）
│       ├── __init__.py              #   EXTENSION_ECHO / EXTENSION_VERSION 端点常量 + 对应 *_DESC 内省描述
│       ├── __init__.pyi             #   类型桩
│       └── py.typed
├── test/
│   └── test_extension.py   # 测试程序（就地运行，不随扩展安装）
├── pyproject.toml                  # 扩展打包面（whl 只含三棵叶子树，版本唯一来源 [project] version）
├── build_whl.py                    # 构建 + 安装脚本（守卫 + 产物校验 + pip 安装 + import 冒烟）
└── README.md
```

### src/yomk/msgs/extension/__init__.py
```python
# 第三方扩展 yomk.msgs.extension：消息类型子包（并入框架 yomk.msgs 包）
# 独立仓库只写 yomk/msgs/extension/ 目录，安装到框架 site-packages 后与
# yomk/msgs/server、yomk/msgs/ctx 等框架子包平级共存（框架 yomk/msgs 层有
# __init__.py——标准工具层顶层导出；扩展仓库不得创建或覆盖 yomk/__init__.py
# 与 yomk/msgs/__init__.py）
from .ExtensionMsg import ExtEchoReq, ExtEchoRsp

__all__ = ["ExtEchoReq", "ExtEchoRsp"]
```

### src/yomk/msgs/extension/ExtensionMsg.py
```python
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
```

### src/yomk/extension/__init__.py
```python
# 第三方扩展 yomk.extension：运行时域子包（PEP 420 命名空间并入框架 yomk）
# 与框架 yomk/server、yomk/ctx 等域平级；扩展仓库不得创建 yomk/__init__.py
# 版本常量须先于子模块导入（ExtensionService.version 延迟引用本模块 __version__）
__version__ = "0.0.1"

from .ExtensionService import ExtensionService
from .builder import ExtensionBuilder, extension

__all__ = [
    "__version__",
    "extension", "ExtensionBuilder",
    "ExtensionService",
]
```

### src/yomk/extension/builder.py
```python
# extension 域 builder（与框架各域 builder.py 同构）。
# 扩展 API 形态纪律：
#   1. builder 是模块自己的 API——只封装本模块自有接口，不重复框架通用请求链路；
#   2. builder 为可选件，可以不写；不提供时须在本域 __init__ 或 url 常量池注释中
#      写明统一请求调用形态，并说明各 URL 常量的功能作用，保证使用方无 builder
#      也有文档可循；
#   3. 推荐优先使用框架封装好的统一请求接口（屏蔽 URL 之下的路由细节）：
#        server().url(EXTENSION_ECHO).msg(ExtEchoReq("hello ext")).request()
#      builder 终结仅作模块自有便捷入口。
# 模板接口最小化：无参 version() + 带参 echo(req)（带参终结为真实业务主要形态）；
# 新增业务终结方法时按同风格在本文件追加（内部仍走 _facade.api_request）
from yomk.server import _facade
from yomk.url.extension import EXTENSION_ECHO, EXTENSION_VERSION


class ExtensionBuilder:
    def version(self):
        # 扩展版本查询终结（对齐 C++ ExtensionApi.h version()），返回 Response
        return _facade.api_request(EXTENSION_VERSION, None)

    def echo(self, req):
        # 带参终结（对齐 C++ ExtensionApi.h echo(const ExtEchoReq&)）：
        # 请求包直传（发送侧载荷任意，是否强类型由端点自守卫），返回 Response
        return _facade.api_request(EXTENSION_ECHO, req)


def extension():
    # extension 域链式入口
    return ExtensionBuilder()
```

### src/yomk/extension/builder.pyi
```python
from yomk.msgs.extension import ExtEchoReq
from yomk.msgs.server import Response


class ExtensionBuilder:
    def version(self) -> Response: ...

    def echo(self, req: ExtEchoReq) -> Response: ...


def extension() -> ExtensionBuilder: ...
```

### src/yomk/extension/ExtensionService.py
```python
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
```

### src/yomk/url/extension/__init__.py
```python
# /ExtensionService/* 第三方扩展 URL 常量与内省描述（与框架 src/yomk/url/<域>/ 同构）。
# yomk.url 为纯命名空间层（无 __init__）：扩展自带 yomk/url/extension/
# 叶子子包即可并入框架常量池，与 yomk/url/ctx 等平级共存。
#
# 使用方式（推荐优先）：统一请求接口（server 域链式形态，屏蔽 URL 之下的路由细节）
#   server().url(EXTENSION_ECHO).msg(ExtEchoReq("hello ext")).request()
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
回显端点：接收 ExtEchoReq 请求包，将其 text 原样回填进 ExtEchoRsp 返回，演示扩展端点的标准声明/守卫/强类型回包形态（req/rsp 分型惯例形态，类型按真实业务替换）。

# Inputs
ExtEchoReq 包：text 为调用方待回显文本（发送侧任意对象可直传，端点体内 unpack 自守卫）。

# Outputs
data 为 ExtEchoRsp 包（text 为请求 text 原样），msg "echo"；msg 非 ExtEchoReq 时 data 无负载，msg 为 unpack 生成的期望/实际类型文案。

# Behavior
同步纯读无副作用，请求载荷不落任何存储；幂等，任意次调用结果一致。

# Notes
msg 非 ExtEchoReq → Failed（unpack 判假，返回 Failed + r.error 文案，零手写报文名）；text 本身不校验内容（任意对象透传）。
"""
EXTENSION_VERSION_DESC = """
# Overview
版本查询端点：返回扩展自身版本号，演示最小端点形态（无请求包、延迟导入）。

# Inputs
无（不带请求包）。

# Outputs
data 为 String 包（"extension v<版本>"，版本号单一来源为 yomk.extension.__version__），msg "ok"。

# Behavior
同步纯读，幂等；调用期延迟导入 yomk.extension 避开循环 import（本模块由 yomk.extension 导入）。

# Notes
无附加约束——请求包不校验，任何载荷均可调用；版本号以安装时 yomk/extension/__init__.py 的 __version__ 为准。
"""
```

### src/yomk/url/extension/__init__.pyi
```python
__all__: list[str]


EXTENSION_ECHO: str
EXTENSION_VERSION: str

EXTENSION_ECHO_DESC: str
EXTENSION_VERSION_DESC: str
```

### test/test_extension.py
```python
#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_extension.py —— 第三方扩展示例的运行级验证（六用例）

流程：框架 init（内置 5 服务）→ 显式注册扩展运行时服务
（server().srv(ExtensionService).create()，无隐式发现）→
1. 裸 URL 同步无包请求 version（标准消息 String 回包）
2. extension().version() 链式域入口等价性
3. extension().echo(ExtEchoReq("hello")) 链式带参终结正常路径
4. extension().echo(ExtEchoReq("世界")) 中文往返
5. 裸 URL 异步 async_cb(cb).msg(...).request()（回调内判 PASS）
6. 失败路径：错型 String / 裸值直传 → Failed + unpack 生成文案
退出码 0 = 通过。
"""

import sys
import time

from yomk.server import __version__, server
from yomk.msgs import String
from yomk.msgs.server import ResStatus
from yomk.msgs.extension import ExtEchoReq, ExtEchoRsp
from yomk.extension import ExtensionService, extension, __version__ as extension_version
from yomk.url.extension import EXTENSION_ECHO, EXTENSION_VERSION   # URL 常量池（并入框架 yomk.url 命名空间段）
from yomk.log import log


def main():
    server().async_thread(1).init()
    try:
        log().tag("test_extension").info(f"version: framework={__version__} extension={extension_version}")
        # 第三方运行时服务：显式注册（框架不做隐式发现）
        ret = server().srv(ExtensionService).create()
        assert ret == 0, f"srv(ExtensionService).create() == {ret}"

        # 用例 1：裸 URL 无包同步请求（标准消息 String 回包形态）
        resp = server().url(EXTENSION_VERSION).request()
        assert resp.status == ResStatus.Succeeded, (resp.status, resp.msg)
        assert isinstance(resp.data, String) \
            and resp.data.value == f"extension v{extension_version}", resp.data

        # 用例 2：链式域入口等价性（对齐 C++ yomk::ext().version()）
        ver = extension().version()
        assert ver.status == ResStatus.Succeeded, (ver.status, ver.msg)
        assert ver.data.value == f"extension v{extension_version}", ver
        log().tag("test_extension").info("extension version OK:", ver.data.value)

        # 用例 3：链式带参终结正常路径（带包请求 + 自定义类型回包）
        echo = extension().echo(ExtEchoReq("hello"))
        assert echo.status == ResStatus.Succeeded, (echo.status, echo.msg)
        assert isinstance(echo.data, ExtEchoRsp) and echo.data.text == "hello", echo.data

        # 用例 4：中文往返（编解码无编码假设）
        cn = extension().echo(ExtEchoReq("世界"))
        assert cn.status == ResStatus.Succeeded and cn.data.text == "世界", cn.data
        log().tag("test_extension").info("extension echo OK:", echo.data.text, cn.data.text)

        # 用例 5：异步请求要素（客户端侧演示，回调内判 PASS）
        done = []

        def on_async(resp):
            done.append(resp)

        server().url(EXTENSION_ECHO).async_cb(on_async).msg(ExtEchoReq("async")).request()
        deadline = time.time() + 5
        while not done and time.time() < deadline:
            time.sleep(0.01)
        assert done, "async echo callback not invoked within 5s"
        aresp = done[0]
        assert aresp.status == ResStatus.Succeeded \
            and aresp.data.text == "async", aresp
        log().tag("test_extension").info("extension async OK:", aresp.data.text)

        # 用例 6a：错型请求（标准消息 String 直发 echo）→ Failed + TYPE_NAME 双侧文案
        bad = server().url(EXTENSION_ECHO).msg(String("wrong type")).request()
        assert bad.status == ResStatus.Failed, (bad.status, bad.msg)
        assert bad.msg == ("msg is not yomk.msgs.extension.ExtEchoReq, "
                           "got 'yomk.msgs.String'"), bad.msg

        # 用例 6b：裸值直传（发送侧载荷放行）→ 端点判假返回 Failed + 宿主类名文案
        bad_raw = server().url(EXTENSION_ECHO).msg("wrong type").request()
        assert bad_raw.status == ResStatus.Failed, (bad_raw.status, bad_raw.msg)
        assert bad_raw.msg == ("msg is not yomk.msgs.extension.ExtEchoReq, "
                               "got 'str'"), bad_raw.msg

        log().tag("test_extension").info("all 6 cases PASS")
        return 0
    finally:
        server().shutdown()


if __name__ == "__main__":
    sys.exit(main())
```

### pyproject.toml
```toml
# YomkServerPy 第三方扩展打包面（模板实名: yomk-extension / extension 域）
# 扩展为 yomk 命名空间并入形态: whl 只含扩展自身三棵叶子树
# （yomk/extension/、yomk/msgs/extension/、yomk/url/extension/），pip 安装后
# 与框架子包平级合并（PEP 420 命名空间，不动框架文件）；卸载 pip uninstall 即可
# 版本唯一来源: 本文件 [project] version（须与 src/yomk/extension/__init__.py
# 的 __version__ 常量一致，build_whl.py 校验断言）
# 下游生成扩展时替换: name（项目名）、version、description、域名目录

[build-system]
requires = ["setuptools>=77", "wheel"]
build-backend = "setuptools.build_meta"

[project]
name = "yomk-extension"
version = "0.0.1"
description = "YomkServerPy 第三方扩展示例（extension 域: 运行时服务 + 消息 + URL 常量池）"
readme = "README.md"
requires-python = ">=3.10"

# 只打包扩展自身叶子树（include 白名单），绝不带上框架命名空间段的三层
# __init__.py（构建前 build_whl.py 另有源树守卫双保险）
[tool.setuptools]
package-dir = {"" = "src"}

[tool.setuptools.packages.find]
where = ["src"]
include = [
    "yomk.extension",
    "yomk.extension.*",
    "yomk.msgs.extension",
    "yomk.msgs.extension.*",
    "yomk.url.extension",
    "yomk.url.extension.*",
]
namespaces = true

[tool.setuptools.package-data]
"*" = ["*.pyi", "py.typed"]
```
### build_whl.py
```python
#!/usr/bin/env python3
"""第三方扩展 whl 打包安装脚本（模板实名: yomk-extension / extension 域）。

用法:
  python3 build_whl.py              仅构建扩展 whl（产物 dist/，不安装）
  python3 build_whl.py --install    构建 + 安装到 $YOMK_PREFIX_PATH（与框架同面合并）+ import 冒烟
说明:
  - 扩展为 yomk 命名空间并入形态: whl 只含扩展自身三棵叶子树
    （yomk/extension/、yomk/msgs/extension/、yomk/url/extension/），pip 安装后
    与框架子包平级合并（不动框架文件）；卸载 pip uninstall yomk-extension 即可
  - 自定义安装直接 pip 安装产物（装到框架所在环境/任意环境，PEP 420 命名空间自动合并）；
    本脚本安装行为仅限 yomk 体系（$YOMK_PREFIX_PATH）
  - --install 安装目标 = $YOMK_PREFIX_PATH 前缀 + site 子目录自动拼接
    （POSIX/Windows 双平台统一 lib/pythonX.Y/site-packages，版本取构建解释器——
    多 Python 版本打包安装并存时按版本区分安装面）；
    前缀决策两态: 未设置 → 交互询问安装路径（回车取平台缺省: POSIX /opt/yomk;
    Windows %LOCALAPPDATA%\yomk），选中值持久写入 YOMK_PREFIX_PATH（Windows setx
    用户级 / POSIX 由框架安装面 /etc 双写覆盖），新开终端永久生效;
    已设置 → 直接安装不询问（只读不回写; 框架侧为 [Y/n] 确认，模板侧零交互）；
    安装方式为 whl 落盘合并（pip --target 会整目录
    跳过已存在 yomk/ 面，无法与框架合并；仅装扩展自身文件，无需装依赖——依赖
    回落运行环境，打包前检查已保证就位）；目标须已含框架（框架守卫统一前置:
    入口探测前缀面与当前解释器环境，双无框架构建与安装都直接报错退出，
    孤立产物不允许产出；先装框架再装扩展；框架装在当前解释器环境而非前缀面时，fail 提示引导
    pip 自定义安装同环境）
  - 安装目标不可写时交互申请 sudo 权限（密码仅经 stdin 传递，不落盘、不回显）
  - 版本唯一来源: 本目录 pyproject.toml [project] version（与
    src/yomk/extension/__init__.py 的 __version__ 常量一致，校验断言）
  - 命名空间守卫: 构建前检查扩展源树不得含 yomk/__init__.py、yomk/msgs/__init__.py、
    yomk/url/__init__.py（会遮蔽框架其它子包，PEP 420 合并被破坏）
功能:
  1. 依赖检查（python -m build 缺失时交互询问自动安装；运行时依赖 = 本扩展
     pyproject dependencies + 框架顶层依赖动态解析，缺失时交互询问自动安装——
     装当前解释器环境，传递闭包由 pip 自动带出；非交互环境报错给命令）+ 版本解析
  2. 命名空间守卫 -> 构建 -> 产物校验（三棵叶子树在 whl、三层 __init__.py 不在、
     扩展 __init__.py 版本与 pyproject 一致）
  3. --install 时安装到 $YOMK_PREFIX_PATH（site 子目录自动拼接，装前清理扩展旧叶子）+
     三域 import 冒烟断言；缺省仅构建不安装
跨平台: 原 install.sh 时代结束，Windows 直接 python build_whl.py
"""
import argparse
import getpass
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_DIR = Path(__file__).resolve().parent
DIST_DIR = REPO_DIR / "dist"
SRC_DIR = REPO_DIR / "src"

# 与框架 build_whl.py 同源: pyproject.toml [project] version 解析
PYPROJECT_VERSION_RE = re.compile(
    r'^version = "(\d+\.\d+\.\d+)"$', re.MULTILINE)
# [project] name 解析（下游替换项目名后，产物查找/清理 glob 随之动态化）
PYPROJECT_NAME_RE = re.compile(
    r'^name = "([^"]+)"$', re.MULTILINE)

# 扩展叶子树（模板实名 extension 域；下游替换域名时三棵同步替换）
TREES = ("yomk/extension", "yomk/msgs/extension", "yomk/url/extension")
# 命名空间守卫: 框架命名空间段三层 __init__.py（扩展源树绝不允许出现）
NAMESPACE_GUARDS = (
    SRC_DIR / "yomk" / "__init__.py",
    SRC_DIR / "yomk" / "msgs" / "__init__.py",
    SRC_DIR / "yomk" / "url" / "__init__.py",
)

# --install 安装冒烟: PYTHONPATH 隔离 + 加载源断言（三棵叶子树全部命中 site 子目录）
SMOKE_TARGET = """\
import sys
import yomk.server, yomk.msgs.server
import yomk.extension, yomk.msgs.extension, yomk.url.extension
expect, target = sys.argv[1], sys.argv[2]
origin = str(yomk.extension.__file__)
assert origin.startswith(target), f"扩展加载源未命中安装目录: {origin}"
actual = yomk.extension.__version__
assert actual == expect, f"扩展版本不符: 实际 {actual}，预期 {expect}"
print(f"扩展安装冒烟通过: yomk-extension {actual}（三域 import 正常）")
print(f"加载源: {origin}")
"""


def setup_stdio() -> None:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")


def fail(msg: str) -> None:
    print(f"错误: {msg}", file=sys.stderr)
    sys.exit(1)


def parse_args():
    parser = argparse.ArgumentParser(
        prog="build_whl.py",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        description=__doc__,
    )
    parser.add_argument(
        "--install", action="store_true",
        help="构建后安装到 $YOMK_PREFIX_PATH（site 子目录自动拼接，须已含框架；缺省仅构建）",
    )
    return parser.parse_args()


def prefix_site_dir(target: Path) -> Path:
    """前缀目录 → site 子目录自动拼接（对齐框架 build_whl.py 与 test 探测口径）。

    双平台统一 lib/pythonX.Y/site-packages（X.Y 取构建解释器版本）——
    多 Python 版本打包安装并存时按版本区分安装面; Windows 侧 lib 小写为项目风格。
    """
    return (target / "lib" / f"python{sys.version_info.major}."
            f"{sys.version_info.minor}" / "site-packages")


def default_prefix() -> str:
    """平台缺省安装前缀: POSIX /opt/yomk; Windows %LOCALAPPDATA%\yomk。

    Windows 无 /opt 写入惯例（用户目录免提权），取 %LOCALAPPDATA%\yomk 对位
    （LOCALAPPDATA 缺失时回落 ~/AppData/Local）。
    """
    if os.name == "nt":
        base = os.environ.get("LOCALAPPDATA") or str(
            Path.home() / "AppData" / "Local")
        return str(Path(base) / "yomk")
    return "/opt/yomk"


def persist_prefix_env(prefix_str: str) -> bool:
    """持久化 YOMK_PREFIX_PATH 到用户级环境变量（新开终端永久生效）。

    Windows: setx 写用户环境变量；POSIX 由框架安装面的 /etc profile 双写
    覆盖持久化，此处直接返回 True 不重复落笔。仅前缀首次决策（原未设置）
    时回写——已设置路径不支持改写，不经此处。失败降级警告不阻断安装。
    """
    if os.name != "nt":
        return True
    try:
        proc = subprocess.run(
            ["setx", "YOMK_PREFIX_PATH", prefix_str],
            check=False, capture_output=True, text=True)
    except OSError:
        proc = None
    if proc is None or proc.returncode != 0:
        print("-- 警告: YOMK_PREFIX_PATH 持久化失败（不影响本次安装）;")
        print(f'   手动持久化: setx YOMK_PREFIX_PATH "{prefix_str}"')
        return False
    print(f"-- 已持久化: YOMK_PREFIX_PATH={prefix_str}"
          "（用户级环境变量，新开终端永久生效）")
    return True


def read_prefix_env() -> str | None:
    """读取 YOMK_PREFIX_PATH（对齐 install_env.ps1 读取顺序）。

    Windows 先读用户级注册表持久层（HKCU\Environment——setx 只写注册表，
    当前会话的进程环境不刷新，直读进程环境会把「已记录路径」误判为未设置，
    回车接受缺省时 setx 将覆盖既有持久化值），回落当前进程环境
    （覆盖会话脚本注入等场景）; POSIX 直读进程环境。未设置返回 None。
    """
    if os.name == "nt":
        try:
            import winreg
            with winreg.OpenKey(
                    winreg.HKEY_CURRENT_USER, "Environment") as key:
                value, _ = winreg.QueryValueEx(key, "YOMK_PREFIX_PATH")
                if value and value.strip():
                    return value
        except OSError:
            pass
    return os.environ.get("YOMK_PREFIX_PATH")


def ask_install_path() -> str:
    """--install 目标前缀决策（两态）:
    - 未设置: 交互询问安装路径（回车取平台缺省，支持修改）→ 选中值持久写入
      YOMK_PREFIX_PATH（Windows setx 用户级 / POSIX 由框架 /etc 双写覆盖），
      新开终端永久生效
    - 已设置: 安装路径固定为其值，直接安装不询问（不重写环境变量;
      更换路径须手动修改 YOMK_PREFIX_PATH 后重跑）——与框架 build_whl.py
      的差异点: 框架侧已设置走 [Y/n] 确认，模板侧并入安装零交互
    读取顺序: Windows 用户级注册表（setx 持久层）优先，回落当前进程环境。
    未设置且非交互环境不打扰: 直接取平台缺省（仍持久化）。
    输入流 EOF（Ctrl+Z/Ctrl+D 或控制台提前关闭）等同回车（取缺省）。
    """
    existing = read_prefix_env()
    if existing is not None:
        return existing
    default = default_prefix()
    if sys.stdin.isatty():
        try:
            answer = input(f"请输入安装路径 [默认: {default}]: ").strip()
        except EOFError:
            answer = ""
        value = answer.strip('"').strip("'") or default
    else:
        value = default
    os.environ["YOMK_PREFIX_PATH"] = value
    print(f"-- YOMK_PREFIX_PATH = {value}")
    persist_prefix_env(value)
    return value


def framework_missing() -> bool:
    """框架可达性探测（构建/安装统一前置守卫）: 前缀面与环境双未命中。

    前缀取 $YOMK_PREFIX_PATH（Windows 注册表持久层优先），未设置取平台缺省;
    pip 自定义安装面（有框架无前缀的合法形态）由当前解释器环境探测兜住。
    两处都无框架则扩展构建与并入安装均必败，入口直接报错退出——
    扩展 whl 只在与框架同面合并后才有意义，孤立产物不允许产出。
    """
    candidate_site = prefix_site_dir(
        Path(read_prefix_env() or default_prefix()))
    if (candidate_site / "yomk" / "server" / "__init__.py").is_file():
        return False
    probe = subprocess.run(
        [sys.executable, "-c", "import yomk.server"],
        check=False, capture_output=True)
    return probe.returncode != 0


def dir_writable(target: Path) -> bool:
    """目录可写性探测（不存在时尝试创建 + 实写探针，对齐框架 build_whl.py）。"""
    try:
        target.mkdir(parents=True, exist_ok=True)
    except PermissionError:
        return False
    probe = target / f".yomk_write_probe_{os.getpid()}"
    try:
        probe.write_text("")
        probe.unlink()
    except OSError:
        return False
    return True


def sudo_acquire() -> str:
    """交互申请 sudo 密码（密码仅经 stdin 传递，不落盘、不回显）。"""
    if not sys.stdin.isatty():
        fail("目标目录不可写且当前为非交互环境，无法申请 sudo 权限;\n   请改用可写目录，或在交互终端重跑")
    for _ in range(3):
        password = getpass.getpass("   目标目录不可写，需要安装权限，请输入 sudo 密码: ")
        proc = subprocess.run(["sudo", "-S", "-p", "", "-v"], check=False,
                              input=password + "\n", text=True,
                              stdout=subprocess.DEVNULL,
                              stderr=subprocess.DEVNULL)
        if proc.returncode == 0:
            print("-- sudo 权限验证通过")
            return password
        print("-- sudo 密码验证失败，请重试")
    fail("sudo 密码连续 3 次验证失败")


def run_sudo(cmd: list[str], password: str) -> subprocess.CompletedProcess:
    """sudo -S 执行命令（密码经 stdin 传递，不进命令行）。"""
    return subprocess.run(["sudo", "-S", "-p", ""] + cmd, check=False,
                          input=password + "\n", text=True)


def ensure_framework(site_dir: str, whl_path: Path) -> None:
    """--install 框架就位探测: 安装目标 site 目录须已含框架（扩展与框架同面合并安装）。

    前缀面无框架时探测当前解释器环境（框架可能 pip 装在系统/user/venv 环境）：
    命中则 fail 提示改引导 pip 自定义安装同环境（PEP 420 命名空间自动合并），
    或先把框架装入本前缀；未命中则给通用先装框架提示。
    """
    if (Path(site_dir) / "yomk" / "server" / "__init__.py").is_file():
        print(f"-- 框架就位: {site_dir}/yomk")
        return
    probe = subprocess.run(
        [sys.executable, "-c", "import yomk.server; print(yomk.server.__file__)"],
        check=False, capture_output=True, text=True)
    if probe.returncode == 0:
        fail(
            f"安装目标未包含框架 yomk/（{site_dir}/yomk/server/__init__.py 缺失），"
            f"但当前解释器环境已装框架（{probe.stdout.strip()}）——扩展与框架须同面合并安装，请二选一:\n"
            f"  1. 扩展自定义安装进框架所在环境（推荐）:\n"
            f"     {Path(sys.executable).stem} -m pip install {whl_path}\n"
            f"  2. 把框架装入本前缀后再 --install:\n"
            f"     在框架仓库根执行 python3 build_whl.py --install"
            f"（装 {os.environ.get('YOMK_PREFIX_PATH', '/opt/yomk')}）")
    fail(
        f"安装目标未包含框架 yomk/（{site_dir}/yomk/server/__init__.py 缺失），"
        "请先安装框架到同一前缀:\n"
        "  在框架仓库根执行 python3 build_whl.py --install（装 $YOMK_PREFIX_PATH），\n"
        "  或将框架 whl 安装到同一 site 目录")


def ensure_build_dep() -> None:
    probe = subprocess.run(
        [sys.executable, "-m", "build", "--version"], check=False,
        capture_output=True
    )
    if probe.returncode == 0:
        print("-- 依赖检查通过: python3 -m build 可用")
        return
    print("-- 检测到缺失依赖: python3 -m build (pip 包 build)")
    if not sys.stdin.isatty():
        fail("非交互环境无法自动安装，请手动执行:\n   python3 -m pip install build")
    answer = input("   是否自动安装？[Y/n]，默认: Y ").strip().lower()
    if answer.startswith("n"):
        fail("已取消自动安装，请手动执行: python3 -m pip install build")
    try:
        subprocess.run([sys.executable, "-m", "pip",
                       "install", "build"], check=True)
    except subprocess.CalledProcessError:
        fail("依赖 build 安装失败")
    recheck = subprocess.run(
        [sys.executable, "-m", "build", "--version"], check=False,
        capture_output=True
    )
    if recheck.returncode != 0:
        fail("依赖 build 安装后仍不可用")
    print("-- 依赖安装完成")


# 依赖声明包名提取（版本约束/extras/环境标记全部剥离，仅留分发名）
DEP_NAME_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9_.-]*)")


def runtime_deps() -> list[str]:
    """运行时依赖闭包动态解析: 本扩展 pyproject dependencies + 框架顶层依赖。

    扩展依赖任意未知（下游自定义），不可硬编码——逐条从声明中提取包名；
    框架段取当前解释器已装 yomkserverpy 的 Requires-Dist（框架未装时跳过——
    扩展运行本就以框架就位为前提）；框架依赖的传递闭包（如 readerwriterlock
    的 typing_extensions）不入清单，由 pip 安装闭包自动带出。依赖包名与
    导入名按 yomk 生态惯例一致（探测用 import 包名）。
    """
    deps: list[str] = []
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    block = re.search(
        r"^dependencies\s*=\s*\[(.*?)\]", text, re.DOTALL | re.MULTILINE)
    if block:
        for decl in re.findall(r'"([^"]*)"', block.group(1)):
            match = DEP_NAME_RE.match(decl.strip())
            if match:
                deps.append(match.group(1))
    try:
        from importlib.metadata import PackageNotFoundError, distribution
        for req in distribution("yomkserverpy").requires or []:
            match = DEP_NAME_RE.match(req)
            if match and match.group(1) not in deps:
                deps.append(match.group(1))
    except PackageNotFoundError:
        pass
    return deps


def ensure_runtime_deps() -> None:
    """运行时依赖检查: 缺失时交互询问自动安装（非交互环境报错给命令）。"""
    wanted = runtime_deps()
    if not wanted:
        print("-- 运行时依赖检查通过: 无依赖声明")
        return
    missing = []
    for mod in wanted:
        probe = subprocess.run(
            [sys.executable, "-c", f"import {mod}"], check=False,
            capture_output=True
        )
        if probe.returncode != 0:
            missing.append(mod)
    if not missing:
        print("-- 运行时依赖检查通过: " + "、".join(wanted) + " 可用")
        return
    print(f"-- 检测到缺失运行时依赖: {', '.join(missing)}")
    if not sys.stdin.isatty():
        fail("非交互环境无法自动安装，请手动执行:\n   "
             f"{sys.executable} -m pip install {' '.join(missing)}")
    answer = input("   是否自动安装？[Y/n]，默认: Y ").strip().lower()
    if answer.startswith("n"):
        fail("已取消自动安装，运行时依赖不完整，请手动执行: "
             f"{sys.executable} -m pip install {' '.join(missing)}")
    try:
        subprocess.run(
            [sys.executable, "-m", "pip", "install", *missing], check=True)
    except subprocess.CalledProcessError:
        fail("运行时依赖安装失败")
    for mod in missing:
        probe = subprocess.run(
            [sys.executable, "-c", f"import {mod}"], check=False,
            capture_output=True
        )
        if probe.returncode != 0:
            fail(f"运行时依赖 {mod} 安装后仍不可用")
    print("-- 运行时依赖安装完成")


def namespace_guard() -> None:
    """扩展源树不得含框架命名空间段三层 __init__.py（遮蔽框架其它子包）。"""
    leaked = [str(p.relative_to(REPO_DIR))
              for p in NAMESPACE_GUARDS if p.is_file()]
    if leaked:
        fail(
            f"扩展源树含框架命名空间段 __init__.py: {leaked}，违反 PEP 420 命名空间纪律，"
            "禁止打包（会遮蔽框架其它子包）"
        )
    print("-- 命名空间守卫通过: 扩展源树无 yomk/msgs/url 三层 __init__.py")


def project_version() -> str:
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    match = PYPROJECT_VERSION_RE.search(text)
    if match is None:
        fail("无法从 pyproject.toml 解析 [project] version——版本唯一来源缺失")
    return match.group(1)


def dist_name() -> str:
    """[project] name → PEP 503 规范化分发名（pip uninstall 卸载名/展示名）。"""
    text = (REPO_DIR / "pyproject.toml").read_text(encoding="utf-8")
    match = PYPROJECT_NAME_RE.search(text)
    if match is None:
        fail("无法从 pyproject.toml 解析 [project] name——项目名唯一来源缺失")
    return re.sub(r"[-_.]+", "-", match.group(1)).lower()


def wheel_file_name(dist: str) -> str:
    """分发名 → wheel 文件名/dist-info 目录名的包段转义（PEP 427: 分隔段转 _）。

    PEP 503 名 yomk-extension 的产物实为 yomk_extension-0.0.1-...whl 与
    yomk_extension-0.0.1.dist-info，glob 必须用转义形态，否则查找/清理失配。
    """
    return re.sub(r"[-_.]+", "_", dist)


def build_wheel() -> Path:
    print("-- 开始构建扩展 whl...")
    shutil.rmtree(REPO_DIR / "build_whl", ignore_errors=True)
    try:
        subprocess.run(
            [sys.executable, "-m", "build", "--wheel",
                "--outdir", str(DIST_DIR), "."],
            cwd=str(REPO_DIR),
            check=True,
        )
    except subprocess.CalledProcessError:
        fail("扩展 whl 构建失败")
    name = wheel_file_name(dist_name())
    candidates = sorted(DIST_DIR.glob(f"{name}-*-py3-none-any.whl"))
    if not candidates:
        actual = " ".join(p.name for p in sorted(DIST_DIR.glob("*")))
        fail(
            f"未找到预期产物 {name}-*-py3-none-any.whl（实际产物: {actual}）")
    return candidates[-1]


def verify_wheel(whl_path: Path, version: str) -> None:
    """产物校验: 三棵叶子树在 whl + 三层 __init__.py 不在 + 版本与 __init__.py 常量一致。"""
    with zipfile.ZipFile(whl_path) as archive:
        names = archive.namelist()
        for tree in TREES:
            assert any(n.startswith(f"{tree}/")
                       for n in names), f"whl 缺失叶子树 {tree}/"
        leaked = [n for n in names if n in (
            "yomk/__init__.py", "yomk/msgs/__init__.py", "yomk/url/__init__.py")]
        assert not leaked, f"whl 混入框架命名空间段 __init__.py: {leaked}"
        init_content = archive.read(
            "yomk/extension/__init__.py").decode("utf-8")
        assert f'__version__ = "{version}"' in init_content, (
            f"pyproject version ({version}) 与 src/yomk/extension/__init__.py __version__ 不一致"
        )
    print("wheel 内容校验通过: 三棵叶子树就位、无命名空间段 __init__.py 混入、版本一致")


def install_target(whl_path: Path, target: str,
                   sudo_password: str = "") -> None:
    """whl 解压落盘合并进 target（同名文件覆盖、框架文件不动）。

    不用 pip --target: 该模式下 pip 以顶层目录为粒度跳过已存在目录——
    框架装入后 yomk/ 已占位，扩展文件会被整目录跳过（WARNING already exists），
    无法与框架命名空间面合并。zipfile 落盘等效合并复制，
    dist-info 一并落盘留作安装记录。目标不可写时经提权解压
    （sudo python -m zipfile，密码经 stdin 传递），无提权直写
    PermissionError 时 fail 提示重跑。
    """
    cmd = [sys.executable, "-m", "zipfile", "-e", str(whl_path), target]
    if sudo_password:
        proc = run_sudo(cmd, sudo_password)
        if proc.returncode != 0:
            fail("扩展 whl 落盘合并失败（sudo python -m zipfile）")
        return
    try:
        with zipfile.ZipFile(whl_path) as archive:
            archive.extractall(target)
    except PermissionError:
        fail("安装目标不可写且未获 sudo 权限，请在交互终端重跑（自动申请提权）")


def run_smoke(version: str, site_dir: str) -> None:
    env = os.environ.copy()
    env["PYTHONPATH"] = site_dir
    subprocess.run(
        [sys.executable, "-c", SMOKE_TARGET, version, site_dir],
        env=env,
        check=True,
    )


def main() -> int:
    setup_stdio()
    args = parse_args()

    # 0. 框架就位统一守卫: 构建与安装均以框架可达为前提，
    #    前缀面与当前解释器环境双无框架直接报错退出（exit 1）
    if framework_missing():
        candidate_site = prefix_site_dir(
            Path(read_prefix_env() or default_prefix()))
        fail(
            f"前缀面（{candidate_site}）与当前解释器环境均未检测到框架 yomk/，"
            "扩展构建与并入安装必败——请先安装框架:\n"
            "  在框架仓库根执行 python3 build_whl.py --install"
            "（前缀决策自动创建），\n"
            "  或将框架 whl pip 安装到当前环境后重跑本脚本")

    # 1. 依赖检查 + 版本解析
    ensure_build_dep()
    ensure_runtime_deps()
    version = project_version()
    dist = dist_name()
    print(f"-- 版本来源: pyproject.toml version {version}")
    # 2. 命名空间守卫 -> 构建 -> 产物校验
    namespace_guard()
    whl_path = build_wheel()
    verify_wheel(whl_path, version)
    # 3. 完成提示（--install 时含安装与冒烟）
    print()
    print("===========================================")
    print(" yomk-extension whl 构建成功!")
    print("-------------------------------------------")
    print(f" 产物: {whl_path}")
    if not args.install:
        # 仅构建: 自定义安装由用户 pip 自行完成（PEP 420 命名空间 pip 安装自动合并）
        print(
            f" 自定义安装: {Path(sys.executable).stem} -m pip install {whl_path}（装到框架所在环境）")
        print("===========================================")
        return 0
    # 前缀决策（两态: 未设置交互询问+自动创建持久化 / 已设置直接安装不询问）
    prefix = str(Path(os.path.expanduser(ask_install_path())).resolve())
    site_dir = prefix_site_dir(Path(prefix))
    # 框架就位探测（扩展与框架同面合并安装，目标 site 目录须已含框架;
    # 前缀已设置且指向无框架面时在此拦截——只读确认不回写，无持久化污染）
    ensure_framework(str(site_dir), whl_path)
    # 提权前置探测: site 目录不可写或扩展旧叶子属主非当前用户时提权清理与安装
    # （提权面仅限清理与落盘合并，构建产物仍归当前用户）
    stale_trees = [site_dir / "yomk" / "extension",
                   site_dir / "yomk" / "msgs" / "extension",
                   site_dir / "yomk" / "url" / "extension"]
    need_elevate = not dir_writable(site_dir) or any(
        p.is_dir() and not os.access(p, os.W_OK) for p in stale_trees)
    sudo_password = ""
    if need_elevate:
        print(f"-- 安装目标: {site_dir}（需要 sudo 权限）")
        sudo_password = sudo_acquire()
    # 装前清理扩展旧叶子与 dist-info（框架文件不动）
    for path in stale_trees:
        if path.is_dir():
            print(f"-- 清理扩展旧叶子: {path}")
            if sudo_password:
                if run_sudo(["rm", "-rf", str(path)],
                            sudo_password).returncode != 0:
                    fail("清理扩展旧叶子失败")
            else:
                shutil.rmtree(path)
    for meta in sorted(site_dir.glob(
            f"{wheel_file_name(dist)}-*.dist-info")):
        print(f"-- 清理旧安装元数据: {meta}")
        if sudo_password:
            if run_sudo(["rm", "-rf", str(meta)],
                        sudo_password).returncode != 0:
                fail("清理旧安装元数据失败")
        else:
            shutil.rmtree(meta)
    # whl 落盘合并安装（pip --target 会整目录跳过已存在 yomk/ 面，无法与框架合并）
    print(f"-- 开始安装到 $YOMK_PREFIX_PATH 的 site 子目录: {site_dir}")
    install_target(whl_path, str(site_dir), sudo_password)
    print("-- 安装冒烟（PYTHONPATH 隔离 + 加载源断言）...")
    run_smoke(version, str(site_dir))
    print("===========================================")
    print(f" yomk-extension {version} 已安装到 {site_dir}")
    print(
        f" 验证(Linux/macOS): PYTHONPATH={site_dir} {Path(sys.executable).stem} test/test_extension.py")
    print(
        f" 验证(Windows PowerShell): $env:PYTHONPATH='{site_dir}'; {Path(sys.executable).stem} test/test_extension.py")
    print("===========================================")
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

### README.md
````markdown
# TemplateExtension —— 第三方扩展示例模板（yomk 命名空间并入形态）

本模板演示第三方仓库如何为 YomkServerPy 提供扩展：**独立仓库只写
`yomk/msgs/extension/`（消息类型）、`yomk/extension/`（运行时服务）与
`yomk/url/extension/`（URL 常量池）三个目录**，
安装到框架 site-packages 后按 PEP 420 命名空间与框架子包平级合并。

## 功能

| URL                        | 功能     | 说明                                                             |
|----------------------------|--------|----------------------------------------------------------------|
| `/ExtensionService/version` | 版本查询 | 无请求包，回 `String` 包（`"extension v<版本>"`）                      |
| `/ExtensionService/echo`    | 回显     | 请求 `ExtEchoReq{text}`，应答 `ExtEchoRsp{text}`（原样回显，req/rsp 分型） |

## 框架要素对照表

模板以最小业务覆盖框架扩展接入的全部核心要素：

| # | 框架要素 | 演示落点 |
| --- | --- | --- |
| 1 | 服务生命周期（init 非 0 回滚 / deinit 钩子） | `ExtensionService` |
| 2 | URL 路由与内省（`install_func` 三参 TYPE_NAME、四参 DESC） | version（无包）+ echo（带包） |
| 3 | 自定义消息收发（继承 `YomkMsg`、`unpack` 判真假） | echo |
| 4 | 标准消息（`String`） | version |
| 5 | 失败分支（unpack 判假 → `Failed` + `r.error`） | echo |
| 6 | 链式 API（`extension()` 薄封装统一请求接口） | `yomk/extension/builder.py` |
| 7 | 同步与异步请求（`request()` / `async_cb(cb).request()`） | 测试程序（客户端侧） |
| 8 | 注册与所有权（`srv(Cls).create()` 显式注册、弱绑定） | 测试程序注册行 |
| 9 | 构建与导出（PEP 420 叶子并入 site-packages） | pyproject.toml + build_whl.py |
| 10 | 发送侧载荷放行（裸值直传、接收端自守卫，Python 特有） | echo 裸值错型用例 |

**明确不演示**（框架能力而非扩展接入要素，README 指路 docs）：`call()` 服务内直调、
服务端侧异步、event_loop/boot 域。

## 目录结构

```
template/extension/
├── src/yomk/               # 扩展源树（与框架同构：只写自己的叶子目录）
│   ├── msgs/extension/     # 消息子包（并入框架 yomk.msgs 包）
│   │   ├── __init__.py             #   导出 ExtEchoReq / ExtEchoRsp
│   │   ├── ExtensionMsg.py         #   消息类型定义
│   │   └── py.typed
│   ├── extension/          # 运行时域子包（并入框架 yomk 命名空间段，与框架各域同构：builder + 类型桩）
│   │   ├── __init__.py             #   __version__ + 导出 extension/ExtensionBuilder/ExtensionService
│   │   ├── __init__.pyi            #   类型桩
│   │   ├── builder.py              #   extension 域 builder（version() 无参 + echo(req) 带参终结）
│   │   ├── builder.pyi             #   类型桩
│   │   ├── ExtensionService.py     #   运行时服务（YomkService 子类，/echo 与 /version 端点）
│   │   └── py.typed
│   └── url/extension/      # URL 常量池子包（并入框架 yomk.url 常量池，与 yomk/url/ctx 同构）
│       ├── __init__.py             #   EXTENSION_ECHO / EXTENSION_VERSION 端点常量 + 对应 *_DESC 内省描述
│       ├── __init__.pyi            #   类型桩
│       └── py.typed
├── test/test_extension.py
├── pyproject.toml          # 扩展打包面（whl 只含三棵叶子树，版本唯一来源 [project] version）
├── build_whl.py            # 构建 + 安装脚本（守卫 + 产物校验 + pip 安装 + import 冒烟）
└── README.md
```

## 命名空间纪律（必须遵守）

框架的 `yomk/` 与 `yomk/url/` 层是 **PEP 420 命名空间包**（无 `__init__.py`，
`import yomk` 不加载任何子模块、`yomk.__file__ is None`）；`yomk/msgs/` 层自
标准工具层起为常规包（有 `__init__.py`，顶层导出 YomkMsg/unpack/
UnpackResult 与 std 类 9 个）。第三方扩展依赖包合并机制与框架共存，因此：

- 扩展仓库**不得创建或覆盖** `yomk/__init__.py`、`yomk/msgs/__init__.py` 或
  `yomk/url/__init__.py`（build_whl.py 构建前会做守卫检查）；
- 只新增自己的叶子目录（本模板为 `yomk/msgs/extension/`、`yomk/extension/` 与 `yomk/url/extension/`）；
- 扩展域的 `__init__.py` 内自带版本常量（框架各域由构建期注入
  `_version.py`，扩展可简化为普通常量）。

## 第三方运行时服务纪律

框架只拉起 5 个内置服务，**不做隐式发现**。扩展服务由使用方显式注册：

```python
from yomk.server import server
from yomk.extension import ExtensionService

server().async_thread(1).init()
server().srv(ExtensionService).create()   # 显式注册后 /ExtensionService/* 才可达
```

## 安装与验证

```bash
python3 build_whl.py                   # 构建 + 安装到当前环境（须已装框架；--target DIR 装入指定目录），
                                       # 结尾输出可直接复制的验证命令
python3 test/test_extension.py         # 就地运行测试（退出码 0 = 通过）
```

Windows（PowerShell）: 命令名换为 python（`python build_whl.py`、`python test/test_extension.py`），其余一致；脚本结尾输出的验证命令已按当前平台给出。

## 使用示例

安装后拷贝为独立脚本可直接运行：

```python
from yomk.server import server
from yomk.msgs.extension import ExtEchoReq, ExtEchoRsp
from yomk.extension import ExtensionService, extension
from yomk.url.extension import EXTENSION_ECHO, EXTENSION_VERSION   # 扩展 URL 常量（并入框架 yomk.url 常量池）

server().async_thread(1).init()
server().srv(ExtensionService).create()   # 显式注册后 /ExtensionService/* 才可达

# 版本查询：统一请求接口（URL 常量）与扩展链式域入口等价
server().url(EXTENSION_VERSION).request()              # data 为 String 包 "extension v0.0.1"
extension().version()                                  # 同上（builder 薄封装）

# 回显：链式带参终结与统一请求接口等价
extension().echo(ExtEchoReq("hi"))                     # data 为 ExtEchoRsp 包，text == "hi"
server().url(EXTENSION_ECHO).msg(ExtEchoReq("hi")).request()   # 同上
```

extension 域 builder 与框架各域同构，遵循三条 API 形态纪律：

1. **builder 是模块自己的 API**——只封装本模块自有接口（模板仅无参 `version()`
   与带参 `echo(req)` 两个终结，带参形态为真实业务主要形态），不重复框架通用
   请求链路；新增业务终结方法时在 `yomk/extension/builder.py` 按同风格追加。
2. **builder 可省略**（可选件）：不提供时须在运行时域 `__init__` 或 URL 常量池
   注释中写明统一请求调用形态，并说明各 URL 常量的功能作用。
3. **推荐优先使用统一请求接口**（框架封装好的统一请求形态，屏蔽 URL 之下的路由细节）：

```python
server().url(EXTENSION_ECHO).msg(ExtEchoReq("hi")).request()
```

## 消息定义标准（必须遵守）

扩展消息类**继承框架 `YomkMsg`**（`from yomk.msgs import YomkMsg`），继承即得
运行期类型名 `TYPE_NAME`（自动生成全限定名如 `yomk.msgs.extension.ExtEchoReq`，
随类重命名自动跟随，**禁止手写**）：

```python
from yomk.msgs import YomkMsg

class ExtEchoReq(YomkMsg):
    def __init__(self, text):
        self.text = text
```

三条消费规则（框架服务同规，见 `template/extension/src/yomk/extension/ExtensionService.py`）：

1. **端点声明**：`install_func("/echo", self.echo, ExtEchoReq.TYPE_NAME, EXTENSION_ECHO_DESC)`
   ——第三参一律传 `msg.TYPE_NAME`，禁止手写字面量；第四参内省描述（五章节 `*_DESC` 常量，与 URL 同置 `yomk.url.extension` 常量池）为**推荐惯例而非强制**（见 `docs/YomkServer.md`「内省描述惯例」），可省略；
2. **端点体内精确校验**（框架不做分发校验，责任在端点作者）：
   `r = unpack(msg, ExtEchoReq)` → `if not r: return Response(Failed, r.error)`
   ——失败文案由 unpack 生成（期望/实际双侧均为 TYPE_NAME），零手写；命中字段取 `r.msg.<field>`
3. **调用方构造**：`server().url(EXTENSION_ECHO).msg(ExtEchoReq("hi")).request()`
   ——发送侧载荷任意（裸值也可直传），强类型由端点自行 `unpack` 守卫：传错类型时端点判假返回 `Failed` + 实际类型文案（`msg is not ...`），不再入口 `TypeError`。
````

**运行输出**（实测：框架仓库根 `YOMK_PREFIX_PATH=<临时目录> python3 build_whl.py --install` 装框架，扩展仓库 `YOMK_PREFIX_PATH=<同一临时目录> python3 build_whl.py --install` 落盘合并装扩展，`PYTHONPATH=<临时目录>/lib/pythonX.Y/site-packages` 隔离运行 `python3 test/test_extension.py`（代理环境非交互，框架侧 /etc 持久化自动降级跳过，不装 site-packages、不动系统环境），YomkServerPy 2.7.1 / yomk-extension 0.0.1）：

```text
[2026-12-16 09:55:07.872] [INFO ] [test_extension] [32] version: framework=2.7.1 extension=0.0.1
[2026-12-14 16:38:03.630] [INFO ] [ExtensionService::init] [25] install func [ /echo /version ] to  /ExtensionService
[2026-12-14 16:38:03.630] [INFO ] [test_extension] [47] extension version OK: extension v0.0.1
[2026-12-14 16:38:03.630] [INFO ] [test_extension] [57] extension echo OK: hello 世界
[2026-12-14 16:38:03.630] [INFO ] [test_extension] [73] extension async OK: async
[2026-12-14 16:38:03.630] [INFO ] [test_extension] [87] all 6 cases PASS
```
