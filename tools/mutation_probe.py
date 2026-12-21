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
import re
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
        '        if char == ".":\n            self.pos += 1\n            return CharSet(ALL_BYTES if self.dotall else ALL_BYTES ^ _NEWLINE_BIT)',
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
        "    if first_accepts != second_accepts:\n        accepted_by = _verify_witness(\n            first_nfa, second_nfa, first_dfa, second_dfa, 0, 0, b\"\", work\n        )",
        "    if False and first_accepts != second_accepts:\n        accepted_by = _verify_witness(\n            first_nfa, second_nfa, first_dfa, second_dfa, 0, 0, b\"\", work\n        )",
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
        "            transitions_checked += 1\n            if first_dfa.accepting[next_first] != second_dfa.accepting[next_second]:\n                path = bytearray((byte,))",
        "            transitions_checked += 1\n            if False:\n                path = bytearray((byte,))",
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
    Mutation(
        "negated_class_ignores_negation",
        "witness/parser.py",
        "        if negate:\n            mask = ALL_BYTES ^ mask",
        "        if negate:\n            mask = mask",
    ),
    Mutation(
        "reversed_class_range_accepted",
        "witness/parser.py",
        "                if first > second:\n                    raise PatternError(",
        "                if False:\n                    raise PatternError(",
    ),
    Mutation(
        "cli_different_returns_zero",
        "witness/cli.py",
        '    return 0 if result.status == "EQUIVALENT" else 1',
        "    return 0",
    ),
    Mutation(
        "highest_byte_dfa_transition_dropped",
        "witness/automata.py",
        "        for labels, targets in targets_by_labels.items():\n            remaining = labels",
        "        for labels, targets in targets_by_labels.items():\n            remaining = labels & ~(1 << 255)",
    ),
    Mutation(
        "witness_replay_work_uncharged",
        "witness/automata.py",
        "            if work is not None:\n                work.spend(1)",
        "            if work is not None:\n                pass",
    ),
    Mutation(
        "scope_acceptance_ignored",
        "witness/automata.py",
        "                    scope_dfa.accepting[next_scope]\n                    and first_dfa.accepting[next_first] != second_dfa.accepting[next_second]",
        "                    first_dfa.accepting[next_first] != second_dfa.accepting[next_second]",
    ),
    Mutation(
        "new_only_direction_ignored",
        "witness/automata.py",
        "            elif second_accepts and not first_accepts and second_record is None:",
        "            elif False and second_accepts and not first_accepts and second_record is None:",
    ),
    Mutation(
        "scoped_witness_synthesized_despite_undecided_direction",
        "witness/cli.py",
        "    if (\n        result.first_only.status == \"UNDECIDED\"\n        or result.second_only.status == \"UNDECIDED\"\n    ):\n        return None",
        "    if False:\n        return None",
    ),
    Mutation(
        "contract_narrowing_policy_ignored",
        "witness/contracts.py",
        "    if directions.first_only.status == \"FOUND\" and not contract.allow_narrowing:",
        "    if directions.first_only.status == \"FOUND\" and False:",
    ),
    Mutation(
        "contract_undecided_treated_as_pass",
        "witness/contracts.py",
        "    elif unresolved:\n        decision = \"UNDECIDED\"",
        "    elif False:\n        decision = \"UNDECIDED\"",
    ),
    Mutation(
        "contract_generated_tests_without_dotall",
        "witness/contracts.py",
        "        f\"    OLD = re.compile({old_literal}, re.DOTALL)\",\n        f\"    NEW = re.compile({new_literal}, re.DOTALL)\",",
        "        f\"    OLD = re.compile({old_literal})\",\n        f\"    NEW = re.compile({new_literal})\",",
    ),
    Mutation(
        "directional_replay_shares_work_budget",
        "witness/automata.py",
        "            verify_work = _WorkBudget(limits.max_work_units)",
        "            verify_work = work",
    ),
    Mutation(
        "contract_adversarial_json_decode_untyped",
        "witness/contracts.py",
        "    except (OSError, UnicodeError, ValueError, RecursionError) as error:",
        "    except (OSError, UnicodeError, json.JSONDecodeError) as error:",
    ),
    Mutation(
        "validator_execution_mismatch_ignored",
        "witness/contracts.py",
        "    if any(check.status != \"VERIFIED\" for check in execution_checks):\n        decision = \"MISMATCH\"",
        "    if False:\n        decision = \"MISMATCH\"",
    ),
    Mutation(
        "validator_nonbool_return_accepted",
        "witness/contracts.py",
        "    if type(result) is not bool:",
        "    if False:",
    ),
    Mutation(
        "validator_conformance_divergence_ignored",
        "witness/contracts.py",
        "                    conformance_divergences.append(ConformanceDivergence(\n                        probe, old_expected, new_expected, old_actual, new_actual, status, detail\n                    ))\n                    decision = \"MISMATCH\"\n                    break",
        "                    conformance_divergences.append(ConformanceDivergence(\n                        probe, old_expected, new_expected, old_actual, new_actual, status, detail\n                    ))\n                    break",
    ),
    Mutation(
        "semantic_ast_probes_disabled",
        "witness/contracts.py",
        "        for probe in _node_samples(node, limit=96):",
        "        for probe in []:",
    ),
    Mutation(
        "single_char_substitution_probes_disabled",
        "witness/contracts.py",
        "    for sample in semantic_samples[:2]:",
        "    for sample in []:",
    ),
    Mutation(
        "digit_shorthand_excludes_nine",
        "witness/parser.py",
        "_DIGIT_MASK = sum(1 << byte for byte in range(0x30, 0x3A))",
        "_DIGIT_MASK = sum(1 << byte for byte in range(0x30, 0x39))",
    ),
    Mutation(
        "word_shorthand_misses_underscore",
        "witness/parser.py",
        "    | (1 << 0x5F)\n)",
        "    | 0\n)",
    ),
    Mutation(
        "space_shorthand_drops_vertical_tab",
        "witness/parser.py",
        "_SPACE_MASK = sum(1 << byte for byte in (0x09, 0x0A, 0x0B, 0x0C, 0x0D, 0x20))",
        "_SPACE_MASK = sum(1 << byte for byte in (0x09, 0x0A, 0x0C, 0x0D, 0x20))",
    ),
    Mutation(
        "negated_digit_shorthand_not_complemented",
        "witness/parser.py",
        '    "D": ALL_BYTES ^ _DIGIT_MASK,',
        '    "D": _DIGIT_MASK,',
    ),
    Mutation(
        "class_shorthand_not_added_to_union",
        "witness/parser.py",
        "                mask |= _SHORTHAND_MASKS[self.text[self.pos + 1]]\n                self.pos += 2\n                continue",
        "                mask |= 0\n                self.pos += 2\n                continue",
    ),
    Mutation(
        "start_A_anchor_is_not_zero_width",
        "witness/parser.py",
        '            if depth == 0 and self.pos == self._body_start and self.text.startswith("\\\\A", self.pos):\n                self.pos += 2\n                self._reject_quantified_anchor()\n                return Empty()',
        '            if depth == 0 and self.pos == self._body_start and self.text.startswith("\\\\A", self.pos):\n                self.pos += 2\n                self._reject_quantified_anchor()\n                return CharSet(1)',
    ),
    Mutation(
        "midpattern_caret_silently_accepted",
        "witness/parser.py",
        "            at_start = depth == 0 and self.pos == self._body_start",
        "            at_start = depth == 0",
    ),
    Mutation(
        "quantified_anchor_accepted",
        "witness/parser.py",
        '        if self._peek() in ("*", "+", "?", "{"):\n            raise PatternError(\n                "a zero-width anchor cannot be quantified",',
        '        if False:\n            raise PatternError(\n                "a zero-width anchor cannot be quantified",',
    ),
    Mutation(
        "conformance_ignores_raised_limits",
        "witness/contracts.py",
        "        old_declared = compile_pattern(contract.old, limits)",
        "        old_declared = compile_pattern(contract.old)",
    ),
    Mutation(
        "validator_timeout_default_not_two_seconds",
        "witness/contracts.py",
        "DEFAULT_VALIDATOR_TIMEOUT = 2.0",
        "DEFAULT_VALIDATOR_TIMEOUT = 30.0",
    ),
    Mutation(
        "validator_environment_inherits_parent",
        "witness/contracts.py",
        '        environment = {\n            "PYTHONIOENCODING": "utf-8",',
        '        environment = {\n            **os.environ,\n            "PYTHONIOENCODING": "utf-8",',
    ),
    Mutation(
        "validator_raw_stdout_leaks_into_protocol",
        "witness/contracts.py",
        "    os.dup2(null_out, 1)\n",
        "    pass\n",
    ),
    Mutation(
        "validator_crash_exit_code_dropped",
        "witness/contracts.py",
        '        return f"ValidatorProcessError: validator process exited with code {code}"',
        '        return "ValidatorProcessError: validator process exited"',
    ),
    Mutation(
        "validator_error_status_turned_into_value",
        "witness/contracts.py",
        '                    response = (\n                        {"ok": False, "error": error}\n                        if error is not None\n                        else {"ok": True, "value": result}\n                    )',
        '                    response = {"ok": True, "value": result}',
    ),
    Mutation(
        "validator_import_failure_not_contract_error",
        "witness/contracts.py",
        '            raise ContractError(\n                f"cannot import validator {self.reference}: {error}"\n            )',
        "            return",
    ),
    Mutation(
        "validator_worker_sys_path_not_forwarded",
        "witness/contracts.py",
        "                for entry in reversed(sys_path):\n                    if isinstance(entry, str) and entry not in sys.path:\n                        sys.path.insert(0, entry)",
        "                for entry in ():\n                    if isinstance(entry, str) and entry not in sys.path:\n                        sys.path.insert(0, entry)",
    ),
    Mutation(
        "validator_timeout_cli_accepts_zero",
        "witness/contracts.py",
        '    if not math.isfinite(value) or value <= 0:\n        raise argparse.ArgumentTypeError("expected a positive finite number")',
        '    if not math.isfinite(value):\n        raise argparse.ArgumentTypeError("expected a positive finite number")',
    ),
    Mutation(
        "inline_flag_disable_i_ignored",
        "witness/parser.py",
        '        if "i" in disabled:\n            ignorecase = False',
        '        if "i" in disabled:\n            pass',
    ),
    Mutation(
        "inline_flag_disable_s_ignored",
        "witness/parser.py",
        '        if "s" in disabled:\n            dotall = False',
        '        if "s" in disabled:\n            pass',
    ),
    Mutation(
        "scoped_inline_flags_not_restored",
        "witness/parser.py",
        "            finally:\n                self.ignorecase, self.dotall = old_ignorecase, old_dotall",
        "            finally:\n                pass",
    ),
    Mutation(
        "ignorecase_class_fold_dropped",
        "witness/parser.py",
        "        if self.ignorecase:\n            mask = _fold_ascii(mask)",
        "        if False:\n            mask = _fold_ascii(mask)",
    ),
    Mutation(
        "alternation_drops_later_branches",
        "witness/parser.py",
        "        while self._peek() == \"|\":\n            self.pos += 1\n            parts.append(self._parse_concatenation(depth))",
        "        while self._peek() == \"|\":\n            self.pos += 1\n            self._parse_concatenation(depth)",
    ),
    Mutation(
        "exact_counted_repeat_becomes_open_ended",
        "witness/parser.py",
        "        if next_char == \"}\":\n            self.pos += 1\n            return low, low",
        "        if next_char == \"}\":\n            self.pos += 1\n            return low, None",
    ),
)


