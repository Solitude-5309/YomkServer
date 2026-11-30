import json
from typedefine.TypeDefine import CTX_CONFIG_PATH, APP_VERSION
from yomk.server import YomkService
from yomk.ctx import ctx
from yomk.log import log
from yomk.msgs.server import ResStatus, Response
from yomk.msgs.YomkMsg import unpack
from yomk.msgs.std_msg import String
from msgs.YomkMsgs import ConfigKey, ConfigKeyValue


class ConfigService(YomkService):
    def __init__(self, server):
        super().__init__(server)
        self.set_name("/ConfigService")
        self.config_path = ""
        self.config_json = {}

    def init(self):
        # 端点声明第三参传 msg.TYPE_NAME（禁止手写字面量，与框架服务同规）
        self.install_func("/load", self.load_config)
        self.install_func("/get", self.get_config, ConfigKey.TYPE_NAME)
        self.install_func("/set", self.set_config, ConfigKeyValue.TYPE_NAME)
        self.install_func("/reload", self.reload_config)
        self.install_func("/version", self.version)
        log().tag("ConfigService::init").info("install func [ /load /get /set /reload /version ] to ", self.get_name())

    def load_config(self, msg):
        # 类型化读：msg(String) 声明期望类型，with_default 传同类型消息或 None
        cfg = ctx().key(CTX_CONFIG_PATH).msg(String).with_default(String("")).get()
        self.config_path = cfg.value
        if not self.config_path:
            return Response(ResStatus.Failed, "config_path not found in context")
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_json = json.load(f)
        except Exception as e:
            return Response(ResStatus.Failed, f"failed to open: {self.config_path}, {e}")
        log().tag("ConfigService::load_config").info("loaded: ", self.config_path)
        return Response(ResStatus.Succeeded, "ok")

    def get_config(self, msg):
        # 端点体内 unpack 判真取消息、判假取 r.error（责任在端点作者，框架不做分发校验）；
        # 失败文案由 unpack 生成——期望/实际双侧均为 TYPE_NAME，零手写报文名
        r = unpack(msg, ConfigKey)
        if not r:
            return Response(ResStatus.Failed, r.error)
        tokens = r.msg.key.split('.')
        current = self.config_json
        for token in tokens:
            if not isinstance(current, dict) or token not in current:
                return Response(ResStatus.Failed, "key not found: " + r.msg.key)
            current = current[token]

        if isinstance(current, str):
            value = current
        else:
            value = json.dumps(current, ensure_ascii=False)
        return Response(ResStatus.Succeeded, "ok", value)

    def set_config(self, msg):
        r = unpack(msg, ConfigKeyValue)
        if not r:
            return Response(ResStatus.Failed, r.error)
        tokens = r.msg.key.split('.')
        current = self.config_json
        for token in tokens[:-1]:
            if not isinstance(current, dict):
                return Response(ResStatus.Failed, "invalid key path: " + r.msg.key)
            current = current.setdefault(token, {})
        current[tokens[-1]] = r.msg.value
        log().tag("ConfigService::set_config").info("set ", r.msg.key, " = ", r.msg.value)
        return Response(ResStatus.Succeeded, "ok")

    def reload_config(self, msg):
        # reload 先回取 context 中的 config_path，缺失即 Failed
        cfg = ctx().key(CTX_CONFIG_PATH).msg(String).with_default(String("")).get()
        self.config_path = cfg.value
        if not self.config_path:
            return Response(ResStatus.Failed, "config_path not found in context")
        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config_json = json.load(f)
        except Exception as e:
            return Response(ResStatus.Failed, f"failed to reload: {self.config_path}, {e}")
        log().tag("ConfigService::reload_config").info("reloaded: ", self.config_path)
        return Response(ResStatus.Succeeded, "ok")

    def version(self, msg):
        # 版本号来自 typedefine/TypeDefine.py 定义的 APP_VERSION 常量
        return Response(ResStatus.Succeeded, "ok", APP_VERSION)
