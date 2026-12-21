# Limits and non-goals

Witness is intentionally a proof tool for a small, closed language. The
normative contract is [SPEC.md](SPEC.md). This page lists the practical
boundaries and states plainly what a green verdict does not mean.

## Accepted fragment

Accepted:

- all 256 byte values as the alphabet;
- ASCII printable literals and the documented escapes;
- `.` (every byte, including newline), character classes with ranges and
  negation, plain and `(?:...)` groups;
- outer start/end anchors `^`, `\A`, `$`, `\Z` (zero-width because matching is
  already full-match);
- ASCII byte-class shorthands `\d`, `\w`, `\s` and their complements, outside
  or inside a class;
- concatenation, alternation, `*`, `+`, `?`, `{m}`, `{m,}`, `{m,n}`;
- full-match only.

Rejected, never silently redefined:

- anchors anywhere other than the outer start/end (including inside groups);
- word boundaries `\b`, `\B`;
- backreferences and octal escapes;
- lookahead, lookbehind, atomic groups, conditionals, named groups;
- inline flags other than ASCII `(?i)`/`(?s)` scoped forms, and free-spacing/comments;
- Unicode properties/classes and raw non-ASCII pattern characters;
- lazy (`*?`) and possessive (`*+`) quantifiers, stacked quantifiers;
- POSIX bracket forms, intersection, nested classes.

To match a literal byte that is syntax, escape it. To match any byte,
`[^\x00-\xff]` is the empty language; an empty character class is rejected.
A raw `-` in a class is only a range operator; use `\-` for a literal hyphen.

## Resource budgets

| Budget | Default | CLI override |
|---|---:|---|
| pattern length | 4096 characters | not exposed (constant) |
| group nesting | 128 (hard parser safety ceiling) | not exposed (constant) |
| significant repeat-count digits | 6 default; 18 hard ceiling | not exposed (constant) |
| NFA states per pattern | 4096 | `--max-nfa-states` |
| DFA subset states per pattern | 20000 | `--max-dfa-states` |
| Product pairs explored | 20000 | `--max-product-states` |
| Shared NFA-subset work units | 500000 | `--max-work-units` |

These are deterministic work counters, not wall-clock timeouts. For the
global search, reaching any of them returns `UNDECIDED` with exit code 3. No
cap exhaustion can be converted into `EQUIVALENT`. The work-unit counter
charges each NFA state inspected while building a deterministic row plus
each byte-label bit processed in that row, across both patterns, and each
active NFA state inspected during the two membership-replay simulations. It
bounds subset work even when the state counts alone would not. A scoped
search uses a third DFA and triple BFS with its own fresh work budget; its
outcomes do not change the global exit code.

Raising a cap can be useful on a hard instance, but may cost time and memory.
The result is always relative to the stated caps. A proof of equality is a
statement about all words in the alphabet, not a bounded experiment.

Custom `Limits` objects cannot raise two parser safety ceilings: group nesting
stays capped at 128 (Python's finite call stack) and repeat counts at 18
significant decimal digits (to avoid Python's integer-string conversion
limit). Larger requested values are clamped; exceeding the effective ceiling
returns `ResourceLimit`, never a raw `RecursionError` or `ValueError`.

`--printable` and `--within PATTERN` add a scoped search after the global
result. The scope pattern is parsed/compiled with the same limits, and the
triple-state BFS has its own fresh `max_work_units` budget within the same
per-call limits. A scoped `NONE` is a claim only about inputs accepted by the
scope; it does not change a global `DIFFERENT` verdict. Scope outcomes do not
change the exit code.

`--directions` likewise runs its own search with a fresh work budget: pairs
for the global report, triples if a scope is also given. A direction that is
not settled before a product/work/DFA cap is reported `UNDECIDED` with the
resource that stopped it; a direction already found is preserved. Directional
outcomes are additional information and do not change the global exit code.

Migration contracts use one scoped directional search under the same caps.
They return `UNDECIDED` (exit 3) if an unresolved direction could hide a
policy violation, unless another direction already yields a proven `BLOCKED`
decision (exit 1). Contract budget flags override the same `Limits` fields;
the contract's domain is only the supplied regex. Contracts do not discover
validators, patch code, or prove anything about an unstated policy.

## What `EQUIVALENT` means

With the given budgets, every reachable product pair of deterministic subset
states was explored and all 256 byte transitions were considered, with both
automata complete and no resource exception. Within the supported fragment
and implementation, that proves the two patterns denote the same language.

It is **not**:

- a claim about PCRE/Python syntax outside the fragment;
- a claim about substring/search semantics, unsupported flags, captures, or replacement
  behaviour;
- a security review or proof that a validation regex is fit for its domain;
- a machine-checked formal proof in Coq/Lean. It is a tested implementation
  of standard automata constructions, with independent oracles and a
  planted-defect probe.

## What `DIFFERENT` means

The returned bytes are accepted by one compiled pattern and rejected by the
other under the documented semantics. Before display, Witness replays the
bytes through a separate NFA membership simulator on both patterns. This is a
different membership algorithm over the same compiled NFA: it catches
search/path bugs, while Python-`re` differential tests are the independent
check of parser/compiler semantics. The path is minimum-length and
lexicographically smallest among shortest witnesses under ascending byte
order, by breadth-first search. Tests compare this against an independent
Python `re` shortlex oracle on curated, random, and all-byte short cases.

The witness may contain NUL, newline or other control bytes. Plain output uses
Python bytes repr and hex so it is visible and copyable. JSON includes the
exact hex.

## Performance notes

Most small patterns settle in milliseconds. Determinisation is worst-case
exponential in the number of NFA states, so some patterns hit the default
caps. For example, `(a|b)*a[ab]{15}` versus `(a|b)*a[ab]{16}` returns
`UNDECIDED` at the default DFA cap in about a second on the development
machine. `.{0,1024}` versus itself fits the NFA state budget but spends too
many work units, returning `UNDECIDED` after a few seconds; `.{0,256}` versus
itself completes in well under a second. Hitting a cap is expected behaviour
for such patterns, not a crash. There is no wall-clock-dependent verdict.

## Environment

- Python 3.10 or newer is required by the language features used.
- Developed and measured on Python 3.12.9 on Windows; the code uses only
  platform-independent stdlib modules. GitHub Actions passes the documented
  test command for Ubuntu and Windows × Python 3.10, 3.12 and 3.14 on the
  latest code-bearing commit; other platforms are untested.
- No network access, accounts, paid APIs, environment variables or secrets
  are used by Witness.

## Reporting a wrong verdict

If you find a supported pattern pair where Witness returns a wrong
`EQUIVALENT`, a non-minimal witness, or a witness accepted by both/neither,
that is a correctness bug. Record the two patterns, the returned verdict,
the input that disproves it, and the Python version. The contract prioritises
an honest `UNDECIDED` over a wrong binary result.
