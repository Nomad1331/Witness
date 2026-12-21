# Case study: a validator migration that both narrows and widens

This is a worked example of the kind of change `--directions` and `--within`
are designed to catch. It is illustrative, not a claim about a reported
production incident.

## The migration and the independent product rule

The username rule has always allowed lowercase ASCII names of **2 to 6**
characters (`[a-z]{2,6}`). An earlier validator only enforced 2 to 5. During
a cleanup the validator is changed from:

```text
OLD  [a-z]{2,5}
NEW  [a-z]{3,6}
```

The stated intent was to finally allow 6-character names. The actual edit
does two things:

- **Narrowing (unintended):** 2-character names accepted by both the product
  rule and the old validator are now rejected.
- **Widening (intended):** 6-character names allowed by the product rule are
  now accepted.

The scope `[a-z]{2,6}` comes from the product rule, not from copying the old
regex. That matters: a scope equal to the old pattern would make widening
disappear from the report by definition.

## What Witness reports before scoping

Pass the old pattern first and the new pattern second:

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

The ordinary shortest witness shows only `b'aa'`, the narrowing. The
directional report gives both the shortest rejected input and the shortest
newly accepted input.

## Which changes reach real users?

Restrict the report to the independently defined product domain `[a-z]{2,6}`:

```bash
python -m witness --directions --within "[a-z]{2,6}" "[a-z]{2,5}" "[a-z]{3,6}"
```

Relevant output:

```text
Scope: within '[a-z]{2,6}'
Scoped shortest witness: b'aa' (2 bytes)
Scoped hex: 61 61
Scoped accepted by: pattern 1 only
Scope search: 7 product states, 1,634 byte transitions.
Scoped directions (within '[a-z]{2,6}')
  OLD_ONLY (pattern 1 accepts, pattern 2 rejects): b'aa' (2 bytes)
  NEW_ONLY (pattern 2 accepts, pattern 1 rejects): b'aaaaaa' (6 bytes)
```

Both changes are reachable inside the real domain. The `OLD_ONLY b'aa'`
result is a valid-length username the migration would wrongly reject; the
`NEW_ONLY b'aaaaaa'` result is the intended length-6 capability. A single
global witness would have shown only the unintended regression and hidden
whether the intended widening survived.

## Why both directions matter

Equivalence testing answers "are these the same?" That is important but
undirected: the shortest witness can come entirely from one direction and
hide the other. A migration review needs both:

- `OLD_ONLY` — what did the change accidentally reject?
- `NEW_ONLY` — what did the change accidentally allow?

Per-direction witnesses are minimum-length and lexicographically first
within their direction by the same breadth-first argument used for the global
witness. `--printable` can be combined with the global report when a
human-typable example is useful.

## How to reproduce this page

```bash
python -m witness --directions "[a-z]{2,5}" "[a-z]{3,6}"
python -m witness --directions --within "[a-z]{2,6}" "[a-z]{2,5}" "[a-z]{3,6}"
python -m unittest tests.test_directions -v
```

## From report to CI decision and executable tests

`examples/username-migration.json` encodes the same migration: old
`[a-z]{2,5}`, new `[a-z]{3,6}`, domain `[a-z]{2,6}`, allow widening but not
narrowing.

```bash
python -m witness.contracts examples/username-migration.json --emit-test examples/username_migration_test.py
```

```text
Decision: BLOCKED
Policy: allow_narrowing=false, allow_widening=true
OLD_ONLY: b'aa' (2 bytes) NOT ALLOWED
NEW_ONLY: b'aaaaaa' (6 bytes) allowed
Violation: UNEXPECTED_NARROWING
```

The command exits **1** for CI. The generated `examples/username_migration_test.py`
contains a failing test for the blocked narrowing (policy expects the new
validator to keep accepting `b'aa'`) and a passing test documenting the
allowed widening. Running that file gives one failure on
`test_1_old_only_narrowing`. If the team instead intentionally allows
narrowing, the contract exits 0 and both generated tests pass.

## Honest limits

- The scope regex is supplied by the developer. Witness does not discover a
  web form's or API's actual validation rules or infer which inputs reach
  the validator. A wrong scope gives a precise answer to the wrong question.
- This is a Python-bytes, full-match, closed-fragment analysis. A production
framework regex using word boundaries, mid-pattern anchors, flags, lookaround or
  Unicode must be translated or simplified into the documented fragment;
  that translation must preserve the semantics you care about.
- A report shows the two changes; it does not know intent. A reviewer or
  separate policy must decide whether each direction is wanted. In the
  example, the product rule suggested the widening was intended and the
  narrowing was not.
- If a directional search hits a declared cap, the missing direction is
  reported `UNDECIDED`, not `NONE`.
- This is an illustrative worked example, not user research or a reported
  incident from another project.
