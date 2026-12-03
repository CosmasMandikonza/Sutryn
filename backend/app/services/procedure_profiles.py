from __future__ import annotations

"""
Versioned procedure activity profiles (Issue #8 / implementation contract §3).

A profile is EXPLICITLY selected per processing request — never inferred from
filenames. Each profile enumerates the coarse, non-clinical task activities that
the deterministic state reducer may derive for that procedure type. No fixed
activity ordering, no success inference, no clinical semantics.

The reducer may ONLY ever emit these coarse activity labels (or explicit
`unknown` / `uncertain` states). Activities outside a profile's allowed set are
rejected during observation validation.
"""

from dataclasses import dataclass, field


@dataclass(frozen=True)
class ProcedureProfile:
    id: str
    version: str
    allowed_activities: tuple[str, ...]
    min_supporting: int = 2
    description: str = ""


PROCEDURE_PROFILES: dict[str, ProcedureProfile] = {
    "generic_simulation": ProcedureProfile(
        id="generic_simulation",
        version="1.0.0",
        allowed_activities=("object_manipulation", "instrument_handling", "visual_inspection", "unknown"),
        min_supporting=2,
        description=(
            "Generic simulation/education fallback profile. Coarse non-clinical activities only; "
            "no procedural phase ordering and no success inference."
        ),
    ),
    "peg_transfer": ProcedureProfile(
        id="peg_transfer",
        version="1.0.0",
        allowed_activities=("object_manipulation", "object_transport", "object_release", "unknown"),
        min_supporting=2,
        description=(
            "Box-trainer peg transfer profile. Coarse activities: object manipulation, transport, "
            "release. Never assumes fixed ordering, completion, or skill outcome."
        ),
    ),
    "suture_and_knot": ProcedureProfile(
        id="suture_and_knot",
        version="1.0.0",
        allowed_activities=("needle_handling", "thread_manipulation", "unknown"),
        min_supporting=2,
        description=(
            "Suturing training profile. Coarse visible activities: needle handling, thread "
            "manipulation. Never infers knot quality, closure, or clinical outcome."
        ),
    ),
}

DEFAULT_PROFILE_ID = "generic_simulation"

# Prompt/schema version for temporal window inference (bump when the grounded
# prompt or response schema changes so persisted observations stay auditable).
TEMPORAL_PROMPT_VERSION = "temporal-window-v1"
# Processing pipeline version (bump when window planning/validation logic changes).
TEMPORAL_PROCESSING_VERSION = "1.0.0"


def get_profile(profile_id: str | None) -> ProcedureProfile:
    """Resolve an explicitly requested profile id; unknown ids fall back to the generic profile."""
    if profile_id and profile_id in PROCEDURE_PROFILES:
        return PROCEDURE_PROFILES[profile_id]
    return PROCEDURE_PROFILES[DEFAULT_PROFILE_ID]
