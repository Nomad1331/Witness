"""Migration contracts: turn exact directional witnesses into a policy decision.

Run with: python -m witness.contracts migration.json [--json] [--emit-test PATH]
          [--validator-timeout SECONDS]
"""

# Contract evaluation composes the exact engine without hiding its boundaries:
# - The declared old/new/domain patterns are compiled under the caller's Limits;
#   conformance compiles its own copies under the same Limits, never defaults.
# - Direction outcomes are independently FOUND, NONE or UNDECIDED. A proven
#   policy violation (BLOCKED) wins over an unresolved other direction; an
#   unresolved direction can never become PASS.
# - Optional validators run in a separate minimal-environment subprocess for
#   each side, with a hard 2.0s-per-call timeout by default. Disagreement, a
#   raise/crash/timeout or a non-bool return yields typed MISMATCH and exit 5.
# - Conformance probes are deterministic, domain-filtered and capped. They use
#   Witness's byte NFA matcher, not Python re, so hostile input cannot trigger
#   backtracking. Agreement is sampled evidence, never a proof for all inputs.
# - Generated unittest modules pin the concrete witnesses and policy outcomes;
#   they intentionally do not claim to enumerate the whole input language.
# - File writes are atomic and stdout/stderr from validators is captured so a
#   noisy validator cannot corrupt the machine-readable report.

from __future__ import annotations

import argparse
import contextlib
import importlib
import io
import itertools
import json
import math
import os
import queue
import re
import subprocess
import sys
import tempfile
import threading
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Any

from .automata import (
    DirectionOutcome,
    DirectionalSearch,
    compile_pattern,
    find_directional_witnesses,
    matches,
)
from .errors import InternalInvariantError, PatternError, ResourceLimit
from .limits import DEFAULT_LIMITS, Limits
from .parser import Alternation, CharSet, Concat, Empty, Repeat, parse


class ContractError(ValueError):
    """The contract file is missing, malformed, or not the supported schema."""


DEFAULT_VALIDATOR_TIMEOUT = 2.0


@dataclass(frozen=True, slots=True)
class MigrationContract:
    name: str
    old: str
    new: str
    domain: str | None
    allow_narrowing: bool
    allow_widening: bool
    old_validator: str | None = None
    new_validator: str | None = None


@dataclass(frozen=True, slots=True)
class ValidatorCheck:
    direction: str
    old_expected: bool
    new_expected: bool
    old_actual: bool | None
    new_actual: bool | None
    status: str
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class ConformanceDivergence:
    probe: bytes
    old_expected: bool
    new_expected: bool
    old_actual: bool | None
    new_actual: bool | None
    status: str
    detail: str | None = None


@dataclass(frozen=True, slots=True)
class ContractDecision:
    contract: MigrationContract
    directions: DirectionalSearch
    decision: str
    violations: tuple[str, ...]
    execution_checks: tuple[ValidatorCheck, ...] = ()
    conformance_probes: int = 0
    conformance_divergences: tuple[ConformanceDivergence, ...] = ()
    conformance_positive: int = 0


def _section(document: dict[str, Any], key: str, required: bool = True) -> dict[str, Any] | None:
    if key not in document:
        if required:
            raise ContractError(f"missing [{key}] section")
        return None
    value = document[key]
    if not isinstance(value, dict):
        raise ContractError(f"[{key}] must be an object")
    return value


def _only_keys(section: dict[str, Any], allowed: set[str], label: str) -> None:
    unknown = sorted(set(section) - allowed)
    if unknown:
        raise ContractError(f"unknown key(s) in {label}: {', '.join(unknown)}")


def parse_contract(document: object) -> MigrationContract:
    if not isinstance(document, dict):
        raise ContractError("contract root must be a JSON object")
    _only_keys(document, {"validator", "old", "new", "domain", "policy"}, "contract")
    validator = _section(document, "validator")
    assert validator is not None
    _only_keys(validator, {"name"}, "[validator]")
    name = validator.get("name")
    if not isinstance(name, str) or not name.strip():
        raise ContractError("[validator].name must be a non-empty string")
    if any(ord(char) < 0x20 or ord(char) > 0x7E for char in name):
        raise ContractError("[validator].name must contain printable ASCII only")

    patterns: dict[str, str | None] = {}
    validator_refs: dict[str, str | None] = {"old": None, "new": None}
    for section_name in ("old", "new", "domain"):
        section = _section(document, section_name, required=section_name != "domain")
        if section is None:
            patterns[section_name] = None
            continue
        allowed = {"pattern", "validator"} if section_name in ("old", "new") else {"pattern"}
        _only_keys(section, allowed, f"[{section_name}]")
        pattern = section.get("pattern")
        if not isinstance(pattern, str):
            raise ContractError(f"[{section_name}].pattern must be a string")
        patterns[section_name] = pattern
        if section_name in ("old", "new") and "validator" in section:
            reference = section["validator"]
            if not isinstance(reference, str) or ":" not in reference:
                raise ContractError(f"[{section_name}].validator must be 'module:function'")
            module_name, _, attribute = reference.partition(":")
            if not module_name.strip() or not attribute.strip():
                raise ContractError(f"[{section_name}].validator must be 'module:function'")
            validator_refs[section_name] = reference

    if (validator_refs["old"] is None) != (validator_refs["new"] is None):
        raise ContractError("validator adapters must be provided for both old and new")

    policy = _section(document, "policy")
    assert policy is not None
    _only_keys(policy, {"allow_narrowing", "allow_widening"}, "[policy]")
    for key in ("allow_narrowing", "allow_widening"):
        if key not in policy or not isinstance(policy[key], bool):
            raise ContractError(f"[policy].{key} must be explicitly true or false")

    return MigrationContract(
        name=name.strip(),
        old=patterns["old"] or "",
        new=patterns["new"] or "",
        domain=patterns["domain"],
        allow_narrowing=policy["allow_narrowing"],
        allow_widening=policy["allow_widening"],
        old_validator=validator_refs["old"],
        new_validator=validator_refs["new"],
    )


