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

模板以最小业务覆盖框架扩展接入的全部核心要素（对齐 main 重设计口径）：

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
from yomk.url.extension import EXTENSION_ECHO                  # 扩展 URL 常量（并入框架 yomk.url 常量池）

server().async_thread(1).init()
server().srv(ExtensionService).create()   # 显式注册后 /ExtensionService/* 才可达

# 版本查询：扩展链式域入口（推荐）与裸 URL 请求等价
server().url("/ExtensionService/version").request()   # data 为 String 包 "extension v0.0.1"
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
