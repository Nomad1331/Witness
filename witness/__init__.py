"""Witness: prove two regexes equivalent, or find the shortest input that breaks them."""

from .automata import (
    Comparison,
    Stats,
    compare_compiled,
    compare_patterns,
    compile_pattern,
    matches,
)
from .errors import InternalInvariantError, PatternError, ResourceLimit, WitnessError
from .parser import parse

__all__ = [
    "Comparison",
    "InternalInvariantError",
    "PatternError",
    "ResourceLimit",
    "Stats",
    "WitnessError",
    "compare_compiled",
    "compare_patterns",
    "compile_pattern",
    "matches",
    "parse",
]

__version__ = "1.0.1"
