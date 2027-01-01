"""Stream selected GRID series for local, team-level VALORANT scouting."""

from __future__ import annotations

import csv
import json
import math
import statistics
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import TextIO

from matchprep.grid_data import GridDataError, GridGameRecord


@dataclass(frozen=True)
class GridCount:
    label: str
    count: int


@dataclass(frozen=True)
class GridEventTeamSummary:
    team: str
    rounds_recorded: int
    round_wins: int
    round_win_rate: float
    attack_rounds: int
    attack_wins: int
    attack_win_rate: float
    defense_rounds: int
    defense_wins: int
    defense_win_rate: float
    pistol_rounds: int
    pistol_wins: int
    pistol_win_rate: float
    kills: int
    deaths: int
    team_kills: int
    damage_events: int
    team_damage_events: int
    self_damage_events: int
    opening_kills: int
    opening_kill_round_wins: int
    opening_kill_conversion: float
    plants: int
    defuses: int
    defuse_attempts: int
    defuse_stops: int
    spike_explosions: int
    ultimate_orbs: int
    items_picked_up: int
    items_dropped: int
    ability_casts: int
    average_starting_loadout: int
    loadout_rounds: int
    supplement_casts: int
    in_grid_supplement_casts: int
    quality_ok_positions: int
    other_quality_positions: int
    missing_positions: int
    unmapped_positions: int
    agent_ability_usage: tuple[GridCount, ...]
    ability_usage: tuple[GridCount, ...]
    position_quality: tuple[GridCount, ...]
    round_win_types: tuple[GridCount, ...]


@dataclass(frozen=True)
class GridUtilityGrid:
    map_name: str
    team_cells: tuple[int, ...]
    opponent_cells: tuple[int, ...]
    team_samples: int
    opponent_samples: int


@dataclass(frozen=True)
class GridPositionHotspot:
    team: str
    x: float
    y: float
    rounds: int
    appearances: int
    players: int


@dataclass(frozen=True)
class GridPositionMap:
    map_name: str
    hotspots: tuple[GridPositionHotspot, ...]


@dataclass(frozen=True)
class GridAbilityFingerprint:
    team: str
    map_name: str
    agent: str
    ability: str
    origin_cell: str
    aim_sector: str
    movement: str
    casts: int
    players: int


@dataclass(frozen=True)
class GridUntradedDeathHotspot:
    map_name: str
    cell: str
    deaths: int
    rounds: int
    players: int


@dataclass(frozen=True)
class GridScoutingSignals:
    team: str
    contact_and_cast_rounds: int
    casts_before_contact: int
    median_contact_to_first_cast_seconds: float | None
    timestamped_deaths: int
    traded_deaths: int
    untraded_deaths: int
    untraded_death_rate: float | None
    untraded_hotspots: tuple[GridUntradedDeathHotspot, ...]
    ability_fingerprints: tuple[GridAbilityFingerprint, ...]


@dataclass(frozen=True)
class GridEventReport:
    team_events: GridEventTeamSummary
    opponent_events: GridEventTeamSummary
    utility_grids: tuple[GridUtilityGrid, ...]
    position_maps: tuple[GridPositionMap, ...]
    scouting_signals: tuple[GridScoutingSignals, ...]
    limitations: tuple[str, ...]


@dataclass
class _Round:
    number: int | None = None
    sides: dict[str, str] | None = None
    winner_id: str = ""
    first_kill_team_id: str = ""

    def __post_init__(self) -> None:
        if self.sides is None:
            self.sides = {}


@dataclass(frozen=True)
class _Death:
    team_id: str
    player_id: str
    killer_id: str
    round_key: tuple[str, str, str, str]
    occurred_at: datetime
    map_name: str
    cell: tuple[int, int] | None


@dataclass
class _Totals:
    team: str
    rounds_recorded: int = 0
    round_wins: int = 0
    attack_rounds: int = 0
    attack_wins: int = 0
    defense_rounds: int = 0
    defense_wins: int = 0
    pistol_rounds: int = 0
    pistol_wins: int = 0
    kills: int = 0
    deaths: int = 0
    team_kills: int = 0
    damage_events: int = 0
    team_damage_events: int = 0
    self_damage_events: int = 0
    opening_kills: int = 0
    opening_kill_round_wins: int = 0
    plants: int = 0
    defuses: int = 0
    defuse_attempts: int = 0
    defuse_stops: int = 0
    spike_explosions: int = 0
    ultimate_orbs: int = 0
    items_picked_up: int = 0
    items_dropped: int = 0
    ability_casts: int = 0
    loadout_total: int = 0
    loadout_rounds: int = 0
    supplement_casts: int = 0
    in_grid_supplement_casts: int = 0
    quality_ok_positions: int = 0
    other_quality_positions: int = 0
    missing_positions: int = 0
    unmapped_positions: int = 0
    agent_ability_usage: Counter[str] | None = None
    ability_usage: Counter[str] | None = None
    position_quality: Counter[str] | None = None
    round_win_types: Counter[str] | None = None

    def __post_init__(self) -> None:
        if self.agent_ability_usage is None:
            self.agent_ability_usage = Counter()
        if self.ability_usage is None:
            self.ability_usage = Counter()
        if self.position_quality is None:
            self.position_quality = Counter()
        if self.round_win_types is None:
            self.round_win_types = Counter()


