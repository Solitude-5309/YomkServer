---
name: yomkserverpy-modular
description: 基于YomkServerPy框架的模块化Python工程编程。核心理念"一切皆服务，一切皆请求"。API 为七个链式域入口（server()/ctx()/fn_pool()/event_loop()/log()/log_mgr()/srv_info()），前置累积、无参终结，屏蔽 URL 路由。用于创建YomkService功能模块、使用YomkContext全局状态管理、YomkEventLoop事件循环、YomkFunctionPool公共函数池、YomkLogger日志系统与YomkBoot启动编排。当用户需要编写YomkServerPy模块化代码、创建服务、管理全局状态、处理事件队列、注册公共函数、使用日志或搭建工程结构时使用；当用户提到"创建工程"或搭建YomkServerPy骨架时，必须立即使用任务一生成完整工程骨架，不要先询问需求。
---

# YomkServerPy 模块化编程框架

## 分发与适用版本

- 本 skill 面向基于 YomkServerPy 开发的下游用户（人类开发者与 AI 助手），**可被下游工程携带使用**：`template/`、`examples/`、`docs/`、`test/run_*.py` 质量工具均属框架仓库（YomkServerPy 仓库），下游仓库中不存在属正常现象，不影响本 skill 的使用（生成工程/扩展时按 [examples.md](examples.md) 逐文件生成即可）。
- **适用 YomkServerPy ≥ 2.6.2**（verified 2026-12-04，框架版本经 `yomk.server.__version__` 查询，唯一来源 pyproject.toml）；框架破坏性变更时本 skill 随框架版本同步升级。
- **前置条件**：Ubuntu 22.04 / Windows 10+、Python ≥ 3.10、YomkServerPy 已安装（框架仓库根 `python3 build_whl.py --install` 一键构建并装入 yomk 体系（$YOMK_PREFIX_PATH），或 `pip install` whl；安装面校验与 /etc 环境重配可独立跑 `python3 scripts/install_env.py [前缀]`，与 --install 共享同一实现）；扩展安装为 whl 形态（扩展仓库 `python3 build_whl.py --install`，装 yomk 体系无需重复装框架）。**命令名口径**：正文命令行按 Linux 形态书写，Windows 将 python3 换为 python 即可（脚本内部一律以 `sys.executable` 调起子进程并动态输出当前平台命令名，照抄输出即可运行）。
- **实现形态**：纯 Python whl 单形态（无编译期产物、无 ABI 锁）；全链路脚本与测试均为纯 Python 单实现（build_whl.py / run_*.py / check_yomk_server.py），源码树零 POSIX 专属 API、控制台编码链完整，两平台直接运行（跨平台口径详见框架仓库 README「跨平台」节）。
- frontmatter description 中的英文片段为 AI 检索触发词，正文知识均为中文。

## 文档导读

三文件分工：**SKILL.md**（本文件）= 工作流与约定（做什么、按什么规则做）；**[reference.md](reference.md)** = API 契约速查（签名/返回/失败契约/并发语义）；**[examples.md](examples.md)** = 完整文件内容与运行输出（照抄可运行、对照可核验）。按下方「需求导航」直达对应章节。

## 框架概述

基于 Python 的模块化服务框架，核心理念：**「一切皆服务，一切皆请求」**。

| 组件 | 职责 | 链式域入口 |
|------|------|------|
| **YomkServer** | 服务容器，管理生命周期 | `server()` |
| **YomkService** | 功能模块单元，通过 URL `/服务名/功能名` 访问 | `server().srv(cls, name)` |
| **YomkBoot** | 三段式启动编排（before/start/after） | `server().boot(boot).run()` |
| **YomkContext** | 全局 K-V 状态管理（Checker防非法迁移、Monitor监听变更、分组隔离） | `ctx()` |
| **YomkEventLoop** | 线程隔离事件循环（同循环顺序执行、不同循环并行） | `event_loop()` |
| **YomkFunctionPool** | 动态函数池（运行时注册/热替换） | `fn_pool()` |
| **YomkLogger** | 六级日志（控制台/文件、两级门控、代理、内省） | 发射 `log()` / 管理 `log_mgr()` |
| **YomkServerInfo** | 服务内省（服务清单/函数清单/单函数元信息/全量拓扑） | 独立内省域入口 `srv_info()`（`services/functions/fn_url/all`） |

唯一形态：按域显式导入（`from yomk.server import server` 等，无伞门面）。全部能力经七入口链式域暴露（**六模块七入口**口径：模块 = 六个功能组件，入口 = 七个链式域入口——log 模块拆 `log()`/`log_mgr()` 两个，内省读族在 `srv_info()` 域；口径唯一权威出处见 [reference.md](reference.md) 开头「术语口径」节）：**累积环节**（`url/msg/srv/key/group/value/fn_name/fn/loop/handle_fn/msg/tag` 等）定位目标并返回 builder 自身，**终结环节**（`request/init/create/add/remove/set/install/uninstall/call/post/post_wait/start/stop/destroy/get/apply/run/version` 与内省读族）无参执行并返回结果。链须单表达式内联使用；`log()` 域入口在调用行捕获位置前缀，**禁止缓存 builder 对象**。三态返回统一口径 `ResStatus.Succeeded/Failed/Invalid`。

