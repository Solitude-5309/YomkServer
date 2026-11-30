#pragma once
#include <yomk/msg/YomkMsg.h>
#include "ProjectPayload.h"

YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::ConfigKey, ConfigKey, d);
// 访问: ptr->d.key
YOMK_DEFINE_MSG_NS(prj, yomk::payload::prj::ConfigKeyValue, ConfigKeyValue, d);
// 访问: ptr->d.key, ptr->d.value