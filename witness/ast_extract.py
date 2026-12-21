"""Read-only extraction of a literal regex from Python source.

This module never imports or executes the analysed file.  It parses the file
with :mod:`ast`, finds one top-level function, and accepts exactly one direct
call to ``re.compile``, ``re.fullmatch`` or ``re.match`` whose pattern is a
string/bytes literal and whose flags are statically known ``re.DOTALL`` and/or
``re.ASCII``.

Witness matches bytes as Python's bytes ``re`` does with ``re.DOTALL`` and
ASCII shorthand classes.  Extracted Python ``str`` patterns are therefore
normalised to those semantics:

* without ``re.DOTALL``, an unescaped ``.`` outside a character class becomes
  ``[^\\n]`` (Python's dot does not match a newline), while a dot in an
  inline ``(?s)``/``(?s:...)`` region stays ``.`` and one in a
  ``(?-s:...)`` region excludes newline; with ``re.DOTALL`` the initial state
  is dot-all instead. Inline ``(?i)``/``(?s)`` groups are passed through
  unchanged to the Witness parser, which handles them;
* with ``re.ASCII`` (or for bytes patterns, where shorthand classes are always
  ASCII) ``\\d``/``\\w``/``\\s`` and their uppercase complements keep their
  Witness meaning.  Without ``re.ASCII`` a ``str`` pattern using those
  shorthands has Unicode semantics over bytes 0x80-0xFF that Witness cannot
  represent, so extraction fails loudly with ``UNSUPPORTED_UNICODE``.

All extraction failures raise :class:`ExtractionError` (a typed
``WitnessError``); the CLI maps them to exit status 2.
"""

from __future__ import annotations

import ast
from dataclasses import dataclass, field
from pathlib import Path
import re as _re

from .errors import WitnessError

__all__ = ["ExtractionError", "ExtractedRegex", "extract_regex", "extract_regex_from_file"]


_REGEX_CALLS = frozenset({"compile", "fullmatch", "match"})
_DOTALL = int(_re.DOTALL)
_ASCII = int(_re.ASCII)
_SUPPORTED_MASK = _DOTALL | _ASCII
_SUPPORTED_FLAGS = {
    "DOTALL": _DOTALL,
    "S": _DOTALL,
    "ASCII": _ASCII,
    "A": _ASCII,
    "NOFLAG": 0,
}
_FLAG_NAMES = {_DOTALL: "DOTALL", _ASCII: "ASCII"}
_KNOWN_UNSUPPORTED_FLAGS = frozenset(
    {
        "IGNORECASE",
        "I",
        "LOCALE",
        "L",
        "MULTILINE",
        "M",
        "UNICODE",
        "U",
        "VERBOSE",
        "X",
        "TEMPLATE",
        "T",
        "DEBUG",
    }
)
_SHORTHANDS = frozenset("dDwWsS")


class ExtractionError(WitnessError):
    """A typed, user-facing failure to extract a single literal Python regex."""

    def __init__(
        self,
        message: str,
        *,
        code: str = "INVALID_SOURCE",
        path: str | None = None,
        function: str | None = None,
    ):
        super().__init__(message)
        self.message = message
        self.code = code.upper()
        self.path = path
        self.function = function


@dataclass(frozen=True, slots=True)
class ExtractedRegex:
    """The single regex call found in one Python function.

    ``literal`` is the exact string/bytes value written in the call;
    ``pattern`` is that value translated to Witness's byte full-match
    semantics and is what the CLI feeds to the existing engine.
    """

    pattern: str
    literal: str
    flags: tuple[str, ...]
    flag_value: int
    path: str
    function: str
    call: str
    is_bytes: bool = False


def _error(
    code: str, message: str, *, path: str | None = None, function: str | None = None
) -> ExtractionError:
    return ExtractionError(message, code=code, path=path, function=function)


def _split_spec(spec: str) -> tuple[str, str]:
    if not isinstance(spec, str):
        raise _error("INVALID_SPEC", "source specification must be a string 'PATH:FUNCTION'")
    path_text, separator, function = spec.rpartition(":")
    if not separator or not path_text or not function:
        raise _error(
            "INVALID_SPEC",
            f"expected 'PATH:FUNCTION', got {spec!r}",
        )
    if not function.isidentifier():
        raise _error(
            "INVALID_SPEC",
            f"function name {function!r} is not a Python identifier in {spec!r}",
            path=path_text,
            function=function,
        )
    return path_text, function


