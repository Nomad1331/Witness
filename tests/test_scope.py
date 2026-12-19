from __future__ import annotations

import unittest

from witness.automata import (
    compare_patterns,
    compile_pattern,
    find_scoped_witness,
    matches,
)
from witness.errors import InternalInvariantError
from witness.limits import Limits


PRINTABLE = r"[\x20-\x7e]*"


class ScopedWitnessTests(unittest.TestCase):
    def _scoped(self, first: str, second: str, scope: str, limits: Limits = Limits()):
        return find_scoped_witness(
            compile_pattern(first, limits),
            compile_pattern(second, limits),
            compile_pattern(scope, limits),
            limits,
        )

    def test_printable_scope_finds_shortest_typed_witness(self):
        result = self._scoped("a\\*", "a.", PRINTABLE)
        self.assertEqual(result.status, "FOUND")
        self.assertEqual(result.witness, b"a ")
        self.assertEqual(result.accepted_by, "second")
        self.assertTrue(matches(compile_pattern(PRINTABLE), result.witness))

    def test_scope_with_no_difference_returns_none_not_equivalent(self):
        global_result = compare_patterns("[a-z]+", "[a-z]+|[0-9]")
        self.assertEqual(global_result.status, "DIFFERENT")
        self.assertEqual(global_result.witness, b"0")
        scoped = self._scoped("[a-z]+", "[a-z]+|[0-9]", "[a-z]+")
        self.assertEqual(scoped.status, "NONE")
        self.assertIsNone(scoped.witness)
        self.assertGreater(scoped.product_states, 0)
        self.assertFalse(matches(compile_pattern("[a-z]+"), global_result.witness))

    def test_scope_witness_can_differ_from_global_shortest(self):
        global_result = compare_patterns("a\\*", "a.")
        self.assertEqual(global_result.witness, b"a\x00")
        scoped = self._scoped("a\\*", "a.", "[a-z]+")
        self.assertEqual(scoped.status, "FOUND")
        self.assertEqual(scoped.witness, b"aa")
        self.assertEqual(scoped.accepted_by, "second")
        self.assertTrue(matches(compile_pattern("[a-z]+"), scoped.witness))

    def test_scope_uses_shortlex_order_inside_scope(self):
        scoped = self._scoped("a.", "a[b-d]", "[a-z]{2}")
        self.assertEqual(scoped.status, "FOUND")
        self.assertEqual(scoped.witness, b"aa")
        self.assertEqual(scoped.accepted_by, "first")

    def test_scope_can_accept_the_empty_witness(self):
        result = self._scoped("a?", "a", "[a-z]*")
        self.assertEqual(result.status, "FOUND")
        self.assertEqual(result.witness, b"")
        self.assertEqual(result.accepted_by, "first")

    def test_scope_search_returns_undecided_on_product_budget(self):
        result = self._scoped("a", "b", "[0-9]+", Limits(max_product_states=1))
        self.assertEqual(result.status, "UNDECIDED")
        self.assertEqual(result.reason, "product_states")
        self.assertIsNone(result.witness)

    def test_scope_search_returns_undecided_on_work_budget(self):
        result = self._scoped("a", "b", "[0-9]+", Limits(max_work_units=1))
        self.assertEqual(result.status, "UNDECIDED")
        self.assertEqual(result.reason, "work_units")

    def test_scope_search_returns_undecided_on_dfa_budget(self):
        result = self._scoped("a", "b", "[0-9]+", Limits(max_dfa_states=0))
        self.assertEqual(result.status, "UNDECIDED")
        self.assertEqual(result.reason, "dfa_states")

    def test_scoped_witness_replay_is_wired(self):
        from witness import automata

        first = compile_pattern("a\\*")
        second = compile_pattern("a.")
        scope = compile_pattern(PRINTABLE)
        original = automata._simulate
        try:
            automata._simulate = lambda nfa, data, work=None: False
            with self.assertRaises(InternalInvariantError):
                automata.find_scoped_witness(first, second, scope)
        finally:
            automata._simulate = original


if __name__ == "__main__":
    unittest.main()
