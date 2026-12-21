"""Recursive-descent parser for the closed regex fragment in docs/SPEC.md."""

from __future__ import annotations

from dataclasses import dataclass
import string

from .errors import PatternError, ResourceLimit
from .limits import DEFAULT_LIMITS, Limits

ALL_BYTES = (1 << 256) - 1
_PUNCTUATION = frozenset(string.punctuation)
_SIMPLE_ESCAPES = {"n": 0x0A, "r": 0x0D, "t": 0x09, "f": 0x0C, "v": 0x0B}
_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")
_ATOMS_END = frozenset("|)")
_SAFE_MAX_GROUP_DEPTH = 128
_SAFE_MAX_REPEAT_DIGITS = 18

# Python's bytes-regex shorthands are ASCII byte sets.  Keeping the masks here
# makes them ordinary 256-bit CharSet atoms in the same automaton engine.
_DIGIT_MASK = sum(1 << byte for byte in range(0x30, 0x3A))
_WORD_MASK = (
    _DIGIT_MASK
    | sum(1 << byte for byte in range(0x41, 0x5B))
    | sum(1 << byte for byte in range(0x61, 0x7B))
    | (1 << 0x5F)
)
_SPACE_MASK = sum(1 << byte for byte in (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20))
_SHORTHAND_MASKS = {
    "d": _DIGIT_MASK,
    "D": ALL_BYTES ^ _DIGIT_MASK,
    "w": _WORD_MASK,
    "W": ALL_BYTES ^ _WORD_MASK,
    "s": _SPACE_MASK,
    "S": ALL_BYTES ^ _SPACE_MASK,
}


@dataclass(frozen=True, slots=True)
class Empty:
    """The language containing only the empty string."""


@dataclass(frozen=True, slots=True)
class CharSet:
    """A one-byte atom; bit b is set when byte b is accepted."""

    mask: int


@dataclass(frozen=True, slots=True)
class Concat:
    parts: tuple["Node", ...]


@dataclass(frozen=True, slots=True)
class Alternation:
    parts: tuple["Node", ...]


@dataclass(frozen=True, slots=True)
class Repeat:
    child: "Node"
    low: int
    high: int | None


Node = Empty | CharSet | Concat | Alternation | Repeat


