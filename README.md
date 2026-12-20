# Witness

**A migration safety report for regex validators.**

When a validator regex changes, Witness tells you what changed: inputs the new version **newly accepts** (accidental widening), inputs it **newly rejects** (accidental narrowing), or a proof that the two versions accept exactly the same byte strings.

Use **`--directions`** for both regression directions, **`--within PATTERN`** to ask which differences reach the inputs your program actually accepts, and **`--printable`** for a shortest witness a person can type. The default global verdict is unchanged.

**Migration contracts turn that report into a CI decision:** declare the old pattern, new pattern, permitted input domain, and whether widening or narrowing is allowed. Witness returns `PASS`, `BLOCKED`, or `UNDECIDED` with a non-zero exit for a policy violation, and can write an executable `unittest` module from the witnesses. Contracts can also name **the actual old and new Python validator callables**; Witness executes both on every found witness and refuses to trust the contract on a mismatch.

![Witness terminal demo: a regex refactor produces DIFFERENT and the witness b'a-'; the repaired pattern is EQUIVALENT; a byte case produces b'a\\x00'; the printable scope finds b'a '; directions report old-only b'aa' and new-only b'aaaaaa'; a hard pair returns UNDECIDED.](docs/demo.gif)

*33-second animated terminal demo, generated from real CLI output by `tools/make_demo_gif.py` (the optional generator needs Pillow; Witness itself does not).*

Witness is a small, dependency-free Python command-line tool for checking whether a regular-expression migration is safe. Give it the old pattern first and the new pattern second. Its core result is one of:

- **EQUIVALENT** — the two patterns accept exactly the same language.
- **DIFFERENT** — a shortest witness (and the side that accepts it), such as `b'a-'`, so the disagreement is concrete.
- **UNDECIDED** — the declared deterministic resource budget ran out before a proof. Witness does not guess.
- **INVALID / UNSUPPORTED** — the pattern is malformed or outside the documented fragment.

**Code Olympics Winter Championship 2026 · Precision lane.**

## Try it in 30 seconds

From the repository root, with Python 3.10+ (developed and tested on Python 3.12.9):

```bash
python -m witness "([a-z]+-?)+" "[a-z]+(?:-[a-z]+)*"
```

Actual output:

```text
DIFFERENT
Shortest witness: b'a-' (2 bytes)
Hex: 61 2d
Accepted by: pattern 1 only
Explored: 3 product states, 558 byte transitions.
```

The first pattern was probably meant to match hyphen-separated lowercase words. Its optional trailing hyphen lets `a-` through, while the intended pattern rejects it. Fix the first pattern and run it again:

```bash
python -m witness "(?:[a-z]+-)*[a-z]+" "[a-z]+(?:-[a-z]+)*"
```

```text
EQUIVALENT
The patterns accept exactly the same byte strings.
Explored: 7 product states, 1,792 byte transitions.
```

More, all real runs:

```bash
python -m witness "ab|cd" "a(b|c)d"
# DIFFERENT: b'ab', accepted by pattern 1 only

python -m witness "a*" "a+"
# DIFFERENT: b'' (0 bytes), accepted by pattern 1 only

python -m witness "a\*" "a."
# DIFFERENT: b'a\x00', accepted by pattern 2 only
# Witness searches all 256 bytes, not just printable characters.

python -m witness --json "a|b" "[ab]"
# {"stats": {...}, "status": "EQUIVALENT"}

python -m witness "(a|b)*a[ab]{15}" "(a|b)*a[ab]{16}"
# UNDECIDED: DFA subset-state budget exceeded (20000)
# No equivalence claim is made. Exit status 3.
```

`--help` lists the fragment and options. `python tools/demo.py` runs a short guided set of cases.

## Migration report: what did the new validator change?

Pass the **old** validator as pattern 1 and the **new** one as pattern 2, then add `--directions`. This example is a range change:

```bash
python -m witness --directions "[a-z]{2,5}" "[a-z]{3,6}"
```

```text
DIFFERENT
Shortest witness: b'aa' (2 bytes)
Hex: 61 61
Accepted by: pattern 1 only
Explored: 3 product states, 610 byte transitions.
Directions (pattern 1 = old, pattern 2 = new)
  OLD_ONLY (pattern 1 accepts, pattern 2 rejects): b'aa' (2 bytes)
  NEW_ONLY (pattern 2 accepts, pattern 1 rejects): b'aaaaaa' (6 bytes)
```

