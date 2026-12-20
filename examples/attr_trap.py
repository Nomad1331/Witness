"""Test fixture: an attribute lookup raises a BaseException subclass."""


def old_validate(value: bytes) -> bool:
    return value == b"a"


def __getattr__(name: str):
    if name == "new_validate":
        raise SystemExit(9)
    raise AttributeError(name)
