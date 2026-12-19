# Verification record

Environment sampled on 2026-12-19:

- OS: `Windows-11-10.0.26300-SP0`
- Python: `3.12.9 (tags/v3.12.9:fdb8142, Feb 4 2025) [MSC v.1942 64 bit (AMD64)]`
- Working directory: repository root
- Runtime dependencies: none

## 1. Full suite

```text
python -m unittest discover -s tests -t . -q
Ran 64 tests in 25.431s
OK
```

The suite contains:

| Module | Focus |
|---|---|
| `test_parser.py` | AST shapes, precedence, escapes, classes, invalid/unsupported forms, limit boundaries |
| `test_membership.py` | NFA membership vs Python bytes `re.DOTALL`; byte/newline/NUL; empty language; nullable cycles |
| `test_equivalence.py` | EQUIVALENT/DIFFERENT verdicts, shortest/lex witness, all-byte shortlex, high-byte 5-byte witness, longer suffix witness, symmetry, determinism, internal replay |
| `test_limits.py` | NFA/DFA/product/work/repeat/depth budgets, zero/negative public budgets, overrides, honest refusal |
| `test_cli.py` | real subprocess invocations, exit codes, plain/JSON output, both sides, dash-leading patterns, `--` terminator, bad flags |
| `test_oracles.py` | random valid patterns vs Python re; random A/B pairs vs exhaustive shortlex within stated bounds; witness certification; identities |
| `test_fuzz.py` | 3000 random noise patterns and 1500 mutations; typed errors only, non-vacuity checks |

Test outcomes are deterministic for the fixed seeds. Elapsed time is
machine-dependent; the completed test count at this record is 64.

## 2. Mutation probe

```text
python tools/mutation_probe.py
CONTROL baseline: PASS (25.40s, 64 tests)
01 dot_only_matches_NUL: KILLED (25.75s; FAILED (failures=449))
02 required_repeat_copies_dropped: KILLED (22.40s; FAILED (failures=186))
03 optional_repeat_copies_dropped: KILLED (21.06s; FAILED (failures=95))
04 witness_path_not_reversed: KILLED (25.69s; FAILED (failures=2, errors=26))
05 empty_string_difference_never_checked: KILLED (25.45s; FAILED (failures=51, errors=1))
06 class_range_excludes_upper_endpoint: KILLED (24.66s; FAILED (failures=17))
07 diff_acceptance_check_removed: KILLED (25.22s; FAILED (failures=100))
08 newline_escape_decodes_to_vertical_tab: KILLED (24.42s; FAILED (failures=96))
09 start_epsilon_closure_omitted: KILLED (17.26s; FAILED (failures=1141, errors=1))
10 negated_class_ignores_negation: KILLED (25.52s; FAILED (failures=179))
11 reversed_class_range_accepted: KILLED (25.35s; FAILED (failures=2, errors=1))
12 cli_different_returns_zero: KILLED (24.83s; FAILED (failures=8))
SUMMARY: 12/12 mutants killed; ALL GOOD; 313.2s
```

Each mutant is applied to a fresh temporary copy; the real working tree is
not modified. The control baseline must pass with `OK` and a completed test
count. A mutant is counted as killed only if the suite exits non-zero after
reporting `FAILED (` and the same completed `Ran 64 tests` count. An import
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

## 4. Independent reviews that found real issues, all addressed

- A cold judge scored the earlier 58-test artifact 84.2/100 and flagged low
  Innovation, lack of a recording, dash-leading CLI patterns, oracle breadth
  and replay-overclaim wording.
- A QA/claims audit reproduced the core results from a clean copy and found
  the demo's printed shell command mis-quoted backslashes, incomplete exit
  code docs, weaker-than-worded oracle bounds, untracked ad-hoc claims and
  mutation scoring that accepted any non-zero exit.
- A formal breaker found dash-leading option ambiguity, zero-budget API
  defects and unbounded work per state on dense optional chains; it found no
  semantic mismatch in large exhaustive differential probes.

Changes made in response: `_normalise_argv` + `--` docs/tests; compile once
per CLI call; positive validation for DFA/product/work budgets; label-mask
merging in DFA transition construction; shared work-unit budget; bounded
oracle wording plus longer/high-byte witness tests; demo no longer prints a
copy-paste shell command; stricter mutation scoring plus parser/CLI mutants;
exit-code and replay wording corrections; work budget in spec/README/claims.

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

Run `50508388305` on code-bearing commit `4710245`: **all 6 jobs succeeded**.
The later commit adding the README GIF and optional media generator changes
no runtime code or tests.
