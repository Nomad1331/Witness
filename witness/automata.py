"""Thompson NFAs, deterministic subset search, and the public compare API."""

# The engine is deliberately small enough to audit:
# - A compiled NFA has one accepting state; epsilon edges are the only
#   zero-width transitions.
# - A deterministic state is a frozenset of NFA states closed under epsilon.
#   Its transition for a byte is the closure of every matching NFA successor.
# - The product contains only pairs reachable from the two start states.
#   Exhausting it proves equality; reaching one accepting and one rejecting
#   pair gives a witness. A pair is not accepted just because either side is.
# - Search order is part of the API: BFS distance first, then byte ascending.
# - Budgets are counters threaded through every row build and replay. If any
#   counter is about to exceed a limit, the search raises ResourceLimit and
#   the CLI maps it to UNDECIDED; exhaustion is never treated as equality.
# - A found path is replayed by _simulate before it becomes a public witness.
#   That simulator shares only the compiled NFA, not the search code path.
# - No operation depends on wall-clock time, hash iteration order, or locale.
#   This keeps the verdict and the shortest witness reproducible.

from __future__ import annotations

from array import array
from dataclasses import dataclass
from typing import Literal

from .errors import InternalInvariantError, ResourceLimit
from .limits import DEFAULT_LIMITS, Limits
from .parser import (
    ALL_BYTES,
    Alternation,
    CharSet,
    Concat,
    Empty,
    Node,
    Repeat,
    parse,
)


@dataclass(frozen=True, slots=True)
class NFA:
    eps: tuple[tuple[int, ...], ...]
    trans: tuple[tuple[tuple[int, int], ...], ...]
    start: int
    accept: int
    closures: tuple[int, ...]


@dataclass(frozen=True, slots=True)
class Stats:
    product_states: int
    transitions_checked: int
    dfa_states_first: int
    dfa_states_second: int
    nfa_states_first: int
    nfa_states_second: int


@dataclass(frozen=True, slots=True)
class Comparison:
    status: Literal["EQUIVALENT", "DIFFERENT"]
    witness: bytes | None = None
    accepted_by: Literal["first", "second"] | None = None
    stats: Stats | None = None


@dataclass(frozen=True, slots=True)
class ScopedSearch:
    """Result of searching for a distinguishing input inside a scope language."""

    status: Literal["FOUND", "NONE", "UNDECIDED"]
    witness: bytes | None = None
    accepted_by: Literal["first", "second"] | None = None
    product_states: int = 0
    transitions_checked: int = 0
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class DirectionOutcome:
    status: Literal["FOUND", "NONE", "UNDECIDED"]
    witness: bytes | None = None
    reason: str | None = None


@dataclass(frozen=True, slots=True)
class DirectionalSearch:
    """Shortest old-only and new-only witnesses in one or two product searches."""

    first_only: DirectionOutcome
    second_only: DirectionOutcome
    product_states: int = 0
    transitions_checked: int = 0


