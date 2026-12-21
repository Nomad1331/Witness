# Witness browser playground

A static, no-backend page for comparing an old and a new regex with the real
Witness engine. Open `index.html` through any static web server (GitHub Pages
works as-is).

## Use

1. Enter the old and new patterns (full-match byte regexes in Witness's
   supported fragment).
2. Optionally turn on **Both directions** (`--directions`), **Printable only**
   (`--printable`), or a **Scope** pattern (`--within PATTERN`). Printable and
   `--within` are mutually exclusive, matching the CLI. An empty scope means
   no scoped search.
3. Press **Compare** (or Ctrl/Cmd+Enter). Example chips load and run in one
   click; **Printable example** demonstrates scoped witnesses.

The report shows the CLI's JSON result rendered as a readable report: status
(`EQUIVALENT`, `DIFFERENT`, `UNDECIDED`, `INVALID`/`UNSUPPORTED`), the shortest
witness and hex, both directional witnesses, the global and scoped search
ledgers, and a copyable equivalent CLI command. The raw pretty-printed
`witness --json` output is in the expandable **CLI JSON output** panel.

## How it works

- `tools/build_playground.py` reads every `witness/*.py` module plus
  `_runner.py` and embeds them in `_template.html`, producing the committed
  `index.html`. The page has no runtime dependency on GitHub or a source CDN.
- At runtime the page starts a Web Worker, loads **Pyodide v0.27.7** from the
  pinned URL `https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js`, mounts
  the embedded modules in Pyodide's virtual filesystem, and imports `witness`.
  No subprocess is spawned. The worker calls the embedded
  `witness.cli.main([...])` function in-process with stdout/stderr redirected
  and `--json`; the CLI is the package's thin wrapper around
  `compile_pattern`, `compare_compiled`, `find_directional_witnesses` and
  `find_scoped_witness`. (The page labels every raw result `witness.cli --json`.)
- The first load fetches Pyodide's JS, WASM and stdlib assets from jsDelivr.
  Patterns stay in the tab; no pattern is uploaded or sent to GitHub.
- The 45-second load watchdog and 30-second run watchdog terminate the worker
  and show an error with Retry/Reload actions. These page timeouts are not
  Witness verdicts. Python and CLI errors become typed messages or the CLI's
  `INVALID`/`UNSUPPORTED`/`UNDECIDED` states; the page does not guess.
- A load failure (for example a blocked jsDelivr) shows an error panel,
  disables Compare, and Retry re-initializes a fresh worker.

## Build and test locally

From the repository root:

```bash
python tools/build_playground.py
python tools/build_playground.py --check   # non-zero if index.html is stale
python -m http.server 8000
# open http://127.0.0.1:8000/docs/playground/
```

The build uses only the Python standard library. Rebuild after any
`witness/*.py`, `_template.html` or `_runner.py` change. `--check` is suitable
for CI. Serve over HTTP rather than `file://` so the browser runs the worker
normally. A network that allows `cdn.jsdelivr.net` is required for the first
Pyodide load; an offline/local Pyodide mirror is not shipped. For isolated QA
the CDN can be routed to a locally served matching Pyodide 0.27.7 distribution
without changing the production page.

Manual smoke checks: the four example chips (range migration, grouped hyphen
bug, shorthands/anchors, invalid syntax), both directions, printable example,
a `--within` scope, a hard UNDECIDED pair (`(a|b)*a[ab]{15}` vs
`(a|b)*a[ab]{16}`), Ctrl/Cmd+Enter, and Copy. The build-time syntax check and a
Playwright/Edge end-to-end run exercised these before handoff.

## Limits and non-claims

- **Closed fragment.** Witness checks its full-match byte-regex fragment, not
  Python `re`/PCRE. At this branch it accepts ASCII shorthands `\d \w \s`
  (and their negations) and outer anchors `^ $ \A \Z`; unsupported syntax is
  rejected. Scope and patterns have the same parser. See the repository README
  and `docs/SPEC.md` for the normative fragment; do not assume other regex
  dialects behave the same.
- **Bounds.** Verdicts are exact over all 256 byte strings *within Witness's
  deterministic NFA, DFA, product-state and work budgets*. A budget hit is
  `UNDECIDED`, never `EQUIVALENT`. Default limits are shown by the package,
  not adjustable in this page.
- **Scope semantics.** `--printable` and `--within` add a second, triple-product
  search with a fresh budget; the global verdict and exit code are unchanged.
  A scoped `NONE` only says no differing input exists inside the declared
  scope. A scope is only as good as the pattern you supply.
- **Directions.** `--directions` adds OLD_ONLY/NEW_ONLY searches; one direction
  can be `UNDECIDED` without erasing the other or changing the global verdict.
- **Not a validator harness.** The page does not run your real old/new Python
  validators, contracts, test generation or conformance checks. A clean test
  sample is not a proof; Witness proves a statement only about the patterns it
  was given.
- **Runtime.** Requires a modern browser with WebAssembly, ES2020 and Blob Web
  Workers (GitHub Pages default CSP is compatible). The pinned Pyodide runtime
  is v0.27.7 from jsDelivr; a strict CSP that blocks `blob:` workers or
  `cdn.jsdelivr.net` will show the page's error state instead. Only Edge
  (Chromium) was exercised in the recorded QA run.
- **No persistence or sharing.** Nothing is saved between reloads; there is no
  URL state, analytics, cookie or backend.

## Files

- `index.html` — generated, self-contained deliverable (only external runtime
  fetches are the pinned Pyodide assets).
- `_template.html` — page markup, CSS and JavaScript template.
- `_runner.py` — the small in-process Python adapter embedded into the page.
- `README.md` — this file.
- `../../tools/build_playground.py` — repeatable build and `--check` gate.
