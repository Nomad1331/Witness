# Verification record

Environment sampled on 2026-12-19:

- OS: `Windows-11-10.0.26300-SP0`
- Python: `3.12.9 (tags/v3.12.9:fdb8142, Feb 4 2025) [MSC v.1942 64 bit (AMD64)]`
- Working directory: repository root
- Runtime dependencies: none

## 1. Full suite

```text
python -m unittest discover -s tests -t . -q
Ran 104 tests in 40.098s
OK
```

An anonymous clean clone of public commit `780f134` (on
`feature/directional-report`, later merged to `main`) independently ran
`python -m unittest discover -s tests -t . -q` → `Ran 104 tests in 41.452s` /
`OK`; `tools/check_claims.py --self-test` and `tools/check_claims.py` passed;
`tools/demo.py` → `Guided demo checks: PASS`; `witness --version` → 1.2.0.

The suite contains:

| Module | Focus |
|---|---|
| `test_parser.py` | AST shapes, precedence, escapes, classes, invalid/unsupported forms, limit boundaries |
| `test_membership.py` | NFA membership vs Python bytes `re.DOTALL`; byte/newline/NUL; empty language; nullable cycles |
| `test_equivalence.py` | EQUIVALENT/DIFFERENT verdicts, shortest/lex witness, all-byte shortlex, high-byte 5-byte witness, longer suffix witness, symmetry, determinism, internal replay |
| `test_limits.py` | NFA/DFA/product/work/repeat/depth budgets, zero/negative public budgets, overrides, honest refusal |
| `test_cli.py` | real subprocess invocations, exit codes, plain/JSON output, both sides, dash-leading patterns, `--` terminator, bad flags |
| `test_scope.py` | scoped `--printable`/`--within` search: shortest scoped witness, NONE vs global DIFFERENT, empty witness, shortlex order, product/work cap UNDECIDED, scope replay invariant |
| `test_directions.py` | bidirectional migration report: old-only/new-only shortest witnesses, one-sided differences, scope filtering per direction, high bytes, empty scopes, partial outcome under caps, replay invariant |
| `test_oracles.py` | depth-2 and depth-3 random patterns vs Python re (escapes, negation, high bytes); random A/B pairs vs exhaustive shortlex within stated bounds; general pairs with Python-certified witnesses; DOTALL oracle self-check; identities |
| `test_fuzz.py` | 3000 random noise patterns and 1500 mutations; typed errors only, non-vacuity checks |

Test outcomes are deterministic for the fixed seeds. Elapsed time is
machine-dependent; the completed test count at this record is 104.

## 2. Mutation probe

```text
python tools/mutation_probe.py
CONTROL baseline: PASS (43.58s, 104 tests)
01 dot_only_matches_NUL: KILLED (40.90s; FAILED (failures=469))
02 required_repeat_copies_dropped: KILLED (39.49s; FAILED (failures=253))
03 optional_repeat_copies_dropped: KILLED (35.33s; FAILED (failures=129))
04 witness_path_not_reversed: KILLED (41.81s; FAILED (failures=4, errors=35))
05 empty_string_difference_never_checked: KILLED (41.74s; FAILED (failures=52, errors=1))
06 class_range_excludes_upper_endpoint: KILLED (43.18s; FAILED (failures=19))
07 diff_acceptance_check_removed: KILLED (40.15s; FAILED (failures=164))
08 newline_escape_decodes_to_vertical_tab: KILLED (43.62s; FAILED (failures=112))
09 start_epsilon_closure_omitted: KILLED (30.21s; FAILED (failures=1317, errors=1))
10 negated_class_ignores_negation: KILLED (44.47s; FAILED (failures=208))
11 reversed_class_range_accepted: KILLED (42.08s; FAILED (failures=2, errors=1))
12 cli_different_returns_zero: KILLED (40.69s; FAILED (failures=17))
13 highest_byte_dfa_transition_dropped: KILLED (42.09s; FAILED (failures=3))
14 witness_replay_work_uncharged: KILLED (42.97s; FAILED (failures=2))
15 scope_acceptance_ignored: KILLED (40.64s; FAILED (failures=3, errors=4))
16 new_only_direction_ignored: KILLED (43.24s; FAILED (failures=10))
17 scoped_witness_synthesized_despite_undecided_direction: KILLED (40.60s; FAILED (failures=1))
SUMMARY: 17/17 mutants killed; ALL GOOD; 737.2s
```

Each mutant is applied to a fresh temporary copy; the real working tree is
not modified. The control baseline must pass with `OK` and a completed test
count. A mutant is counted as killed only if the suite exits non-zero after
reporting `FAILED (` and the same completed `Ran 104 tests` count. An import
crash or partial run is not counted as a kill.

