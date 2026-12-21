from __future__ import annotations

import unittest

from witness.automata import compile_pattern, matches
from tests.support import python_fullmatch, shortlex


def _small_inputs():
    inputs = {
        b"",
        b"a",
        b"b",
        b"ab",
        b"ba",
        b"aab",
        b"abab",
        b"a*b",
        b"a\nb",
        b"\x00",
        b"\xff",
        b"\n",
        b" ",
        b"a b",
        b"A",
        b"12",
        b"123",
        b"a1",
        b"A_9",
        b"  a",
        b"\t\r\n",
        b"\x0b\x0c",
        b"\x00a\xff",
    }
    inputs.update(shortlex(b"ab\n", 4))
    return sorted(inputs, key=lambda value: (len(value), value))


class MembershipAgainstPythonTests(unittest.TestCase):
    """For every accepted pattern, NFA membership must agree with Python bytes re."""

    PATTERNS = (
        "",
        "()",
        "(?:)",
        "a",
        "b",
        ".",
        "[ab]",
        "[a-b]",
        "[^a]",
        "[^ab]",
        "[^\\x00-\\xff]",
        "[\\x00-\\xff]",
        "[a^]",
        "[\\]\\-]",
        "\\n",
        "\\x00",
        "\\xff",
        "a|",
        "|a",
        "a||b",
        "a*",
        "a+",
        "a?",
        "a{0}",
        "a{1}",
        "a{2}",
        "a{0,2}",
        "a{1,2}",
        "a{2,3}",
        "ab",
        "a|b",
        "(a|b)",
        "(?:a|b)",
        "(a|b)*",
        "(a|b)+",
        "(a|b)?",
        "(a|b){2}",
        "(a|b){1,3}",
        "(ab)*",
        "(ab)+",
        "ab|cd",
        "a(b|c)d",
        "a?b?",
        "a?b+",
        "a*b*",
        "(a*b*)*",
        "(a?)*",
        "(a*)*",
        "(a|)*",
        "(a|aa)*",
        "(a|b)*a",
        "(a|b)*a(a|b)",
        "[ab]*a[ab]{2}",
        "[^a]*",
        "[^a]+",
        ".+",
        ".*",
        "(.|a)*",
        "((a|b)*)*",
        "(?:ab|a)*",
        "a?b?c?",
        "a?b?c?d?",
        "[a-c]{1,2}",
        "[^a-c]{2}",
        "\\x00|\\x01|\\xff",
        "\\x00*\\xff?",
        "a\\nb",
        "a\\x00?b",
        "[^\\n]*",
        "\\d",
        "\\d+",
        "\\D",
        "\\w+",
        "\\W",
        "\\s+",
        "\\S",
        "[\\dA-F]+",
        "[^\\d]+",
        "[\\W_]+",
        "^\\d+$",
        "\\A\\w+\\Z",
    )

    @classmethod
    def setUpClass(cls):
        cls.inputs = _small_inputs()

    def test_nfa_membership_agrees_with_python_re(self):
        for pattern in self.PATTERNS:
            with self.subTest(pattern=pattern):
                try:
                    nfa = compile_pattern(pattern)
                except Exception as error:  # pragma: no cover - failure reporting
                    self.fail(f"could not compile accepted pattern {pattern!r}: {error!r}")
                for data in self.inputs:
                    with self.subTest(pattern=pattern, data=data):
                        expected = python_fullmatch(pattern, data)
                        self.assertEqual(matches(nfa, data), expected)

    def test_empty_language_matches_nothing(self):
        nfa = compile_pattern("[^\\x00-\\xff]")
        for data in (b"", b"a", b"\x00", b"\xff", bytes(range(256))):
            self.assertFalse(matches(nfa, data))

    def test_dot_matches_every_byte_including_newline_and_nul(self):
        nfa = compile_pattern(".")
        for value in range(256):
            self.assertTrue(matches(nfa, bytes((value,))), f"byte {value}")
        self.assertFalse(matches(nfa, b""))
        self.assertFalse(matches(nfa, b"ab"))

    def test_full_match_is_implicit(self):
        nfa = compile_pattern("a")
        self.assertTrue(matches(nfa, b"a"))
        self.assertFalse(matches(nfa, b"aa"))
        self.assertFalse(matches(nfa, b"ba"))
        self.assertFalse(matches(nfa, b""))

    def test_nullable_repeat_and_nested_epsilon_cycles_terminate(self):
        cases = {
            "(a?)*": {b"", b"a", b"aa", b"aaa"},
            "(a*)*": {b"", b"a", b"aa", b"aaa"},
            "(())*": {b""},
            "(?:|a)*": {b"", b"a", b"aa", b"aaa"},
            "(a|)*": {b"", b"a", b"aa", b"aaa"},
        }
        for pattern, accepted in cases.items():
            nfa = compile_pattern(pattern)
            for data in (b"", b"a", b"aa", b"aaa", b"b"):
                self.assertEqual(matches(nfa, data), data in accepted, (pattern, data))


if __name__ == "__main__":
    unittest.main()
