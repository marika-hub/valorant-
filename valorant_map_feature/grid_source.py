"""Read GRID (grid.gg) VALORANT event files into position observations.

Input is GRID's ``events_<seriesId>_grid.jsonl`` format: one JSON envelope per
line, each with a list of events. Files may be plain, gzip or zstd compressed
and are streamed, because one uncompressed match can approach 1 GB.
"""

from __future__ import annotations

import gzip
import json
import math
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field, replace
from datetime import datetime
from pathlib import Path

from .maps import MapDefinition, find_map
from .models import AnalysisContext, PositionObservation

GRID_SUFFIXES = (".jsonl", ".jsonl.gz", ".jsonl.zst")
SETUP_SECONDS = 30
MAX_ABILITY_LINES = 500_000

_WANTED = (
    "-!",
    "started-game",
    "started-round",
    "ended-round",
    "ended-freezetime",
    "won-round",
    "ended-series",
    "validated-series",
    "player-used-ability",
    "player-damaged-player",
    "player-killed-player",
    "player-pickedUp-item",
    "player-dropped-item",
    "player-acquired-item",
    "player-lost-item",
    "player-purchased-item",
    "player-equipped-item",
    "player-completed-plantBomb",
    "player-completed-defuseBomb",
)
_POSITION_EVENTS = {
    "player-used-ability": ("actor",),
    "player-damaged-player": ("actor", "target"),
    "player-killed-player": ("actor", "target"),
    "player-completed-plantBomb": ("actor",),
    "player-completed-defuseBomb": ("actor",),
}
_ITEM_EVENTS = {
    "player-pickedUp-item",
    "player-dropped-item",
    "player-acquired-item",
    "player-lost-item",
    "player-purchased-item",
    "player-equipped-item",
}


@dataclass(slots=True)
class GridImport:
    """Observations from one GRID file plus an account of what was not used."""

    series_id: str = ""
    observations: list[PositionObservation] = field(default_factory=list)
    round_count: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    valid: bool | None = None
    ability_supplement_available: bool = False


@dataclass(slots=True)
class _Round:
    key: tuple[str, int]
    live_at: datetime | None = None
    operators: set[str] = field(default_factory=set)
    known_inventory: set[str] = field(default_factory=set)
    ownership_changed: set[str] = field(default_factory=set)
    ownership_change_times: dict[str, list[datetime]] = field(default_factory=dict)
    first_operator_use: dict[str, datetime] = field(default_factory=dict)
    agents: dict[str, str] = field(default_factory=dict)
    observations: list[PositionObservation] = field(default_factory=list)
    ability_events: dict[str, _AbilityEvent] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class _AbilityEvent:
    event: dict
    map_definition: MapDefinition
    operator_owned: bool
    occurred_at: str


@dataclass(frozen=True, slots=True)
class _AbilitySample:
    observation: PositionObservation
    map_definition: MapDefinition
    round_state: _Round
    operator_owned: bool


def list_grid_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(
        path for path in directory.rglob("*") if path.name.startswith("events_") and path.name.endswith(GRID_SUFFIXES)
    )


def find_ability_supplement(directory: Path, series_id: str) -> Path | None:
    if not directory.is_dir() or not series_id:
        return None
    names = {series_id + suffix for suffix in GRID_SUFFIXES}
    return next((path for path in sorted(directory.rglob("*")) if path.name in names), None)


def read_grid_file(path: Path, ability_path: Path | None = None) -> GridImport:
    with _open_text(path) as lines:
        if ability_path is None:
            return import_grid_lines(lines)
        with _open_text(ability_path) as ability_lines:
            return import_grid_lines(lines, ability_lines)


def _open_text(path: Path):
    if path.suffix == ".gz":
        return gzip.open(path, "rt", encoding="utf-8")
    if path.suffix == ".zst":
        try:
            from compression import zstd
        except ImportError:
            try:
                import zstandard as zstd
            except ImportError:
                raise RuntimeError("Reading .zst files needs Python 3.14+ or 'pip install zstandard'") from None
        return zstd.open(path, "rt", encoding="utf-8")
    return path.open(encoding="utf-8")


