"""Function pool domain chained builder: registration, invocation and introspection.

函数池域链式 Builder：注册、调用与内省。
"""

from yomk.msgs.fn_pool import FunctionCaller, FunctionEntryInfoList, FunctionOpts
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.std_msg import String, StringArray
from yomk.msgs.YomkMsg import unpack
from yomk.server import _facade
from yomk.server.YomkService import _yomk_weak_slot_fill
from yomk.url.fn_pool import (FP_ALL, FP_CALL, FP_ENTRY_INFO, FP_INSTALL,
                              FP_NAMES, FP_UNINSTALL)


class FnPoolBuilder:
    """Function pool domain builder: registration, invocation and introspection.

    函数池域链式 Builder：注册、调用与内省。

    Usage:
        Install:    fn_pool().fn_name(n).fn(f).msg_name(m).description(d).install()
        Uninstall:  fn_pool().fn_name(n).uninstall()
        Call:       fn_pool().fn_name(n).msg(data).call()
        Query:      fn_names() / fn_name(n).info() / all()

        install/uninstall 返回三态 ResStatus；call 阻塞执行并返回 Response；
        内省终结返回 Response，fn_names()/all() 的 data 为裸 list。
    """

    def __init__(self):
        self._name = ""
        self._fn = None
        self._msg_name = ""
        self._description = ""
        self._msg = None

    def fn_name(self, n):
        self._name = n
        return self

    def fn(self, f):
        # 槽期望 Response；缺省按 "response" 填充，显式误配在注册期诊断
        self._fn = _yomk_weak_slot_fill(f, "fn_pool", "response")
        return self

    def msg_name(self, m):
        self._msg_name = m
        return self

    def description(self, d):
        self._description = d
        return self

    def msg(self, data):
        # 载荷任意类型；被调函数自行决定是否 unpack / 守卫
        self._msg = data
        return self

    def install(self):
        """Install the accumulated function; returns a tri-state status.

        注册累积的函数；名称为空或同名已存在时失败，返回三态 ResStatus。
        """
        return _facade.chain_status(_facade.api_request(
            FP_INSTALL,
            FunctionOpts(self._name, self._fn, self._msg_name, self._description)))

    def uninstall(self):
        """Unregister a function by name; returns a tri-state status.

        按名称注销函数；函数不存在时失败，返回三态 ResStatus。
        """
        return _facade.chain_status(
            _facade.api_request(FP_UNINSTALL, String(self._name)))

    def call(self):
        """Call the registered function synchronously.

        阻塞调用已注册函数，返回携带函数返回值的 Response；函数不存在返回 Failed。
        """
        return _facade.api_request(FP_CALL, FunctionCaller(self._name, self._msg))

    def fn_names(self):
        """Return all registered function names as a plain list.

        返回全部已注册函数名（裸 list）；未初始化返回 Invalid，类型不符返回 Failed。
        """
        res = _facade.api_request(FP_NAMES, None)
        if res.status == ResStatus.Succeeded:
            r = unpack(res.data, StringArray)
            if not r:
                return Response(ResStatus.Failed, r.error)
            res.data = r.msg.items
        return res

    def info(self):
        """Return introspection metadata of the target function.

        返回指定函数的内省元信息；函数不存在返回 Failed。
        """
        return _facade.api_request(FP_ENTRY_INFO, String(self._name))

    def all(self):
        """Return introspection metadata of all functions as a plain list.

        返回全部已注册函数的内省元信息（裸 list）；未初始化返回 Invalid，类型不符返回 Failed。
        """
        res = _facade.api_request(FP_ALL, None)
        if res.status == ResStatus.Succeeded:
            r = unpack(res.data, FunctionEntryInfoList)
            if not r:
                return Response(ResStatus.Failed, r.error)
            res.data = r.msg.items
        return res

    def version(self):
        """Return the fn_pool module version string.

        返回 fn_pool 模块版本号。
        """
        from yomk.fn_pool import __version__
        return __version__


def fn_pool():
    """Return the function pool domain chained entry.

    返回函数池域链式入口。
    """
    return FnPoolBuilder()
