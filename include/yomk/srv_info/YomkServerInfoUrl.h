#pragma once
#include <string_view>

// /YomkServerInfo/* 内置服务 URL 常量:inline constexpr std::string_view 编译期常量,
// 请求链全程 string_view 透传,调用路径零堆分配.
// 常量名 = k + 域前缀驼峰 + 端点驼峰（kSrvServices）；语义描述常量同名 + Desc（kSrvServicesDesc）。规范见 docs/yomk命名原则.md
// yomk::url 为开放命名空间:用户自定义服务的 url 常量可按同风格直接追加.
namespace yomk::url
{
// /YomkServerInfo/*
inline constexpr std::string_view kSrvServices = "/YomkServerInfo/services";
inline constexpr std::string_view kSrvFunctions = "/YomkServerInfo/functions";
inline constexpr std::string_view kSrvEntryInfo = "/YomkServerInfo/entry_info";
inline constexpr std::string_view kSrvAll = "/YomkServerInfo/all";

// 语义描述常量：与上方 URL 常量按序一一对应（installFunc 第四参引用；格式惯例见 docs/YomkServer.md「内省描述惯例」）
inline constexpr const char* kSrvServicesDesc = R"(
# Overview
返回全部已注册服务名清单（含框架内置服务）。

# Inputs
无（不带请求包）。

# Outputs
data 为 StringArray 包（map 字典序），msg "ok"。

# Behavior
同步快照读取，持服务表读锁拷贝；幂等。

# Notes
server 已销毁（弱引用失效）→ Failed "server has been destroyed"。
)";
inline constexpr const char* kSrvFunctionsDesc = R"(
# Overview
查询指定服务的函数元信息清单。

# Inputs
String 包，d 为服务名（须与安装时的 name() 一致，含前导 "/"）。

# Outputs
data 为 FunctionEntryInfoList 包（funcName 为带 "/" 前缀的函数 url 段），msg "ok"。

# Behavior
同步快照读取，先定位服务再取该服务函数表；幂等。

# Notes
Invalid=服务名为空；服务不存在时按现状契约返回 Succeeded + 空表（不归因失败）；server 已销毁 → Failed；请求消息非 String → Failed。
)";
inline constexpr const char* kSrvEntryInfoDesc = R"(
# Overview
按完整函数 url 查询单函数元信息，不启动服务即可确认某端点期望的消息类型。

# Inputs
String 包，d 为 "/服务名/函数名" 形式的完整 url（须以 / 开头且含第二段）。

# Outputs
data 为 FunctionEntryInfo 包（msgName 恒等于安装时声明的期望消息类型名），msg "ok"。

# Behavior
同步执行：按第一个 / 切出服务名与函数名后精确查找；幂等。

# Notes
url 为空/无 / 前缀/无第二段 → Failed（msg 带具体原因）；服务或函数不存在 → Failed；server 已销毁 → Failed。
)";
inline constexpr const char* kSrvAllDesc = R"(
# Overview
全拓扑快照：服务 → 函数元信息的两层结构。

# Inputs
无（不带请求包）。

# Outputs
data 为 ServiceInfoList 包（每项 serviceName + funcs），msg "ok"。

# Behavior
同步执行：先取服务名表，再逐服务取函数元信息；幂等。

# Notes
服务名与 funcs 均按 map 字典序；跨服务快照非原子一致；server 已销毁 → Failed。
)";
}  // namespace yomk::url
