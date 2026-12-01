#pragma once

#include "yomk/event_loop/YomkEventLoopPayload.h"
#include "yomk/msg/YomkStdMsg.h"

// EventLoop 模块消息包(成员名均为 d).
YOMK_DEFINE_MSG(yomk::payload::EventOpts, EventOpts, d);
YOMK_DEFINE_MSG(yomk::payload::EventLoopOpts, EventLoopOpts, d);
YOMK_DEFINE_MSG(yomk::payload::EventLoopEntryInfo, EventLoopEntryInfo, d);
YOMK_DEFINE_MSG(yomk::payload::EventLoopLocator, EventLoopLocator, d);
// EventLoopOpts 全量循环内省(yomk::event_loop().all() 返回数据;nextTags 取 3 条与单查缺省一致)
YOMK_DEFINE_MSG(std::vector<yomk::payload::EventLoopEntryInfo>, EventLoopEntryInfoList, d);
