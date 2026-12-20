# Verification record

Environment sampled on 2026-12-19; final release measurements recorded on 2026-12-21 IST:

- OS: `Windows-11-10.0.26300-SP0`
- Python: `3.12.9 (tags/v3.12.9:fdb8142, Feb 4 2025) [MSC v.1942 64 bit (AMD64)]`
- Working directory: repository root
- Runtime dependencies: none

## 1. Full suite

```text
python -m unittest discover -s tests -t . -q
Ran 141 tests in 104.297s
OK
```

A clean clone (authenticated; the owner keeps the repository private during
development) of commit `6987ae4` (on `feature/char-substitutions`, later
merged to `main`) independently ran
`python -m unittest discover -s tests -t . -q` → `Ran 141 tests in 100.806s` /
`OK`; `tools/check_claims.py --self-test` and `tools/check_claims.py` passed;
`tools/demo.py` → `Guided demo checks: PASS`; `tools/migration_gate_demo.py` →
`Migration gate demo: PASS`; `python case_studies/validators_mac/reproduce.py` → all five checks PASS; `witness --version` → 1.5.4;
`python -m witness.contracts examples/username-migration.json` → `Decision: BLOCKED`, exit 1.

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
| `test_contracts.py` | migration contracts: strict JSON schema, policy allow/block decisions, partial `UNDECIDED`, CLI exit codes, JSON report, generated `unittest` executability and policy-aware pass/fail behaviour |
| `test_oracles.py` | depth-2 and depth-3 random patterns vs Python re (escapes, negation, high bytes); random A/B pairs vs exhaustive shortlex within stated bounds; general pairs with Python-certified witnesses; DOTALL oracle self-check; identities |
| `test_fuzz.py` | 3000 random noise patterns and 1500 mutations; typed errors only, non-vacuity checks |

Test outcomes are deterministic for the fixed seeds. Elapsed time is
machine-dependent; the completed test count at this record is 141.

## 2. Mutation probe

```text
python tools/mutation_probe.py
CONTROL baseline: PASS (129.79s, 141 tests)
01 dot_only_matches_NUL: KILLED (123.25s; FAILED (failures=470))
02 required_repeat_copies_dropped: KILLED (67.20s; FAILED (failures=267, errors=1))
03 optional_repeat_copies_dropped: KILLED (183.13s; FAILED (failures=136, errors=1))
04 witness_path_not_reversed: KILLED (284.83s; FAILED (failures=4, errors=35))
05 empty_string_difference_never_checked: KILLED (206.82s; FAILED (failures=52, errors=1))
06 class_range_excludes_upper_endpoint: KILLED (170.33s; FAILED (failures=20))
07 diff_acceptance_check_removed: KILLED (159.05s; FAILED (failures=164))
08 newline_escape_decodes_to_vertical_tab: KILLED (146.15s; FAILED (failures=113))
09 start_epsilon_closure_omitted: KILLED (61.33s; FAILED (failures=1332, errors=2))
10 negated_class_ignores_negation: KILLED (197.68s; FAILED (failures=208))
11 reversed_class_range_accepted: KILLED (81.72s; FAILED (failures=2, errors=1))
12 cli_different_returns_zero: KILLED (18.47s; FAILED (failures=17))
13 highest_byte_dfa_transition_dropped: KILLED (16.78s; FAILED (failures=3))
14 witness_replay_work_uncharged: KILLED (16.67s; FAILED (failures=1))
15 scope_acceptance_ignored: KILLED (16.10s; FAILED (failures=3, errors=4))
16 new_only_direction_ignored: KILLED (16.79s; FAILED (failures=21, errors=1))
17 scoped_witness_synthesized_despite_undecided_direction: KILLED (17.05s; FAILED (failures=1))
18 contract_narrowing_policy_ignored: KILLED (16.36s; FAILED (failures=6))
19 contract_undecided_treated_as_pass: KILLED (16.66s; FAILED (failures=2))
20 contract_generated_tests_without_dotall: KILLED (15.48s; FAILED (failures=1))
21 directional_replay_shares_work_budget: KILLED (15.39s; FAILED (failures=3))
22 contract_adversarial_json_decode_untyped: KILLED (15.66s; FAILED (failures=2))
23 validator_execution_mismatch_ignored: KILLED (16.77s; FAILED (failures=4))
24 validator_nonbool_return_accepted: KILLED (20.94s; FAILED (failures=1))
25 validator_conformance_divergence_ignored: KILLED (19.49s; FAILED (failures=4))
26 semantic_ast_probes_disabled: KILLED (19.17s; FAILED (failures=2))
27 single_char_substitution_probes_disabled: KILLED (19.38s; FAILED (failures=1))
SUMMARY: 27/27 mutants killed; ALL GOOD; 2092.0s
```

