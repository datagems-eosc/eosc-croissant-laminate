"""Validation against the Croissant specification, using mlcroissant.

mlcroissant is an optional dependency: ``pip install croissant-laminate[validate]``.
"""

from dataclasses import dataclass, field


class ValidatorUnavailable(RuntimeError):
    pass


@dataclass
class ValidationReport:
    errors: list = field(default_factory=list)
    warnings: list = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.errors


def is_available() -> bool:
    try:
        import mlcroissant  # noqa: F401
    except ImportError:
        return False
    return True


def validate_profile(profile: dict) -> ValidationReport:
    try:
        import mlcroissant as mlc
    except ImportError as e:
        raise ValidatorUnavailable(
            "Validation needs mlcroissant: pip install 'croissant-laminate[validate]'"
        ) from e

    ctx = mlc.Context()
    try:
        mlc.Metadata.from_json(ctx=ctx, json_=profile)
    except Exception as e:  # noqa: BLE001 - mlcroissant raises on some malformed input
        return ValidationReport(errors=[f"{type(e).__name__}: {e}"])
    return ValidationReport(errors=sorted(ctx.issues.errors), warnings=sorted(ctx.issues.warnings))
