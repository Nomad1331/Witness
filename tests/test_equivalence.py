from __future__ import annotations

import unittest

from witness.automata import compare_patterns, compile_pattern, matches
from witness.errors import InternalInvariantError
from tests.support import first_python_difference, python_fullmatch, shortlex


class EquivalenceVerdictTests(unittest.TestCase):
    EQUIVALENT_PAIRS = (
        ("a", "a"),
        ("", "()"),
        ("a|b", "[ab]"),
        ("a|b|c", "[a-c]"),
        ("a", "(?:a)"),
        ("a|a", "a"),
        ("a?", "a|"),
        ("a?", "a{0,1}"),
        ("a+", "a{1,}"),
        ("a*", "a{0,}"),
        ("a{0}", ""),
        ("a{0,0}", "()"),
        ("a{2}", "aa"),
        ("a{2,}", "aaa*"),
        ("a{2,4}", "aa(a|aa)?"),
        ("a*", "(a*)*"),
        ("a*", "(a?)*"),
        ("a*", "(a|a)*"),
        ("(ab)*", "(?:ab)*"),
        ("(a|b)*", "(a*b*)*"),
        ("(a|b)+", "[ab][ab]*"),
        ("x", "\\x78"),
        ("[a-c]", "[abc]"),
        ("[^a]", "[\\x00-\\x60\\x62-\\xff]"),
        ("[^\\x00-\\xff]", "[^\\x00-\\xff]a?"),
        (".", "[\\x00-\\xff]"),
        ("[^a]", "[^a]"),
        ("a\\*", "a\\x2a"),
        ("[\\]\\-]", "[\\x5d\\x2d]"),
        ("(a|b){0,2}", "()|a|b|aa|ab|ba|bb"),
    )

    DIFFERENT_CASES = (
        # first, second, expected shortest witness, accepting side, alphabet for oracle
        ("a*", "a+", b"", "first", "ab"),
        ("a+", "a*", b"", "second", "ab"),
        ("(a|b)?", "(a|b)", b"", "first", "ab"),
        ("(ab)*", "(a|b)*", b"a", "second", "ab"),
        ("[ab]{2,4}", "[ab]{3,4}", b"aa", "first", "ab"),
        ("ab|cd", "a(b|c)d", b"ab", "first", "abcd"),
        ("[a-c]+", "[a-b]+", b"c", "first", "abc"),
        ("a{2,3}", "aa(a|aa)?", b"aaaa", "second", "a"),
        ("a?b?", "(a|b)?", b"ab", "first", "ab"),
        ("", "a?", b"a", "second", "a"),
        ("(a|b)*", "a*b*", b"ba", "first", "ab"),
        ("a*b*", "(a|b)*", b"ba", "second", "ab"),
        ("[^a]", ".", b"a", "second", "a\u0000b"),
        ("a\\*", "a.", b"a\x00", "second", "a\u0000*"),
        ("a\\x00", "a.", b"a\x01", "second", "a\u0000\u0001"),
        (
            "[\\x80-\\xff]{0,3}[\\x00-\\xff]{0,4}",
            "[\\x00-\\xff]{0,4}",
            b"\x80\x00\x00\x00\x00",
            "first",
            b"\x00\x80",
        ),
        ("(a|b)*a[ab]{7}", "(a|b)*a[ab]{8}", b"aaaaaaaa", "first", "ab"),
        ("[a-b]", "[a-c]", b"c", "second", "abc"),
        ("a?", "", b"a", "first", "a"),
        ("a{2,}", "a*", b"", "second", "a"),
        ("a{2,}", "a+", b"a", "second", "a"),
        ("a{0,2}", "a?", b"aa", "first", "a"),
        ("[^a]", "[^b]", b"a", "second", "ab"),
        ("a|b", "ab", b"a", "first", "ab"),
        ("a{2,4}", "a{2,3}", b"aaaa", "first", "a"),
        ("ab|a.b", "ab", b"a\x00b", "first", "ab\u0000"),
        ("[^\\x00-\\xff]", "a", b"a", "second", "a"),
        ("[^\\x00-\\xff]", "()", b"", "second", "\u0000"),
    )

    def test_equivalent_pairs_return_no_witness(self):
        for first, second in self.EQUIVALENT_PAIRS:
            with self.subTest(first=first, second=second):
                result = compare_patterns(first, second)
                self.assertEqual(result.status, "EQUIVALENT")
                self.assertIsNone(result.witness)
                self.assertIsNone(result.accepted_by)
                self.assertIsNotNone(result.stats)
                self.assertEqual(result.stats.product_states * 256, result.stats.transitions_checked)

    def test_different_pairs_return_exact_shortest_witness_and_side(self):
        for first, second, expected, side, _alphabet in self.DIFFERENT_CASES:
            with self.subTest(first=first, second=second):
                result = compare_patterns(first, second)
                self.assertEqual(result.status, "DIFFERENT")
                self.assertEqual(result.witness, expected)
                self.assertEqual(result.accepted_by, side)
                first_accepts = python_fullmatch(first, result.witness)
                second_accepts = python_fullmatch(second, result.witness)
                self.assertNotEqual(first_accepts, second_accepts)
                self.assertEqual(first_accepts, side == "first")
                first_nfa = compile_pattern(first)
                second_nfa = compile_pattern(second)
                self.assertNotEqual(matches(first_nfa, result.witness), matches(second_nfa, result.witness))

    def test_witnesses_are_minimal_shortlex_against_independent_python_oracle(self):
        for first, second, expected, _side, alphabet in self.DIFFERENT_CASES:
            with self.subTest(first=first, second=second):
                oracle = first_python_difference(first, second, alphabet, len(expected))
                self.assertEqual(oracle, expected)

    def test_full_byte_order_for_short_witnesses(self):
        # Exhaustively check all 65,793 strings of length <= 2 over the entire byte
        # alphabet for selected pairs, so no hidden byte-order witness is skipped.
        pairs = (
            ("a*", "a+"),
            ("a\\*", "a."),
            ("a\\x00", "a."),
            ("[^a]", "."),
            ("a?b?", "(a|b)?"),
        )
        for first, second in pairs:
            with self.subTest(first=first, second=second):
                result = compare_patterns(first, second)
                self.assertEqual(result.status, "DIFFERENT")
                oracle = first_python_difference(first, second, bytes(range(256)), len(result.witness))
                self.assertEqual(result.witness, oracle)

    def test_equivalence_holds_over_bounded_python_re_enumeration(self):
        for first, second in self.EQUIVALENT_PAIRS:
            with self.subTest(first=first, second=second):
                for candidate in shortlex(b"ab", 8):
                    self.assertEqual(
                        python_fullmatch(first, candidate),
                        python_fullmatch(second, candidate),
                        (first, second, candidate),
                    )

    def test_stats_are_consistent(self):
        result = compare_patterns("a|b", "[ab]")
        stats = result.stats
        self.assertIsNotNone(stats)
        self.assertGreaterEqual(stats.product_states, 1)
        self.assertGreaterEqual(stats.dfa_states_first, 1)
        self.assertGreaterEqual(stats.dfa_states_second, 1)
        self.assertGreaterEqual(stats.nfa_states_first, 2)
        self.assertGreaterEqual(stats.nfa_states_second, 2)
        self.assertGreaterEqual(stats.transitions_checked, 256)

    def test_different_initial_acceptance_has_no_transition_work(self):
        result = compare_patterns("", "a")
        self.assertEqual(result.status, "DIFFERENT")
        self.assertEqual(result.witness, b"")
        self.assertEqual(result.accepted_by, "first")
        self.assertEqual(result.stats.transitions_checked, 0)
        self.assertEqual(result.stats.product_states, 1)

    def test_symmetry_of_witness_and_side(self):
        for first, second, expected, side, _alphabet in self.DIFFERENT_CASES:
            with self.subTest(first=first, second=second):
                forward = compare_patterns(first, second)
                backward = compare_patterns(second, first)
                self.assertEqual(forward.witness, backward.witness)
                self.assertEqual(forward.witness, expected)
                self.assertNotEqual(forward.accepted_by, backward.accepted_by)

    def test_compare_is_deterministic(self):
        for _ in range(5):
            first = compare_patterns("(a|b)*", "a*b*")
            second = compare_patterns("(a|b)*", "a*b*")
            self.assertEqual(first, second)

    def test_normalise_nothing_shortcut_cannot_hide_a_difference(self):
        # Two strings that differ by reordering are not the same language.
        result = compare_patterns("ab", "ba")
        self.assertEqual(result.status, "DIFFERENT")
        self.assertEqual(result.witness, b"ab")
        self.assertEqual(result.accepted_by, "first")

    def test_internal_witness_check_is_present(self):
        # White-box proof that verification is wired: corrupt acceptance is caught.
        from witness import automata

        original = automata._simulate
        try:
            automata._simulate = lambda nfa, data, work=None: True
            with self.assertRaises(InternalInvariantError):
                automata.compare_patterns("a", "b")
        finally:
            automata._simulate = original

    def test_ff_byte_is_decision_relevant_in_dfa_search(self):
        # Hostile audit mutant: dropping the 0xFF DFA edge survived the old
        # suite. These pairs require the highest byte to change the verdict.
        cases = (
            ("[\\x00-\\xfe]", "[\\x00-\\xff]", b"\xff", "second"),
            ("\\xfe|\\xff", "\\xfe", b"\xff", "first"),
        )
        for first, second, expected, side in cases:
            with self.subTest(first=first, second=second):
                result = compare_patterns(first, second)
                self.assertEqual(result.status, "DIFFERENT")
                self.assertEqual(result.witness, expected)
                self.assertEqual(result.accepted_by, side)
                self.assertNotEqual(
                    python_fullmatch(first, result.witness),
                    python_fullmatch(second, result.witness),
                )


if __name__ == "__main__":
    unittest.main()