## 快速上手（端到端）

从零到跑通的最短路径（人类用户线性走完即完成首次集成；AI 生成代理按任务一/二/三的执行指令工作）：

1. **生成工程**：按任务一生成完整骨架（或复制框架仓库 `template/project/`，排除 `__pycache__` 等构建产物）
2. **检查环境**：工程目录 `python3 check_yomk_server.py`——环境/依赖就绪检查（whl 安装后天然可达）
3. **运行**：`python3 main.py`——内置服务与 `/ConfigService` 启动日志输出即跑通（真实输出样例见 [examples.md](examples.md) 示例0「运行输出」；非交互环境 `input()` 遇 EOF 走优雅关闭自动退出）
4. **改一行业务**：按任务二给服务加一个端点（载荷/URL 常量/服务方法/init 安装四处），重新运行，新端点出现在启动日志
5. **核验理解**：对照 [examples.md](examples.md) 各示例「运行输出」块核对链式调用的实际行为

## 需求导航

| 需求 | 入口 |
|---|---|
| 创建新工程 | 任务一（examples.md 示例0） |
| 工程中添加服务/新功能 | 任务二（examples.md 示例1） |
| 全局状态（Context） | [reference.md](reference.md) Context 域（examples.md 示例2） |
| 事件循环（EventLoop） | [reference.md](reference.md) EventLoop 域（示例3） |
| 公共函数池（FunctionPool） | [reference.md](reference.md) FunctionPool 域（示例4） |
| 日志（Logger） | [reference.md](reference.md) Logger 域（示例6） |
| 调试/内省 | 任务二「服务内省」+ reference.md srv_info 域（示例5） |
| 创建独立扩展库 | 任务三（examples.md 示例7） |
| 优雅关闭/服务删除/弱绑定 | 任务二对应小节 + reference.md server 域 |
| 运行报错 | reference.md「常用失败契约字符串」表 |
| API 签名/返回/并发语义/失败契约 | [reference.md](reference.md) |
| 完整文件内容/运行输出 | [examples.md](examples.md) |

### 触发条件与强制行为

当用户提到"创建工程"、搭建 YomkServerPy 工程骨架或新增扩展库时，**必须立即使用任务一（或任务三）生成完整可运行的工程骨架，不要先询问需求、不要列选项、不要讨论方案**；骨架落地后再按任务二补业务服务。

## 消息定义标准（写任何服务前必须遵守）

完整规则与实战陷阱见 [YomkMsg.md](YomkMsg.md)（agent 必读），四条铁律摘要：

1. **定义**：消息类必须继承 `YomkMsg`（`from yomk.msgs import YomkMsg`）——运行期类型名 `TYPE_NAME` 自动生成、随重命名跟随，**禁止手写**（类体显式定义直接 `TypeError`），生成后只读（类与实例上赋值/删除均抛 `AttributeError`）；标准标量/数组用 std 类（`String`/`Int`/`BoolArray`/... ，定义于 `yomk.msgs.std_msg`）。
2. **声明**：`install_func` 第三参一律传 `Xxx.TYPE_NAME`（如 `String.TYPE_NAME`），**禁止手写报文串**（旧写法已废弃）；第四参写内省描述——内置端点统一五章节格式（`# Overview/# Inputs/# Outputs/# Behavior/# Notes`），自定义服务建议沿用并把常量放 `yomk.url.<域>` 常量池（见 docs/YomkServer.md「内省描述惯例」）。
3. **校验**：端点体内 `r = unpack(msg, Xxx)` → `if not r: return Response(ResStatus.Failed, r.error)`——框架不做分发校验，责任在端点作者；失败文案由 `unpack` 内联生成（期望侧 TYPE_NAME，实际侧体系内报 TYPE_NAME、体系外报宿主类名如 `"str"`）。标量字段取值 `r.msg.value`；内省清单取值 `r.msg.items`。
4. **载荷**：发送侧（`.msg()` / `self.request()` / `fn_pool().msg()` / `event_loop().msg()` / `EventOpts(...)`）**不设类型门槛**——任意对象（含 `None`、`dict`/`list`、体系外自定义类）原样直传，框架不做实例校验。**是否需要强类型由接收端自行决定**：端点/处理器/被调函数体内 `unpack` 判假返回 `Failed`+`r.error`，或 `require_msg_instance` 当场 `TypeError`；不需要就按原生对象使用。**例外**：`ctx().value()` / `with_default()` 是强类型 K-V 存储，值仍须具体消息实例或 `None`（裸值 `TypeError`）。 **ctx 只读契约**：`get()` 返回存储对象本体（零拷贝快照，python 无 const，以约定承载）——按只读使用，读-改-写走 `get_copy()` 取独立副本后 `.value(copy).set()` 提交（ctx 写入为值语义：框架 clone 入表，改调用方句柄不影响存储）。