class _NFABuilder:
    def __init__(self, limits: Limits):
        self.limits = limits
        self.eps: list[list[int]] = []
        self.trans: list[list[tuple[int, int]]] = []

    def new_state(self) -> int:
        if len(self.eps) >= self.limits.max_nfa_states:
            raise ResourceLimit(
                f"NFA state budget exceeded ({self.limits.max_nfa_states})",
                resource="nfa_states",
            )
        self.eps.append([])
        self.trans.append([])
        return len(self.eps) - 1

    def _epsilon_fragment(self) -> tuple[int, int]:
        start = self.new_state()
        end = self.new_state()
        self.eps[start].append(end)
        return start, end

    def _compile(self, node: Node) -> tuple[int, int]:
        if isinstance(node, Empty):
            return self._epsilon_fragment()
        if isinstance(node, CharSet):
            start = self.new_state()
            end = self.new_state()
            self.trans[start].append((node.mask, end))
            return start, end
        if isinstance(node, Concat):
            return self._chain([self._compile(part) for part in node.parts])
        if isinstance(node, Alternation):
            start = self.new_state()
            end = self.new_state()
            for part in node.parts:
                part_start, part_end = self._compile(part)
                self.eps[start].append(part_start)
                self.eps[part_end].append(end)
            return start, end
        if isinstance(node, Repeat):
            return self._compile_repeat(node)
        raise InternalInvariantError(f"unknown AST node: {node!r}")

    def _compile_repeat(self, node: Repeat) -> tuple[int, int]:
        fragments: list[tuple[int, int]] = []
        for _ in range(node.low):
            fragments.append(self._compile(node.child))
        if node.high is None:
            fragments.append(self._star(node.child))
        else:
            for _ in range(node.high - node.low):
                fragments.append(self._optional(node.child))
        return self._chain(fragments)

    def _chain(self, fragments: list[tuple[int, int]]) -> tuple[int, int]:
        if not fragments:
            return self._epsilon_fragment()
        start, end = fragments[0]
        for next_start, next_end in fragments[1:]:
            self.eps[end].append(next_start)
            end = next_end
        return start, end

    def _star(self, child: Node) -> tuple[int, int]:
        start = self.new_state()
        end = self.new_state()
        child_start, child_end = self._compile(child)
        self.eps[start].extend((end, child_start))
        self.eps[child_end].extend((child_start, end))
        return start, end

    def _optional(self, child: Node) -> tuple[int, int]:
        start = self.new_state()
        end = self.new_state()
        child_start, child_end = self._compile(child)
        self.eps[start].extend((end, child_start))
        self.eps[child_end].append(end)
        return start, end


# Fixpoint over all NFA states: a DFA state's acceptance and transitions
# depend on the closure, and epsilon cycles must converge without recursion.
def _epsilon_closures(eps: list[list[int]]) -> tuple[int, ...]:
    closures: list[int] = []
    for origin in range(len(eps)):
        seen = 1 << origin
        stack = [origin]
        while stack:
            state = stack.pop()
            for target in eps[state]:
                bit = 1 << target
                if not seen & bit:
                    seen |= bit
                    stack.append(target)
        closures.append(seen)
    return tuple(closures)


def _compiled_nfa(ast: Node, limits: Limits) -> NFA:
    builder = _NFABuilder(limits)
    start, accept = builder._compile(ast)
    eps = builder.eps
    return NFA(
        eps=tuple(tuple(row) for row in eps),
        trans=tuple(tuple(row) for row in builder.trans),
        start=start,
        accept=accept,
        closures=_epsilon_closures(eps),
    )


def compile_ast(ast: Node, limits: Limits = DEFAULT_LIMITS) -> NFA:
    return _compiled_nfa(ast, limits)


def compile_pattern(pattern: str, limits: Limits = DEFAULT_LIMITS) -> NFA:
    return _compiled_nfa(parse(pattern, limits), limits)


def _closed_union(bits: int, closures: tuple[int, ...]) -> int:
    result = 0
    while bits:
        low = bits & -bits
        result |= closures[low.bit_length() - 1]
        bits -= low
    return result


# Deterministic work accounting, deliberately not a wall-clock timeout:
# the same input and caps must produce the same verdict on every machine.
class _WorkBudget:
    """A shared deterministic counter for the expensive NFA-subset work."""

    __slots__ = ("limit", "used")

    def __init__(self, limit: int):
        self.limit = limit
        self.used = 0

    def spend(self, units: int) -> None:
        self.used += units
        if self.used > self.limit:
            raise ResourceLimit(
                f"work-unit budget exceeded ({self.limit})",
                resource="work_units",
            )