def _dotted_name(node: ast.AST) -> str | None:
    parts: list[str] = []
    current: ast.AST = node
    while isinstance(current, ast.Attribute):
        parts.append(current.attr)
        current = current.value
    if not isinstance(current, ast.Name):
        return None
    parts.append(current.id)
    return ".".join(reversed(parts))


@dataclass
class _Imports:
    # local name -> True when it names the standard re module / RegexFlag.
    regex_namespaces: set[str] = field(default_factory=set)
    # local bare alias -> canonical re callable name.
    calls: dict[str, str] = field(default_factory=dict)
    # local bare alias -> canonical flag name.
    flags: dict[str, str] = field(default_factory=dict)

    def collect(self, tree: ast.AST) -> None:
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "re":
                        self.regex_namespaces.add(alias.asname or "re")
            elif isinstance(node, ast.ImportFrom):
                if node.level != 0 or node.module != "re":
                    continue
                for alias in node.names:
                    local = alias.asname or alias.name
                    if alias.name in _REGEX_CALLS:
                        self.calls[local] = alias.name
                    elif alias.name in _SUPPORTED_FLAGS or alias.name in _KNOWN_UNSUPPORTED_FLAGS:
                        self.flags[local] = alias.name
                    elif alias.name == "RegexFlag":
                        self.regex_namespaces.add(local)


def _iter_own_scope(node: ast.AST):
    """Yield nodes of a function without entering nested scopes."""

    yield node
    for child in ast.iter_child_nodes(node):
        if isinstance(child, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda, ast.ClassDef)):
            continue
        yield from _iter_own_scope(child)


def _resolve_call_name(call: ast.Call, imports: _Imports) -> str | None:
    function = call.func
    if isinstance(function, ast.Name):
        return imports.calls.get(function.id)
    if isinstance(function, ast.Attribute) and isinstance(function.value, ast.Name):
        if function.value.id in imports.regex_namespaces and function.attr in _REGEX_CALLS:
            return function.attr
    return None


def _flag_error(node: ast.AST, message: str, imports: _Imports) -> ExtractionError:
    name = _dotted_name(node)
    if name is not None:
        message = f"{message} (got {name})"
    return _error("UNSUPPORTED_FLAG", message)


def _parse_flags(node: ast.AST, imports: _Imports) -> int:
    """Return the integer re flag value of a static, supported flag expression."""

    if isinstance(node, ast.Constant):
        value = node.value
        if type(value) is bool:
            raise _flag_error(node, "regex flags must be a static combination of re.DOTALL and re.ASCII", imports)
        if type(value) is int:
            if value < 0 or (value & ~_SUPPORTED_MASK):
                unsupported = value & ~_SUPPORTED_MASK
                raise _error(
                    "UNSUPPORTED_FLAG",
                    "unsupported regex flag bits "
                    f"{unsupported} (0x{unsupported:x}); only re.DOTALL and re.ASCII are supported",
                )
            return value
        raise _flag_error(node, "regex flags must be a static combination of re.DOTALL and re.ASCII", imports)
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.BitOr):
        return _parse_flags(node.left, imports) | _parse_flags(node.right, imports)
    if isinstance(node, ast.Name):
        canonical = imports.flags.get(node.id)
        if canonical is None:
            raise _error(
                "DYNAMIC_BRANCHING",
                "regex flags are not static: dynamic flags or branching flag selection are unsupported "
                f"(got {node.id}); only re.DOTALL and re.ASCII are supported",
            )
        return _canonical_flag_value(canonical, node.id)
    if isinstance(node, ast.Attribute):
        dotted = _dotted_name(node)
        if dotted is not None:
            pieces = dotted.split(".")
            if pieces[0] in imports.regex_namespaces:
                attribute = pieces[-1]
                if attribute in _SUPPORTED_FLAGS:
                    return _canonical_flag_value(attribute, dotted)
                if attribute in _KNOWN_UNSUPPORTED_FLAGS:
                    raise _error(
                        "UNSUPPORTED_FLAG",
                        f"unsupported regex flag {dotted}; only re.DOTALL and re.ASCII are supported",
                    )
                raise _error(
                    "UNSUPPORTED_FLAG",
                    f"unrecognised regex flag {dotted}; only re.DOTALL and re.ASCII are supported",
                )
            if len(pieces) == 2 and pieces[0] in imports.flags | {"re", "RegexFlag"}:
                raise _flag_error(
                    node,
                    "dynamic flag expression is unsupported; only static re.DOTALL and re.ASCII are supported",
                    imports,
                )
        raise _error(
            "DYNAMIC_BRANCHING",
            "regex flags are not static: dynamic flags or branching flag selection are unsupported; "
            "only re.DOTALL and re.ASCII are supported",
        )
    if isinstance(node, (ast.IfExp, ast.BoolOp, ast.Compare, ast.Call, ast.NamedExpr)):
        raise _error(
            "DYNAMIC_BRANCHING",
            "regex flags are not static: dynamic flags or branching flag selection are unsupported; "
            "only re.DOTALL and re.ASCII are supported",
        )
    raise _flag_error(
        node, "regex flags must be a static combination of re.DOTALL and re.ASCII", imports
    )


