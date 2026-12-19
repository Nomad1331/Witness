"""Planted-defect check for the Witness suite.

Each mutation is a small, plausible defect in the engine. The probe copies the
package and tests to a temporary directory, applies exactly one mutation, and
runs the whole suite there. Every mutant must make the suite go red.

Usage:
    python tools/mutation_probe.py
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time


ROOT = Path(__file__).resolve().parents[1]


@dataclass(frozen=True)
class Mutation:
    name: str
    relative_file: str
    old: str
    new: str


MUTATIONS = (
    Mutation(
        "dot_only_matches_NUL",
        "witness/parser.py",
        '        if char == ".":\n            self.pos += 1\n            return CharSet(ALL_BYTES)',
        '        if char == ".":\n            self.pos += 1\n            return CharSet(1)',
    ),
    Mutation(
        "required_repeat_copies_dropped",
        "witness/automata.py",
        "        for _ in range(node.low):\n            fragments.append(self._compile(node.child))",
        "        for _ in range(0):\n            fragments.append(self._compile(node.child))",
    ),
    Mutation(
        "optional_repeat_copies_dropped",
        "witness/automata.py",
        "        else:\n            for _ in range(node.high - node.low):\n                fragments.append(self._optional(node.child))",
        "        else:\n            for _ in range(0):\n                fragments.append(self._optional(node.child))",
    ),
    Mutation(
        "witness_path_not_reversed",
        "witness/automata.py",
        "                path.reverse()\n                witness = bytes(path)",
        "                pass\n                witness = bytes(path)",
    ),
    Mutation(
        "empty_string_difference_never_checked",
        "witness/automata.py",
        "    if first_accepts != second_accepts:\n        accepted_by = _verify_witness(first_nfa, second_nfa, first_dfa, second_dfa, 0, 0, b\"\")",
        "    if False and first_accepts != second_accepts:\n        accepted_by = _verify_witness(first_nfa, second_nfa, first_dfa, second_dfa, 0, 0, b\"\")",
    ),
    Mutation(
        "class_range_excludes_upper_endpoint",
        "witness/parser.py",
        "                mask |= ((1 << (second - first + 1)) - 1) << first",
        "                mask |= ((1 << (second - first)) - 1) << first",
    ),
    Mutation(
        "diff_acceptance_check_removed",
        "witness/automata.py",
        "            if first_dfa.accepting[next_first] != second_dfa.accepting[next_second]:",
        "            if False:",
    ),
    Mutation(
        "newline_escape_decodes_to_vertical_tab",
        "witness/parser.py",
        '_SIMPLE_ESCAPES = {"n": 0x0A, "r": 0x0D, "t": 0x09, "f": 0x0C, "v": 0x0B}',
        '_SIMPLE_ESCAPES = {"n": 0x0B, "r": 0x0D, "t": 0x09, "f": 0x0C, "v": 0x0B}',
    ),
    Mutation(
        "start_epsilon_closure_omitted",
        "witness/automata.py",
        "        closures=_epsilon_closures(eps),",
        "        closures=tuple(1 << i for i in range(len(eps))),",
    ),
)


def _copy_clean(destination: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "witness", destination / "witness", ignore=ignore)
    shutil.copytree(ROOT / "tests", destination / "tests", ignore=ignore)


def _run_suite(directory: Path) -> tuple[int, str, float]:
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"],
        cwd=directory,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=240,
        check=False,
    )
    return completed.returncode, completed.stdout + completed.stderr, time.perf_counter() - started


def main() -> int:
    started = time.perf_counter()
    with tempfile.TemporaryDirectory(prefix="witness-mutation-") as temp:
        baseline = Path(temp) / "baseline"
        _copy_clean(baseline)
        baseline_code, baseline_output, baseline_seconds = _run_suite(baseline)
        print(
            f"CONTROL baseline: {'PASS' if baseline_code == 0 else 'FAIL'} "
            f"({baseline_seconds:.2f}s)"
        )
        if baseline_code != 0:
            print(baseline_output[-2000:])
            return 1

        survived: list[str] = []
        for index, mutation in enumerate(MUTATIONS, 1):
            mutant_directory = Path(temp) / f"mutant-{index:02d}"
            _copy_clean(mutant_directory)
            target = mutant_directory / mutation.relative_file
            original = target.read_text(encoding="utf-8")
            count = original.count(mutation.old)
            if count != 1:
                print(f"ERROR {mutation.name}: anchor count is {count}, expected 1")
                survived.append(mutation.name)
                continue
            target.write_text(original.replace(mutation.old, mutation.new), encoding="utf-8")
            try:
                code, output, seconds = _run_suite(mutant_directory)
            except subprocess.TimeoutExpired:
                print(f"{index:02d} {mutation.name}: TIMEOUT (not a clean kill)")
                survived.append(mutation.name)
                continue
            if code == 0:
                print(f"{index:02d} {mutation.name}: SURVIVED ({seconds:.2f}s)")
                survived.append(mutation.name)
                continue
            summary = next(
                (line.strip() for line in reversed(output.splitlines()) if line.startswith("FAILED")),
                "non-zero exit",
            )
            print(f"{index:02d} {mutation.name}: KILLED ({seconds:.2f}s; {summary})")

    total = time.perf_counter() - started
    print(
        f"SUMMARY: {len(MUTATIONS) - len(survived)}/{len(MUTATIONS)} mutants killed; "
        f"{'ALL GOOD' if not survived else 'SURVIVORS: ' + ', '.join(survived)}; "
        f"{total:.1f}s"
    )
    return 1 if survived else 0


if __name__ == "__main__":
    raise SystemExit(main())
