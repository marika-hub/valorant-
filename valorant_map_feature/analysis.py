"""Deterministic detection of repeated positions and rotations."""

from __future__ import annotations

import math
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass, replace
from statistics import median
from typing import Iterable

from .models import AnalysisContext, PositionObservation


@dataclass(frozen=True, slots=True)
class HoldCluster:
    map_id: str
    player_id: str | None
    x: float
    y: float
    evidence_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class PositionPattern:
    """A repeated behaviour whose pin is an observed position."""

    pattern_id: str
    context: AnalysisContext
    pin: PositionObservation
    evidence: tuple[PositionObservation, ...]
    rounds: int
    rounds_observed: int
    start: PositionObservation | None = None

    def facts(self) -> dict[str, object]:
        """Return the words and numbers an AI may use to describe the pattern."""

        facts: dict[str, object] = {
            "player": self.pin.player_name or self.pin.player_id,
            "agent": self.pin.agent,
            "side": self.pin.side,
            "location": self.pin.callout,
            "rounds": self.rounds,
            "rounds_observed": self.rounds_observed,
            "observations": len(self.evidence),
        }
        if self.start is not None:
            facts["from_location"] = self.start.callout
        seconds = [item.seconds for item in self.evidence if item.seconds is not None]
        if seconds:
            facts["median_seconds_into_round"] = round(median(seconds))
        directions = [item.direction for item in self.evidence if item.direction is not None]
        if directions:
            facts["direction_degrees"] = round(self.pin.direction or 0)
            facts["direction_spread_degrees"] = round(
                max(_angle_difference(self.pin.direction or 0, direction) for direction in directions)
            )
        holds = [item.hold_seconds for item in self.evidence if item.hold_seconds is not None]
        if holds:
            facts["max_hold_seconds"] = round(max(holds), 1)
        return facts


def medoid(points: Sequence[PositionObservation]) -> PositionObservation:
    """Return the observed point closest to all the others."""

    return min(
        points,
        key=lambda candidate: (
            sum((candidate.x - other.x) ** 2 + (candidate.y - other.y) ** 2 for other in points),
            candidate.evidence_id,
        ),
    )


def cluster_positions(
    points: Iterable[PositionObservation], *, radius: float, minimum_rounds: int
) -> list[list[PositionObservation]]:
    """Group nearby points, largest group first, using each point at most once.

    Size is counted in distinct rounds, so several shots from one spot in a
    single round do not look like a repeated habit.
    """

    if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or radius < 0:
        raise ValueError("radius must be finite and non-negative")
    if isinstance(minimum_rounds, bool) or not isinstance(minimum_rounds, int) or minimum_rounds < 1:
        raise ValueError("minimum_rounds must be a positive integer")

    items = sorted(points, key=lambda point: point.evidence_id)
    neighbours = [
        {
            index
            for index, point in enumerate(items)
            if math.hypot(point.x - center.x, point.y - center.y) <= radius
        }
        for center in items
    ]
    clusters = []
    while neighbours:
        best = max(neighbours, key=lambda group: (len({items[index].round_id for index in group}), len(group)))
        if len({items[index].round_id for index in best}) < minimum_rounds:
            break
        used = set(best)
        clusters.append([items[index] for index in sorted(used)])
        neighbours = [group - used for group in neighbours]
    return clusters


def find_repeated_operator_holds(
    observations: Iterable[PositionObservation],
    *,
    radius: float = 0.035,
    minimum_observations: int = 2,
) -> tuple[HoldCluster, ...]:
    """Find Operator holds repeated in ``minimum_observations`` distinct rounds."""

    groups: dict[tuple[str, str | None], list[PositionObservation]] = defaultdict(list)
    for observation in observations:
        if _is_operator_hold(observation):
            groups[(observation.map_id, observation.player_id)].append(observation)

    result = []
    for (map_id, player_id), points in sorted(groups.items(), key=lambda item: (item[0][0], item[0][1] or "")):
        for cluster in cluster_positions(points, radius=radius, minimum_rounds=minimum_observations):
            pin = medoid(cluster)
            result.append(
                HoldCluster(map_id, player_id, pin.x, pin.y, tuple(item.evidence_id for item in cluster))
            )
    return tuple(result)


def find_patterns(
    context: AnalysisContext,
    observations: Iterable[PositionObservation],
    *,
    radius: float,
    minimum_rounds: int = 2,
) -> list[PositionPattern]:
    """Find the patterns for one context on one map, most repeated first."""

    context = AnalysisContext(context)
    groups: dict[tuple[str, str | None, str | None], list[PositionObservation]] = defaultdict(list)
    for item in observations:
        if item.context is context and (context is not AnalysisContext.OPERATOR_HOLD or _is_operator_hold(item)):
            groups[(item.map_id, item.player_id, item.side)].append(item)

    found = []
    for points in groups.values():
        rounds_observed = len({item.round_id for item in points})
        if context is AnalysisContext.ROTATION:
            candidates = _rotations(points, minimum_rounds)
        elif context is AnalysisContext.OPERATOR_HOLD:
            candidates = [(cluster, None) for cluster in merge_holds(points, radius=radius)]
        else:
            candidates = [
                (cluster, None)
                for cluster in cluster_positions(points, radius=radius, minimum_rounds=minimum_rounds)
            ]
        for evidence, starts in candidates:
            found.append(
                (
                    evidence,
                    medoid(starts) if starts else None,
                    len({item.round_id for item in evidence}),
                    rounds_observed,
                )
            )

    found.sort(key=lambda item: (-item[2], -len(item[0]), item[0][0].evidence_id))
    return [
        PositionPattern(f"p{index}", context, _merged_pin(evidence) if context is AnalysisContext.OPERATOR_HOLD else medoid(evidence), tuple(evidence), rounds, observed, start)
        for index, (evidence, start, rounds, observed) in enumerate(found, 1)
    ]


