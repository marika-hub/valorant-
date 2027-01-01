"""Context-specific, minimal evidence packets for pluggable AI providers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .models import AnalysisContext, PositionObservation


@dataclass(frozen=True, slots=True)
class ContextProfile:
    instruction: str
    fields: tuple[str, ...]
    required_weapon: str | None = None


CONTEXT_PROFILES: dict[AnalysisContext, ContextProfile] = {
    AnalysisContext.OPERATOR_HOLD: ContextProfile(
        instruction=(
            "Describe observed Operator firing positions and stationary angle holds lasting more than 3 seconds. "
            "A hold is inferred only from nearby, same-direction position and aim samples. Use only supplied "
            "evidence; do not invent coordinates, weapon ownership, or a more precise duration than the facts give."
        ),
        fields=("evidence_id", "map_id", "round_id", "player_id", "agent", "weapon", "x", "y", "direction", "hold_seconds"),
        required_weapon="operator",
    ),
    AnalysisContext.ROTATION: ContextProfile(
        instruction=(
            "Describe observed rotations using the supplied time-ordered positions and "
            "sites. Do not infer movement between observations or invent a route."
        ),
        fields=("evidence_id", "map_id", "round_id", "player_id", "agent", "site", "timestamp", "x", "y"),
    ),
    AnalysisContext.SITE_DEFENSE: ContextProfile(
        instruction=(
            "Summarize observed defensive positions by site and round. Use only supplied "
            "evidence and do not infer an exact position when coordinates are missing."
        ),
        fields=("evidence_id", "map_id", "round_id", "player_id", "agent", "site", "x", "y"),
    ),
}


def build_context_input(
    context: AnalysisContext,
    observations: Iterable[PositionObservation],
    *,
    map_id: str | None = None,
) -> dict[str, object]:
    """Build a small, context-filtered payload suitable for an AI adapter.

    This function does not call a model or send data anywhere. The host
    application chooses its provider and controls whether an AI call is made.
    """

    context = AnalysisContext(context)
    profile = CONTEXT_PROFILES[context]
    selected = [
        observation
        for observation in observations
        if observation.context is context
        and (map_id is None or observation.map_id == map_id)
        and (
            profile.required_weapon is None
            or (observation.weapon or "").strip().casefold() == profile.required_weapon
        )
    ]
    if context is AnalysisContext.ROTATION:
        selected.sort(
            key=lambda observation: (
                observation.timestamp is None,
                observation.timestamp or "",
                observation.round_id,
                observation.evidence_id,
            )
        )
    evidence = [
        {field: getattr(observation, field) for field in profile.fields}
        for observation in selected
    ]
    return {
        "context": context.value,
        "instruction": profile.instruction,
        "evidence": evidence,
    }