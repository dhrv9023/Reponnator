"""
blueprint — RepoBlueprint, the single structured description of an analysed repository (Phase 3).

    from blueprint import build_and_save, load_blueprint
    bp = load_blueprint(Path("data/repos/owner__name"))

Reading order: ``models`` (what it contains), ``sources`` (what it is made from), ``components`` and ``builder`` (how),
``validator`` (how we know the references are right), ``store`` (reading and writing).  Documentation:
project-records/REPO_BLUEPRINT.md.
"""

from blueprint.builder import build
from blueprint.errors import BlueprintError, BlueprintSourceError, BlueprintValidationError, BlueprintVersionError
from blueprint.models import BLUEPRINT_SCHEMA_VERSION, RepoBlueprint
from blueprint.store import BLUEPRINT_PATH, blueprint_status, build_and_save, is_current, load_blueprint
from blueprint.validator import validate

__all__ = ["BLUEPRINT_PATH", "BLUEPRINT_SCHEMA_VERSION", "BlueprintError", "BlueprintSourceError", "BlueprintValidationError", "BlueprintVersionError",
           "RepoBlueprint", "blueprint_status", "build", "build_and_save", "is_current", "load_blueprint", "validate"]
