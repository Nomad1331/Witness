# Case study: a validator migration that both narrows and widens

This is a worked example of the kind of change `--directions` and `--within`
are designed to catch. It is an illustrative range-boundary migration, not a
claim about a specific production incident.

## The migration

A username field accepts lowercase ASCII words of length 2 to 5. The
validator is changed from:

```text
OLD  [a-z]{2,5}
NEW  [a-z]{3,6}
```

The developer intends to raise the maximum length to 6. The actual change
does two things:

- **Narrowing:** length-2 usernames accepted before are now rejected.
- **Widening:** length-6 usernames rejected before are now accepted.

## What Witness reports

Run the old pattern first and the new pattern second:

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

The ordinary shortest witness shows only `b'aa'` (the narrowing). The
directional report gives both the shortest accidentally rejected input and
the shortest accidentally accepted input.

## Does the widening matter for this field?

The field's upstream contract allows only lengths 2 to 5. That domain is
`[a-z]{2,5}`. Restrict the report to it:

```bash
python -m witness --directions --within "[a-z]{2,5}" "[a-z]{2,5}" "[a-z]{3,6}"
```

Relevant output:

```text
Scoped directions (within '[a-z]{2,5}')
  OLD_ONLY (pattern 1 accepts, pattern 2 rejects): b'aa' (2 bytes)
  NEW_ONLY (pattern 2 accepts, pattern 1 rejects): NONE
```

The narrowing is reachable by real inputs and needs a fix. The widening
exists globally (`b'aaaaaa'`) but is unreachable through this field's domain,
so it is not a live regression here. The global directions remain visible in
the report; `--within` only adds the scoped answer.

## Why both directions matter

Equivalence testing answers "are these the same?" That is important but
undirected: the shortest witness can be entirely from the less important
direction and hide the other. A migration review needs both:

- `OLD_ONLY` — what did the change accidentally reject?
- `NEW_ONLY` — what did the change accidentally allow?

The per-direction witnesses are minimum-length and lexicographically first
within their direction by the same breadth-first argument used for the global
witness. `--printable` can be combined with the global report when a
human-typable example is useful.

## How to reproduce this page

```bash
python -m witness --directions "[a-z]{2,5}" "[a-z]{3,6}"
python -m witness --directions --within "[a-z]{2,5}" "[a-z]{2,5}" "[a-z]{3,6}"
python -m unittest tests.test_directions -v
```

## Honest limits

- The scope regex is supplied by the developer. Witness does not discover a
  web form's or API's actual validation rules or infer which inputs reach the
  validator.
- This is a Python-bytes, full-match, closed-fragment analysis. A production
  framework regex using anchors, shorthand classes, flags, lookaround or
  Unicode must be translated or simplified into the documented fragment;
  that translation must preserve the semantics you care about.
- If a directional search hits a declared cap, the missing direction is
  reported `UNDECIDED`, not `NONE`.
- This is an illustrative worked example, not user research or a reported
  incident from another project.

