# Witness

**A migration safety report for regex validators.**

[▶ Live playground](https://nomad1331.github.io/Witness/playground/) · [Watch the 39-second demo](docs/demo.mp4) · [GitHub Action](action.yml)

**New syntax:** `--from-python OLD_PY:FUNC NEW_PY:FUNC` extracts the literal regex from two Python validators; inline `(?i)` / `(?s)` flags are supported.

Witness compares an old validator regex with a new one and tells you what changed:
the inputs the new version **newly accepts** (accidental widening), the inputs it
**newly rejects** (accidental narrowing), or a proof that the two accept exactly
the same byte strings. You can restrict the question to the inputs your program
actually accepts and turn the answer into an explicit migration-policy decision
with executable tests.

**Python 3.10+ · zero runtime dependencies · bytes semantics · deterministic limits · MIT**
Code Olympics Winter Championship 2026 — Precision lane.

![Witness terminal demo: a regex refactor produces DIFFERENT and witness b'a-'; the repaired pattern is EQUIVALENT; a byte case produces b'a\x00'; the printable scope finds b'a '; directions report old-only b'aa' and new-only b'aaaaaa'; a hard pair returns UNDECIDED.](docs/demo.gif)

*33-second animated terminal demo, rendered from real CLI output by `tools/make_demo_gif.py` (Pillow is needed only to regenerate the GIF).*

**Try it in your browser:** [Witness playground](https://nomad1331.github.io/Witness/playground/) runs the real package client-side via Pyodide, with no backend or install. A [reusable GitHub Action](#use-as-a-github-action) is also included.

## Read this in layers

| Layer | Question | Start here |
|---|---|---|
| **Discover** | What is this tool and why would I use it? | [Try it in 30 seconds](#try-it-in-30-seconds) |
| **Apply** | How do I review a real validator migration? | [Directions](#1-analyze-both-directions-of-a-migration), [scopes](#2-restrict-the-search-to-real-inputs), [contracts](#3-decide-with-a-migration-contract) |
| **Verify** | Why should I trust an `EQUIVALENT` verdict? | [Formal engine and evidence](#4-formal-engine-and-verification) |
| **Audit** | What can it not do? | [Limits and non-claims](#limits-and-non-claims) · [Specification](docs/SPEC.md) · [Claims ledger](docs/CLAIMS.md) · [Verification record](docs/VERIFICATION.md) |

The three capabilities fit together:

1. **Analyze** — exact bidirectional differences and shortest witnesses over all 256 bytes.
2. **Decide** — an explicit contract says which changes a migration permits and returns `PASS`, `BLOCKED`, `UNDECIDED` or `MISMATCH`.
3. **Act** — generate executable policy-conformance tests, optionally running the actual old/new Python validator callables; a CI gate demo is included.

---

## Try it in 30 seconds

From the repository root:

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

The first pattern was probably meant to match hyphen-separated lowercase words. Its
optional trailing hyphen lets `a-` through. Fix it and run again:

```bash
python -m witness "(?:[a-z]+-)*[a-z]+" "[a-z]+(?:-[a-z]+)*"
```

```text
EQUIVALENT
The patterns accept exactly the same byte strings.
Explored: 7 product states, 1,792 byte transitions.
```

More real runs:

```bash
python -m witness "ab|cd" "a(b|c)d"               # DIFFERENT: b'ab', pattern 1 only
python -m witness "a*" "a+"                      # DIFFERENT: b'' (0 bytes), pattern 1 only
python -m witness "a\*" "a."                     # DIFFERENT: b'a\x00', pattern 2 only
python -m witness --json "a|b" "[ab]"            # one JSON object, status EQUIVALENT
python -m witness "(a|b)*a[ab]{15}" "(a|b)*a[ab]{16}"  # UNDECIDED: DFA subset-state budget
```

The default result is one of:

- **`EQUIVALENT`** — the patterns accept exactly the same byte strings (exit 0).
- **`DIFFERENT`** — a shortest, lexicographically smallest witness and the side that accepts it (exit 1).
- **`UNDECIDED`** — a deterministic budget ran out before a proof; Witness never guesses (exit 3).
- **`INVALID` / `UNSUPPORTED`** — malformed or out-of-fragment syntax (exit 2).

`--help` lists the fragment and options. `python tools/demo.py` runs the guided tour;
`python tools/migration_gate_demo.py` demonstrates the contract gate; and
`python case_studies/validators_mac/reproduce.py` reproduces the pinned upstream case study.

---

## 1. Analyze: both directions of a migration

Pass the **old** validator as pattern 1 and the **new** validator as pattern 2, and add `--directions`:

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

The ordinary shortest witness `b'aa'` shows only the narrowing. `--directions` also
finds `b'aaaaaa'`, the shortest input the new validator wrongly accepts. Each
direction is the first discovery in breadth-first, byte-ascending order for that
direction — hence shortest, and lexicographically first among equal-length shortest
witnesses. Each direction is independently `FOUND`, `NONE` or `UNDECIDED`; a budget may
leave one direction unresolved without erasing the other.

JSON adds a top-level `directions` object (`first_only`, `second_only`, `product_states`,
`transitions_checked`) and, with a scope, `scope.directions`.

---

## 2. Restrict the search to real inputs

The default witness is shortest over all 256 bytes, so it can be `b'a\x00'` — awkward
to paste into a form. Two optional modes add a second, scope-aware answer while
always keeping the global one.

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

**`--within PATTERN`** takes any supported regex as the scope language. This migration
is globally different only on a digit, while a lowercase-only field cannot see that
difference:

```bash
python -m witness --within "[a-z]+" "[a-z]+" "[a-z]+|[0-9]"
```

```text
DIFFERENT
Shortest witness: b'0' (1 byte)
...
Scope: within '[a-z]+'
No distinguishing input exists inside this scope; the global difference is outside it.
Scope search: exhausted 5 product states, 1,280 byte transitions.
```

The scope search is BFS over triples of deterministic states
`(pattern1, pattern2, scope)`. `FOUND` gives the shortest printable or in-scope
witness; `NONE` means the scoped product was exhausted without a difference;
`UNDECIDED` means a budget was hit first. The global `status`, witness, stats and exit
code are unchanged. A scope is only as accurate as the developer-supplied regex; it is
a declared domain, not automatic discovery of application constraints.

---

## 3. Decide with a migration contract

A shortest witness says **what changed**. A migration contract says **whether that
change is allowed** and produces an artifact for CI.

```json
{
  "validator": {"name": "username"},
  "old": {"pattern": "[a-z]{2,5}", "validator": "examples.username_validator:old_validate"},
  "new": {"pattern": "[a-z]{3,6}", "validator": "examples.username_validator:new_validate"},
  "domain": {"pattern": "[a-z]{2,6}"},
  "policy": {"allow_widening": true, "allow_narrowing": false}
}
```

```bash
python -m witness.contracts examples/username-migration.json \
  --emit-test examples/username_migration_test.py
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

The contract is JSON (no TOML parser is needed, keeping Python 3.10 stdlib-only).
`old.pattern`, `new.pattern` and the optional `domain.pattern` use the same fragment
as the CLI; absent domain means all byte strings. Both policy booleans must be
explicit — Witness never assumes a change is authorised. Unknown keys, duplicate
keys, wrong types and missing booleans are contract errors, not silently ignored.
Full schema and examples: [`docs/CONTRACTS.md`](docs/CONTRACTS.md).

### Decision and exit codes

| Decision | Exit | Meaning |
|---|---:|---|
| `PASS` | 0 | Every direction resolved and every found difference is allowed by policy. |
| `BLOCKED` | 1 | At least one found in-scope difference violates policy (`UNEXPECTED_NARROWING` or `UNEXPECTED_WIDENING`). |
| `PASS` with no difference | 0 | Both directions `NONE`: no difference inside the declared domain. |
| `UNDECIDED` | 3 | A budget left a direction unresolved and no proven violation already blocks the migration. |
| `MISMATCH` | 5 | With adapters: a real validator raised, returned a non-bool, or disagreed with its declared pattern. |
| Invalid contract/pattern | 2 | JSON/schema/pattern error; `--json` emits a JSON `INVALID` object. |
| Internal error | 4 | A bug in Witness; never a normal verdict. |

A proven `BLOCKED` takes precedence over an unresolved other direction. `UNDECIDED`
is never reported as `PASS`. `--json` carries the contract fields, both directional
outcomes, violations, `execution_checks` and `conformance`.

### Use as a GitHub Action

The composite action runs the same contract gate in a pull request. Add a contract
to the repository you want to protect, then:

```yaml
- uses: Nomad1331/witness@v1.7.1
  with:
    contract: contracts/username-migration.json
    emit-test: tests/test_username_migration.py
```

Action files: [`action.yml`](action.yml) and a complete example workflow at
[`examples/witness-gate.yml`](examples/witness-gate.yml). The action needs only
Python; the contract path is relative to the consuming repository's workspace.

### Generated policy-conformance tests

`--emit-test PATH` atomically writes a Python `unittest` module (also runnable under
pytest). Every `FOUND` direction contributes a concrete method with the exact
witness and domain assertion:

- An **allowed** direction asserts the observed allowed difference and passes.
- A **blocked** direction asserts the behaviour the declared policy expects, so the
  generated test fails against the offending validator until it is fixed. The example
  above emits one failing narrowing test and one passing widening test.
- `NONE`/`UNDECIDED` directions produce no invented test. If nothing is found, the
  module contains only an explicit skip test.

These are **policy-conformance probes**, not general future invariants: a test for a
deliberately allowed difference pins that allowed difference and will need updating if
the policy changes. With adapters declared, generated tests also import and call the
**actual validator functions** using exact `assertIs(..., True/False)` checks.

### Real validator adapters

`old.validator` and `new.validator` are optional **paired** `module:function`
references. Witness calls each with the raw `bytes` witness and requires an exact
`bool` return:

- For an `OLD_ONLY` witness: old `True`, new `False`.
- For a `NEW_ONLY` witness: old `False`, new `True`.
- Any exception (including `SystemExit`), non-bool return, or disagreement gives
  `MISMATCH` and exit 5, overriding `PASS`/`BLOCKED`/`UNDECIDED`.

Validator stdout/stderr is captured during imports and calls; Windows output is
encoding-safe; generated tests wrap import-time failures. The pattern is still declared
by the developer: adapters confirm behaviour on concrete witnesses and samples, they
do not reverse-engineer an arbitrary function into a regex.

### Bounded validator-conformance sampling — not a proof

When adapters are present, Witness also compares both actual validators against their
declared patterns on **up to 512 deterministic, domain-filtered probes**:

- AST-derived semantically valid samples from the parsed old/new/domain patterns
  (`CharSet`, `Concat`, `Alternation`, `Repeat`), including accepted strings;
- boundary probes: empty input, single bytes, repeated-byte runs and two-byte pairs;
- **quantifier-aware lengths** and boundary-first representative counts;
- diverse character-class representatives (boundaries and interior bytes, including
  uppercase/lowercase hex letters);
- **one-at-a-time single-character substitutions** from canonical accepted samples,
  so every relevant alphabet symbol appears in at least one accepted probe.

Eligible probes are filtered by Witness’s own byte-NFA matcher over the declared domain before the 512 cap is applied; conformance checks use the same deterministic NFA simulation rather than Python `re`, so a checker cannot trigger Python backtracking on hostile probes.
JSON reports `probes_checked`, `positive_probes` (accepted by a declared pattern) and
`status`: `NO_DIVERGENCE_OBSERVED`, `DIVERGENCE` or `NO_ELIGIBLE_PROBES` when the domain
admits none of the generated probes. A clean sample prints **“no divergence observed …
not a proof.”**

This catches stale declarations — for example equal regexes whose actual functions
differ, or a validator that rejects one hex symbol — as `MISMATCH`. It is a bounded
sample, not a decision procedure over arbitrary Python code: a selective divergence on
an input the sampler did not generate can still be missed, especially in sparse or
very large domains. Formal `EQUIVALENT` applies to the declared regex fragment; sampled
conformance is additional evidence about the callables, never a substitute for it.
Generated tests cover the concrete `FOUND` witnesses; they do not emit conformance
probes.

### Pinned external case study

[`case_studies/validators_mac/`](case_studies/validators_mac/README.md) runs against
the actual `mac_address()` functions from public MIT-licensed
[python-validators/validators](https://github.com/python-validators/validators) at
parent `54404420a226c2a3c1603b81cb9958ef197b52a7` and fix
`402b3517eb09be188df13e5c57ea4d1400b7cc20` (“fix: reject MAC addresses with mixed
separators”, 2025-07-18). Both revisions' `mac_address.py` and `utils.py` are vendored
verbatim, MIT-attributed and SHA-256 verified; the adapter only converts bytes to
ASCII `str` and upstream's `True`/falsy result to `bool`.

The shortest old-only witness is `b'00-00-00-00-00:00'`. The actual old callable
returns `True`, the actual new callable `False`; execution checks are `VERIFIED`. The
intentional narrowing is `PASS` when `allow_narrowing=true`, `BLOCKED` exit 1 when
disallowed, and a deliberate drifted callable gives `MISMATCH` exit 5. Its 512
conformance probes include 332 accepted strings covering all 22 hex digits/letters, with
no divergence. Reproduce with:

```bash
python case_studies/validators_mac/reproduce.py
```

CI runs the same script. This is a real third-party change at immutable commits, not
an adoption or production-incident claim.

---

## 4. Formal engine and verification

### Supported fragment

The fragment is deliberately closed. Normative contract: [`docs/SPEC.md`](docs/SPEC.md).

- **Alphabet:** all 256 bytes, 0x00–0xFF. Patterns are ASCII text; arbitrary bytes use `\xHH`.
- **Matching:** full-match only. A single outer `^`/`\A` at the start or `$`/`\Z` at the end is accepted as a zero-width anchor; any other anchor position is rejected. `\^`/`\$` match literal bytes.
- **Atoms:** printable literals, `.` (matches every byte including newline), character classes with ranges/negation/escapes, groups `(...)` and `(?:...)`.
- **Byte-class shorthands:** `\d`/`\D` = `[0-9]` and its complement, `\w`/`\W` = `[A-Za-z0-9_]` and its complement, `\s`/`\S` = `[ \t\n\r\f\v]` and its complement. They follow Python bytes-regex ASCII semantics and work outside or inside classes (inside a class they contribute a byte set, not a range endpoint; a raw trailing `-` still needs escaping).
- **Inline flags:** ASCII `(?i)` case-folding (`A-Z` <-> `a-z` only), `(?s)` scoped dot control, `(?i:...)`, `(?is:...)`, nested/negated forms; other flags are typed `UNSUPPORTED`.
- **Operators:** concatenation, `|`, `*`, `+`, `?`, `{m}`, `{m,}`, `{m,n}`.
- **Escapes:** `\n \r \t \f \v`, `\xHH`, and `\` before ASCII punctuation.
- **Rejected, never silently reinterpreted:** non-outer anchors, word boundaries `\b`/`\B`, backreferences, lookaround, named/atomic groups, unsupported flags (ASCII inline `(?i)`/`(?s)` and scoped forms are supported), Unicode properties, octal escapes, lazy/possessive quantifiers, raw non-ASCII pattern characters.

For every accepted pattern and input, target semantics are Python bytes
`re.fullmatch(pattern, data, re.DOTALL)`. Differential tests check agreement.

### How the decision procedure works

1. **Parse** each pattern into a small AST (`Empty`, `CharSet`, `Concat`, `Alternation`, `Repeat`).
2. **Compile** with Thompson's construction to an epsilon-NFA whose transition labels are 256-bit byte sets.
3. **Determinise lazily:** a DFA state is the epsilon closure of a set of NFA states; it is accepting iff it contains the accept state.
4. **Product BFS** over pairs of DFA states. Check initial acceptance first (empty-string witness). For each pair, try bytes `0x00..0xFF` in ascending order; if exactly one successor is accepting, return its path as the witness.
5. **Exhaust or refuse:** exhausting the reachable product with no disagreement proves `EQUIVALENT`; about to exceed a declared budget returns `UNDECIDED`.

BFS visits pairs in non-decreasing distance and tries bytes in ascending order, so the
first separating successor has minimum length and is the lexicographically smallest
witness among shortest ones.

Scope search uses triples `(old, new, scope)`. With `--directions`, one BFS records the
first witness for each direction independently, continuing after one is found until
both are found or a cap ends the search; a found direction is preserved if the other is
`UNDECIDED`.

### What each verdict guarantees

- **`EQUIVALENT`** — every reachable pair in the finite product was checked under the
  implementation and no disagreement was found. It is a proof within the declared
  fragment and budgets, not a Coq/Lean mechanised proof.
- **`DIFFERENT`** — the witness is independently replayed through a separate NFA
  membership simulator on both original patterns before display. That second algorithm
  over the same compiled NFA catches search/path bugs; differential tests against
  Python `re` are the independent semantic oracle for parser/compiler correctness.
- **`UNDECIDED`** — a named deterministic counter (NFA states, DFA subsets, product
  states, work units, repeat digits/depth, etc.) was exhausted. Exhaustion is never
  converted to `EQUIVALENT`.
- **`PASS`/`BLOCKED`/`MISMATCH`** — a contract decision over the declared domain and
  policy; `MISMATCH` overrides a policy verdict when real validator execution disagrees.

Budgets are deterministic counters, not wall-clock timeouts:

| Budget | Default |
|---|---:|
| pattern length | 4096 characters |
| group nesting | 128 |
| NFA states per pattern | 4096 |
| DFA subset states per pattern | 20000 |
| BFS product states | 20000 |
| shared NFA-subset work units | 500000 |
| significant digits in a repeat count | 6 |

Global budget exhaustion → `UNDECIDED` exit 3. Scope and directional budgets are fresh
and isolated; their outcomes never change the global exit code. The shared work-unit
counter charges NFA states inspected while building deterministic rows, label bits
processed, and active NFA states inspected during the two global membership-replay
simulations. A scoped search adds a third DFA and a fresh budget. Fuller limits:
[`docs/LIMITS.md`](docs/LIMITS.md).

Examples at the boundary: `(a|b)*a[ab]{15}` vs `(a|b)*a[ab]{16}` stops with `UNDECIDED`
(`dfa_states`, about a second); `.{0,1024}` compared with itself trips the work-unit
budget in a few seconds; `.{0,256}` completes. Easy cases return quickly; hard equivalent
pairs can also hit a cap and be reported `UNDECIDED`.

### CLI reference

```text
python -m witness PATTERN1 PATTERN2 [options]
python -m witness.contracts CONTRACT.json [--json] [--emit-test PATH] [budget flags]
```

| Option | Meaning |
|---|---|
| `--json` | One machine-readable JSON result on stdout |
| `--directions` | Also report shortest `OLD_ONLY` and `NEW_ONLY` witnesses (pattern 1 = old, pattern 2 = new) |
| `--printable` | Also find the shortest distinguishing witness made only of printable ASCII (`0x20`–`0x7E`) |
| `--within PATTERN` | Also find the shortest distinguishing witness accepted by this scope pattern (same fragment) |
| `--max-nfa-states N` | Override per-pattern NFA state budget (default 4096) |
| `--max-dfa-states N` | Override per-pattern deterministic subset-state budget (default 20000) |
| `--max-product-states N` | Override joint BFS product-state budget (default 20000) |
| `--max-work-units N` | Override shared deterministic NFA-subset work budget (default 500000) |
| `--version`, `--help` | Version / usage |

Main CLI exit codes: **0** `EQUIVALENT`; **1** `DIFFERENT`; **2** `INVALID`/`UNSUPPORTED`
or usage error (argparse prints plain usage, not JSON); **3** `UNDECIDED`; **4** internal
invariant failure. Contract mode adds **5** `MISMATCH`. For `DIFFERENT`, plain output
shows Python-style escaped bytes, hex, the accepting side and product/work stats; JSON
`witness` fields are `repr`, `hex`, `length`, and `accepted_by` (`"first"`/`"second"`).

Options may appear before or after patterns. Patterns starting with `-` are accepted;
a pattern that is exactly an option name/assignment needs `--`:

```bash
python -m witness --json -- --json "\-\-json"
python -m witness -- -a "\-a"
```

### Verification and CI

Current suite: **191 tests**, run with one command:

```bash
python -m unittest discover -s tests -t . -v
```

Measured on 2026-12-21 on Windows / Python 3.12.9: **191 tests, OK in 204.235s**.

What the suite checks:

- **Membership vs Python bytes `re`** on a curated corpus: empty language/string, dot/newline/NUL, negated classes, nullable repeats, nested epsilon cycles, counted quantifiers and escapes.
- **Witness minimality** against independent Python-`re` shortlex enumeration, including exhaustive all-256-byte enumeration for witnesses of length ≤ 2, a 5-byte high-byte witness (`\x80\x00\x00\x00\x00`) and a `{7}` vs `{8}` suffix witness.
- **Randomised oracles:** 80 depth-2 generated patterns × 25 inputs and 143 depth-3 patterns × 25 inputs compared with Python bytes `re`; 70 generated A/B pairs checked against exhaustive shortlex over `{a,b}`; 90 general pairs where every `DIFFERENT` witness is certified by Python `re`. Bounds and a DOTALL-oracle self-check keep the claims honest.
- **Fuzzing:** 3000 random noise patterns and 1500 mutated valid patterns; only typed `PatternError`/`ResourceLimit` may escape, never a traceback/hang.
- **Resource boundaries:** NFA/DFA/product/work/repeat/depth limits; overrides; zero/negative public API budgets; no exhaustion→`EQUIVALENT`.
- **CLI contract:** plain/JSON output, both sides, documented exits, dash-leading patterns, `--` terminator, invalid flags.
- **Scoped witnesses:** shortest printable/in-scope witnesses, empty witness, `NONE` despite global difference, shortlex, scope budget `UNDECIDED`, replay invariants.
- **Directional reports:** old-only/new-only shortest witnesses, one-sided differences, scope filtering per direction, high bytes, empty-string/empty-language scopes, partial `UNDECIDED` after one direction found, replay wiring.
- **Contracts and policy-conformance tests (36 tests):** strict JSON schema, duplicate keys, printable-ASCII names, all policy combinations, exit codes 0/1/2/3/4/5, JSON errors for adversarial integer-depth/nesting, generated `unittest` modules with `re.DOTALL`, allowed passing/blocked failing tests, real validator execution, strict bool returns, noisy stdout, unprintable exceptions, attribute traps, `SystemExit` containment, atomic writes, semantic probe coverage (positive acceptance, hex-letter diversity, selective C drift, mixed strings, quantifier lengths, zero-eligible status).
- **Planted-defect check:** `python tools/mutation_probe.py` copies the package/tests to a temp directory, applies one of **36** plausible mutations across parser, byte shorthands/anchors, engine, scope/direction/contract search and CLI, and runs the full suite. A red result counts only with a completed `Ran 191 tests` and `FAILED (` summary. **Baseline PASS; 36/36 mutants killed** (full run about half an hour on the development machine).
- **External case:** `python case_studies/validators_mac/reproduce.py` verifies upstream hashes and actual old/new outcomes, `PASS`/`BLOCKED`/`MISMATCH` controls and generated tests; CI runs it.
- **CI:** the same documented test command runs on GitHub Actions for Ubuntu and Windows × Python 3.10, 3.12 and 3.14. The final code-bearing run (commit `8fcd02b`, 191 tests) passed all six jobs, including the metrics consistency check, the migration policy gate demo and the pinned external MAC case reproduction.
- **Docs consistency:** `python tools/check_claims.py` dynamically counts test cases and mutant definitions and compares README, claims ledger and verification record; `--self-test` plants stale 58-, 71- and 9-mutant values plus a mixed current/stale paragraph and requires rejection. CI runs the check.

Commands:

```bash
python -m unittest discover -s tests -t . -v
python tools/check_claims.py --self-test && python tools/check_claims.py
python tools/demo.py
python tools/migration_gate_demo.py
python case_studies/validators_mac/reproduce.py
```

Claims and evidence: [`docs/CLAIMS.md`](docs/CLAIMS.md) and
[`docs/VERIFICATION.md`](docs/VERIFICATION.md). Release history:
[`CHANGELOG.md`](CHANGELOG.md).

---

## Limits and non-claims

- **Closed fragment only.** Not a Python/PCRE-compatible engine; full-match only. It accepts outer anchors, ASCII byte-class shorthands, `(?i)` ASCII case folding and `(?s)` scoped dot control, but not word boundaries, lookaround, backreferences, other flags or Unicode-syntax classes. Unsupported syntax is rejected rather than guessed.
- **`UNDECIDED` is normal.** Hard regular instances can exceed default caps. Raising caps can cost much more time/memory; the tool still stops at the new cap. No cap exhaustion becomes `EQUIVALENT`.
- **No mechanised proof.** `EQUIVALENT` is proven by exhaustive reachable-product search under the implementation and declared budgets, supported by independent oracles, replay and mutation tests — not Coq/Lean verification.
- **Scopes are supplied, not discovered.** `--within` is only as accurate as the scope regex; Witness does not infer a form's or API's actual constraints.
- **Validator conformance is sampled.** Adapters execute on every found witness and up to 512 domain-filtered probes. A clean sample is **not a proof** and can miss selective drift in sparse/large domains; formal `EQUIVALENT` concerns the declared regex fragment. Generated tests cover concrete `FOUND` witnesses, not conformance probes.
- **Validators are isolated but not a VM sandbox.** Adapters run in dedicated subprocess workers with `-I -B`, a clean minimal environment, captured output and a **2.0s hard timeout** (`--validator-timeout`); hangs/crashes become typed MISMATCH/ERROR. They still run on your machine under your OS account and may read files you can read, so only use validators you trust. The regex engine itself is deterministic and wall-clock-free.
- **MISMATCH means the description and implementation disagree** on a concrete witness/probe; it is not a claim about all possible inputs beyond what was executed.
- **Diagnostic, not a security guarantee.** Passing Witness does not make a codebase secure.
- **External evidence is one pinned case**, not production adoption or user research; the range-boundary case study is explicitly illustrative.

### Related work and honest positioning

Regex equivalence and shortest witnesses are established ideas. [Replicant](https://github.com/nextonesfaster/replicant) exposes exact equivalence, shortest witnesses, readable tie-breaking, relation examples and CI subset checks. [Rexact](https://github.com/aniket-3001/rexact) offers proofs/counterexamples, dialect modes, ReDoS analysis and codebase-change review. [greenery](https://github.com/qntm/greenery) supports FSM composition and string enumeration; FAdo and PHPRegex Automata have related checking/witness capabilities. Witness claims no new automata theory or feature-level uniqueness. Its defensible contribution is the combination in a small, auditable, dependency-free Python CLI: scoped directional witnesses, explicit migration policy decisions, executable policy-conformance tests, bounded real-callable conformance checks and a deterministic refusal boundary. Details and caveats: [`docs/RELATED_WORK.md`](docs/RELATED_WORK.md).

### Repository map

| Path | Responsibility |
|---|---|
| [`witness/parser.py`](witness/parser.py) | AST, syntax, escapes, classes, grammar errors |
| [`witness/automata.py`](witness/automata.py) | NFA, epsilon closures, membership, DFA, product BFS, directions/scopes |
| [`witness/cli.py`](witness/cli.py) | Argument parsing, plain/JSON output, exit codes |
| [`witness/contracts.py`](witness/contracts.py) | Migration schema, policy evaluation, validator execution, conformance sampling, generated tests |
| [`witness/limits.py`](witness/limits.py), [`witness/errors.py`](witness/errors.py) | Deterministic budget defaults; typed errors |
| [`docs/SPEC.md`](docs/SPEC.md) · [`docs/CONTRACTS.md`](docs/CONTRACTS.md) · [`docs/LIMITS.md`](docs/LIMITS.md) | Normative specification and boundary details |
| [`docs/CASE_STUDY.md`](docs/CASE_STUDY.md) · [`docs/RELATED_WORK.md`](docs/RELATED_WORK.md) | Worked range-boundary example; prior tools and positioning |
| [`case_studies/validators_mac/`](case_studies/validators_mac/README.md) | Pinned upstream MAC-validator reproduction with vendored MIT files |
| [`tools/demo.py`](tools/demo.py) · [`tools/migration_gate_demo.py`](tools/migration_gate_demo.py) | Guided tour; blocked-vs-allowed CI gate demo |
| [`tools/make_demo_gif.py`](tools/make_demo_gif.py) | Optional Pillow renderer for the real CLI GIF |
| [`tools/mutation_probe.py`](tools/mutation_probe.py) · [`tools/check_claims.py`](tools/check_claims.py) | Planted-defect probe; documentation metrics/self-test checker |

### Use it from a clean checkout

No runtime packages are needed. The repository runs directly:

```bash
python -m unittest discover -s tests -t . -v
python -m witness --help
python -m witness --version
python -m pip install -e .   # optional: provides the `witness` console script; setuptools needed only for packaging
```

### How AI tools were used

AI tools were used, as the event rules allow. **DeepSeek Harness / DeepSeek-V4.1-Flash** served as the coding assistant; it drafted the specification, implementation, tests and documentation under the human owner's direction. Fresh-context AI helpers were used for research, adversarial review and claims checking. The human owner chose the lane and project, owns the repository and submission, and is responsible for understanding and explaining the code. No measurements or results were invented; substantive claims are mapped to tests and recorded runs in [`docs/CLAIMS.md`](docs/CLAIMS.md). Planning method drew on two public agent playbooks ([Bullseye](https://github.com/SaudSatopay/bullseye) and [LippInc/claude-operating-rules](https://github.com/LippInc/claude-operating-rules)); no code or templates from them are included in the product.

### License

MIT. See [`LICENSE`](LICENSE).
