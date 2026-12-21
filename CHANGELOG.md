# Changelog

Product release notes for **Witness**, a migration safety report for regex
validators. Versions are tagged in this repository; the current package
version is recorded in `pyproject.toml` and `witness/__init__.py`.

For the exact verification record behind each release (measured runs,
mutation results, CI and clean-clone checks), see
[`docs/VERIFICATION.md`](docs/VERIFICATION.md) and
[`docs/CLAIMS.md`](docs/CLAIMS.md).

## [1.7.1] — 2026-12-21

### Fixed

- Documentation synced to shipped v1.7.0 behaviour: inline `(?i)`/`(?s)` flags,
  `--from-python`, subprocess-isolated validators with a 2.0s hard timeout, and
  the honest recorded mutation baseline. Documentation/version patch only.

## [1.7.0] — 2026-12-21

### Added

- Read-only Python AST extractor and CLI `--from-python OLD:FUNC NEW:FUNC`, with contract policy flags and typed errors.
- Inline ASCII `(?i)` and `(?s)` flags, including scoped groups, with differential and known-bad-red tests.
- Subprocess-isolated validator adapters with clean environment and default 2.0s hard timeout (`--validator-timeout`).
- Optional full fuzz via `WITNESS_FULL_FUZZ=1` with a fast deterministic default slice.
- 39-second demo video and README hero links.

### Verification note

Full default suite on the integrated tree: 191 tests, OK (204.235s). The mutation
probe definitions remain the 36 verified on v1.6.2; the full loop was not rerun
for this release and no new kill total is claimed.

## [1.6.3] — 2026-12-21

### Fixed

- Normative grammar now derives outer anchors explicitly (`regex := outer_start?
  alternation outer_end?`), removing the last grammar/prose mismatch.
- Claims ledger now points to sections that actually exist in README.
- No runtime or test behaviour changed; this is a documentation patch only.

## [1.6.2] — 2026-12-21

### Added

- Differential generators now emit byte-class shorthands and top-level
  anchors, with fixed-seed oracle checks against Python bytes `re.fullmatch`.
- Nine new mutation probes cover digit/word/space masks, negated and class
  shorthands, zero-width anchors, mid-pattern anchor rejection and the
  raised-limit conformance path. The final recorded probe is **36/36 killed**.
- A root `docs/index.html` redirects the GitHub Pages landing URL to the live
  playground with a clear fallback link.
- Concise invariant comments explain product-BFS ordering, independent replay,
  deterministic work budgets, conformance limits and policy semantics.

### Changed

- The raised-limit conformance regression now pins the exact outcome:
  `PASS`, 512 probes, zero divergences for the `a{5000}` validator fixture.
- README/CLAIMS/VERIFICATION counts and mutation evidence are synchronized to
  the new totals; no runtime behaviour changed in this polish release.

## [1.6.1] — 2026-12-21

### Fixed

- Contract conformance now passes the caller's per-pattern `Limits` to every NFA
  compile (declared old/new/domain and probe-domain filtering). A contract whose
  patterns need a raised `--max-nfa-states` no longer fails conformance with the
  default 4096-state budget after the main analysis accepted the override.
- Added a regression in the existing contract test for a raised-limit
  contract; the release notes and grammar now describe anchors, shorthands and
  the bounded class syntax exactly.

## [1.6.0] — 2026-12-21

### Added

- **Real-world byte-regex syntax.** ASCII byte-class shorthands `\d`, `\w`, `\s`
  and their complements are accepted outside and inside character classes,
  with Python bytes-regex semantics. A single outer `^`/`\A` start anchor or
  `$`/`\Z` end anchor is accepted as zero-width; anchors elsewhere and word
  boundaries remain typed `UNSUPPORTED` errors. Parser and membership tests compare the expanded fragment with Python bytes re.
- **Reusable GitHub Action** (`action.yml`) plus an example pull-request
  workflow: a consumer can gate a validator migration with a checked-in
  Witness contract.
- **Browser playground** under `docs/playground/` using Pyodide; runs the
  standard-library package entirely client-side with no backend.

### Changed

- Contract conformance probe filtering and expected membership now use
  Witness's own byte-NFA simulation instead of Python `re`. The checker is
  therefore not exposed to Python backtracking on hostile probes and shares
  the exact semantics of the formal engine.
