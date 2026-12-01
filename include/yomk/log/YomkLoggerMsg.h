#pragma once

#include "yomk/log/YomkLoggerPayload.h"
#include "yomk/msg/YomkStdMsg.h"

// Logger 模块消息包(成员名均为 d).
YOMK_DEFINE_MSG(yomk::payload::LogFileOpts, LogFileOpts, d);
YOMK_DEFINE_MSG(yomk::payload::LogOpts, LogOpts, d);
YOMK_DEFINE_MSG(yomk::payload::ConsoleLogProxy, ConsoleLogProxy, d);
YOMK_DEFINE_MSG(yomk::payload::FileLogProxy, FileLogProxy, d);
YOMK_DEFINE_MSG(yomk::payload::LoggerLocator, LoggerLocator, d);
YOMK_DEFINE_MSG(yomk::payload::LoggerEntryInfo, LoggerEntryInfo, d);
// Logger 控制台全局主闸态(log_mgr().console()/file().status() 返回数据:六级别主闸开关 + proxy)
YOMK_DEFINE_MSG(yomk::payload::LoggerStatus, LoggerStatus, d);
// Logger 全量内省(log_mgr().all() 返回数据;元素为单查同款 LoggerEntryInfo,每条内嵌 LoggerStatus 状态段)
YOMK_DEFINE_MSG(std::vector<yomk::payload::LoggerEntryInfo>, LoggerEntryInfoList, d);
