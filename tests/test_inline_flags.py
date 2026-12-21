"""Inline-flag contract: ASCII `i` folding and DOTALL-relative `s` scoping.

Every accepted pattern is checked against Python's bytes ``re.fullmatch(...,
re.DOTALL)`` oracle on fixed, deterministic inputs. The final class is the
known-bad-red instrument: it shows that an interpreter which merely erases
flag syntax (the old behaviour) gets a concrete witness wrong.
"""

from __future__ import annotations

import re
import unittest

from witness.automata import compile_pattern, matches
from witness.errors import PatternError, ResourceLimit
from witness.parser import ALL_BYTES, CharSet, Concat, Empty, Repeat, parse
from tests.support import python_fullmatch, shortlex

LF = 0x0A


def _parse_error(pattern: str) -> PatternError:
    with unittest.TestCase().assertRaises(PatternError) as caught:
        parse(pattern)
    return caught.exception


def _fixed_inputs() -> list[bytes]:
    """Closed, sorted corpus: no random generator can move the goalposts."""

    inputs = {
        b"",
        b"a",
        b"A",
        b"b",
        b"B",
        b"abc",
        b"ABC",
        b"AbC",
        b"aBc",
        b"DEADBEEF",
        b"deadbeef",
        b"deadBEEF",
        b"hello",
        b"HELLO",
        b"World",
        b"a\nb",
        b"A\nB",
        b"\n",
        b"\r",
        b"a\n",
        b"\na",
        b"0",
        b"_",
        b"a_0",
        b"A_0",
        b"A0_z",
        b"[",
        b"\\",
        b".",
        b"\x00",
        b"\xff",
        b"\xc0\xe0",
        b"\xc0\xc0",
        b"\xe0\xe0",
        b"\xb5\xb5",
        b"\xd7\xf7",
        b"\xc0\xff",
    }
    inputs.update(shortlex(b"aAbB\n0_", 3))
    inputs.update(shortlex(b"\x00\xc0\xe0\xff", 2))
    return sorted(inputs, key=lambda value: (len(value), value))


FIXED_INPUTS = _fixed_inputs()

# Fixed matrix, not generated: literals, classes (positive/negative/range),
# escapes, quantifiers, grouping/alternation, global prefixes, scoped groups,
# nested/scoped negation, anchors, and LF-sensitive dot forms.
FIXED_PATTERNS = (
    "a",
    "A",
    "[a-z]+",
    "[A-Z]",
    "\\x41",
    "\\x61",
    ".",
    "(?i)a",
    "(?i)abc",
    "(?i)ABC",
    "(?i)[a-z]+",
    "(?i)[A-Z]",
    "(?i)[a-f0-9]+",
    "(?i)[^a-c]",
    "(?i)[^A-Z]",
    "(?i)[a-cx-z]",
    "(?i)[\\x61-\\x63]",
    "(?i)[\\x41-\\x43]",
    "(?i)\\x41\\x61",
    "(?i)\\x41|\\x61",
    "(?i)\\.\\[\\]",
    "(?i)\\d\\w\\s",
    "(?i)\\W",
    "(?i)\\S",
    "(?i)\\D",
    "(?i)hello|WORLD",
    "(?i)(?:ab|CD)+",
    "(?i)[a-z]{2,3}",
    "(?i)[a-z]*",
    "(?i)[a-z]?A",
    "(?i)a{1,2}B",
    "(?i)[\\x00-\\xff]",
    "(?i)\\xC0\\xE0",
    "(?i)\\xB5\\xD7",
    "(?i)(?:)",
    "(?i)",
    "(?s)a.b",
    "(?s)a.b$",
    "(?s).",
    "(?s:.)",
    "(?s:.)*",
    "(?i:.)",
    "(?i:.)*",
    "(?is)a.b",
    "(?si)A.B",
    "(?is:.)",
    "(?si:.)+",
    "(?i)(?s)a.b",
    "(?s)(?i)A.B",
    "(?i)(?i)A",
    "(?ii:a)",
    "(?i:a)b",
    "(?i:a)b|C",
    "(?i:a|b)c",
    "(?i:ab|cd)e",
    "(?i:[a-z]{2,3})",
    "(?i:[^A-Z]+)",
    "(?i:\\x41\\x61)",
    "(?i:\\.)",
    "(?i:a(?-i:b)c)",
    "(?i:a(?-i:b)c)+",
    "(?i:a(?-i:[a-c])d)",
    "(?i:ab(?-s:.)cd)",
    "x(?i:a|b)y",
    "(?i:a(?-s:.)b)",
    "(?i-s:.)",
    "(?i-s:.)*",
    "(?-i:a)",
    "(?-s:.)",
    "(?-s:.)+",
    "(?s-i:a)",
    "(?-is:a)",
    "(?i-s:A)",
    "(?i-s:[a-z])",
    "(?i)^abc$",
    "(?i)\\Aa\\Z",
    "(?i)(?s)^abc$",
)


