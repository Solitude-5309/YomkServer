#pragma once
#include <string>

#include "yomk/server/YomkServerPayload.h"

// Extension 扩展专属载荷（namespace yomk::payload::ext，扩展专属子命名空间，不占 yomk::payload 根）。
// 扩展业务的数据结构在此定义，形态参考 yomk/fn_pool/YomkFunctionPoolPayload.h：
// 模板自带 echo 业务的一对请求/应答载荷，均被 ExtensionService 实际使用；新增业务在此按同形式追加。
//
namespace yomk::payload::ext
{
struct ExtEchoReq
{
    std::string text;
};

struct ExtEchoRsp
{
    std::string text;
};
}  // namespace yomk::payload::ext
