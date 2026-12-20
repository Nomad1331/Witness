"""Reproduce the pinned upstream validators.mac_address migration case study."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile


CASE = Path(__file__).resolve().parent
ROOT = CASE.parents[1]
HASHES = {
    "upstream/old/validators/mac_address.py": "1206b80bcdcd6a528ede7823140ecd49f92cebf9cfe577ef47e3f4140d7fbc2c",
    "upstream/new/validators/mac_address.py": "53bca6c1d8b2d7755aa6ebb054113485c005cf147be87d49ba5c71c4fee93a65",
    "upstream/old/validators/utils.py": "f1840ca47947542471a543f887c091725f5b115396307ae2da109419b036484f",
    "upstream/new/validators/utils.py": "f1840ca47947542471a543f887c091725f5b115396307ae2da109419b036484f",
}


def run_contract(contract: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "witness.contracts", str(contract), *extra],
        cwd=ROOT, text=True, encoding="utf-8", capture_output=True, check=False,
    )


def main() -> int:
    if str(ROOT) not in sys.path:
        sys.path.insert(0, str(ROOT))
    for relative, expected in HASHES.items():
        # Git may check text files out with CRLF on Windows; upstream bytes
        # are LF. Hash the line-ending-normalised content.
        data = (CASE / relative).read_bytes().replace(b"\r\n", b"\n")
        actual = hashlib.sha256(data).hexdigest()
        assert actual == expected, (relative, actual)
    print("Upstream vendored file hashes: VERIFIED (4 files)")

    from case_studies.validators_mac.adapters import new_validate, old_validate
    from witness.contracts import _conformance_probes, load_contract

    witness = b"00-00-00-00-00:00"
    assert old_validate(witness) is True and new_validate(witness) is False
    assert old_validate(b"00-1A-2b-3c-4D-5e") is True
    assert new_validate(b"00-1A-2b-3c-4D-5e") is True
    sample_probes = _conformance_probes(load_contract(CASE / "contract.json"))
    letters = {byte for probe in sample_probes for byte in probe if byte in b"ABCDEFabcdef"}
    assert letters == set(b"ABCDEFabcdef"), letters
    print(f"Actual vendored validators: old({witness!r})=True, new=False; canonical hyphen MAC accepted by both")

    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        allowed = run_contract(CASE / "contract.json", "--json", "--emit-test", str(temp / "allowed_test.py"))
        payload = json.loads(allowed.stdout)
        assert allowed.returncode == 0, allowed
        assert payload["decision"] == "PASS", payload
        assert payload["directions"]["first_only"]["witness"]["hex"] == witness.hex()
        assert payload["directions"]["second_only"]["status"] == "NONE"
        assert payload["execution_checks"][0]["status"] == "VERIFIED"
        assert payload["execution_checks"][0]["old_actual"] is True
        assert payload["execution_checks"][0]["new_actual"] is False
        assert payload["conformance"]["status"] == "NO_DIVERGENCE_OBSERVED"
        assert payload["conformance"]["probes_checked"] > 0
        assert payload["conformance"]["positive_probes"] > 0
        assert payload["conformance"]["positive_probes"] == 332
        passed = subprocess.run(
            [sys.executable, str(temp / "allowed_test.py")], cwd=ROOT,
            text=True, capture_output=True, check=False,
        )
        assert passed.returncode == 0, passed
        print(
            "Pinned upstream contract: PASS, old-only witness b'00-00-00-00-00:00', "
            f"{payload['conformance']['probes_checked']} conformance probes "
            f"({payload['conformance']['positive_probes']} positive), generated test passes"
        )

        document = json.loads((CASE / "contract.json").read_text(encoding="utf-8"))
        document["policy"]["allow_narrowing"] = False
        blocked_contract = temp / "blocked.json"
        blocked_contract.write_text(json.dumps(document), encoding="utf-8")
        blocked = run_contract(blocked_contract, "--json", "--emit-test", str(temp / "blocked_test.py"))
        blocked_payload = json.loads(blocked.stdout)
        assert blocked.returncode == 1, blocked
        assert blocked_payload["decision"] == "BLOCKED", blocked_payload
        assert blocked_payload["violations"] == ["UNEXPECTED_NARROWING"]
        failed = subprocess.run(
            [sys.executable, str(temp / "blocked_test.py")], cwd=ROOT,
            text=True, capture_output=True, check=False,
        )
        assert failed.returncode == 1 and "FAILED (failures=1)" in failed.stderr, failed
        print("Policy disallows this real narrowing: BLOCKED exit1; generated test fails exactly one method")

        drifted = json.loads((CASE / "contract.json").read_text(encoding="utf-8"))
        drifted["new"]["validator"] = "case_studies.validators_mac.adapters:old_validate"
        drift_contract = temp / "drift.json"
        drift_contract.write_text(json.dumps(drifted), encoding="utf-8")
        drift = run_contract(drift_contract, "--json")
        drift_payload = json.loads(drift.stdout)
        assert drift.returncode == 5, drift
        assert drift_payload["decision"] == "MISMATCH", drift_payload
        assert any(check["status"] == "MISMATCH" for check in drift_payload["execution_checks"])
        print("Negative control (new callable replaced by old): MISMATCH exit5")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
