"""Command-line interface for Witness."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import sys

from . import __version__
from .automata import (
    Comparison,
    DirectionOutcome,
    DirectionalSearch,
    ScopedSearch,
    compare_compiled,
    compile_pattern,
    find_directional_witnesses,
    find_scoped_witness,
)
from .errors import InternalInvariantError, PatternError, ResourceLimit
from .limits import DEFAULT_LIMITS


_HELP_EPILOG = """\
Pattern fragment: full-match over bytes 0x00-0xFF.
  atoms      literal, escape, ., [class], (...), (?:...)
  operators  *  +  ?  {m}  {m,}  {m,n}
  escapes    \\n \\r \\t \\f \\v \\xHH and \\ before ASCII punctuation
  excluded   anchors, lookaround, backrefs, shorthands, flags, raw non-ASCII
Dot matches every byte including newline. Anchors are unnecessary because
full-match is implicit; escape ^ or $ to match the literal byte.

Exit status: 0 EQUIVALENT, 1 DIFFERENT, 2 INVALID/UNSUPPORTED/usage, 3 UNDECIDED, 4 INTERNAL ERROR.
UNDECIDED covers NFA/DFA/product/work-unit budgets.
Use --printable or --within PATTERN to also search for a distinguishing input
inside a practical scope. The default global witness is unchanged.
Use --directions to report the shortest OLD_ONLY and NEW_ONLY witnesses
(pattern 1 is old, pattern 2 is new) in addition to the usual result.

