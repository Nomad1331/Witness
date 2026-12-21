"""Deterministic resource budgets. Counts are work, never wall-clock time.

These are work counters rather than wall-clock timeouts: when a counter is
exhausted the caller must report UNDECIDED or typed refusal, never a guess.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class Limits:
    max_pattern_chars: int = 4096
    max_group_depth: int = 128
    max_nfa_states: int = 4096
    max_dfa_states: int = 20_000
    max_product_states: int = 20_000
    max_work_units: int = 500_000
    max_repeat_digits: int = 6


DEFAULT_LIMITS = Limits()
