#pragma once
#include <string_view>

// /ExtensionService/* 扩展服务 URL 常量：与 SDK 内置模块同风格（参考 yomk/fn_pool/YomkFunctionPoolUrl.h），
// inline constexpr std::string_view 编译期常量，请求链全程 string_view 透传，调用路径零堆分配。
// yomk::url::ext 为扩展子命名空间：扩展的 url 常量落各自子命名空间，不占 yomk::url 根；
// 常量名一律 k 前缀 + PascalCase：域已由命名空间表达，不再自我前缀（kVersion 而非 kExtVersion）；
// 语义描述常量取同名 + Desc（kVersionDesc）。规范见 docs/yomk命名原则.md §1.4 / §5。
namespace yomk::url::ext
{
// /ExtensionService/*（语义描述与 URL 常量集中置放：URL 集中在前、Desc 集中在后，按序一一对应）
inline constexpr std::string_view kVersion = "/ExtensionService/version";
inline constexpr std::string_view kEcho = "/ExtensionService/echo";

// 语义描述常量：与上方 URL 常量按序一一对应（installFunc 第四参引用；格式惯例见 docs/YomkServer.md「内省描述惯例」）
inline constexpr const char* kVersionDesc = R"(
# Overview
返回扩展版本号，用于确认当前加载的扩展构建版本。

# Inputs
无（不带请求包）。

# Outputs
data 为 String 包（"extension v<版本号>"，版本号由编译期 EXTENSION_VERSION 注入），msg "ok"。

# Behavior
同步纯读，不修改任何状态；幂等。

# Notes
无失败分支。
)";

inline constexpr const char* kEchoDesc = R"(
# Overview
原样回显请求文本，用于演示扩展的带包请求往返（自定义消息收发与解包校验）。

# Inputs
data 为 ExtEchoReq 包（d.text 为待回显文本）。

# Outputs
成功：data 为 ExtEchoRsp 包（d.text 与请求一致），msg "ok"；
失败：data 为空，msg 为解包失败原因（"msg is not yomk::msgs::ext::ExtEchoReq, got '<实际类型>'"）。

# Behavior
同步纯读，不修改任何状态；对合法 ExtEchoReq 幂等。

# Notes
分发期不校验消息类型，错型/空包由本函数 unpack 判空兜错回 Failed。
)";
}  // namespace yomk::url::ext
