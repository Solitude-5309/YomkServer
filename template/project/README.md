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

## Windows 运行

```powershell
python check_yomk_server.py   # 同 Linux（命令名换为 python；脚本输出的启动命令已按当前平台给出）
python main.py
```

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