def import_grid_lines(lines: Iterable[str], ability_lines: Iterable[str] | None = None) -> GridImport:
    result = GridImport()
    games: dict[str, MapDefinition | None] = {}
    rounds: dict[tuple[str, int], _Round] = {}
    game_id: str | None = None
    current: _Round | None = None

    for envelope in _envelopes(lines, result):
        result.series_id = result.series_id or str(envelope.get("seriesId") or "")
        occurred_at = str(envelope.get("occurredAt") or "")
        for event in envelope.get("events") or ():
            kind = event.get("type") or ""
            target = event.get("target") or {}
            target_state = target.get("state") or {}
            series_state = event.get("seriesState") or {}
            if isinstance(series_state.get("valid"), bool):
                result.valid = series_state["valid"]

            if kind == "series-started-game":
                game_id = str(target_state.get("id") or target.get("id"))
                games[game_id] = _map_of(target_state, series_state, game_id, result)
                current = None
            elif kind == "series-!started-game":
                removed = str(target.get("id") or target_state.get("id"))
                games.pop(removed, None)
                for key in [key for key in rounds if key[0] == removed]:
                    del rounds[key]
                if game_id == removed:
                    game_id = current = None
            elif kind == "grid-validated-series":
                result.valid = True
            elif kind == "grid-invalidated-series":
                result.valid = False
            elif kind == "game-started-round":
                actor = event.get("actor") or {}
                game_id = str(actor.get("id") or game_id)
                if game_id not in games:
                    games[game_id] = _map_of(actor.get("state") or {}, series_state, game_id, result)
                number = target_state.get("sequenceNumber")
                if not isinstance(number, int):
                    result.skipped["round without a number"] += 1
                    current = None
                    continue
                # Technical pauses can replay earlier rounds; the replay wins.
                for key in [key for key in rounds if key[0] == game_id and key[1] >= number]:
                    del rounds[key]
                current = _Round((game_id, number))
                rounds[current.key] = current
            elif kind == "game-!started-round":
                if current is not None:
                    rounds.pop(current.key, None)
                current = None
            elif event.get("revertedEventId"):
                reverted_id = str(event["revertedEventId"])
                prefix = f"{reverted_id}:"
                for round_state in rounds.values():
                    round_state.observations = [
                        item for item in round_state.observations if not item.evidence_id.startswith(prefix)
                    ]
                    round_state.ability_events.pop(reverted_id, None)
            elif current is None:
                continue
            elif kind == "round-ended-freezetime":
                current.live_at = _time(occurred_at)
                _read_loadouts(series_state, current)
            elif kind in ("team-won-round", "game-ended-round"):
                current = None
            elif kind in _POSITION_EVENTS:
                map_definition = games.get(current.key[0])
                _update_operator_state(event, kind, occurred_at, current)
                current.observations.extend(_observe(event, kind, occurred_at, current, map_definition, result))
                event_id = str(event.get("id") or "")
                if kind == "player-used-ability" and event_id and map_definition is not None:
                    actor = event.get("actor") or {}
                    actor_id = str(actor.get("id") or (actor.get("state") or {}).get("id") or "")
                    current.ability_events[event_id] = _AbilityEvent(
                        event=event,
                        map_definition=map_definition,
                        operator_owned=actor_id in current.operators,
                        occurred_at=occurred_at,
                    )
            elif kind in _ITEM_EVENTS:
                _update_operator_state(event, kind, occurred_at, current)

    if ability_lines is not None:
        result.ability_supplement_available = True
        _add_stationary_operator_holds(ability_lines, rounds, result)
    result.observations = [item for round_state in rounds.values() for item in round_state.observations]
    result.round_count = len(rounds)
    return result


def _envelopes(lines: Iterable[str], result: GridImport) -> Iterator[dict]:
    for line in lines:
        if not any(marker in line for marker in _WANTED):
            continue
        try:
            envelope = json.loads(line)
        except json.JSONDecodeError:
            result.skipped["unreadable line"] += 1
            continue
        if isinstance(envelope, dict):
            yield envelope