The ordinary shortest witness `b'aa'` only shows the narrowing. `--directions` also gives `b'aaaaaa'`, the shortest input the new validator wrongly accepts. Each direction is the first discovery in BFS shortlex order for that direction.

The product contract for this field allows lowercase names of length 2–6 (`[a-z]{2,6}`), a requirement independent of either regex. Adding `--within "[a-z]{2,6}"` keeps both scoped outcomes: `OLD_ONLY b'aa'` is the migration's unintended rejection of valid length-2 names, while `NEW_ONLY b'aaaaaa'` is the intended new length-6 capability. The global report still keeps both witnesses. Full worked example and limits: [`docs/CASE_STUDY.md`](docs/CASE_STUDY.md).

## Migration contracts: a CI decision, not just a diff

Declare the migration's intent explicitly in a JSON contract (JSON keeps Python 3.10 stdlib-only; the structure mirrors `[validator]`, `[old]`, `[new]`, `[domain]`, `[policy]`):

```json
{
  "validator": {"name": "username"},
  "old": {"pattern": "[a-z]{2,5}", "validator": "examples.username_validator:old_validate"},
  "new": {"pattern": "[a-z]{3,6}", "validator": "examples.username_validator:new_validate"},
  "domain": {"pattern": "[a-z]{2,6}"},
  "policy": {"allow_widening": true, "allow_narrowing": false}
}
```

Run it, optionally writing regression tests:

```bash
python -m witness.contracts examples/username-migration.json --emit-test examples/username_migration_test.py
```

```text
Contract: username
Decision: BLOCKED
Old pattern: [a-z]{2,5}
New pattern: [a-z]{3,6}
Domain pattern: [a-z]{2,6}
Policy: allow_narrowing=false, allow_widening=true
Validator adapters: old=examples.username_validator:old_validate, new=examples.username_validator:new_validate
OLD_ONLY: b'aa' (2 bytes) NOT ALLOWED
NEW_ONLY: b'aaaaaa' (6 bytes) allowed
Violation: UNEXPECTED_NARROWING
Execution old_only: VERIFIED (old=True, new=False)
Execution new_only: VERIFIED (old=False, new=True)
Regression tests written: examples\username_migration_test.py
```

Exit codes: **0 `PASS`**, **1 `BLOCKED`**, **2 invalid contract/pattern**, **3 `UNDECIDED`**, **5 `MISMATCH`** (a real validator raised, returned non-bool, or disagreed with its declared pattern on a witness), **4 internal error**. `BLOCKED` takes precedence over `UNDECIDED` when a finding already violates policy. A missing domain means all byte strings; both policy booleans must be explicitly present. `--json` gives the decision, both directional outcomes, violations and per-witness execution checks.

Generated tests are policy-aware: an allowed direction asserts the observed difference; a blocked direction asserts the behaviour the policy expects (so the generated test for the example fails on `test_1_old_only_narrowing` until the narrowing is fixed). When adapters are supplied, generated tests also import and call the **actual validator functions**. The generated module uses Python `re` and `unittest` and can also run under pytest. See [`docs/CONTRACTS.md`](docs/CONTRACTS.md).

**Bounded validator-conformance sampling.** With adapters, Witness also compares both actual validators against their declared patterns on up to 512 deterministic boundary-biased probes (empty input, single bytes, repeated-byte runs up to length 16 and two-byte pairs, restricted to the declared domain). Any divergence, exception or non-bool return makes the decision `MISMATCH`. A clean sample is reported as **“no divergence observed … not a proof”** — it catches stale declarations such as equal regexes with silently different functions, without claiming to certify arbitrary Python code.