def _disagreements(pattern: str, inputs=FIXED_INPUTS) -> list[bytes]:
    compiled = compile_pattern(pattern)
    return [data for data in inputs if python_fullmatch(pattern, data) != matches(compiled, data)]


def _naive_without_flags(pattern: str) -> str:
    """The old, deliberately wrong reading: erase flags and fold nothing."""

    stripped = re.sub(r"\(\?[is]+(?:-[is]+)?:", "(?:", pattern)
    result = re.sub(r"\(\?[is]+\)", "", stripped)
    # Also erase purely negated scoped prefixes such as `(?-s:...)`.
    return re.sub(r"\(\?-[is]+:", "(?:", result)


class InlineFlagShapeTests(unittest.TestCase):
    def test_global_and_scoped_i_fold_ascii_letters_in_charsets(self):
        folded_a = CharSet((1 << ord("a")) | (1 << ord("A")))
        folded_range = parse("[a-cA-C]")
        for pattern in ("(?i)a", "(?i:A)", "(?i)\\x61", "(?i)\\x41", "(?i)[a]", "(?i)[A]"):
            with self.subTest(pattern=pattern):
                self.assertEqual(parse(pattern), folded_a)
        for pattern in ("(?i)[a-c]", "(?i:[a-c])", "(?i)[A-C]", "(?i:[A-C])", "(?i)[a-cA-C]"):
            with self.subTest(pattern=pattern):
                self.assertEqual(parse(pattern), folded_range)
        self.assertEqual(parse("(?i)[a-f0-9]+"), parse("(?i:[a-f0-9])+"))

    def test_negated_classes_fold_after_complement(self):
        self.assertEqual(parse("(?i)[^a]"), CharSet(ALL_BYTES ^ ((1 << ord("a")) | (1 << ord("A")))))
        self.assertEqual(parse("(?i:[^A])"), parse("(?i)[^a]"))
        self.assertEqual(parse("(?i)[^a-c]"), parse("[^a-cA-C]"))
        # ASCII folding is exhaustive: every byte except both cases is kept.
        self.assertEqual(parse("(?i)[^\\x00-\\xff]"), CharSet(0))
        self.assertEqual(parse("(?i)[\\x00-\\xff]"), CharSet(ALL_BYTES))
        # Shorthands already contain both ASCII cases, and complements stay put.
        self.assertEqual(parse("(?i)\\w"), parse("\\w"))
        self.assertEqual(parse("(?i)\\W"), parse("\\W"))
        self.assertEqual(parse("(?i)\\d"), parse("\\d"))
        self.assertEqual(parse("(?i)\\s"), parse("\\s"))

    def test_folding_is_exactly_ascii_and_never_latin1_unicode_casefolding(self):
        for pattern in ("(?i)\\xC0", "(?i)\\xE0", "(?i)\\xB5", "(?i)\\xD7", "(?i)\\xFF"):
            with self.subTest(pattern=pattern):
                plain = pattern.replace("(?i)", "")
                self.assertEqual(parse(pattern), parse(plain))
        for pattern in ("(?i)[0-9_.]", "(?i)[\\]\\-]", "(?i)\\n\\r\\t\\f\\v", "(?i)[^A-Za-z]"):
            with self.subTest(pattern=pattern):
                plain = pattern.replace("(?i)", "")
                self.assertEqual(parse(pattern), parse(plain))

    def test_scoped_i_is_isolated_and_nested_negation_restores_state(self):
        a_folded = parse("(?i:a)")
        b_plain = CharSet(1 << ord("b"))
        self.assertEqual(parse("(?i:a)b"), Concat((a_folded, b_plain)))
        self.assertEqual(parse("(?i:a)b"), parse("(?i:a)(?:b)"))
        self.assertEqual(parse("(?i:a(?-i:b)c)"), Concat((a_folded, b_plain, parse("(?i:c)"))))
        self.assertEqual(parse("(?i:a(?-i:b)c)"), parse("(?i:a)b(?i:c)"))
        c_plain = CharSet(1 << ord("c"))
        a_plain = CharSet(1 << ord("a"))
        b_folded = parse("(?i:b)")
        self.assertEqual(parse("a(?i:b)c"), Concat((a_plain, b_folded, c_plain)))
        # A scoped group does not leak into its following sibling.
        self.assertNotEqual(parse("(?i:a)b"), parse("(?i:ab)"))

    def test_global_flags_apply_to_the_whole_expression_and_preserve_anchors(self):
        self.assertEqual(parse("(?i)ab|cd"), parse("(?i:ab|cd)"))
        self.assertEqual(parse("(?i)abc"), parse("(?i:abc)"))
        self.assertEqual(parse("(?i)(?s)a.b"), parse("(?is:a.b)"))
        self.assertEqual(parse("(?i)(?i)a"), parse("(?i:a)"))
        self.assertEqual(parse("(?i)"), Empty())
        self.assertEqual(parse("(?i)"), parse(""))
        folded_abc = parse("(?i:abc)")
        self.assertEqual(folded_abc, Concat(tuple(parse("(?i:" + ch + ")") for ch in "abc")))
        self.assertEqual(parse("(?i)^abc$"), Concat((Empty(), *folded_abc.parts, Empty())))
        self.assertEqual(parse("(?i)\\Aa\\Z"), Concat((Empty(), parse("(?i:a)"), Empty())))
        self.assertEqual(parse("(?i)(?s)^abc$"), parse("(?i)^abc$"))

    def test_s_scoping_is_relative_to_the_external_dotall_oracle(self):
        self.assertEqual(parse("."), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?s)."), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?s:.)"), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?i:.)"), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?is:.)"), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?-s:.)"), CharSet(ALL_BYTES ^ (1 << LF)))
        self.assertEqual(parse("(?i-s:.)"), CharSet(ALL_BYTES ^ (1 << LF)))
        self.assertEqual(parse("(?s-i:.)"), CharSet(ALL_BYTES))
        self.assertEqual(parse("(?i:a(?-s:.)b)"), Concat((parse("(?i:a)"), parse("(?-s:.)"), parse("(?i:b)"))))
        self.assertEqual(parse("(?-s:.)*"), Repeat(parse("(?-s:.)"), 0, None))

    def test_unsupported_inline_flags_are_typed_unsupported(self):
        for pattern in (
            "(?m)a", "(?x)a", "(?a)a", "(?L)a", "(?u)a",
            "(?im)a", "(?ms)a", "(?mx)a", "(?i-m:a)", "(?-m:a)",
            "(?i:a)(?m:a)", "(?:a(?x:b))", "(?isx:a)", "(?iL:a)",
        ):
            with self.subTest(pattern=pattern):
                error = _parse_error(pattern)
                self.assertEqual(error.code, "UNSUPPORTED", f"{pattern!r}: {error}")
        # Existing non-flag extension groups keep their typed UNSUPPORTED code.
        for pattern in ("(?=a)", "(?!a)", "(?<=a)", "(?<!a)", "(?P<x>a)", "(?>a)", "(?#x)"):
            with self.subTest(pattern=pattern):
                self.assertEqual(_parse_error(pattern).code, "UNSUPPORTED")

    def test_global_flags_after_the_start_are_typed_unsupported_not_silently_scoped(self):
        for pattern in ("a(?i)b", "ab(?s)", "a|(?i)b", "(?:a(?i)b)", "(?i:a)(?i)b", "(?i:)(?s)a"):
            with self.subTest(pattern=pattern):
                self.assertEqual(_parse_error(pattern).code, "UNSUPPORTED")

    def test_malformed_and_conflicting_flags_are_typed_invalid(self):
        for pattern in (
            "(?i", "(?i-", "(?i:a", "(?i-:a)", "(?i-i:a)", "(?is-s:a)",
            "(?--i:a)", "(?i--s:a)", "(?-i-i:a)", "(?i-s-i:a)",
            "(?-i)a", "(?i-s)a", "(?-s).", "(?s)(?-s).",
            "(?i:?)", "(?i:*)", "(?i:{1})", "(?i:a))", "(?i:))",
        ):
            with self.subTest(pattern=pattern):
                error = _parse_error(pattern)
                self.assertEqual(error.code, "INVALID", f"{pattern!r}: {error}")

    def test_flag_groups_still_respect_group_depth_and_cannot_be_quantified_globally(self):
        self.assertEqual(parse("(?i:" * 128 + "a" + ")" * 128), parse("(?i:a)"))
        with self.assertRaises(ResourceLimit) as caught:
            parse("(?i:" * 129 + "a" + ")" * 129)
        self.assertEqual(caught.exception.resource, "group_depth")
        with self.assertRaises(PatternError) as caught:
            parse("(?i)*a")
        self.assertEqual(caught.exception.code, "INVALID")


