"""Validate AI summaries and anchor their annotations to supplied positions."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence

from .models import AnalysisContext, MapAnnotation, PositionObservation


def annotation_from_model_response(
    context: AnalysisContext,
    response: Mapping[str, object],
    observations: Sequence[PositionObservation],
) -> MapAnnotation:
    """Validate a model response and derive its pin from cited observations.

    Expected response fields are ``label``, ``summary``, ``confidence``, and
    ``evidence_ids``. Coordinates and map IDs are deliberately not accepted
    from the model.
    """

    context = AnalysisContext(context)
    if any(key in response for key in ("x", "y", "map_id", "mapId", "coordinates", "position")):
        raise ValueError("model responses cannot choose coordinates or map identity")

    label = response.get("label")
    summary = response.get("summary")
    confidence = response.get("confidence")
    evidence_ids_value = response.get("evidence_ids")
    if not isinstance(label, str) or not label.strip():
        raise ValueError("label must be a non-empty string")
    if not isinstance(summary, str) or not summary.strip():
        raise ValueError("summary must be a non-empty string")
    if isinstance(confidence, bool) or not isinstance(confidence, (int, float)):
        raise ValueError("confidence must be a number between 0 and 1")
    if not math.isfinite(confidence) or not 0 <= confidence <= 1:
        raise ValueError("confidence must be a number between 0 and 1")
    if (
        not isinstance(evidence_ids_value, list)
        or not evidence_ids_value
        or any(not isinstance(evidence_id, str) for evidence_id in evidence_ids_value)
    ):
        raise ValueError("evidence_ids must be a non-empty list of strings")
    if len(set(evidence_ids_value)) != len(evidence_ids_value):
        raise ValueError("evidence_ids must be unique")

    available = {observation.evidence_id: observation for observation in observations}
    if len(available) != len(observations):
        raise ValueError("supplied evidence IDs must be unique")
    if any(evidence_id not in available for evidence_id in evidence_ids_value):
        raise ValueError("response cites evidence that was not supplied")
    cited = [available[evidence_id] for evidence_id in evidence_ids_value]
    if any(observation.context is not context for observation in cited):
        raise ValueError("all cited evidence must match the requested context")
    map_ids = {observation.map_id for observation in cited}
    if len(map_ids) != 1:
        raise ValueError("all cited evidence must belong to one map")

    medoid = min(
        cited,
        key=lambda candidate: (
            sum(
                (candidate.x - other.x) ** 2 + (candidate.y - other.y) ** 2
                for other in cited
            ),
            candidate.evidence_id,
        ),
    )
    return MapAnnotation(
        map_id=medoid.map_id,
        context=context,
        x=medoid.x,
        y=medoid.y,
        label=label.strip(),
        summary=summary.strip(),
        confidence=float(confidence),
        evidence_ids=tuple(evidence_ids_value),
    )