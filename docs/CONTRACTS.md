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
  "old": {"pattern": "[a-z]{2,5}", "validator": "examples.username_validator:old_validate"},
  "new": {"pattern": "[a-z]{3,6}", "validator": "examples.username_validator:new_validate"},
  "domain": {"pattern": "[a-z]{2,6}"},
  "policy": {"allow_widening": true, "allow_narrowing": false}
}
```

- `validator.name` is required, non-empty, and printable ASCII; it names the
  report and is sanitised for the generated class name. This also prevents
  source-comment injection and platform encoding failures.
- `old.pattern` and `new.pattern` are required strings in the supported
  fragment. Position matters: old is pattern 1, new is pattern 2.
- `old.validator` and `new.validator` are optional **pairwise** `module:function`
  references to actual Python validator callables. Both must be supplied or
  neither. Each is called with the raw `bytes` witness and must return a real
  `bool`; an exception or non-bool return is a `MISMATCH`. This executes the
  application's old/new validator code on the witnesses instead of trusting
  the regex declarations alone.

With adapters, Witness also runs a bounded **conformance sample**: up to 512
deterministic probes are generated domain-aware (eligible probes filtered
before the cap; structurally valid samples from the parsed old/new/domain
ASTs first, then empty input, single bytes, repeated runs whose length follows
the largest `{m,n}` bound up to a safe cap, mixed strings from range seeds,
and two-byte pairs) and compared with the declared regexes. JSON reports
`positive_probes` accepted by a declared pattern. Any divergence,
exception or non-bool result makes the decision `MISMATCH`; otherwise the
report says `NO_DIVERGENCE_OBSERVED` and the plain output says "not a proof".
If the domain admits none of the generated probes, the report explicitly says
`NO_ELIGIBLE_PROBES` rather than claiming a clean sample. Sampling can refute
a stale declaration (for example equal regexes whose actual functions differ)
but cannot certify arbitrary Python code.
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
`BLOCKED` is sound. `UNDECIDED` is never reported as `PASS`. When validators
are supplied, every FOUND witness is executed against both actual validator
functions: old must return true and new false for `OLD_ONLY`, and the reverse
for `NEW_ONLY`. If either actual result disagrees with its declared pattern,
raises, or returns a non-bool, the decision is **`MISMATCH`** (exit 5),
overriding PASS/BLOCKED/UNDECIDED because the contract description and the
actual implementation disagree on a concrete witness. `NONE`/`UNDECIDED`
directions are not independently proven against the callables.

Exit codes: **0 `PASS`**, **1 `BLOCKED`**, **2 invalid contract or pattern**,
**3 `UNDECIDED`**, **4 internal error**, **5 `MISMATCH` validator execution
disagreement/error**. `--json` prints one object on
success with `decision`, the contract fields, `directions` (same shape as the
main CLI), and `violations`. Invalid contract/pattern with `--json` emits
`{"decision":"INVALID","error":...}`; compile-time resource exhaustion emits
`{"decision":"UNDECIDED","resource":...,"message":...}`. Write errors emit
`{"decision":"INVALID","error":...}` and internal errors emit
`{"decision":"INTERNAL_ERROR","message":...}` when `--json` is present.
Argparse usage errors (missing positional, unknown flag, invalid integer)
remain plain usage text on stderr, as in the main CLI.
**5 `MISMATCH`** covers validator execution disagreement/errors; the JSON
payload records `validators` and per-witness `execution_checks` with
`status` (`VERIFIED`/`MISMATCH`/`ERROR`), expected/actual booleans and detail.

## Generated policy-conformance tests

`--emit-test PATH` writes a Python `unittest` module (also runnable under
pytest) atomically. Patterns are compiled with `re.DOTALL`, matching
Witness's byte semantics where `.` also matches newline:

- Every `FOUND` direction contributes one concrete method with the exact
  witness and domain assertion.
- When `validator` adapters are declared, the generated module imports and
  calls the actual old/new validator functions on the witness and asserts the
  same policy-expected booleans as the regex assertions, using exact
  `assertIs(..., True/False)` so truthy integers are not a false green. It inserts the
  current working directory on `sys.path` before importing, so run it from
  the project root (or install the module normally).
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
EQUIVALENT/DIFFERENT contract are unchanged. The repository's
`examples/username_validator.py` is an importable example application
validator pair; `tools/migration_gate_demo.py` is the CI-gate demonstration
used by the test workflow.

## Limits and honesty

- The policy booleans are the developer's declared intent, not an inference.
  The report cannot know whether a change is wanted by itself.
- A scope or domain regex is supplied by the developer; it is only as good as
  the stated requirement. Missing domain means unrestricted bytes.
- Generated tests use Python `re` and `unittest`; they are regression aids,
  not a replacement for reviewing the contract's policy or scope.
- Contracts are JSON; TOML is not parsed in v1.5.3 to preserve the
  zero-dependency Python 3.10 support.
- This does not automatically find validators in a repository, edit source
  code, or install a GitHub App. CI integration is a plain command/exit-code
  contract that any workflow can call.
- Validator modules are imported and called **in-process and unsandboxed**,
  with no wall-clock timeout or memory isolation. Their stdout/stderr is
  captured during calls/imports, and exceptions (including `SystemExit`) are
  mapped to typed errors, but a malicious/hanging validator can still hang or
  crash the process (e.g. `os._exit`, infinite loop, native crash). Only use
  validators you trust.
