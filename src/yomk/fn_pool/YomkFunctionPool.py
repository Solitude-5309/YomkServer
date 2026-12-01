from readerwriterlock import rwlock

from yomk._diag import warn as diag_warn
from yomk.msgs.fn_pool import FunctionCaller, FunctionEntryInfo, FunctionEntryInfoList, FunctionOpts
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.std_msg import String, StringArray
from yomk.msgs.YomkMsg import unpack
from yomk.server import YomkService
from yomk.url.fn_pool import (
    FP_ALL_DESC,
    FP_CALL_DESC,
    FP_ENTRY_INFO_DESC,
    FP_NAMES_DESC,
    FP_REGISTER_DESC,
    FP_UNREGISTER_DESC,
)


class YomkFunctionPool(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/YomkFunctionPool")
        self._functions = {}     # {name: FunctionOpts}（func+msg_name 同存）
        self._functions_mutex = rwlock.RWLockFair()

    def init(self):
        # URL 装配顺序：/install /uninstall /call /names /entry_info /all
        self.install_func("/install", self.installFunction, FunctionOpts.TYPE_NAME,
                          FP_REGISTER_DESC)
        self.install_func("/uninstall", self.uninstallFunction, String.TYPE_NAME,
                          FP_UNREGISTER_DESC)
        self.install_func("/call", self.callFunction, FunctionCaller.TYPE_NAME,
                          FP_CALL_DESC)
        # 调试内省接口，端点挂在本服务 functions 表
        self.install_func("/names", self.funcNames, "", FP_NAMES_DESC)
        self.install_func("/entry_info", self.entryInfo,
                          String.TYPE_NAME, FP_ENTRY_INFO_DESC)
        self.install_func("/all", self.listAll, "", FP_ALL_DESC)

    def installFunction(self, function):
        # 端点载荷形参一律不带类型注解：Cython 会把注解编译为边界 TypeError，
        # 使下方运行时守卫失效（pyi 同理标注 Any）
        r = unpack(function, FunctionOpts)
        if not r:
            return Response(ResStatus.Failed, r.error)

        # 合一校验：空名或空函数体均视为参数无效；
        # Failed 为 not-found/业务拒绝框架惯例，Invalid 仅用于参数无效
        if not r.msg.name or not r.msg.func:
            return Response(ResStatus.Invalid, "funcName or func is empty")

        with self._functions_mutex.gen_wlock():
            if r.msg.name in self._functions:
                # 重复名=热替换语义：整对象替换覆盖 func、msg_name、description
                # 三字段（未在替换对象上声明的元数据即被清除）；WARN 可见 + 同串
                # Response.msg，误覆盖默认不静默。
                msg = ("function '" + r.msg.name +
                       "' already exists, hot-swap to current function")
                diag_warn(msg)
                self._functions[r.msg.name] = r.msg
                return Response(ResStatus.Succeeded, msg)
            self._functions[r.msg.name] = r.msg

        return Response(ResStatus.Succeeded, "install function success")

    def uninstallFunction(self, func_name):
        # 注销已注册函数：参数无效 Invalid、
        # 未注册 Failed（not-found 框架惯例；Invalid 仅用于参数无效）
        r = unpack(func_name, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        func_name = r.msg.value
        if not func_name:
            return Response(ResStatus.Invalid, "funcName is empty")

        with self._functions_mutex.gen_wlock():
            if func_name not in self._functions:
                # 名字有效但未注册：ResStatus.Failed（与 entry_info/Context/EventLoop 的
                # not-found 惯例一致；ResStatus.Invalid 仅用于参数无效）
                return Response(
                    ResStatus.Failed,
                    "function '" + func_name + "' is not registered")
            del self._functions[func_name]

        return Response(ResStatus.Succeeded, "uninstall function success")

    def callFunction(self, call_func):
        r = unpack(call_func, FunctionCaller)
        if not r:
            return Response(ResStatus.Failed, r.error)

        if not r.msg.name:
            return Response(ResStatus.Invalid, "funcName is empty")

        with self._functions_mutex.gen_rlock():
            entry = self._functions.get(r.msg.name)
            if entry is None:
                # 未注册同 uninstall：ResStatus.Failed（not-found 框架惯例）
                return Response(
                    ResStatus.Failed,
                    "function '" + r.msg.name + "' is not registered")
            func = entry.func

        return func(r.msg.msg)

    def funcNames(self, msg):
        # 内省：列出全部注册函数名（读锁内 sorted，字典序）
        with self._functions_mutex.gen_rlock():
            names = sorted(self._functions)
        return Response(ResStatus.Succeeded, "ok", StringArray(names))

    def entryInfo(self, func_name):
        # 内省：单个函数元信息查询，命中返回结构化 FunctionEntryInfo 包（msg 恒 "ok"，数据走 data）
        r = unpack(func_name, String)
        if not r:
            return Response(ResStatus.Failed, r.error)
        func_name = r.msg.value
        if not func_name:
            return Response(ResStatus.Invalid, "funcName is empty")

        with self._functions_mutex.gen_rlock():
            entry = self._functions.get(func_name)
            if entry is None:
                return Response(
                    ResStatus.Failed,
                    "function '" + func_name + "' is not registered")
            # 命中：结构化包恒挂，明确字段承载全部返回数据（msg 恒 "ok"，数据走 data）
            info = FunctionEntryInfo(
                func_name, entry.msg_name, entry.description)

        return Response(ResStatus.Succeeded, "ok", info)

    def listAll(self, msg):
        # 内省：全量函数元信息，读锁内构造结构化快照列表
        # （msg 恒 "ok"，数据走 data；函数总数由列表长度承载）
        with self._functions_mutex.gen_rlock():
            infos = [FunctionEntryInfo(name, entry.msg_name, entry.description)
                     for name, entry in sorted(self._functions.items())]
        return Response(ResStatus.Succeeded, "ok", FunctionEntryInfoList(infos))
