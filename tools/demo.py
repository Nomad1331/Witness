"""Run a short guided tour of real Witness CLI behaviour.

Usage: python tools/demo.py
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


CASES = (
    (
        "A plausible hyphen refactor that widened the language",
        ["([a-z]+-?)+", "[a-z]+(?:-[a-z]+)*"],
        1,
        ["DIFFERENT", "Shortest witness: b'a-'", "Accepted by: pattern 1 only"],
    ),
    (
        "The repaired first pattern is equivalent to the intended one",
        ["(?:[a-z]+-)*[a-z]+", "[a-z]+(?:-[a-z]+)*"],
        0,
        ["EQUIVALENT", "exactly the same byte strings"],
    ),
    (
        "The shortest witness can be the empty string",
        ["a*", "a+"],
        1,
        ["DIFFERENT", "Shortest witness: b'' (0 bytes)", "Accepted by: pattern 1 only"],
    ),
    (
        "The search covers all 256 bytes, not only visible characters",
        ["a\\*", "a."],
        1,
        ["DIFFERENT", "Shortest witness: b'a\\x00'", "Accepted by: pattern 2 only"],
    ),
    (
        "The same difference gets a human-runnable printable witness too",
        ["--printable", "a\\*", "a."],
        1,
        [
            "DIFFERENT",
            "Shortest witness: b'a\\x00'",
            "Scope: printable ASCII 0x20-0x7E",
            "Scoped shortest witness: b'a '",
            "Scoped hex: 61 20",
            "Scoped accepted by: pattern 2 only",
        ],
    ),
    (
        "A hard instance reaches the published boundary and refuses to guess",
        ["(a|b)*a[ab]{15}", "(a|b)*a[ab]{16}"],
        3,
        ["UNDECIDED", "No equivalence claim is made"],
    ),
    (
        "A migration that both narrows and widens",
        ["--directions", "[a-z]{2,5}", "[a-z]{3,6}"],
        1,
        [
            "DIFFERENT",
            "Directions (pattern 1 = old, pattern 2 = new)",
            "OLD_ONLY (pattern 1 accepts, pattern 2 rejects): b'aa' (2 bytes)",
            "NEW_ONLY (pattern 2 accepts, pattern 1 rejects): b'aaaaaa' (6 bytes)",
        ],
    ),
)


def main() -> int:
    print("Witness guided demo")
    print("===================")
    for title, patterns, expected_code, expected_fragments in CASES:
        print(f"\n## {title}")
        print(f"pattern 1: {patterns[0]!r}")
        print(f"pattern 2: {patterns[1]!r}")
        print(f"expected exit: {expected_code}")
        completed = subprocess.run(
            [sys.executable, "-m", "witness", *patterns],
            cwd=ROOT,
            text=True,
            encoding="utf-8",
            capture_output=True,
            check=False,
        )
        print(completed.stdout, end="")
        if completed.stderr:
            print(completed.stderr, end="")
        if completed.returncode != expected_code:
            print(f"DEMO CHECK FAILED: expected exit {expected_code}, got {completed.returncode}")
            return 1
        for fragment in expected_fragments:
            if fragment not in completed.stdout:
                print(f"DEMO CHECK FAILED: missing {fragment!r} in output")
                return 1
    print("\nGuided demo checks: PASS")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
