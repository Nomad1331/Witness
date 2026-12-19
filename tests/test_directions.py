from __future__ import annotations

import unittest

from witness.automata import (
    compile_pattern,
    find_directional_witnesses,
)
from witness.errors import InternalInvariantError
from witness.limits import Limits


class DirectionalWitnessTests(unittest.TestCase):
    def _directions(self, old: str, new: str, scope: str | None = None, limits: Limits = Limits()):
        return find_directional_witnesses(
            compile_pattern(old, limits),
            compile_pattern(new, limits),
            compile_pattern(scope, limits) if scope is not None else None,
            limits,
        )

    def test_migration_example_reports_both_regression_directions(self):
        result = self._directions("[a-z]{2,5}", "[a-z]{3,6}")
        self.assertEqual(result.first_only.status, "FOUND")
        self.assertEqual(result.first_only.witness, b"aa")
        self.assertEqual(result.second_only.status, "FOUND")
        self.assertEqual(result.second_only.witness, b"aaaaaa")
        self.assertGreater(result.product_states, 0)
        self.assertGreater(result.transitions_checked, 0)

    def test_one_sided_difference_reports_none_for_the_other_direction(self):
        forward = self._directions("a*", "a+")
        self.assertEqual(forward.first_only.status, "FOUND")
        self.assertEqual(forward.first_only.witness, b"")
        self.assertEqual(forward.second_only.status, "NONE")
        self.assertIsNone(forward.second_only.witness)

        reverse = self._directions("a+", "a*")
        self.assertEqual(reverse.first_only.status, "NONE")
        self.assertEqual(reverse.second_only.status, "FOUND")
        self.assertEqual(reverse.second_only.witness, b"")

    def test_first_only_uses_shortlex_tie_break(self):
        result = self._directions("a.", "a[b-d]")
        self.assertEqual(result.first_only.status, "FOUND")
        self.assertEqual(result.first_only.witness, b"a\x00")
        self.assertEqual(result.second_only.status, "NONE")

    def test_second_only_can_be_discovered_before_first_only(self):
        result = self._directions("[a-z]{3,6}", "[a-z]{2,5}")
        self.assertEqual(result.first_only.status, "FOUND")
        self.assertEqual(result.first_only.witness, b"aaaaaa")
        self.assertEqual(result.second_only.status, "FOUND")
        self.assertEqual(result.second_only.witness, b"aa")

    def test_second_only_found_while_first_is_undecided(self):
        result = self._directions("a+", "a*", limits=Limits(max_product_states=1))
        self.assertEqual(result.second_only.status, "FOUND")
        self.assertEqual(result.second_only.witness, b"")
        self.assertEqual(result.first_only.status, "UNDECIDED")
        self.assertEqual(result.first_only.reason, "product_states")

    def test_start_state_respects_scope_acceptance(self):
        # Empty string differs globally (a? accepts, a rejects) but the scope
        # [a-z]+ rejects empty; the shared token "a" is accepted by both.
        result = self._directions("a?", "a", "[a-z]+")
        self.assertEqual(result.first_only.status, "NONE")
        self.assertEqual(result.second_only.status, "NONE")

    def test_equivalent_patterns_have_no_directional_witnesses(self):
        result = self._directions("a|b", "[ab]")
        self.assertEqual(result.first_only.status, "NONE")
        self.assertEqual(result.second_only.status, "NONE")
        self.assertGreater(result.product_states, 0)

    def test_scope_filters_each_direction_independently(self):
        old_scope = self._directions("[a-z]{2,5}", "[a-z]{3,6}", "[a-z]{2,5}")
        self.assertEqual(old_scope.first_only.status, "FOUND")
        self.assertEqual(old_scope.first_only.witness, b"aa")
        self.assertEqual(old_scope.second_only.status, "NONE")

        both_scope = self._directions("[a-z]{2,5}", "[a-z]{3,6}", "[a-z]{2,6}")
        self.assertEqual(both_scope.first_only.status, "FOUND")
        self.assertEqual(both_scope.first_only.witness, b"aa")
        self.assertEqual(both_scope.second_only.status, "FOUND")
        self.assertEqual(both_scope.second_only.witness, b"aaaaaa")

    def test_high_byte_direction(self):
        result = self._directions("[\\x00-\\xfe]", "[\\x00-\\xff]")
        self.assertEqual(result.first_only.status, "NONE")
        self.assertEqual(result.second_only.status, "FOUND")
        self.assertEqual(result.second_only.witness, b"\xff")

        reverse = self._directions("[\\x00-\\xff]", "[\\x00-\\xfe]")
        self.assertEqual(reverse.first_only.status, "FOUND")
        self.assertEqual(reverse.first_only.witness, b"\xff")
        self.assertEqual(reverse.second_only.status, "NONE")

    def test_empty_string_and_empty_language_scopes(self):
        empty_string_scope = self._directions("a?", "a", "")
        self.assertEqual(empty_string_scope.first_only.status, "FOUND")
        self.assertEqual(empty_string_scope.first_only.witness, b"")
        self.assertEqual(empty_string_scope.second_only.status, "NONE")

        empty_language = self._directions("a", "b", "[^\\x00-\\xff]")
        self.assertEqual(empty_language.first_only.status, "NONE")
        self.assertEqual(empty_language.second_only.status, "NONE")

    def test_partial_direction_result_when_budget_runs_out(self):
        result = self._directions("a*", "a+", limits=Limits(max_product_states=1))
        self.assertEqual(result.first_only.status, "FOUND")
        self.assertEqual(result.first_only.witness, b"")
        self.assertEqual(result.second_only.status, "UNDECIDED")
        self.assertEqual(result.second_only.reason, "product_states")
        self.assertIsNone(result.second_only.witness)

    def test_zero_dfa_budget_makes_both_directions_undecided(self):
        result = self._directions("a*", "a+", limits=Limits(max_dfa_states=0))
        self.assertEqual(result.first_only.status, "UNDECIDED")
        self.assertEqual(result.first_only.reason, "dfa_states")
        self.assertEqual(result.second_only.status, "UNDECIDED")
        self.assertEqual(result.second_only.reason, "dfa_states")

    def test_direction_witness_replay_is_wired(self):
        from witness import automata

        first = compile_pattern("a*")
        second = compile_pattern("a+")
        original = automata._simulate
        try:
            automata._simulate = lambda nfa, data, work=None: True
            with self.assertRaises(InternalInvariantError):
                automata.find_directional_witnesses(first, second)
            with self.assertRaises(InternalInvariantError):
                automata.find_directional_witnesses(
                    compile_pattern("a?"),
                    compile_pattern("a"),
                    compile_pattern("[a-z]*"),
                )
        finally:
            automata._simulate = original


if __name__ == "__main__":
    unittest.main()
