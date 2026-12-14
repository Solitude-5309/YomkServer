from yomk.server import server
from yomk.log import log
from boot.MyBoot import MyBoot

server().boot(MyBoot(["/ConfigService"])).run()
log().tag("main").info("running, press Enter to exit.")
try:
    input()
except (EOFError, KeyboardInterrupt):
    pass  # Ctrl-D/Ctrl-C（Windows: Ctrl-Z+Enter / Ctrl-C）同样走优雅关闭（不接住则异常冲垮主线程后依旧挂死）
# 优雅关闭是生命周期最后一环：不停服则进程退出时解释器先 join 非守护线程
# （事件循环 worker 永不被 notify），进程挂死——atexit 兜底晚于该 join
server().shutdown()