## 任务一：生成工程模板

当用户要求创建新工程时，**必须**生成完整可运行的工程骨架。

### 目录结构

```text
TemplateProject/
├── main.py               // 入口：server().boot(MyBoot(...)).run() 启动
├── boot/
│   └── MyBoot.py         // 生命周期：before/start/after
├── config/
│   └── config.json       // 配置文件
├── interfaces/           // 工程对外接口声明集中管理
│   ├── ProjectMsg.py         // 消息包定义
│   └── ConfigServiceUrl.py   // URL 常量与内省描述常量（install_func 第三/四参引用）
├── services/
│   └── ConfigService.py  // 内置配置服务
├── typedefine/
│   └── TypeDefine.py     // 公共常量定义
├── test/                 // 单元测试脚本
├── scripts/              // 项目辅助脚本
├── check_yomk_server.py  // 环境检查脚本
└── README.md
```

### 关键约定

1. `MyBoot.before()`：输出 starting 提示，通过 `Path(__file__)` 推导配置路径，以消息实例写入上下文（`ctx().key(CTX_CONFIG_PATH).value(String(path)).create()`）
2. `MyBoot.start()`：服务创建器映射表（lambda 惰性创建 `XxxService(server().instance())`）+ `srv_names` 按需启动，`server().srv(cls, name).create()` 失败返回 -1
3. `MyBoot.after()`：请求链一律引用 URL 常量（`interfaces/ConfigServiceUrl.py`）——调用 `/load` 加载配置，随后请求 `/get`（name、description）与 `/version`（工程版本号）并输出；末尾四段极简演示内省消费（`srv_info().functions()`）/异步请求（`async_cb(cb)`）/EventLoop（post）/FunctionPool（call），各带一行注释
4. 消息类继承 `YomkMsg`（`TYPE_NAME` 自动生成），集中定义在 `interfaces/ProjectMsg.py`；URL/内省描述常量集中在 `interfaces/ConfigServiceUrl.py`（URL 在前、DESC 在后按序对应）；业务载荷推荐用消息实例承载，强类型需求由接收端自行 `unpack` / 守卫
5. 运行方式：`python3 check_yomk_server.py` 检查环境（whl 安装后天然可达）→ `python3 main.py`
6. **版本号传递**：工程版本在 `typedefine/TypeDefine.py` 定义 `APP_VERSION` 常量（单一来源：本文件），由 `ConfigService` 的 `/version` 接口返回（不放 config.json），`MyBoot.after()` 请求该接口并输出版本号

### 生成规则（本节为生成代理的执行指令；其余章节面向开发者阅读）

- **优先复制模板**：若框架仓库（YomkServerPy 仓库）存在 `template/project/` 目录，优先整体复制并替换 `TemplateProject` 占位符（替换范围见下方「占位符与替换自检清单」）——与模板零漂移且省时；**复制时排除 `__pycache__` 等构建产物**；模板目录不存在（下游工程未携带框架仓库）属正常，按 [examples.md](examples.md) 示例0 逐文件生成
- 完整文件内容参见 [examples.md](examples.md) 示例0
- 将 `TemplateProject` 替换为用户指定名称
- 所有文件必须完整生成，确保 `python3 main.py` 可直接运行；**验收双轨**（同「验证与质量」）：生成代理环境（非交互）以 `python3 check_yomk_server.py` 通过 + `python3 main.py` 启动日志正常为准（`input()` 遇 EOF 走优雅关闭自动退出，无交互可行）；完整验收（交互观察日志、回车退出）留给具备交互条件的人类用户

### 占位符与替换自检清单（工程）

| 占位符 | 出现位置 | 替换为 |
|---|---|---|
| `TemplateProject` | 工程根目录名、README 标题、启动日志 `config name` 输出 | 工程名（PascalCase） |
| `/ConfigService` 等路由名 | 服务 `set_name(...)`、启动列表、URL 常量 | 实际服务名（保留 `/` 前缀） |
| `XxxService` / `Xxx` | 新增业务服务的文件名、类名、路由名 | 业务名（PascalCase） |

Python 版无 C++ `prj` 命名空间占位（消息 `TYPE_NAME` 随模块自动生成，无需替换）；扩展占位符清单见任务三。

替换完成后自检（应零命中）：`grep -rn "TemplateProject" <工程目录>/`

## 任务二：扩展业务服务

在已有工程中添加新服务的标准步骤：

### 步骤

