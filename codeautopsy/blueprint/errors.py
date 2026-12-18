"""blueprint/errors.py — everything that can go wrong with a blueprint, as one exception family."""


class BlueprintError(Exception):
    """Base class: no usable blueprint."""


class BlueprintSourceError(BlueprintError):
    """A required input artifact is missing, unreadable or of another schema version."""


class BlueprintValidationError(BlueprintError):
    """The built document contradicts its sources (broken reference, impossible line range ...)."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__(f"{len(issues)} validation issue(s); first: {issues[0]}")


class BlueprintVersionError(BlueprintError):
    """The stored blueprint has another schema version or no longer matches the artifacts next to it."""
