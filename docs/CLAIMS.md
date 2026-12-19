# Claims ledger

Every substantive public claim is tied to a source, a test or a command.
Claims are limited to what was actually checked on 2026-12-19 (IST).

| Claim | Evidence | Status |
|---|---|---|
| The test suite has 58 tests and passes from the repository root | `python -m unittest discover -s tests -t . -v` → 58 tests OK in 24.333s on Windows/Python 3.12.9; [VERIFICATION.md](VERIFICATION.md) | Verified (measured) |
| The tool has no runtime third-party dependencies | `pyproject.toml` has `dependencies = []`; imports in `witness/` are Python stdlib only | Verified by inspection |
| Every DIFFERENT witness is accepted by exactly one pattern | `witness/automata.py::_verify_witness` replays via independent NFA membership; tests in `test_equivalence.py`, `test_oracles.py`; internal invariant test | Verified by code and tests |
| DIFFERENT witnesses are shortest and lexicographically smallest | BFS level order + ascending byte transitions (proof sketch in SPEC.md §5); curated tests vs Python shortlex oracle; full 256-byte enumeration for all witnesses of length ≤2 in `test_full_byte_order_for_short_witnesses`; random generated A/B pairs | Verified for tested corpus; implementation proof argument, not machine-checked theorem |
| EQUIVALENT is never returned after resource exhaustion | `ResourceLimit` is raised from NFA/DFA/product budget sites; tests in `test_limits.py`; CLI tests assert exit 3 | Verified by code and tests |
| Hard suffix pair hits default cap and does not guess | `test_exponential_suffix_family_hits_default_cap_deterministically`; CLI output shows UNDECIDED / exit 3 | Verified (measured) |
| 9 planted defects are killed by the full suite | `python tools/mutation_probe.py`: baseline PASS 24.67s; 9/9 mutants killed in 216.1s | Verified (measured; timing machine-dependent) |
| 3000 random noise patterns + 1500 mutated valid patterns never escape as untyped errors | `tests/test_fuzz.py`; deterministic seeds and non-vacuity assertions | Verified by tests |
| 80 random valid patterns × 25 random inputs match Python bytes `re.fullmatch(..., re.DOTALL)`; 70 random A/B pairs match exhaustive shortlex oracle | `tests/test_oracles.py`; fixed seeds | Verified by tests |
| CLI exit codes 0/1/2/3 and JSON/plain output shapes | `tests/test_cli.py` (subprocess calls); actual outputs in README and demo | Verified by tests |
| Defaults: NFA 4096, DFA 20000, product 20000, pattern 4096, depth 128, repeat digits 6 | `witness/limits.py`; `docs/SPEC.md` §4 | Verified by inspection |
| All patterns accepted by the parser fit Python bytes regex semantics for the documented fragment | Curated membership tests; random generated 80×25 in suite; ad-hoc 3000 depth-3 patterns × 12 inputs outside the committed suite; checked `re.DOTALL` alignment | Verified on tested corpus; not a proof over all patterns |
| `UNDECIDED` latency for the 15/16 suffix example is about 1.5 s on development machine | measured with `time.perf_counter` in local run; machine-dependent, not a contractual bound | Measured once; approximate |
| Code Olympics lane is Precision; README names discipline, run commands, decisions and AI usage | README top matter, "Main decisions", "How AI tools were used"; event brief requirements | Verified by inspection |

## What is deliberately not claimed

- That Witness is compatible with Python/PCRE regexes beyond the documented
  fragment.
- That its equivalence proof is a formal machine-checked proof.
- That the lane will win, or that any odds are calibrated; no lane entry counts
  or judge scores are available.
- That all possible bugs are eliminated. Mutation testing used nine
  hand-written, plausible mutants; it is evidence of suite sensitivity, not a
  completeness proof.
- That performance is the same on every machine. State/transition counts are
  deterministic; elapsed time is not promised.

