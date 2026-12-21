"""Fail when README, CLAIMS and VERIFICATION disagree on the headline metrics.

Measured dynamically:
  * number of discovered unittest cases
  * number of mutants defined by tools/mutation_probe.py

The last recorded mutation kill count is checked as total/total in the docs.
This script does not re-run the long mutation probe; CI runs it after the
test suite and a human/agent records the probe result when mutants change.

Usage:
    python tools/check_claims.py
    python tools/check_claims.py --self-test
"""

from __future__ import annotations

from pathlib import Path
import re
import runpy
import sys
import unittest


ROOT = Path(__file__).resolve().parents[1]


def measure_metrics() -> tuple[int, int]:
    suite = unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT))
    tests = suite.countTestCases()
    namespace = runpy.run_path(str(ROOT / "tools" / "mutation_probe.py"))
    mutants = len(namespace["MUTATIONS"])
    return tests, mutants


def _require(errors: list[str], label: str, pattern: str, text: str) -> None:
    if re.search(pattern, text) is None:
        errors.append(f"{label}: missing pattern {pattern!r}")


def check_metrics(texts: dict[str, str], tests: int, mutants: int) -> list[str]:
    recorded_probe_tests = 141  # v1.6.2 recorded baseline; v1.7.0 did not rerun full loop
    errors: list[str] = []
    readme = texts["README.md"]
    claims = texts["docs/CLAIMS.md"]
    verification = texts["docs/VERIFICATION.md"]

    _require(errors, "README test headline", rf"Current suite:\s*\*\*{tests} tests\*\*", readme)
    _require(errors, "README test timing", rf"\*\*{tests} tests, OK in \d+(?:\.\d+)?s\*\*", readme)
    _require(errors, "README mutant total", rf"one of \*\*{mutants}\*\* plausible mutations", readme)
    _require(
        errors,
        "README mutant kill total",
        rf"Baseline PASS; {mutants}/{mutants} mutants killed",
        readme,
    )
    _require(errors, "README completed test count", rf"completed `Ran {tests} tests`", readme)

    _require(errors, "CLAIMS test count", rf"The test suite has {tests} tests", claims)
    _require(errors, "CLAIMS measured test run", rf"Ran {tests} tests in \d+(?:\.\d+)?s", claims)
    _require(errors, "CLAIMS planted count", rf"{mutants} planted defects", claims)
    _require(errors, "CLAIMS mutant kill count", rf"all {mutants} mutants yield", claims)
    _require(errors, "CLAIMS completed count", rf"after completing {recorded_probe_tests} tests", claims)

    _require(errors, "VERIFICATION suite run", rf"Ran {tests} tests in \d+(?:\.\d+)?s", verification)
    _require(
        errors,
        "VERIFICATION baseline",
        rf"CONTROL baseline: PASS \([0-9.]+s, {recorded_probe_tests} tests\)",
        verification,
    )
    _require(
        errors,
        "VERIFICATION summary",
        rf"SUMMARY: {mutants}/{mutants} mutants killed",
        verification,
    )
    _require(
        errors,
        "VERIFICATION narrative count",
        rf"completed test count at this record is {recorded_probe_tests}",
        verification,
    )
    _require(
        errors,
        "VERIFICATION completed count phrase",
        rf"completed `Ran {recorded_probe_tests} tests` count",
        verification,
    )

    for label, text in (("README", readme), ("CLAIMS", claims), ("VERIFICATION", verification)):
        for stale in (
            r"\b58 tests\b",
            r"\b64 tests\b",
            r"\b71 tests\b",
            r"\b9/9\b",
            r"\b12/12\b",
            r"\b14/14\b",
            r"\b14 planted\b",
            r"\b14 mutants\b",
        ):
            if re.search(stale, text) is not None:
                errors.append(f"{label}: stale metric matches {stale}")
    return errors


def load_texts() -> dict[str, str]:
    return {
        name: (ROOT / name).read_text(encoding="utf-8")
        for name in ("README.md", "docs/CLAIMS.md", "docs/VERIFICATION.md")
    }


def self_test(tests: int, mutants: int) -> int:
    base = load_texts()
    baseline = check_metrics(base, tests, mutants)
    if baseline:
        print("SELF-TEST baseline unexpectedly failed:")
        for error in baseline:
            print(" -", error)
        return 1
    mutated = dict(base)
    mutated["README.md"] = mutated["README.md"].replace(
        f"Current suite: **{tests} tests**", "Current suite: **58 tests**", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale 58-test README was not rejected")
        return 1
    mutated = dict(base)
    mutated["docs/CLAIMS.md"] = mutated["docs/CLAIMS.md"].replace(
        f"{mutants} planted defects", "9 planted defects", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale 9-mutant CLAIMS entry was not rejected")
        return 1
    mutated = dict(base)
    mutated["README.md"] = mutated["README.md"].replace(
        f"Current suite: **{tests} tests**", "Current suite: **71 tests**", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale 71-test README was not rejected")
        return 1
    mutated = dict(base)
    mutated["docs/CLAIMS.md"] = mutated["docs/CLAIMS.md"].replace(
        f"{mutants} planted defects", "14 planted defects", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale 14-mutant CLAIMS entry was not rejected")
        return 1
    mutated = dict(base)
    mutated["docs/VERIFICATION.md"] = mutated["docs/VERIFICATION.md"].replace(
        f"SUMMARY: {mutants}/{mutants} mutants killed", "SUMMARY: 14/14 mutants killed", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale 14/14 VERIFICATION summary was not rejected")
        return 1
    mutated = dict(base)
    mutated["README.md"] = (
        mutated["README.md"]
        + "\nHistorical note: earlier version had 71 tests and 14/14 mutants killed.\n"
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale historical metrics coexisting with current headline were not rejected")
        return 1
    mutated = dict(base)
    mutated["docs/VERIFICATION.md"] = mutated["docs/VERIFICATION.md"].replace(
        f"SUMMARY: {mutants}/{mutants} mutants killed", "SUMMARY: 9/9 mutants killed", 1
    )
    if not check_metrics(mutated, tests, mutants):
        print("SELF-TEST FAIL: stale VERIFICATION summary was not rejected")
        return 1
    print("SELF-TEST PASS: clean metrics accepted; all stale-metric and coexistence plants rejected")
    return 0


def main(argv: list[str]) -> int:
    tests, mutants = measure_metrics()
    if "--self-test" in argv:
        return self_test(tests, mutants)
    errors = check_metrics(load_texts(), tests, mutants)
    if errors:
        print("CLAIMS CHECK FAIL")
        for error in errors:
            print(" -", error)
        return 1
    print(
        f"CLAIMS CHECK PASS: README, CLAIMS and VERIFICATION agree on "
        f"{tests} tests and {mutants}/{mutants} recorded mutants"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
