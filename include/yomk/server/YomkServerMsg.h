#pragma once

#include "yomk/msg/YomkStdMsg.h"
#include "yomk/server/YomkServerPayload.h"

// Server 核心域消息包:核心载荷 Response,被服务请求通道共用.
YOMK_DEFINE_MSG(yomk::payload::Response, Response, d);
