"""Shared, framework-independent data models for the map feature."""

from __future__ import annotations

import math
from dataclasses import dataclass, field
from enum import Enum


class AnalysisContext(str, Enum):
    OPERATOR_HOLD = "operator_hold"
    ROTATION = "rotation"
    SITE_DEFENSE = "site_defense"


@dataclass(frozen=True, slots=True)
class PositionObservation:
    """One position supplied by an authorized match-data or manual-tagging source.

    ``x`` and ``y`` are normalized image coordinates: zero is the left/top edge,
    and one is the right/bottom edge. Coordinates must already be calibrated to
    the exact map image that will be rendered.
    """

    evidence_id: str
    map_id: str
    context: AnalysisContext
    x: float
    y: float
    round_id: str
    player_id: str | None = None
    agent: str | None = None
    weapon: str | None = None
    site: str | None = None
    timestamp: str | None = None
    player_name: str | None = None
    side: str | None = None
    callout: str | None = None
    seconds: float | None = None
    event: str | None = None
    direction: float | None = None
    hold_seconds: float | None = None

    def __post_init__(self) -> None:
        for field_name in ("evidence_id", "map_id", "round_id"):
            value = getattr(self, field_name)
            if not isinstance(value, str) or not value.strip():
                raise ValueError(f"{field_name} must be a non-empty string")

        if not isinstance(self.context, AnalysisContext):
            object.__setattr__(self, "context", AnalysisContext(self.context))

        for field_name in ("x", "y"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, (int, float)):
                raise ValueError(f"{field_name} must be a number")
            if not math.isfinite(value) or not 0 <= value <= 1:
                raise ValueError(f"{field_name} must be finite and between 0 and 1")

        if self.direction is not None and (
            isinstance(self.direction, bool)
            or not isinstance(self.direction, (int, float))
            or not math.isfinite(self.direction)
            or not 0 <= self.direction < 360
        ):
            raise ValueError("direction must be between 0 and 360 degrees")
        if self.hold_seconds is not None and (
            isinstance(self.hold_seconds, bool)
            or not isinstance(self.hold_seconds, (int, float))
            or not math.isfinite(self.hold_seconds)
            or self.hold_seconds < 0
        ):
            raise ValueError("hold_seconds must be a finite non-negative number")


@dataclass(frozen=True, slots=True)
class GridDefinition:
    """Optional rectangular grid calibration for converting cells to image points."""

    map_id: str
    columns: int
    rows: int

    def __post_init__(self) -> None:
        if not isinstance(self.map_id, str) or not self.map_id.strip():
            raise ValueError("map_id must be a non-empty string")
        if isinstance(self.columns, bool) or not isinstance(self.columns, int) or self.columns < 1:
            raise ValueError("columns must be a positive integer")
        if isinstance(self.rows, bool) or not isinstance(self.rows, int) or self.rows < 1:
            raise ValueError("rows must be a positive integer")


@dataclass(frozen=True, slots=True)
class MapAnnotation:
    """A display-ready annotation whose pin is anchored to supplied evidence."""

    map_id: str
    context: AnalysisContext
    x: float
    y: float
    label: str
    summary: str
    confidence: float | None
    evidence_ids: tuple[str, ...]
    callout: str | None = None
    radius: float | None = None
    path: tuple[tuple[float, float], ...] = ()
    facts: dict[str, object] = field(default_factory=dict)
    direction: float | None = None
    spread: float | None = None

    def as_dict(self) -> dict[str, object]:
        return {
            "mapId": self.map_id,
            "context": self.context.value,
            "x": self.x,
            "y": self.y,
            "label": self.label,
            "summary": self.summary,
            "confidence": self.confidence,
            "evidenceIds": list(self.evidence_ids),
            "callout": self.callout,
            "radius": self.radius,
            "path": [{"x": x, "y": y} for x, y in self.path],
            "direction": self.direction,
            "spread": self.spread,
            "facts": self.facts,
        }