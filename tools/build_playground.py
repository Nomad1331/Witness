#!/usr/bin/env python3
"""Build docs/playground/index.html from the current witness package.

The generated page is self-contained apart from the pinned Pyodide runtime,
which the browser fetches from jsDelivr. It embeds every witness/*.py module
and the small adapter in docs/playground/_runner.py. No dependency beyond the
Python standard library is needed to build it.

Usage:
    python tools/build_playground.py
    python tools/build_playground.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

PYODIDE_VERSION = "0.27.7"
PYODIDE_BASE = f"https://cdn.jsdelivr.net/pyodide/v{PYODIDE_VERSION}/full/"

ROOT = Path(__file__).resolve().parent.parent
PACKAGE_DIR = ROOT / "witness"
PLAYGROUND_DIR = ROOT / "docs" / "playground"
TEMPLATE_PATH = PLAYGROUND_DIR / "_template.html"
RUNNER_PATH = PLAYGROUND_DIR / "_runner.py"
OUTPUT_PATH = PLAYGROUND_DIR / "index.html"

PLACEHOLDERS = (
    "__WITNESS_SOURCES_JSON__",
    "__RUNNER_JSON__",
    "__BUILD_META_JSON__",
    "__PYODIDE_BASE_JSON__",
)


def script_json(value: object) -> str:
    """Serialize for an inert <script type="application/json"> element."""
    text = json.dumps(value, ensure_ascii=False, sort_keys=True)
    # A literal </script> inside embedded source would end the element early.
    # '<\/' is the same string in JSON and cannot close the HTML element.
    return text.replace("</", "<\\/").replace("\u2028", "\\u2028").replace("\u2029", "\\u2029")


def read_package_sources() -> dict[str, str]:
    paths = sorted(PACKAGE_DIR.glob("*.py"))
    if not paths:
        raise SystemExit(f"No witness modules found in {PACKAGE_DIR}")
    sources: dict[str, str] = {}
    for path in paths:
        source = path.read_text(encoding="utf-8")
        # Catch syntax errors at build time without importing or executing code.
        compile(source, str(path), "exec")
        sources[path.name] = source
    return sources


def source_digest(sources: dict[str, str]) -> str:
    digest = hashlib.sha256()
    for name in sorted(sources):
        digest.update(name.encode("utf-8"))
        digest.update(b"\0")
        digest.update(sources[name].encode("utf-8"))
        digest.update(b"\0")
    return digest.hexdigest()


def build_html() -> tuple[str, dict[str, object]]:
    template = TEMPLATE_PATH.read_text(encoding="utf-8")
    runner = RUNNER_PATH.read_text(encoding="utf-8")
    compile(runner, str(RUNNER_PATH), "exec")

    for placeholder in PLACEHOLDERS:
        count = template.count(placeholder)
        if count != 1:
            raise SystemExit(f"{TEMPLATE_PATH} must contain {placeholder} exactly once (found {count})")

    sources = read_package_sources()
    digest = source_digest(sources)
    meta: dict[str, object] = {
        "pyodideVersion": PYODIDE_VERSION,
        "sourceFiles": sorted(sources),
        "sourceModules": len(sources),
        "sourceSha256": digest,
    }

    replacements = {
        "__WITNESS_SOURCES_JSON__": script_json(sources),
        "__RUNNER_JSON__": script_json(runner),
        "__BUILD_META_JSON__": script_json(meta),
        "__PYODIDE_BASE_JSON__": json.dumps(PYODIDE_BASE),
    }
    html = template
    for placeholder, replacement in replacements.items():
        html = html.replace(placeholder, replacement)

    leftover = re.findall(r"__[A-Z][A-Z0-9_]+__", html)
    if leftover:
        raise SystemExit(f"Unreplaced template placeholders: {sorted(set(leftover))}")
    return html, meta


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--check", action="store_true", help="exit non-zero if index.html is missing or stale instead of writing it")
    args = parser.parse_args(argv)

    html, meta = build_html()
    if args.check:
        if not OUTPUT_PATH.exists():
            print(f"STALE: {OUTPUT_PATH} does not exist; run python tools/build_playground.py")
            return 1
        current = OUTPUT_PATH.read_text(encoding="utf-8")
        if current != html:
            print(f"STALE: {OUTPUT_PATH} does not match the current template, runner or witness source; rebuild it")
            return 1
        print(f"OK: {OUTPUT_PATH} is current ({meta['sourceModules']} modules, sha256 {str(meta['sourceSha256'])[:12]})")
        return 0

    PLAYGROUND_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_PATH.write_text(html, encoding="utf-8", newline="\n")
    print(
        f"Wrote {OUTPUT_PATH} ({len(html.encode('utf-8')):,} bytes; "
        f"{meta['sourceModules']} modules; sha256 {str(meta['sourceSha256'])[:12]}; Pyodide {PYODIDE_VERSION})"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
