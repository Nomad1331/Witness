# Migration contracts

`python -m witness.contracts CONTRACT.json` turns the directional witness
report into a policy decision and, optionally, an executable test module.
It uses the same closed Python-bytes fragment and deterministic budgets as
the rest of Witness. The contract is JSON so Python 3.10 needs no extra
parser dependency; the field structure mirrors `[validator]`, `[old]`,
`[new]`, `[domain]` and `[policy]`.

## Schema

```json
{
  "validator": {"name": "username"},
  "old": {"pattern": "[a-z]{2,5}"},
  "new": {"pattern": "[a-z]{3,6}"},
  "domain": {"pattern": "[a-z]{2,6}"},
  "policy": {"allow_widening": true, "allow_narrowing": false}
}
```

- `validator.name` is required, non-empty, and printable ASCII; it names the
  report and is sanitised for the generated class name. This also prevents
  source-comment injection and platform encoding failures.
- `old.pattern` and `new.pattern` are required strings in the supported
  fragment. Position matters: old is pattern 1, new is pattern 2.
- `domain.pattern` is optional. If absent, the domain is all byte strings.
  If present, both directional searches are restricted to that language.
- `policy.allow_narrowing` and `policy.allow_widening` must both be explicit
  JSON booleans. Witness never assumes a change is authorised.
- Unknown keys, duplicate JSON keys, missing sections, wrong types and missing
  policy booleans are contract errors (exit 2), not silently ignored.

`examples/username-migration.json` is the runnable example.

## Decision semantics

For the (optionally scoped) BFS, `OLD_ONLY` is a narrowing (old accepts, new
rejects) and `NEW_ONLY` is a widening (new accepts, old rejects).

| Direction outcome | Policy | Result |
|---|---|---|
| `OLD_ONLY` is `FOUND` | `allow_narrowing: false` | violation `UNEXPECTED_NARROWING` |
| `NEW_ONLY` is `FOUND` | `allow_widening: false` | violation `UNEXPECTED_WIDENING` |
| `FOUND` | corresponding boolean `true` | allowed; no violation |
| `NONE` | either | no change in that direction |
| `UNDECIDED` | either | cannot certify that direction |

`BLOCKED` if there is at least one violation (even if the other direction is
`UNDECIDED`); otherwise `UNDECIDED` if any direction is unresolved; otherwise
`PASS`. A policy violation is proven by a found in-scope witness, so
`BLOCKED` is sound. `UNDECIDED` is never reported as `PASS`.

Exit codes: **0 `PASS`**, **1 `BLOCKED`**, **2 invalid contract or pattern**,
**3 `UNDECIDED`**, **4 internal error**. `--json` prints one object on
success with `decision`, the contract fields, `directions` (same shape as the
main CLI), and `violations`. Invalid contract/pattern with `--json` emits
`{"decision":"INVALID","error":...}`; compile-time resource exhaustion emits
`{"decision":"UNDECIDED","resource":...,"message":...}`. Write errors emit
`{"decision":"INVALID","error":...}` and internal errors emit
`{"decision":"INTERNAL_ERROR","message":...}` when `--json` is present.
Argparse usage errors (missing positional, unknown flag, invalid integer)
remain plain usage text on stderr, as in the main CLI.

## Generated policy-conformance tests

`--emit-test PATH` writes a Python `unittest` module (also runnable under
pytest) atomically. Patterns are compiled with `re.DOTALL`, matching
Witness's byte semantics where `.` also matches newline:

- Every `FOUND` direction contributes one concrete method with the exact
  witness and domain assertion.
- An **allowed** direction asserts the observed allowed difference.
- A **blocked** direction asserts the behaviour the declared policy expects,
  so the generated test fails against the offending new validator until the
  issue is fixed. The example writes one failing narrowing test and one
  passing widening test.
- `NONE`/`UNDECIDED` directions produce no fabricated test. If nothing is
  `FOUND`, the generated class contains only a skip explaining that.

Example:

```bash
python -m witness.contracts examples/username-migration.json --emit-test examples/username_migration_test.py
```

The generated example intentionally fails its narrowing test today while
the contract decision is `BLOCKED` (exit 1). If policy is changed to allow
narrowing, both generated tests pass and the contract exits 0. These are
policy-conformance assertions, not permanent promises that an allowed
difference must never later be removed.

## CLI options

```
python -m witness.contracts CONTRACT [--json] [--emit-test PATH]
    [--max-nfa-states N] [--max-dfa-states N]
    [--max-product-states N] [--max-work-units N]
```

Budget overrides use the same positive integer limits and deterministic
counters as the main CLI. Each found direction gets a fresh replay work
budget, so a longer allowed witness cannot demote a shorter proven violation
to `UNDECIDED`. A budget cap yields `UNDECIDED` (exit 3) unless a proven
violation already makes the decision `BLOCKED` (exit 1). The contract command
is a separate module, so the existing main-CLI argument grammar and global
EQUIVALENT/DIFFERENT contract are unchanged.

## Limits and honesty

- The policy booleans are the developer's declared intent, not an inference.
  The report cannot know whether a change is wanted by itself.
- A scope or domain regex is supplied by the developer; it is only as good as
  the stated requirement. Missing domain means unrestricted bytes.
- Generated tests use Python `re` and `unittest`; they are regression aids,
  not a replacement for reviewing the contract's policy or scope.
- Contracts are JSON; TOML is not parsed in v1.3.0 to preserve the
  zero-dependency Python 3.10 support.
- This does not automatically find validators in a repository, edit source
  code, or install a GitHub App. CI integration is a plain command/exit-code
  contract that any workflow can call.
