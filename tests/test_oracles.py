from __future__ import annotations

import random
import re
import unittest

from witness.automata import compare_patterns, compile_pattern, matches
from witness.errors import ResourceLimit
from tests.generators import generate_ab_pattern, generate_anchored_pattern, generate_pattern, random_input
from tests.support import first_python_difference, python_fullmatch, shortlex


class RandomizedOracleTests(unittest.TestCase):
    def test_random_patterns_nfa_matches_python_bytes_re(self):
        rng = random.Random(20261219)
        patterns = [generate_pattern(rng, depth=2) for _ in range(80)]
        patterns.extend(generate_anchored_pattern(rng, depth=2) for _ in range(40))
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                re.compile(pattern.encode("ascii"))
                nfa = compile_pattern(pattern)
                for _ in range(25):
                    data = random_input(rng)
                    with self.subTest(pattern=pattern, data=data):
                        self.assertEqual(matches(nfa, data), python_fullmatch(pattern, data))

    def test_random_ab_pattern_pairs_match_exhaustive_shortlex_oracle(self):
        rng = random.Random(48020)
        for pair_index in range(70):
            first = generate_ab_pattern(rng, depth=2)
            second = generate_ab_pattern(rng, depth=2)
            with self.subTest(pair=pair_index, first=first, second=second):
                try:
                    result = compare_patterns(first, second)
                except ResourceLimit as error:
                    self.fail(f"small generated pair hit a budget: {error}")
                if result.status == "DIFFERENT":
                    self.assertIn(result.accepted_by, ("first", "second"))
                    oracle = first_python_difference(first, second, b"ab", len(result.witness))
                    self.assertEqual(result.witness, oracle)
                    self.assertNotEqual(
                        python_fullmatch(first, result.witness),
                        python_fullmatch(second, result.witness),
                    )
                else:
                    self.assertEqual(result.status, "EQUIVALENT")
                    for candidate in shortlex(b"ab", 8):
                        self.assertEqual(
                            python_fullmatch(first, candidate),
                            python_fullmatch(second, candidate),
                            (first, second, candidate),
                        )

    def test_every_reported_witness_is_certified_by_python_re(self):
        pairs = (
            ("a*", "a+"),
            ("(ab)*", "(a|b)*"),
            ("[ab]{2,4}", "[ab]{3,4}"),
            ("ab|cd", "a(b|c)d"),
            ("[a-c]+", "[a-b]+"),
            ("a{2,3}", "aa(a|aa)?"),
            ("a?b?", "(a|b)?"),
            ("(a|b)*", "a*b*"),
            ("[^a]", "."),
            ("a\\*", "a."),
            ("a\\x00", "a."),
            ("[^\\x00-\\xff]", "a"),
        )
        for first, second in pairs:
            with self.subTest(first=first, second=second):
                result = compare_patterns(first, second)
                self.assertEqual(result.status, "DIFFERENT")
                first_accepts = python_fullmatch(first, result.witness)
                second_accepts = python_fullmatch(second, result.witness)
                self.assertNotEqual(first_accepts, second_accepts)
                self.assertEqual(result.accepted_by == "first", first_accepts)

    def test_random_identity_checks_do_not_produce_false_equivalent(self):
        rng = random.Random(777)
        for index in range(25):
            pattern = generate_ab_pattern(rng, depth=2)
            with self.subTest(index=index, pattern=pattern):
                result = compare_patterns(pattern, pattern)
                self.assertEqual(result.status, "EQUIVALENT")

    def test_depth3_random_patterns_with_escapes_negation_and_high_bytes(self):
        # Broader fixed-seed differential than the small depth-2 run above:
        # atoms include dot, negated classes, NUL, newline and 0xFF.
        rng = random.Random(31337)
        patterns = [generate_pattern(rng, depth=3) for _ in range(140)]
        patterns.extend((r"[^\x00-\x7f]+", r"(?:\xff|\x00){1,3}", r"(?:.|\n){0,2}[^a]"))
        inputs = []
        for _ in range(25):
            inputs.append(random_input(rng, max_length=12))
        accepting = 0
        rejecting = 0
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                re.compile(pattern.encode("ascii"), re.DOTALL)
                nfa = compile_pattern(pattern)
                for data in inputs:
                    expected = python_fullmatch(pattern, data)
                    actual = matches(nfa, data)
                    if expected:
                        accepting += 1
                    else:
                        rejecting += 1
                    self.assertEqual(actual, expected, (pattern, data))
        self.assertGreater(accepting, 0, "oracle comparison had no accepted inputs")
        self.assertGreater(rejecting, 0, "oracle comparison had no rejected inputs")

    def test_random_general_pairs_have_python_certified_witnesses(self):
        rng = random.Random(424243)
        differences = 0
        for pair_index in range(90):
            first = generate_pattern(rng, depth=2)
            second = generate_pattern(rng, depth=2)
            with self.subTest(pair=pair_index, first=first, second=second):
                try:
                    result = compare_patterns(first, second)
                except ResourceLimit as error:
                    self.fail(f"small general pair hit a budget: {error}")
                if result.status == "DIFFERENT":
                    differences += 1
                    first_accepts = python_fullmatch(first, result.witness)
                    second_accepts = python_fullmatch(second, result.witness)
                    self.assertNotEqual(first_accepts, second_accepts)
                    self.assertEqual(first_accepts, result.accepted_by == "first")
                else:
                    self.assertEqual(result.status, "EQUIVALENT")
                    for candidate in inputs_for_pair(rng):
                        self.assertEqual(
                            python_fullmatch(first, candidate),
                            python_fullmatch(second, candidate),
                            (first, second, candidate),
                        )
        self.assertGreater(differences, 0, "general pair oracle had no DIFFERENT cases")

    def test_dotall_oracle_self_check_catches_a_naive_matcher(self):
        # A known-bad instrument: Python re without DOTALL rejects newline for
        # dot, while the declared bytes semantics accept it. Our oracle must
        # report the true result and therefore disagree with the naive one.
        self.assertTrue(python_fullmatch(".", b"\n"))
        naive = re.compile(b".").fullmatch(b"\n") is not None
        self.assertFalse(naive)


def inputs_for_pair(rng: random.Random) -> list[bytes]:
    """Deterministic small input set for bounded EQUIVALENT cross-checks."""

    inputs = [b"", b"a", b"b", b"\x00", b"\xff", b"\n", b"ab", b"\x00\n", b"a\xff"]
    inputs.extend(random_input(rng, max_length=7) for _ in range(16))
    return inputs


if __name__ == "__main__":
    unittest.main()
