# Claims ledger

Every substantive public claim is tied to a source, a test or a recorded
command. Measurements are from 2026-12-19 (IST) on Windows 11 / Python 3.12.9.

| Claim | Evidence | Status |
|---|---|---|
| The test suite has 86 tests and passes from the repository root | `python -m unittest discover -s tests -t . -q` → `Ran 86 tests in 32.522s` / `OK`; [VERIFICATION.md](VERIFICATION.md) | Verified (measured) |
| The tool has no runtime third-party dependencies | `pyproject.toml` has `dependencies = []`; imports in `witness/` are Python stdlib only | Verified by inspection |
| Every DIFFERENT witness is accepted by exactly one pattern | `witness/automata.py::_verify_witness` replays via the separate `_simulate` membership function over the same compiled NFA; tests in `test_equivalence.py` and `test_oracles.py`; internal-invariant test | Verified by code and tests; same-NFA replay is not a parser-independent oracle |
| DIFFERENT witnesses are shortest and lexicographically smallest | BFS level order + ascending byte transitions (argument in SPEC.md §5); curated tests against Python shortlex oracle; exhaustive all-256-byte enumeration for witnesses of length ≤2; a 5-byte high-byte witness `\x80\x00\x00\x00\x00`; a longer `{7}` vs `{8}` suffix witness; 70 random generated `{a,b}` pairs | Verified for tested corpus; implementation proof argument, not machine-checked theorem |
| EQUIVALENT is never returned after resource exhaustion | `ResourceLimit` is raised from NFA, DFA, product and work-unit budget sites; zero/negative public budgets are refused; tests in `test_limits.py`; CLI tests assert exit 3; witness-replay work boundary 270→UNDECIDED / 271→DIFFERENT pinned in `test_witness_replay_work_is_charged` | Verified by code and tests |
| Extreme custom `Limits` cannot escape as `RecursionError` or `ValueError` | Parser clamps group depth at 128 and repeat-count digits at 18; `test_extreme_limits_overrides_still_raise_resource_limit` reproduces both hostile inputs and gets `ResourceLimit`; SPEC §4 documents fixed safety ceilings | Verified by test and code |
| The work-unit budget bounds dense optional-chain work | `Limits.max_work_units` default 500000; `.{0,1024}` vs itself returns `UNDECIDED` / `work_units` in ~2.7s; `.{0,256}` vs itself completes; `test_work_unit_budget_bounds_dense_optional_chain`, `test_work_unit_budget_can_be_overridden` | Verified (measured) |
| Hard suffix pair hits default cap and does not guess | `test_exponential_suffix_family_hits_default_cap_deterministically`; CLI/demo output shows UNDECIDED / exit 3; measured ~1.0s at 15/16 | Verified (measured) |
| 15 planted defects across parser, engine, scope search and CLI are killed by the full suite | `python tools/mutation_probe.py`: baseline PASS 34.15s / 86 tests; all 15 mutants yield `FAILED (` after completing 86 tests; total 523.8s ([VERIFICATION.md](VERIFICATION.md)); mutant 15 ignores scope acceptance and is killed by the scope tests | Verified (measured; timing machine-dependent) |
| Mutation runner does not count import crashes as kills and pins baseline count to README | `tools/mutation_probe.py::_test_run_summary` requires `Ran N tests in` with N equal to baseline, plus `FAILED (` summary; baseline requires `OK` and `N == README headline count`; new mutants 13/14 (0xFF DFA edge, replay-work charge) were killed only after new tests were added | Verified by code and final probe |
| 0xFF is decision-relevant in DFA search | `test_ff_byte_is_decision_relevant_in_dfa_search`: `[\x00-\xfe]` vs `[\x00-\xff]` → DIFFERENT `b'\xff'` second; `\xfe|\xff` vs `\xfe` → DIFFERENT `b'\xff'` first. The dropped-0xFF mutant survived the previous suite and is killed by these tests | Verified by tests and mutation probe |
| Scoped witnesses work for printable ASCII and user-provided scope regexes | `--printable` on `a\*` vs `a.` yields global `b'a\x00'` + scoped `b'a '` (second only); `--within '[a-z]+'` on `[a-z]+` vs `[a-z]+|[0-9]` yields global `b'0'` + scoped `NONE` after exhausting the triple product. Unit tests in `tests/test_scope.py`; CLI plain/JSON tests in `tests/test_cli.py`; `test_scoped_witness_replay_is_wired` | Verified by tests and manual runs |
| Scope search has its own honest budget semantics | Triple-state BFS uses `max_product_states` and a fresh work budget; scope outcomes `FOUND`/`NONE`/`UNDECIDED` are unit-tested with product/work caps; global output and exit code unchanged; scope NFA/pattern shares the documented fragment and error side `scope` | Verified by tests and code |
| 3000 random noise patterns + 1500 mutated valid patterns never escape as untyped errors | `tests/test_fuzz.py`; deterministic seeds and non-vacuity assertions | Verified by tests |
| 80 random valid patterns × 25 random inputs match Python bytes `re.fullmatch(..., re.DOTALL)` | `tests/test_oracles.py::test_random_patterns_nfa_matches_python_bytes_re`; fixed seed | Verified by tests |
| 143 depth-3 generated patterns (plus 80 above) × 25 inputs match Python bytes `re.DOTALL`; 90 general generated pairs have Python-certified DIFFERENT witnesses | `tests/test_oracles.py::test_depth3_random_patterns_with_escapes_negation_and_high_bytes`, `test_random_general_pairs_have_python_certified_witnesses`, `test_dotall_oracle_self_check_catches_a_naive_matcher`; fixed seeds; non-vacuity assertions | Verified by tests |
| 70 random A/B pairs match exhaustive shortlex oracle within stated bounds | `tests/test_oracles.py::test_random_ab_pattern_pairs_match_exhaustive_shortlex_oracle`; DIFFERENT pairs checked up to returned witness length; EQUIVALENT pairs checked over all words up to length 8 over `{a,b}` (a bounded sanity check, not a proof) | Verified for tested bounds |
| CLI exit codes and JSON/plain output shapes | `tests/test_cli.py` (subprocess calls plus in-process exit-4 test `test_internal_invariant_failure_maps_to_documented_exit_four`); codes: 0 EQUIVALENT, 1 DIFFERENT, 2 INVALID/UNSUPPORTED or usage error, 3 UNDECIDED, 4 internal invariant error. Usage errors from argparse print plain usage, not JSON | Verified by tests; usage-error JSON caveat documented |
| Dash-leading patterns and the `--` terminator work | `test_dash_leading_patterns_are_patterns_not_options`, `test_explicit_terminator_allows_option_named_patterns`; `witness/cli.py::_normalise_argv` | Verified by tests |
| Defaults: pattern 4096 chars, depth 128, repeat digits 6, NFA 4096, DFA 20000, product 20000, work units 500000; hard parser safety ceilings depth 128 and repeat digits 18 | `witness/limits.py`, `witness/parser.py`; `docs/SPEC.md` §4 | Verified by inspection and parser tests |
| Accepted patterns agree with Python 3.12.9 bytes regex semantics on the tested corpus | Curated membership tests (all 256 bytes for dot, etc.); 80 generated patterns × 25 random inputs in the suite; fixed-seed character/escape/range cases; earlier larger ad-hoc probes not tracked as reproducible evidence and not counted here | Verified on tested corpus; not a proof over all patterns |
| `UNDECIDED` latency for the 15/16 suffix example is about 1.0s and for `.{0,1024}` about 2.7s on the development machine | measured with `time.perf_counter`; machine-dependent, not contractual bounds | Measured once; approximate |
| The README GIF is rendered from real Witness CLI output | `tools/make_demo_gif.py` runs each displayed command via subprocess, captures stdout, and renders those lines using shell-valid double-quoted display args; saved GIF is 154 frames / 27.86s / 2,262,711 bytes at generation, including the `--printable` case. Pillow is needed only to regenerate the GIF | Verified by code and generated file |
| README, CLAIMS and VERIFICATION agree on headline metrics | `python tools/check_claims.py` dynamically counts 86 tests and 15 mutant definitions and checks all three docs; `--self-test` rejects planted stale test-count, mutant-total and mutation-summary values | Verified by script self-test |
| The same test command passes on Ubuntu and Windows × Python 3.10/3.12/3.14 | GitHub Actions workflow `tests.yml`, run `50540860024` on final code-bearing commit `cbef552` (feature/scoped-witnesses): all six matrix jobs success, including `check_claims.py` steps | Verified (CI run) |
| Code Olympics lane is Precision; README names discipline, run commands, decisions and AI usage | README top matter, "Main decisions", "How AI tools were used"; official brief requirements | Verified by inspection |

## What is deliberately not claimed

- That Witness is compatible with Python/PCRE regexes beyond the documented
  fragment.
- That its equivalence proof is a formal machine-checked proof.
- That the lane will win, or that any odds are calibrated; no lane entry counts
  or judge scores are available.
- That all possible bugs are eliminated. Mutation testing used fifteen
  hand-written, plausible mutants; it is evidence of suite sensitivity, not a
  completeness proof.
- That performance is the same on every machine. State, transition and
  work-unit counts are deterministic; elapsed time is not promised.
- That the same-NFA `_simulate` replay is a parser-independent semantic
  oracle. Python-re differential tests are the independent semantic check.
