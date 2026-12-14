"""YomkServerPy whl 打包构建脚本（薄 hook）。

职责仅两件（与 CMake 构建编排同源，双形态产物一致）：
1. 动态版本：正则解析 CMakeLists.txt 的 project(YomkServerPy VERSION ...)——
   版本唯一来源保持在 CMakeLists，本文件不承载版本号；
2. build_py 扩展：构建期逐域渲染 src/yomk/<域>/_version.py.in 为 _version.py
   写入构建产物（7 个版本化域），语义与 CMake configure_file（@ONLY）一致；
   各域 __init__ 缺 _version.py 时回落 "unknown" 的降级形态不变，源码树零改动。
"""
import re
from pathlib import Path

from setuptools import setup
from setuptools.command.build_py import build_py as _build_py

REPO_DIR = Path(__file__).resolve().parent
CMAKELISTS = REPO_DIR / "CMakeLists.txt"
SRC_YOMK = REPO_DIR / "src" / "yomk"
VERSIONED_PACKAGES = (
    "boot", "server", "ctx", "event_loop", "fn_pool", "log", "srv_info",
)


def _project_version() -> str:
    """从 CMakeLists.txt 解析项目版本（版本唯一来源）。"""
    text = CMAKELISTS.read_text(encoding="utf-8")
    match = re.search(
        r"project\(YomkServerPy\s+VERSION\s+(\d+\.\d+\.\d+)\)", text,
    )
    if match is None:
        raise RuntimeError(
            "无法从 CMakeLists.txt 解析 project(YomkServerPy VERSION ...)，"
            "版本唯一来源缺失"
        )
    return match.group(1)


VERSION = _project_version()


class build_py(_build_py):
    """build_py 扩展：向构建产物渲染各版本化域的 _version.py。"""

    def run(self) -> None:
        super().run()
        self._render_version_modules()

    def _render_version_modules(self) -> None:
        for domain in VERSIONED_PACKAGES:
            template = SRC_YOMK / domain / "_version.py.in"
            rendered = template.read_text(encoding="utf-8").replace(
                "@YOMK_MODULE_VERSION@", VERSION,
            )
            if not rendered.endswith("\n"):
                rendered += "\n"  # 对齐 CMake configure_file：模板末行无换行时输出补尾换行
            target = Path(self.build_lib) / "yomk" / domain / "_version.py"
            self.mkpath(str(target.parent))
            with open(target, "w", encoding="utf-8") as fp:
                fp.write(rendered)
            self.announce(f"渲染 yomk/{domain}/_version.py -> {VERSION}")


setup(
    version=VERSION,
    cmdclass={"build_py": build_py},
    # 中间产物隔离到 build_whl/：默认 build/lib 相对路径会写入项目根 build/，
    # 与 CMake 构建树（CMakeCache/prefix/staging）共用同目录互相污染
    options={"build": {"build_base": str(REPO_DIR / "build_whl")}},
)
