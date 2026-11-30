try:
    from ._version import __version__
except ImportError:
    __version__ = "unknown"

from .builder import EventLoopBuilder, event_loop
from yomk.msgs.event_loop import EventOpts

__all__ = [
    "__version__",
    "event_loop", "EventLoopBuilder",
    "EventOpts",
]
