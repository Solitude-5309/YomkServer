# YomkMsg 标准消息形态（agent 必读规则）

权威用户文档：[docs/YomkMsg.md](../../docs/YomkMsg.md)。本页是同一套规则面向 agent 的无歧义浓缩，写代码时**必须**逐条遵守，防止旧口径残留。

## 四条铁律

1. **定义**：消息类必须 `class Xxx(YomkMsg)`（`from yomk.msgs import YomkMsg`）。`TYPE_NAME` 自动生成（最近一级父包 + "." + `__qualname__`，如 `yomk.msgs.ctx.ContextOpts`），随重命名自动跟随，**禁止手写**——类体显式定义 `TYPE_NAME` 直接 `TypeError`（对齐 C++ 只能经 `YOMK_DEFINE_MSG` 生成）；生成后即只读常量，类与实例上赋值/删除均抛 `AttributeError`（对齐 C++ `static constexpr`）。
2. **声明**：`install_func` 第三参一律传 `Xxx.TYPE_NAME`（std 类同规，如 `String.TYPE_NAME`），**禁止手写报文串**（旧写法 `install_func("/x", fn, "Xxx")` 已废弃）。
3. **校验**：端点体内 `r = unpack(msg, Xxx)` → `if not r: return Response(ResStatus.Failed, r.error)`，命中字段取 `r.msg.<field>`。**框架不做分发校验**（责任在端点作者）；失败文案由 `unpack` 内联生成——期望侧为 TYPE_NAME，实际侧体系内对象报自身 TYPE_NAME、体系外对象报宿主类名（如 `"str"`）。
4. **载荷**：发送侧（`server().url().msg()` / `self.request()` / `fn_pool().msg()` / `event_loop().msg()` / `EventOpts(...)`）**不设类型门槛**——任意对象（含 `None`、`dict`/`list`、体系外自定义类）原样直传，框架不做实例校验；**是否需要强类型由接收端自行决定**（`unpack` 判假 / `require_msg_instance` 守卫，或直接按原生对象使用）。**例外**：`ctx().value()` / `with_default()` 是强类型 K-V 存储，值仍须具体消息实例或 `None`（裸值 `TypeError`）。

## 载荷策略（发送侧放行，接收侧自守卫）

Python 是动态类型的，框架**不在发送侧卡类型**；强类型是接收端的需要，不是框架的强制。

| 位置 | 需强类型时 | 不需时 |
|---|---|---|
| 服务端点 `func(msg)` | `r = unpack(msg, Xxx)` → `if not r: return Response(Failed, r.error)`；或 `require_msg_instance(msg, "端点名")` 当场 `TypeError` | 按原生对象使用（`dict` / `str` / 自定义类） |
| 事件处理器 `fn(event)` | `r = unpack(event.msg, Xxx)` | 直接读 `event.msg` |
| 函数池被调函数 `fn(msg)` | `r = unpack(msg, Xxx)` 或 `require_msg_instance` | 直接使用 |
| `ctx().value(v)` / `with_default(d)` | **例外**：ctx 是强类型 K-V 存储，值恒为具体消息实例或 `None` | — |

决策口径：需要跨语言 IDL、`TYPE_NAME` 内省、`unpack` 精确解包、日志可读性 → 用消息类；纯 Python 内部传递 → 直接用原生对象。`YomkMsg` 是**推荐的标准载荷**，不是强制载体。

失败位置：发送侧不校验（任意对象直传）；`require_msg_instance` 失败 → 调用方编程错误当场 `TypeError`；`unpack` 判假 → 运行期业务失败 `Failed/Failed` + `r.error`。

## unpack 语义速查

| 表达式 | 结果 |
|---|---|
| `unpack(String("x"), String)` | 判真：`r.msg` 为原对象（同一实例），`r.error == ""` |
| `unpack(裸str, String)` | 判假（裸标量不是消息），`r.error` 为 `got 'str'` 文案 |
| 子类实例解包为父类 | 判假（子类自动获得不同 TYPE_NAME，精确身份匹配） |
| `unpack(None, String)` | 判假，`r.error` 为 `got 'null'` 文案 |
| `unpack(x, 非消息类 / YomkMsg 基类)` | 抛 `TypeError`（`unpack requires a concrete YomkMsg subclass`） |
| `YomkMsg()` 直接实例化 | 抛 `TypeError`（基类抽象，对齐 C++ 纯虚基类） |
| `isinstance(具体消息实例, YomkMsg)` | `True`（基类抽象后即完备实例判据；`None` 为 `False`） |
| `require_msg_instance(具体消息实例, who)` | 不抛（接收端实例守卫；`None` 由调用方先判 `is not None`） |
| `require_msg_instance(None / 裸值 / 类对象, who)` | 抛 `TypeError`（`"<who> requires a YomkMsg instance, got '<类名>'"`） |
| `require_msg_subclass(具体消息类, who)` | 不抛（`unpack` 与 `msg(cls)` 的 cls 守卫） |
| `require_msg_subclass(基类 / 体系外类 / 非类 / None, who)` | 抛 `TypeError`（`"<who> requires a concrete YomkMsg subclass, got '<类名>'"`） |

## std 类与 List

- 标量 `String/Bool/Int/Float/Bytes`（字段 `value`），数组 `BoolArray/IntArray/FloatArray/StringArray`（字段 `items`），定义于 `yomk.msgs.std_msg`；
- 结构化清单用各域 List msg（`ContextEntryInfoList`、`FunctionEntryInfoList` 等，字段 `items`）；
- 内省端点（`/all` 等）返回 **List msg 实例**（裸链直调时）；链式门面读路径已解包、返回裸 list——两种形态不要混认。

## 实战陷阱（已发生，勿重蹈）

- **别名陷阱**：运行时类与消息类同域同名（EventLoop 双胞胎）时，`install_func`/`unpack` 的 TYPE_NAME 引用必须盯住 import 别名——错绑到运行时类即 init 崩溃。**正解：消息类命名带语义后缀消歧（现名 `EventLoopOpts`），不留别名。**
- 函数内定义的消息类 `__qualname__` 带 `<locals>` 段，如实入 TYPE_NAME；msg 类应定义在模块文件里。

## 写代码自查清单

- [ ] 消息类继承 `YomkMsg`？
- [ ] `install_func` 三参写的是 `Xxx.TYPE_NAME` 而非手写串？
- [ ] 端点体有 `unpack` 结果守卫行（`if not r:` 返 `r.error`，命中取 `r.msg`）？
- [ ] 需要强类型的接收端已落实守卫（`unpack` 判假 / `require_msg_instance`），不需要的已明确按原生对象使用？
- [ ] `ctx().value()` / `with_default()` 的值仍是消息实例或 `None`（无裸值 / 裸 list / 裸 dict）？
- [ ] 标量端点取值用 `r.msg.value`？内省返回用 `r.msg.items`？
- [ ] 断言契约文案时用的是 TYPE_NAME 字面（`"yomk.msgs.xxx"`）而非旧手写串？