def _canonical_flag_value(canonical: str, shown: str) -> int:
    if canonical in _SUPPORTED_FLAGS:
        return _SUPPORTED_FLAGS[canonical]
    if canonical in _KNOWN_UNSUPPORTED_FLAGS:
        raise _error(
            "UNSUPPORTED_FLAG",
            f"unsupported regex flag {shown}; only re.DOTALL and re.ASCII are supported",
        )
    # ``from re import *`` can expose names outside the explicit allow-list.
    raise _error(
        "UNSUPPORTED_FLAG",
        f"unsupported regex flag {shown}; only re.DOTALL and re.ASCII are supported",
    )


def _literal_pattern(node: ast.AST) -> tuple[str, bool]:
    """Return (literal text, is_bytes) or raise a typed extraction error."""

    if not isinstance(node, ast.Constant):
        kind = type(node).__name__
        if isinstance(node, ast.IfExp):
            detail = "conditional expression (branching pattern selection)"
        elif isinstance(node, ast.JoinedStr):
            detail = "f-string (dynamic interpolation)"
        elif isinstance(node, ast.Name):
            detail = f"variable {node.id!r} (dynamic pattern)"
        else:
            detail = kind
        raise _error(
            "DYNAMIC_BRANCHING",
            "regex pattern is not a single literal at the call site: "
            f"got {detail}; dynamic pattern construction and branching are unsupported",
        )
    value = node.value
    if isinstance(value, str):
        return value, False
    if isinstance(value, bytes):
        try:
            return value.decode("ascii"), True
        except UnicodeDecodeError as exc:
            raise _error(
                "UNSUPPORTED_PATTERN",
                "bytes regex literals containing non-ASCII byte values are unsupported: the AST "
                "does not preserve whether the byte was written as an escape or as raw text",
            ) from exc
    raise _error(
        "UNSUPPORTED_PATTERN",
        f"regex pattern literal must be str or bytes, got {type(value).__name__}",
    )


