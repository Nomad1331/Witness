from __future__ import annotations

import unittest

from witness.automata import compare_patterns, compile_pattern
from witness.errors import ResourceLimit
from witness.limits import DEFAULT_LIMITS, Limits


class ResourceBudgetTests(unittest.TestCase):
    def test_nfa_state_budget_refuses_instead_of_hanging(self):
        with self.assertRaises(ResourceLimit) as caught:
            compile_pattern("a{100000}")
        self.assertEqual(caught.exception.resource, "nfa_states")
        with self.assertRaises(ResourceLimit):
            compare_patterns("a{100000}", "a")
        with self.assertRaises(ResourceLimit):
            compile_pattern("(a?){1,5000}")

    def test_dfa_state_budget_refuses_instead_of_claiming_equivalence(self):
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a", "b", Limits(max_dfa_states=1))
        self.assertEqual(caught.exception.resource, "dfa_states")
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a", "a", Limits(max_dfa_states=1))
        self.assertEqual(caught.exception.resource, "dfa_states")

    def test_product_state_budget_refuses_before_enqueueing_over_cap(self):
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a", "b", Limits(max_product_states=1))
        self.assertEqual(caught.exception.resource, "product_states")
        # An immediate difference at the empty string needs no product expansion.
        immediate = compare_patterns("", "a", Limits(max_product_states=1, max_dfa_states=1))
        self.assertEqual(immediate.status, "DIFFERENT")
        self.assertEqual(immediate.witness, b"")

    def test_small_budgets_can_be_overridden_for_a_bigger_search(self):
        first = "(a|b)*a[ab]{6}"
        second = "(a|b)*a[ab]{7}"
        with self.assertRaises(ResourceLimit):
            compare_patterns(first, second, Limits(max_product_states=30, max_dfa_states=30))
        result = compare_patterns(first, second)
        self.assertEqual(result.status, "DIFFERENT")
        self.assertEqual(result.witness, b"aaaaaaa")

    def test_exponential_suffix_family_hits_default_cap_deterministically(self):
        first = "(a|b)*a[ab]{15}"
        second = "(a|b)*a[ab]{16}"
        for _ in range(2):
            with self.assertRaises(ResourceLimit) as caught:
                compare_patterns(first, second)
            self.assertIn(caught.exception.resource, {"dfa_states", "product_states"})

    def test_defaults_are_large_enough_for_typical_patterns(self):
        self.assertGreaterEqual(DEFAULT_LIMITS.max_nfa_states, 4096)
        self.assertGreaterEqual(DEFAULT_LIMITS.max_dfa_states, 20_000)
        self.assertGreaterEqual(DEFAULT_LIMITS.max_product_states, 20_000)
        result = compare_patterns("(a|b)*a[ab]{9}", "(a|b)*a[ab]{10}")
        self.assertEqual(result.status, "DIFFERENT")
        self.assertEqual(result.witness, b"aaaaaaaaaa")

    def test_repeat_digit_budget_is_resource_not_syntax(self):
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a{1000000}", "a")
        self.assertEqual(caught.exception.resource, "repeat_count")
        # Leading zeros do not consume significant digits.
        result = compare_patterns("a{0000000001}", "a")
        self.assertEqual(result.status, "EQUIVALENT")

    def test_pattern_length_and_group_depth_are_distinct_resources(self):
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a" * 4097, "a")
        self.assertEqual(caught.exception.resource, "pattern_chars")
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("(" * 129 + "a" + ")" * 129, "a")
        self.assertEqual(caught.exception.resource, "group_depth")

    def test_zero_or_negative_public_budgets_are_refused(self):
        for budget in (-1, 0):
            with self.subTest(budget=budget):
                with self.assertRaises(ResourceLimit) as caught:
                    compare_patterns("", "a", Limits(max_dfa_states=budget))
                self.assertEqual(caught.exception.resource, "dfa_states")
                with self.assertRaises(ResourceLimit) as caught:
                    compare_patterns("", "a", Limits(max_product_states=budget))
                self.assertEqual(caught.exception.resource, "product_states")
                with self.assertRaises(ResourceLimit) as caught:
                    compare_patterns("", "a", Limits(max_work_units=budget))
                self.assertEqual(caught.exception.resource, "work_units")

    def test_work_unit_budget_bounds_dense_optional_chain(self):
        # The NFA stays within its state budget but naive subset expansion
        # would do millions of state visits. The declared work budget makes
        # this return quickly and honestly instead of taking many seconds.
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns(".{0,1024}", ".{0,1024}")
        self.assertEqual(caught.exception.resource, "work_units")
        smaller = compare_patterns(".{0,256}", ".{0,256}")
        self.assertEqual(smaller.status, "EQUIVALENT")

    def test_work_unit_budget_can_be_overridden(self):
        with self.assertRaises(ResourceLimit):
            compare_patterns(".{0,512}", ".{0,512}")
        result = compare_patterns(
            ".{0,512}",
            ".{0,512}",
            Limits(max_work_units=2_000_000),
        )
        self.assertEqual(result.status, "EQUIVALENT")

    def test_witness_replay_work_is_charged(self):
        # Hostile audit mutant: disabling the work charge inside the separate
        # membership replay survived the old suite. Pin the replay boundary.
        with self.assertRaises(ResourceLimit) as caught:
            compare_patterns("a\\*", "a.", Limits(max_work_units=270))
        self.assertEqual(caught.exception.resource, "work_units")
        result = compare_patterns("a\\*", "a.", Limits(max_work_units=271))
        self.assertEqual(result.status, "DIFFERENT")
        self.assertEqual(result.witness, b"a\x00")


if __name__ == "__main__":
    unittest.main()
