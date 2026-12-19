from __future__ import annotations

import random
import re
import unittest

from witness.automata import compare_patterns, compile_pattern, matches
from witness.errors import ResourceLimit
from tests.generators import generate_ab_pattern, generate_pattern, random_input
from tests.support import first_python_difference, python_fullmatch, shortlex


class RandomizedOracleTests(unittest.TestCase):
    def test_random_patterns_nfa_matches_python_bytes_re(self):
        rng = random.Random(20261219)
        patterns = [generate_pattern(rng, depth=2) for _ in range(80)]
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


if __name__ == "__main__":
    unittest.main()

