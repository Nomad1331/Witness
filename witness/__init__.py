"""Witness: prove two regexes equivalent, or find the shortest input that breaks them."""

from .automata import (
    Comparison,
    DirectionalSearch,
    DirectionOutcome,
    ScopedSearch,
    Stats,
    compare_compiled,
    compare_patterns,
    compile_pattern,
    find_scoped_witness,
    find_directional_witnesses,
    matches,
)
from .errors import InternalInvariantError, PatternError, ResourceLimit, WitnessError
from .parser import parse

__all__ = [
    "Comparison",
    "DirectionalSearch",
    "DirectionOutcome",
    "InternalInvariantError",
    "PatternError",
    "ResourceLimit",
    "ScopedSearch",
    "Stats",
    "WitnessError",
    "compare_compiled",
    "compare_patterns",
    "compile_pattern",
    "find_scoped_witness",
    "find_directional_witnesses",
    "matches",
    "parse",
]

__version__ = "1.6.4"