**Pinned external case study — real upstream code, not a toy mirror.** [`case_studies/validators_mac/`](case_studies/validators_mac/README.md) runs Witness against the actual `mac_address()` functions from public MIT-licensed [python-validators/validators](https://github.com/python-validators/validators) at parent `5440442` and fix commit `402b351` (“reject MAC addresses with mixed separators”, 2025-07-18). The shortest old-only witness is `b'00-00-00-00-00:00'`; the actual old function returns `True`, the actual new function `False`, both execution checks are `VERIFIED`, and the intentional narrowing is `PASS` under `allow_narrowing=true` or `BLOCKED` exit 1 when disallowed. Reproduce with `python case_studies/validators_mac/reproduce.py`; CI runs the same command. The vendored upstream files are hash-verified and MIT-attributed.

## Scope a witness to real inputs

The default witness is shortest over all 256 bytes. That can be `b'a\x00'`: mathematically shortest, but awkward to paste into a real form. Two optional modes add a second, scope-aware answer while always keeping the global one.

**`--printable`** restricts the extra witness to printable ASCII (`0x20`–`0x7E`):

```bash
python -m witness --printable "a\*" "a."
```

```text
DIFFERENT
Shortest witness: b'a\x00' (2 bytes)
...
Scope: printable ASCII 0x20-0x7E
Scoped shortest witness: b'a ' (2 bytes)
Scoped hex: 61 20
Scoped accepted by: pattern 2 only
Scope search: 5 product states, 801 byte transitions.
```

**`--within PATTERN`** accepts any supported regex as the scope language. This example is globally different only on a digit, while a lowercase-only field cannot see that difference:

```bash
python -m witness --within "[a-z]+" "[a-z]+" "[a-z]+|[0-9]"
```

```text
DIFFERENT
Shortest witness: b'0' (1 byte)
Hex: 30
Accepted by: pattern 2 only
Explored: 2 product states, 49 byte transitions.
Scope: within '[a-z]+'
No distinguishing input exists inside this scope; the global difference is outside it.
Scope search: exhausted 5 product states, 1,280 byte transitions.
```

That is more actionable than one global counterexample: it says whether the refactor difference can actually reach the inputs your program accepts. The scope search is another breadth-first search, now over triples of deterministic states `(pattern1, pattern2, scope)`. `FOUND` gives the shortest printable or in-scope witness; `NONE` means the scoped product was exhausted without a difference; `UNDECIDED` means a budget was hit first and no scope claim is made. JSON adds a `scope` object while the global `status`, `witness`, and `stats` stay unchanged.

## Why this exists

A regex is code. A "harmless" refactor can widen a validator, reject a legitimate identifier, or accept a trailing separator. Ordinary example tests only sample the inputs someone thought of.

For a closed regular fragment, equivalence is decidable. Witness builds automata for both patterns and searches their product. It can return:

1. a **proof of equivalence** by exhausting the finite product, or
2. a **counterexample**: the shortest byte string accepted by exactly one pattern.

This is not a fuzz tester hoping to hit a bug. It is a decision procedure with a published resource boundary. The point is not that equivalence is a new algorithm; it is that a concrete shortest witness turns an abstract "are these the same?" question into something a person can inspect in one second.

It is useful for:

- reviewing validation/parsing regex changes before merge;
- checking that two spellings of a format are really the same;
- finding the smallest input that demonstrates a quantifier or grouping mistake;
- documenting the exact boundary where a practical prover refuses to guess.

## What it supports

The fragment is deliberately closed. Full specification: [`docs/SPEC.md`](docs/SPEC.md).

- **Alphabet:** all 256 bytes. Patterns are ASCII text; arbitrary bytes use `\xHH`.
- **Matching:** full-match only. No anchors: `^` and `$` are rejected; use `\^`/`\$` for literal bytes.
- **Atoms:** literal printable ASCII, `.` (matches every byte including newline), character classes with ranges/negation, groups `(...)` and `(?:...)`.
- **Operators:** concatenation, `|`, `*`, `+`, `?`, `{m}`, `{m,}`, `{m,n}`.
- **Escapes:** `\n \r \t \f \v`, `\xHH`, and `\` before ASCII punctuation.

Outside the fragment: anchors, backreferences, lookaround, named/atomic groups, inline flags, shorthand classes (`\d`, `\w`, `\s`), Unicode properties, octal escapes, lazy/possessive quantifiers, raw non-ASCII pattern characters. These are rejected with `UNSUPPORTED` or `INVALID`; they are never silently reinterpreted.

For every accepted pattern and input, target semantics are Python bytes `re.fullmatch(pattern, data, re.DOTALL)`. The tests check that agreement differentially.

## Install and run

No packages are needed at runtime. The repository runs directly from a clean checkout:

```bash
python -m unittest discover -s tests -t . -v     # full test suite
python -m witness --help
python -m witness --version
```

Optional editable install (the `witness` console script then works):

```bash
python -m pip install -e .
witness "a|b" "[ab]"
```

The editable install needs `setuptools` only for packaging; it is not a runtime dependency. The tests and CLI do not require the install.

### CLI contract

```text
python -m witness PATTERN1 PATTERN2 [options]
```

| Option | Meaning |
|---|---|
| `--json` | Emit one machine-readable JSON result on stdout |
| `--directions` | Also report shortest `OLD_ONLY` and `NEW_ONLY` witnesses (pattern 1 = old, pattern 2 = new) |
| `--printable` | Also find the shortest distinguishing witness made only of printable ASCII (`0x20`–`0x7E`) |
| `--within PATTERN` | Also find the shortest distinguishing witness accepted by this scope pattern (same fragment) |
| `--max-nfa-states N` | Override per-pattern NFA state budget (default 4096) |
| `--max-dfa-states N` | Override per-pattern deterministic subset-state budget (default 20000) |
| `--max-product-states N` | Override joint BFS product-state budget (default 20000) |
| `--max-work-units N` | Override shared deterministic NFA-subset work budget (default 500000) |
| `--version`, `--help` | Version / usage |

| Exit code | Verdict |
|---:|---|
| 0 | `EQUIVALENT` |
| 1 | `DIFFERENT` |
| 2 | `INVALID` or `UNSUPPORTED`; also CLI usage errors (argparse prints plain usage, not JSON) |
| 3 | `UNDECIDED` (resource budget) |
| 4 | Internal invariant failure (a bug in Witness; never a normal verdict) |

For `DIFFERENT`, plain output prints the Python-style escaped bytes (`b'...'`, with non-printable bytes as `\xHH`), the hex bytes, and which pattern accepts it. JSON `witness` fields are `repr`, `hex`, `length`, and `accepted_by` (`"first"` or `"second"`).

Options may be placed before or after the patterns. Positional patterns that begin with `-` (for example `-a` or `-h`) are recognised as patterns. A pattern that is an option name or option assignment (`--json`, `--directions`, `--help`, `--version`, `--printable`, `--within`, `--within=PATTERN`, `--max-*`, or `--max-*=VALUE`) needs an explicit terminator, for example:

```bash
python -m witness --json -- --json "\-\-json"
python -m witness -- -a "\-a"
```

## The honest boundary

Resource budgets are deterministic counters, not wall-clock timeouts, so a verdict does not depend on machine speed or load:

| Budget | Default |
|---|---:|
| pattern length | 4096 characters |
| group nesting | 128 |
| NFA states per pattern | 4096 |
| DFA subset states per pattern | 20000 |
| BFS product states | 20000 |
| shared NFA-subset work units | 500000 |
| significant digits in a repeat count | 6 |

For the global search, if a budget is reached, Witness returns `UNDECIDED` (exit 3) and says why. It never converts exhaustion into `EQUIVALENT`. A user can raise a state or work budget with a CLI flag when they want to spend more memory/time on a hard instance. The shared work-unit counter charges NFA states inspected while building deterministic rows plus label bits processed, and also each active NFA state inspected during the two membership-replay simulations of the global witness; it prevents a pattern that stays under the state counts from spending unbounded time in subset transitions. A scoped search adds a third compiled pattern and a fresh work budget; its `FOUND`/`NONE`/`UNDECIDED` outcome never changes the global exit code.

`DIFFERENT` is not trusted just because the search says so: before returning, the path is replayed through a separate NFA membership simulator for both original patterns. That simulator uses a different membership algorithm over the same compiled NFA, so it catches search/path bugs rather than parser/compiler bugs; differential tests against Python bytes `re` are the independent semantic oracle. An internal disagreement raises `InternalInvariantError` rather than a verdict.

Examples of the boundary: `(a|b)*a[ab]{15}` vs `(a|b)*a[ab]{16}` needs exponentially many subset states for this construction; with defaults it stops with `UNDECIDED` in about a second on the development machine. `.{0,1024}` compared with itself fits the NFA state budget but trips the work-unit budget in a few seconds; `.{0,256}` compared with itself completes. Same-pattern or easier cases return quickly; hard equivalent pairs can also hit a cap and be reported `UNDECIDED`.

Fuller limits and unsupported cases are in [`docs/LIMITS.md`](docs/LIMITS.md).

## How it works

1. **Parse** both ASCII patterns with a recursive-descent parser into a small AST.
2. **Compile** each AST with Thompson's construction into an epsilon-NFA. Transition labels are 256-bit byte sets.
3. **Determinise lazily**: a deterministic state is the epsilon closure of a set of NFA states. It is accepting iff it contains the NFA accept state.
4. **Breadth-first search** over pairs of deterministic subset states. Check initial acceptance first (empty-string witness). For each pair, try bytes `0x00..0xFF` in ascending order; if exactly one successor is accepting, return its path as the witness.
5. If the whole reachable product is exhausted with no disagreement, the languages are equal. If a declared budget is about to be exceeded, return `UNDECIDED`.

Because BFS visits pairs in non-decreasing distance and tries bytes in ascending order, the first separating successor has minimum length and is the lexicographically smallest witness among all shortest witnesses.

Code map:

| File | Responsibility |
|---|---|
| [`witness/parser.py`](witness/parser.py) | AST, syntax, escapes, character classes, grammar errors |
| [`witness/automata.py`](witness/automata.py) | NFA compilation, epsilon closures, membership, DFA, product BFS |
| [`witness/cli.py`](witness/cli.py) | Argument parsing, plain/JSON output, exit codes |
| [`witness/limits.py`](witness/limits.py) | Deterministic budget defaults |
| [`witness/errors.py`](witness/errors.py) | Typed errors and internal invariant failure |
| [`docs/SPEC.md`](docs/SPEC.md) | Normative contract |
| [`docs/CASE_STUDY.md`](docs/CASE_STUDY.md) | Worked range-boundary migration report (illustrative) |
| [`docs/RELATED_WORK.md`](docs/RELATED_WORK.md) | Prior tools and what Witness does / does not claim |
| [`docs/CONTRACTS.md`](docs/CONTRACTS.md) | Migration contract schema, decisions, exit codes and generated tests |
| [`tools/demo.py`](tools/demo.py) | Guided runnable tour with output checks |
| [`tools/make_demo_gif.py`](tools/make_demo_gif.py) | Optional Pillow-based rendering of the real CLI output to the GIF above |
| [`tools/check_claims.py`](tools/check_claims.py) | Fails if README, claims ledger and verification record disagree on headline metrics; includes a stale-number self-test |

## How we tried to break it

Current suite: **141 tests**, run with one command:

```bash
python -m unittest discover -s tests -t . -v
```

Measured on 2026-12-20 on Windows / Python 3.12.9: **141 tests, OK in 104.297s**.

- **Membership vs Python bytes `re`** across a curated corpus covering empty language, empty string, dot/newline/NUL, negated classes, nullable repeats, nested epsilon cycles, counted quantifiers and escapes.
- **Witness minimality** for curated different pairs checked against independent Python-re shortlex enumeration; includes exhaustive all-256-byte enumeration for witnesses of length ≤ 2, plus a 5-byte high-byte witness (`\x80\x00\x00\x00\x00`) and a longer `{7}` vs `{8}` suffix witness.
- **Randomised oracles:** 80 depth-2 generated patterns × 25 random inputs plus 143 depth-3 patterns (including NUL, newline, 0xFF, dot and negated classes) × 25 inputs, all compared with Python bytes `re`; 70 generated A/B pairs checked against exhaustive shortlex enumeration over `{a,b}`; 90 general generated pairs have every DIFFERENT witness certified by Python `re`. DIFFERENT A/B pairs are checked against the oracle up to returned witness length; EQUIVALENT A/B pairs through length 8 over `{a,b}` (a bounded sanity check, not the proof). A self-check proves the oracle notices a naive no-`DOTALL` matcher disagreeing on newline.
- **Fuzzing:** 3000 random noise patterns and 1500 mutations of valid patterns; only typed `PatternError`/`ResourceLimit` escapes are allowed, never a traceback/hang.
- **Resource boundaries:** NFA/DFA/product/work/repeat/depth limits; budget override tests; zero/negative public API budgets; no cap exhaustion turns into `EQUIVALENT`.
- **CLI contract:** subprocess tests for plain/JSON output, both pattern sides, all documented exit codes, dash-leading patterns, the `--` terminator, and invalid flag values.
- **Scoped witnesses:** unit tests for `--printable`/`--within` cover shortest scoped witness, an empty witness, NONE despite a global difference, shortlex order, product/work UNDECIDED, and scope-replay invariants; CLI tests cover plain/JSON shapes, invalid scope patterns and the mutually exclusive flags.
- **Directional migration reports:** unit tests for `--directions` cover the range-change example (`b'aa'` old-only, `b'aaaaaa'` new-only), one-sided differences, scope filtering per direction, high-byte directions, empty-string/empty-language scopes, partial `UNDECIDED` when a budget ends after one direction is found, and replay wiring; CLI tests cover plain and JSON reports and scope-budget isolation.
- **Migration contracts and generated policy-conformance tests:** 35 tests cover the strict JSON schema (duplicate keys, printable-ASCII names), `BLOCKED`/`PASS`/`UNDECIDED` policy decisions, JSON error paths including adversarial int-limit and deeply nested JSON, CLI exit codes, generated `unittest` modules compiling and running with `re.DOTALL`, allowed-direction passing tests, blocked-direction failing tests, independent replay budgets, actual validator execution (`VERIFIED`/`MISMATCH`), strict boolean return checks, noisy stdout and unprintable exceptions, `SystemExit` containment, attribute-trap containment, validator-backed generated tests using exact `assertIs` booleans, AST-derived semantic conformance probes (positive acceptance, mixed strings, quantifier-aware lengths, zero-eligible status), and stale equal-regex detection. Contract mutants cover policy, adversarial JSON, validator non-bool acceptance, conformance divergence ignored, mismatch enforcement and generation/replay regressions.
- **Planted-defect check:** `python tools/mutation_probe.py` copies the package/tests to a temp directory, applies one of **27** plausible mutations across parser, engine, scope/direction/contract search and CLI, and runs the full suite. A red result counts only with a completed `Ran 141 tests` and `FAILED (` summary. **Baseline PASS; 27/27 mutants killed** (full run about thirty-five minutes on the development machine).
- **CI:** the same documented test command runs on GitHub Actions for Ubuntu and Windows × Python 3.10, 3.12 and 3.14. The final code-bearing run (commit `6987ae4`, 141 tests) passed all six jobs, including the metrics consistency check, the migration policy gate demo and the pinned external MAC case reproduction.
- **Docs consistency:** `python tools/check_claims.py` dynamically counts test cases and mutant definitions and compares README, claims ledger and verification record; `--self-test` plants stale 58-, 71-, and 9-mutant values plus a mixed current/stale paragraph and requires rejection. CI runs the check.

Claims and their evidence are listed in [`docs/CLAIMS.md`](docs/CLAIMS.md); the raw verification notes are in [`docs/VERIFICATION.md`](docs/VERIFICATION.md).

## Limitations

- Only the documented fragment; not a Python/PCRE-compatible engine.
- Full-match only; no search, anchors or flags.
- Hard regular instances may return `UNDECIDED` at the default caps. Raising caps can use much more memory/time; the tool will still stop at the new cap.
- `--within` is only as accurate as the scope regex supplied by the developer; Witness does not discover a form's or API's real input constraints.
- `EQUIVALENT` is proven by exhaustive search of the finite reachable product under the implementation; it is not a formally verified Coq/Lean proof. Independent brute-force/Python-re tests and planted-defect checks support the implementation.
- Witness is a developer diagnostic, not a security guarantee. Passing it does not make a codebase secure.

## Main decisions

- **Precision lane; correctness first.** A closed grammar and proof boundary beat a broad but ambiguous "Python regex compatible" claim.
- **Byte semantics, not Unicode.** It makes the alphabet finite, removes flag ambiguity, and matches Python bytes regexes under `DOTALL`.
- **Stdlib only at runtime.** One-command tests on a clean Python 3.10+ checkout; no network, accounts, services, or paid APIs.
- **Deterministic caps, no wall-clock timeouts.** A result is reproducible. When proof cannot fit the stated budget, say `UNDECIDED`.
- **No silent guessing on unsupported syntax.** Reject anchors, lookaround, etc. explicitly instead of assigning them a different meaning.
- **Separate-algorithm witness replay.** Every `DIFFERENT` is checked via a second membership path over the same compiled NFA before display; Python-re differential tests cover the parser/semantic boundary.
- **Both directions of a migration.** `--directions` reports the shortest old-only and new-only witnesses independently; `--within` filters each direction to the declared input domain.

## How AI tools were used

AI tools were used, as the event rules allow. **DeepSeek Harness / DeepSeek-V4.1-Flash** served as the coding assistant; it drafted the specification, implementation, tests and documentation under the human owner's direction. Fresh-context AI helpers were used for research, adversarial review and claims checking. The human owner chose the lane and project, owns the repository and submission, and is responsible for understanding and explaining the code. No measurements or results were invented; substantive claims are mapped to tests and recorded runs in [`docs/CLAIMS.md`](docs/CLAIMS.md). Planning method drew on two public agent playbooks ([Bullseye](https://github.com/SaudSatopay/bullseye) and [LippInc/claude-operating-rules](https://github.com/LippInc/claude-operating-rules)); no code or templates from them are included in the product.

## License

MIT. See [`LICENSE`](LICENSE).