# Independent membership simulator used to replay every reported witness.
# It walks state sets rather than the product path, so a search bug cannot
# silently certify its own witness.
def _simulate(nfa: NFA, data: bytes, work: _WorkBudget | None = None) -> bool:
    current = nfa.closures[nfa.start]
    accept_bit = 1 << nfa.accept
    for byte in data:
        destinations = 0
        states = current
        while states:
            if work is not None:
                work.spend(1)
            low = states & -states
            state = low.bit_length() - 1
            states -= low
            for labels, target in nfa.trans[state]:
                if (labels >> byte) & 1:
                    destinations |= 1 << target
        if not destinations:
            return False
        current = _closed_union(destinations, nfa.closures)
    return bool(current & accept_bit)


def matches(nfa: NFA, data: bytes) -> bool:
    """Independent NFA simulation of existential full-match acceptance."""

    return _simulate(nfa, data)


# Lazy subset construction: rows are built only for states reached by BFS.
# A row groups byte labels with the same target; 256 individual transitions
# would waste budget without changing the language.
class _DFA:
    """A lazily materialised deterministic automaton over subset states."""

    def __init__(self, nfa: NFA, max_states: int, work: _WorkBudget | None = None):
        if max_states < 1:
            raise ResourceLimit(
                f"DFA subset-state budget must be at least 1 (got {max_states})",
                resource="dfa_states",
            )
        self.nfa = nfa
        self.max_states = max_states
        self.work = work if work is not None else _WorkBudget(10**18)
        self.accept_bit = 1 << nfa.accept
        start = nfa.closures[nfa.start]
        self.state_bits: list[int] = [start]
        self.accepting: list[bool] = [bool(start & self.accept_bit)]
        self.ids: dict[int, int] = {start: 0}
        self.transitions: list[array | None] = [None]
        self.closure_cache: dict[int, int] = {0: 0}

    def _closure(self, bits: int) -> int:
        cached = self.closure_cache.get(bits)
        if cached is not None:
            return cached
        closed = _closed_union(bits, self.nfa.closures)
        self.closure_cache[bits] = closed
        return closed

    def _intern(self, bits: int) -> int:
        existing = self.ids.get(bits)
        if existing is not None:
            return existing
        if len(self.state_bits) >= self.max_states:
            raise ResourceLimit(
                f"DFA subset-state budget exceeded ({self.max_states})",
                resource="dfa_states",
            )
        state_id = len(self.state_bits)
        self.ids[bits] = state_id
        self.state_bits.append(bits)
        self.accepting.append(bool(bits & self.accept_bit))
        self.transitions.append(None)
        return state_id

    def ensure_transitions(self, state_id: int) -> array:
        existing = self.transitions[state_id]
        if existing is not None:
            return existing
        state_visits = self.state_bits[state_id].bit_count()
        # Merge transitions that share a byte-set label before touching bytes.
        # This is the same union-of-destinations operation, but it avoids
        # re-walking every NFA state for every one of the 256 bytes.
        targets_by_labels: dict[int, int] = {}
        states = self.state_bits[state_id]
        while states:
            low = states & -states
            state = low.bit_length() - 1
            states -= low
            for labels, target in self.nfa.trans[state]:
                targets_by_labels[labels] = targets_by_labels.get(labels, 0) | (1 << target)
        label_steps = sum(labels.bit_count() for labels in targets_by_labels)
        self.work.spend(state_visits + label_steps)
        destinations = [0] * 256
        for labels, targets in targets_by_labels.items():
            remaining = labels
            while remaining:
                byte_bit = remaining & -remaining
                destinations[byte_bit.bit_length() - 1] |= targets
                remaining -= byte_bit
        row = array("I")
        for byte in range(256):
            row.append(self._intern(self._closure(destinations[byte])))
        self.transitions[state_id] = row
        return row