def _map_of(
    game_state: dict, series_state: dict, game_id: str, result: GridImport
) -> MapDefinition | None:
    candidates = [game_state, *(game for game in series_state.get("games") or () if str(game.get("id")) == game_id)]
    name = next((item["map"]["name"] for item in candidates if (item.get("map") or {}).get("name")), None)
    found = find_map(name) if name else None
    if found is None:
        result.skipped[f"game on unsupported map {name!r}"] += 1
    return found


def _read_loadouts(series_state: dict, current: _Round) -> None:
    for game in series_state.get("games") or ():
        if str(game.get("id")) != current.key[0]:
            continue
        for team in game.get("teams") or ():
            for player in team.get("players") or ():
                player_id = str(player.get("id"))
                character = player.get("character") or {}
                agent = character.get("name") or character.get("id")
                if agent:
                    current.agents[player_id] = str(agent)
                inventory = player.get("inventory")
                if isinstance(inventory, dict):
                    current.known_inventory.add(player_id)
                items = (inventory or {}).get("items") or ()
                if any(_is_operator_item(item) for item in items):
                    current.operators.add(player_id)


def _update_operator_state(event: dict, kind: str, occurred_at: str, current: _Round) -> None:
    actor = event.get("actor") or {}
    actor_id = str(actor.get("id") or (actor.get("state") or {}).get("id") or "")
    moment = _time(occurred_at)
    if kind in ("player-damaged-player", "player-killed-player") and _used_operator(event, kind):
        current.operators.add(actor_id)
        if moment is not None:
            current.first_operator_use.setdefault(actor_id, moment)
    if kind in _ITEM_EVENTS and _event_mentions_operator(event):
        current.known_inventory.add(actor_id)
        current.ownership_changed.add(actor_id)
        if moment is not None:
            current.ownership_change_times.setdefault(actor_id, []).append(moment)
        if "drop" in kind.casefold() or "lost" in kind.casefold():
            current.operators.discard(actor_id)
        else:
            current.operators.add(actor_id)

    if kind == "player-killed-player":
        target = event.get("target") or {}
        target_id = str(target.get("id") or (target.get("state") or {}).get("id") or "")
        current.operators.discard(target_id)


def _observe(
    event: dict,
    kind: str,
    occurred_at: str,
    current: _Round,
    map_definition: MapDefinition | None,
    result: GridImport,
) -> Iterator[PositionObservation]:
    if map_definition is None:
        result.skipped["position on unsupported map"] += 1
        return
    seconds = None
    moment = _time(occurred_at)
    if moment is not None and current.live_at is not None:
        seconds = round((moment - current.live_at).total_seconds(), 1)

    fired_operator = _used_operator(event, kind)
    for role in _POSITION_EVENTS[kind]:
        entity = event.get(role) or {}
        if entity.get("type", "player") != "player":
            continue
        state = entity.get("state") or {}
        game_state = state.get("game") or {}
        position = game_state.get("position") or state.get("position")
        if not position:
            result.skipped["event without a position"] += 1
            continue
        try:
            x, y = map_definition.to_image(position.get("x"), position.get("y"))
        except ValueError:
            result.skipped["position outside the map"] += 1
            continue

        player_id = str(entity.get("id") or state.get("id"))
        side = str(state.get("side") or game_state.get("side") or "").casefold() or None
        callout = map_definition.nearest_callout(position["x"], position["y"])
        uses_operator = role == "actor" and fired_operator
        direction = None
        if uses_operator:
            actor_position = _entity_position(event.get("actor") or {})
            target_position = _entity_position(event.get("target") or {})
            if actor_position is not None and target_position is not None:
                try:
                    direction = map_definition.image_direction(
                        target_position["x"] - actor_position["x"],
                        target_position["y"] - actor_position["y"],
                    )
                except ValueError:
                    direction = None

        contexts = []
        if uses_operator:
            contexts.append(AnalysisContext.OPERATOR_HOLD)
        if seconds is not None and seconds >= 0:
            contexts.append(AnalysisContext.ROTATION)
            if side == "defender" and seconds <= SETUP_SECONDS and not callout.region.endswith(" Side"):
                contexts.append(AnalysisContext.SITE_DEFENSE)
        for context in contexts:
            yield PositionObservation(
                evidence_id=f"{event.get('id')}:{role}:{context.value}",
                map_id=map_definition.map_id,
                context=context,
                x=x,
                y=y,
                round_id=f"{current.key[0]}:{current.key[1]}",
                player_id=player_id,
                agent=current.agents.get(player_id),
                weapon="Operator" if uses_operator else None,
                site=callout.region,
                timestamp=occurred_at,
                player_name=state.get("name"),
                side=side,
                callout=callout.label,
                seconds=seconds,
                event=kind,
                direction=direction if uses_operator else None,
            )


