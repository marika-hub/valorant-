"""Read GRID (grid.gg) VALORANT event files into position observations.

Input is GRID's ``events_<seriesId>_grid.jsonl`` format: one JSON envelope per
line, each with a list of events. Files may be plain, gzip or zstd compressed
and are streamed, because one uncompressed match can approach 1 GB.
"""

from __future__ import annotations

import gzip
import json
from collections import Counter
from collections.abc import Iterable, Iterator
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from .maps import MapDefinition, find_map
from .models import AnalysisContext, PositionObservation

GRID_SUFFIXES = (".jsonl", ".jsonl.gz", ".jsonl.zst")
SETUP_SECONDS = 30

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


@dataclass(slots=True)
class GridImport:
    """Observations from one GRID file plus an account of what was not used."""

    series_id: str = ""
    observations: list[PositionObservation] = field(default_factory=list)
    round_count: int = 0
    skipped: Counter[str] = field(default_factory=Counter)
    valid: bool | None = None


@dataclass(slots=True)
class _Round:
    key: tuple[str, int]
    live_at: datetime | None = None
    operators: set[str] = field(default_factory=set)
    agents: dict[str, str] = field(default_factory=dict)


def list_grid_files(directory: Path) -> list[Path]:
    if not directory.is_dir():
        return []
    return sorted(path for path in directory.rglob("*") if path.name.endswith(GRID_SUFFIXES))


def read_grid_file(path: Path) -> GridImport:
    with _open_text(path) as lines:
        return import_grid_lines(lines)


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


def import_grid_lines(lines: Iterable[str]) -> GridImport:
    result = GridImport()
    games: dict[str, MapDefinition | None] = {}
    rounds: dict[tuple[str, int], list[PositionObservation]] = {}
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
                rounds[current.key] = []
            elif kind == "game-!started-round":
                if current is not None:
                    rounds.pop(current.key, None)
                current = None
            elif event.get("revertedEventId"):
                prefix = f"{event['revertedEventId']}:"
                for key, items in rounds.items():
                    rounds[key] = [item for item in items if not item.evidence_id.startswith(prefix)]
            elif current is None:
                continue
            elif kind == "round-ended-freezetime":
                current.live_at = _time(occurred_at)
                _read_loadouts(series_state, current)
            elif kind in ("team-won-round", "game-ended-round"):
                current = None
            elif kind in _POSITION_EVENTS:
                rounds[current.key].extend(
                    _observe(event, kind, occurred_at, current, games.get(current.key[0]), result)
                )

    result.observations = [item for items in rounds.values() for item in items]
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
                items = (player.get("inventory") or {}).get("items") or ()
                if any(str(item.get("id")).casefold() == "operator" for item in items):
                    current.operators.add(player_id)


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
        died_with_operator = (
            kind == "player-killed-player" and role == "target" and player_id in current.operators
        )
        uses_operator = (role == "actor" and fired_operator) or died_with_operator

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
                event="died carrying Operator" if died_with_operator else kind,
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


def _time(value: str) -> datetime | None:
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