def _verify_witness(
    nfa_first: NFA,
    nfa_second: NFA,
    dfa_first: _DFA,
    dfa_second: _DFA,
    first_state: int,
    second_state: int,
    witness: bytes,
    work: _WorkBudget | None = None,
) -> str:
    first_accepts = _simulate(nfa_first, witness, work)
    second_accepts = _simulate(nfa_second, witness, work)
    if first_accepts == second_accepts:
        raise InternalInvariantError("witness replay did not distinguish the two patterns")
    if first_accepts != dfa_first.accepting[first_state]:
        raise InternalInvariantError("witness disagrees with the first deterministic state")
    if second_accepts != dfa_second.accepting[second_state]:
        raise InternalInvariantError("witness disagrees with the second deterministic state")
    return "first" if first_accepts else "second"


# Product BFS: visit pairs in non-decreasing distance, try bytes ascending.
# That ordering makes the first separating successor shortest and, among
# equal-length witnesses, lexicographically first by unsigned byte value.
def compare_compiled(
    first_nfa: NFA,
    second_nfa: NFA,
    limits: Limits = DEFAULT_LIMITS,
) -> Comparison:
    """Compare two already-compiled patterns under the same limits."""

    if limits.max_product_states < 1:
        raise ResourceLimit(
            f"product-state budget must be at least 1 (got {limits.max_product_states})",
            resource="product_states",
        )
    if limits.max_work_units < 1:
        raise ResourceLimit(
            f"work-unit budget must be at least 1 (got {limits.max_work_units})",
            resource="work_units",
        )
    work = _WorkBudget(limits.max_work_units)
    first_dfa = _DFA(first_nfa, limits.max_dfa_states, work)
    second_dfa = _DFA(second_nfa, limits.max_dfa_states, work)

    first_accepts = first_dfa.accepting[0]
    second_accepts = second_dfa.accepting[0]
    if first_accepts != second_accepts:
        accepted_by = _verify_witness(
            first_nfa, second_nfa, first_dfa, second_dfa, 0, 0, b"", work
        )
        stats = Stats(
            product_states=1,
            transitions_checked=0,
            dfa_states_first=len(first_dfa.state_bits),
            dfa_states_second=len(second_dfa.state_bits),
            nfa_states_first=len(first_nfa.eps),
            nfa_states_second=len(second_nfa.eps),
        )
        return Comparison("DIFFERENT", b"", accepted_by, stats)

    visited: dict[tuple[int, int], int] = {(0, 0): 0}
    first_queue: list[int] = [0]
    second_queue: list[int] = [0]
    parents: list[int] = [-1]
    via: list[int] = [0]
    transitions_checked = 0

    index = 0
    while index < len(first_queue):
        first_state = first_queue[index]
        second_state = second_queue[index]
        first_row = first_dfa.ensure_transitions(first_state)
        second_row = second_dfa.ensure_transitions(second_state)
        for byte in range(256):
            next_first = first_row[byte]
            next_second = second_row[byte]
            transitions_checked += 1
            if first_dfa.accepting[next_first] != second_dfa.accepting[next_second]:
                path = bytearray((byte,))
                cursor = index
                while cursor != 0:
                    path.append(via[cursor])
                    cursor = parents[cursor]
                path.reverse()
                witness = bytes(path)
                accepted_by = _verify_witness(
                    first_nfa,
                    second_nfa,
                    first_dfa,
                    second_dfa,
                    next_first,
                    next_second,
                    witness,
                    work,
                )
                stats = Stats(
                    product_states=len(first_queue),
                    transitions_checked=transitions_checked,
                    dfa_states_first=len(first_dfa.state_bits),
                    dfa_states_second=len(second_dfa.state_bits),
                    nfa_states_first=len(first_nfa.eps),
                    nfa_states_second=len(second_nfa.eps),
                )
                return Comparison("DIFFERENT", witness, accepted_by, stats)
            pair = (next_first, next_second)
            if pair in visited:
                continue
            if len(first_queue) >= limits.max_product_states:
                raise ResourceLimit(
                    f"product-state budget exceeded ({limits.max_product_states})",
                    resource="product_states",
                )
            visited[pair] = len(first_queue)
            first_queue.append(next_first)
            second_queue.append(next_second)
            parents.append(index)
            via.append(byte)
        index += 1

    stats = Stats(
        product_states=len(first_queue),
        transitions_checked=transitions_checked,
        dfa_states_first=len(first_dfa.state_bits),
        dfa_states_second=len(second_dfa.state_bits),
        nfa_states_first=len(first_nfa.eps),
        nfa_states_second=len(second_nfa.eps),
    )
    return Comparison("EQUIVALENT", stats=stats)


