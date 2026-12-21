from __future__ import annotations

from dataclasses import replace
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest

from witness.contracts import (
    ContractError,
    DEFAULT_VALIDATOR_TIMEOUT,
    build_parser,
    decision_json,
    evaluate_contract,
    generate_unittest,
    load_contract,
    parse_contract,
)
from witness.limits import DEFAULT_LIMITS, Limits


REPO_ROOT = Path(__file__).resolve().parents[1]


def contract_document(**policy_overrides):
    policy = {"allow_widening": True, "allow_narrowing": False}
    policy.update(policy_overrides)
    return {
        "validator": {"name": "username"},
        "old": {"pattern": "[a-z]{2,5}"},
        "new": {"pattern": "[a-z]{3,6}"},
        "domain": {"pattern": "[a-z]{2,6}"},
        "policy": policy,
    }


def accept_5000(value: bytes) -> bool:
    """Validator used by the raised-limit conformance regression."""

    return value == b"a" * 5000


def run_contract(*arguments: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "witness.contracts", *arguments],
        cwd=REPO_ROOT, text=True, encoding="utf-8", capture_output=True, check=False,
    )


class ContractParsingTests(unittest.TestCase):
    def test_valid_document(self):
        contract = parse_contract(contract_document())
        self.assertEqual(contract.name, "username")
        self.assertEqual(contract.old, "[a-z]{2,5}")
        self.assertEqual(contract.domain, "[a-z]{2,6}")
        self.assertTrue(contract.allow_widening)
        self.assertFalse(contract.allow_narrowing)

    def test_domain_is_optional_but_policy_is_explicit(self):
        document = contract_document()
        del document["domain"]
        self.assertIsNone(parse_contract(document).domain)
        del document["policy"]["allow_widening"]
        with self.assertRaises(ContractError):
            parse_contract(document)

    def test_unknown_keys_and_wrong_types_are_rejected(self):
        document = contract_document()
        document["extra"] = 1
        with self.assertRaises(ContractError):
            parse_contract(document)

    def test_names_are_printable_ascii_only(self):
        for unsafe in ("用户", "a\x00b", "a\nb", "\ud800"):
            document = contract_document()
            document["validator"]["name"] = unsafe
            with self.subTest(name=repr(unsafe)), self.assertRaises(ContractError):
                parse_contract(document)

    def test_duplicate_json_keys_are_rejected(self):
        path = Path(tempfile.mkdtemp()) / "duplicate.json"
        self.addCleanup(lambda: path.unlink(missing_ok=True))
        path.write_text(
            '{"validator":{"name":"x"},"old":{"pattern":"a"},"new":{"pattern":"b"},'
            '"policy":{"allow_narrowing":false,"allow_narrowing":true,"allow_widening":true}}',
            encoding="utf-8",
        )
        with self.assertRaises(ContractError):
            load_contract(path)
        document = contract_document()
        document["policy"]["allow_narrowing"] = "false"
        with self.assertRaises(ContractError):
            parse_contract(document)
        document = contract_document()
        document["validator"]["name"] = "   "
        with self.assertRaises(ContractError):
            parse_contract(document)