class FixedDifferentialInlineFlagTests(unittest.TestCase):
    """Frozen pattern x input matrix against Python bytes re.fullmatch(..., DOTALL)."""

    def test_fixed_matrix_matches_python_bytes_re_fullmatch_dotall(self):
        for pattern in FIXED_PATTERNS:
            with self.subTest(pattern=pattern):
                self.assertEqual(_disagreements(pattern), [], f"pattern {pattern!r}")

    def test_each_single_byte_atom_agrees_over_all_256_bytes(self):
        patterns = (
            "a", "A", "Z", "z", "[a-f]", "[A-F]", "[^a-f]", "[^A-F]",
            "[a-cA-C]", "\\x41", "\\x61", "\\xC0", "\\xE0", "\\xB5", "\\xD7",
            "\\w", "\\W", "\\d", "\\D", "\\s", "\\S", ".",
            "(?i)a", "(?i)A", "(?i)z", "(?i)Z", "(?i)[a-f]", "(?i)[A-F]",
            "(?i)[^a-f]", "(?i)[^A-F]", "(?i)[a-cA-C]", "(?i)\\x41", "(?i)\\x61",
            "(?i)\\xC0", "(?i)\\xE0", "(?i)\\xB5", "(?i)\\xD7",
            "(?i)\\w", "(?i)\\W", "(?i)\\d", "(?i)\\D", "(?i)\\s", "(?i)\\S",
            "(?i).", "(?s).", "(?s:.)", "(?i:.)", "(?is:.)",
            "(?-s:.)", "(?i-s:.)", "(?s-i:.)",
        )
        corpus = [bytes([byte]) for byte in range(256)]
        for pattern in patterns:
            with self.subTest(pattern=pattern):
                self.assertEqual(_disagreements(pattern, corpus), [])

    def test_structural_witnesses_for_each_supported_flag_form(self):
        # Literal, global, scoped, inherited, and nested-off folding.
        witnesses = (
            ("(?i)abc", b"AbC", True),
            ("(?i:abc)", b"AbC", True),
            ("(?i:a)b", b"Ab", True),
            ("(?i:a)b", b"AB", False),
            ("(?i:a(?-i:b)c)", b"AbC", True),
            ("(?i:a(?-i:b)c)", b"ABC", False),
            ("(?i:a(?-i:b)c)", b"abc", True),
            ("(?i:a(?-i:b)c)", b"aBc", False),
            # Ranges, complements, and escapes fold; non-letters do not.
            ("(?i)[a-f0-9]+", b"DEADBEEF", True),
            ("(?i)[a-f0-9]+", b"GHI", False),
            ("(?i)[a-f0-9]+", b"deadBEEF", True),
            ("(?i)[^a-c]+", b"ABC", False),
            ("(?i)[^a-c]+", b"XYZ", True),
            ("(?i)\\x41\\x61", b"Aa", True),
            ("(?i)\\xC0", b"\xe0", False),
            ("(?i)\\xC0", b"\xc0", True),
            # `s` starts on (external DOTALL) and can only be turned off in scope.
            ("(?s).", b"\n", True),
            ("(?s:.)", b"\n", True),
            ("(?s-i:.)", b"\n", True),
            ("(?-s:.)", b"\n", False),
            ("(?-s:.)", b"A", True),
            ("(?i-s:.)", b"\n", False),
            ("(?i:a(?-s:.)b)", b"A\nB", False),
            ("(?i:a(?-s:.)b)", b"A\rB", True),
            # Global flags compose at the start; anchors survive the prefix.
            ("(?i)(?s)^abc$", b"ABC", True),
            ("(?i)\\Aa\\Z", b"A", True),
            ("(?i)\\Aa\\Z", b"Aa", False),
        )
        for pattern, data, expected in witnesses:
            with self.subTest(pattern=pattern, data=data):
                self.assertEqual(python_fullmatch(pattern, data), expected)
                self.assertEqual(matches(compile_pattern(pattern), data), expected)


