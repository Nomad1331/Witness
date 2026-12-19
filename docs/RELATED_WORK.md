# Related tools and honest positioning

Regex equivalence and shortest distinguishing witnesses are established
ideas. Witness does not claim to invent them. This page records what the
project is and is not, relative to tools checked during the final reviews
(December 2026). Scope of that check: the linked documentation and the
source surfaces named there; absence of a feature from those surfaces is
not proof that no implementation offers it.

| Tool | What it already does | How Witness differs / limits |
|---|---|---|
| [Replicant](https://github.com/nextonesfaster/replicant) | Exact regex equivalence, shortest counterexamples, readable tie-breaking among equal-length witnesses, and relation queries with examples for each region | Witness is a Python-stdlib CLI over raw bytes with deterministic state/work caps and exit codes; adds `--within`/`--printable` scoped shortest reports. Replicant has richer output and readable ordering; no exposed scope-regex-restricted shortest-difference option was found in the inspected surfaces |
| [Rexact](https://github.com/aniket-3001/rexact) | Checked proofs/counterexamples, dialect and alphabet modes, ReDoS analysis, repository review | Witness does not offer ReDoS or proof certificates; its niche is byte-level scope/domain reports and an auditable small implementation |
| [greenery](https://github.com/qntm/greenery) | Python regex/FSM manipulation; intersection/composition; can enumerate strings | A library workflow can compose `(A xor B) & scope`; Witness wraps the common migration question in a deterministic CLI with explicit budgets. Greenery is richer for general automata manipulation |
| [FAdo](https://www.dcc.fc.up.pt/~rvr/FAdoDoc/notebooks/FAdoTutorial.html) | Automata toolkit including comparison and witness routines | Research/library-oriented; Witness is a small zero-dependency CLI with fixed byte fragment and honest refusal exits |
| [PHPRegex Automata](https://packagist.org/packages/php-regex/regex-automata) | Equivalence, intersection, subset checks with shortest witnesses in the PHP/PCRE world | Witness targets Python bytes and a closed fragment; PHPRegex covers PCRE2 and more syntax |

## What is genuinely different here

- **Scoped witnesses:** `--within PATTERN` (and its `--printable` shorthand)
  asks whether a difference survives inside a supplied input-domain regex,
  using a triple-state BFS and separate scope budgets.
- **Two-direction migration report:** `--directions` reports both `OLD_ONLY`
  and `NEW_ONLY` shortest witnesses. Two-sided relation examples exist in
  prior tools (Replicant, PHPRegex), so this is not claimed as new theory; in
  Witness it composes with the scope report.
- **Deterministic refusal and evidence:** no wall-clock timeout; declared
  counters force `UNDECIDED`; exit codes 0/1/2/3/4 are documented and tested;
  claims are tied to tests and recorded runs.

## What is not claimed

- A new automata algorithm or a first-of-its-kind product.
- Support for anchors, shorthand classes, flags, lookaround, backreferences
  or Unicode syntax; those are explicitly rejected.
- That Witness semantics equal JavaScript, .NET, Java or PCRE engines. The
  reference is Python 3.12 bytes `re.fullmatch(..., re.DOTALL)` for the
  accepted fragment.
- That a scope regex is the application's real constraint. The developer
  supplies and is responsible for that domain.

