# Witness specification

This document is the normative contract for the supported pattern fragment,
the verdicts, the resource budget, and the command-line behaviour.

## 1. Purpose

Witness compares two regular expressions over the alphabet of all 256 bytes.
It returns one of:

- `EQUIVALENT`: both patterns accept exactly the same set of byte strings.
- `DIFFERENT`: the two languages differ, with a shortest witness (and the
  first-encountered lexicographically smallest witness of that length) plus
  the side that accepts it.
- `UNDECIDED`: the declared deterministic resource budget was exhausted before
  either a proof of equivalence or a witness was found. No equivalence claim
  is made.
- `INVALID` or `UNSUPPORTED`: a pattern is malformed or uses syntax outside
  this fragment. The message names the side and column.

The contract is deliberately closed. A pattern outside the fragment is
rejected even if Python's `re` module would accept it with different or
additional meaning.

## 2. Semantics

- Patterns are ASCII text. Raw pattern characters must be printable ASCII
  (`0x20` through `0x7E`). Arbitrary bytes are written with `\xHH`; the
  common whitespace controls have the escapes listed below.
- Matching is *full-match*: the entire input byte string must be consumed.
  A single outer `^` or `\A` at the very start and `$` or `\Z` at the very end
  are accepted as zero-width anchors; they add no language because full-match
  is implicit. Anchors anywhere else (including inside groups or mid-pattern)
  and word boundaries `\b`/`\B` are `UNSUPPORTED`.
- `.` matches every byte from `0x00` through `0xFF`, including newline. This
  is Python bytes `re.fullmatch(pattern, data, re.DOTALL)` semantics.
- A class with an optional leading `^` matches one byte. Ranges are inclusive
  and compared as unsigned byte values. `[^\x00-\xff]` is the empty language;
  an empty class such as `[]` is invalid.
- Quantifiers are greedy in Python's engine, but greediness cannot change
  whether an existential full match exists. Capturing groups are treated as
  ordinary grouping because no backreferences are allowed.
- For every accepted pattern and every input, the match result is intended
  to equal Python 3.12 bytes `re.fullmatch(pattern.encode(), data, re.DOTALL)`.
  Tests differentially check this on the accepted fragment.
- A DIFFERENT witness is the shortest byte string on which the two languages
  disagree. Among all string witnesses of that minimum length, Witness returns
  the lexicographically smallest one in ascending unsigned byte order.
- With `--printable` or `--within PATTERN`, the global verdict is unchanged
  and a second, scope-restricted witness search is added. It does not change
  what `EQUIVALENT` or `DIFFERENT` means globally.

## 3. Accepted grammar

```text
regex       := outer_start? alternation outer_end?
outer_start := "^" | "\\A"
outer_end   := "$" | "\\Z"
alternation := concatenation ("|" concatenation)*
concatenation := repetition*
repetition  := atom quantifier?
quantifier  := "*" | "+" | "?" | "{" number "}" | "{" number ",}"
             | "{" number "," number "}"
atom        := literal | shorthand | escape | "." | class | group
group       := "(" alternation ")" | "(?:" alternation ")"
shorthand   := "\\d" | "\\D" | "\\w" | "\\W" | "\\s" | "\\S"
```

- An empty concatenation is the empty-string language. Empty alternatives and
  empty groups are therefore accepted (for example `a|` and `()`).
- A repetition applies to exactly one preceding atom. Stacked quantifiers and
  lazy (`*?`) or possessive (`*+`) forms are rejected as `UNSUPPORTED`.
- `number` is a decimal non-negative integer. Leading zeros are accepted.
  The range must satisfy lower <= upper.
- Plain `^` and `$` are anchors only at the outer pattern's start/end. Escaped
  `\^` and `\$` match their literal bytes; a raw anchor elsewhere is rejected
  as `UNSUPPORTED`. An anchor cannot be quantified.
- `outer_start`/`outer_end` are accepted only at the first/last token of the
  complete pattern (`^`/`\A` and `$`/`\Z`); they are not ordinary atoms inside
  groups or a branch that does not span the whole pattern. Each anchor
  contributes the empty string (zero width); full-match still consumes the
  entire input.
- Unescaped `{`, `}`, `]`, `*`, `+`, `?`, `(`, `)`, `|` are syntax. To match
  one literally, escape it. `-` outside a class is an ordinary literal.

### Literals and escapes

Any printable ASCII character that is not syntax is a literal atom. The
following escapes are accepted both outside and inside a class:

