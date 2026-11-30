#pragma once

#include "ExtensionPayload.h"
#include "yomk/msg/YomkMsg.h"

// Extension 扩展专属消息包（成员名均为 d，与 SDK 各 Yomk{Module}Msg.h 同一设计）。
// 消息经 YOMK_DEFINE_MSG_NS 声明：类落 yomk::msgs::ext 子命名空间（不占 yomk::msgs 根），
// kTypeName 为全限定 "yomk::msgs::ext::ExtEchoReq"，命名空间隔离与运行期类型 ID 唯一由同一机制保证。
// 各处声明的期望消息类型名（installFunc 第三参 / unpack 期望类型）一律引用 T::kTypeName，禁止手写消息名字符串。
// 模板自带 echo 业务的一对请求/应答消息（与同名载荷配套，installFunc/unpack/应答构造均在用），
// 新增业务消息在此按同形式追加，参考 yomk/fn_pool/YomkFunctionPoolMsg.h：
//
YOMK_DEFINE_MSG_NS(ext, yomk::payload::ext::ExtEchoReq, ExtEchoReq, d);
YOMK_DEFINE_MSG_NS(ext, yomk::payload::ext::ExtEchoRsp, ExtEchoRsp, d);
