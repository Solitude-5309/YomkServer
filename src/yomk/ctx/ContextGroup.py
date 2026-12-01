from concurrent.futures import ThreadPoolExecutor

from readerwriterlock import rwlock

from yomk._diag import error as diag_error
from yomk._diag import warn as diag_warn
from yomk.msgs.ctx import CheckStatus, ContextOpts, ContextEntryInfo
from yomk.msgs.YomkMsg import _type_name_of, unpack


class Monitor:
    # 组内 monitor 存储条目：(回调, 通知形态布尔)，回调与形态正交
    def __init__(self, monitor_func=None, async_monitor=False):
        self.monitor_func = monitor_func
        self.async_monitor = async_monitor


class ContextEntry:
    # ContextOpts 单条目内部结构（ContextGroup 持有），
    # 与消息包 ContextOpts 区分，仅服务内部使用
    def __init__(self, value):
        self.value = value
        self.checker = None    # check_func 或 None（可空）
        self.monitors = []     # [Monitor]


class ContextGroup:
    # ContextOpts 底层实例组：完整承载单组功能（键存储、checker/monitor 门控开关、
    # 自持单线程异步监控池），不继承 YomkService；YomkContext 按组名路由到本实例。
    # 诊断契约：用户误用自愈路径一律 WARN 并携带具体值，同步 monitor 回调异常记
    # ERROR，unpack 失败不在此层记诊断（由服务层负责）。
    def __init__(self, name):
        self._name = name
        self._checker_enabled = False
        self._monitor_enabled = False
        self._contexts = {}     # {key: ContextEntry}（单条目结构）
        self._contexts_mutex = rwlock.RWLockFair()
        # 构造即建监控池：池 shutdown 后不可复用，服务删除后重新注册经新对象新构造自然重建；
        # 固定单线程保事件顺序
        self._monitor_pool = ThreadPoolExecutor(1)

    def name(self):
        return self._name

    @property
    def checker_enabled(self):
        # 组级 checker 总闸读数（内省用；写路径经 enable_checker()/disable_checker()）
        return self._checker_enabled

    @property
    def monitor_enabled(self):
        # 组级 monitor 总闸读数（内省用；写路径经 enable_monitor()/disable_monitor()）
        return self._monitor_enabled

    def stop(self):
        # 排空式停止监控池（拒新 -> 排空 -> join）：返回前存量异步监控任务已全部执行；
        # shutdown 幂等，重复调用安全
        if self._monitor_pool is not None:
            self._monitor_pool.shutdown(wait=True)
            self._monitor_pool = None

    # ---- 明参业务方法：返回码约定见各方法注释，响应构造在 YomkContext 层 ----

    # 返回：0 成功 / 1 key 为空 / 2 value 为空 / 3 key 已存在
    def create(self, key, value):
        if not key:
            diag_warn("key is empty, please check Context.key")
            return 1
        if value is None:
            diag_warn("context create key '" + key +
                      "' failed: value is empty")
            return 2

        # 写时拷入（锁外 clone）：存储持独立快照，调用方后续改写自己句柄不影响
        # 上下文，也不可能绕过 checker/monitor
        staged = value.clone()

        with self._contexts_mutex.gen_wlock():
            if key in self._contexts:
                diag_warn("context key '" + key + "' already exists")
                return 3
            self._contexts[key] = ContextEntry(staged)

        return 0

    # 返回：0 成功 / 1 key 不存在 / 2 key 为空
    def destroy(self, key):
        if not key:
            diag_warn("key is empty, please check key")
            return 2
        with self._contexts_mutex.gen_wlock():
            if key not in self._contexts:
                diag_warn("YomkContext key: " + key
                          + " does not exist, please check key")
                return 1
            del self._contexts[key]

        return 0

    # 命中时 value 为现值，key 为空或未命中时为默认值；返回：0 命中 / 1 key 为空 / 2 key 不存在
    def get(self, key, default_value):
        if not key:
            diag_warn("key is empty, please check Context.key")
            return 1, default_value

        with self._contexts_mutex.gen_rlock():
            if key not in self._contexts:
                diag_warn("YomkContext key: " + key
                          + " does not exist, please check Context.key")
                return 2, default_value
            return 0, self._contexts[key].value

    # 返回：(rc, detail)；0 成功 / 1 key 为空 / 2 key 不存在 / 3 类型不匹配 /
    # 4 checker 拒绝 / 5 value 为空；失败 detail 携带具体值与期望/实际类型名，
    # 由 YomkContext 透传进 Response.msg
    def set(self, key, value):
        detail = "ok"
        if not key:
            diag_warn("key is empty, please check Context.key")
            detail = "set context key is empty"
            return 1, detail
        if value is None:
            diag_warn("set context key '" + key + "' failed: value is empty")
            detail = "set context key '" + key + "' failed: value is empty"
            return 5, detail

        # 写时拷入（锁外 clone）：checker 校验、monitor 通知与入库值统一使用该
        # 独立快照，与调用方句柄物理隔离——之后改写原对象不经过框架，也不会
        # 绕过 checker/monitor；整体替换值对象（非原地改），先前 get/monitor
        # 持有者冻结为快照。data 携带本组真实组名（自定义组下不再误报 main）
        staged = value.clone()
        data = ContextOpts(key, staged, self._name)

        with self._contexts_mutex.gen_wlock():
            entry = self._contexts.get(key)
            if entry is None:
                diag_warn("context key '" + key + "' does not exist")
                detail = "context key '" + key + "' does not exist"
                return 2, detail

            # 类型校验同名 key 的值类型名（TYPE_NAME）必须一致（新值为 None 时
            # 已在入口拒绝）；判据经 unpack 比对 staged，未命中即为类型不符
            hit = unpack(staged, type(entry.value))
            if not hit:
                detail = ("context type not match: key '" + key + "', "
                          + hit.error)
                diag_warn(detail)
                return 3, detail

            if self._checker_enabled and entry.checker:
                if (entry.checker(data) == CheckStatus.eReject):
                    diag_warn("set context key '" + key
                              + "' rejected by checker")
                    detail = "set context key '" + key + "' rejected by checker"
                    return 4, detail

            entry.value = staged
            monitors_snapshot = list(entry.monitors)

            # 异步入队在写锁内完成：入队序 = 提交序；配合单线程 FIFO 池 ⇒
            # 异步通知恒按 set 提交序送达，并发 set 亦然。
            # 锁序 _contexts_mutex -> 池内部锁单向安全：worker 锁外执行、stop 不持本锁调用
            monitor_enabled = self._monitor_enabled
            if monitor_enabled:
                for monitor in monitors_snapshot:
                    if (monitor.async_monitor):
                        self._post_monitor(monitor.monitor_func, data)

        if monitor_enabled:
            for monitor in monitors_snapshot:
                if not monitor.async_monitor:
                    # 同步 monitor 异常防护：用户回调异常记日志吞掉，不击穿 set 调用链，
                    # 单个回调异常不影响后续 monitor 执行
                    try:
                        monitor.monitor_func(data)
                    except Exception as e:
                        diag_error("sync monitor threw exception: " + str(e)
                                   + ", ignored")

        return 0, detail

    def _post_monitor(self, func, ctx):
        # 异步监控投递：池未创建或已停止时拒绝并记日志丢弃
        if self._monitor_pool is None:
            diag_warn("context monitor pool is stopped, async monitor ignored")
            return
        try:
            self._monitor_pool.submit(self._run_monitor_safe, func, ctx)
        except RuntimeError:
            # 池 shutdown 后 submit 拒新
            diag_warn("context monitor pool is stopped, async monitor ignored")

    @staticmethod
    def _run_monitor_safe(func, ctx):
        # 池 worker 兜底：异步监控回调异常记日志吞掉，不终止 worker
        try:
            func(ctx)
        except Exception as e:
            diag_error("async monitor threw exception: " +
                       str(e) + ", ignored")

    def enable_checker(self):
        self._checker_enabled = True

    def disable_checker(self):
        self._checker_enabled = False

    def enable_monitor(self):
        self._monitor_enabled = True

    def disable_monitor(self):
        self._monitor_enabled = False

    # 返回：0 成功 / 1 key 为空 / 2 check_func 为空 / 3 key 不存在
    def set_checker(self, key, check_func):
        if not key:
            diag_warn("key is empty, please check ContextChecker.key")
            return 1
        if not check_func:
            diag_warn("set checker key '" + key
                      + "' failed: checkFunc is empty")
            return 2

        with self._contexts_mutex.gen_wlock():
            entry = self._contexts.get(key)
            if entry is None:
                diag_warn("YomkContext key: " + key
                          + " does not exist, please check ContextChecker.key")
                return 3
            entry.checker = check_func

        return 0

    # 返回：0 成功 / 1 key 为空 / 2 monitor_func 为空 / 3 key 不存在
    def set_monitor(self, key, monitor_func, async_monitor):
        if not key:
            diag_warn("key is empty, please check ContextMonitor.key")
            return 1
        if not monitor_func:
            diag_warn("set monitor key '" + key
                      + "' failed: monitor function is empty")
            return 2

        with self._contexts_mutex.gen_wlock():
            entry = self._contexts.get(key)
            if entry is None:
                diag_warn("YomkContext key: " + key
                          + " does not exist, please check ContextMonitor.key")
                return 3
            entry.monitors.append(Monitor(monitor_func, async_monitor))

        return 0

    def keys(self):
        with self._contexts_mutex.gen_rlock():
            # 排序输出：显式 sorted（字典序）
            return sorted(self._contexts.keys())

    # 命中时返回 (0, ContextEntryInfo)；返回：0 命中 / 1 key 为空 / 2 key 不存在
    def entry_info(self, key):
        if not key:
            diag_warn("key is empty, please check String.d")
            return 1, None

        # 命中：锁内构造结构化快照，明确字段承载全部返回数据（msg 恒 "ok"，数据走 data）
        with self._contexts_mutex.gen_rlock():
            if key not in self._contexts:
                diag_warn("YomkContext key: " + key
                          + " does not exist, please check key")
                return 2, None
            entry = self._contexts[key]
            async_count = 0
            for monitor in entry.monitors:
                if monitor.async_monitor:
                    async_count += 1
            info = ContextEntryInfo(
                key,
                _type_name_of(entry.value),
                bool(entry.checker),
                len(entry.monitors),
                async_count,
                self._name)
            return 0, info

    def list_all(self):
        # 锁内构造结构化快照列表，明确字段承载全部返回数据（msg 恒 "ok"，数据走 data）；
        # 快照携带所属组名
        infos = []
        with self._contexts_mutex.gen_rlock():
            # 排序遍历：显式 sorted（字典序）
            for key in sorted(self._contexts.keys()):
                entry = self._contexts[key]
                async_count = 0
                for monitor in entry.monitors:
                    if monitor.async_monitor:
                        async_count += 1
                infos.append(ContextEntryInfo(
                    key,
                    _type_name_of(entry.value),
                    bool(entry.checker),
                    len(entry.monitors),
                    async_count,
                    self._name))
        return infos
