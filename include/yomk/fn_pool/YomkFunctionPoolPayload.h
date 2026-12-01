#pragma once
#include <string>

#include "yomk/server/YomkServerPayload.h"

namespace yomk::payload
{

/** @brief Function registration payload (function name + implementation + metadata) */
// @zh: 功能函数注册载荷（函数名 + 实现 + 元数据）
struct FunctionOpts
{
    std::string funcName;
    YomkServiceFunc func;
    std::string msgName;
    std::string description;
};

/** @brief Function call payload (function name + read-only message) */
// @zh: 功能函数调用载荷（函数名 + 只读消息包）
struct FunctionCaller
{
    std::string funcName;
    YomkConstMsgPtr msg;
};

}  // namespace yomk::payload