def _normalise_pattern(literal: str, flag_value: int, is_bytes: bool) -> str:
    """Translate a Python literal pattern to Witness's byte full-match fragment."""

    if any(ord(char) > 0x7F for char in literal):
        raise _error(
            "UNSUPPORTED_PATTERN",
            "pattern contains raw non-ASCII characters, which the Witness fragment cannot represent; "
            "write them as byte escapes such as \\xNN",
        )
    dotall = bool(flag_value & _DOTALL)
    ascii_shorthands = bool(flag_value & _ASCII) or is_bytes
    output: list[str] = []
    shorthands: set[str] = set()
    in_class = False
    class_first = False
    dotall_stack: list[bool] = []
    index = 0
    length = len(literal)
    while index < length:
        char = literal[index]
        if char == "\\":
            if index + 1 < length:
                escaped = literal[index + 1]
                if escaped in _SHORTHANDS:
                    shorthands.add(escaped)
                output.append(char)
                output.append(escaped)
                index += 2
            else:
                output.append(char)
                index += 1
            class_first = False
            continue
        if in_class:
            output.append(char)
            if char == "]" and not class_first:
                in_class = False
            elif char == "^" and class_first:
                # A leading '^' negates the class; a following ']' is still literal.
                pass
            else:
                class_first = False
            index += 1
            continue
        if char == "[":
            in_class = True
            class_first = True
            output.append(char)
        elif char == "(" and index + 1 < length and literal[index + 1] == "?":
            parsed = _inline_flags(literal, index)
            if parsed is None:
                dotall_stack.append(dotall)
                output.append(char)
            else:
                end, terminator, enabled, disabled = parsed
                if terminator == ")":
                    # Global flags such as (?i), (?s) or (?is) do not open a group.
                    if "s" in enabled:
                        dotall = True
                    if "s" in disabled:
                        dotall = False
                else:
                    # Scoped flags such as (?s:...) or (?-s:...) last until ')'
                    # and nest like any other parenthesised expression.
                    dotall_stack.append(dotall)
                    if "s" in enabled:
                        dotall = True
                    if "s" in disabled:
                        dotall = False
                output.append(literal[index : end + 1])
                index = end + 1
                continue
        elif char == "(":
            dotall_stack.append(dotall)
            output.append(char)
        elif char == ")":
            output.append(char)
            if dotall_stack:
                dotall = dotall_stack.pop()
        elif char == ".":
            output.append("." if dotall else "[^\\n]")
        else:
            output.append(char)
        index += 1
    if shorthands and not ascii_shorthands:
        used = ", ".join("\\" + name for name in sorted(shorthands))
        raise _error(
            "UNSUPPORTED_UNICODE",
            f"str pattern uses {used} without re.ASCII; Python's Unicode shorthand semantics over "
            "bytes 0x80-0xFF differ from Witness, so pass re.ASCII explicitly or use bytes literals",
        )
    return "".join(output)


def _inline_flags(
    literal: str, opening: int
) -> tuple[int, str, set[str], set[str]] | None:
    """Parse a Python inline flag group starting at ``opening`` ('(').

    Return ``(end_index, terminator, enabled, disabled)`` for ``(?flags)`` and
    ``(?flags-flags:`` groups, or ``None`` for every other parenthesised form.
    """

    index = opening + 2
    enabled: set[str] = set()
    disabled: set[str] = set()
    saw_flag = False
    saw_dash = False
    while index < len(literal) and literal[index] not in ":)":
        char = literal[index]
        if char == "-":
            if saw_dash:
                return None
            saw_dash = True
        elif char in "aiLmsux":
            saw_flag = True
            (disabled if saw_dash else enabled).add(char)
        else:
            return None
        index += 1
    if index >= len(literal) or not saw_flag:
        return None
    return index, literal[index], enabled, disabled


def _call_argument(
    call: ast.Call,
    *,
    positional_index: int,
    keyword: str,
    label: str,
) -> ast.AST | None:
    for keyword_node in call.keywords:
        if keyword_node.arg is None:
            raise _error(
                "DYNAMIC_BRANCHING",
                f"regex call uses **kwargs for {label}; dynamic arguments are unsupported",
            )
    matches = [keyword_node for keyword_node in call.keywords if keyword_node.arg == keyword]
    positional = call.args[positional_index] if len(call.args) > positional_index else None
    if matches and positional is not None:
        raise _error(
            "UNSUPPORTED_CALL",
            f"regex call passes {label} both positionally and by keyword",
        )
    if matches:
        return matches[0].value
    return positional


def _extract_from_call(call: ast.Call, name: str, imports: _Imports) -> tuple[str, int, bool]:
    if any(isinstance(argument, ast.Starred) for argument in call.args):
        raise _error(
            "DYNAMIC_BRANCHING",
            f"re.{name} call uses *args; dynamic arguments are unsupported",
        )
    if any(keyword_node.arg is None for keyword_node in call.keywords):
        raise _error(
            "DYNAMIC_BRANCHING",
            f"re.{name} call uses **kwargs; dynamic arguments are unsupported",
        )
    allowed_keywords = {"pattern", "flags"}
    if name in ("match", "fullmatch"):
        allowed_keywords.add("string")
    for keyword_node in call.keywords:
        if keyword_node.arg not in allowed_keywords:
            raise _error(
                "UNSUPPORTED_CALL",
                f"unsupported keyword argument {keyword_node.arg!r} in re.{name} call",
            )
    pattern_node = _call_argument(
        call, positional_index=0, keyword="pattern", label="the regex pattern"
    )
    if pattern_node is None:
        raise _error(
            "DYNAMIC_BRANCHING",
            f"re.{name} call has no pattern; a single literal regex is required",
        )
    flags_node = _call_argument(
        call, positional_index=2 if name in ("match", "fullmatch") else 1, keyword="flags", label="flags"
    )
    # Reject excess positional arguments instead of silently ignoring them.
    maximum = 3 if name in ("match", "fullmatch") else 2
    if len(call.args) > maximum:
        raise _error(
            "UNSUPPORTED_CALL",
            f"re.{name} call has {len(call.args)} positional arguments; at most {maximum} are valid",
        )
    if flags_node is None:
        flag_value = 0
    else:
        flag_value = _parse_flags(flags_node, imports)
    literal, is_bytes = _literal_pattern(pattern_node)
    return literal, flag_value, is_bytes