Each mutant is applied to a fresh temporary copy; the real working tree is
not modified. The control baseline must pass with `OK` and a completed test
count. A mutant is counted as killed only if the suite exits non-zero after
reporting `FAILED (` and the same completed `Ran 141 tests` count. An import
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
- migration-contract workflow added: explicit JSON contract (old/new/domain/
  policy), `BLOCKED`/`PASS`/`UNDECIDED` decision, CLI exit codes, and
  policy-aware generated `unittest` regression files. Tests distinguish
  allowed observed differences from blocked expectations and verify the
  generated files compile and execute; two new planted mutants cover policy
  ignoring and treating `UNDECIDED` as pass.
- contract audit fixes: generated tests compile patterns with `re.DOTALL`;
  validator names must be printable ASCII (prevents comment injection and
  encoding crashes/partial writes); duplicate JSON keys rejected; `--json`
  emits JSON for invalid patterns and compile-time `ResourceLimit`; generated
  files are written atomically; each found direction gets its own replay work
  budget so a proven violation is not demoted by the other direction's replay.
  Added regression tests for all of these plus a direct partial-synthesis
  guard, giving 20 contract tests / 125 total and 21 mutants.
- adversarial JSON audit fix (v1.3.1): CPython's JSON decoder can raise
  `ValueError` (4301-digit int limit) or `RecursionError` (deep nesting)
  rather than `JSONDecodeError`; `load_contract` now catches both and returns
  typed `ContractError` (exit 2, JSON `INVALID` when requested), not an
  uncaught traceback with exit 1. `--json` also covers test-file write errors
  and internal errors. New test gives 21 contract tests / 126 total and 22
  mutants.

- v1.4.0 real-validator integration: contracts may name paired actual Python
  validator callables; every FOUND witness is executed against both and a
  disagreement gives `MISMATCH` exit5. Example validator module
  `examples/username_validator.py` returns VERIFIED on both directions;
  drifted validator returns MISMATCH. Generated tests now import and call
  actual validator functions in addition to regex assertions. Added
  `tools/migration_gate_demo.py` and a workflow step proving BLOCKED exit1 +
  one failing generated test, then allowing narrowing gives PASS exit0 + both
  generated tests passing. This v1.4.0 increment was 131 tests / 26 contract
  tests and mutant 23.
- v1.5.0 hardening after round-8 audits: validators' stdout/stderr captured;
  exception strings and attribute traps contained; Windows plain output
  backslash-escaped; generated-test validator import catches BaseException
  and fails nonzero; exact bool `assertIs`; bounded conformance sampling on
  up to 512 domain-filtered probes catches stale equal-regex declarations as
  MISMATCH exit5. v1.5.1 adds domain-aware probe selection (eligible probes
  filtered before the cap, range-aware mixed strings, quantifier-aware
  lengths, `NO_ELIGIBLE_PROBES` when zero) plus the real upstream MAC case.
  v1.5.3 adds CharSet boundary/interior diversity (hex letters included),
  boundary-first Repeat sampling and hex-letter MAC drift regression.
  v1.5.4 adds bounded one-at-a-time substitutions from canonical accepted
  samples, covering every hex char (positive probes 332) and a selective
  C-reject drift regression. Final state 141 tests / 36 contract tests / 27
  mutants.

- external upstream case study (v1.5.2): `case_studies/validators_mac/reproduce.py`
  pins python-validators/validators parent `54404420...` and fix
  `402b3517...`; vendored old/new `mac_address.py` + `utils.py` hashes match;
  actual old returns True and new returns False on `b'00-00-00-00-00:00'`;
  allowed narrowing is PASS exit0 with one passing generated test, disallowed
  is BLOCKED exit1 with one failing generated test, drifted callable is
  MISMATCH exit5; 512 conformance probes no divergence, 332 accepted including all hex letters by a
  declared pattern. v1.5.2 adds AST-derived semantic probes (positive
  acceptance, mixed strings, quantifier-aware length), pre-cap domain
  filtering, positive-probe reporting and explicit NO_ELIGIBLE_PROBES; the
  abcd-selective drift regression is caught. CI workflow runs the case.

## 5. Reproduce

From a clean checkout:

```bash
python -m unittest discover -s tests -t . -v
python tools/demo.py
python tools/mutation_probe.py
python -m witness --help
```

`tools/mutation_probe.py` needs no external packages but takes roughly thirty-five
minutes because it runs the full suite once per mutant. The extra probes
described by reviewers were exploratory; they are not counted as repository
test claims. Reproducible in-repo oracle claims are the fixed-seed tests in
`tests/test_oracles.py`.

## 6. CI matrix

GitHub Actions workflow `tests.yml` runs the same test command on:

| OS | Python |
|---|---|
| ubuntu-latest | 3.10, 3.12, 3.14 |
| windows-latest | 3.10, 3.12, 3.14 |

Run `50676261978` on final code-bearing commit `6987ae4`: **all 6 jobs
succeeded**, including the two `check_claims.py` steps. The later docs-only
commits do not change runtime code or tests.