1. **定义消息包**（`interfaces/ProjectMsg.py` 追加）：
```python
from yomk.msgs import YomkMsg

class MyData(YomkMsg):
    def __init__(self, field1: str, field2: int):
        self.field1 = field1
        self.field2 = field2
```

2. **创建服务文件**（`services/XxxService.py`）：
```python
from yomk.msgs import unpack
from yomk.msgs.server import ResStatus, Response
from yomk.server import YomkService, server
from yomk.ctx import ctx
from yomk.event_loop import event_loop
from yomk.fn_pool import fn_pool
from yomk.log import log, log_mgr
from interfaces.ProjectMsg import MyData

class XxxService(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/XxxService")

    def init(self):
        # 第三参声明期望消息类型（一律 TYPE_NAME）；注册即自动弱绑定
        self.install_func("/my_func", self.my_func, MyData.TYPE_NAME)
        log().tag("XxxService").info("install func [ /my_func ]")
        return 0

    def my_func(self, msg):
        r = unpack(msg, MyData)                      # msg 即调用方传入的载荷（任意对象），本端点在此自守卫
        if not r:
            return Response(ResStatus.Failed, r.error)
        # 业务逻辑（字段经 r.msg.<field> 访问）...
        return Response(ResStatus.Succeeded, "success")
```

3. **注册到 Boot**（`boot/MyBoot.py` 的 `start()` 映射表中添加）：
```python
from services.XxxService import XxxService
# start() 中 cur_srvs 字典添加（lambda 惰性创建，与示例0约定一致）：
"/XxxService": lambda: XxxService(server().instance()),
```

4. **启动列表添加**（`main.py` 中 MyBoot 参数）：
```python
server().boot(MyBoot(["/ConfigService", "/XxxService"])).run()
```

### 跨服务调用

```python
# 同步（阻塞至服务应答）
resp = server().url("/XxxService/my_func").msg(MyData("hello", 1)).request()
# 异步（投递内置线程池立即返回，结果经回调送达）
(server().url("/XxxService/my_func")
    .async_cb(lambda r: log().info("resp:", r.msg))
    .msg(MyData("hello", 1)).request())
```

服务成员函数作异步回调时**必须** `self.weak_func(...)`（见"服务删除与弱绑定回调"节）；普通 lambda 须自包含数据。

### 服务内省（调试）

框架内置 `/YomkServerInfo` 服务（随 `server().init()` 自动启动），经内省域入口 `srv_info()` 的读终结查询：服务列表、函数列表、单函数元信息、全量拓扑。功能函数安装时用 `install_func` 三参形式声明期望消息类型、四参附函数说明（均仅作内省元数据，不参与运行时校验；说明经 `fn_url(...).info()` 结构化包透出；两参写法兼容，内省无类型）。**全部内置 48 个端点均已预置五章节内省文本**（Overview / Inputs / Outputs / Behavior / Notes，正文中文、字段名按 Python 实际为无前缀 snake_case），常量与 URL 同置 `yomk.url.<域>` 常量池（`<URL常量名>_DESC`）；直接用 `srv_info().all()` 即可读完端点语义。自定义服务建议沿用同一格式：

```python
MY_DESC = """
# Overview
示例端点：回显入参。

# Inputs
String 包，value 为待回显文本。

# Outputs
data 无负载，msg 为回显文本。

# Behavior
同步执行，纯读无副作用。

# Notes
msg 非 String → Failed。
"""

def init(self):
    self.install_func("/my_func", self.my_func, MyData.TYPE_NAME)  # 三参：期望消息类型
    self.install_func("/my_desc", self.my_desc, MyData.TYPE_NAME, MY_DESC)  # 四参：类型 + 五章节内省描述
    return 0

srv_info().services()                              # 服务列表（data 为服务名列表）
srv_info().srv_name("/XxxService").functions()     # 函数结构化清单（data 为 FunctionEntryInfo 列表：func_name/msg_name/description）
srv_info().fn_url("/XxxService/my_desc").info()  # 单函数元信息（结构化 FunctionEntryInfo 包，msg 恒 "ok"；未命中 Failed）
srv_info().all()                                   # 全量拓扑（ServiceInfo 层级列表：service_name + funcs）
```

服务器层内省之外，四个内置模块均提供模块内层内省链（上下文的 `ctx().keys()/key(k).info()/groups()/all()`、EventLoop 的 `event_loop().loops()/loop(n).info()/all()`、FunctionPool 的 `fn_pool().fn_names()/fn_name(n).info()/all()`、Logger 的 `log_mgr().console()/file().loggers()/info()/status()` 与 `log_mgr().all()`——`.all()` 仅 `log_mgr()` 直调可达），见 [reference.md](reference.md) 对应小节与 [examples.md](examples.md) 示例5。

## 任务三：创建扩展库