| Escape | Byte |
|---|---:|
| `\n` | 0x0A |
| `\r` | 0x0D |
| `\t` | 0x09 |
| `\f` | 0x0C |
| `\v` | 0x0B |
| `\xHH` | exactly two hexadecimal digits, any byte 0x00-0xFF |
| `\` + an ASCII punctuation character | that literal byte |

Byte-class shorthands are accepted both outside and inside a class. Python
bytes regex defines these over ASCII bytes only:

| Shorthand | Byte set |
|---|---|
| `\d` / `\D` | `[0-9]` and its 256-byte complement |
| `\w` / `\W` | `[A-Za-z0-9_]` and its 256-byte complement |
| `\s` / `\S` | `[ \t\n\r\f\v]` and its 256-byte complement |

Outside a class a shorthand is a one-byte `CharSet` atom. Inside a class it
contributes its byte set to the union; it cannot be a range endpoint.

`\.` matches a literal dot. `\x5c` matches a literal backslash. Decoded bytes
never become syntax: `[\x5d]` contains a literal `]` byte, and `a\x2ab`
matches the three bytes `a*b` because the escape is one literal atom, not a
quantifier. Escapes produce literal atoms directly.

Unsupported escapes such as `\b`, `\B`, `\1`, `\u...` and octal forms are
`UNSUPPORTED`. `\A`/`\Z` are accepted only as the outer start/end anchors.

### Character classes

Inside `[...]`:

- A leading `^` negates the class.
- A raw `]` closes the class and must be escaped (`\]`) to be a member.
- A raw `-` is a range operator between two single-byte atoms. To include a
  literal hyphen, escape it (`\-`). A raw hyphen at the start or end is
  invalid, not a literal.
- Raw `[` inside a class is invalid; escape it (`\[`). Raw `^` after the
  first position is an ordinary class literal.
- A range endpoint may be a raw allowed literal or an escape. Ranges may be
  written with any order of raw and escaped endpoints; endpoints must be
  unsigned bytes and lower <= upper.
- An empty raw class (`[]` or `[^]`) is invalid.

### Unsupported syntax

Lookaround, named or atomic groups, conditional groups, inline flags,
comments `(?#...)`, backreferences, POSIX classes, Unicode properties, word
boundaries `\b`/`\B`, non-outer anchors, inline flags other than ASCII
`i`/`s` forms, lazy/possessive quantifiers, octal
escapes, raw non-ASCII bytes, and raw control characters are rejected as
`UNSUPPORTED` or `INVALID` as appropriate. `(?:...)` is supported as a plain
grouping form.

## 4. Resource contract

All budgets count deterministic machine work, never wall-clock time. The
defaults are exported from `witness.limits` and can be overridden per run:

| Budget | Default | What it bounds |
|---|---:|---|
| pattern length | 4096 characters | parser input per pattern |
| group nesting | 128 | parser recursion depth |
| NFA states | 4096 | states built for one compiled pattern |
| DFA subset states | 20000 | distinct deterministic states discovered per compiled pattern |
| product states | 20000 | reachable pairs globally; triples in scoped search |
| work units | 500000 | per search; global uses two DFAs, scoped uses three |
| decimal repeat count | 6 significant digits | accepted before resource refusal |

Crossing a parse-related limit (pattern too long, excessive nesting or a
repeat count above the decimal cap) is an `UNDECIDED` resource result, not an
`INVALID` pattern. For the global search, crossing an NFA, DFA, product or
work-unit budget is also `UNDECIDED`. The work-unit counter for that search
charges each NFA state inspected while building a deterministic transition
row plus each byte-label bit processed in that row, across the two patterns,
and each active NFA state inspected in the two membership-replay simulations
of a candidate witness. A `Limits` value below 1 for a DFA, product or work
budget is refused as that same resource result rather than accepted. Scoped
search adds its own DFA and triple BFS under the same per-search defaults;
its outcomes and budgets are specified in §7 and cannot change the global
verdict or exit code.

Two parser safety ceilings remain fixed even if a custom `Limits` object asks
for more: group nesting is capped at 128 (Python's finite call stack) and a
repeat count is capped at 18 significant decimal digits (to avoid Python's
integer-string conversion ceiling). Larger `Limits` values are clamped to
these ceilings; exceeding them yields `ResourceLimit`, never a
`RecursionError` or `ValueError`.

`EQUIVALENT` is returned only after every reachable product pair has been
explored and every one of its 256 byte transitions has been examined without
a state or work budget exception. `DIFFERENT` is returned only after the
witness is replayed through a separate non-deterministic membership simulator
for both compiled patterns. That simulator is a different membership
algorithm over the same compiled NFA; agreement of the parser/compiler with
Python bytes `re` for the accepted fragment is checked separately in tests.
A budget exception can never be converted into an equivalence verdict.

## 5. Algorithm and proof boundary

1. Parse each pattern with a recursive-descent parser into a small AST.
2. Compile each AST with Thompson's construction into an epsilon-NFA. State
   labels on transitions are 256-bit byte sets.
3. Starting at the epsilon closure of the NFA start state, lazily construct
   deterministic subset states. A subset is accepting when it contains the
   NFA accept state.
4. Run breadth-first search over pairs `(p, q)` of deterministic states.
   Initial acceptance is checked first (the empty string witness). For each
   pair, bytes 0x00..0xFF are examined in ascending order. If exactly one
   successor is accepting, its path from the start is a shortest witness.
   If both accept or neither accepts, the pair is enqueued if unseen.
5. If the queue empties without a differing acceptance, the languages are
   equal by induction over all words. If any declared state, work or parse
   budget is about to be exceeded, the search stops with `UNDECIDED`.

Because transitions are examined in byte order and BFS explores pairs in
non-decreasing distance, the first differing acceptance found has minimum
length and, among those, is the lexicographically smallest byte string.

## 6. Command-line interface

From the repository root:

```text
python -m witness PATTERN1 PATTERN2 [options]
```

Options:

| Option | Meaning |
|---|---|
| `--json` | Emit one machine-readable JSON result to stdout |
| `--directions` | Also report shortest `OLD_ONLY` and `NEW_ONLY` witnesses (pattern 1 = old, pattern 2 = new) |
| `--printable` | Also search for the shortest distinguishing witness over printable ASCII 0x20-0x7E |
| `--within PATTERN` | Also search for the shortest distinguishing witness accepted by this scope regex |
| `--max-nfa-states N` | Override the per-pattern NFA state budget |
| `--max-dfa-states N` | Override the per-pattern deterministic state budget |
| `--max-product-states N` | Override the joint product-state budget |
| `--max-work-units N` | Override the shared deterministic NFA-subset work budget |
| `--version` | Print the package version |
| `--help` | Show usage and the short grammar summary |

Exit status:

| Code | Meaning |
|---:|---|
| 0 | `EQUIVALENT` |
| 1 | `DIFFERENT` |
| 2 | `INVALID` or `UNSUPPORTED`; also CLI usage errors (plain argparse usage) |
| 3 | `UNDECIDED` (resource budget) |
| 4 | Internal invariant failure (never a normal verdict) |

Plain output prints the verdict, a human-readable witness (`b'...'` bytes
escaping) and its hex form when different, the accepting side, and a compact
state/transition count. JSON output always uses the same top-level field
names so scripts can consume verdicts without parsing prose.

Options may appear before or after the two positional patterns. A positional
token that starts with `-` is treated as a pattern unless it exactly matches
a supported option name or option assignment. Patterns that are an option
name or assignment (`--json`, `--directions`, `--help`, `--version`,
`--printable`, `--within`, `--within=PATTERN`, `--max-*`, `--max-*=VALUE`)
must follow an explicit `--` terminator. `--json` is guaranteed for
pattern/result paths; an argparse usage error (for example a non-positive
budget value) or `--help`/`--version` still prints plain usage and exits 0/2.

## 7. Scoped witness mode

`--printable` and `--within PATTERN` are mutually exclusive. Both are
additional answers: the global `status`, `witness`, `accepted_by` and `stats`
are exactly as without a scope. When the global result is `EQUIVALENT`, no
scope search is needed (the scoped result is trivially the same equivalence).

For `DIFFERENT`, Witness runs a breadth-first search over triples of
deterministic states `(pattern1, pattern2, scope)`. A triple is a goal when
the scope state is accepting and exactly one pattern state is accepting.
Edges are bytes 0x00..0xFF in ascending order, so the first goal gives the
shortest and lexicographically smallest witness accepted by the scope.
`--printable` is the built-in scope pattern `[\x20-\x7e]*`.

The scope pattern uses the same supported fragment and gets its own parser,
NFA, DFA and resource checks. The triple-BFS uses `max_product_states` on
triples and a fresh shared `max_work_units` budget for that search. A found
scope witness is replayed with the separate NFA membership simulator for all
three patterns; failure raises `InternalInvariantError`.

Scope outcomes:

- `FOUND`: a scoped witness is included in plain output and under JSON
  `scope.witness` (repr, hex, length, accepted_by).
- `NONE`: the reachable scoped product was exhausted without any difference.
  No scope-accepted input distinguishes the patterns. This is not a global
  equivalence claim when the global result is `DIFFERENT`.
- `UNDECIDED`: a scope budget was hit before either result. No scope claim.

Scope search outcomes do not change the process exit code, which reflects
the global result (0 EQUIVALENT, 1 DIFFERENT, 3 global UNDECIDED). An invalid
scope pattern exits 2 and errors name the `scope` side. An argparse usage
error (for example combining `--printable` with `--within`) remains plain
usage and exit 2.

## 8. Directional migration report

`--directions` adds a report of both directions of a language change. Pattern
1 is the old validator and pattern 2 is the new validator in this convention.
It adds information; it does not change the global verdict or exit code.

For each direction, the first witness discovered by BFS in byte-ascending
order is the shortest and lexicographically smallest witness for that
direction:

- `OLD_ONLY` / JSON `directions.first_only`: accepted by pattern 1 and
  rejected by pattern 2 (accidental narrowing when pattern 1 is old).
- `NEW_ONLY` / JSON `directions.second_only`: accepted by pattern 2 and
  rejected by pattern 1 (accidental widening when pattern 2 is new).

Each direction is independently `FOUND`, `NONE`, or `UNDECIDED` with a
resource name. A single BFS over pair states (or triple states with a scope)
continues until both directions are found or the queue/budget ends. If a
budget ends the search after one direction was found, that found direction is
still reported and the other is `UNDECIDED`, never silently `NONE`. If the
global result is `EQUIVALENT`, both directions are `NONE` without another
search. A global `UNDECIDED` exits 3 before a directional report is made.

With `--within PATTERN` or `--printable`, the global directions are always
reported unrestricted, and `scope.directions` / `Scoped directions` gives the
same two outcomes restricted to scope-accepted inputs. The ordinary `scope`
witness is then the shortest/lexicographically first of the two found scoped
direction witnesses. Scope parsing and budget errors follow §7 and cannot
change the global exit code. Directional BFS uses its own fresh work budget
and `max_product_states` over its pairs or triples; its detailed statistics
are in JSON `directions.product_states` and `directions.transitions_checked`
(and `scope.directions.*` for scope).

When the global result is `EQUIVALENT`, no scope directional search is run:
both top-level directions are `NONE`, and a requested `scope` object contains
only `kind`, `pattern`, and `status: "EQUIVALENT"` (no separate
`scope.directions`). Global equivalence implies no difference in any scope.
If one directional outcome reaches `UNDECIDED` before the other, the CLI does
not derive the ordinary scoped witness from that incomplete directional
report; it runs the independent scoped search so a displayed "Scoped
shortest witness" cannot be shortened by the unresolved direction.

JSON adds top-level `directions` when the flag is present:

```json
{
  "directions": {
    "first_only": {"status": "FOUND", "witness": {"repr": "b'aa'", "hex": "6161", "length": 2}},
    "second_only": {"status": "FOUND", "witness": {"repr": "b'aaaaaa'", "hex": "616161616161", "length": 6}},
    "product_states": 7,
    "transitions_checked": 1634
  }
}
```

`NONE` outcomes have no witness fields; `UNDECIDED` outcomes include
`resource`. Plain output uses the labels `OLD_ONLY (pattern 1 accepts,
pattern 2 rejects)` and `NEW_ONLY (pattern 2 accepts, pattern 1 rejects)`.
The flag is mutually exclusive with nothing; it composes with `--json`,
`--within` and `--printable`.

## 9. Migration contracts

`python -m witness.contracts CONTRACT.json` is a separate module; it does not
change the argument grammar or output of the main CLI. The contract schema and
generated-test behaviour are normative in
[`CONTRACTS.md`](CONTRACTS.md). In summary:

- compile `old.pattern` as pattern 1, `new.pattern` as pattern 2, and the
  optional `domain.pattern` as a scope;
- run `find_directional_witnesses` once against that scoped pair;
- `BLOCKED` if a `FOUND` direction is disallowed by the explicit policy
  (`OLD_ONLY` needs `allow_narrowing`; `NEW_ONLY` needs `allow_widening`);
  otherwise `UNDECIDED` if either direction is unresolved; otherwise `PASS`;
- exit 0 `PASS`, 1 `BLOCKED`, 2 invalid contract/pattern, 3 `UNDECIDED`,
  4 internal error; a proven violation takes precedence over an unresolved
  other direction;
- `--emit-test PATH` writes a `unittest` module whose FOUND-direction tests
  assert the allowed observed difference, or the policy-expected behaviour
  for a blocked direction (which therefore fails against the current new
  validator until fixed).

Both policy booleans are required JSON booleans; unknown keys and wrong types
are contract errors. A missing domain means all byte strings. The contract
layer does not discover real application constraints, edit source code, or
infer intent.

## 10. Out of scope

- Perl/Python regex extensions: word boundaries, non-outer anchors,
  backreferences, lookaround, possessive/lazy quantifiers, flags, comments,
  Unicode classes.
- Substring or multiline search semantics; only full-match is defined.
- Approximate equivalence. `UNDECIDED` is a refusal, not a soft yes.
- Regular expressions over Unicode code points or user-visible characters.
- Performance racing. Witness is a proof tool; its caps trade completeness on
  pathological patterns for a deterministic, honest answer.

## 11. Change control

This file is the source of truth for the product contract. A behaviour change
updates this specification and the tests that pin it.
