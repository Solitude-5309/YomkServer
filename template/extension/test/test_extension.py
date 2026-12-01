#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
test_extension.py —— 第三方扩展示例的运行级验证（六用例）

流程：框架 init（内置 5 服务）→ 显式注册扩展运行时服务
（server().srv(ExtensionService).create()，无隐式发现）→
1. 裸 URL 同步无包请求 version（标准消息 String 回包）
2. extension().version() 链式域入口等价性
3. extension().echo(ExtEchoReq("hello")) 链式带参终结正常路径
4. extension().echo(ExtEchoReq("世界")) 中文往返
5. 裸 URL 异步 async_cb(cb).msg(...).request()（回调内判 PASS）
6. 失败路径：错型 String / 裸值直传 → Failed + unpack 生成文案
退出码 0 = 通过。
"""

import sys
import time

from yomk.server import __version__, server
from yomk.msgs import String
from yomk.msgs.server import ResStatus
from yomk.msgs.extension import ExtEchoReq, ExtEchoRsp
from yomk.extension import ExtensionService, extension, __version__ as extension_version
from yomk.url.extension import EXTENSION_ECHO, EXTENSION_VERSION   # URL 常量池（并入框架 yomk.url 命名空间段）
from yomk.log import log


def main():
    server().async_thread(1).init()
    try:
        log().tag("test_extension").info(f"version: framework={__version__} extension={extension_version}")
        # 第三方运行时服务：显式注册（框架不做隐式发现）
        ret = server().srv(ExtensionService).create()
        assert ret == 0, f"srv(ExtensionService).create() == {ret}"

        # 用例 1：裸 URL 无包同步请求（标准消息 String 回包形态）
        resp = server().url(EXTENSION_VERSION).request()
        assert resp.status == ResStatus.Succeeded, (resp.status, resp.msg)
        assert isinstance(resp.data, String) \
            and resp.data.value == f"extension v{extension_version}", resp.data

        # 用例 2：链式域入口等价性（对齐 C++ yomk::ext().version()）
        ver = extension().version()
        assert ver.status == ResStatus.Succeeded, (ver.status, ver.msg)
        assert ver.data.value == f"extension v{extension_version}", ver
        log().tag("test_extension").info("extension version OK:", ver.data.value)

        # 用例 3：链式带参终结正常路径（带包请求 + 自定义类型回包）
        echo = extension().echo(ExtEchoReq("hello"))
        assert echo.status == ResStatus.Succeeded, (echo.status, echo.msg)
        assert isinstance(echo.data, ExtEchoRsp) and echo.data.text == "hello", echo.data

        # 用例 4：中文往返（编解码无编码假设）
        cn = extension().echo(ExtEchoReq("世界"))
        assert cn.status == ResStatus.Succeeded and cn.data.text == "世界", cn.data
        log().tag("test_extension").info("extension echo OK:", echo.data.text, cn.data.text)

        # 用例 5：异步请求要素（客户端侧演示，回调内判 PASS）
        done = []

        def on_async(resp):
            done.append(resp)

        server().url(EXTENSION_ECHO).async_cb(on_async).msg(ExtEchoReq("async")).request()
        deadline = time.time() + 5
        while not done and time.time() < deadline:
            time.sleep(0.01)
        assert done, "async echo callback not invoked within 5s"
        aresp = done[0]
        assert aresp.status == ResStatus.Succeeded \
            and aresp.data.text == "async", aresp
        log().tag("test_extension").info("extension async OK:", aresp.data.text)

        # 用例 6a：错型请求（标准消息 String 直发 echo）→ Failed + TYPE_NAME 双侧文案
        bad = server().url(EXTENSION_ECHO).msg(String("wrong type")).request()
        assert bad.status == ResStatus.Failed, (bad.status, bad.msg)
        assert bad.msg == ("msg is not yomk.msgs.extension.ExtEchoReq, "
                           "got 'yomk.msgs.String'"), bad.msg

        # 用例 6b：裸值直传（发送侧载荷放行）→ 端点判假返回 Failed + 宿主类名文案
        bad_raw = server().url(EXTENSION_ECHO).msg("wrong type").request()
        assert bad_raw.status == ResStatus.Failed, (bad_raw.status, bad_raw.msg)
        assert bad_raw.msg == ("msg is not yomk.msgs.extension.ExtEchoReq, "
                               "got 'str'"), bad_raw.msg

        log().tag("test_extension").info("all 6 cases PASS")
        return 0
    finally:
        server().shutdown()


if __name__ == "__main__":
    sys.exit(main())
