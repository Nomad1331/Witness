"""Shared test oracles and shortlex helpers. No product decision lives here."""

from __future__ import annotations

import itertools
import re
from collections.abc import Iterator

A_B = ("a", "b")


def python_fullmatch(pattern: str, data: bytes) -> bool:
    """The stated Python bytes-re oracle for the accepted fragment."""

    return re.fullmatch(pattern.encode("ascii"), data, re.DOTALL) is not None


def shortlex(alphabet: str | bytes, max_length: int) -> Iterator[bytes]:
    """Yield every string over *alphabet* in increasing length then byte order."""

    if isinstance(alphabet, str):
        alphabet = alphabet.encode("ascii")
    alphabet = bytes(sorted(set(alphabet)))
    for length in range(max_length + 1):
        for choice in itertools.product(alphabet, repeat=length):
            yield bytes(choice)


def first_python_difference(
    first: str, second: str, alphabet: str | bytes, max_length: int
) -> bytes | None:
    for candidate in shortlex(alphabet, max_length):
        if python_fullmatch(first, candidate) != python_fullmatch(second, candidate):
            return candidate
    return None
