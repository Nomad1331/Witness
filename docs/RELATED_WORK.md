# Related tools and honest positioning

Regex equivalence and shortest distinguishing witnesses are established
ideas. Witness does not claim to invent them. This page records what the
project is and is not, relative to tools checked during the final reviews
(December 2026). Scope of that check: the linked documentation and the
source surfaces named there; absence of a feature from those surfaces is
not proof that no implementation offers it.

| Tool | What it already does | How Witness differs / limits |
|---|---|---|
| [Replicant](https://github.com/nextonesfaster/replicant) | Exact regex equivalence, shortest counterexamples, readable tie-breaking, and `--relation` examples including shortest `left_minus_right` and `right_minus_left` differences | Replicant already covers both-direction shortest reports. Witness is a Python-stdlib CLI over raw bytes with deterministic state/work caps and exit codes; adds a `--within`/`--printable` scoped shortest-report composition. No exposed scope-regex-restricted shortest-difference option was found in the inspected surfaces |
| [Rexact](https://github.com/aniket-3001/rexact) | Checked proofs/counterexamples, dialect/alphabet modes, ReDoS analysis, repository review; its README advertises classifying changes as widened/narrowed with examples | Witness does not offer ReDoS or proof certificates; direction reporting is prior art here too. Witness's difference is the small auditable byte-fragment CLI plus scoped reports |
| [greenery](https://github.com/qntm/greenery) | Python regex/FSM manipulation; intersection/composition; can enumerate strings | A library workflow can compose `(A xor B) & scope`; Witness wraps the common migration question in a deterministic CLI with explicit budgets. Greenery is richer for general automata manipulation |
| [FAdo](https://www.dcc.fc.up.pt/~rvr/FAdoDoc/notebooks/FAdoTutorial.html) | Automata toolkit including comparison and witness routines | Research/library-oriented; Witness is a small zero-dependency CLI with fixed byte fragment and honest refusal exits |
| [PHPRegex Automata](https://packagist.org/packages/php-regex/regex-automata) | Equivalence, intersection, subset checks with shortest witnesses in the PHP/PCRE world | Witness targets Python bytes and a closed fragment; PHPRegex covers PCRE2 and more syntax |

## What Witness packages differently (not new theory)

- **Scope-restricted shortest witnesses in a CLI:** `--within PATTERN` (and
  `--printable`) asks whether a difference survives inside a supplied
  input-domain regex, using a triple-state BFS and separate scope budgets.
  A library user can already compose `(A xor B) & scope` with greenery; no
  exposed scope-regex option was found in the inspected competing CLIs, but
  absence from inspected docs is not proof of universal absence.
- **Two-direction report composed with scope:** `--directions` reports both
  `OLD_ONLY` and `NEW_ONLY` shortest witnesses. Replicant `--relation` and
  Rexact's widened/narrowed review are prior art for two-direction reporting;
  Witness adds the `--within` composition in the same small CLI.
- **Deterministic refusal and evidence:** no wall-clock timeout; declared
  counters force `UNDECIDED`; exit codes 0/1/2/3/4 are documented and tested;
  claims are tied to tests and recorded runs.

No feature-level uniqueness is claimed. The defensible case is a useful,
auditable, dependency-free Python CLI that packages these reports together.

## What is not claimed

- A new automata algorithm or a first-of-its-kind product.
- That `--directions` or bidirectional migration reporting is novel:
  Replicant and Rexact already provide both-direction information, and a
  library can compose intersection with a scope. `--within` is a modest
  usability differentiator, not a new theory.
- Support for anchors, shorthand classes, flags, lookaround, backreferences
  or Unicode syntax; those are explicitly rejected.
- That Witness semantics equal JavaScript, .NET, Java or PCRE engines. The
  reference is Python 3.12 bytes `re.fullmatch(..., re.DOTALL)` for the
  accepted fragment.
- That a scope regex is the application's real constraint. The developer
  supplies and is responsible for that domain.
