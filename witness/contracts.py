"""Migration contracts: turn exact directional witnesses into a policy decision.

Run with: python -m witness.contracts migration.json [--json] [--emit-test PATH]
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import tempfile
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .automata import (
    DirectionOutcome,
    DirectionalSearch,
    compile_pattern,
    find_directional_witnesses,
)
from .errors import InternalInvariantError, PatternError, ResourceLimit
from .limits import DEFAULT_LIMITS, Limits


class ContractError(ValueError):
    """The contract file is missing, malformed, or not the supported schema."""


@dataclass(frozen=True, slots=True)
class MigrationContract:
    name: str
    old: str
    new: str
    domain: str | None
    allow_narrowing: bool
    allow_widening: bool


@dataclass(frozen=True, slots=True)
class ContractDecision:
    contract: MigrationContract
    directions: DirectionalSearch
    decision: str
    violations: tuple[str, ...]


def _section(document: dict[str, Any], key: str, required: bool = True) -> dict[str, Any] | None:
    if key not in document:
        if required:
            raise ContractError(f"missing [{key}] section")
        return None
    value = document[key]
    if not isinstance(value, dict):
        raise ContractError(f"[{key}] must be an object")
    return value


def _only_keys(section: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ContractError(f"unknown key(s) in {label}: {', '.join(unknown)}")


def parse_contract(document: object) -> MigrationContract:
    if not isinstance(document, dict):
        raise ContractError("contract root must be a JSON object")
    _only_keys(document, {"validator", "old", "new", "domain", "policy"}, "contract")
    validator = _section(document, "validator")
    assert validator is not None
    _only_keys(validator, {"name"}, "[validator]")
    name = validator.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ContractError("[validator].name must be a non-empty string")
    if any(ord(char) < 0x20 or ord(char) > 0x7E for char in name):
        raise ContractError("[validator].name must contain printable ASCII only")

    patterns: dict[str, str | None] = {}
    for section_name in ("old", "new", "domain"):
        section = _section(document, section_name, required=section_name != "domain")
        if section is None:
            patterns[section_name] = None
            continue
        _only_keys(section, {"pattern"}, f"[{section_name}]")
        pattern = section.get("pattern")
        if not isinstance(pattern, str):
            raise ContractError(f"[{section_name}].pattern must be a string")
        patterns[section_name] = pattern

    policy = _section(document, "policy")
    assert policy is not None
    _only_keys(policy, {"allow_narrowing", "allow_widening"}, "[policy]")
    for key in ("allow_narrowing", "allow_widening"):
        if key not in policy or not isinstance(policy[key], bool):
            raise ContractError(f"[policy].{key} must be explicitly true or false")

    return MigrationContract(
        name=name.strip(),
        old=patterns["old"] or "",
        new=patterns["new"] or "",
        domain=patterns["domain"],
        allow_narrowing=policy["allow_narrowing"],
        allow_widening=policy["allow_widening"],
    )


def load_contract(path: str | Path) -> MigrationContract:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ContractError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        text = Path(path).read_text(encoding="utf-8")
        document = json.loads(text, object_pairs_hook=unique_object)
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        raise ContractError(f"cannot read contract {path!s}: {error}") from error
    return parse_contract(document)


def evaluate_contract(contract: MigrationContract, limits: Limits = DEFAULT_LIMITS) -> ContractDecision:
    def compile_side(side: str, pattern: str):
        try:
            return compile_pattern(pattern, limits)
        except PatternError as error:
            raise ContractError(f"{side} pattern {error.code}: {error.message}") from error

    old_nfa = compile_side("old", contract.old)
    new_nfa = compile_side("new", contract.new)
    domain_nfa = compile_side("domain", contract.domain) if contract.domain is not None else None
    directions = find_directional_witnesses(old_nfa, new_nfa, domain_nfa, limits)
    violations: list[str] = []
    if directions.first_only.status == "FOUND" and not contract.allow_narrowing:
        violations.append("UNEXPECTED_NARROWING")
    if directions.second_only.status == "FOUND" and not contract.allow_widening:
        violations.append("UNEXPECTED_WIDENING")
    unresolved = (
        directions.first_only.status == "UNDECIDED"
        or directions.second_only.status == "UNDECIDED"
    )
    if violations:
        decision = "BLOCKED"
    elif unresolved:
        decision = "UNDECIDED"
    else:
        decision = "PASS"
    return ContractDecision(contract, directions, decision, tuple(violations))


def _identifier(name: str) -> str:
    base = re.sub(r"[^0-9A-Za-z_]", "_", name).strip("_") or "validator"
    if base[0].isdigit():
        base = "validator_" + base
    return base


def generate_unittest(decision: ContractDecision) -> str:
    """Generate Python unittest assertions for every found direction."""

    contract = decision.contract
    stem = _identifier(contract.name)
    class_name = "Test" + "".join(part.capitalize() for part in stem.split("_")) + "Migration"
    old_literal = repr(contract.old.encode("ascii"))
    new_literal = repr(contract.new.encode("ascii"))
    lines = [
        "# Generated by Witness migration contracts. Do not edit by hand.",
        f"# Validator: {stem}",
        "# Each assertion is a concrete directional difference found by BFS.",
        "import re",
        "import unittest",
        "",
        "",
        f"class {class_name}(unittest.TestCase):",
        f"    OLD = re.compile({old_literal}, re.DOTALL)",
        f"    NEW = re.compile({new_literal}, re.DOTALL)",
    ]
    if contract.domain is not None:
        lines.append(f"    DOMAIN = re.compile({repr(contract.domain.encode('ascii'))}, re.DOTALL)")
    lines.extend(["", "    def _check_domain(self, value):", "        if hasattr(self, \"DOMAIN\"):"])
    lines.extend([
        "            self.assertIsNotNone(self.DOMAIN.fullmatch(value), 'witness must be in declared domain')",
        "",
    ])
    method_count = 0
    for title, direction, outcome in (
        ("old_only_narrowing", "old_only", decision.directions.first_only),
        ("new_only_widening", "new_only", decision.directions.second_only),
    ):
        if outcome.status != "FOUND":
            continue
        witness = outcome.witness or b""
        method_count += 1
        lines.extend([
            f"    def test_{method_count}_{title}(self):",
            f"        value = {repr(witness)}  # {direction}",
            "        self._check_domain(value)",
        ])
        # Allowed directions assert the observed allowed difference. Blocked
        # directions assert the behaviour the policy expects instead, so the
        # generated test fails against the offending validator until fixed.
        if direction == "old_only" and contract.allow_narrowing:
            lines.extend([
                "        self.assertIsNotNone(self.OLD.fullmatch(value))",
                "        self.assertIsNone(self.NEW.fullmatch(value))",
            ])
        elif direction == "old_only":
            lines.extend([
                "        # BLOCKED narrowing: policy expects NEW to still accept.",
                "        self.assertIsNotNone(self.OLD.fullmatch(value))",
                "        self.assertIsNotNone(self.NEW.fullmatch(value))",
            ])
        elif contract.allow_widening:
            lines.extend([
                "        self.assertIsNotNone(self.NEW.fullmatch(value))",
                "        self.assertIsNone(self.OLD.fullmatch(value))",
            ])
        else:
            lines.extend([
                "        # BLOCKED widening: policy expects NEW to reject.",
                "        self.assertIsNone(self.OLD.fullmatch(value))",
                "        self.assertIsNone(self.NEW.fullmatch(value))",
            ])
        lines.append("")
    if method_count == 0:
        lines.extend([
            "    def test_no_directional_witness_was_found(self):",
            "        self.skipTest('No FOUND directional witness; nothing to regress.')",
            "",
        ])
    lines.extend(["", 'if __name__ == "__main__":', "    unittest.main()", ""])
    return "\n".join(lines)


def _outcome_json(outcome: DirectionOutcome) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": outcome.status}
    if outcome.status == "FOUND":
        witness = outcome.witness or b""
        payload["witness"] = {"repr": repr(witness), "hex": witness.hex(), "length": len(witness)}
    if outcome.reason is not None:
        payload["resource"] = outcome.reason
    return payload


def decision_json(decision: ContractDecision) -> dict[str, Any]:
    contract = decision.contract
    return {
        "validator": contract.name,
        "decision": decision.decision,
        "old": contract.old,
        "new": contract.new,
        "domain": contract.domain,
        "policy": {
            "allow_narrowing": contract.allow_narrowing,
            "allow_widening": contract.allow_widening,
        },
        "directions": {
            "first_only": _outcome_json(decision.directions.first_only),
            "second_only": _outcome_json(decision.directions.second_only),
            "product_states": decision.directions.product_states,
            "transitions_checked": decision.directions.transitions_checked,
        },
        "violations": list(decision.violations),
    }


def _positive_int(text: str) -> int:
    value = int(text, 10)
    if value <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def _write_text_atomic(path: str, text: str) -> None:
    target = Path(path)
    fd, temporary = tempfile.mkstemp(
        prefix=target.name + ".", suffix=".tmp", dir=str(target.parent), text=True
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m witness.contracts",
        description="Evaluate a validator migration contract and emit regression tests.",
        epilog="Decision exit codes: 0 PASS, 1 BLOCKED, 2 invalid contract/pattern, 3 UNDECIDED, 4 INTERNAL.",
    )
    parser.add_argument("contract", help="JSON contract file")
    parser.add_argument("--json", action="store_true", help="emit one machine-readable JSON result")
    parser.add_argument("--emit-test", metavar="PATH", help="write a generated unittest module to PATH")
    parser.add_argument("--max-nfa-states", type=_positive_int)
    parser.add_argument("--max-dfa-states", type=_positive_int)
    parser.add_argument("--max-product-states", type=_positive_int)
    parser.add_argument("--max-work-units", type=_positive_int)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        contract = load_contract(args.contract)
    except ContractError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": str(error)}, sort_keys=True))
        else:
            print(f"CONTRACT ERROR: {error}", file=sys.stderr)
        return 2
    limits = DEFAULT_LIMITS
    for attribute, field in (
        ("max_nfa_states", "max_nfa_states"),
        ("max_dfa_states", "max_dfa_states"),
        ("max_product_states", "max_product_states"),
        ("max_work_units", "max_work_units"),
    ):
        value = getattr(args, attribute)
        if value is not None:
            limits = replace(limits, **{field: value})
    try:
        decision = evaluate_contract(contract, limits)
    except ContractError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": str(error)}, sort_keys=True))
        else:
            print(f"CONTRACT ERROR: {error}", file=sys.stderr)
        return 2
    except PatternError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": f"{error.code}: {error.message}"}, sort_keys=True))
        else:
            print(f"{error.code}: {error.message}", file=sys.stderr)
        return 2
    except ResourceLimit as error:
        if args.json:
            print(json.dumps({
                "decision": "UNDECIDED",
                "resource": error.resource,
                "message": error.message,
            }, sort_keys=True))
        else:
            print(f"UNDECIDED ({error.resource}): {error.message}")
        return 3
    except InternalInvariantError as error:
        if args.json:
            print(json.dumps({"decision": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
        else:
            print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
        return 4

    if args.emit_test:
        try:
            _write_text_atomic(args.emit_test, generate_unittest(decision))
        except OSError as error:
            if args.json:
                print(json.dumps({
                    "decision": "INVALID",
                    "error": f"cannot write test file {args.emit_test!s}: {error}",
                }, sort_keys=True))
            else:
                print(f"cannot write test file {args.emit_test!s}: {error}", file=sys.stderr)
            return 2

    if args.json:
        payload = decision_json(decision)
        if args.emit_test:
            payload["generated_test_file"] = str(args.emit_test)
        print(json.dumps(payload, sort_keys=True))
    else:
        directions = decision.directions
        print(f"Contract: {contract.name}")
        print(f"Decision: {decision.decision}")
        print(f"Old pattern: {contract.old}")
        print(f"New pattern: {contract.new}")
        print(f"Domain pattern: {contract.domain if contract.domain is not None else '(all byte strings)'}")
        print(
            f"Policy: allow_narrowing={str(contract.allow_narrowing).lower()}, "
            f"allow_widening={str(contract.allow_widening).lower()}"
        )
        for label, outcome, allowed in (
            ("OLD_ONLY", directions.first_only, contract.allow_narrowing),
            ("NEW_ONLY", directions.second_only, contract.allow_widening),
        ):
            if outcome.status == "FOUND":
                witness = outcome.witness or b""
                verdict = "allowed" if allowed else "NOT ALLOWED"
                print(f"{label}: {witness!r} ({len(witness)} byte{'s' if len(witness) != 1 else ''}) {verdict}")
            elif outcome.status == "NONE":
                print(f"{label}: NONE")
            else:
                print(f"{label}: UNDECIDED ({outcome.reason})")
        if decision.violations:
            print("Violation: " + ", ".join(decision.violations))
        if args.emit_test:
            print(f"Regression tests written: {args.emit_test}")
    return {"PASS": 0, "BLOCKED": 1, "UNDECIDED": 3}[decision.decision]


if __name__ == "__main__":
    raise SystemExit(main())
