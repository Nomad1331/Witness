from __future__ import annotations

import unittest

from witness.automata import compile_pattern, matches
from witness.errors import PatternError, ResourceLimit
from witness.limits import Limits
from witness.parser import (
    ALL_BYTES,
    Alternation,
    CharSet,
    Concat,
    Empty,
    Repeat,
    parse,
)


class ParserShapeTests(unittest.TestCase):
    def test_empty_pattern_and_empty_group_are_epsilon(self):
        self.assertEqual(parse(""), Empty())
        self.assertEqual(parse("()"), Empty())
        self.assertEqual(parse("(?:)"), Empty())

    def test_literals_are_single_byte_charsets(self):
        self.assertEqual(parse("a"), CharSet(1 << ord("a")))
        self.assertEqual(parse("."), CharSet(ALL_BYTES))

    def test_concatenation_and_alternation_shapes(self):
        a, b, c, d = (CharSet(1 << ord(x)) for x in "abcd")
        self.assertEqual(parse("ab"), Concat((a, b)))
        self.assertEqual(parse("a|b"), Alternation((a, b)))
        self.assertEqual(parse("ab|cd"), Alternation((Concat((a, b)), Concat((c, d)))))
        self.assertEqual(parse("a(b|c)d"), Concat((a, Alternation((b, c)), d)))
        self.assertEqual(parse("a|"), Alternation((a, Empty())))
        self.assertEqual(parse("|a"), Alternation((Empty(), a)))
        self.assertEqual(parse("a||b"), Alternation((a, Empty(), b)))

    def test_quantifier_shapes(self):
        a = CharSet(1 << ord("a"))
        self.assertEqual(parse("a*"), Repeat(a, 0, None))
        self.assertEqual(parse("a+"), Repeat(a, 1, None))
        self.assertEqual(parse("a?"), Repeat(a, 0, 1))
        self.assertEqual(parse("a{0}"), Repeat(a, 0, 0))
        self.assertEqual(parse("a{3}"), Repeat(a, 3, 3))
        self.assertEqual(parse("a{2,}"), Repeat(a, 2, None))
        self.assertEqual(parse("a{2,5}"), Repeat(a, 2, 5))
        self.assertEqual(parse("a{02,003}"), Repeat(a, 2, 3))
        self.assertEqual(parse("a{0000000001}"), Repeat(a, 1, 1))

    def test_operator_precedence(self):
        a, b, c = (CharSet(1 << ord(x)) for x in "abc")
        self.assertEqual(parse("ab*"), Concat((a, Repeat(b, 0, None))))
        self.assertEqual(parse("a|bc"), Alternation((a, Concat((b, c)))))
        self.assertEqual(
            parse("ab|ac"),
            Alternation((Concat((a, b)), Concat((a, c)))),
        )

    def test_simple_escapes(self):
        expected = {
            r"\n": 0x0A,
            r"\r": 0x0D,
            r"\t": 0x09,
            r"\f": 0x0C,
            r"\v": 0x0B,
            r"\x00": 0x00,
            r"\x09": 0x09,
            r"\x7f": 0x7F,
            r"\xff": 0xFF,
            r"\\": 0x5C,
            r"\.": 0x2E,
            r"\*": 0x2A,
            r"\[": 0x5B,
            r"\]": 0x5D,
            r"\-": 0x2D,
            r"\^": 0x5E,
            r"\$": 0x24,
        }
        for pattern, byte in expected.items():
            with self.subTest(pattern=pattern):
                self.assertEqual(parse(pattern), CharSet(1 << byte))

    def test_classes(self):
        self.assertEqual(parse("[abc]"), CharSet(sum(1 << ord(x) for x in "abc")))
        self.assertEqual(parse("[a-c]"), CharSet(sum(1 << x for x in range(ord("a"), ord("c") + 1))))
        self.assertEqual(parse("[^a]"), CharSet(ALL_BYTES ^ (1 << ord("a"))))
        self.assertEqual(parse("[\\]\\-]"), CharSet((1 << ord("]")) | (1 << ord("-"))))
        self.assertEqual(parse("[\\x00-\\xff]"), CharSet(ALL_BYTES))
        self.assertEqual(parse("[^\\x00-\\xff]"), CharSet(0))
        self.assertEqual(parse("[a^]"), CharSet((1 << ord("a")) | (1 << ord("^"))))
        self.assertEqual(parse("[\\x61-\\x63]"), CharSet(sum(1 << x for x in range(97, 100))))

    def test_unknown_group_forms_are_unsupported(self):
        for pattern in (
            "(?=a)",
            "(?!a)",
            "(?<=a)",
            "(?<!a)",
            "(?P<x>a)",
            "(?>a)",
            "(?#x)",
            "(?i)a",
            "(?i:a)",
        ):
            with self.subTest(pattern=pattern):
                _raises_unsupported(self, pattern)

    def test_outer_anchors_are_zero_width_but_midpattern_ones_are_unsupported(self):
        for pattern, equivalent in (("^", ""), ("$", ""), ("^a$", "a"), ("a$", "a"), (r"\Aa\Z", "a"), ("^$", "")):
            with self.subTest(pattern=pattern):
                for data in (b"", b"a", b"1"):
                    self.assertEqual(matches(compile_pattern(pattern), data), matches(compile_pattern(equivalent), data))
        for pattern in ("a^", "(^a)", "(?:a$)", "a^b", r"a\A"):
            with self.subTest(pattern=pattern):
                _raises_unsupported(self, pattern)
        self.assertEqual(parse(r"\^"), CharSet(1 << ord("^")))
        self.assertEqual(parse(r"\$"), CharSet(1 << ord("$")))
        # A zero-width anchor cannot be quantified.
        for pattern in ("^*", "^*a", r"\A*"):
            with self.subTest(pattern=pattern):
                _raises_invalid(self, pattern)
        _raises_unsupported(self, "a$+")

    def test_byte_shorthands_expand_to_ascii_sets_and_other_escapes_are_unsupported(self):
        masks = {
            r"\d": range(0x30, 0x3A),
            r"\w": [*range(0x30, 0x3A), *range(0x41, 0x5B), *range(0x61, 0x7B), 0x5F],
            r"\s": [0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20],
        }
        for shorthand, members in masks.items():
            mask = sum(1 << byte for byte in members)
            self.assertEqual(parse(shorthand), CharSet(mask))
            self.assertEqual(parse(shorthand.upper()), CharSet(ALL_BYTES ^ mask))
            self.assertEqual(parse("[" + shorthand + "_]"), CharSet(mask | (1 << ord("_"))))
            self.assertEqual(parse("[^" + shorthand + "]"), parse(shorthand.upper()))
        self.assertEqual(parse(r"[\W\w]"), CharSet(ALL_BYTES))
        # Documented boundary: a shorthand contributes a set, not a range
        # endpoint; a raw trailing hyphen still must be escaped.
        _raises_invalid(self, r"[\d-]")
        for pattern in (r"\b", r"\B", r"\1", r"\u0041", r"\q", "\\ "):
            with self.subTest(pattern=pattern):
                _raises_unsupported(self, pattern)

    def test_stacked_lazy_and_possessive_quantifiers_are_unsupported(self):
        for pattern in ("a**", "a+*", "a??", "a*?", "a+?", "a*+", "a{2}?", "a{2}+", "a{2}{3}"):
            with self.subTest(pattern=pattern):
                _raises_unsupported(self, pattern)

    def test_invalid_forms_are_invalid(self):
        for pattern in (
            "*",
            "+",
            "?",
            "{2}",
            "a{}",
            "a{,2}",
            "a{2,x}",
            "a{2",
            "a{2,",
            "a{2,3",
            "a{3,2}",
            "(",
            "(a",
            "(a|",
            "a)",
            "(?:a",
            "[",
            "[a",
            "[]",
            "[^]",
            "[a-]",
            "[-a]",
            "[a-b-c]",
            "[z-a]",
            "[a-[b]",
            "[[]",
            "\\",
            r"\x",
            r"\x1",
            r"\xGG",
            "a]",
            "a}",
            "é",
            "a\tb",
        ):
            with self.subTest(pattern=pattern):
                _raises_invalid(self, pattern)

    def test_error_columns_are_one_based(self):
        error = _error(self, "ab(")
        self.assertEqual(error.code, "INVALID")
        self.assertEqual(error.column, 4)
        error = _error(self, "a**")
        self.assertEqual(error.code, "UNSUPPORTED")
        self.assertEqual(error.column, 3)
        error = _error(self, "a|^")
        self.assertEqual(error.code, "UNSUPPORTED")
        self.assertEqual(error.column, 3)

    def test_limits_raise_resource_limit_not_syntax_error(self):
        with self.assertRaises(ResourceLimit) as caught:
            parse("a" * 4097)
        self.assertEqual(caught.exception.resource, "pattern_chars")
        with self.assertRaises(ResourceLimit) as caught:
            parse("(" * 129 + "a" + ")" * 129)
        self.assertEqual(caught.exception.resource, "group_depth")
        with self.assertRaises(ResourceLimit) as caught:
            parse("a{1000000}")
        self.assertEqual(caught.exception.resource, "repeat_count")
        with self.assertRaises(ResourceLimit):
            parse("abcd", Limits(max_pattern_chars=3))
        with self.assertRaises(ResourceLimit):
            parse("(((a)))", Limits(max_group_depth=2))

    def test_limit_boundaries_are_exact(self):
        self.assertEqual(parse("(" * 128 + "a" + ")" * 128), CharSet(1 << ord("a")))
        self.assertEqual(parse("a" * 4096), Concat(tuple(CharSet(1 << ord("a")) for _ in range(4096))))

    def test_extreme_limits_overrides_still_raise_resource_limit(self):
        # Hostile audit: custom Limits must not escape as RecursionError or
        # Python's integer-string ValueError. Parser safety ceilings keep
        # these inside the documented ResourceLimit contract.
        with self.assertRaises(ResourceLimit) as caught:
            parse("(" * 250 + "a" + ")" * 250, Limits(max_group_depth=250))
        self.assertEqual(caught.exception.resource, "group_depth")
        with self.assertRaises(ResourceLimit) as caught:
            parse(
                "a{" + "9" * 4301 + "}",
                Limits(max_pattern_chars=5000, max_repeat_digits=5000),
            )
        self.assertEqual(caught.exception.resource, "repeat_count")


def _error(test: unittest.TestCase, pattern: str) -> PatternError:
    with test.assertRaises(PatternError) as caught:
        parse(pattern)
    return caught.exception


def _raises_invalid(test: unittest.TestCase, pattern: str) -> None:
    error = _error(test, pattern)
    test.assertEqual(error.code, "INVALID", f"{pattern!r}: {error}")


def _raises_unsupported(test: unittest.TestCase, pattern: str) -> None:
    error = _error(test, pattern)
    test.assertEqual(error.code, "UNSUPPORTED", f"{pattern!r}: {error}")


if __name__ == "__main__":
    unittest.main()
