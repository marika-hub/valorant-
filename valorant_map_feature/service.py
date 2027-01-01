"""The interface a host application uses: GRID files in, map annotations out."""

from __future__ import annotations

import threading
from collections import Counter
from pathlib import Path

from .ai import AIClient, describe_pattern, narrate_patterns, read_patterns
from .analysis import find_patterns
from .grid_source import GridImport, find_ability_supplement, import_grid_lines, list_grid_files, read_grid_file
from .maps import MapDefinition, find_map, load_maps
from .models import AnalysisContext, MapAnnotation
from .sample import sample_ability_lines, sample_lines

CLUSTER_METRES = 5.0
MAX_PATTERNS = 12


class MapService:
    def __init__(
        self, data_dir: Path | str, *, reader: AIClient | None = None, narrator: AIClient | None = None
    ) -> None:
        self.data_dir = Path(data_dir)
        self.reader = reader
        self.narrator = narrator
        self._cache: dict[Path, tuple[tuple[int, int, int | None, int | None], GridImport]] = {}
        self._lock = threading.Lock()

    def maps(self) -> list[dict[str, object]]:
        return [item.as_dict() for item in load_maps()]

    def analyze(
        self,
        map_name: str,
        context: AnalysisContext | str,
        *,
        player_id: str | None = None,
        side: str | None = None,
        use_ai: bool = False,
    ) -> dict[str, object]:
        """Return the map, its annotations and an account of the data used."""

        map_definition = _require_map(map_name)
        context = AnalysisContext(context)
        imports, warnings = self._load()
        is_sample = not imports and not warnings
        if is_sample:
            imports = [import_grid_lines(sample_lines(map_definition), sample_ability_lines(map_definition))]

        observations = [
            item
            for imported in imports
            for item in imported.observations
            if item.map_id == map_definition.map_id and item.context is context
        ]
        players = {item.player_id: item.player_name or item.player_id for item in observations}
        selected = [
            item
            for item in observations
            if (not player_id or item.player_id == player_id) and (not side or item.side == side)
        ]
        radius = map_definition.image_distance(1.5 if context is AnalysisContext.OPERATOR_HOLD else CLUSTER_METRES)
        all_patterns = find_patterns(context, selected, radius=radius)
        patterns = all_patterns[:MAX_PATTERNS]
        annotations, ai_warnings = self._annotate(map_definition, context, patterns, radius, use_ai)
        if len(all_patterns) > MAX_PATTERNS:
            ai_warnings.append(
                f"Only the first {MAX_PATTERNS} findings are shown; narrow the player or side filter to see others."
            )

        invalid = [imported.series_id for imported in imports if imported.valid is False]
        if invalid:
            warnings.append(f"GRID marks these series as not valid: {', '.join(invalid)}")
        skipped: Counter[str] = Counter()
        for imported in imports:
            skipped.update(imported.skipped)
        return {
            **map_definition.as_dict(),
            "context": context.value,
            "annotations": [item.as_dict() for item in annotations],
            "players": [
                {"id": key, "name": name} for key, name in sorted(players.items(), key=lambda item: str(item[1]))
            ],
            "source": {
                "sample": is_sample,
                "series": len(imports),
                "rounds": len({item.round_id for item in selected}),
                "observations": len(selected),
                "skipped": dict(skipped),
            },
            "warnings": warnings + ai_warnings,
        }

    def _annotate(self, map_definition, context, patterns, radius, use_ai):
        warnings = []
        chosen = [(item, None) for item in patterns]
        texts: dict[str, tuple[str, str]] = {}
        if use_ai and patterns:
            if self.reader is None or self.narrator is None:
                warnings.append("AI is not configured, so the calculated results are shown.")
            else:
                # Provider and validation failures must not hide the calculated results.
                try:
                    chosen = read_patterns(self.reader, context, map_definition.name, patterns)
                except Exception as error:
                    warnings.append(f"Reader AI result not used: {error}")
                if chosen:
                    try:
                        texts = narrate_patterns(
                            self.narrator, context, map_definition.name, [item for item, _ in chosen]
                        )
                    except Exception as error:
                        warnings.append(f"Narrator AI result not used: {error}")

        annotations = []
        for pattern, confidence in chosen:
            label, summary = texts.get(pattern.pattern_id) or describe_pattern(pattern)
            pin = pattern.pin
            annotations.append(
                MapAnnotation(
                    map_id=pin.map_id,
                    context=context,
                    x=pin.x,
                    y=pin.y,
                    label=label,
                    summary=summary,
                    confidence=confidence,
                    evidence_ids=tuple(item.evidence_id for item in pattern.evidence),
                    callout=pin.callout,
                    radius=None if pattern.start or context is AnalysisContext.OPERATOR_HOLD else radius,
                    path=((pattern.start.x, pattern.start.y), (pin.x, pin.y)) if pattern.start else (),
                    facts=pattern.facts(),
                    direction=pin.direction,
                    spread=(
                        min(35, max(8, pattern.facts().get("direction_spread_degrees", 0) + 5))
                        if pin.direction is not None
                        else None
                    ),
                )
            )
        return annotations, warnings

    def _load(self) -> tuple[list[GridImport], list[str]]:
        imports, warnings = [], []
        with self._lock:
            for path in list_grid_files(self.data_dir):
                series_id = path.name.removeprefix("events_").split("_", 1)[0]
                ability_path = find_ability_supplement(self.data_dir, series_id)
                stamp = _file_stamp(path, ability_path)
                cached = self._cache.get(path)
                if cached is None or cached[0] != stamp:
                    try:
                        cached = (stamp, read_grid_file(path, ability_path))
                    except Exception as error:
                        warnings.append(f"Could not read {path.name}: {error}")
                        continue
                    self._cache[path] = cached
                imports.append(cached[1])
                if ability_path is None:
                    warnings.append(
                        f"No ability supplement for series {series_id}; stationary 3-second Operator holds cannot be inferred."
                    )
        return imports, warnings


def pin_from_coordinates(
    map_name: str,
    world_x: float,
    world_y: float,
    *,
    label: str,
    summary: str = "",
    context: AnalysisContext | str = AnalysisContext.OPERATOR_HOLD,
) -> MapAnnotation:
    """Highlight GRID coordinates supplied by another AI or tool.

    The conversion is exact, but the claim itself is not checked against match
    data, so the annotation carries no evidence and no confidence.
    """

    map_definition = _require_map(map_name)
    x, y = map_definition.to_image(world_x, world_y)
    return MapAnnotation(
        map_id=map_definition.map_id,
        context=AnalysisContext(context),
        x=x,
        y=y,
        label=label,
        summary=summary,
        confidence=None,
        evidence_ids=(),
        callout=map_definition.nearest_callout(world_x, world_y).label,
        radius=(
            None
            if AnalysisContext(context) is AnalysisContext.OPERATOR_HOLD
            else map_definition.image_distance(2)
        ),
    )


def _require_map(name: str) -> MapDefinition:
    found = find_map(name)
    if found is None:
        raise ValueError(f"unknown map: {name}")
    return found


def _file_stamp(path: Path, ability_path: Path | None) -> tuple[int, int, int | None, int | None]:
    details = path.stat()
    if ability_path is None:
        return details.st_mtime_ns, details.st_size, None, None
    ability_details = ability_path.stat()
    return details.st_mtime_ns, details.st_size, ability_details.st_mtime_ns, ability_details.st_size