当用户要求创建独立扩展时，**必须**生成完整可运行的扩展骨架。扩展为 yomk 命名空间并入形态：独立仓库源树只写 `src/yomk/<域>/`（运行时服务）、`src/yomk/msgs/<域>/`（消息类型）与 `src/yomk/url/<域>/`（URL 常量池，并入框架 `yomk.url` 常量池）三个叶子目录，通过扩展自带 pyproject.toml 打包面 + build_whl.py 构建 whl 并装入 YomkServerPy 所在环境（pip 合并安装，PEP 420 命名空间与框架子包平级合并，不动框架文件），安装后任意终端可 `from yomk.<域> import ...` 引用。

### 目录结构（模板实名）

```text
ExtensionName/                        // 扩展仓库根（域名 extension → 用户指定名）
├── src/yomk/
│   ├── msgs/<域>/            // 消息子包（并入框架 yomk.msgs 命名空间段）
│   │   ├── __init__.py       //   re-export 扩展消息类
│   │   ├── ExtensionMsg.py   //   消息类型定义（ExtEchoReq/ExtEchoRsp）
│   │   └── py.typed
│   ├── <域>/                 // 运行时域子包（并入框架 yomk 命名空间段）
│   │   ├── __init__.py       //   __version__ + re-export 服务类与 builder
│   │   ├── __init__.pyi      //   类型桩
│   │   ├── builder.py        //   <域> 域 builder（可选件：只封装本模块自有接口）
│   │   ├── builder.pyi       //   类型桩
│   │   ├── ExtensionService.py  // 服务实现（YomkService 子类）
│   │   └── py.typed
│   └── url/<域>/             // URL 常量池子包（并入框架 yomk.url 常量池，与 yomk/url/ctx 同构）
│       ├── __init__.py       //   <域> 端点常量（大写蛇形，与框架 url 域同风格）
│       ├── __init__.pyi      //   类型桩
│       └── py.typed
├── test/
│   └── test_extension.py  // 测试程序（就地运行，不随扩展安装）
├── pyproject.toml          // 扩展打包面（whl 只含三棵叶子树，版本唯一来源 [project] version）
├── build_whl.py            // 扩展构建安装脚本（守卫 + 产物校验 + pip 安装 + import 冒烟）
└── README.md
```

### 关键约定

1. **域名占位符替换**：域目录 `extension` → 用户指定域名（snake_case，如 `payment`），import 语句、服务类 `ExtensionService`/`XxxService`、消息类 `ExtEchoReq`/`ExtEchoRsp` 同步替换，不做大小写转换
2. **命名空间纪律（必须遵守）**：框架 `yomk/`、`yomk/msgs/`、`yomk/url/` 三层是 PEP 420 命名空间段（无 `__init__.py`），扩展仓库**不得创建** `yomk/__init__.py`、`yomk/msgs/__init__.py` 或 `yomk/url/__init__.py`（会遮蔽框架其它子包，build_whl.py 构建前做守卫检查），只新增自己的叶子目录
3. **版本常量定义在运行时域 `__init__.py`**：`__version__` 常量为版本单一来源，与 re-export 语句同文件；子模块**不得**反向 `from . import __version__` 取用：该写法依赖 `__init__` 的语句顺序，IDE/linter 的 import 自动重排会把子模块导入挪到常量定义之前，安装后即触发 circular import（实测踩坑）；`__init__.py` 仅含 re-export 语句 + 常量定义，任何 import 顺序都正确
4. **模板接口最小化**：模板服务默认只包含 `/echo` 与 `/version` 两个接口，`/echo` 演示扩展消息的强类型往返（`ExtEchoReq` 作请求包、`ExtEchoRsp` 承载在 `Response.data` 位，req/rsp 分型惯例形态），`/version` 回标准消息 `String` 包并供 extension 域 builder 版本查询终结使用，不生成任何示例业务接口（如加减乘除）；业务功能通过「继续扩展」添加
5. **扩展 API 形态纪律**：`yomk/<域>/builder.py` 为可选件——builder 是模块自己的 API，**只封装本模块自有接口**（模板为无参 `version()` + 带参 `echo(req)`），不重复框架通用请求链路；可以不写 builder，但不提供时**须在运行时域 `__init__` 或 URL 常量池注释中写明统一请求调用形态并说明各 URL 常量的功能作用**，保证使用方无 builder 也有文档可循；调用方**推荐优先**使用框架封装好的统一请求接口 `server().url(EXTENSION_ECHO).msg(ExtEchoReq("hello ext")).request()`，builder 终结仅作模块自有便捷入口
6. **数据源无关原则**：扩展只负责处理逻辑，不关心数据来源。所有外部数据（如文件内容、路径等）必须通过请求参数传入，扩展内部不硬编码任何数据源
7. **安装走 build_whl.py**：`python3 build_whl.py` 仅构建 whl（自定义安装直接 pip 安装产物，PEP 420 命名空间自动合并、不删框架文件），`python3 build_whl.py --install` 安装到 $YOMK_PREFIX_PATH（site 子目录自动拼接，须已含框架 yomk/，whl 落盘合并——pip --target 会整目录跳过已存在 yomk/ 面，装前仅清理扩展三棵叶子与 dist-info）；流程 = 依赖检查 → 命名空间守卫（扩展源树不得含 `yomk/__init__.py`/`yomk/msgs/__init__.py`/`yomk/url/__init__.py`）→ 构建 whl → 产物校验（三棵叶子树在 whl、三层 __init__.py 不在、版本一致）→ 框架就位探测（--install）→ whl 落盘合并安装 → 三域 import 冒烟；卸载 `pip uninstall yomk-extension` 即可
8. **测试程序就地运行**：测试脚本不含路径自举，直接 `python3` 运行，依赖扩展已安装，不随扩展安装；通过 `server().srv(ExtensionService).create()` **显式注册**（框架不做隐式发现）并以统一请求接口验证功能，退出码 0 = 通过
9. **README 使用示例完整可复制**：使用示例必须提供完整的 main.py（含按域 import、`server().init()`、`server().srv(...).create()` 显式注册扩展服务、`url(...).msg(...).request()` 与输出），用户复制后即可运行；不得只提供请求代码片段
10. **不适用项（语言差异）**：无构建期包导出（原生 import 即引用）、无 ldconfig 注册（site-packages 已在环境可达路径内）、无 include/src 头文件分层（域 `__init__.py` re-export 即对外接口）

