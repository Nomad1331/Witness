"""CI demonstration: a blocked migration exits 1; an allowed one exits 0."""

from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile


REPO_ROOT = Path(__file__).resolve().parents[1]


def run_contract(contract: Path, *extra: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "witness.contracts", str(contract), *extra],
        cwd=REPO_ROOT, text=True, encoding="utf-8", capture_output=True, check=False,
    )


def main() -> int:
    with tempfile.TemporaryDirectory() as directory:
        temp = Path(directory)
        blocked_test = temp / "blocked_test.py"
        blocked = run_contract(
            REPO_ROOT / "examples" / "username-migration.json",
            "--json", "--emit-test", str(blocked_test),
        )
        payload = json.loads(blocked.stdout)
        assert blocked.returncode == 1, blocked
        assert payload["decision"] == "BLOCKED", payload
        assert payload["violations"] == ["UNEXPECTED_NARROWING"], payload
        assert [check["status"] for check in payload["execution_checks"]] == ["VERIFIED", "VERIFIED"]
        failed = subprocess.run(
            [sys.executable, str(blocked_test)], cwd=REPO_ROOT,
            text=True, capture_output=True, check=False,
        )
        assert failed.returncode == 1 and "FAILED (failures=1)" in failed.stderr, failed

        document = json.loads(
            (REPO_ROOT / "examples" / "username-migration.json").read_text(encoding="utf-8")
        )
        document["policy"]["allow_narrowing"] = True
        allowed_contract = temp / "allowed.json"
        allowed_contract.write_text(json.dumps(document), encoding="utf-8")
        allowed_test = temp / "allowed_test.py"
        allowed = run_contract(
            allowed_contract, "--json", "--emit-test", str(allowed_test)
        )
        allowed_payload = json.loads(allowed.stdout)
        assert allowed.returncode == 0, allowed
        assert allowed_payload["decision"] == "PASS", allowed_payload
        passed = subprocess.run(
            [sys.executable, str(allowed_test)], cwd=REPO_ROOT,
            text=True, capture_output=True, check=False,
        )
        assert passed.returncode == 0, passed
    print("Migration gate demo: PASS (blocked migration exit 1; allowed migration exit 0)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
