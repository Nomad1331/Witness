"""Error types shared by the parser, automata engine and CLI."""


class WitnessError(Exception):
    """Base class for expected Witness outcomes that stop a comparison."""


class PatternError(WitnessError):
    """A pattern is malformed or uses syntax outside the supported fragment."""

    def __init__(self, message: str, *, column: int | None = None, code: str = "INVALID"):
        super().__init__(message)
        self.message = message
        self.column = column
        self.code = code.upper()


class ResourceLimit(WitnessError):
    """A declared deterministic budget was reached before a verdict."""

    def __init__(self, message: str, *, resource: str = "unknown"):
        super().__init__(message)
        self.message = message
        self.resource = resource


class InternalInvariantError(WitnessError):
    """An internal consistency check failed. This is a bug in Witness."""

    def __init__(self, message: str):
        super().__init__(message)
        self.message = message

