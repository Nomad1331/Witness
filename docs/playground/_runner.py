"""In-tab adapter between the playground page and the embedded Witness package.

This file is read by tools/build_playground.py and embedded verbatim in
index.html. It runs inside Pyodide's Web Worker. No subprocess is started:
witness.cli.main is called in-process with its stdout/stderr redirected, in
--json mode, so the structured result has exactly the CLI's meaning and error
shapes. The CLI is a thin wrapper over compile_pattern / compare_compiled /
find_directional_witnesses / find_scoped_witness.
"""

from __future__ import annotations

import contextlib
import io
import json
import shlex


def _run_cli(argv: list[str]) -> tuple[int, str, str]:
    from witness import cli

    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        exit_code = cli.main(argv)
    return exit_code, stdout.getvalue(), stderr.getvalue()


def run_witness(request_json: str) -> str:
    """Run one in-process CLI comparison and return a JSON transport string.

    The transport object on success is:
      {ok, exitCode, payload, raw, stderr, command}
    where payload is the parsed ``witness --json`` result and raw is the
    unmodified stdout from the embedded CLI. Unexpected adapter exceptions are
    returned as {ok: false, error: {type, message}} instead of escaping into
    the page, so the UI always has a typed error to display.
    """

    command: str | None = None
    try:
        request = json.loads(request_json)
        old = request["old"]
        new = request["new"]
        directions = bool(request.get("directions"))
        scope_mode = request.get("scopeMode") or "none"
        scope_pattern = request.get("scopePattern") or ""

        flags: list[str] = []
        if directions:
            flags.append("--directions")
        if scope_mode == "printable":
            flags.append("--printable")
        elif scope_mode == "within":
            # The = form keeps a scope pattern that starts with '-' unambiguous.
            flags.append("--within=" + scope_pattern)

        # The same options, without --json, for a copyable CLI command.
        # shlex.join produces POSIX-shell quoting; the page labels it as such.
        command = shlex.join(["python", "-m", "witness", *flags, "--", old, new])

        exit_code, stdout, stderr = _run_cli([*flags, "--json", "--", old, new])
        raw = stdout.strip()
        try:
            payload = json.loads(raw) if raw else None
        except (TypeError, ValueError) as exc:
            return json.dumps(
                {
                    "ok": False,
                    "command": command,
                    "error": {
                        "type": "CLIOutputError",
                        "message": f"The embedded CLI returned unreadable JSON: {exc}",
                    },
                }
            )
        if not isinstance(payload, dict):
            return json.dumps(
                {
                    "ok": False,
                    "command": command,
                    "error": {
                        "type": "CLIOutputError",
                        "message": "The embedded CLI returned no JSON result object.",
                    },
                }
            )
        return json.dumps(
            {
                "ok": True,
                "exitCode": exit_code,
                "payload": payload,
                "raw": raw,
                "stderr": stderr,
                "command": command,
            }
        )
    except BaseException as exc:  # adapter boundary: never let an exception escape to JS
        return json.dumps(
            {
                "ok": False,
                "command": command,
                "error": {"type": type(exc).__name__, "message": str(exc)},
            }
        )
