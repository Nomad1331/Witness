"""An example application validator pair used by the migration contract demo."""

from __future__ import annotations

import re


OLD_PATTERN = re.compile(rb"[a-z]{2,5}", re.DOTALL)
NEW_PATTERN = re.compile(rb"[a-z]{3,6}", re.DOTALL)


def old_validate(value: bytes) -> bool:
    """The validator currently deployed by the example username service."""
    return bool(OLD_PATTERN.fullmatch(value))


def new_validate(value: bytes) -> bool:
    """The proposed validator: it also accidentally rejects two-letter names."""
    return bool(NEW_PATTERN.fullmatch(value))


def drift_new_validate(value: bytes) -> bool:
    """A deliberately drifted validator used to test adapter mismatch reports."""
    return bool(re.fullmatch(rb"[a-z]{2,5}", value, re.DOTALL))


def int_old_validate(value: bytes):
    """Broken adapter: returns 1/0 instead of a real bool."""
    return 1 if old_validate(value) else 0


def int_new_validate(value: bytes):
    """Broken adapter: returns 1/0 instead of a real bool."""
    return 1 if new_validate(value) else 0


def raises_validate(value: bytes):
    """Broken adapter: raises an ordinary exception."""
    raise RuntimeError("validator exploded")


def exits_validate(value: bytes):
    """Broken adapter: tries to exit the whole process."""
    raise SystemExit(7)


class BadStrError(Exception):
    def __str__(self):
        raise TypeError("cannot stringify")


def noisy_old_validate(value: bytes) -> bool:
    print("validator says hi", value)
    return value == b"a"


def noisy_new_validate(value: bytes) -> bool:
    print("validator says hi again", value)
    return value == b"a"


def badstr_old_validate(value: bytes):
    raise BadStrError()


def nonascii_new_validate(value: bytes):
    raise ValueError("校验器坏了 🚨")


def selective_old_validate(value: bytes) -> bool:
    return bool(re.fullmatch(rb"[a-z]{2,6}", value, re.DOTALL))


def selective_new_validate(value: bytes) -> bool:
    return selective_old_validate(value) and value != b"abc"


def selective_abcd_new_validate(value: bytes) -> bool:
    return selective_old_validate(value) and value != b"abcd"


def long_old_validate(value: bytes) -> bool:
    return value == b"z" * 20


def long_new_validate(value: bytes) -> bool:
    return value == b"z" * 20


def mac_old_like(value: bytes) -> bool:
    return bool(re.fullmatch(rb"(?:[0-9A-Fa-f]{2}[:\-]){5}[0-9A-Fa-f]{2}", value, re.DOTALL))


def mac_no_letter_drift(value: bytes) -> bool:
    return mac_old_like(value) and not re.search(rb"[A-Fa-f]", value)


def mac_reject_C_drift(value: bytes) -> bool:
    return mac_old_like(value) and b"C" not in value


print("noisy validator module imported")