def extract_regex_from_file(path: str | Path, function: str) -> ExtractedRegex:
    """Extract the one literal regex from top-level ``function`` in ``path``.

    The file is only read and parsed; it is never imported or executed.
    """

    path_text = str(path)
    try:
        source = Path(path).read_text(encoding="utf-8-sig")
    except (OSError, UnicodeError, ValueError) as exc:
        raise _error(
            "SOURCE_UNREADABLE",
            f"cannot read Python source {path_text!r}: {type(exc).__name__}: {exc}",
            path=path_text,
            function=function,
        ) from exc
    try:
        tree = ast.parse(source, filename=path_text)
    except (SyntaxError, ValueError, MemoryError, RecursionError) as exc:
        detail = getattr(exc, "msg", str(exc))
        line = getattr(exc, "lineno", None)
        where = f" at line {line}" if line is not None else ""
        raise _error(
            "SOURCE_SYNTAX",
            f"cannot parse Python source{where}: {type(exc).__name__}: {detail}",
            path=path_text,
            function=function,
        ) from exc

    definitions = [
        node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)) and node.name == function
    ]
    if not definitions:
        available = sorted(
            {
                node.name
                for node in tree.body
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
            }
        )
        listed = ", ".join(available) if available else "(none)"
        raise _error(
            "FUNCTION_NOT_FOUND",
            f"no top-level function named {function!r} in {path_text!r}; top-level functions: {listed}",
            path=path_text,
            function=function,
        )
    if len(definitions) > 1:
        raise _error(
            "AMBIGUOUS_FUNCTION",
            f"{len(definitions)} top-level definitions named {function!r} in {path_text!r}; "
            "refusing to guess which one defines the regex",
            path=path_text,
            function=function,
        )
    definition = definitions[0]
    imports = _Imports()
    imports.collect(tree)
    calls: list[tuple[ast.Call, str]] = []
    for node in _iter_own_scope(definition):
        if isinstance(node, ast.Call):
            name = _resolve_call_name(node, imports)
            if name is not None:
                calls.append((node, name))
    if not calls:
        raise _error(
            "NO_REGEX_CALL",
            f"function {function!r} in {path_text!r} has no direct call to re.compile, "
            "re.fullmatch or re.match",
            path=path_text,
            function=function,
        )
    if len(calls) > 1:
        lines = sorted(
            {
                getattr(call, "lineno", 0)
                for call, _name in calls
            }
        )
        where = ", ".join(str(line) for line in lines)
        raise _error(
            "DYNAMIC_BRANCHING",
            f"function {function!r} contains {len(calls)} regex calls (lines {where}); "
            "multiple or branching pattern selection is unsupported, exactly one literal regex is required",
            path=path_text,
            function=function,
        )
    call, name = calls[0]
    try:
        literal, flag_value, is_bytes = _extract_from_call(call, name, imports)
        pattern = _normalise_pattern(literal, flag_value, is_bytes)
    except ExtractionError as error:
        if error.path is None:
            error.path = path_text
        if error.function is None:
            error.function = function
        raise
    flags = tuple(_FLAG_NAMES[bit] for bit in sorted(_FLAG_NAMES) if flag_value & bit)
    return ExtractedRegex(
        pattern=pattern,
        literal=literal,
        flags=flags,
        flag_value=flag_value,
        path=path_text,
        function=function,
        call=name,
        is_bytes=is_bytes,
    )


def extract_regex(spec: str) -> ExtractedRegex:
    """Extract from a ``PATH:FUNCTION`` specification (split at the last colon)."""

    path_text, function = _split_spec(spec)
    return extract_regex_from_file(path_text, function)