def _read_rows(path: Path, required: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            missing = [column for column in required if column not in (reader.fieldnames or ())]
            if missing:
                raise GridDataError(f"{path.name} is missing required columns: {', '.join(missing)}.")
            return [{key: (value or "").strip() for key, value in row.items() if key} for row in reader]
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise GridDataError(f"Could not read GRID metadata file '{path}': {error}") from error


def _open_zstd_text(path: Path) -> TextIO:
    try:
        from compression import zstd
    except ImportError:
        try:
            import zstandard as zstd
        except ImportError as error:
            raise GridDataError(
                "Reading GRID event feeds needs Python 3.14+ or the 'zstandard' package."
            ) from error
    try:
        return zstd.open(path, "rt", encoding="utf-8")
    except (OSError, ValueError) as error:
        raise GridDataError(f"Could not open GRID stream '{path.name}': {error}") from error


def _entity_id(value: object) -> str:
    if isinstance(value, dict):
        value = value.get("id", "")
    return str(value) if value is not None else ""


def _game_id(event: dict, current_game_id: str) -> str:
    for entity_name in ("actor", "target"):
        entity = event.get(entity_name) or {}
        state = entity.get("state") or {}
        if entity.get("type") == "game":
            game_id = _entity_id(entity.get("id") or state.get("id"))
            if game_id:
                return game_id
    return current_game_id


def _round_id(event: dict, current_round_id: str) -> str:
    for entity_name in ("actor", "target"):
        entity = event.get(entity_name) or {}
        state = entity.get("state") or {}
        if entity.get("type") == "round":
            round_id = _entity_id(entity.get("id") or state.get("id"))
            if round_id:
                return round_id
    return current_round_id


def _side(value: object) -> str:
    if isinstance(value, str):
        folded = value.casefold()
        if folded in {"attacker", "defender"}:
            return folded
    return ""


def _snapshot_bounds(game_state: dict) -> tuple[float, float, float, float] | None:
    map_state = game_state.get("map") or {}
    bounds = map_state.get("bounds") or {}
    minimum, maximum = bounds.get("min") or {}, bounds.get("max") or {}
    try:
        min_x, min_y = float(minimum["x"]), float(minimum["y"])
        max_x, max_y = float(maximum["x"]), float(maximum["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if max_x <= min_x or max_y <= min_y:
        return None
    return min_x, min_y, max_x, max_y


def _zone_index(position: dict, bounds: tuple[float, float, float, float]) -> int | None:
    try:
        x, y = float(position["x"]), float(position["y"])
    except (KeyError, TypeError, ValueError):
        return None
    min_x, min_y, max_x, max_y = bounds
    column = min(3, max(0, int((x - min_x) / (max_x - min_x) * 4)))
    row = min(3, max(0, int((y - min_y) / (max_y - min_y) * 4)))
    return row * 4 + column


def _grid_cell(
    position: dict, bounds: tuple[float, float, float, float], size: int = 12
) -> tuple[int, int] | None:
    try:
        x, y = float(position["x"]), float(position["y"])
    except (KeyError, TypeError, ValueError):
        return None
    if not math.isfinite(x) or not math.isfinite(y):
        return None
    min_x, min_y, max_x, max_y = bounds
    column = min(size - 1, max(0, int((x - min_x) / (max_x - min_x) * size)))
    row = min(size - 1, max(0, int((y - min_y) / (max_y - min_y) * size)))
    return column, row


def _timestamp(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    try:
        timestamp = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if timestamp.tzinfo is None:
        timestamp = timestamp.replace(tzinfo=timezone.utc)
    return timestamp.astimezone(timezone.utc)


def _aim_sector(view: object) -> str:
    if not isinstance(view, dict):
        return "unknown"
    try:
        x, y = float(view["x"]), float(view["y"])
    except (KeyError, TypeError, ValueError):
        return "unknown"
    if not math.isfinite(x) or not math.isfinite(y) or math.hypot(x, y) < 0.1:
        return "unknown"
    sectors = ("E", "NE", "N", "NW", "W", "SW", "S", "SE")
    index = round((math.degrees(math.atan2(y, x)) % 360) / 45) % len(sectors)
    return sectors[index]


def _movement_class(velocity: object) -> str:
    if not isinstance(velocity, dict):
        return "unknown"
    try:
        x, y, z = (float(velocity.get(axis, 0)) for axis in ("x", "y", "z"))
    except (TypeError, ValueError):
        return "unknown"
    if not all(math.isfinite(value) for value in (x, y, z)):
        return "unknown"
    if abs(z) >= 120:
        return "airborne"
    if math.hypot(x, y) >= 180:
        return "moving"
    return "set"


def _summary(totals: _Totals) -> GridEventTeamSummary:
    def rate(wins: int, games: int) -> float:
        return wins / games if games else 0.0

    def counts(values: Counter[str], limit: int = 10) -> tuple[GridCount, ...]:
        return tuple(GridCount(label, count) for label, count in values.most_common(limit))

    return GridEventTeamSummary(
        team=totals.team,
        rounds_recorded=totals.rounds_recorded,
        round_wins=totals.round_wins,
        round_win_rate=rate(totals.round_wins, totals.rounds_recorded),
        attack_rounds=totals.attack_rounds,
        attack_wins=totals.attack_wins,
        attack_win_rate=rate(totals.attack_wins, totals.attack_rounds),
        defense_rounds=totals.defense_rounds,
        defense_wins=totals.defense_wins,
        defense_win_rate=rate(totals.defense_wins, totals.defense_rounds),
        pistol_rounds=totals.pistol_rounds,
        pistol_wins=totals.pistol_wins,
        pistol_win_rate=rate(totals.pistol_wins, totals.pistol_rounds),
        kills=totals.kills,
        deaths=totals.deaths,
        team_kills=totals.team_kills,
        damage_events=totals.damage_events,
        team_damage_events=totals.team_damage_events,
        self_damage_events=totals.self_damage_events,
        opening_kills=totals.opening_kills,
        opening_kill_round_wins=totals.opening_kill_round_wins,
        opening_kill_conversion=rate(totals.opening_kill_round_wins, totals.opening_kills),
        plants=totals.plants,
        defuses=totals.defuses,
        defuse_attempts=totals.defuse_attempts,
        defuse_stops=totals.defuse_stops,
        spike_explosions=totals.spike_explosions,
        ultimate_orbs=totals.ultimate_orbs,
        items_picked_up=totals.items_picked_up,
        items_dropped=totals.items_dropped,
        ability_casts=totals.ability_casts,
        average_starting_loadout=(
            round(totals.loadout_total / totals.loadout_rounds) if totals.loadout_rounds else 0
        ),
        loadout_rounds=totals.loadout_rounds,
        supplement_casts=totals.supplement_casts,
        in_grid_supplement_casts=totals.in_grid_supplement_casts,
        quality_ok_positions=totals.quality_ok_positions,
        other_quality_positions=totals.other_quality_positions,
        missing_positions=totals.missing_positions,
        unmapped_positions=totals.unmapped_positions,
        agent_ability_usage=counts(totals.agent_ability_usage or Counter()),
        ability_usage=counts(totals.ability_usage or Counter()),
        position_quality=counts(totals.position_quality or Counter(), 20),
        round_win_types=counts(totals.round_win_types or Counter()),
    )


def build_grid_event_report(
    data_dir: Path | str,
    records: list[GridGameRecord],
    team_id: str,
    opponent_id: str,
) -> GridEventReport:
    """Stream only series containing the selected teams and return aggregated facts."""
    if not team_id or not opponent_id or team_id == opponent_id:
        raise GridDataError("Choose two different GRID teams for event-level scouting.")
    root = Path(data_dir)
    selected_ids = {team_id, opponent_id}
    selected_records = [record for record in records if record.team_id in selected_ids]
    if not any(record.team_id == team_id for record in selected_records) or not any(
        record.team_id == opponent_id for record in selected_records
    ):
        raise GridDataError("Both selected teams need valid completed VALORANT maps.")

    names = {
        record.team_id: record.team
        for record in selected_records
        if record.team_id in selected_ids
    }
    totals = {selected_id: _Totals(names[selected_id]) for selected_id in selected_ids}
    games_by_series: dict[str, dict[tuple[str, str], list[GridGameRecord]]] = defaultdict(
        lambda: defaultdict(list)
    )
    selected_records_by_game: dict[tuple[str, str, str], dict[str, GridGameRecord]] = defaultdict(dict)
    team_ids_by_game: dict[tuple[str, str, str], set[str]] = defaultdict(set)
    for record in selected_records:
        key = (record.session, record.game_id)
        games_by_series[record.series_id][key].append(record)
        game_key = (record.series_id, record.session, record.game_id)
        selected_records_by_game[game_key][record.team_id] = record
        team_ids_by_game[game_key].update((record.team_id, record.opponent_id))

    roster_rows = _read_rows(
        root / "meta" / "rosters.csv",
        ("title", "series_id", "game_id", "team_id", "player_id", "character_name", "session"),
    )
    roster_by_player: dict[tuple[str, str, str, str], tuple[str, str]] = {}
    for row in roster_rows:
        if row["title"].casefold() != "val":
            continue
        key = (row["series_id"], row["session"], row["game_id"], row["player_id"])
        roster_by_player[key] = (row["team_id"], row["character_name"])

    series_rows = _read_rows(
        root / "val" / "series.csv", ("series_id", "file", "ability_supplement")
    )
    series_by_id = {row["series_id"]: row for row in series_rows}
    rounds: dict[tuple[str, str, str, str], _Round] = {}
    current_round: dict[tuple[str, str, str], str] = {}
    current_round_number: dict[tuple[str, str, str], int] = defaultdict(int)
    bounds_by_game: dict[tuple[str, str, str], tuple[float, float, float, float]] = {}
    position_appearances: dict[tuple[str, str, int, int], set[tuple[tuple[str, str, str, str], str]]] = defaultdict(set)
    position_cell_centers: dict[tuple[str, int, int], tuple[float, float]] = {}
    first_contact_by_round: dict[tuple[str, str, str, str], datetime] = {}
    first_cast_by_round_team: dict[tuple[str, str, str, str], dict[str, datetime]] = defaultdict(dict)
    deaths: list[_Death] = []
    traded_death_indices: set[int] = set()
    pending_deaths: dict[tuple[str, tuple[str, str, str, str], str], list[int]] = defaultdict(list)
    fingerprint_counts: Counter[tuple[str, str, str, str, int, int, str, str]] = Counter()
    fingerprint_players: dict[tuple[str, str, str, str, int, int, str, str], set[str]] = defaultdict(set)
    available_game_keys = set(team_ids_by_game)

    for series_id, series_games in games_by_series.items():
        series_row = series_by_id.get(series_id)
        if not series_row:
            continue
        feed_path = root / series_row["file"]
        session = 0
        current_game_id = ""
        try:
            with _open_zstd_text(feed_path) as feed:
                for line_number, line in enumerate(feed, start=1):
                    try:
                        envelope = json.loads(line)
                    except json.JSONDecodeError as error:
                        raise GridDataError(
                            f"Invalid JSON in GRID series {series_id}, line {line_number}."
                        ) from error
                    event_time = _timestamp(envelope.get("occurredAt"))
                    for event in envelope.get("events", []):
                        event_type = event.get("type", "")
                        if event_type == "grid-started-feed":
                            session += 1
                            current_game_id = ""
                            continue
                        if event_type == "series-started-game":
                            current_game_id = _game_id(event, current_game_id)
                        game_id = _game_id(event, current_game_id)
                        game_key = (series_id, str(session), game_id)
                        if not game_id or game_key not in available_game_keys:
                            continue
                        current_game_id = game_id

                        actor = event.get("actor") or {}
                        target = event.get("target") or {}
                        actor_state = actor.get("state") or {}
                        target_state = target.get("state") or {}
                        actor_team_id = str(actor_state.get("teamId", ""))
                        target_team_id = str(target_state.get("teamId", ""))
                        if event_type == "game-started-round":
                            current_round_number[game_key] += 1
                            round_number = current_round_number[game_key]
                            round_id = _entity_id(target.get("id") or target_state.get("id")) or str(
                                round_number
                            )
                            round_key = (series_id, str(session), game_id, round_id)
                            round_fact = rounds.setdefault(round_key, _Round())
                            round_fact.number = round_number
                            current_round[game_key] = round_id
                            team_states = actor_state.get("teams") or target_state.get("teams") or []
                            for team_state in team_states:
                                current_team_id = _entity_id(team_state.get("id"))
                                if not current_team_id:
                                    continue
                                side = _side(team_state.get("side"))
                                if side:
                                    round_fact.sides[current_team_id] = side
                                if current_team_id in selected_ids:
                                    try:
                                        totals[current_team_id].loadout_total += int(
                                            team_state.get("loadoutValue", 0)
                                        )
                                        totals[current_team_id].loadout_rounds += 1
                                    except (TypeError, ValueError):
                                        pass
                            bounds = _snapshot_bounds(actor_state)
                            if bounds:
                                bounds_by_game[game_key] = bounds
                            continue

                        round_id = _round_id(event, current_round.get(game_key, ""))
                        round_key = (series_id, str(session), game_id, round_id) if round_id else None
                        round_fact = rounds.get(round_key) if round_key else None
                        if round_key and event_time:
                            if event_type in {"player-damaged-player", "player-killed-player"} and (
                                actor_team_id in selected_ids or target_team_id in selected_ids
                            ):
                                previous_contact = first_contact_by_round.get(round_key)
                                if previous_contact is None or event_time < previous_contact:
                                    first_contact_by_round[round_key] = event_time
                            if event_type == "player-used-ability" and actor_team_id in selected_ids:
                                first_cast_by_round_team[round_key].setdefault(actor_team_id, event_time)
                        if round_key and round_fact:
                            game_states = ((event.get("seriesState") or {}).get("games") or [])
                            game_state = next(
                                (
                                    state
                                    for state in reversed(game_states)
                                    if _entity_id(state.get("id")) == game_id
                                ),
                                None,
                            )
                            bounds = _snapshot_bounds(game_state or {})
                            selected_game_records = selected_records_by_game.get(game_key, {})
                            if bounds and selected_game_records:
                                min_x, min_y, max_x, max_y = bounds
                                team_states = (game_state.get("teams") or []) if game_state else []
                                for team_state in team_states:
                                    current_team_id = _entity_id(team_state.get("id"))
                                    team_record = selected_game_records.get(current_team_id)
                                    if not team_record:
                                        continue
                                    for player in team_state.get("players") or []:
                                        position = player.get("position") or {}
                                        try:
                                            x, y = float(position["x"]), float(position["y"])
                                        except (KeyError, TypeError, ValueError):
                                            continue
                                        if not math.isfinite(x) or not math.isfinite(y):
                                            continue
                                        column = min(11, max(0, int((x - min_x) / (max_x - min_x) * 12)))
                                        row = min(11, max(0, int((y - min_y) / (max_y - min_y) * 12)))
                                        player_id = _entity_id(player.get("id"))
                                        if not player_id:
                                            continue
                                        cell_key = (current_team_id, team_record.map_name, column, row)
                                        position_appearances[cell_key].add((round_key, player_id))
                                        position_cell_centers[(team_record.map_name, column, row)] = (
                                            min_x + (column + 0.5) * (max_x - min_x) / 12,
                                            min_y + (row + 0.5) * (max_y - min_y) / 12,
                                        )
                        if event_type == "team-won-round":
                            winner_id = _entity_id(actor.get("id") or actor_state.get("id"))
                            if winner_id and round_key:
                                round_fact = rounds.setdefault(round_key, _Round())
                                round_fact.winner_id = winner_id
                                side = _side(actor_state.get("side"))
                                if side:
                                    round_fact.sides[winner_id] = side
                                win_type = str(
                                    (actor_state.get("round") or {}).get("winType") or ""
                                )
                                if win_type and winner_id in selected_ids:
                                    totals[winner_id].round_win_types[win_type] += 1
                            continue

                        if event_type in {
                            "player-killed-player",
                            "player-selfkilled-player",
                            "player-teamkilled-player",
                        }:
                            target_team_id = str(target_state.get("teamId", ""))
                            if actor_team_id in selected_ids:
                                totals[actor_team_id].kills += 1
                                if event_type == "player-teamkilled-player":
                                    totals[actor_team_id].team_kills += 1
                            if target_team_id in selected_ids:
                                totals[target_team_id].deaths += 1
                            if (
                                event_type == "player-killed-player"
                                and event_time
                                and actor_team_id
                                and target_team_id in selected_ids
                                and actor_team_id != target_team_id
                            ):
                                killer_id = _entity_id(actor.get("id") or actor_state.get("id"))
                                victim_id = _entity_id(target.get("id") or target_state.get("id"))
                                game_record = selected_records_by_game.get(game_key, {}).get(target_team_id)
                                bounds = bounds_by_game.get(game_key)
                                position = target_state.get("position") or {}
                                cell = _grid_cell(position, bounds) if bounds and isinstance(position, dict) else None
                                death = _Death(
                                    team_id=target_team_id,
                                    player_id=victim_id,
                                    killer_id=killer_id,
                                    round_key=round_key or (series_id, str(session), game_id, ""),
                                    occurred_at=event_time,
                                    map_name=game_record.map_name if game_record else "",
                                    cell=cell,
                                )
                                if killer_id and victim_id and round_key:
                                    deaths.append(death)
                                    death_index = len(deaths) - 1
                                    pending_deaths[(target_team_id, round_key, killer_id)].append(death_index)
                                    for previous_index in pending_deaths.get(
                                        (actor_team_id, round_key, victim_id), ()
                                    ):
                                        previous_death = deaths[previous_index]
                                        if (
                                            previous_index not in traded_death_indices
                                            and 0 <= (event_time - previous_death.occurred_at).total_seconds() <= 3
                                        ):
                                            traded_death_indices.add(previous_index)
                            if round_fact and actor_team_id and not round_fact.first_kill_team_id:
                                round_fact.first_kill_team_id = actor_team_id
                        elif event_type == "player-damaged-player" and actor_team_id in selected_ids:
                            totals[actor_team_id].damage_events += 1
                        elif event_type == "player-teamdamaged-player" and actor_team_id in selected_ids:
                            totals[actor_team_id].team_damage_events += 1
                        elif event_type == "player-selfdamaged-player" and actor_team_id in selected_ids:
                            totals[actor_team_id].self_damage_events += 1
                        elif event_type == "player-used-ability" and actor_team_id in selected_ids:
                            team_totals = totals[actor_team_id]
                            team_totals.ability_casts += 1
                            ability_name = str(
                                target_state.get("name") or target_state.get("id") or target.get("id") or ""
                            )
                            if ability_name:
                                player_id = _entity_id(actor.get("id") or actor_state.get("id"))
                                roster = roster_by_player.get(
                                    (series_id, str(session), game_id, player_id),
                                    (actor_team_id, "Unknown agent"),
                                )
                                agent_name = roster[1] or "Unknown agent"
                                team_totals.ability_usage[ability_name] += 1
                                team_totals.agent_ability_usage[f"{agent_name} · {ability_name}"] += 1
                        elif event_type == "player-completed-plantBomb" and actor_team_id in selected_ids:
                            totals[actor_team_id].plants += 1
                        elif event_type == "player-completed-defuseBomb" and actor_team_id in selected_ids:
                            totals[actor_team_id].defuses += 1
                        elif event_type == "player-completed-beginDefuseBomb" and actor_team_id in selected_ids:
                            totals[actor_team_id].defuse_attempts += 1
                        elif event_type == "player-completed-stopDefuseBomb" and actor_team_id in selected_ids:
                            totals[actor_team_id].defuse_stops += 1
                        elif event_type == "player-completed-explodeBomb" and actor_team_id in selected_ids:
                            totals[actor_team_id].spike_explosions += 1
                        elif event_type == "player-completed-captureUltimateOrb" and actor_team_id in selected_ids:
                            totals[actor_team_id].ultimate_orbs += 1
                        elif event_type == "player-pickedUp-item" and actor_team_id in selected_ids:
                            totals[actor_team_id].items_picked_up += 1
                        elif event_type == "player-dropped-item" and actor_team_id in selected_ids:
                            totals[actor_team_id].items_dropped += 1
        except (OSError, UnicodeDecodeError) as error:
            raise GridDataError(f"Could not read GRID series {series_id}: {error}") from error

    for (series_id, session, game_id, _round_id_value), round_fact in rounds.items():
        if not round_fact.winner_id:
            continue
        for selected_id in selected_ids:
            if selected_id not in team_ids_by_game.get((series_id, session, game_id), set()):
                continue
            team_totals = totals[selected_id]
            team_totals.rounds_recorded += 1
            won = round_fact.winner_id == selected_id
            team_totals.round_wins += int(won)
            side = round_fact.sides.get(selected_id, "")
            if side == "attacker":
                team_totals.attack_rounds += 1
                team_totals.attack_wins += int(won)
            elif side == "defender":
                team_totals.defense_rounds += 1
                team_totals.defense_wins += int(won)
            if round_fact.number in {1, 13}:
                team_totals.pistol_rounds += 1
                team_totals.pistol_wins += int(won)
            if round_fact.first_kill_team_id == selected_id:
                team_totals.opening_kills += 1
                team_totals.opening_kill_round_wins += int(won)

    utility_cells: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0] * 16)
    supplement_paths = {
        row["series_id"]: row["ability_supplement"]
        for row in series_rows
        if row["series_id"] in games_by_series and row["ability_supplement"]
    }
    supplement_candidates: dict[tuple[str, str, str], set[tuple[str, str, str]]] = defaultdict(set)
    for key, (roster_team_id, agent_name) in roster_by_player.items():
        roster_series, roster_session, roster_game, roster_player = key
        if roster_team_id in selected_ids and (roster_series, roster_session, roster_game) in available_game_keys:
            supplement_candidates[(roster_series, roster_game, roster_player)].add(
                (roster_session, roster_team_id, agent_name)
            )
    for series_id, relative_path in supplement_paths.items():
        supplement_path = root / relative_path
        try:
            with _open_zstd_text(supplement_path) as supplement:
                for line_number, line in enumerate(supplement, start=1):
                    try:
                        cast = json.loads(line)
                    except json.JSONDecodeError as error:
                        raise GridDataError(
                            f"Invalid ability supplement JSON for series {series_id}, line {line_number}."
                        ) from error
                    game_id = str(cast.get("game_id", ""))
                    player_id = str(cast.get("player_id", ""))
                    candidates = supplement_candidates.get((series_id, game_id, player_id), set())
                    if len(candidates) != 1:
                        continue
                    session, cast_team_id, agent_name = next(iter(candidates))
                    if cast_team_id not in selected_ids:
                        continue
                    team_totals = totals[cast_team_id]
                    team_totals.supplement_casts += 1
                    ability_name = str(cast.get("ability") or "")
                    if cast.get("in_grid"):
                        team_totals.in_grid_supplement_casts += 1
                        if ability_name:
                            team_totals.ability_usage[ability_name] += 1
                            team_totals.agent_ability_usage[
                                f"{agent_name or 'Unknown agent'} · {ability_name}"
                            ] += 1
                    quality = str(cast.get("quality") or "unknown")
                    team_totals.position_quality[quality] += 1
                    interpolated = cast.get("interpolated") or {}
                    position = interpolated.get("position")
                    bounds = bounds_by_game.get((series_id, session, game_id))
                    record = selected_records_by_game.get(
                        (series_id, session, game_id), {}
                    ).get(cast_team_id)
                    if quality == "ok" and isinstance(position, dict):
                        team_totals.quality_ok_positions += 1
                        if bounds and record:
                            zone = _zone_index(position, bounds)
                            if zone is not None:
                                utility_cells[(cast_team_id, record.map_name)][zone] += 1
                            else:
                                team_totals.unmapped_positions += 1
                        else:
                            team_totals.unmapped_positions += 1
                    elif position is None:
                        team_totals.missing_positions += 1
                    else:
                        team_totals.other_quality_positions += 1
                    if (
                        cast.get("in_grid")
                        and quality == "ok"
                        and ability_name
                        and bounds
                        and record
                        and isinstance(position, dict)
                    ):
                        cell = _grid_cell(position, bounds)
                        if cell is not None:
                            view = interpolated.get("view")
                            velocity = interpolated.get("velocity")
                            fingerprint_key = (
                                cast_team_id,
                                record.map_name,
                                agent_name or "Unknown agent",
                                ability_name,
                                cell[0],
                                cell[1],
                                _aim_sector(view),
                                _movement_class(velocity),
                            )
                            fingerprint_counts[fingerprint_key] += 1
                            fingerprint_players[fingerprint_key].add(player_id)
        except (OSError, UnicodeDecodeError) as error:
            raise GridDataError(
                f"Could not read GRID ability supplement for series {series_id}: {error}"
            ) from error

    contact_cast_deltas: dict[str, list[float]] = defaultdict(list)
    for round_key, contact_time in first_contact_by_round.items():
        for selected_id, cast_time in first_cast_by_round_team.get(round_key, {}).items():
            contact_cast_deltas[selected_id].append((cast_time - contact_time).total_seconds())

    scouting_signals = []
    for selected_id in (team_id, opponent_id):
        team_deaths = [
            (index, death)
            for index, death in enumerate(deaths)
            if death.team_id == selected_id
        ]
        traded = [index for index, _ in team_deaths if index in traded_death_indices]
        untraded = [death for index, death in team_deaths if index not in traded_death_indices]
        hotspot_deaths: dict[tuple[str, int, int], list[_Death]] = defaultdict(list)
        for death in untraded:
            if death.map_name and death.cell:
                hotspot_deaths[(death.map_name, death.cell[0], death.cell[1])].append(death)
        hotspots = tuple(
            GridUntradedDeathHotspot(
                map_name=map_name,
                cell=f"x{column + 1}, y{row + 1}",
                deaths=len(items),
                rounds=len({death.round_key for death in items}),
                players=len({death.player_id for death in items}),
            )
            for (map_name, column, row), items in sorted(
                hotspot_deaths.items(),
                key=lambda item: (-len(item[1]), item[0][0].casefold(), item[0][1], item[0][2]),
            )[:8]
        )
        fingerprints = tuple(
            GridAbilityFingerprint(
                team=names[fingerprint_key[0]],
                map_name=fingerprint_key[1],
                agent=fingerprint_key[2],
                ability=fingerprint_key[3],
                origin_cell=f"x{fingerprint_key[4] + 1}, y{fingerprint_key[5] + 1}",
                aim_sector=fingerprint_key[6],
                movement=fingerprint_key[7],
                casts=count,
                players=len(fingerprint_players[fingerprint_key]),
            )
            for fingerprint_key, count in sorted(
                fingerprint_counts.items(),
                key=lambda item: (
                    -item[1],
                    item[0][1].casefold(),
                    item[0][3].casefold(),
                    item[0][4],
                    item[0][5],
                ),
            )
            if fingerprint_key[0] == selected_id and count >= 2
        )[:10]
        deltas = contact_cast_deltas.get(selected_id, [])
        untraded_count = len(team_deaths) - len(traded)
        scouting_signals.append(
            GridScoutingSignals(
                team=names[selected_id],
                contact_and_cast_rounds=len(deltas),
                casts_before_contact=sum(delta < 0 for delta in deltas),
                median_contact_to_first_cast_seconds=(
                    round(statistics.median(deltas), 2) if deltas else None
                ),
                timestamped_deaths=len(team_deaths),
                traded_deaths=len(traded),
                untraded_deaths=untraded_count,
                untraded_death_rate=(untraded_count / len(team_deaths)) if team_deaths else None,
                untraded_hotspots=hotspots,
                ability_fingerprints=fingerprints,
            )
        )

    team_summary, opponent_summary = _summary(totals[team_id]), _summary(totals[opponent_id])
    maps = sorted(
        {map_name for selected_id, map_name in utility_cells if selected_id in selected_ids},
        key=str.casefold,
    )
    utility_grids = tuple(
        GridUtilityGrid(
            map_name=map_name,
            team_cells=tuple(utility_cells.get((team_id, map_name), [0] * 16)),
            opponent_cells=tuple(utility_cells.get((opponent_id, map_name), [0] * 16)),
            team_samples=sum(utility_cells.get((team_id, map_name), [])),
            opponent_samples=sum(utility_cells.get((opponent_id, map_name), [])),
        )
        for map_name in maps
    )
    position_map_names = sorted({key[1] for key in position_appearances}, key=str.casefold)
    position_maps = tuple(
        GridPositionMap(
            map_name=map_name,
            hotspots=tuple(
                sorted(
                    (
                        GridPositionHotspot(
                            team=names[team_id],
                            x=position_cell_centers[(map_name, column, row)][0],
                            y=position_cell_centers[(map_name, column, row)][1],
                            rounds=len({round_key for round_key, _ in appearances}),
                            appearances=len(appearances),
                            players=len({player_id for _, player_id in appearances}),
                        )
                        for (team_id, current_map, column, row), appearances in position_appearances.items()
                        if current_map == map_name
                    ),
                    key=lambda hotspot: (hotspot.team.casefold(), -hotspot.rounds, hotspot.x, hotspot.y),
                )
            ),
        )
        for map_name in position_map_names
    )
    limitations = (
        "Only valid completed maps in the selected teams’ histories are streamed; incomplete or missing GRID events can reduce coverage.",
        "Side rates use rounds with a recorded winner and a recognized side; unresolved rounds are excluded. Pistol results use regulation rounds 1 and 13, not overtime.",
        "Ability counts come from GRID feed events. Position cells use only quality=ok interpolated cast origins and are coarse 4×4 map-bounds buckets—not callouts, landing locations, or exact coordinates.",
        "Some series have lower-rate movement samples or no ability supplement, so position cells are partial and must not be treated as precise heatmaps.",
        "Player-position heatmaps count unique player-round visits in coarse 12×12 world-space cells; repeated occupancy does not prove a hold, rotation, or intent.",
        "Utility timing uses the first GRID ability cast of any type relative to the first recorded damage or kill in a round; negative values mean the cast came first, and this is not a site predictor or a measure of only major utility.",
        "Trade rates include timestamped player kills only; a death counts as traded when the same team kills its killer within three seconds. Death cells are coarse and only shown where victim positions and map bounds were recorded.",
        "Repeated ability fingerprints require at least two quality=ok, GRID-linked casts and group coarse cast origin, eight-way aim direction, and a simple movement class; they do not infer landing sites or prove an intentional lineup.",
    )
    return GridEventReport(
        team_events=team_summary,
        opponent_events=opponent_summary,
        utility_grids=utility_grids,
        position_maps=position_maps,
        scouting_signals=tuple(scouting_signals),
        limitations=limitations,
    )