class Parser:
    """Parse one pattern; the input must already be a Python str of ASCII text."""

    def __init__(self, text: str, limits: Limits = DEFAULT_LIMITS):
        if not isinstance(text, str):
            raise TypeError("pattern must be str")
        if len(text) > limits.max_pattern_chars:
            raise ResourceLimit(
                f"pattern is {len(text)} characters; the length budget is {limits.max_pattern_chars}",
                resource="pattern_chars",
            )
        for index, char in enumerate(text):
            value = ord(char)
            if value < 0x20 or value > 0x7E:
                raise PatternError(
                    f"raw character U+{value:04X} is not printable ASCII; use an escape such as \\xHH",
                    column=index + 1,
                    code="INVALID",
                )
        self.text = text
        self.length = len(text)
        self.pos = 0
        self.limits = limits
        # Python has a finite call stack and an int-string conversion ceiling.
        # Keep extreme custom Limits values from turning a documented
        # ResourceLimit into an uncaught RecursionError or ValueError.
        self.max_group_depth = min(limits.max_group_depth, _SAFE_MAX_GROUP_DEPTH)
        self.max_repeat_digits = min(limits.max_repeat_digits, _SAFE_MAX_REPEAT_DIGITS)

    def parse(self) -> Node:
        node = self._parse_alternation(0)
        if self.pos != self.length:
            char = self.text[self.pos]
            raise PatternError(
                f"unmatched {char!r} at column {self.pos + 1}",
                column=self.pos + 1,
                code="INVALID",
            )
        return node

    def _peek(self) -> str | None:
        return self.text[self.pos] if self.pos < self.length else None

    def _parse_alternation(self, depth: int) -> Node:
        parts = [self._parse_concatenation(depth)]
        while self._peek() == "|":
            self.pos += 1
            parts.append(self._parse_concatenation(depth))
        if len(parts) == 1:
            return parts[0]
        return Alternation(tuple(parts))

    def _parse_concatenation(self, depth: int) -> Node:
        parts: list[Node] = []
        while self.pos < self.length and self.text[self.pos] not in _ATOMS_END:
            parts.append(self._parse_repetition(depth))
        if not parts:
            return Empty()
        if len(parts) == 1:
            return parts[0]
        return Concat(tuple(parts))

    def _parse_repetition(self, depth: int) -> Node:
        atom = self._parse_atom(depth)
        char = self._peek()
        if char in ("*", "+", "?", "{"):
            low, high = self._parse_quantifier()
            following = self._peek()
            if following in ("*", "+", "?", "{"):
                raise PatternError(
                    "stacked, lazy, or possessive quantifiers are outside the supported fragment",
                    column=self.pos + 1,
                    code="UNSUPPORTED",
                )
            return Repeat(atom, low, high)
        return atom

    def _parse_quantifier(self) -> tuple[int, int | None]:
        char = self._peek()
        start = self.pos
        if char == "*":
            self.pos += 1
            return 0, None
        if char == "+":
            self.pos += 1
            return 1, None
        if char == "?":
            self.pos += 1
            return 0, 1

        # char is "{"
        self.pos += 1
        low = self._parse_number()
        next_char = self._peek()
        if next_char == "}":
            self.pos += 1
            return low, low
        if next_char != ",":
            raise PatternError(
                "expected ',' or '}' in counted quantifier",
                column=self.pos + 1,
                code="INVALID",
            )
        self.pos += 1
        if self._peek() == "}":
            self.pos += 1
            return low, None
        high = self._parse_number()
        if self._peek() != "}":
            raise PatternError(
                "counted quantifier is missing its closing '}'",
                column=self.pos + 1,
                code="INVALID",
            )
        self.pos += 1
        if high < low:
            raise PatternError(
                f"repeat range lower bound {low} exceeds upper bound {high}",
                column=start + 1,
                code="INVALID",
            )
        return low, high

    def _parse_number(self) -> int:
        start = self.pos
        while self.pos < self.length and self.text[self.pos].isdigit():
            self.pos += 1
        if self.pos == start:
            raise PatternError(
                "expected a decimal number in counted quantifier",
                column=self.pos + 1,
                code="INVALID",
            )
        raw = self.text[start : self.pos]
        significant = raw.lstrip("0") or "0"
        if len(significant) > self.max_repeat_digits:
            raise ResourceLimit(
                f"repeat count at column {start + 1} exceeds the {self.max_repeat_digits}-digit budget",
                resource="repeat_count",
            )
        return int(significant)

    def _parse_atom(self, depth: int) -> Node:
        char = self._peek()
        if char is None:
            raise PatternError("unexpected end of pattern", column=self.pos + 1, code="INVALID")
        if char == "(":
            opening = self.pos
            self.pos += 1
            if self._peek() == "?":
                if self.text.startswith("?:", self.pos):
                    self.pos += 2
                else:
                    raise PatternError(
                        "lookaround, named, atomic, flag, and comment groups are outside the supported fragment",
                        column=self.pos + 1,
                        code="UNSUPPORTED",
                    )
            depth += 1
            if depth > self.max_group_depth:
                raise ResourceLimit(
                    f"group nesting exceeds the depth budget ({self.max_group_depth})",
                    resource="group_depth",
                )
            node = self._parse_alternation(depth)
            if self._peek() != ")":
                raise PatternError(
                    f"unclosed group (opened at column {opening + 1})",
                    column=self.pos + 1,
                    code="INVALID",
                )
            self.pos += 1
            return node
        if char == "[":
            return self._parse_class()
        if char == ".":
            self.pos += 1
            return CharSet(ALL_BYTES)
        if char == "\\":
            if depth == 0 and self.pos == 0 and self.text.startswith("\\A", self.pos):
                self.pos += 2
                self._reject_quantified_anchor()
                return Empty()
            if depth == 0 and self.pos + 2 == self.length and self.text.startswith("\\Z", self.pos):
                self.pos += 2
                return Empty()
            return CharSet(self._parse_escape_mask())
        if char in ("^", "$"):
            at_start = depth == 0 and self.pos == 0
            at_end = depth == 0 and self.pos == self.length - 1
            if (char == "^" and at_start) or (char == "$" and at_end):
                self.pos += 1
                self._reject_quantified_anchor()
                return Empty()
            raise PatternError(
                "anchors are only accepted at the outer pattern's start/end; mid-pattern anchors are outside the supported fragment (escape the byte to match it)",
                column=self.pos + 1,
                code="UNSUPPORTED",
            )
        if char in ("*", "+", "?", "{"):
            raise PatternError(
                f"quantifier {char!r} has no preceding atom",
                column=self.pos + 1,
                code="INVALID",
            )
        if char in ("]", "}"):
            raise PatternError(
                f"unescaped {char!r} is not valid here; escape it to match the literal byte",
                column=self.pos + 1,
                code="INVALID",
            )
        self.pos += 1
        return CharSet(1 << ord(char))

    def _reject_quantified_anchor(self) -> None:
        if self._peek() in ("*", "+", "?", "{"):
            raise PatternError(
                "a zero-width anchor cannot be quantified",
                column=self.pos + 1,
                code="INVALID",
            )

        # Shorthands are byte sets, not literals; normal escapes collapse to a
        # one-bit mask so both paths share the same CharSet representation.
    def _parse_escape_mask(self) -> int:
        if self.pos + 1 < self.length and self.text[self.pos + 1] in _SHORTHAND_MASKS:
            mask = _SHORTHAND_MASKS[self.text[self.pos + 1]]
            self.pos += 2
            return mask
        return 1 << self._parse_escape()

    def _parse_escape(self) -> int:
        start = self.pos
        self.pos += 1
        if self.pos >= self.length:
            raise PatternError(
                "trailing backslash has nothing to escape",
                column=start + 1,
                code="INVALID",
            )
        char = self.text[self.pos]
        self.pos += 1
        if char in _SIMPLE_ESCAPES:
            return _SIMPLE_ESCAPES[char]
        if char == "x":
            if self.pos + 2 > self.length:
                raise PatternError(
                    "\\x escape needs exactly two hexadecimal digits",
                    column=start + 1,
                    code="INVALID",
                )
            digits = self.text[self.pos : self.pos + 2]
            if any(digit not in _HEX_DIGITS for digit in digits):
                raise PatternError(
                    "\\x escape needs exactly two hexadecimal digits",
                    column=start + 1,
                    code="INVALID",
                )
            self.pos += 2
            return int(digits, 16)
        if char in _PUNCTUATION:
            return ord(char)
        raise PatternError(
            f"escape \\{char} is outside the supported fragment",
            column=start + 1,
            code="UNSUPPORTED",
        )

        # A class is a union of byte sets; shorthand members contribute whole
        # masks, while raw/escaped single bytes may still form an inclusive range.
    def _parse_class(self) -> Node:
        opening = self.pos
        self.pos += 1
        negate = False
        if self._peek() == "^":
            negate = True
            self.pos += 1
        if self._peek() == "]":
            raise PatternError(
                "empty character class; to include ']' use \\]",
                column=self.pos + 1,
                code="INVALID",
            )
        mask = 0
        while True:
            if self._peek() is None:
                raise PatternError(
                    f"unclosed character class (opened at column {opening + 1})",
                    column=self.pos + 1,
                    code="INVALID",
                )
            if self._peek() == "]":
                self.pos += 1
                break
            if (
                self._peek() == "\\"
                and self.pos + 1 < self.length
                and self.text[self.pos + 1] in _SHORTHAND_MASKS
            ):
                # Shorthand inside brackets is a set member, never a range
                # endpoint. Consume it directly so the range logic only sees bytes.
                mask |= _SHORTHAND_MASKS[self.text[self.pos + 1]]
                self.pos += 2
                continue
            first = self._parse_class_item()
            if (
                self._peek() == "-"
                and self.pos + 1 < self.length
                and self.text[self.pos + 1] != "]"
            ):
                hyphen = self.pos
                self.pos += 1
                second = self._parse_class_item()
                if first > second:
                    raise PatternError(
                        f"reversed character range {first:02X}-{second:02X} at column {hyphen + 1}",
                        column=hyphen + 1,
                        code="INVALID",
                    )
                mask |= ((1 << (second - first + 1)) - 1) << first
            else:
                mask |= 1 << first
        if negate:
            mask = ALL_BYTES ^ mask
        return CharSet(mask)

    def _parse_class_item(self) -> int:
        char = self._peek()
        if char is None:
            raise PatternError("unexpected end of character class", column=self.pos + 1, code="INVALID")
        if char == "\\":
            return self._parse_escape()
        if char == "-":
            raise PatternError(
                "raw '-' in a character class is only a range operator; escape it as \\- to match a hyphen",
                column=self.pos + 1,
                code="INVALID",
            )
        if char in ("[", "]"):
            raise PatternError(
                f"raw {char!r} inside a character class is not supported here; escape it",
                column=self.pos + 1,
                code="INVALID",
            )
        self.pos += 1
        return ord(char)


def parse(text: str, limits: Limits = DEFAULT_LIMITS) -> Node:
    """Parse *text* into an AST or raise PatternError / ResourceLimit."""

    return Parser(text, limits).parse()
