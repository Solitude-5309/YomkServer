#pragma once

#include "yomk/fn_pool/YomkFunctionPoolPayload.h"
#include "yomk/msg/YomkStdMsg.h"

// FunctionPool 模块消息包(成员名均为 d).
YOMK_DEFINE_MSG(yomk::payload::FunctionOpts, FunctionOpts, d);
YOMK_DEFINE_MSG(yomk::payload::FunctionCaller, FunctionCaller, d);
