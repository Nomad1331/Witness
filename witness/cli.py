"""Command-line interface for Witness."""

from __future__ import annotations

import argparse
from dataclasses import replace
import json
import sys

from . import __version__
from .automata import Comparison, compare_patterns, compile_pattern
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

Exit status: 0 EQUIVALENT, 1 DIFFERENT, 2 INVALID/UNSUPPORTED, 3 UNDECIDED.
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
        description=(
            "Prove two regular expressions accept the same byte strings, "
            "or print the shortest witness accepted by exactly one."
        ),
        epilog=_HELP_EPILOG,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument("first", metavar="PATTERN1", help="first regex in the supported fragment")
    parser.add_argument("second", metavar="PATTERN2", help="second regex in the supported fragment")
    parser.add_argument("--json", action="store_true", help="emit one JSON result on stdout")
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
    parser.add_argument("--version", action="version", version=f"witness {__version__}")
    return parser


def _limits_from_args(args: argparse.Namespace):
    limits = DEFAULT_LIMITS
    if args.max_nfa_states is not None:
        limits = replace(limits, max_nfa_states=args.max_nfa_states)
    if args.max_dfa_states is not None:
        limits = replace(limits, max_dfa_states=args.max_dfa_states)
    if args.max_product_states is not None:
        limits = replace(limits, max_product_states=args.max_product_states)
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
    print(
        f"Explored: {result.stats.product_states:,} product states, "
        f"{result.stats.transitions_checked:,} byte transitions."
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


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    limits = _limits_from_args(args)
    patterns = (args.first, args.second)
    compiled_side: str | None = None
    try:
        for index, pattern in enumerate(patterns):
            compiled_side = "first" if index == 0 else "second"
            # Compile here so a pattern error can name the side before comparison.
            compile_pattern(pattern, limits)
        compiled_side = None
        result = compare_patterns(patterns[0], patterns[1], limits)
    except PatternError as error:
        side = compiled_side or "first"
        if args.json:
            print(json.dumps(_json_pattern_error(error, side), sort_keys=True))
        else:
            display_side = "1" if side == "first" else "2"
            where = f" in pattern {display_side}"
            if error.column is not None:
                where += f" at column {error.column}"
            print(f"{error.code}{where}: {error.message}", file=sys.stderr)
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

    if args.json:
        print(json.dumps(_json_success(result), sort_keys=True))
    else:
        _emit_plain_result(result)
    return 0 if result.status == "EQUIVALENT" else 1


if __name__ == "__main__":
    raise SystemExit(main())
