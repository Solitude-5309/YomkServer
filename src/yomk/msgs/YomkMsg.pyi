from typing import ClassVar, Generic, Optional, Type, TypeVar

_T = TypeVar("_T")
_U = TypeVar("_U")


class YomkMsg:
    # 抽象基类：直接构造 YomkMsg() 运行期 TypeError（对齐 C++ 纯虚基类），
    # 桩语言无法表达 abstract，仅作基类使用
    TYPE_NAME: ClassVar[str]

    def __init__(self) -> None: ...

    def clone(self) -> "YomkMsg": ...
    # 值语义拷贝路径：返回独立副本（逐字段深拷贝），子类无需重写


class UnpackResult(Generic[_U]):
    msg: Optional[_U]
    error: str

    def __init__(self, msg: Optional[_U], error: str) -> None: ...

    def __bool__(self) -> bool: ...


def require_msg_instance(v: object, who: str) -> None: ...


def require_msg_subclass(cls: object, who: str) -> None: ...


def unpack(msg: object, cls: Type[_T]) -> UnpackResult[_T]: ...