- The claims checker's documented metrics remain 141 tests / 27 recorded
  mutants; the added parser and checker coverage is integrated into the
  existing default test suite.

## [1.5.4] — 2026-12-21

### Changed

- Expanded the bounded validator-conformance probe set with one-at-a-time
  single-character substitutions from canonical accepted samples. In the
  pinned external MAC case all 22 hexadecimal digits and letters now occur in
  positive probes (512 probes total, 332 accepted by the declared pattern).
- Added a selective per-symbol drift regression: a validator identical to the
  old one except for rejecting `C` is caught as `MISMATCH`.
- Raised the mutation-probe per-run timeout to avoid counting a slow but valid
  kill as a timeout; final recorded run is 27/27 mutants killed.

## [1.5.3] — 2026-12-21

### Changed

- Made character-class sampling diverse across the accepted byte range
  (boundary and interior representatives, including uppercase and lowercase
  hex letters) instead of taking only the first ascending bytes.
- Prioritised one representative per repetition count before combinatorial
  expansion, so mixed strings such as `abcd` are sampled for `{2,6}`.
- Added a class-wide hex-letter-rejecting MAC drift regression.

## [1.5.2] — 2026-12-21

### Added

- AST-derived semantic conformance probes generated from the real parser
  (`CharSet`, `Concat`, `Alternation`, `Repeat`) alongside boundary probes.
- `positive_probes` JSON reporting and an explicit `NO_ELIGIBLE_PROBES`
  status when the declared domain admits none of the generated probes.

### Fixed

- Domain-aware probe selection now filters eligible probes before applying
  the 512-probe cap.
- Quantifier-aware probe lengths and mixed-string probes catch selective
  drift such as a validator that rejects only `abc` or `abcd`.
- Reconciled documentation counts and the machine-facing test inventory.

## [1.5.1] — 2026-12-20

### Added

- Pinned external case study: the real MIT-licensed
  `python-validators/validators` `mac_address()` change from parent
  `54404420a226c2a3c1603b81cb9958ef197b52a7` to fix
  `402b3517eb09be188df13e5c57ea4d1400b7cc20` (mixed separators rejected).
  The vendored upstream files are hash-verified; `reproduce.py` runs the
  actual old/new callables and checks allowed (`PASS`), disallowed
  (`BLOCKED`) and drifted (`MISMATCH`) policy outcomes. CI runs the
  reproduction.
- Domain-aware conformance probe generation and explicit zero-eligible
  reporting.

## [1.5.0] — 2026-12-20

### Added

- Bounded validator-conformance sampling for contracts with validator
  adapters (512 deterministic probes; domain-filtered; any divergence,
  exception or non-boolean result gives `MISMATCH`; a clean sample is
  explicitly reported as "no divergence observed", not a proof).
- `conformance` JSON object and plain-output summary.

### Fixed

- Validator stdout/stderr is captured during imports and calls.
- Unprintable exception messages, failing `__str__`, and attribute-traversal
  traps are contained.
- Windows plain output is encoding-safe for non-ASCII error details and paths.
- Generated validator tests wrap import-time exceptions (including
  `SystemExit(0)`) as nonzero failures and use exact boolean assertions.
- Each found direction receives an independent replay work budget, so a
  proven policy violation is not demoted to `UNDECIDED`.

## [1.4.0] — 2026-12-20

### Added

- Optional `old.validator` / `new.validator` callables: every `FOUND`
  witness is executed against the actual Python bytes validators; contract
  decisions gain `MISMATCH` (exit 5) on disagreement, exceptions or
  non-boolean returns.
- Generated `unittest` modules import and call the actual validator
  functions and use policy-aware assertions.
- `examples/username_validator.py`, validation gate demo and a CI step that
  demonstrates `BLOCKED` exit 1 and an allowed `PASS` exit 0.

### Fixed

- `SystemExit` containment for validator imports/calls and strict boolean
  return checking.

## [1.3.1] — 2026-12-20

### Fixed

- Adversarial JSON contracts no longer escape error handling: CPython
  `ValueError` (huge integers) and `RecursionError` (deep nesting) become
  typed `ContractError` exit 2; JSON mode emits JSON for invalid input and
  resource refusals.
- Generated test files are written atomically; duplicate JSON keys are
  rejected; validator names are restricted to printable ASCII.

## [1.3.0] — 2026-12-20