class KnownBadRedInlineFlagTests(unittest.TestCase):
    """Self-check: a naive flag-erasing interpreter must be caught red.

    ``_naive_without_flags`` models the pre-feature engine: it drops the flag
    syntax and therefore evaluates the remaining expression with no folding
    and with dot still matching LF. Each fixed witness below is accepted or
    rejected differently by that naive language and by the Python oracle.
    If this class ever became green for the naive side, the differential tests
    above would not be testing anything about flags.
    """

    KNOWN_BAD = (
        ("(?i:[a-f0-9]+)", b"DEADBEEF"),
        ("(?i)a(?-i:b)c", b"AbC"),
        ("(?i:a(?-i:b)c)", b"AbC"),
        ("(?i-s:.)", b"\n"),
        ("(?-s:.)", b"\n"),
        ("(?i:ab(?-s:.)cd)", b"ab\ncd"),
    )

    def test_naive_interpreter_without_flags_differs_at_every_fixed_witness(self):
        for pattern, witness in self.KNOWN_BAD:
            with self.subTest(pattern=pattern, witness=witness):
                naive = _naive_without_flags(pattern)
                self.assertNotEqual(naive, pattern)
                oracle = python_fullmatch(pattern, witness)
                naive_result = matches(compile_pattern(naive), witness)
                self.assertNotEqual(
                    naive_result,
                    oracle,
                    f"known-bad instrument failed to be red for {pattern!r} on {witness!r}",
                )
                # The real parser follows the oracle, not the naive reading.
                self.assertEqual(matches(compile_pattern(pattern), witness), oracle)

    def test_known_bad_red_is_observed_through_the_shared_mismatch_helper(self):
        # The helper returns the witness when the language disagrees with the
        # oracle. For the known-bad language this is the oracle-vs-naive check.
        for pattern, witness in self.KNOWN_BAD:
            with self.subTest(pattern=pattern, witness=witness):
                naive = _naive_without_flags(pattern)
                flagged_oracle = _oracle(pattern, witness)
                naive_oracle = _oracle(naive, witness)
                self.assertNotEqual(flagged_oracle, naive_oracle)
                self.assertIn(witness, _oracle_disagreements(pattern, naive, [witness]))
                self.assertEqual(_disagreements(pattern, [witness]), [])
                self.assertTrue(matches(compile_pattern(naive), witness) != flagged_oracle)


def _oracle(pattern: str, data: bytes) -> bool:
    return re.fullmatch(pattern.encode("ascii"), data, re.DOTALL) is not None


def _oracle_disagreements(first: str, second: str, inputs) -> list[bytes]:
    return [data for data in inputs if _oracle(first, data) != _oracle(second, data)]


if __name__ == "__main__":
    unittest.main()
