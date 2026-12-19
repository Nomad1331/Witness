"""Deterministic random pattern generators used only by property/fuzz tests."""

from __future__ import annotations

import random

GENERAL_ATOMS = (
    "a",
    "b",
    "[ab]",
    "[^a]",
    "[a-b]",
    ".",
    "\\x00",
    "\\n",
    "()",
    "\\xff",
)
AB_ATOMS = ("a", "b", "[ab]", "()")
QUANTIFIERS = ("*", "+", "?", "{0}", "{1}", "{2}", "{0,2}", "{1,3}", "{2,}")


def generate_pattern(rng: random.Random, *, atoms: tuple[str, ...] = GENERAL_ATOMS, depth: int = 2) -> str:
    """Generate a syntactically valid pattern by construction."""

    if depth <= 0:
        return rng.choice(atoms)
    flavor = rng.randrange(6)
    if flavor == 0:
        return rng.choice(atoms)
    if flavor == 1:
        return generate_pattern(rng, atoms=atoms, depth=depth - 1) + generate_pattern(
            rng, atoms=atoms, depth=depth - 1
        )
    if flavor == 2:
        return (
            "(?:"
            + generate_pattern(rng, atoms=atoms, depth=depth - 1)
            + "|"
            + generate_pattern(rng, atoms=atoms, depth=depth - 1)
            + ")"
        )
    if flavor == 3:
        return rng.choice(("(", "(?:")) + generate_pattern(
            rng, atoms=atoms, depth=depth - 1
        ) + ")"
    if flavor == 4:
        return "(?:" + generate_pattern(rng, atoms=atoms, depth=depth - 1) + ")" + rng.choice(
            QUANTIFIERS
        )
    return "(?:" + generate_pattern(rng, atoms=atoms, depth=depth - 1) + ")" + rng.choice(
        ("*", "+", "?", "{1,2}", "{0,3}")
    )


def generate_ab_pattern(rng: random.Random, depth: int = 2) -> str:
    return generate_pattern(rng, atoms=AB_ATOMS, depth=depth)


def random_input(rng: random.Random, max_length: int = 8) -> bytes:
    length = rng.randrange(0, max_length + 1)
    if rng.random() < 0.6:
        palette = b"ab\n\x00"
        return bytes(rng.choice(palette) for _ in range(length))
    return bytes(rng.randrange(256) for _ in range(length))