def merge_holds(
    observations: Iterable[PositionObservation], *, radius: float, direction_tolerance: float = 20
) -> list[list[PositionObservation]]:
    """Merge close Operator evidence that points in the same estimated direction.

    Spatial buckets keep the candidate search local; directionless points only
    merge with other directionless points. Connected components allow evidence
    to merge transitively when several observations form one compact hold.
    """

    if isinstance(radius, bool) or not isinstance(radius, (int, float)) or not math.isfinite(radius) or radius < 0:
        raise ValueError("radius must be finite and non-negative")
    if (
        isinstance(direction_tolerance, bool)
        or not isinstance(direction_tolerance, (int, float))
        or not math.isfinite(direction_tolerance)
        or not 0 <= direction_tolerance <= 180
    ):
        raise ValueError("direction_tolerance must be between 0 and 180 degrees")

    items = sorted(
        (item for item in observations if _is_operator_hold(item)),
        key=lambda item: item.evidence_id,
    )
    if not items:
        return []
    cell_size = max(radius, 1e-12)
    buckets: dict[tuple[int, int], list[int]] = defaultdict(list)
    parents = list(range(len(items)))

    def root(index: int) -> int:
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index

    def join(left: int, right: int) -> None:
        left_root, right_root = root(left), root(right)
        if left_root != right_root:
            parents[max(left_root, right_root)] = min(left_root, right_root)

    for index, item in enumerate(items):
        cell = (math.floor(item.x / cell_size), math.floor(item.y / cell_size))
        for cell_x in range(cell[0] - 1, cell[0] + 2):
            for cell_y in range(cell[1] - 1, cell[1] + 2):
                for other_index in buckets.get((cell_x, cell_y), ()):
                    other = items[other_index]
                    if math.hypot(item.x - other.x, item.y - other.y) > radius:
                        continue
                    if item.direction is None or other.direction is None:
                        if item.direction is not other.direction:
                            continue
                    elif _angle_difference(item.direction, other.direction) > direction_tolerance:
                        continue
                    join(index, other_index)
        buckets[cell].append(index)

    clusters: dict[int, list[PositionObservation]] = defaultdict(list)
    for index, item in enumerate(items):
        clusters[root(index)].append(item)
    return sorted(clusters.values(), key=lambda cluster: cluster[0].evidence_id)


def _merged_pin(points: Sequence[PositionObservation]) -> PositionObservation:
    by_round: dict[str, list[PositionObservation]] = defaultdict(list)
    for point in points:
        by_round[point.round_id].append(point)
    round_centers = [
        (sum(item.x for item in group) / len(group), sum(item.y for item in group) / len(group))
        for group in by_round.values()
    ]
    x = sum(center[0] for center in round_centers) / len(round_centers)
    y = sum(center[1] for center in round_centers) / len(round_centers)
    directions = [
        _circular_mean([item.direction for item in group if item.direction is not None])
        for group in by_round.values()
        if any(item.direction is not None for item in group)
    ]
    direction = _circular_mean(directions) if directions else None
    holds = [item.hold_seconds for item in points if item.hold_seconds is not None]
    return replace(medoid(points), x=x, y=y, direction=direction, hold_seconds=max(holds) if holds else None)


def _circular_mean(directions: Sequence[float]) -> float:
    x = sum(math.cos(math.radians(item)) for item in directions)
    y = sum(math.sin(math.radians(item)) for item in directions)
    return math.degrees(math.atan2(y, x)) % 360


def _angle_difference(left: float, right: float) -> float:
    return abs((left - right + 180) % 360 - 180)


def _is_operator_hold(observation: PositionObservation) -> bool:
    return (
        observation.context is AnalysisContext.OPERATOR_HOLD
        and (observation.weapon or "").strip().casefold() == "operator"
    )


def _rotations(
    points: Iterable[PositionObservation], minimum_rounds: int
) -> list[tuple[list[PositionObservation], list[PositionObservation]]]:
    by_round: dict[str, list[PositionObservation]] = defaultdict(list)
    for item in points:
        if item.site in ("A", "B", "C"):
            by_round[item.round_id].append(item)

    moves: dict[tuple[str, str], tuple[list[PositionObservation], list[PositionObservation]]] = {}
    for items in by_round.values():
        items.sort(key=lambda item: (item.seconds if item.seconds is not None else math.inf, item.evidence_id))
        for before, after in zip(items, items[1:]):
            if before.site != after.site:
                ends, starts = moves.setdefault((before.site, after.site), ([], []))
                ends.append(after)
                starts.append(before)
    return [move for move in moves.values() if len({item.round_id for item in move[0]}) >= minimum_rounds]