### Added

- Migration contracts: `python -m witness.contracts CONTRACT.json` evaluates
  old/new patterns, an optional input domain and explicit
  `allow_narrowing`/`allow_widening` policy.
- `PASS` (0), `BLOCKED` (1), `UNDECIDED` (3) and `MISMATCH` (5) decisions
  with `--json` reporting and validator budget overrides.
- Policy-aware generated `unittest` conformance modules.
- `docs/CONTRACTS.md`, `docs/CASE_STUDY.md`, `docs/RELATED_WORK.md` and
  username migration examples.

## [1.2.0] — 2026-12-20

### Added

- `--directions`: shortest `OLD_ONLY` and `NEW_ONLY` witnesses independently,
  composable with `--within`/`--printable`.
- Directional JSON (`directions`, `scope.directions`) and plain migration
  report; partial outcomes preserve a found direction while the other is
  `UNDECIDED`.
- Range-boundary case study, honest related-work comparison and README
  repositioned around validator migration safety.
- Stronger claims-checker self-tests, including stale 71-test/14-mutant
  values and mixed current/stale paragraphs.
- Updated demo GIF with a directional migration case.

### Fixed

- A scoped witness is never synthesised from an incomplete directional
  report when one direction's replay is `UNDECIDED`; the independent scope
  search is used instead.

## [1.1.0] — 2026-12-20

### Added

- `--within PATTERN` and `--printable` scoped shortest-witness reports over
  a triple product `(old DFA, new DFA, scope DFA)` with separate budgets.
- Scope outcomes `FOUND`, `NONE`, `UNDECIDED`; global verdict/exit code and
  witness remain unchanged.

### Fixed

- Scope compilation/budget errors cannot change the global result or exit
  code; a syntax-invalid scope is still rejected as input error.
- Added scope NFA/DFA budget, empty scope and scope-replay regressions and a
  planted scope-acceptance mutant.

## [1.0.1] — 2026-12-19

### Fixed

- 0xFF DFA transition and witness-replay work-accounting coverage.
- Parser safety ceilings for extreme custom limits (depth 128, repeat-digit
  clamp); typed resource refusals instead of Python recursion/value errors.
- Mutation baseline pinned to the README count; claims consistency checker
  with stale-number self-test added.

## [1.0.0] — 2026-12-19

### Added

- First release: dependency-free Python command-line equivalence checker for
  a closed Python-bytes regex fragment.
- `EQUIVALENT` / `DIFFERENT` verdicts with shortest and lexicographically
  smallest witness, or honest `UNDECIDED` at deterministic NFA/DFA/product/
  work caps.
- Membership replay validation, Python-`re` differential oracles,
  randomized/fuzz tests, CLI subprocess contract and guided demo.

[1.6.4]: https://github.com/Nomad1331/witness/releases/tag/v1.6.4
[1.6.3]: https://github.com/Nomad1331/witness/releases/tag/v1.6.3
[1.6.2]: https://github.com/Nomad1331/witness/releases/tag/v1.6.2
[1.6.1]: https://github.com/Nomad1331/witness/releases/tag/v1.6.1
[1.6.0]: https://github.com/Nomad1331/witness/releases/tag/v1.6.0
[1.5.4]: https://github.com/Nomad1331/witness/releases/tag/v1.5.4
[1.5.3]: https://github.com/Nomad1331/witness/releases/tag/v1.5.3
[1.5.2]: https://github.com/Nomad1331/witness/releases/tag/v1.5.2
[1.5.1]: https://github.com/Nomad1331/witness/releases/tag/v1.5.1
[1.5.0]: https://github.com/Nomad1331/witness/releases/tag/v1.5.0
[1.4.0]: https://github.com/Nomad1331/witness/releases/tag/v1.4.0
[1.3.1]: https://github.com/Nomad1331/witness/releases/tag/v1.3.1
[1.3.0]: https://github.com/Nomad1331/witness/releases/tag/v1.3.0
[1.2.0]: https://github.com/Nomad1331/witness/releases/tag/v1.2.0
[1.1.0]: https://github.com/Nomad1331/witness/releases/tag/v1.1.0
[1.0.1]: https://github.com/Nomad1331/witness/releases/tag/v1.0.1
[1.0.0]: https://github.com/Nomad1331/witness/releases/tag/v1.0.0