def _used_operator(event: dict, kind: str) -> bool:
    delta = (event.get("actor") or {}).get("stateDelta") or {}
    if kind == "player-killed-player":
        weapons = (delta.get("round") or {}).get("weaponKills") or {}
        return any(str(name).casefold() == "operator" for name in weapons)
    if kind == "player-damaged-player":
        sources = (delta.get("game") or {}).get("damageDealtSources") or ()
        return any(str((item.get("source") or {}).get("name")).casefold() == "operator" for item in sources)
    return False


def _is_operator_item(item: object) -> bool:
    if not isinstance(item, dict):
        return False
    return any("operator" in str(item.get(key) or "").casefold() for key in ("id", "name", "displayName"))


def _event_mentions_operator(event: dict) -> bool:
    target = event.get("target") or {}
    target_state = target.get("state") or {}
    target_delta = target.get("stateDelta") or {}
    if any(_is_operator_item(item) for item in (target, target_state, target_delta)):
        return True
    actor = event.get("actor") or {}
    actor_state = actor.get("state") or {}
    actor_delta = actor.get("stateDelta") or {}
    inventories = (
        (actor_state.get("game") or {}).get("inventory") or {},
        (actor_delta.get("game") or {}).get("inventory") or {},
    )
    return any(
        _is_operator_item(item)
        for inventory in inventories
        for key in ("items", "itemsAdded", "itemsRemoved")
        for item in inventory.get(key) or ()
    )


def _entity_position(entity: dict) -> dict | None:
    state = entity.get("state") or {}
    game_state = state.get("game") or {}
    position = game_state.get("position") or state.get("position")
    return position if isinstance(position, dict) else None