def compare_patterns(
    first_pattern: str,
    second_pattern: str,
    limits: Limits = DEFAULT_LIMITS,
) -> Comparison:
    """Return EQUIVALENT or DIFFERENT, or raise PatternError / ResourceLimit."""

    first_nfa = compile_pattern(first_pattern, limits)
    second_nfa = compile_pattern(second_pattern, limits)
    return compare_compiled(first_nfa, second_nfa, limits)


def _verify_scoped_witness(
    first_nfa: NFA,
    second_nfa: NFA,
    scope_nfa: NFA,
    first_dfa: _DFA,
    second_dfa: _DFA,
    scope_dfa: _DFA,
    first_state: int,
    second_state: int,
    scope_state: int,
    witness: bytes,
    work: _WorkBudget,
) -> str:
    first_accepts = _simulate(first_nfa, witness, work)
    second_accepts = _simulate(second_nfa, witness, work)
    scope_accepts = _simulate(scope_nfa, witness, work)
    if not scope_accepts:
        raise InternalInvariantError("scope replay rejected the scoped witness")
    if first_accepts == second_accepts:
        raise InternalInvariantError("scoped witness replay did not distinguish the patterns")
    if first_accepts != first_dfa.accepting[first_state]:
        raise InternalInvariantError("scoped witness disagrees with the first deterministic state")
    if second_accepts != second_dfa.accepting[second_state]:
        raise InternalInvariantError("scoped witness disagrees with the second deterministic state")
    if scope_accepts != scope_dfa.accepting[scope_state]:
        raise InternalInvariantError("scoped witness disagrees with the scope deterministic state")
    return "first" if first_accepts else "second"


