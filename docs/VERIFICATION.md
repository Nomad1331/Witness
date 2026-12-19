# Verification record

Environment measured on 2026-12-19:

- OS: Windows (PowerShell on the development machine)
- Python: 3.12.9
- Working directory: repository root
- Runtime dependencies: none

## 1. Full suite

```text
python -m unittest discover -s tests -t . -v
Ran 58 tests in 24.333s
OK
```

The suite contains:

| Module | Focus |
|---|---|
| `test_parser.py` | AST shapes, precedence, escapes, classes, invalid/unsupported forms, limit boundaries |
| `test_membership.py` | NFA membership vs Python bytes `re.DOTALL`; byte/newline/NUL; empty language; nullable cycles |
| `test_equivalence.py` | EQUIVALENT/DIFFERENT verdicts, shortest/lex witness, full-byte shortlex, symmetry, determinism, internal witness replay |
| `test_limits.py` | NFA/DFA/product/repeat/depth budgets, overrides, honest refusal |
| `test_cli.py` | real subprocess invocations, exit codes 0/1/2/3, plain/JSON output, two sides, bad flags |
| `test_oracles.py` | random valid patterns vs Python re; random A/B pairs vs exhaustive shortlex; witness certification; identities |
| `test_fuzz.py` | 3000 random noise patterns and 1500 mutations; typed errors only, non-vacuity checks |

Test outcomes are deterministic for the fixed seeds. The exact elapsed time
is machine-dependent; the pass count was 58 at this record.

## 2. Mutation probe

```text
python tools/mutation_probe.py
CONTROL baseline: PASS (24.67s)
01 dot_only_matches_NUL: KILLED (25.38s; FAILED (failures=449))
02 required_repeat_copies_dropped: KILLED (21.11s; FAILED (failures=183))
03 optional_repeat_copies_dropped: KILLED (25.06s; FAILED (failures=91))
04 witness_path_not_reversed: KILLED (15.64s; FAILED (failures=2, errors=25))
05 empty_string_difference_never_checked: KILLED (25.45s; FAILED (failures=51, errors=1))
06 class_range_excludes_upper_endpoint: KILLED (24.46s; FAILED (failures=17))
07 diff_acceptance_check_removed: KILLED (16.63s; FAILED (failures=95))
08 newline_escape_decodes_to_vertical_tab: KILLED (24.13s; FAILED (failures=96))
09 start_epsilon_closure_omitted: KILLED (13.34s; FAILED (failures=1135, errors=1))
SUMMARY: 9/9 mutants killed; ALL GOOD; 216.1s
```

Each mutant is applied to a fresh temporary copy; the real working tree is
not modified. The control baseline must pass before mutants are run. A
mutant is only counted as killed when the whole suite exits non-zero within
the per-run timeout.

## 3. Hard-instance probe

With default limits (`max_dfa_states=20000`, `max_product_states=20000`):

| Pair | Result at defaults |
|---|---|
| `(a\|b)*a[ab]{13}` vs `{14}` | DIFFERENT, 8194 product states, 1,049,186 transitions checked, 0.577s |
| `(a\|b)*a[ab]{14}` vs `{15}` | DIFFERENT, 16386 product states, 2,097,762 transitions checked, 1.21s |
| `(a\|b)*a[ab]{15}` vs `{16}` | UNDECIDED, DFA subset-state budget exceeded, 1.539s |

These elapsed times are from one development-machine run. State and
transition counts are deterministic. The 15/16 pair is the example shown in
the README.

## 4. Extra exhaustive random probe (outside the committed suite)

After the suite was green, an additional script generated 500 random pairs
over `{a,b}`: 472 DIFFERENT, 28 EQUIVALENT, 0 resource results; all 472
shortest witnesses matched an independent Python-re shortlex oracle, and all
28 EQUIVALENT results had no disagreement in exhaustive words up to length
12 over `{a,b}`. Another generated run produced 3000 depth-3 patterns; all
agreed with Python bytes `re.fullmatch(..., re.DOTALL)` across 12 random
inputs each (up to length 10). These ad-hoc runs are supporting evidence, not
counted in the 58-test suite; the in-repo randomised oracles are in
`tests/test_oracles.py`.

## 5. Reproduce

From a clean checkout:

```bash
python -m unittest discover -s tests -t . -v
python tools/demo.py
python tools/mutation_probe.py
python -m witness --help
```

`tools/mutation_probe.py` needs no external packages but takes roughly 3-4
minutes because it runs the full suite once per mutant.