### 生成规则（本节为生成代理的执行指令；其余章节面向开发者阅读）

- **优先复制模板**：若框架仓库（YomkServerPy 仓库）存在 `template/extension/` 目录，优先复制并替换域名/类名占位符（模板实名：`src/yomk/extension/` + `src/yomk/msgs/extension/` + `src/yomk/url/extension/`、服务文件 `ExtensionService.py`、消息文件 `ExtensionMsg.py`、测试 `test/test_extension.py`；替换范围见下方「占位符与替换自检清单（扩展）」）——与模板零漂移且省时；**复制时排除 `__pycache__` 等构建产物**；模板目录不存在（下游工程未携带框架仓库）属正常，按 [examples.md](examples.md) 示例7 逐文件生成
- 完整文件内容参见 [examples.md](examples.md) 示例7
- 按「占位符与替换自检清单（扩展）」替换占位符：域目录名用扩展名蛇形小写，类名/文件名用扩展名 PascalCase
- 所有文件必须完整生成，确保 `python3 build_whl.py --install` 可直接构建安装运行；**验收双轨**（同「验证与质量」）：生成代理环境以同前缀 --install 合并面为准——框架仓库根 `YOMK_PREFIX_PATH=<临时目录> python3 build_whl.py --install` 装框架，扩展仓库 `YOMK_PREFIX_PATH=<同一临时目录> python3 build_whl.py --install` 装扩展，`PYTHONPATH=<临时目录>/lib/pythonX.Y/site-packages python3 test/test_extension.py` 通过（代理环境非交互，框架侧 /etc 持久化自动降级跳过，不装 site-packages、不动系统环境）；完整验收（`python3 build_whl.py --install` 装 yomk 体系 + 新终端验证 `import yomk.<域>`）留给具备安装条件的人类用户

### 占位符与替换自检清单（扩展）

| 占位符 | 出现位置 | 替换为 |
|---|---|---|
| `ExtensionName` | 扩展根目录名、README 标题 | 扩展名（PascalCase） |
| `yomk-extension` | pyproject.toml 项目名 name / description、whl 产物名（PEP 503 小写 + wheel 文件名 `_` 转义）、`pip uninstall` 卸载名 | `yomk-<扩展名>`（kebab，如 `yomk-auth`） |
| `extension` 域名 | 域目录（`src/yomk/extension/`、`src/yomk/msgs/extension/`、`src/yomk/url/extension/`）、import 语句、安装目标路径 | 扩展名蛇形小写 |
| `ExtensionService` / `XxxService` | 服务文件名、类名、服务路由 `/ExtensionService` | `<扩展名>Service`（PascalCase） |
| `ExtensionMsg` / `ExtEchoReq` / `ExtEchoRsp` | 消息文件名、消息类名 | `<扩展名>Msg` / `<业务>Req` / `<业务>Rsp` |
| `EXTENSION_ECHO` / `EXTENSION_VERSION` | URL 常量名（URL 常量池） | `<扩展名全大写>_<端点>` |
| `test_extension` | 测试文件名 `test/test_extension.py` | `test_<扩展名>`（snake_case） |

Python 版无 C++ `ext` 命名空间段占位（消息 `TYPE_NAME` 随模块自动生成，如 `yomk.msgs.extension.ExtEchoReq` 随域名替换自动跟随）；工程占位符清单见任务一。