## 3. Hard-instance and work-budget probe

Measured with `time.perf_counter`, one run on the development machine:

| Pair | Default result | Evidence |
|---|---|---|
| `(a\|b)*a[ab]{13}` vs `{14}` | DIFFERENT | 8194 product states, 1,049,186 transitions checked, 0.462s |
| `(a\|b)*a[ab]{14}` vs `{15}` | DIFFERENT | 16386 product states, 2,097,762 transitions checked, 0.851s |
| `(a\|b)*a[ab]{15}` vs `{16}` | UNDECIDED | `dfa_states`, 1.003s |
| `.{0,256}` vs itself | EQUIVALENT | 0.236s |
| `.{0,512}` vs itself | UNDECIDED | `work_units`, 0.647s |
| `.{0,1024}` vs itself | UNDECIDED | `work_units`, 2.726s |
| 40 copies of `.?` prefixed to suffix pair 15/16, compared with itself | UNDECIDED | `work_units`, 0.147s (the work cap prevents a long wait) |

Elapsed times are from one run and are not contractual bounds. State,
transition and work-unit counts are deterministic. The 15/16 suffix example
is shown in the README; `.{0,512}` can complete when `--max-work-units` is
raised (covered by `test_work_unit_budget_can_be_overridden`).

## 4. Review-driven changes

Development included independent fresh-context review passes. This record
does not treat reviewer scores as measurements; only the resulting observable
changes are claimed here. Those changes were:

- `_normalise_argv` so dash-leading positional patterns work, plus `--`
  terminator tests and docs;
- compile each pattern once per CLI call; validate positive DFA/product/work
  budgets at the public API boundary;
- label-mask merging in DFA transition construction and a shared work-unit
  budget, including witness-replay state visits;
- longer/high-byte witness tests and explicitly bounded oracle wording;
- depth-3 randomized Python-`re` differential covering escapes, negated
  classes, NUL/newline and 0xFF, plus general-pair witness certification and
  a DOTALL oracle self-check;
- stricter mutation scoring (completed test count plus `FAILED (` required),
  with added parser/CLI mutants;
- exit-code documentation, replay-overclaim wording, work-budget wording and
  README GIF command quoting corrected; a generated media file is embedded
  in the README.
- final hostile audit fixes: 0xFF DFA-edge tests (a dropped-0xFF mutant had
  survived), witness-replay work boundary 270/271 (disabling replay charges
  had survived), exit-4 JSON/plain test, parser safety ceilings so extreme
  custom `Limits` return `ResourceLimit` instead of `RecursionError` or
  `ValueError`, mutation baseline pinned to the README count, two more
  planted mutants, and a docs-metrics consistency checker with stale-number
  self-test.
- scoped-witness audit fixes: scope compiled after the global verdict so a
  scope budget cannot change exit code; only `ResourceLimit` is ignored when
  validating a scope for a globally equivalent pair; regression tests for
  scope NFA/DFA budget, empty scope, and scope replay; stale-budget wording
  clarified.
- directional-report audit fixes: when either direction is `UNDECIDED`, the
  ordinary scoped witness is recomputed independently instead of synthesised
  from the found direction (a replay-work cap had produced a non-minimal
  "shortest" scoped witness); regression compares with/without
  `--directions` under tight work budgets and a printable variant. Added
  directional shortlex, discovery-order, reversed partial-budget, scope-gate
  and scoped-replay tests. The docs claim checker now also plants the prior
  71-test/14-mutant values and a mixed current/stale paragraph. The case
  study was changed to an independently justified scope (`[a-z]{2,6}`) where
  both directions remain reachable.

## 5. Reproduce

From a clean checkout:

```bash
python -m unittest discover -s tests -t . -v
python tools/demo.py
python tools/mutation_probe.py
python -m witness --help
```

`tools/mutation_probe.py` needs no external packages but takes roughly ten to
twelve minutes because it runs the full suite once per mutant. The extra probes
described by reviewers were exploratory; they are not counted as repository
test claims. Reproducible in-repo oracle claims are the fixed-seed tests in
`tests/test_oracles.py`.

## 6. CI matrix

GitHub Actions workflow `tests.yml` runs the same test command on:

| OS | Python |
|---|---|
| ubuntu-latest | 3.10, 3.12, 3.14 |
| windows-latest | 3.10, 3.12, 3.14 |

Run `50550073211` on final code-bearing commit `780f134`: **all 6 jobs
succeeded**, including the two `check_claims.py` steps. The later docs-only
commits do not change runtime code or tests.