def load_contract(path: str | Path) -> MigrationContract:
    def unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
        result: dict[str, Any] = {}
        for key, value in pairs:
            if key in result:
                raise ContractError(f"duplicate JSON key: {key}")
            result[key] = value
        return result

    try:
        text = Path(path).read_text(encoding="utf-8")
        document = json.loads(text, object_pairs_hook=unique_object)
    except (OSError, UnicodeError, ValueError, RecursionError) as error:
        raise ContractError(f"cannot read contract {path!s}: {error}") from error
    return parse_contract(document)


def _safe_exception_text(error: BaseException) -> str:
    try:
        name = type(error).__name__
    except BaseException:
        name = "exception"
    try:
        message = str(error)
    except BaseException:
        message = "<unprintable error>"
    return f"{name}: {message}"


class _ValidatorRunner:
    """Run one validator reference in a dedicated, minimal-environment process.

    The parent never imports validator code. Requests and replies are JSON
    lines carried by private pipes, and validator stdout/stderr is discarded.
    Every request has a hard wall-clock timeout; a timeout or crash kills and
    discards the worker, and a later call starts a fresh one.
    """

    def __init__(self, reference: str, timeout: float):
        self.reference = reference
        self.timeout = timeout
        self._process: subprocess.Popen[str] | None = None
        self._responses: queue.Queue[str | None] | None = None
        self._reader: threading.Thread | None = None

    @staticmethod
    def _environment() -> dict[str, str]:
        # Deliberately not derived from os.environ: no secrets, PATH, PYTHONPATH,
        # user site configuration or other ambient variables cross the boundary.
        environment = {
            "PYTHONIOENCODING": "utf-8",
            "PYTHONUTF8": "1",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if os.name == "nt":
            system_root = os.environ.get("SystemRoot")
            if system_root:
                environment["SYSTEMROOT"] = system_root
        temp = tempfile.gettempdir()
        environment["TEMP"] = temp
        environment["TMP"] = temp
        return environment

    def _start(self) -> None:
        bootstrap = (
            "import sys; sys.path.insert(0, sys.argv[1]); "
            "from witness.contracts import _validator_worker_main; "
            "_validator_worker_main()"
        )
        package_parent = str(Path(__file__).resolve().parents[1])
        # The child gets the parent's import resolution (including test temp
        # directories) explicitly, never through inherited environment variables.
        inherited = [
            os.getcwd() if entry in ("", ".") else entry for entry in sys.path
        ]
        self._process = subprocess.Popen(
            [sys.executable, "-I", "-B", "-c", bootstrap, package_parent],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            cwd=os.getcwd(),
            env=self._environment(),
            text=True,
            encoding="utf-8",
            errors="strict",
            bufsize=1,
        )
        responses: queue.Queue[str | None] = queue.Queue()
        self._responses = responses
        process = self._process

        def read_responses() -> None:
            try:
                assert process.stdout is not None
                for line in process.stdout:
                    responses.put(line)
            except (OSError, ValueError):
                pass
            finally:
                responses.put(None)

        self._reader = threading.Thread(
            target=read_responses, daemon=True, name="witness-validator-reader"
        )
        self._reader.start()
        response, error = self._request({
            "op": "load",
            "reference": self.reference,
            "sys_path": inherited,
        })
        if error is not None:
            self._discard()
            raise ContractError(
                f"cannot import validator {self.reference}: {error}"
            )
        if response is None or response.get("ok") is not True:
            detail = "validator load failed"
            if response is not None and isinstance(response.get("error"), str):
                detail = response["error"]
            self._discard()
            raise ContractError(detail)

    def load(self) -> None:
        if self._process is None:
            self._start()

    def _crashed_error(self) -> str:
        process = self._process
        code = process.poll() if process is not None else None
        if process is not None and code is None:
            try:
                code = process.wait(timeout=0.2)
            except subprocess.TimeoutExpired:
                code = None
        self._discard()
        if code is None:
            return "ValidatorProcessError: validator process crashed"
        return f"ValidatorProcessError: validator process exited with code {code}"

    def _request(
        self, payload: dict[str, Any], *, timeout: float | None = None
    ) -> tuple[dict[str, Any] | None, str | None]:
        process = self._process
        responses = self._responses
        if process is None or process.stdin is None or responses is None:
            return None, "ValidatorProcessError: validator process is not running"
        deadline = self.timeout if timeout is None else timeout
        try:
            process.stdin.write(json.dumps(payload, ensure_ascii=True) + "\n")
            process.stdin.flush()
        except (OSError, ValueError):
            return None, self._crashed_error()
        try:
            line = responses.get(timeout=deadline)
        except queue.Empty:
            self._discard()
            return None, f"TimeoutError: validator exceeded {deadline:g}s hard limit"
        if line is None:
            return None, self._crashed_error()
        try:
            response = json.loads(line)
        except (ValueError, RecursionError):
            self._discard()
            return None, "ValidatorProtocolError: worker wrote a malformed response"
        if not isinstance(response, dict):
            self._discard()
            return None, "ValidatorProtocolError: worker response was not an object"
        return response, None

    def call(self, witness: bytes) -> tuple[bool | None, str | None]:
        if self._process is None:
            try:
                self._start()
            except ContractError as error:
                return None, str(error)
        response, error = self._request({"op": "call", "witness": witness.hex()})
        if error is not None:
            return None, error
        if response is None:
            return None, "ValidatorProtocolError: worker returned no response"
        if response.get("ok") is True:
            value = response.get("value")
            if type(value) is not bool:
                self._discard()
                return None, f"returned {type(value).__name__}, expected bool"
            return value, None
        detail = response.get("error")
        if not isinstance(detail, str) or not detail:
            detail = "ValidatorError: validator call failed"
        return None, detail

    def _discard(self) -> None:
        process = self._process
        reader = self._reader
        self._process = None
        self._responses = None
        self._reader = None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except (OSError, ValueError):
            pass
        if process.poll() is None:
            try:
                process.kill()
            except OSError:
                pass
        try:
            process.wait(timeout=2)
        except (OSError, subprocess.TimeoutExpired):
            pass
        try:
            if process.stdout is not None:
                process.stdout.close()
        except (OSError, ValueError):
            pass
        if reader is not None:
            reader.join(timeout=1)

    def close(self) -> None:
        process = self._process
        reader = self._reader
        self._process = None
        self._responses = None
        self._reader = None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
        except (OSError, ValueError):
            pass
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            if process.poll() is None:
                try:
                    process.kill()
                except OSError:
                    pass
            try:
                process.wait(timeout=2)
            except (OSError, subprocess.TimeoutExpired):
                pass
        except OSError:
            pass
        try:
            if process.stdout is not None:
                process.stdout.close()
        except (OSError, ValueError):
            pass
        if reader is not None:
            reader.join(timeout=1)


def _worker_load_validator(reference: str) -> tuple[Any | None, str | None]:
    """Worker-side load; returns (callable, error) without raising."""

    sink = io.StringIO()
    module_name, _, attribute = reference.partition(":")
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            target = importlib.import_module(module_name)
    except BaseException as error:
        return None, (
            f"cannot import validator {reference}: {_safe_exception_text(error)}"
        )
    for part in attribute.split("."):
        if not part:
            return None, f"validator {reference} has an empty attribute name"
        try:
            with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
                target = getattr(target, part)
        except BaseException as error:
            return None, (
                f"validator {reference} has no accessible attribute {part!r}: "
                f"{_safe_exception_text(error)}"
            )
    if not callable(target):
        return None, f"validator {reference} is not callable"
    return target, None


def _invoke_loaded_validator(
    function, witness: bytes
) -> tuple[bool | None, str | None]:
    sink = io.StringIO()
    try:
        with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
            result = function(witness)
    except BaseException as error:
        return None, _safe_exception_text(error)
    if type(result) is not bool:
        try:
            name = type(result).__name__
        except BaseException:
            name = "value"
        return None, f"returned {name}, expected bool"
    return result, None


def _validator_worker_main() -> None:
    """Isolated child entry point. Only JSON protocol lines reach real stdout."""

    reader_fd = os.dup(0)
    writer_fd = os.dup(1)
    null_in = os.open(os.devnull, os.O_RDONLY)
    null_out = os.open(os.devnull, os.O_WRONLY)
    os.dup2(null_in, 0)
    os.dup2(null_out, 1)
    os.close(null_in)
    os.close(null_out)
    protocol_in = os.fdopen(reader_fd, "r", encoding="utf-8", newline="\n")
    protocol_out = os.fdopen(writer_fd, "w", encoding="utf-8", newline="\n")
    sys.stdin = open(os.devnull, "r", encoding="utf-8")
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
    sys.stderr = open(os.devnull, "w", encoding="utf-8")
    target = None
    for line in protocol_in:
        try:
            request = json.loads(line)
        except (ValueError, RecursionError):
            break
        if not isinstance(request, dict):
            break
        operation = request.get("op")
        if operation == "load":
            error = None
            sys_path = request.get("sys_path")
            if isinstance(sys_path, list):
                for entry in reversed(sys_path):
                    if isinstance(entry, str) and entry not in sys.path:
                        sys.path.insert(0, entry)
            reference = request.get("reference")
            if not isinstance(reference, str) or ":" not in reference:
                response = {"ok": False, "error": "invalid validator reference"}
                error = response["error"]
            else:
                target, error = _worker_load_validator(reference)
                response = {"ok": True} if error is None else {"ok": False, "error": error}
            protocol_out.write(json.dumps(response, ensure_ascii=True) + "\n")
            protocol_out.flush()
            if error is not None:
                break
        elif operation == "call":
            if target is None:
                response = {"ok": False, "error": "validator was not loaded"}
            else:
                witness_hex = request.get("witness")
                witness = None
                if isinstance(witness_hex, str):
                    try:
                        witness = bytes.fromhex(witness_hex)
                    except ValueError:
                        witness = None
                if witness is None:
                    response = {"ok": False, "error": "invalid witness encoding"}
                else:
                    result, error = _invoke_loaded_validator(target, witness)
                    response = (
                        {"ok": False, "error": error}
                        if error is not None
                        else {"ok": True, "value": result}
                    )
            protocol_out.write(json.dumps(response, ensure_ascii=True) + "\n")
            protocol_out.flush()
        else:
            break


def _node_samples(node, limit: int = 24) -> list[bytes]:
    """Small deterministic, semantically valid samples from the parsed AST."""

    if isinstance(node, Empty):
        return [b""]
    if isinstance(node, CharSet):
        values = [byte for byte in range(256) if node.mask & (1 << byte)]
        if len(values) <= 8:
            chosen = values
        else:
            chosen = []
            for position in (0, 1, 2, 3, len(values) // 4, len(values) // 2,
                             (3 * len(values)) // 4, len(values) - 1):
                byte = values[position]
                if byte not in chosen:
                    chosen.append(byte)
        return [bytes((byte,)) for byte in chosen]
    if isinstance(node, Alternation):
        result: list[bytes] = []
        for part in node.parts:
            for sample in _node_samples(part, limit):
                if sample not in result:
                    result.append(sample)
                if len(result) >= limit:
                    return result
        return result
    if isinstance(node, Concat):
        result = [b""]
        for part in node.parts:
            samples = _node_samples(part, limit)
            extended: list[bytes] = []
            for prefix in result:
                for sample in samples[:8]:
                    extended.append(prefix + sample)
                    if len(extended) >= limit:
                        break
                if len(extended) >= limit:
                    break
            result = extended
            if not result:
                break
        return result[:limit]
    if isinstance(node, Repeat):
        if node.high is None:
            counts = [node.low, node.low + 1, node.low + 2]
        else:
            counts = sorted({
                node.low,
                min(node.low + 1, node.high),
                min(node.low + 2, node.high),
                node.high if node.high <= 64 else min(node.high, node.low + 2),
            })
        result = []
        child_samples = _node_samples(node.child, max(1, limit))
        # Boundary-first: one representative per count before combinatorial
        # expansion, so a high count (for example {2,6} -> 4/6) is not starved.
        for count in counts:
            if isinstance(node.child, CharSet):
                reps = [sample[0] for sample in child_samples]
                if reps:
                    result.append(bytes((reps[0],)) * count)
                    if len(reps) > 1 and count:
                        result.append(bytes(reps[i % len(reps)] for i in range(count)))
            else:
                for sample in child_samples[:4]:
                    result.append(sample * count)
                    if len(result) >= limit:
                        break
            if len(result) >= limit:
                break
        for count in counts:
            if len(result) >= limit:
                break
            if isinstance(node.child, CharSet):
                reps = [sample[0] for sample in child_samples]
                if len(reps) > 1 and count <= 4:
                    for combination in itertools.product(reps, repeat=count):
                        result.append(bytes(combination))
                        if len(result) >= limit:
                            break
        unique: list[bytes] = []
        for sample in result:
            if sample not in unique:
                unique.append(sample)
            if len(unique) >= limit:
                break
        return unique
    return []


def _conformance_probes(
    contract: MigrationContract, limit: int = 512, *, limits: Limits = DEFAULT_LIMITS
) -> list[bytes]:
    """Deterministic boundary-biased probes; bounded evidence, never a proof."""

    # Probes are derived only from the declared ASCII fragment: no mutation
    # fuzzer, no wall clock, no Python re. The caller's Limits are forwarded to
    # every compile below so a raised override cannot fail on a default cap.
    alphabet = {
        0x00, 0x09, 0x0A, 0x0D, 0x20, 0x2D, 0x30, 0x41, 0x5F,
        0x61, 0x7A, 0x80, 0xFF,
    }
    patterns = (contract.old, contract.new, contract.domain or "")
    for pattern in patterns:
        for character in pattern:
            if character.isascii() and character.isalnum():
                alphabet.add(ord(character))
    range_pattern = re.compile(r"([0-9A-Za-z])-([0-9A-Za-z])")
    combo_seeds: list[int] = []
    for pattern in patterns:
        for match in range_pattern.finditer(pattern):
            low, high = ord(match.group(1)), ord(match.group(2))
            if low <= high and high - low <= 128:
                alphabet.update(range(low, high + 1))
                for code in (low, low + 1, low + 2, high):
                    if low <= code <= high and code not in combo_seeds:
                        combo_seeds.append(code)
    for pattern in patterns:
        for character in pattern:
            if character.isascii() and character.isalnum() and ord(character) not in combo_seeds:
                combo_seeds.append(ord(character))
    ordered = sorted(alphabet)
    probes: list[bytes] = []
    seen: set[bytes] = set()
    domain_re = compile_pattern(contract.domain, limits) if contract.domain is not None else None

    def add(probe: bytes) -> None:
        if len(probes) >= limit or probe in seen:
            return
        if domain_re is not None and not matches(domain_re, probe):
            return
        if probe not in seen:
            seen.add(probe)
            probes.append(probe)

    max_length = 16
    for pattern in patterns:
        for match in re.finditer(r"\{(\d+)(?:,(\d*))?\}", pattern):
            for group in match.groups():
                if group and group.isdigit():
                    max_length = max(max_length, min(int(group) + 2, 128))
    semantic_samples: list[bytes] = []
    charset_bytes: set[int] = set()

    def collect_charset(node) -> None:
        if isinstance(node, CharSet):
            for byte in range(256):
                if node.mask & (1 << byte):
                    charset_bytes.add(byte)
        elif isinstance(node, (Concat, Alternation)):
            for part in node.parts:
                collect_charset(part)
        elif isinstance(node, Repeat):
            collect_charset(node.child)

    for pattern in patterns:
        try:
            node = parse(pattern)
        except Exception:
            continue
        collect_charset(node)
        for probe in _node_samples(node, limit=96):
            if probe not in semantic_samples:
                semantic_samples.append(probe)
    for probe in semantic_samples[:16]:
        add(probe)
    # One-at-a-time substitutions from a canonical accepted sample: every
    # alphabet member (byte-major order) appears in at least one variant before
    # the cap can fill, so selective single-character drift is observable.
    for sample in semantic_samples[:2]:
        for byte in sorted(charset_bytes):
            for index in range(len(sample)):
                add(sample[:index] + bytes((byte,)) + sample[index + 1:])
    for probe in semantic_samples[16:]:
        add(probe)
    add(b"")
    for byte in ordered:
        add(bytes((byte,)))
    for length in range(2, max_length + 1):
        for byte in ordered:
            add(bytes((byte,)) * length)
    for length in range(1, 5):
        for combination in itertools.product(combo_seeds, repeat=length):
            add(bytes(combination))
    for first in ordered:
        for second in ordered:
            add(bytes((first, second)))
    return probes


def evaluate_contract(
    contract: MigrationContract,
    limits: Limits = DEFAULT_LIMITS,
    *,
    validator_timeout: float = DEFAULT_VALIDATOR_TIMEOUT,
) -> ContractDecision:
    if (
        isinstance(validator_timeout, bool)
        or not isinstance(validator_timeout, (int, float))
        or not math.isfinite(validator_timeout)
        or validator_timeout <= 0
    ):
        raise ValueError("validator_timeout must be a positive finite number")

    def compile_side(side: str, pattern: str):
        try:
            return compile_pattern(pattern, limits)
        except PatternError as error:
            raise ContractError(f"{side} pattern {error.code}: {error.message}") from error

    old_nfa = compile_side("old", contract.old)
    new_nfa = compile_side("new", contract.new)
    domain_nfa = compile_side("domain", contract.domain) if contract.domain is not None else None
    directions = find_directional_witnesses(old_nfa, new_nfa, domain_nfa, limits)
    violations: list[str] = []
    if directions.first_only.status == "FOUND" and not contract.allow_narrowing:
        violations.append("UNEXPECTED_NARROWING")
    if directions.second_only.status == "FOUND" and not contract.allow_widening:
        violations.append("UNEXPECTED_WIDENING")
    unresolved = (
        directions.first_only.status == "UNDECIDED"
        or directions.second_only.status == "UNDECIDED"
    )
    if violations:
        decision = "BLOCKED"
    elif unresolved:
        decision = "UNDECIDED"
    else:
        decision = "PASS"

    execution_checks: list[ValidatorCheck] = []
    conformance_probes = 0
    conformance_positive = 0
    conformance_divergences: list[ConformanceDivergence] = []
    if contract.old_validator is not None and contract.new_validator is not None:
        timeout = float(validator_timeout)
        old_runner = _ValidatorRunner(contract.old_validator, timeout)
        new_runner = _ValidatorRunner(contract.new_validator, timeout)
        try:
            old_runner.load()
            new_runner.load()
            for direction, outcome in (
                ("old_only", directions.first_only),
                ("new_only", directions.second_only),
            ):
                if outcome.status != "FOUND":
                    continue
                witness = outcome.witness or b""
                old_expected = direction == "old_only"
                new_expected = direction == "new_only"
                old_actual, old_error = old_runner.call(witness)
                new_actual, new_error = new_runner.call(witness)
                errors = [error for error in (old_error, new_error) if error is not None]
                if errors:
                    status, detail = "ERROR", "; ".join(errors)
                elif old_actual == old_expected and new_actual == new_expected:
                    status, detail = "VERIFIED", None
                else:
                    status = "MISMATCH"
                    detail = (
                        f"expected old={old_expected} new={new_expected}; "
                        f"actual old={old_actual} new={new_actual}"
                    )
                execution_checks.append(ValidatorCheck(
                    direction, old_expected, new_expected, old_actual, new_actual, status, detail
                ))
            if (
                all(check.status == "VERIFIED" for check in execution_checks)
            ):
                # Use Witness's own byte-NFA membership for every probe. Python's re
                # engine can backtrack exponentially on patterns such as (a+)+b; the
                # NFA simulator is linear in probe length and never executes user code.
                # Each side is compiled once for this conformance phase; membership is a
                # bitset walk per probe, so 512 probes stay bounded and deterministic.
                old_declared = compile_pattern(contract.old, limits)
                new_declared = compile_pattern(contract.new, limits)
                domain_declared = compile_pattern(contract.domain, limits) if contract.domain is not None else None
                for probe in _conformance_probes(contract, limits=limits):
                    if domain_declared is not None and not matches(domain_declared, probe):
                        continue
                    conformance_probes += 1
                    old_expected = matches(old_declared, probe)
                    new_expected = matches(new_declared, probe)
                    if old_expected or new_expected:
                        conformance_positive += 1
                    old_actual, old_error = old_runner.call(probe)
                    new_actual, new_error = new_runner.call(probe)
                    errors = [error for error in (old_error, new_error) if error is not None]
                    if errors:
                        status, detail = "ERROR", "; ".join(errors)
                    elif old_actual == old_expected and new_actual == new_expected:
                        # Agreement on this probe is evidence, never a completeness proof.
                        continue
                    else:
                        status = "MISMATCH"
                        detail = (
                            f"declared old={old_expected} new={new_expected}; "
                            f"actual old={old_actual} new={new_actual}"
                        )
                    conformance_divergences.append(ConformanceDivergence(
                        probe, old_expected, new_expected, old_actual, new_actual, status, detail
                    ))
                    decision = "MISMATCH"
                    break
        finally:
            old_runner.close()
            new_runner.close()
    if any(check.status != "VERIFIED" for check in execution_checks):
        decision = "MISMATCH"
    return ContractDecision(
        contract,
        directions,
        decision,
        tuple(violations),
        tuple(execution_checks),
        conformance_probes,
        tuple(conformance_divergences),
        conformance_positive,
    )


def _identifier(name: str) -> str:
    base = re.sub(r"[^0-9A-Za-z_]", "_", name).strip("_") or "validator"
    if base[0].isdigit():
        base = "validator_" + base
    return base


def generate_unittest(decision: ContractDecision) -> str:
    """Generate Python unittest assertions for every found direction."""

    contract = decision.contract
    stem = _identifier(contract.name)
    class_name = "Test" + "".join(part.capitalize() for part in stem.split("_")) + "Migration"
    old_literal = repr(contract.old.encode("ascii"))
    new_literal = repr(contract.new.encode("ascii"))
    lines = [
        "# Generated by Witness migration contracts. Do not edit by hand.",
        f"# Validator: {stem}",
        "# Each assertion is a concrete directional difference found by BFS.",
        "import re",
        "import unittest",
    ]
    has_validators = contract.old_validator is not None and contract.new_validator is not None
    if has_validators:
        lines.extend([
            "import importlib",
            "import os",
            "import sys",
            "sys.path.insert(0, os.getcwd())",
            "",
            "",
            "def _load_validator(reference):",
            "    module_name, attribute = reference.split(':', 1)",
            "    try:",
            "        target = importlib.import_module(module_name)",
            "        for part in attribute.split('.'):",
            "            target = getattr(target, part)",
            "    except BaseException as error:",
            "        raise RuntimeError('validator import failed: ' + type(error).__name__) from None",
            "    return target",
            "",
            f"OLD_VALIDATOR = _load_validator({contract.old_validator!r})",
            f"NEW_VALIDATOR = _load_validator({contract.new_validator!r})",
        ])
    lines.extend([
        "",
        "",
        f"class {class_name}(unittest.TestCase):",
        f"    OLD = re.compile({old_literal}, re.DOTALL)",
        f"    NEW = re.compile({new_literal}, re.DOTALL)",
    ])
    if contract.domain is not None:
        lines.append(f"    DOMAIN = re.compile({repr(contract.domain.encode('ascii'))}, re.DOTALL)")
    lines.extend(["", "    def _check_domain(self, value):", "        if hasattr(self, \"DOMAIN\"):"])
    lines.extend([
        "            self.assertIsNotNone(self.DOMAIN.fullmatch(value), 'witness must be in declared domain')",
        "",
    ])
    method_count = 0
    for title, direction, outcome in (
        ("old_only_narrowing", "old_only", decision.directions.first_only),
        ("new_only_widening", "new_only", decision.directions.second_only),
    ):
        if outcome.status != "FOUND":
            continue
        witness = outcome.witness or b""
        method_count += 1
        lines.extend([
            f"    def test_{method_count}_{title}(self):",
            f"        value = {repr(witness)}  # {direction}",
            "        self._check_domain(value)",
        ])
        # Allowed directions assert the observed allowed difference. Blocked
        # directions assert the behaviour the policy expects instead, so the
        # generated test fails against the offending validator until fixed.
        if direction == "old_only" and contract.allow_narrowing:
            lines.extend([
                "        self.assertIsNotNone(self.OLD.fullmatch(value))",
                "        self.assertIsNone(self.NEW.fullmatch(value))",
            ])
        elif direction == "old_only":
            lines.extend([
                "        # BLOCKED narrowing: policy expects NEW to still accept.",
                "        self.assertIsNotNone(self.OLD.fullmatch(value))",
                "        self.assertIsNotNone(self.NEW.fullmatch(value))",
            ])
        elif contract.allow_widening:
            lines.extend([
                "        self.assertIsNotNone(self.NEW.fullmatch(value))",
                "        self.assertIsNone(self.OLD.fullmatch(value))",
            ])
        else:
            lines.extend([
                "        # BLOCKED widening: policy expects NEW to reject.",
                "        self.assertIsNone(self.OLD.fullmatch(value))",
                "        self.assertIsNone(self.NEW.fullmatch(value))",
            ])
        if has_validators:
            if direction == "old_only":
                want_old, want_new = True, not contract.allow_narrowing
            else:
                want_old, want_new = False, contract.allow_widening
            lines.append(
                f"        self.assertIs(OLD_VALIDATOR(value), {want_old})"
            )
            lines.append(
                f"        self.assertIs(NEW_VALIDATOR(value), {want_new})"
            )
        lines.append("")
    if method_count == 0:
        lines.extend([
            "    def test_no_directional_witness_was_found(self):",
            "        self.skipTest('No FOUND directional witness; nothing to regress.')",
            "",
        ])
    lines.extend(["", 'if __name__ == "__main__":', "    unittest.main()", ""])
    return "\n".join(lines)


def _outcome_json(outcome: DirectionOutcome) -> dict[str, Any]:
    payload: dict[str, Any] = {"status": outcome.status}
    if outcome.status == "FOUND":
        witness = outcome.witness or b""
        payload["witness"] = {"repr": repr(witness), "hex": witness.hex(), "length": len(witness)}
    if outcome.reason is not None:
        payload["resource"] = outcome.reason
    return payload


def decision_json(decision: ContractDecision) -> dict[str, Any]:
    contract = decision.contract
    payload = {
        "validator": contract.name,
        "decision": decision.decision,
        "old": contract.old,
        "new": contract.new,
        "domain": contract.domain,
        "policy": {
            "allow_narrowing": contract.allow_narrowing,
            "allow_widening": contract.allow_widening,
        },
        "directions": {
            "first_only": _outcome_json(decision.directions.first_only),
            "second_only": _outcome_json(decision.directions.second_only),
            "product_states": decision.directions.product_states,
            "transitions_checked": decision.directions.transitions_checked,
        },
        "violations": list(decision.violations),
    }
    if contract.old_validator is not None:
        payload["validators"] = {"old": contract.old_validator, "new": contract.new_validator}
    payload["execution_checks"] = [
        {
            "direction": check.direction,
            "old_expected": check.old_expected,
            "new_expected": check.new_expected,
            "old_actual": check.old_actual,
            "new_actual": check.new_actual,
            "status": check.status,
            **({"detail": check.detail} if check.detail is not None else {}),
        }
        for check in decision.execution_checks
    ]
    if contract.old_validator is not None:
        payload["conformance"] = {
            "probes_checked": decision.conformance_probes,
            "positive_probes": decision.conformance_positive,
            "status": (
                "DIVERGENCE"
                if decision.conformance_divergences
                else "NO_ELIGIBLE_PROBES"
                if decision.conformance_probes == 0
                else "NO_DIVERGENCE_OBSERVED"
            ),
            "divergences": [
                {
                    "probe": {"repr": repr(item.probe), "hex": item.probe.hex(), "length": len(item.probe)},
                    "old_expected": item.old_expected,
                    "new_expected": item.new_expected,
                    "old_actual": item.old_actual,
                    "new_actual": item.new_actual,
                    "status": item.status,
                    **({"detail": item.detail} if item.detail is not None else {}),
                }
                for item in decision.conformance_divergences
            ],
        }
    return payload


def _positive_int(text: str) -> int:
    value = int(text, 10)
    if value <= 0:
        raise argparse.ArgumentTypeError("expected a positive integer")
    return value


def _positive_float(text: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise argparse.ArgumentTypeError("expected a positive finite number") from None
    if not math.isfinite(value) or value <= 0:
        raise argparse.ArgumentTypeError("expected a positive finite number")
    return value


def _write_text_atomic(path: str, text: str) -> None:
    target = Path(path)
    fd, temporary = tempfile.mkstemp(
        prefix=target.name + ".", suffix=".tmp", dir=str(target.parent), text=True
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(text)
        os.replace(temporary, target)
    except BaseException:
        try:
            os.unlink(temporary)
        except OSError:
            pass
        raise


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python -m witness.contracts",
        description="Evaluate a validator migration contract and emit regression tests.",
        epilog="Decision exit codes: 0 PASS, 1 BLOCKED, 2 invalid contract/pattern, 3 UNDECIDED, 5 MISMATCH validator execution, 4 INTERNAL.",
    )
    parser.add_argument("contract", help="JSON contract file")
    parser.add_argument("--json", action="store_true", help="emit one machine-readable JSON result")
    parser.add_argument("--emit-test", metavar="PATH", help="write a generated unittest module to PATH")
    parser.add_argument("--max-nfa-states", type=_positive_int)
    parser.add_argument("--max-dfa-states", type=_positive_int)
    parser.add_argument("--max-product-states", type=_positive_int)
    parser.add_argument("--max-work-units", type=_positive_int)
    parser.add_argument(
        "--validator-timeout",
        type=_positive_float,
        default=DEFAULT_VALIDATOR_TIMEOUT,
        metavar="SECONDS",
        help="hard timeout for each isolated validator call (default: 2.0)",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(errors="backslashreplace")
        except Exception:
            pass
    try:
        contract = load_contract(args.contract)
    except ContractError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": str(error)}, sort_keys=True))
        else:
            print(f"CONTRACT ERROR: {error}", file=sys.stderr)
        return 2
    limits = DEFAULT_LIMITS
    for attribute, field in (
        ("max_nfa_states", "max_nfa_states"),
        ("max_dfa_states", "max_dfa_states"),
        ("max_product_states", "max_product_states"),
        ("max_work_units", "max_work_units"),
    ):
        value = getattr(args, attribute)
        if value is not None:
            limits = replace(limits, **{field: value})
    try:
        decision = evaluate_contract(
            contract, limits, validator_timeout=args.validator_timeout
        )
    except ContractError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": str(error)}, sort_keys=True))
        else:
            print(f"CONTRACT ERROR: {error}", file=sys.stderr)
        return 2
    except PatternError as error:
        if args.json:
            print(json.dumps({"decision": "INVALID", "error": f"{error.code}: {error.message}"}, sort_keys=True))
        else:
            print(f"{error.code}: {error.message}", file=sys.stderr)
        return 2
    except ResourceLimit as error:
        if args.json:
            print(json.dumps({
                "decision": "UNDECIDED",
                "resource": error.resource,
                "message": error.message,
            }, sort_keys=True))
        else:
            print(f"UNDECIDED ({error.resource}): {error.message}")
        return 3
    except InternalInvariantError as error:
        if args.json:
            print(json.dumps({"decision": "INTERNAL_ERROR", "message": error.message}, sort_keys=True))
        else:
            print(f"INTERNAL ERROR: {error.message}", file=sys.stderr)
        return 4

    if args.emit_test:
        try:
            _write_text_atomic(args.emit_test, generate_unittest(decision))
        except OSError as error:
            if args.json:
                print(json.dumps({
                    "decision": "INVALID",
                    "error": f"cannot write test file {args.emit_test!s}: {error}",
                }, sort_keys=True))
            else:
                print(f"cannot write test file {args.emit_test!s}: {error}", file=sys.stderr)
            return 2

    if args.json:
        payload = decision_json(decision)
        if args.emit_test:
            payload["generated_test_file"] = str(args.emit_test)
        print(json.dumps(payload, sort_keys=True))
    else:
        directions = decision.directions
        print(f"Contract: {contract.name}")
        print(f"Decision: {decision.decision}")
        print(f"Old pattern: {contract.old}")
        print(f"New pattern: {contract.new}")
        print(f"Domain pattern: {contract.domain if contract.domain is not None else '(all byte strings)'}")
        print(
            f"Policy: allow_narrowing={str(contract.allow_narrowing).lower()}, "
            f"allow_widening={str(contract.allow_widening).lower()}"
        )
        if contract.old_validator is not None:
            print(f"Validator adapters: old={contract.old_validator}, new={contract.new_validator}")
        for label, outcome, allowed in (
            ("OLD_ONLY", directions.first_only, contract.allow_narrowing),
            ("NEW_ONLY", directions.second_only, contract.allow_widening),
        ):
            if outcome.status == "FOUND":
                witness = outcome.witness or b""
                verdict = "allowed" if allowed else "NOT ALLOWED"
                print(f"{label}: {witness!r} ({len(witness)} byte{'s' if len(witness) != 1 else ''}) {verdict}")
            elif outcome.status == "NONE":
                print(f"{label}: NONE")
            else:
                print(f"{label}: UNDECIDED ({outcome.reason})")
        if decision.violations:
            print("Violation: " + ", ".join(decision.violations))
        for check in decision.execution_checks:
            print(
                f"Execution {check.direction}: {check.status} "
                f"(old={check.old_actual}, new={check.new_actual})"
                + (f" {check.detail}" if check.detail is not None else "")
            )
        if contract.old_validator is not None:
            if decision.conformance_divergences:
                item = decision.conformance_divergences[0]
                print(
                    f"Conformance: DIVERGENCE on probe {item.probe!r} "
                    f"after {decision.conformance_probes} probes: {item.detail}"
                )
            elif decision.conformance_probes == 0:
                print("Conformance: NO ELIGIBLE PROBES for the declared domain; no conformance evidence.")
            else:
                print(
                    f"Conformance: no divergence observed across "
                    f"{decision.conformance_probes} deterministic probes "
                    f"({decision.conformance_positive} accepted by a declared pattern; not a proof)."
                )
        if args.emit_test:
            print(f"Regression tests written: {args.emit_test}")
    return {"PASS": 0, "BLOCKED": 1, "UNDECIDED": 3, "MISMATCH": 5}[decision.decision]


if __name__ == "__main__":
    raise SystemExit(main())