# The third DFA answers "is this distinguishing input actually accepted by
# the declared domain?" without altering the global verdict or exit code.
def find_scoped_witness(
    first_nfa: NFA,
    second_nfa: NFA,
    scope_nfa: NFA,
    limits: Limits = DEFAULT_LIMITS,
) -> ScopedSearch:
    """Find the shortest distinguishing input accepted by *scope_nfa*.

    This is a BFS over triples of deterministic states. It reports NONE only
    after exhausting the scoped product, and UNDECIDED if a budget is hit
    before that. Scope membership is part of the witness replay.
    """

    if limits.max_product_states < 1:
        return ScopedSearch("UNDECIDED", reason="product_states")
    if limits.max_work_units < 1:
        return ScopedSearch("UNDECIDED", reason="work_units")
    try:
        work = _WorkBudget(limits.max_work_units)
        first_dfa = _DFA(first_nfa, limits.max_dfa_states, work)
        second_dfa = _DFA(second_nfa, limits.max_dfa_states, work)
        scope_dfa = _DFA(scope_nfa, limits.max_dfa_states, work)
        if (
            scope_dfa.accepting[0]
            and first_dfa.accepting[0] != second_dfa.accepting[0]
        ):
            accepted_by = _verify_scoped_witness(
                first_nfa, second_nfa, scope_nfa,
                first_dfa, second_dfa, scope_dfa, 0, 0, 0, b"", work,
            )
            return ScopedSearch("FOUND", b"", accepted_by, product_states=1)

        visited: dict[tuple[int, int, int], int] = {(0, 0, 0): 0}
        first_queue = [0]
        second_queue = [0]
        scope_queue = [0]
        parents = [-1]
        via = [0]
        transitions_checked = 0
        index = 0
        while index < len(first_queue):
            first_state = first_queue[index]
            second_state = second_queue[index]
            scope_state = scope_queue[index]
            first_row = first_dfa.ensure_transitions(first_state)
            second_row = second_dfa.ensure_transitions(second_state)
            scope_row = scope_dfa.ensure_transitions(scope_state)
            for byte in range(256):
                next_first = first_row[byte]
                next_second = second_row[byte]
                next_scope = scope_row[byte]
                transitions_checked += 1
                if (
                    scope_dfa.accepting[next_scope]
                    and first_dfa.accepting[next_first] != second_dfa.accepting[next_second]
                ):
                    path = bytearray((byte,))
                    cursor = index
                    while cursor != 0:
                        path.append(via[cursor])
                        cursor = parents[cursor]
                    path.reverse()
                    witness = bytes(path)
                    accepted_by = _verify_scoped_witness(
                        first_nfa, second_nfa, scope_nfa,
                        first_dfa, second_dfa, scope_dfa,
                        next_first, next_second, next_scope, witness, work,
                    )
                    return ScopedSearch(
                        "FOUND",
                        witness,
                        accepted_by,
                        product_states=len(first_queue),
                        transitions_checked=transitions_checked,
                    )
                key = (next_first, next_second, next_scope)
                if key in visited:
                    continue
                if len(first_queue) >= limits.max_product_states:
                    raise ResourceLimit(
                        f"scope product-state budget exceeded ({limits.max_product_states})",
                        resource="product_states",
                    )
                visited[key] = len(first_queue)
                first_queue.append(next_first)
                second_queue.append(next_second)
                scope_queue.append(next_scope)
                parents.append(index)
                via.append(byte)
            index += 1
        return ScopedSearch(
            "NONE",
            product_states=len(first_queue),
            transitions_checked=transitions_checked,
        )
    except ResourceLimit as error:
        return ScopedSearch("UNDECIDED", reason=error.resource)


def _undecided_directions(reason: str) -> DirectionalSearch:
    outcome = DirectionOutcome("UNDECIDED", reason=reason)
    return DirectionalSearch(outcome, outcome)