def _add_stationary_operator_holds(
    lines: Iterable[str], rounds: dict[tuple[str, int], _Round], result: GridImport
) -> None:
    events = {
        event_id: (round_state, event_info)
        for round_state in rounds.values()
        for event_id, event_info in round_state.ability_events.items()
    }
    samples: list[_AbilitySample] = []
    for line_number, line in enumerate(lines, 1):
        if line_number > MAX_ABILITY_LINES:
            result.skipped["ability supplement records over cap"] += 1
            break
        try:
            record = json.loads(line)
        except json.JSONDecodeError:
            result.skipped["unreadable ability supplement line"] += 1
            continue
        if not isinstance(record, dict) or not record.get("in_grid"):
            continue
        event_id = record.get("grid_event_id")
        match = events.get(event_id) if isinstance(event_id, str) else None
        if match is None:
            result.skipped["ability sample without matching GRID event"] += 1
            continue
        round_state, event_info = match
        event = event_info.event
        actor = event.get("actor") or {}
        actor_state = actor.get("state") or {}
        player_id = str(record.get("player_id") or "")
        if not player_id or player_id != str(actor.get("id") or actor_state.get("id") or ""):
            result.skipped["ability sample player mismatch"] += 1
            continue
        if record.get("quality") != "ok":
            result.skipped["low-quality ability samples"] += 1
            continue
        if _time(str(record.get("occurred_at") or "")) != _time(event_info.occurred_at):
            result.skipped["ability sample timestamp mismatch"] += 1
            continue
        interpolated = record.get("interpolated") or {}
        position = interpolated.get("position") or {}
        view = interpolated.get("view") or {}
        try:
            x, y = event_info.map_definition.to_image(position.get("x"), position.get("y"))
            direction = event_info.map_definition.image_direction(view.get("x"), view.get("y"))
        except (AttributeError, ValueError):
            result.skipped["invalid ability position or aim"] += 1
            continue
        world_x, world_y = position["x"], position["y"]
        callout = event_info.map_definition.nearest_callout(world_x, world_y)
        occurred_at = str(record.get("occurred_at") or "")
        moment = _time(occurred_at)
        seconds = (
            round((moment - round_state.live_at).total_seconds(), 1)
            if moment is not None and round_state.live_at is not None
            else None
        )
        observation = PositionObservation(
            evidence_id=f"{event_id}:ability-supplement",
            map_id=event_info.map_definition.map_id,
            context=AnalysisContext.OPERATOR_HOLD,
            x=x,
            y=y,
            round_id=f"{round_state.key[0]}:{round_state.key[1]}",
            player_id=player_id,
            agent=round_state.agents.get(player_id),
            weapon="Operator" if event_info.operator_owned else None,
            site=callout.region,
            timestamp=occurred_at,
            player_name=actor_state.get("name"),
            side=str(actor_state.get("side") or "").casefold() or None,
            callout=callout.label,
            seconds=seconds,
            event="ability-supplement aim sample",
            direction=direction,
        )
        samples.append(_AbilitySample(observation, event_info.map_definition, round_state, event_info.operator_owned))

    grouped: dict[tuple[tuple[str, int], str], list[_AbilitySample]] = {}
    for sample in samples:
        observation = sample.observation
        owned = sample.operator_owned
        first_use = sample.round_state.first_operator_use.get(observation.player_id or "")
        moment = _time(observation.timestamp or "")
        player_id = observation.player_id or ""
        if (
            not owned
            and first_use is not None
            and moment is not None
            and moment < first_use
            and player_id not in sample.round_state.known_inventory
            and player_id not in sample.round_state.ownership_changed
        ):
            owned = True
        if owned:
            key = (sample.round_state.key, player_id)
            grouped.setdefault(key, []).append(
                replace(sample, observation=replace(observation, weapon="Operator"), operator_owned=True)
            )

    for items in grouped.values():
        items.sort(key=lambda item: item.observation.timestamp or "")
        run: list[_AbilitySample] = []
        for sample in items:
            if run and not _continues_hold(run[-1], sample):
                _append_qualified_run(run)
                run = []
            run.append(sample)
        _append_qualified_run(run)


def _continues_hold(before: _AbilitySample, after: _AbilitySample) -> bool:
    before_time = _time(before.observation.timestamp or "")
    after_time = _time(after.observation.timestamp or "")
    if before_time is None or after_time is None:
        return False
    elapsed = (after_time - before_time).total_seconds()
    player_id = before.observation.player_id or ""
    ownership_changed = any(
        before_time < moment <= after_time
        for moment in before.round_state.ownership_change_times.get(player_id, ())
    )
    return (
        0 < elapsed <= 10
        and not ownership_changed
        and math.hypot(after.observation.x - before.observation.x, after.observation.y - before.observation.y)
        <= after.map_definition.image_distance(1.0)
        and _angle_difference(before.observation.direction or 0, after.observation.direction or 0) <= 20
    )


def _append_qualified_run(run: list[_AbilitySample]) -> None:
    if len(run) < 2:
        return
    first = _time(run[0].observation.timestamp or "")
    last = _time(run[-1].observation.timestamp or "")
    if first is None or last is None:
        return
    duration = (last - first).total_seconds()
    if duration <= 3:
        return
    for sample in run:
        sample.round_state.observations.append(replace(sample.observation, hold_seconds=duration))


def _angle_difference(left: float, right: float) -> float:
    return abs((left - right + 180) % 360 - 180)


def _time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
