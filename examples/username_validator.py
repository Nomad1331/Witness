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
