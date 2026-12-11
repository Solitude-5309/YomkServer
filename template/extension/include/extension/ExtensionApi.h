#pragma once
#include "ExtensionMsg.h"
#include "ExtensionPayload.h"
#include "ExtensionUrl.h"
#include "yomk/server/YomkServerApi.h"

// Extension 模块 API 头（四件套之 Api，与 SDK 各 Yomk{Module}Api.h 同一链式域入口设计）。
// 设计约定：
// 1. Api 头是模块自己的 API，只写本模块业务的终结方法（模板为 version() 与 echo(req)），
//    不重复封装通用请求链（url/msg/request 归 yomk::server()）；
// 2. 也可以完全不写 API 方法，但须在本文件注释写清统一调用方式及 url 的功能作用，
//    如：yomk::server().url(yomk::url::ext::kVersion).request() —— version 即 /ExtensionService/version 版本查询；
//    yomk::server().url(yomk::url::ext::kEcho).msg(<msg>).request() —— echo 即 /ExtensionService/echo 回显；
// 3. 请求一律优先使用统一请求接口 yomk::server().url(<url>).msg(<msg>).request()，
//    扩展终结方法只是其上的薄封装（如 yomk::ext().version()、yomk::ext().echo(req)），屏蔽裸 URL、不另造请求通道。
// Builder 落 yomk::detail::ext 子命名空间，域入口 yomk::ext() 保持不变。
namespace yomk::detail::ext
{
class ExtBuilder
{
public:
    /**
     * @brief Version query terminal call
     * @return Response packet; Invalid if not initialized
     */
    // @zh: 版本查询终结
    // @zh: return Response 应答包; 未初始化返回 Invalid
    yomk::payload::Response version()
    {
        return yomk::server().url(yomk::url::ext::kVersion).request();
    }

    /**
     * @brief Echo terminal call
     * @param req Echo request payload (d.text echoed verbatim)
     * @return Response packet; data is ExtEchoRsp on success, Failed on wrong type or empty message; Invalid if not initialized
     */
    // @zh: 回显终结
    // @zh: param req 回显请求载荷（原样回显 d.text）
    // @zh: return Response 应答包; 成功 data 为 ExtEchoRsp，错型/空包回 Failed; 未初始化返回 Invalid
    yomk::payload::Response echo(const yomk::payload::ext::ExtEchoReq& req)
    {
        return yomk::server().url(yomk::url::ext::kEcho).msg(yomk::msgs::ext::ExtEchoReq::shared(req)).request();
    }
};
}  // namespace yomk::detail::ext

namespace yomk
{
/**
 * @brief Extension domain chained entry
 * @return ExtBuilder (by value, for single-expression chained calls only)
 */
// @zh: Extension 扩展域链式入口
// @zh: return ExtBuilder（按值, 仅用于单表达式链式调用）
inline detail::ext::ExtBuilder ext()
{
    return detail::ext::ExtBuilder{};
}
}  // namespace yomk