替换完成后自检（应零命中）：`grep -rn "ExtensionName\|EXTENSION_\|yomk-extension" <扩展目录>/`

### 继续扩展

在已有扩展中添加新功能：

1. **服务类添加功能函数**（`src/yomk/<域>/ExtensionService.py`）：`install_func` + 实现
2. **测试程序添加测试用例**（`test/test_extension.py`，域名替换时文件名同步改名）
3. **README 功能表添加行**

## 服务删除与弱绑定回调

`srv_name(n).remove()` 按名注销并触发该服务 `deinit`，返回 -1 的三种场景：服务不存在 / 名称为空 / 服务器未初始化。**服务删除后成员回调不得再被调用**——框架以弱绑定判活兜底：

- 成员函数注册到**外部子系统**时必须 `self.weak_func(方法)` 弱绑定，共四类场景：

```python
class MyService(YomkService):
    def init(self):
        # 1) 函数池：服务删除后 call() 得 Failed + 契约消息
        fn_pool().fn_name("my_work").fn(self.weak_func(self.my_work)).install()
        # 2) 上下文 checker/monitor：前提是键已存在（先 create 再注册）
        ctx().key("k").value(String("v")).create()
        ctx().key("k").checker_fn(self.weak_func(self.my_check, discard="check")).apply()
        ctx().key("k").monitor_fn(self.weak_func(self.my_monitor, discard="none")).apply()
        # 3) 事件循环处理函数
        event_loop().loop("L").handle_fn(self.weak_func(self.on_event)).start()
        # 4) 异步响应回调（框架不自动弱绑定）
        server().url("/OtherService/func").async_cb(self.weak_func(self.on_resp)).request()
        return 0
```

- `weak_func(func, discard=None)` 声明失效丢弃形态；三形态契约值、槽位自动填充缺省与注册期 diag_error 规则详见 [reference.md](reference.md)「weak_func 与 discard 三形态」节（本节保留用法与四类场景示例）。
- **双层判活**：包装层查服务注销标志，调用层查服务表命中；服务删除即刻失效。
- `install_func("/x", self.method)` 注册到**本服务**函数表已自动弱绑定，无需手动处理。
- 覆写 `deinit()` 主动停止**非弱绑定路径**的残留引用（如自持线程、外部订阅句柄）并注销外部子系统登记。
- 异步回调生命周期：`.async_cb(cb)` 的 `cb` 送达时服务可能已删除，故成员方法回调必须走 `weak_func`；普通 lambda 须自包含数据、不引用服务 `self`。

## 优雅关闭（shutdown）

`server().shutdown()` 关闭服务器：**幂等**，假定主线程调用；排空序列步骤细节（拒新 → 排空/join 异步请求池 → 清空服务表逐个 `deinit` → 在途请求安全执行完毕后服务才释放）见 [reference.md](reference.md) server() 域「shutdown 排空序列」。

- **deinit 的四个触发时机**：`srv_name(n).remove()` 删除单个服务；`shutdown()` 关闭全部服务；同名服务被 `add()` 热替换（旧服务先置位注销标志并 deinit，新服务随后 init）；进程退出 atexit 兜底（忘记 shutdown 时）。
- **关闭后不支持二次 init**：init 进程内幂等由 once 标志把关，`shutdown()` 之后再次 `init()` 不会重建服务器，全部入口回到未初始化守卫态（终结动作 `Invalid`/`-1`、异步丢弃并记诊断、类型化读回退默认值；守卫消息 `"YomkServer is not initialized"`）。
- **`shutdown()` 置空单例**：门面在 `shutdown()` 时置空单例，`instance()` 返回 `None`，不保留已关闭实例快照。
- `version()` / `instance()` / `shutdown()` 免初始化安全。

## 编程规范

### 消息包

- 消息类必须继承 `YomkMsg`（`from yomk.msgs import YomkMsg`），集中定义在工程 `interfaces/ProjectMsg.py`；`TYPE_NAME` 自动生成、禁止手写（类体定义直接 `TypeError`），生成后只读（类与实例上赋值/删除均 `AttributeError`）
- 发送侧载荷任意：`server().url(u).msg()` / `self.request()` / `fn_pool().msg()` / `event_loop().msg()` / `EventOpts(...)` 直传任意对象、框架不校验；需要强类型时在接收端 `unpack` 判假或 `require_msg_instance` 守卫，不需要则按原生对象使用
- `ctx().value()` / `with_default()` 例外：ctx 是强类型 K-V 存储，值须具体消息实例或 `None`，裸值当场 `TypeError`
- 端点声明第三参传 `Xxx.TYPE_NAME`；端点体内 `r = unpack(msg, Xxx)` 守卫，判假返 `Response(Failed, r.error)`；字段经 `r.msg.value` / `r.msg.items` 访问
- 返回值通过 `Response.data` 携带；完整规则见 [YomkMsg.md](YomkMsg.md)

