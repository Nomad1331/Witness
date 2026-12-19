# Verification record

Environment sampled on 2026-12-19:

- OS: `Windows-11-10.0.26300-SP0`
- Python: `3.12.9 (tags/v3.12.9:fdb8142, Feb 4 2025) [MSC v.1942 64 bit (AMD64)]`
- Working directory: repository root
- Runtime dependencies: none

## 1. Full suite

```text
python -m unittest discover -s tests -t . -q
Ran 67 tests in 24.665s
OK
```

An anonymous clean clone of public commit `013fc36` independently ran
`python -m unittest discover -s tests -t . -q` → `Ran 67 tests in 25.229s` /
`OK`, and `tools/demo.py` → `Guided demo checks: PASS`.

The suite contains:

| Module | Focus |
|---|---|
| `test_parser.py` | AST shapes, precedence, escapes, classes, invalid/unsupported forms, limit boundaries |
| `test_membership.py` | NFA membership vs Python bytes `re.DOTALL`; byte/newline/NUL; empty language; nullable cycles |
| `test_equivalence.py` | EQUIVALENT/DIFFERENT verdicts, shortest/lex witness, all-byte shortlex, high-byte 5-byte witness, longer suffix witness, symmetry, determinism, internal replay |
| `test_limits.py` | NFA/DFA/product/work/repeat/depth budgets, zero/negative public budgets, overrides, honest refusal |
| `test_cli.py` | real subprocess invocations, exit codes, plain/JSON output, both sides, dash-leading patterns, `--` terminator, bad flags |
| `test_oracles.py` | depth-2 and depth-3 random patterns vs Python re (escapes, negation, high bytes); random A/B pairs vs exhaustive shortlex within stated bounds; general pairs with Python-certified witnesses; DOTALL oracle self-check; identities |
| `test_fuzz.py` | 3000 random noise patterns and 1500 mutations; typed errors only, non-vacuity checks |

Test outcomes are deterministic for the fixed seeds. Elapsed time is
machine-dependent; the completed test count at this record is 67.

## 2. Mutation probe

```text
python tools/mutation_probe.py
CONTROL baseline: PASS (25.64s, 67 tests)
01 dot_only_matches_NUL: KILLED (25.89s; FAILED (failures=463))
02 required_repeat_copies_dropped: KILLED (22.74s; FAILED (failures=239))
03 optional_repeat_copies_dropped: KILLED (21.27s; FAILED (failures=122))
04 witness_path_not_reversed: KILLED (25.55s; FAILED (failures=2, errors=33))
05 empty_string_difference_never_checked: KILLED (25.57s; FAILED (failures=51, errors=1))
06 class_range_excludes_upper_endpoint: KILLED (25.63s; FAILED (failures=17))
07 diff_acceptance_check_removed: KILLED (26.08s; FAILED (failures=150))
08 newline_escape_decodes_to_vertical_tab: KILLED (25.69s; FAILED (failures=112))
09 start_epsilon_closure_omitted: KILLED (17.94s; FAILED (failures=1292, errors=1))
10 negated_class_ignores_negation: KILLED (26.00s; FAILED (failures=207))
11 reversed_class_range_accepted: KILLED (25.87s; FAILED (failures=2, errors=1))
12 cli_different_returns_zero: KILLED (25.82s; FAILED (failures=8))
SUMMARY: 12/12 mutants killed; ALL GOOD; 319.9s
```

Each mutant is applied to a fresh temporary copy; the real working tree is
not modified. The control baseline must pass with `OK` and a completed test
count. A mutant is counted as killed only if the suite exits non-zero after
reporting `FAILED (` and the same completed `Ran 67 tests` count. An import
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

## 5. Reproduce

From a clean checkout:

```bash
python -m unittest discover -s tests -t . -v
python tools/demo.py
python tools/mutation_probe.py
python -m witness --help
```

`tools/mutation_probe.py` needs no external packages but takes roughly 5-6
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

Run `50510434168` on final code-bearing commit `013fc36`: **all 6 jobs
succeeded**. The later docs-only commits do not change runtime code or tests.
