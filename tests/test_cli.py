from __future__ import annotations

import json
from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import subprocess
import sys
import unittest


REPO_ROOT = Path(__file__).resolve().parents[1]


def run_cli(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "witness", *arguments],
        cwd=REPO_ROOT,
        text=True,
        encoding="utf-8",
        capture_output=True,
        check=False,
    )


class CliContractTests(unittest.TestCase):
    def test_version_and_help(self):
        version = run_cli("--version")
        self.assertEqual(version.returncode, 0)
        self.assertIn("witness 1.5.4", version.stdout)
        help_result = run_cli("--help")
        self.assertEqual(help_result.returncode, 0)
        self.assertIn("Exit status", help_result.stdout)
        self.assertIn("UNDECIDED", help_result.stdout)
        self.assertIn("full-match", help_result.stdout)

    def test_equivalent_plain_output_exit_zero(self):
        result = run_cli("a|b", "[ab]")
        self.assertEqual(result.returncode, 0)
        self.assertIn("EQUIVALENT", result.stdout)
        self.assertIn("exactly the same byte strings", result.stdout)
        self.assertIn("Explored:", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_different_plain_output_exit_one(self):
        result = run_cli("ab|cd", "a(b|c)d")
        self.assertEqual(result.returncode, 1)
        self.assertIn("DIFFERENT", result.stdout)
        self.assertIn("Shortest witness: b'ab' (2 bytes)", result.stdout)
        self.assertIn("Hex: 61 62", result.stdout)
        self.assertIn("Accepted by: pattern 1 only", result.stdout)
        self.assertEqual(result.stderr, "")

    def test_empty_witness_is_displayed(self):
        result = run_cli("a*", "a+")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Shortest witness: b'' (0 bytes)", result.stdout)
        self.assertIn("Hex: (empty)", result.stdout)
        self.assertIn("Accepted by: pattern 1 only", result.stdout)

    def test_second_pattern_side_is_not_confused(self):
        result = run_cli("a+", "a*")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Accepted by: pattern 2 only", result.stdout)

    def test_dash_leading_patterns_are_patterns_not_options(self):
        escaped_dash_a = "\\-a"
        equivalent = run_cli("-a", escaped_dash_a)
        self.assertEqual(equivalent.returncode, 0)
        self.assertIn("EQUIVALENT", equivalent.stdout)
        not_help = run_cli("-h", "a")
        self.assertEqual(not_help.returncode, 1)
        self.assertIn("DIFFERENT", not_help.stdout)
        self.assertIn("Shortest witness: b'a'", not_help.stdout)
        self.assertIn("Accepted by: pattern 2 only", not_help.stdout)

    def test_explicit_terminator_allows_option_named_patterns(self):
        plain = run_cli("--", "--json", "\\-\\-json")
        self.assertEqual(plain.returncode, 0)
        self.assertIn("EQUIVALENT", plain.stdout)
        machine = run_cli("--json", "--", "--json", "\\-\\-json")
        self.assertEqual(machine.returncode, 0)
        self.assertEqual(json.loads(machine.stdout)["status"], "EQUIVALENT")

    def test_invalid_and_unsupported_exit_two_on_stderr(self):
        invalid = run_cli("a{", "a")
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(invalid.stdout, "")
        self.assertIn("INVALID in pattern 1 at column", invalid.stderr)
        second = run_cli("a", "([a)")
        self.assertEqual(second.returncode, 2)
        self.assertIn("INVALID in pattern 2", second.stderr)
        unsupported = run_cli("a*?", "a*")
        self.assertEqual(unsupported.returncode, 2)
        self.assertIn("UNSUPPORTED in pattern 1", unsupported.stderr)

    def test_undecided_exit_three(self):
        result = run_cli("a", "b", "--max-product-states", "1")
        self.assertEqual(result.returncode, 3)
        self.assertIn("UNDECIDED", result.stdout)
        self.assertIn("No equivalence claim is made", result.stdout)
        self.assertIn("product-state", result.stdout)

    def test_work_unit_budget_cli_override(self):
        arguments = ("(a|b)*a[ab]{5}", "(a|b)*a[ab]{6}")
        capped = run_cli(*arguments, "--max-work-units", "10")
        self.assertEqual(capped.returncode, 3)
        self.assertIn("work-unit", capped.stdout)
        unrestricted = run_cli(*arguments)
        self.assertEqual(unrestricted.returncode, 1)
        self.assertIn("Shortest witness: b'aaaaaa'", unrestricted.stdout)

    def test_limit_override_controls_undecided_vs_different(self):
        arguments = ("(a|b)*a[ab]{4}", "(a|b)*a[ab]{5}")
        capped = run_cli(*arguments, "--max-product-states", "5", "--max-dfa-states", "5")
        self.assertEqual(capped.returncode, 3)
        unrestricted = run_cli(*arguments)
        self.assertEqual(unrestricted.returncode, 1)
        self.assertIn("Shortest witness: b'aaaaa'", unrestricted.stdout)

    def test_json_different_shape(self):
        result = run_cli("--json", "ab|cd", "a(b|c)d")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["witness"]["hex"], "6162")
        self.assertEqual(payload["witness"]["repr"], "b'ab'")
        self.assertEqual(payload["witness"]["length"], 2)
        self.assertEqual(payload["witness"]["accepted_by"], "first")
        self.assertEqual(payload["stats"]["product_states"], 4)
        self.assertGreater(payload["stats"]["transitions_checked"], 0)

    def test_json_empty_witness_shape(self):
        result = run_cli("--json", "a*", "a+")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["witness"]["hex"], "")
        self.assertEqual(payload["witness"]["repr"], "b''")
        self.assertEqual(payload["witness"]["length"], 0)

    def test_json_equivalent_shape(self):
        result = run_cli("--json", "a|b", "[ab]")
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "EQUIVALENT")
        self.assertNotIn("witness", payload)
        self.assertEqual(payload["stats"]["product_states"], 4)
        self.assertEqual(payload["stats"]["transitions_checked"], 1024)

    def test_json_error_and_undecided_shapes(self):
        invalid = run_cli("--json", "a*?", "a")
        self.assertEqual(invalid.returncode, 2)
        payload = json.loads(invalid.stdout)
        self.assertEqual(payload["status"], "UNSUPPORTED")
        self.assertEqual(payload["side"], "first")
        self.assertEqual(payload["column"], 3)
        undecided = run_cli("--json", "a", "b", "--max-product-states", "1")
        self.assertEqual(undecided.returncode, 3)
        payload = json.loads(undecided.stdout)
        self.assertEqual(payload["status"], "UNDECIDED")
        self.assertEqual(payload["resource"], "product_states")
        self.assertNotIn("EQUIVALENT", undecided.stdout)
        work = run_cli("--json", "a", "a", "--max-work-units", "0")
        self.assertEqual(work.returncode, 2)
        self.assertIn("positive integer", work.stderr)

    def test_invalid_budget_argument_is_usage_error(self):
        zero = run_cli("a", "a", "--max-product-states", "0")
        self.assertEqual(zero.returncode, 2)
        self.assertIn("positive integer", zero.stderr)
        text = run_cli("a", "a", "--max-product-states", "many")
        self.assertEqual(text.returncode, 2)
        self.assertIn("positive integer", text.stderr.lower())
        self.assertIn("error", text.stderr.lower())

    def test_internal_invariant_failure_maps_to_documented_exit_four(self):
        from witness import automata, cli

        original = automata._simulate
        try:
            automata._simulate = lambda nfa, data, work=None: True
            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = cli.main(["--json", "a", "b"])
            self.assertEqual(code, 4)
            payload = json.loads(stdout.getvalue())
            self.assertEqual(payload["status"], "INTERNAL_ERROR")
            self.assertIn("did not distinguish", payload["message"])

            stdout, stderr = StringIO(), StringIO()
            with redirect_stdout(stdout), redirect_stderr(stderr):
                code = cli.main(["a", "b"])
            self.assertEqual(code, 4)
            self.assertIn("INTERNAL ERROR", stderr.getvalue())
        finally:
            automata._simulate = original

    def test_printable_scope_reports_typed_witness_in_plain_and_json(self):
        plain = run_cli("--printable", "a\\*", "a.")
        self.assertEqual(plain.returncode, 1)
        self.assertIn("Shortest witness: b'a\\x00' (2 bytes)", plain.stdout)
        self.assertIn("Scope: printable ASCII 0x20-0x7E", plain.stdout)
        self.assertIn("Scoped shortest witness: b'a ' (2 bytes)", plain.stdout)
        self.assertIn("Scoped hex: 61 20", plain.stdout)
        self.assertIn("Scoped accepted by: pattern 2 only", plain.stdout)
        self.assertEqual(plain.stderr, "")

        machine = run_cli("--json", "--printable", "a\\*", "a.")
        self.assertEqual(machine.returncode, 1)
        payload = json.loads(machine.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["scope"]["kind"], "printable")
        self.assertEqual(payload["scope"]["pattern"], "[\\x20-\\x7e]*")
        self.assertEqual(payload["scope"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["witness"]["hex"], "6120")
        self.assertEqual(payload["scope"]["witness"]["accepted_by"], "second")

    def test_within_scope_reports_none_and_equivalent(self):
        none = run_cli("--within", "[0-9]+", "a\\*", "a.")
        self.assertEqual(none.returncode, 1)
        self.assertIn("Scope: within '[0-9]+'", none.stdout)
        self.assertIn("No distinguishing input exists inside this scope", none.stdout)
        self.assertNotIn("Scoped shortest witness", none.stdout)

        none_json = run_cli("--json", "--within", "[0-9]+", "a\\*", "a.")
        payload = json.loads(none_json.stdout)
        self.assertEqual(payload["scope"]["status"], "NONE")
        self.assertEqual(payload["scope"]["kind"], "within")
        self.assertGreater(payload["scope"]["product_states"], 0)

        equal = run_cli("--json", "--within", "[0-9]+", "a|b", "[ab]")
        self.assertEqual(equal.returncode, 0)
        payload = json.loads(equal.stdout)
        self.assertEqual(payload["status"], "EQUIVALENT")
        self.assertEqual(payload["scope"]["status"], "EQUIVALENT")

    def test_invalid_scope_and_mutually_exclusive_flags(self):
        invalid = run_cli("--within", "[", "a", "b")
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("INVALID in scope pattern", invalid.stderr)
        machine = run_cli("--json", "--within", "[", "a", "b")
        self.assertEqual(machine.returncode, 2)
        payload = json.loads(machine.stdout)
        self.assertEqual(payload["side"], "scope")
        self.assertEqual(payload["status"], "INVALID")

        both = run_cli("--printable", "--within", "[a-z]+", "a", "b")
        self.assertEqual(both.returncode, 2)
        self.assertIn("not allowed with argument", both.stderr)

    def test_within_accepts_option_looking_scope_value(self):
        result = run_cli("--within", "--bad", "a", "b")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Scope: within '--bad'", result.stdout)
        self.assertIn("No distinguishing input exists inside this scope", result.stdout)

    def test_scope_budget_failure_does_not_override_global_verdict(self):
        # A scope pattern that exceeds NFA budget must not turn a global
        # EQUIVALENT/DIFFERENT into global UNDECIDED or change its exit code.
        equal = run_cli("--max-nfa-states", "5", "--within", "a{10}", "a", "a")
        self.assertEqual(equal.returncode, 0)
        self.assertIn("EQUIVALENT", equal.stdout)
        different = run_cli(
            "--json", "--max-nfa-states", "5", "--within", "a{10}", "a", "b"
        )
        self.assertEqual(different.returncode, 1)
        payload = json.loads(different.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["witness"]["hex"], "61")
        self.assertEqual(payload["scope"]["status"], "UNDECIDED")
        self.assertEqual(payload["scope"]["resource"], "nfa_states")

    def test_empty_scope_and_equals_form(self):
        # `--within=` is an explicit empty-string scope pattern, which accepts
        # only the empty input. It must work without being read as an option.
        empty_scope = run_cli("--json", "--within=", "a?", "a")
        self.assertEqual(empty_scope.returncode, 1)
        payload = json.loads(empty_scope.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["witness"]["hex"], "")
        self.assertEqual(payload["scope"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["witness"]["hex"], "")
        self.assertEqual(payload["scope"]["witness"]["accepted_by"], "first")

    def test_directions_plain_report_reports_old_only_and_new_only(self):
        result = run_cli("--directions", "[a-z]{2,5}", "[a-z]{3,6}")
        self.assertEqual(result.returncode, 1)
        self.assertIn("Directions (pattern 1 = old, pattern 2 = new)", result.stdout)
        self.assertIn("OLD_ONLY (pattern 1 accepts, pattern 2 rejects): b'aa' (2 bytes)", result.stdout)
        self.assertIn(
            "NEW_ONLY (pattern 2 accepts, pattern 1 rejects): b'aaaaaa' (6 bytes)",
            result.stdout,
        )
        self.assertIn("Shortest witness: b'aa'", result.stdout)

    def test_directions_json_with_scope(self):
        result = run_cli(
            "--json", "--directions", "--within", "[a-z]{2,5}",
            "[a-z]{2,5}", "[a-z]{3,6}",
        )
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["directions"]["first_only"]["status"], "FOUND")
        self.assertEqual(payload["directions"]["first_only"]["witness"]["hex"], "6161")
        self.assertEqual(payload["directions"]["second_only"]["status"], "FOUND")
        self.assertEqual(
            payload["directions"]["second_only"]["witness"]["hex"], "616161616161"
        )
        self.assertEqual(payload["scope"]["directions"]["first_only"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["directions"]["second_only"]["status"], "NONE")
        self.assertEqual(payload["scope"]["witness"]["hex"], "6161")

    def test_directions_equivalent_reports_two_none_outcomes(self):
        result = run_cli("--json", "--directions", "a|b", "[ab]")
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "EQUIVALENT")
        self.assertEqual(payload["directions"]["first_only"]["status"], "NONE")
        self.assertEqual(payload["directions"]["second_only"]["status"], "NONE")

    def test_directions_with_scope_budget_failure_keeps_global_directions(self):
        result = run_cli(
            "--json", "--directions", "--max-nfa-states", "5",
            "--within", "a{10}", "a", "b",
        )
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["status"], "DIFFERENT")
        self.assertEqual(payload["directions"]["first_only"]["status"], "FOUND")
        self.assertEqual(payload["directions"]["first_only"]["witness"]["hex"], "61")
        self.assertEqual(payload["directions"]["second_only"]["status"], "FOUND")
        self.assertEqual(payload["directions"]["second_only"]["witness"]["hex"], "62")
        self.assertEqual(payload["scope"]["status"], "UNDECIDED")
        self.assertEqual(payload["scope"]["directions"]["first_only"]["status"], "UNDECIDED")
        self.assertEqual(payload["scope"]["directions"]["second_only"]["status"], "UNDECIDED")

    def test_directions_keeps_scoped_witness_minimal_with_tight_replay_work(self):
        base = [
            "--json", "--max-work-units", "50", "--within", "[ab]{1,3}",
            "(?:ab*)?", "(a|b)",
        ]
        with_directions = run_cli("--directions", *base)
        self.assertEqual(with_directions.returncode, 1)
        payload = json.loads(with_directions.stdout)
        self.assertEqual(payload["scope"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["witness"]["hex"], "62")
        self.assertEqual(payload["scope"]["witness"]["accepted_by"], "second")
        self.assertEqual(payload["scope"]["directions"]["first_only"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["directions"]["second_only"]["status"], "FOUND")
        self.assertEqual(payload["scope"]["directions"]["second_only"]["witness"]["hex"], "62")

        without = run_cli(*base)
        plain_payload = json.loads(without.stdout)
        self.assertEqual(plain_payload["scope"]["witness"]["hex"], "62")
        self.assertEqual(
            payload["scope"]["witness"], plain_payload["scope"]["witness"]
        )

        printable = run_cli(
            "--json", "--directions", "--max-work-units", "225",
            "--printable", "ab+", "(a|b)",
        )
        self.assertEqual(printable.returncode, 1)
        printable_payload = json.loads(printable.stdout)
        self.assertEqual(printable_payload["scope"]["witness"]["hex"], "61")
        self.assertEqual(printable_payload["scope"]["witness"]["accepted_by"], "second")

    def test_partial_directional_results_never_synthesise_scoped_witness(self):
        from witness.automata import DirectionOutcome, DirectionalSearch
        from witness.cli import _scoped_from_directions

        partial = DirectionalSearch(
            DirectionOutcome("FOUND", b"ab"),
            DirectionOutcome("UNDECIDED", reason="product_states"),
        )
        self.assertIsNone(_scoped_from_directions(partial))
        complete = DirectionalSearch(
            DirectionOutcome("FOUND", b"ab"),
            DirectionOutcome("FOUND", b"b"),
        )
        synthesized = _scoped_from_directions(complete)
        self.assertIsNotNone(synthesized)
        assert synthesized is not None
        self.assertEqual(synthesized.witness, b"b")
        self.assertEqual(synthesized.accepted_by, "second")


if __name__ == "__main__":
    unittest.main()