# Record the first shortlex witness for each direction independently. If a
# budget ends the search after one direction is found, keep that result and
# report only the unresolved side as UNDECIDED.
def find_directional_witnesses(
    first_nfa: NFA,
    second_nfa: NFA,
    scope_nfa: NFA | None = None,
    limits: Limits = DEFAULT_LIMITS,
) -> DirectionalSearch:
    """Find the shortest first-only and second-only witnesses independently.

    With no scope this is a pair-product BFS. With a scope it is the triple
    product used by scoped witnesses. The first discovery in BFS shortlex
    order for each direction is that direction's answer. A direction may be
    FOUND, NONE (after exhaustion), or UNDECIDED if a budget blocks it; the
    other direction's result is preserved.
    """

    if limits.max_product_states < 1:
        return _undecided_directions("product_states")
    if limits.max_work_units < 1:
        return _undecided_directions("work_units")

    work = _WorkBudget(limits.max_work_units)
    first_record: tuple[bytes, int, int, int] | None = None
    second_record: tuple[bytes, int, int, int] | None = None
    cap_reason: str | None = None
    state_count = 0
    transitions_checked = 0
    first_dfa = second_dfa = scope_dfa = None
    try:
        first_dfa = _DFA(first_nfa, limits.max_dfa_states, work)
        second_dfa = _DFA(second_nfa, limits.max_dfa_states, work)
        if scope_nfa is not None:
            scope_dfa = _DFA(scope_nfa, limits.max_dfa_states, work)
        first_queue = [0]
        second_queue = [0]
        scope_queue = [0] if scope_dfa is not None else []
        parents = [-1]
        via = [0]
        visited = {(0, 0, 0) if scope_dfa is not None else (0, 0): 0}
        state_count = 1

        def record_witness(
            witness: bytes,
            first_state: int,
            second_state: int,
            scope_state: int,
        ) -> bool:
            nonlocal first_record, second_record
            if scope_dfa is not None and not scope_dfa.accepting[scope_state]:
                return False
            first_accepts = first_dfa.accepting[first_state]
            second_accepts = second_dfa.accepting[second_state]
            if first_accepts and not second_accepts and first_record is None:
                first_record = (witness, first_state, second_state, scope_state)
            elif second_accepts and not first_accepts and second_record is None:
                second_record = (witness, first_state, second_state, scope_state)
            return first_record is not None and second_record is not None

        record_witness(b"", 0, 0, 0)
        index = 0
        while index < len(first_queue) and not (first_record and second_record):
            first_state = first_queue[index]
            second_state = second_queue[index]
            first_row = first_dfa.ensure_transitions(first_state)
            second_row = second_dfa.ensure_transitions(second_state)
            scope_row = (
                scope_dfa.ensure_transitions(scope_queue[index])
                if scope_dfa is not None
                else None
            )
            for byte in range(256):
                next_first = first_row[byte]
                next_second = second_row[byte]
                next_scope = scope_row[byte] if scope_row is not None else 0
                transitions_checked += 1
                if scope_dfa is None or scope_dfa.accepting[next_scope]:
                    if first_dfa.accepting[next_first] != second_dfa.accepting[next_second]:
                        path = bytearray((byte,))
                        cursor = index
                        while cursor != 0:
                            path.append(via[cursor])
                            cursor = parents[cursor]
                        path.reverse()
                        if record_witness(bytes(path), next_first, next_second, next_scope):
                            break
                key = (
                    (next_first, next_second, next_scope)
                    if scope_dfa is not None
                    else (next_first, next_second)
                )
                if key in visited:
                    continue
                if len(first_queue) >= limits.max_product_states:
                    raise ResourceLimit(
                        f"directional product-state budget exceeded ({limits.max_product_states})",
                        resource="product_states",
                    )
                visited[key] = len(first_queue)
                first_queue.append(next_first)
                second_queue.append(next_second)
                if scope_dfa is not None:
                    scope_queue.append(next_scope)
                parents.append(index)
                via.append(byte)
                state_count = len(first_queue)
            index += 1
    except ResourceLimit as error:
        cap_reason = error.resource

    def outcome(
        record: tuple[bytes, int, int, int] | None,
        expected_side: Literal["first", "second"],
    ) -> DirectionOutcome:
        if record is not None:
            witness, first_state, second_state, scope_state = record
            # Each FOUND direction gets its own fresh replay budget. A shared
            # remaining budget let a longer allowed witness consume the work
            # before a shorter disallowed witness was verified, wrongly
            # demoting a proven policy violation to UNDECIDED.
            verify_work = _WorkBudget(limits.max_work_units)
            try:
                if scope_dfa is not None:
                    actual = _verify_scoped_witness(
                        first_nfa, second_nfa, scope_nfa,
                        first_dfa, second_dfa, scope_dfa,
                        first_state, second_state, scope_state, witness, verify_work,
                    )
                else:
                    actual = _verify_witness(
                        first_nfa, second_nfa,
                        first_dfa, second_dfa,
                        first_state, second_state, witness, verify_work,
                    )
            except ResourceLimit as error:
                return DirectionOutcome("UNDECIDED", reason=error.resource)
            if actual != expected_side:
                raise InternalInvariantError("directional witness has the wrong accepting side")
            return DirectionOutcome("FOUND", witness)
        if cap_reason is not None:
            return DirectionOutcome("UNDECIDED", reason=cap_reason)
        return DirectionOutcome("NONE")

    return DirectionalSearch(
        outcome(first_record, "first"),
        outcome(second_record, "second"),
        product_states=state_count,
        transitions_checked=transitions_checked,
    )
