from yomk.msgs.extension import ExtEchoReq
from yomk.msgs.server import Response


class ExtensionBuilder:
    def version(self) -> Response: ...

    def echo(self, req: ExtEchoReq) -> Response: ...


def extension() -> ExtensionBuilder: ...
