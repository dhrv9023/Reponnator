"""architecture/errors.py — why a view cannot be shown."""


class ArchitectureError(Exception):
    """Base class."""


class ViewIntegrityError(ArchitectureError):
    """A builder produced a view that contradicts the blueprint.  Such a view is never returned."""

    def __init__(self, issues: list[str]):
        self.issues = issues
        super().__init__(f"{len(issues)} integrity issue(s); first: {issues[0]}")


class UnknownItemError(ArchitectureError):
    """The requested view, entry point, node, edge or evidence id does not exist."""