def _copy_clean(destination: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__", "*.pyc")
    shutil.copytree(ROOT / "witness", destination / "witness", ignore=ignore)
    shutil.copytree(ROOT / "tests", destination / "tests", ignore=ignore)
    shutil.copytree(ROOT / "examples", destination / "examples", ignore=ignore)


def _run_suite(directory: Path) -> tuple[int, str, float]:
    started = time.perf_counter()
    completed = subprocess.run(
        [sys.executable, "-m", "unittest", "discover", "-s", "tests", "-t", ".", "-q"],
        cwd=directory,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=480,
        check=False,
    )
    return completed.returncode, completed.stdout + completed.stderr, time.perf_counter() - started


def _test_run_summary(output: str) -> tuple[int | None, bool, bool]:
    """Return (completed test count, saw OK, saw FAILED summary)."""

    match = re.search(r"Ran (\d+) tests? in ", output)
    count = int(match.group(1)) if match else None
    saw_ok = re.search(r"(?m)^OK(?:\s|$)", output) is not None
    saw_failed = re.search(r"(?m)^FAILED \(", output) is not None
    return count, saw_ok, saw_failed


def _readme_test_count() -> int:
    """Read the public headline count so baseline loss cannot silently pass."""

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    match = re.search(r"Current suite:\s*\*\*(\d+) tests\*\*", readme)
    if not match:
        raise ValueError("README.md has no parseable 'Current suite: **N tests**' headline")
    return int(match.group(1))


def main() -> int:
    started = time.perf_counter()
    expected_count = _readme_test_count()
    with tempfile.TemporaryDirectory(prefix="witness-mutation-") as temp:
        baseline = Path(temp) / "baseline"
        _copy_clean(baseline)
        baseline_code, baseline_output, baseline_seconds = _run_suite(baseline)
        baseline_count, baseline_ok, _baseline_failed = _test_run_summary(baseline_output)
        print(
            f"CONTROL baseline: {'PASS' if baseline_code == 0 else 'FAIL'} "
            f"({baseline_seconds:.2f}s, {baseline_count} tests)"
        )
        if (
            baseline_code != 0
            or not baseline_ok
            or baseline_count is None
            or baseline_count != expected_count
        ):
            print(
                f"CONTROL FAIL: baseline reported {baseline_count} tests; "
                f"README headline says {expected_count}"
            )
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
            count, _ok, saw_failed = _test_run_summary(output)
            if code == 0:
                print(f"{index:02d} {mutation.name}: SURVIVED ({seconds:.2f}s)")
                survived.append(mutation.name)
                continue
            if not saw_failed or count != baseline_count:
                print(
                    f"{index:02d} {mutation.name}: NOT A VALID TEST KILL "
                    f"(exit {code}, completed {count}/{baseline_count} tests; {seconds:.2f}s)"
                )
                survived.append(mutation.name)
                continue
            summary = next(
                (line.strip() for line in reversed(output.splitlines()) if line.startswith("FAILED")),
                "unexpected summary",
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