class ContractEvaluationTests(unittest.TestCase):
    def test_example_blocks_unexpected_narrowing(self):
        decision = evaluate_contract(parse_contract(contract_document()))
        self.assertEqual(decision.decision, "BLOCKED")
        self.assertEqual(decision.violations, ("UNEXPECTED_NARROWING",))
        self.assertEqual(decision.directions.first_only.witness, b"aa")
        self.assertEqual(decision.directions.second_only.witness, b"aaaaaa")

    def test_allowing_both_changes_passes(self):
        decision = evaluate_contract(
            parse_contract(contract_document(allow_narrowing=True))
        )
        self.assertEqual(decision.decision, "PASS")
        self.assertEqual(decision.violations, ())

    def test_widening_can_be_blocked_by_policy(self):
        old = "[a-z]{2,5}"
        new = "[a-z]{3,6}"
        document = contract_document(allow_widening=False, allow_narrowing=True)
        document["old"]["pattern"] = new
        document["new"]["pattern"] = old
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "BLOCKED")
        self.assertEqual(decision.violations, ("UNEXPECTED_WIDENING",))
        self.assertEqual(decision.directions.second_only.witness, b"aa")

    def test_strict_equivalence_blocks_both_directions(self):
        decision = evaluate_contract(
            parse_contract(contract_document(allow_widening=False, allow_narrowing=False))
        )
        self.assertEqual(decision.decision, "BLOCKED")
        self.assertEqual(
            decision.violations, ("UNEXPECTED_NARROWING", "UNEXPECTED_WIDENING")
        )

    def test_equivalent_patterns_pass(self):
        document = contract_document()
        document["new"]["pattern"] = "[a-z]{2,5}"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "PASS")
        self.assertEqual(decision.directions.first_only.status, "NONE")
        self.assertEqual(decision.directions.second_only.status, "NONE")

    def test_partial_result_yields_undecided_not_pass(self):
        document = contract_document()
        document["old"]["pattern"] = "a+"
        document["new"]["pattern"] = "a*"
        del document["domain"]
        decision = evaluate_contract(
            parse_contract(document), Limits(max_product_states=1)
        )
        self.assertEqual(decision.directions.first_only.status, "UNDECIDED")
        self.assertEqual(decision.directions.second_only.witness, b"")
        self.assertEqual(decision.decision, "UNDECIDED")
        self.assertEqual(decision.violations, ())

    def test_replay_budget_does_not_demote_a_found_violation(self):
        document = contract_document(allow_widening=False, allow_narrowing=True)
        document["old"]["pattern"] = "[a-z]{3,6}"
        document["new"]["pattern"] = "[a-z]{2,5}"
        del document["domain"]
        decision = evaluate_contract(
            parse_contract(document), Limits(max_work_units=410)
        )
        self.assertEqual(decision.decision, "BLOCKED")
        self.assertEqual(decision.violations, ("UNEXPECTED_WIDENING",))
        self.assertEqual(decision.directions.second_only.status, "FOUND")
        self.assertEqual(decision.directions.second_only.witness, b"aa")

    def test_generated_tests_use_dotall_like_witness(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = "\\n."
        document["new"]["pattern"] = "\\n[\\x00-\\x09]"
        del document["domain"]
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "PASS")
        self.assertEqual(decision.directions.first_only.witness, b"\n\n")
        source = generate_unittest(decision)
        self.assertIn("re.compile(b'\\\\n.', re.DOTALL)", source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "dotall_test.py"
            path.write_text(source, encoding="utf-8")
            finished = subprocess.run(
                [sys.executable, str(path)], text=True, capture_output=True, check=False
            )
            self.assertEqual(finished.returncode, 0, finished.stderr)

    def test_validator_adapters_verify_found_witnesses(self):
        document = contract_document()
        document["old"]["validator"] = "examples.username_validator:old_validate"
        document["new"]["validator"] = "examples.username_validator:new_validate"
        contract = parse_contract(document)
        self.assertEqual(contract.old_validator, "examples.username_validator:old_validate")
        decision = evaluate_contract(contract)
        self.assertEqual(decision.decision, "BLOCKED")
        self.assertEqual([check.status for check in decision.execution_checks], ["VERIFIED", "VERIFIED"])
        self.assertEqual(decision.execution_checks[0].old_actual, True)
        self.assertEqual(decision.execution_checks[0].new_actual, False)
        self.assertEqual(decision.execution_checks[1].old_actual, False)
        self.assertEqual(decision.execution_checks[1].new_actual, True)

    def test_validator_adapter_mismatch_is_not_a_policy_pass(self):
        document = contract_document()
        document["old"]["validator"] = "examples.username_validator:old_validate"
        document["new"]["validator"] = "examples.username_validator:drift_new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "MISMATCH")
        self.assertTrue(any(check.status == "MISMATCH" for check in decision.execution_checks))
        self.assertTrue(all(check.detail for check in decision.execution_checks if check.status == "MISMATCH"))

    def test_validator_refs_must_be_paired_and_shaped(self):
        document = contract_document()
        document["old"]["validator"] = "examples.username_validator:old_validate"
        with self.assertRaises(ContractError):
            parse_contract(document)
        document["new"]["validator"] = "not-a-module-ref"
        with self.assertRaises(ContractError):
            parse_contract(document)

    def test_generated_validator_backed_tests_pass_for_allowed_policy(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["validator"] = "examples.username_validator:old_validate"
        document["new"]["validator"] = "examples.username_validator:new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "PASS")
        source = generate_unittest(decision)
        self.assertIn("OLD_VALIDATOR = _load_validator", source)
        self.assertIn("self.assertIs(OLD_VALIDATOR(value), True)", source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "validator_test.py"
            path.write_text(source, encoding="utf-8")
            finished = subprocess.run(
                [sys.executable, str(path)], cwd=REPO_ROOT,
                text=True, capture_output=True, check=False,
            )
            self.assertEqual(finished.returncode, 0, finished.stderr)

    def test_generated_unittest_is_executable_and_checks_both_sides(self):
        decision = evaluate_contract(parse_contract(contract_document(allow_narrowing=True)))
        source = generate_unittest(decision)
        compile(source, "<generated>", "exec")
        self.assertIn("class TestUsernameMigration(unittest.TestCase):", source)
        self.assertIn("def test_1_old_only_narrowing", source)
        self.assertIn("def test_2_new_only_widening", source)
        self.assertIn("value = b'aa'", source)
        self.assertIn("value = b'aaaaaa'", source)
        self.assertIn("self.DOMAIN.fullmatch(value)", source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "generated_test.py"
            path.write_text(source, encoding="utf-8")
            run = subprocess.run(
                [sys.executable, str(path)], text=True, capture_output=True, check=False
            )
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertIn("Ran 2 tests", run.stderr)


    def test_nonbool_validator_results_are_errors_and_generated_tests_fail(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["validator"] = "examples.username_validator:int_old_validate"
        document["new"]["validator"] = "examples.username_validator:int_new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "MISMATCH")
        self.assertEqual(len(decision.execution_checks), 2)
        for check in decision.execution_checks:
            self.assertEqual(check.status, "ERROR")
            self.assertIn("returned int, expected bool", check.detail or "")
        source = generate_unittest(decision)
        self.assertIn("self.assertIs(OLD_VALIDATOR(value), True)", source)
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "nonbool_test.py"
            path.write_text(source, encoding="utf-8")
            finished = subprocess.run(
                [sys.executable, str(path)], cwd=REPO_ROOT,
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(finished.returncode, 0)

    def test_validator_exception_and_systemexit_are_typed_errors(self):
        for broken in ("raises_validate", "exits_validate"):
            document = contract_document()
            document["old"]["validator"] = "examples.username_validator:old_validate"
            document["new"]["validator"] = f"examples.username_validator:{broken}"
            decision = evaluate_contract(parse_contract(document))
            self.assertEqual(decision.decision, "MISMATCH")
            self.assertTrue(all(check.status == "ERROR" for check in decision.execution_checks))
            self.assertTrue(all(check.detail for check in decision.execution_checks))
        with tempfile.TemporaryDirectory() as directory:
            module = Path(directory) / "exits_on_import.py"
            module.write_text("raise SystemExit(7)\n", encoding="utf-8")
            sys.path.insert(0, directory)
            try:
                document = contract_document()
                document["old"]["validator"] = "exits_on_import:old_validate"
                document["new"]["validator"] = "exits_on_import:new_validate"
                with self.assertRaises(ContractError):
                    evaluate_contract(parse_contract(document))
            finally:
                sys.path.remove(directory)


    def test_conformance_probes_catch_stale_declarations_on_equal_patterns(self):
        document = contract_document(allow_narrowing=True)
        document["new"]["pattern"] = document["old"]["pattern"]
        document["old"]["validator"] = "examples.username_validator:old_validate"
        document["new"]["validator"] = "examples.username_validator:new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.directions.first_only.status, "NONE")
        self.assertEqual(decision.directions.second_only.status, "NONE")
        self.assertEqual(decision.decision, "MISMATCH")
        self.assertGreater(decision.conformance_probes, 0)
        self.assertTrue(decision.conformance_divergences)

        # Raised per-pattern limits must also reach conformance matching; this
        # contract needs more than the default 4096 NFA states.
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = "a{5000}"
        document["new"]["pattern"] = "a{5000}"
        document["old"]["validator"] = "tests.test_contracts:accept_5000"
        document["new"]["validator"] = "tests.test_contracts:accept_5000"
        del document["domain"]
        raised = evaluate_contract(
            parse_contract(document),
            replace(DEFAULT_LIMITS, max_nfa_states=12000),
        )
        self.assertEqual(raised.decision, "PASS")
        self.assertEqual(raised.conformance_probes, 512)
        self.assertEqual(raised.conformance_divergences, ())

    def test_noisy_badstr_and_attr_trap_validators_are_contained(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = "a"
        document["new"]["pattern"] = "a"
        document["old"]["validator"] = "examples.username_validator:noisy_old_validate"
        document["new"]["validator"] = "examples.username_validator:noisy_new_validate"
        del document["domain"]
        noisy = evaluate_contract(parse_contract(document))
        self.assertEqual(noisy.decision, "PASS")
        self.assertGreater(noisy.conformance_probes, 0)
        self.assertEqual(noisy.conformance_divergences, ())

        document["old"]["validator"] = "examples.username_validator:badstr_old_validate"
        badstr = evaluate_contract(parse_contract(document))
        self.assertEqual(badstr.decision, "MISMATCH")
        self.assertTrue(
            any("BadStrError" in (item.detail or "") for item in badstr.conformance_divergences)
        )

        document["old"]["validator"] = "examples.attr_trap:old_validate"
        document["new"]["validator"] = "examples.attr_trap:new_validate"
        with self.assertRaises(ContractError):
            evaluate_contract(parse_contract(document))

    def test_generated_validator_import_exit_zero_is_a_nonzero_failure(self):
        with tempfile.TemporaryDirectory() as directory:
            module_path = Path(directory) / "v_exit0.py"
            module_path.write_text(
                "def old_validate(value):\n    return value == b'a'\n"
                "def new_validate(value):\n    return value == b'b'\n",
                encoding="utf-8",
            )
            sys.path.insert(0, directory)
            try:
                document = contract_document(allow_narrowing=True)
                del document["domain"]
                document["old"]["pattern"] = "a"
                document["new"]["pattern"] = "b"
                document["old"]["validator"] = "v_exit0:old_validate"
                document["new"]["validator"] = "v_exit0:new_validate"
                decision = evaluate_contract(parse_contract(document))
                source = generate_unittest(decision)
            finally:
                sys.path.remove(directory)
                sys.modules.pop("v_exit0", None)
            module_path.write_text("import sys\nsys.exit(0)\n", encoding="utf-8")
            generated = Path(directory) / "exit_zero_test.py"
            generated.write_text(source, encoding="utf-8")
            finished = subprocess.run(
                [sys.executable, str(generated)], cwd=directory,
                text=True, capture_output=True, check=False,
            )
            self.assertNotEqual(finished.returncode, 0)


    def test_domain_aware_probes_catch_mixed_string_and_long_minimum(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = "[a-z]{2,6}"
        document["new"]["pattern"] = "[a-z]{2,6}"
        document["domain"]["pattern"] = "[a-z]{2,6}"
        document["old"]["validator"] = "examples.username_validator:selective_old_validate"
        document["new"]["validator"] = "examples.username_validator:selective_new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "MISMATCH")
        self.assertEqual(decision.conformance_divergences[0].probe, b"abc")

        document["new"]["validator"] = "examples.username_validator:selective_abcd_new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "MISMATCH")
        self.assertEqual(decision.conformance_divergences[0].probe, b"abcd")

        document["old"]["pattern"] = "z{20}"
        document["new"]["pattern"] = "z{20}"
        document["domain"]["pattern"] = "z{20}"
        document["old"]["validator"] = "examples.username_validator:long_old_validate"
        document["new"]["validator"] = "examples.username_validator:long_new_validate"
        long = evaluate_contract(parse_contract(document))
        self.assertEqual(long.decision, "PASS")
        self.assertGreater(long.conformance_probes, 0)
        self.assertEqual(decision_json(long)["conformance"]["status"], "NO_DIVERGENCE_OBSERVED")

    def test_zero_eligible_probes_is_explicit_not_clean_evidence(self):
        literal = "z" * 20
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = literal
        document["new"]["pattern"] = literal
        document["domain"]["pattern"] = "[^\\x00-\\xff]"
        document["old"]["validator"] = "examples.username_validator:long_old_validate"
        document["new"]["validator"] = "examples.username_validator:long_new_validate"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "PASS")
        self.assertEqual(decision.conformance_probes, 0)
        self.assertEqual(decision_json(decision)["conformance"]["status"], "NO_ELIGIBLE_PROBES")

    def test_semantic_probes_cover_hex_letter_classes_on_mac_pattern(self):
        pattern = "(?:[0-9A-Fa-f]{2}[:\\-]){5}[0-9A-Fa-f]{2}"
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = pattern
        document["new"]["pattern"] = pattern
        document["domain"]["pattern"] = "[0-9A-Fa-f:\\-]{0,17}"
        document["old"]["validator"] = "examples.username_validator:mac_old_like"
        document["new"]["validator"] = "examples.username_validator:mac_no_letter_drift"
        decision = evaluate_contract(parse_contract(document))
        self.assertEqual(decision.decision, "MISMATCH")
        probe = decision.conformance_divergences[0].probe
        self.assertTrue(any(byte in b"ABCDEFabcdef" for byte in probe))
        self.assertGreater(decision.conformance_positive, 0)

        document["new"]["validator"] = "examples.username_validator:mac_reject_C_drift"
        selective = evaluate_contract(parse_contract(document))
        self.assertEqual(selective.decision, "MISMATCH")
        self.assertIn(b"C", selective.conformance_divergences[0].probe)

    def _isolated_validator_module(self, source: str) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        directory = temporary.name
        module_path = Path(directory) / "isolated_validator.py"
        module_path.write_text(source, encoding="utf-8")
        sys.path.insert(0, directory)
        self.addCleanup(lambda: sys.path.remove(directory) if directory in sys.path else None)
        self.addCleanup(lambda: sys.modules.pop("isolated_validator", None))

    def test_hung_or_crashing_validator_is_typed_error_within_hard_timeout(self):
        self._isolated_validator_module(
            "import os\n"
            "import time\n"
            "def good(value):\n"
            "    return value == b'a'\n"
            "def hang(value):\n"
            "    time.sleep(60)\n"
            "    return True\n"
            "def crash(value):\n"
            "    os._exit(7)\n"
        )
        for broken in ("hang", "crash"):
            with self.subTest(broken=broken):
                document = contract_document(allow_narrowing=True, allow_widening=True)
                document["old"]["pattern"] = "a"
                document["new"]["pattern"] = "b"
                del document["domain"]
                document["old"]["validator"] = "isolated_validator:good"
                document["new"]["validator"] = f"isolated_validator:{broken}"
                per_call = 0.5 if broken == "hang" else 2.0
                started = time.perf_counter()
                decision = evaluate_contract(
                    parse_contract(document), validator_timeout=per_call
                )
                elapsed = time.perf_counter() - started
                self.assertEqual(decision.decision, "MISMATCH")
                self.assertEqual(len(decision.execution_checks), 2)
                self.assertTrue(
                    all(check.status == "ERROR" for check in decision.execution_checks)
                )
                details = " ".join(
                    check.detail or "" for check in decision.execution_checks
                )
                if broken == "hang":
                    self.assertIn("TimeoutError", details)
                    self.assertIn("hard limit", details)
                else:
                    self.assertIn("ValidatorProcessError", details)
                    self.assertIn("exited with code 7", details)
                self.assertLess(elapsed, 10.0, "hard timeout did not bound wall clock")

    def test_validator_gets_clean_environment_and_isolated_stdio(self):
        self._isolated_validator_module(
            "import os\n"
            "def clean(value):\n"
            "    if 'WITNESS_TEST_SECRET' in os.environ or 'PYTHONPATH' in os.environ:\n"
            "        return False\n"
            "    if 'PATH' in os.environ or 'USERPROFILE' in os.environ:\n"
            "        return False\n"
            "    os.write(1, b'{not json at all}\\n')\n"
            "    print('noisy print from isolated validator')\n"
            "    return value == b'a'\n"
        )
        document = contract_document(allow_narrowing=True, allow_widening=True)
        document["old"]["pattern"] = "a"
        document["new"]["pattern"] = "a"
        del document["domain"]
        document["old"]["validator"] = "isolated_validator:clean"
        document["new"]["validator"] = "isolated_validator:clean"
        previous = os.environ.get("WITNESS_TEST_SECRET")
        os.environ["WITNESS_TEST_SECRET"] = "must-not-leak-into-worker"
        try:
            decision = evaluate_contract(parse_contract(document))
        finally:
            if previous is None:
                os.environ.pop("WITNESS_TEST_SECRET", None)
            else:
                os.environ["WITNESS_TEST_SECRET"] = previous
        self.assertEqual(decision.decision, "PASS")
        self.assertGreater(decision.conformance_probes, 0)
        self.assertEqual(decision.conformance_divergences, ())
        self.assertEqual(DEFAULT_VALIDATOR_TIMEOUT, 2.0)


class ContractCliTests(unittest.TestCase):
    def setUp(self):
        self._temp = tempfile.TemporaryDirectory()
        self.addCleanup(self._temp.cleanup)
        self.temp = Path(self._temp.name)
        self.contract_path = self.temp / "username.json"
        self.contract_path.write_text(json.dumps(contract_document()), encoding="utf-8")

    def test_cli_blocked_plain_report(self):
        result = run_contract(str(self.contract_path))
        self.assertEqual(result.returncode, 1)
        self.assertIn("Decision: BLOCKED", result.stdout)
        self.assertIn("OLD_ONLY: b'aa' (2 bytes) NOT ALLOWED", result.stdout)
        self.assertIn("NEW_ONLY: b'aaaaaa' (6 bytes) allowed", result.stdout)
        self.assertIn("Violation: UNEXPECTED_NARROWING", result.stdout)

    def test_cli_policy_pass_and_json(self):
        self.contract_path.write_text(
            json.dumps(contract_document(allow_narrowing=True)), encoding="utf-8"
        )
        result = run_contract(str(self.contract_path), "--json")
        self.assertEqual(result.returncode, 0)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["directions"]["first_only"]["witness"]["hex"], "6161")
        self.assertEqual(payload["directions"]["second_only"]["witness"]["hex"], "616161616161")
        self.assertEqual(payload["violations"], [])

    def test_cli_emits_failing_regression_tests_when_blocked(self):
        test_path = self.temp / "generated_test.py"
        result = run_contract(str(self.contract_path), "--emit-test", str(test_path))
        self.assertEqual(result.returncode, 1)
        self.assertTrue(test_path.exists())
        source = test_path.read_text(encoding="utf-8")
        self.assertIn("def test_1_old_only_narrowing", source)
        finished = subprocess.run(
            [sys.executable, str(test_path)], text=True, capture_output=True, check=False
        )
        self.assertEqual(finished.returncode, 1)
        self.assertIn("FAILED (failures=1)", finished.stderr)
        self.assertIn("test_1_old_only_narrowing", finished.stderr)

    def test_cli_invalid_contract_and_budget_undecided(self):
        bad = self.temp / "bad.json"
        bad.write_text("{not json", encoding="utf-8")
        invalid = run_contract(str(bad))
        self.assertEqual(invalid.returncode, 2)
        self.assertIn("CONTRACT ERROR", invalid.stderr)

        self.contract_path.write_text(
            json.dumps({
                "validator": {"name": "a"},
                "old": {"pattern": "a+"},
                "new": {"pattern": "a*"},
                "policy": {"allow_narrowing": False, "allow_widening": True},
            }),
            encoding="utf-8",
        )
        undecided = run_contract(
            str(self.contract_path), "--json", "--max-product-states", "1"
        )
        self.assertEqual(undecided.returncode, 3)
        self.assertEqual(json.loads(undecided.stdout)["decision"], "UNDECIDED")

    def test_cli_json_errors_are_json_and_names_are_safe(self):
        limited = run_contract(
            str(self.contract_path), "--json", "--max-nfa-states", "1"
        )
        self.assertEqual(limited.returncode, 3)
        self.assertEqual(json.loads(limited.stdout)["decision"], "UNDECIDED")
        self.assertEqual(json.loads(limited.stdout)["resource"], "nfa_states")

        broken = self.temp / "broken.json"
        broken.write_text(
            json.dumps({
                "validator": {"name": "username"},
                "old": {"pattern": "("},
                "new": {"pattern": "b"},
                "policy": {"allow_narrowing": False, "allow_widening": False},
            }),
            encoding="utf-8",
        )
        invalid = run_contract(str(broken), "--json")
        self.assertEqual(invalid.returncode, 2)
        self.assertEqual(json.loads(invalid.stdout)["decision"], "INVALID")
        self.assertIn("old pattern", json.loads(invalid.stdout)["error"])

        for unsafe in ("x\nimport os\n#", "用户", "a\x00b"):
            document = contract_document()
            document["validator"]["name"] = unsafe
            self.contract_path.write_text(json.dumps(document), encoding="utf-8")
            rejected = run_contract(str(self.contract_path), "--emit-test", str(self.temp / "x.py"))
            self.assertEqual(rejected.returncode, 2)
            self.assertFalse((self.temp / "x.py").exists())

    def test_cli_contract_work_budget_keeps_blocked_widening(self):
        document = contract_document(allow_widening=False, allow_narrowing=True)
        document["old"]["pattern"] = "[a-z]{3,6}"
        document["new"]["pattern"] = "[a-z]{2,5}"
        del document["domain"]
        self.contract_path.write_text(json.dumps(document), encoding="utf-8")
        result = run_contract(
            str(self.contract_path), "--json", "--max-work-units", "410"
        )
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["decision"], "BLOCKED")
        self.assertEqual(payload["violations"], ["UNEXPECTED_WIDENING"])

    def test_cli_adversarial_json_and_write_errors_stay_typed(self):
        huge = self.temp / "huge.json"
        huge.write_text(
            '{"validator":{"name":"x"},"old":{"pattern":"a"},"new":{"pattern":"b"},'
            '"policy":{"allow_narrowing":' + "9" * 4301 + ',"allow_widening":false}}',
            encoding="utf-8",
        )
        deep = self.temp / "deep.json"
        deep.write_text(
            '{"validator":{"name":' + "[" * 5000 + "0" + "]" * 5000
            + '},"old":{"pattern":"a"},"new":{"pattern":"b"},'
            '"policy":{"allow_narrowing":false,"allow_widening":false}}',
            encoding="utf-8",
        )
        for path in (huge, deep):
            with self.subTest(path=path.name):
                result = run_contract(str(path), "--json")
                self.assertEqual(result.returncode, 2)
                self.assertEqual(json.loads(result.stdout)["decision"], "INVALID")
                self.assertEqual(result.stderr, "")

        missing_parent = self.temp / "missing-dir" / "generated.py"
        write_error = run_contract(
            str(self.contract_path), "--json", "--emit-test", str(missing_parent)
        )
        self.assertEqual(write_error.returncode, 2)
        self.assertEqual(json.loads(write_error.stdout)["decision"], "INVALID")
        self.assertIn("cannot write test file", json.loads(write_error.stdout)["error"])

    def test_cli_repository_example_checks_actual_validator_functions(self):
        result = run_contract(str(REPO_ROOT / "examples" / "username-migration.json"), "--json")
        self.assertEqual(result.returncode, 1)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["decision"], "BLOCKED")
        self.assertEqual(payload["validators"]["old"], "examples.username_validator:old_validate")
        self.assertEqual(payload["validators"]["new"], "examples.username_validator:new_validate")
        self.assertEqual(
            [check["status"] for check in payload["execution_checks"]],
            ["VERIFIED", "VERIFIED"],
        )
        self.assertGreater(payload["conformance"]["positive_probes"], 0)

    def test_cli_noisy_json_stays_clean_and_unicode_plain_output_is_safe(self):
        document = contract_document(allow_narrowing=True)
        document["old"]["pattern"] = "a"
        document["new"]["pattern"] = "a"
        document["old"]["validator"] = "examples.username_validator:noisy_old_validate"
        document["new"]["validator"] = "examples.username_validator:noisy_new_validate"
        del document["domain"]
        self.contract_path.write_text(json.dumps(document), encoding="utf-8")
        noisy = run_contract(str(self.contract_path), "--json")
        self.assertEqual(noisy.returncode, 0)
        payload = json.loads(noisy.stdout)
        self.assertEqual(payload["decision"], "PASS")
        self.assertEqual(payload["conformance"]["status"], "NO_DIVERGENCE_OBSERVED")
        self.assertEqual(noisy.stderr, "")

        document = contract_document()
        document["old"]["validator"] = "examples.username_validator:old_validate"
        document["new"]["validator"] = "examples.username_validator:nonascii_new_validate"
        self.contract_path.write_text(json.dumps(document), encoding="utf-8")
        unsafe = run_contract(str(self.contract_path))
        self.assertEqual(unsafe.returncode, 5)
        self.assertIn("Decision: MISMATCH", unsafe.stdout)
        self.assertNotIn("Traceback", unsafe.stderr)

    def test_cli_attr_trap_is_invalid_json_not_a_process_exit(self):
        document = contract_document()
        document["old"]["validator"] = "examples.attr_trap:old_validate"
        document["new"]["validator"] = "examples.attr_trap:new_validate"
        self.contract_path.write_text(json.dumps(document), encoding="utf-8")
        result = run_contract(str(self.contract_path), "--json")
        self.assertEqual(result.returncode, 2)
        self.assertEqual(json.loads(result.stdout)["decision"], "INVALID")

    def test_cli_validator_timeout_default_override_and_validation(self):
        parser = build_parser()
        self.assertEqual(
            parser.parse_args([str(self.contract_path)]).validator_timeout, 2.0
        )
        self.assertEqual(
            parser.parse_args([
                str(self.contract_path), "--validator-timeout", "0.5"
            ]).validator_timeout,
            0.5,
        )
        for bad in ("0", "-1", "nan", "inf", "not-a-number"):
            with self.subTest(bad=bad):
                rejected = run_contract(
                    str(self.contract_path), "--validator-timeout", bad
                )
                self.assertEqual(rejected.returncode, 2)
                self.assertIn("validator-timeout", rejected.stderr)

        (self.temp / "cli_hang_validator.py").write_text(
            "import time\n"
            "def ok(value):\n"
            "    return value == b'a'\n"
            "def hang(value):\n"
            "    time.sleep(60)\n"
            "    return True\n",
            encoding="utf-8",
        )
        document = contract_document(allow_narrowing=True, allow_widening=True)
        document["old"]["pattern"] = "a"
        document["new"]["pattern"] = "b"
        del document["domain"]
        document["old"]["validator"] = "cli_hang_validator:ok"
        document["new"]["validator"] = "cli_hang_validator:hang"
        self.contract_path.write_text(json.dumps(document), encoding="utf-8")
        environment = dict(os.environ)
        environment["PYTHONPATH"] = str(self.temp) + os.pathsep + environment.get(
            "PYTHONPATH", ""
        )
        started = time.perf_counter()
        result = subprocess.run(
            [
                sys.executable, "-m", "witness.contracts", str(self.contract_path),
                "--json", "--validator-timeout", "0.5",
            ],
            cwd=REPO_ROOT,
            env=environment,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        elapsed = time.perf_counter() - started
        self.assertEqual(result.returncode, 5, result.stderr)
        payload = json.loads(result.stdout)
        self.assertEqual(payload["decision"], "MISMATCH")
        self.assertTrue(
            all(check["status"] == "ERROR" for check in payload["execution_checks"])
        )
        self.assertTrue(
            any(
                "TimeoutError" in check.get("detail", "")
                for check in payload["execution_checks"]
            )
        )
        self.assertEqual(result.stderr, "")
        self.assertLess(elapsed, 10.0, "CLI timeout did not bound wall clock")


if __name__ == "__main__":
    unittest.main()
