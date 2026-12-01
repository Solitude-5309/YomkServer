#pragma once
#include <string_view>

// /YomkEventLoop/* 内置服务 URL 常量:inline constexpr std::string_view 编译期常量,
// 请求链全程 string_view 透传,调用路径零堆分配.
// 常量名 = k + 域前缀驼峰 + 端点驼峰（kLoopStart）；语义描述常量同名 + Desc（kLoopStartDesc）。规范见 docs/yomk命名原则.md
// yomk::url 为开放命名空间:用户自定义服务的 url 常量可按同风格直接追加.
namespace yomk::url
{
// /YomkEventLoop/*
inline constexpr std::string_view kLoopStart = "/YomkEventLoop/start";
inline constexpr std::string_view kLoopStop = "/YomkEventLoop/stop";
inline constexpr std::string_view kLoopPost = "/YomkEventLoop/post";
inline constexpr std::string_view kLoopPostWait = "/YomkEventLoop/post_wait";
inline constexpr std::string_view kLoopDestroy = "/YomkEventLoop/destroy";
inline constexpr std::string_view kLoopLoops = "/YomkEventLoop/loops";
inline constexpr std::string_view kLoopEntryInfo = "/YomkEventLoop/entry_info";
inline constexpr std::string_view kLoopAll = "/YomkEventLoop/all";

// 语义描述常量：与上方 URL 常量按序一一对应（installFunc 第四参引用；格式惯例见 docs/YomkServer.md「内省描述惯例」）
inline constexpr const char* kLoopStartDesc = R"(
# Overview
创建事件循环并启动专用消费线程；同名循环已存在则复用既有实例并再次触发启动。

# Inputs
EventLoopOpts 包：loopName 循环名；defaultHandleFunc 默认处理函数（事件未携带 handleFunc 时使用）；msgName 期望消息类型名（仅内省元数据，可空）。

# Outputs
data 无负载，msg "event loop start success"。

# Behavior
同步执行：新名创建实例、绑定默认处理函数、启动 worker 线程并登记；同名复用既有实例并 start；已在运行则幂等早退。

# Notes
循环名不做非空校验（空名会创建空名循环）；同名复用时本次携带的 defaultHandleFunc/msgName 不生效；请求消息非 EventLoopOpts → Failed。
)";
inline constexpr const char* kLoopStopDesc = R"(
# Overview
停止事件循环的消费线程，实例与其事件队列保留。

# Inputs
String 包，d 为循环名。

# Outputs
data 无负载，msg "event loop stop success"。

# Behavior
同步执行并等待 worker join；未运行时直接返回成功（幂等）；队列不清空——未执行事件保留，再次 start 续跑。

# Notes
循环不存在 → Failed；停机期间 /post 与 /post_wait 均被拒（Failed）；请求消息非 String → Failed。
)";
inline constexpr const char* kLoopPostDesc = R"(
# Overview
向事件循环投递事件：FIFO 入队后立即返回，由消费线程异步执行。

# Inputs
EventOpts 包：loopName 目标循环；msg 事件负载；handleFunc 处理函数（空则用循环默认处理函数）；tag 标签（内省采样用）；onDoneFunc 可选完成回调（空 = 丢弃执行结果）。

# Outputs
data 无负载，msg "event loop post success"。

# Behavior
异步非阻塞：入队即返回；事件由 worker 线程按 FIFO 顺序执行，每次投递各执行一次（非幂等）；onDoneFunc 非空时在 worker 线程回调一次。

# Notes
循环不存在或未运行 → Failed（未入队）；执行结果不回传，需要结果请用 /post_wait 或 onDoneFunc；onDoneFunc 回调内禁止阻塞、禁止同步等待同一循环（会自锁），回调异常由框架捕获记日志，捕获对象生命周期须覆盖回调执行（成员函数用 weakFunc 弱绑定），事件被丢弃时回调同样收到 Failed；请求消息非 EventOpts → Failed。
)";
inline constexpr const char* kLoopPostWaitDesc = R"(
# Overview
投递事件并阻塞调用线程，直到该事件在消费线程执行完毕。

# Inputs
EventOpts 包：loopName 目标循环；msg 事件负载；handleFunc 处理函数（空则用循环默认处理函数）；tag 标签；onDoneFunc 不参与本端点（同步结果经返回值回传，builder 层与 .on_done() 同用直接返回 Invalid）。

# Outputs
status/msg/data 即处理函数的执行结果（原样透传）；受理失败时为端点自身文案（循环不存在/未运行）。

# Behavior
同步阻塞：入队后等待执行完成；在目标 worker 线程内调用会被识别为自锁，改为就地执行该事件并 ERROR 留痕；非幂等。

# Notes
循环不存在或未运行 → Failed（未入队未执行）；循环被 /destroy 丢弃事件时等待者收到 Failed（"event loop destroyed, pending event discarded"）；请求消息非 EventOpts → Failed。
)";
inline constexpr const char* kLoopDestroyDesc = R"(
# Overview
销毁事件循环：停止 worker、清空未执行队列并释放实例（不可重启）。

# Inputs
String 包，d 为循环名。

# Outputs
data 无负载，msg "event loop destroy success"。

# Behavior
同步执行：先 stop 并 join worker，再清空队列；被丢弃事件以 Failed 终结各自的完成回调（释放 /post_wait 等待者与 onDoneFunc 回调）。

# Notes
循环不存在 → Failed；销毁后同名需重新 /start 创建新实例；请求消息非 String → Failed。
)";
inline constexpr const char* kLoopLoopsDesc = R"(
# Overview
返回全部事件循环名清单。

# Inputs
无（不带请求包）。

# Outputs
data 为 StringArray 包（map 字典序），msg "ok"。

# Behavior
同步快照读取，持循环表读锁拷贝；幂等。

# Notes
未登记过的循环不出现在清单中（stop 后仍保留）。
)";
inline constexpr const char* kLoopEntryInfoDesc = R"(
# Overview
查询单个事件循环的内省快照：运行态、积压数、默认处理函数元信息与队列头 tag 采样。

# Inputs
EventLoopLocator 包：loopName 循环名（按字面量精确匹配，不做切分）；tagCount 队列头采样条数（缺省 3）。

# Outputs
data 为 EventLoopEntryInfo 包（loopName/running/pendingCount/hasDefaultHandleFunc/msgName/nextTags），msg "ok"。

# Behavior
同步快照读取，持队列锁拷贝后逐项填充；幂等。

# Notes
tagCount 为 0 时 nextTags 为空；采样存 tag 原值（空串保留）；循环不存在 → Failed；请求消息非 EventLoopLocator → Failed。
)";
inline constexpr const char* kLoopAllDesc = R"(
# Overview
全量事件循环内省快照。

# Inputs
无（不带请求包）。

# Outputs
data 为 EventLoopEntryInfoList 包，msg "ok"。

# Behavior
同步执行：锁内拷贝循环指针，锁外逐循环取快照（每个固定采样队列头 3 条 tag）；幂等。

# Notes
采样条数固定 3，需自定义请用 /entry_info 的 tagCount；跨循环快照非原子一致；无循环时返回空表。
)";
}  // namespace yomk::url