### 设计原则

1. 每个 Service 只负责单一业务域
2. 服务间通过 `server().url(u).msg(msg).request()` 通信，不直接引用
3. 共享状态用 YomkContext，耗时操作用 EventLoop，公共函数用 FunctionPool
4. 消息定义集中 `interfaces/ProjectMsg.py`，URL/描述常量集中 `interfaces/ConfigServiceUrl.py`，服务实现放 `services/`
5. 配置路径通过上下文传递，不用构造参数
6. **注册到外部子系统（函数池 / 事件循环 / 上下文 checker·monitor / 异步响应回调）的服务成员函数必须 `self.weak_func(...)`**——服务删除或 shutdown 后回调自动失效，不得访问已注销服务的 `self`
7. **状态码口径**：成功 `Succeeded`；存在性未命中（服务/键/函数/循环不存在）用 `Failed` 归 not-found；入参非法用 `Invalid`——三态口径全框架一致，not-found 不得归 Invalid

### 日志

- 业务体内日志用发射链：`log().tag(tag).info(*args)`（六级别 `debug/info/warn/error/trace/fatal`，级别枚举 `LogOpts.eTrace=0..eFatal=5`），位置前缀 `[行号]` 自动注入调用处
- 无独立 tag 需求时省略 `.tag()`（缺省日志器名 `"main"`；tag 即日志器名，首次使用惰性创建）
- 文件日志先注册再发射：`log_mgr().dir(d).file(name).create()` → `log().to_file(name).tag(tag).info(*args)`（`to_file` 未知名 `Failed`、不惰性创建）
- 输出行格式：`[YYYY-MM-DD HH:MM:SS.mmm] [INFO ] [tag] [行号] 内容`
- 叙事横幅/演示输出走 `print`，不占日志通道
- 详细语义（两级门控、代理、内省归因）见框架仓库根 [docs/YomkLogger.md](../../docs/YomkLogger.md)

## 验证与质量

工程/扩展生成或修改后按下述口径自证。**验收双轨**：生成代理环境（非交互、不装 site-packages）以代理轨道通过为准；完整验收（交互观察日志、回车退出、当前环境安装）留给具备安装与交互条件的人类用户。

1. **运行验证（代理轨道）**：工程目录 `python3 check_yomk_server.py`（环境/依赖就绪）→ `python3 main.py`（stdin 可为 /dev/null——`input()` 遇 EOF 走优雅关闭自动退出），启动日志（install func / started successfully / config name 等）输出正常、无未捕获异常；扩展以 --target 合并面方式运行 `test/test_extension.py` 通过（方式见任务三「生成规则」）
2. **测试约定**：工程 `test/` 内为独立可执行脚本，逐用例输出 `[PASS]/[FAIL]` 与 `Test Summary`，存在失败时退出码为 1；驱动侧 `print`，服务体内走日志通道
3. **框架全量回归**（改动框架源码后，框架仓库内轨道）：框架仓库根 `python3 build_whl.py --install` 一键构建安装 → `./test/run_tests.py` 全量用例全绿 → `./test/run_examples.py` 六示例冒烟全过（29/29 + 6/6 为验收口径）
4. **静态检查**（改动框架源码后）：框架仓库根 `python3 test/run_static_checks.py`——ruff（E4/E7/E9/F 规则集，零告警）+ mypy（零告警）双门禁，输出 `[PASS]` 与日志目录

## 详细参考

- 完整工程代码与逐场景示例：[examples.md](examples.md)（顶部目录：示例0 工程模板 / 示例1 添加服务 / 示例2 Context / 示例3 EventLoop / 示例4 FunctionPool / 示例5 内省 / 示例6 Logger / 示例7 扩展库；各示例附「运行输出」实测块，可对照核验链式调用的实际行为）
- 六模块七入口链式 API 速查（签名/返回值/失败契约/并发语义；术语口径见 reference.md 开头「术语口径」节）：[reference.md](reference.md)
- 语义文档（契约实串与注意事项权威源，框架仓库根 `docs/`）：[YomkServer](../../docs/YomkServer.md)、[YomkMsg](../../docs/YomkMsg.md)、[YomkLogger](../../docs/YomkLogger.md)、[YomkContext](../../docs/YomkContext.md)、[YomkEventLoop](../../docs/YomkEventLoop.md)、[YomkFunctionPool](../../docs/YomkFunctionPool.md)、[YomkServerInfo](../../docs/YomkServerInfo.md)
- 可运行示例程序（框架仓库 `examples/`）：`ExampleYomk{Service,Context,EventLoop,FunctionPool,Logger,ServerInfo}.py`（分步覆盖各模块全部 API），配套运行输出样例见 [examples.md](examples.md) 各示例的「运行输出」块
