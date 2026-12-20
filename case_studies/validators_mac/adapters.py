"""Type-only adapters for the pinned upstream validators.mac_address functions.

Upstream takes str and returns True or a falsy ValidationError object. Witness
validators must take bytes and return an exact bool. No validation logic is
reimplemented here; every call goes through the verbatim vendored module.
"""

from .upstream.old.validators.mac_address import mac_address as _old_mac_address
from .upstream.new.validators.mac_address import mac_address as _new_mac_address


def old_validate(value: bytes) -> bool:
    return _old_mac_address(value.decode("ascii")) is True


def new_validate(value: bytes) -> bool:
    return _new_mac_address(value.decode("ascii")) is True