Options may appear before or after the patterns. Patterns that begin with '-'
are accepted; if a pattern is an option name or assignment (--json, --help,
--version, --directions, --printable, --within, --within=PATTERN, --max-* or
--max-*=VALUE), put it after an explicit '--' terminator.
"""


def _positive_int(text: str) -> int:
    try:
        value = int(text, 10)
    except ValueError as exc:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {text!r}") from exc
    if value <= 0:
        raise argparse.ArgumentTypeError(f"expected a positive integer, got {text!r}")
    return value


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="witness",
        add_help=False,
        description=(
            "Prove two regular expressions accept the same byte strings, "
            "or print the shortest witness accepted by exactly one."
        ),
        epilog=_HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("--help", action="help", help="show this help and exit")
    parser.add_argument("first", metavar="PATTERN1", help="first regex in the supported fragment")
    parser.add_argument("second", metavar="PATTERN2", help="second regex in the supported fragment")
    parser.add_argument("--json", action="store_true", help="emit one JSON result on stdout")
    parser.add_argument(
        "--directions",
        action="store_true",
        help="also report shortest OLD_ONLY and NEW_ONLY witnesses (pattern 1 old, pattern 2 new)",
    )
    scope_group = parser.add_mutually_exclusive_group()
    scope_group.add_argument(
        "--printable",
        action="store_true",
        help="also look for the shortest witness made only of printable ASCII 0x20-0x7E",
    )
    scope_group.add_argument(
        "--within",
        metavar="PATTERN",
        help="also look for the shortest witness accepted by this scope pattern (same fragment)",
    )
    parser.add_argument(
        "--max-nfa-states",
        type=_positive_int,
        metavar="N",
        help=f"per-pattern NFA state budget (default {DEFAULT_LIMITS.max_nfa_states})",
    )
    parser.add_argument(
        "--max-dfa-states",
        type=_positive_int,
        metavar="N",
        help=f"per-pattern deterministic state budget (default {DEFAULT_LIMITS.max_dfa_states})",
    )
    parser.add_argument(
        "--max-product-states",
        type=_positive_int,
        metavar="N",
        help=f"joint BFS product-state budget (default {DEFAULT_LIMITS.max_product_states})",
    )
    parser.add_argument(
        "--max-work-units",
        type=_positive_int,
        metavar="N",
        help=f"shared deterministic NFA-work budget (default {DEFAULT_LIMITS.max_work_units})",
    )
    parser.add_argument("--version", action="version", version=f"witness {__version__}")
    return parser


_VALUE_OPTIONS = frozenset(
    {"--max-nfa-states", "--max-dfa-states", "--max-product-states", "--max-work-units", "--within"}
)
_FLAG_OPTIONS = frozenset({"--json", "--help", "--version", "--printable", "--directions"})
_PRINTABLE_SCOPE_PATTERN = r"[\x20-\x7e]*"


def _normalise_argv(argv: list[str]) -> list[str]:
    """Collect options anywhere, then put operands after '--'.

    This lets positional patterns start with '-' (for example '-a' or '-h')
    without argparse mistaking them for options. A pattern that is literally
    an option name still needs an explicit '--' separator; that is documented
    in the help text.
    """

    options: list[str] = []
    positionals: list[str] = []
    after_terminator = False
    index = 0
    while index < len(argv):
        token = argv[index]
        if after_terminator:
            positionals.append(token)
            index += 1
            continue
        if token == "--":
            after_terminator = True
            index += 1
            continue
        if token in _VALUE_OPTIONS:
            if token == "--within" and index + 1 < len(argv):
                # Use the = form so a scope pattern beginning with '-' is
                # unambiguously a value, not an argparse option.
                options.append("--within=" + argv[index + 1])
                index += 2
                continue
            options.append(token)
            if index + 1 < len(argv):
                options.append(argv[index + 1])
                index += 2
            else:
                index += 1
            continue
        if any(token.startswith(option + "=") for option in _VALUE_OPTIONS):
            options.append(token)
            index += 1
            continue
        if token in _FLAG_OPTIONS:
            options.append(token)
            index += 1
            continue
        positionals.append(token)
        index += 1
    if positionals:
        return [*options, "--", *positionals]
    return options


def _limits_from_args(args: argparse.Namespace):
    limits = DEFAULT_LIMITS
    if args.max_nfa_states is not None:
        limits = replace(limits, max_nfa_states=args.max_nfa_states)
    if args.max_dfa_states is not None:
        limits = replace(limits, max_dfa_states=args.max_dfa_states)
    if args.max_product_states is not None:
        limits = replace(limits, max_product_states=args.max_product_states)
    if args.max_work_units is not None:
        limits = replace(limits, max_work_units=args.max_work_units)
    return limits


def _stats_dict(result: Comparison) -> dict:
    stats = result.stats
    if stats is None:
        return {}
    return {
        "product_states": stats.product_states,
        "transitions_checked": stats.transitions_checked,
        "dfa_states_first": stats.dfa_states_first,
        "dfa_states_second": stats.dfa_states_second,
        "nfa_states_first": stats.nfa_states_first,
        "nfa_states_second": stats.nfa_states_second,
    }


def _emit_plain_result(result: Comparison) -> None:
    if result.status == "EQUIVALENT":
        print("EQUIVALENT")
        print("The patterns accept exactly the same byte strings.")
    else:
        witness = result.witness or b""
        print("DIFFERENT")
        print(
            f"Shortest witness: {witness!r} ({len(witness)} "
            f"byte{'s' if len(witness) != 1 else ''})"
        )
        print(f"Hex: {witness.hex(' ') if witness else '(empty)'}")
        side = "pattern 1 only" if result.accepted_by == "first" else "pattern 2 only"
        print(f"Accepted by: {side}")
    product_word = "state" if result.stats.product_states == 1 else "states"
    transition_word = "transition" if result.stats.transitions_checked == 1 else "transitions"
    print(
        f"Explored: {result.stats.product_states:,} product {product_word}, "
        f"{result.stats.transitions_checked:,} byte {transition_word}."
    )


def _json_success(result: Comparison) -> dict:
    payload: dict = {"status": result.status, "stats": _stats_dict(result)}
    if result.status == "DIFFERENT":
        witness = result.witness or b""
        payload["witness"] = {
            "repr": repr(witness),
            "hex": witness.hex(),
            "length": len(witness),
            "accepted_by": result.accepted_by,
        }
    return payload


def _json_pattern_error(error: PatternError, side: str) -> dict:
    return {
        "status": error.code,
        "side": side,
        "column": error.column,
        "message": error.message,
    }


def _emit_pattern_error(error: PatternError, side: str, as_json: bool) -> None:
    if as_json:
        print(json.dumps(_json_pattern_error(error, side), sort_keys=True))
        return
    if side == "scope":
        where = " in scope pattern"
    else:
        display_side = "1" if side == "first" else "2"
        where = f" in pattern {display_side}"
    if error.column is not None:
        where += f" at column {error.column}"
    print(f"{error.code}{where}: {error.message}", file=sys.stderr)


def _scope_label(kind: str, pattern: str) -> str:
    if kind == "printable":
        return "printable ASCII 0x20-0x7E"
    return f"within {pattern!r}"


def _json_scope(
    kind: str,
    pattern: str,
    global_status: str,
    scoped: ScopedSearch | None,
) -> dict:
    payload: dict = {"kind": kind, "pattern": pattern}
    if global_status == "EQUIVALENT":
        payload["status"] = "EQUIVALENT"
        return payload
    assert scoped is not None
    payload["status"] = scoped.status
    if scoped.status == "FOUND":
        witness = scoped.witness or b""
        payload["witness"] = {
            "repr": repr(witness),
            "hex": witness.hex(),
            "length": len(witness),
            "accepted_by": scoped.accepted_by,
        }
    payload["product_states"] = scoped.product_states
    payload["transitions_checked"] = scoped.transitions_checked
    if scoped.reason is not None:
        payload["resource"] = scoped.reason
    return payload


def _json_direction_outcome(outcome: DirectionOutcome) -> dict:
    payload: dict = {"status": outcome.status}
    if outcome.status == "FOUND":
        witness = outcome.witness or b""
        payload["witness"] = {
            "repr": repr(witness),
            "hex": witness.hex(),
            "length": len(witness),
        }
    if outcome.reason is not None:
        payload["resource"] = outcome.reason
    return payload


def _json_directions(result: DirectionalSearch) -> dict:
    return {
        "first_only": _json_direction_outcome(result.first_only),
        "second_only": _json_direction_outcome(result.second_only),
        "product_states": result.product_states,
        "transitions_checked": result.transitions_checked,
    }


def _emit_plain_directions(label: str, result: DirectionalSearch) -> None:
    print(label)
    lines = (
        ("OLD_ONLY (pattern 1 accepts, pattern 2 rejects)", result.first_only),
        ("NEW_ONLY (pattern 2 accepts, pattern 1 rejects)", result.second_only),
    )
    for title, outcome in lines:
        if outcome.status == "FOUND":
            witness = outcome.witness or b""
            print(
                f"  {title}: {witness!r} ({len(witness)} "
                f"byte{'s' if len(witness) != 1 else ''})"
            )
        elif outcome.status == "NONE":
            print(f"  {title}: NONE")
        else:
            print(f"  {title}: UNDECIDED ({outcome.reason}); no claim")


def _scoped_from_directions(result: DirectionalSearch) -> ScopedSearch | None:
    # If either direction is UNDECIDED, the found direction may not be the
    # shortest scoped witness. Never synthesise a FOUND claim in that case;
    # the caller falls back to an independent find_scoped_witness search.
    if (
        result.first_only.status == "UNDECIDED"
        or result.second_only.status == "UNDECIDED"
    ):
        return None
    candidates: list[tuple[bytes, str]] = []
    if result.first_only.status == "FOUND":
        candidates.append((result.first_only.witness or b"", "first"))
    if result.second_only.status == "FOUND":
        candidates.append((result.second_only.witness or b"", "second"))
    if candidates:
        witness, side = min(candidates, key=lambda item: (len(item[0]), item[0]))
        return ScopedSearch(
            "FOUND",
            witness,
            side,
            product_states=result.product_states,
            transitions_checked=result.transitions_checked,
        )
    return ScopedSearch(
        "NONE",
        product_states=result.product_states,
        transitions_checked=result.transitions_checked,
    )


def _no_differences() -> DirectionalSearch:
    none = DirectionOutcome("NONE")
    return DirectionalSearch(none, none)


def _undecided_directions(reason: str) -> DirectionalSearch:
    outcome = DirectionOutcome("UNDECIDED", reason=reason)
    return DirectionalSearch(outcome, outcome)


def _emit_plain_scope(
    kind: str,
    pattern: str,
    global_status: str,
    scoped: ScopedSearch | None,
) -> None:
    label = _scope_label(kind, pattern)
    print(f"Scope: {label}")
    if global_status == "EQUIVALENT":
        print("Globally equivalent, so there is no difference inside the scope.")
        return
    assert scoped is not None
    if scoped.status == "FOUND":
        witness = scoped.witness or b""
        print(
            f"Scoped shortest witness: {witness!r} ({len(witness)} "
            f"byte{'s' if len(witness) != 1 else ''})"
        )
        print(f"Scoped hex: {witness.hex(' ') if witness else '(empty)'}")
        side = "pattern 1 only" if scoped.accepted_by == "first" else "pattern 2 only"
        print(f"Scoped accepted by: {side}")
        p_word = "state" if scoped.product_states == 1 else "states"
        t_word = "transition" if scoped.transitions_checked == 1 else "transitions"
        print(
            f"Scope search: {scoped.product_states:,} product {p_word}, "
            f"{scoped.transitions_checked:,} byte {t_word}."
        )
    elif scoped.status == "NONE":
        print("No distinguishing input exists inside this scope; the global difference is outside it.")
        print(
            f"Scope search: exhausted {scoped.product_states:,} product states, "
            f"{scoped.transitions_checked:,} byte transitions."
        )
    else:
        print(f"Scope search: UNDECIDED ({scoped.reason}); no claim about inputs inside the scope.")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = sys.argv[1:] if argv is None else list(argv)
    args = parser.parse_args(_normalise_argv(raw_argv))
    limits = _limits_from_args(args)
    patterns = (args.first, args.second)
    scope_kind: str | None = None
    scope_pattern: str | None = None
    if args.printable:
        scope_kind = "printable"
        scope_pattern = _PRINTABLE_SCOPE_PATTERN
    elif args.within is not None:
        scope_kind = "within"
        scope_pattern = args.within
    compiled_side: str | None = None
    scoped: ScopedSearch | None = None
    scoped_directions: DirectionalSearch | None = None
    directions: DirectionalSearch | None = None
    try:
        compiled = []
        for index, pattern in enumerate(patterns):
            compiled_side = "first" if index == 0 else "second"
            # Compile here so a pattern error can name the side before comparison.
            compiled.append(compile_pattern(pattern, limits))
        compiled_side = None
        result = compare_compiled(compiled[0], compiled[1], limits)
    except PatternError as error:
        side = compiled_side or "first"
        _emit_pattern_error(error, side, args.json)
        return 2
    except ResourceLimit as error:
        if args.json:
            print(
                json.dumps(
                    {
                        "status": "UNDECIDED",
                        "resource": error.resource,
                        "message": error.message,
                    },
                    sort_keys=True,
                )
            )
        else:
            print("UNDECIDED")
            print(f"Reason: {error.message}")
            print("No equivalence claim is made.")
        return 3
    except InternalInvariantError as error:
        if args.json:
            print(json.dumps({"status": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
        else:
            print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
        return 4

    # Scope compilation happens only after the global verdict is established.
    # A scope budget issue must not change that verdict or its exit code.
    if scope_pattern is not None and result.status == "DIFFERENT":
        try:
            scope_nfa = compile_pattern(scope_pattern, limits)
        except PatternError as error:
            _emit_pattern_error(error, "scope", args.json)
            return 2
        except ResourceLimit as error:
            scoped = ScopedSearch("UNDECIDED", reason=error.resource)
            if args.directions:
                scoped_directions = _undecided_directions(error.resource)
        except InternalInvariantError as error:
            if args.json:
                print(json.dumps({"status": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
            else:
                print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
            return 4
        else:
            try:
                if args.directions:
                    scoped_directions = find_directional_witnesses(
                        compiled[0], compiled[1], scope_nfa, limits
                    )
                    scoped = _scoped_from_directions(scoped_directions)
                    if scoped is None:
                        scoped = find_scoped_witness(
                            compiled[0], compiled[1], scope_nfa, limits
                        )
                else:
                    scoped = find_scoped_witness(
                        compiled[0], compiled[1], scope_nfa, limits
                    )
            except InternalInvariantError as error:
                if args.json:
                    print(json.dumps({"status": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
                else:
                    print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
                return 4
    elif scope_pattern is not None:
        # Globally equivalent: no scope search is needed. Still reject a
        # syntactically invalid scope pattern; a resource refusal is moot.
        try:
            compile_pattern(scope_pattern, limits)
        except PatternError as error:
            _emit_pattern_error(error, "scope", args.json)
            return 2
        except ResourceLimit:
            pass

    if args.directions:
        if result.status == "EQUIVALENT":
            directions = _no_differences()
        else:
            try:
                directions = find_directional_witnesses(
                    compiled[0], compiled[1], None, limits
                )
            except InternalInvariantError as error:
                if args.json:
                    print(json.dumps({"status": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
                else:
                    print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
                return 4

    if args.json:
        payload = _json_success(result)
        if args.directions and directions is not None:
            payload["directions"] = _json_directions(directions)
        if scope_kind is not None and scope_pattern is not None:
            payload["scope"] = _json_scope(scope_kind, scope_pattern, result.status, scoped)
            if (
                args.directions
                and scoped_directions is not None
                and result.status == "DIFFERENT"
            ):
                payload["scope"]["directions"] = _json_directions(scoped_directions)
        print(json.dumps(payload, sort_keys=True))
    else:
        _emit_plain_result(result)
        if args.directions and directions is not None:
            _emit_plain_directions(
                "Directions (pattern 1 = old, pattern 2 = new)", directions
            )
        if scope_kind is not None and scope_pattern is not None:
            _emit_plain_scope(scope_kind, scope_pattern, result.status, scoped)
            if (
                args.directions
                and scoped_directions is not None
                and result.status == "DIFFERENT"
            ):
                _emit_plain_directions(
                    f"Scoped directions ({_scope_label(scope_kind, scope_pattern)})",
                    scoped_directions,
                )
    # Verdict-to-exit mapping is a public CLI contract; internal invariant
    # failures use a separate code so scripts never mistake a bug for a verdict.
    return 0 if result.status == "EQUIVALENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
