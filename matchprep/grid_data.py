"""Read local GRID metadata and compare finished VALORANT map results."""

from __future__ import annotations

import csv
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Hashable, Iterable


class GridDataError(ValueError):
    """Raised when local GRID metadata cannot be read or compared."""


@dataclass(frozen=True)
class GridGameRecord:
    team_id: str
    team: str
    opponent_id: str
    opponent: str
    series_id: str
    game_id: str
    session: str
    map_name: str
    score: int
    opponent_score: int
    won: bool
    agents: tuple[str, ...]
    patch: str = ""
    event: str = ""
    stage: str = ""
    started_at: str = ""


@dataclass(frozen=True)
class GridCategorySummary:
    label: str
    games: int
    wins: int
    losses: int
    win_rate: float
    rounds_for: int
    rounds_against: int


@dataclass(frozen=True)
class GridRateComparison:
    label: str
    team: GridCategorySummary
    opponent: GridCategorySummary
    win_rate_difference: float
    sample_note: str


@dataclass(frozen=True)
class GridComparisonReport:
    team: str
    opponent: str
    team_games: int
    team_wins: int
    team_rounds_for: int
    team_rounds_against: int
    opponent_games: int
    opponent_wins: int
    opponent_rounds_for: int
    opponent_rounds_against: int
    map_comparisons: tuple[GridRateComparison, ...]
    composition_comparisons: tuple[GridRateComparison, ...]
    agent_comparisons: tuple[GridRateComparison, ...]
    patch_comparisons: tuple[GridRateComparison, ...]
    event_comparisons: tuple[GridRateComparison, ...]
    limitations: tuple[str, ...]


def _read_rows(path: Path, required_columns: tuple[str, ...]) -> list[dict[str, str]]:
    try:
        with path.open(encoding="utf-8-sig", newline="") as csv_file:
            reader = csv.DictReader(csv_file)
            headers = set(reader.fieldnames or ())
            missing = [column for column in required_columns if column not in headers]
            if missing:
                raise GridDataError(f"{path.name} is missing required columns: {', '.join(missing)}.")
            return [
                {key: (value or "").strip() for key, value in row.items() if key}
                for row in reader
            ]
    except (OSError, UnicodeDecodeError, csv.Error) as error:
        raise GridDataError(f"Could not read GRID metadata file '{path}': {error}") from error


def _is_true(value: str) -> bool:
    return value.strip().casefold() == "true"


def _game_key(row: dict[str, str]) -> tuple[str, str, str]:
    return row["series_id"], row["game_id"], row["session"]


def read_grid_games(data_dir: Path | str) -> list[GridGameRecord]:
    """Load completed, valid VALORANT game metadata; no event feeds are decompressed."""
    root = Path(data_dir)
    games_path = root / "meta" / "games.csv"
    rosters_path = root / "meta" / "rosters.csv"
    game_columns = (
        "title",
        "series_id",
        "game_id",
        "map",
        "finished",
        "winner_team_id",
        "team1_id",
        "team1_name",
        "team1_score",
        "team2_id",
        "team2_name",
        "team2_score",
        "game_number",
        "patch",
        "started_at",
        "session",
        "session_valid",
    )
    roster_columns = (
        "title",
        "series_id",
        "game_id",
        "team_id",
        "character_name",
        "session",
    )
    game_rows = _read_rows(games_path, game_columns)
    roster_rows = _read_rows(rosters_path, roster_columns)
    series_rows = _read_rows(
        root / "val" / "series.csv", ("series_id", "event", "stage", "scheduled_start")
    )
    series_metadata = {row["series_id"]: row for row in series_rows}

    rosters: dict[tuple[str, str, str, str], set[str]] = {}
    for row in roster_rows:
        if row["title"].casefold() != "val":
            continue
        key = (*_game_key(row), row["team_id"])
        if row["character_name"]:
            rosters.setdefault(key, set()).add(row["character_name"])

    records: list[GridGameRecord] = []
    for row in game_rows:
        if (
            row["title"].casefold() != "val"
            or not _is_true(row["session_valid"])
            or not _is_true(row["finished"])
        ):
            continue
        team1_id, team2_id = row["team1_id"], row["team2_id"]
        winner_id = row["winner_team_id"]
        map_name = row["map"]
        if not team1_id or not team2_id or not map_name or winner_id not in {team1_id, team2_id}:
            continue
        try:
            team1_score = int(row["team1_score"])
            team2_score = int(row["team2_score"])
        except ValueError:
            continue
        if team1_score < 0 or team2_score < 0:
            continue

        series_id, game_id, session = _game_key(row)
        series = series_metadata.get(series_id, {})
        for team_id, team, opponent_id, opponent, score, opponent_score in (
            (
                team1_id,
                row["team1_name"],
                team2_id,
                row["team2_name"],
                team1_score,
                team2_score,
            ),
            (
                team2_id,
                row["team2_name"],
                team1_id,
                row["team1_name"],
                team2_score,
                team1_score,
            ),
        ):
            if not team or not opponent:
                continue
            agents = tuple(
                sorted(
                    rosters.get((series_id, game_id, session, team_id), set()),
                    key=str.casefold,
                )
            )
            records.append(
                GridGameRecord(
                    team_id=team_id,
                    team=team,
                    opponent_id=opponent_id,
                    opponent=opponent,
                    series_id=series_id,
                    game_id=game_id,
                    session=session,
                    map_name=map_name,
                    score=score,
                    opponent_score=opponent_score,
                    won=winner_id == team_id,
                    agents=agents,
                    patch=row["patch"],
                    event=series.get("event", ""),
                    stage=series.get("stage", ""),
                    started_at=row["started_at"] or series.get("scheduled_start", ""),
                )
            )
    return records


def list_grid_teams(records: Iterable[GridGameRecord]) -> list[dict[str, object]]:
    teams: dict[str, tuple[str, set[tuple[str, str, str]]]] = {}
    for record in records:
        if record.team_id not in teams:
            teams[record.team_id] = (record.team, set())
        teams[record.team_id][1].add((record.series_id, record.game_id, record.session))
    return [
        {"id": team_id, "name": name, "game_count": len(games)}
        for team_id, (name, games) in sorted(teams.items(), key=lambda item: item[1][0].casefold())
    ]


def _summarize(label: str, records: list[GridGameRecord]) -> GridCategorySummary:
    wins = sum(record.won for record in records)
    games = len(records)
    return GridCategorySummary(
        label=label,
        games=games,
        wins=wins,
        losses=games - wins,
        win_rate=wins / games if games else 0.0,
        rounds_for=sum(record.score for record in records),
        rounds_against=sum(record.opponent_score for record in records),
    )


def _compare_categories(
    team_records: list[GridGameRecord],
    opponent_records: list[GridGameRecord],
    key_for: Callable[[GridGameRecord], Hashable | None],
    label_for: Callable[[GridGameRecord], str],
) -> tuple[GridRateComparison, ...]:
    team_groups: dict[Hashable, tuple[str, list[GridGameRecord]]] = {}
    opponent_groups: dict[Hashable, tuple[str, list[GridGameRecord]]] = {}
    for records, groups in ((team_records, team_groups), (opponent_records, opponent_groups)):
        for record in records:
            key = key_for(record)
            if not key:
                continue
            label = label_for(record)
            if key not in groups:
                groups[key] = (label, [])
            groups[key][1].append(record)

    comparisons: list[GridRateComparison] = []
    for key in sorted(team_groups.keys() & opponent_groups.keys(), key=lambda item: team_groups[item][0].casefold()):
        label = team_groups[key][0]
        team_summary = _summarize(label, team_groups[key][1])
        opponent_summary = _summarize(label, opponent_groups[key][1])
        total_games = team_summary.games + opponent_summary.games
        sample_note = (
            f"Small sample: {total_games} map games across both teams; use this as a review prompt, not a stable trend."
            if total_games < 5
            else "Historical map-level results only; they do not show round-by-round or side-specific performance."
        )
        comparisons.append(
            GridRateComparison(
                label=label,
                team=team_summary,
                opponent=opponent_summary,
                win_rate_difference=team_summary.win_rate - opponent_summary.win_rate,
                sample_note=sample_note,
            )
        )
    return tuple(comparisons)


def build_grid_report(
    records: Iterable[GridGameRecord], team_id: str, opponent_id: str
) -> GridComparisonReport:
    """Compare a pair of teams using only valid, finished map-level GRID records."""
    if not team_id or not opponent_id:
        raise GridDataError("Choose a GRID team and an opponent.")
    if team_id == opponent_id:
        raise GridDataError("Choose two different teams for the GRID comparison.")

    all_records = list(records)
    team_records = [record for record in all_records if record.team_id == team_id]
    opponent_records = [record for record in all_records if record.team_id == opponent_id]
    if not team_records or not opponent_records:
        raise GridDataError("Both selected teams need at least one valid completed VALORANT map.")

    maps = _compare_categories(
        team_records,
        opponent_records,
        key_for=lambda record: record.map_name.casefold(),
        label_for=lambda record: record.map_name,
    )

    def composition_key(record: GridGameRecord) -> tuple[str, ...] | None:
        if len(record.agents) != 5 or len({agent.casefold() for agent in record.agents}) != 5:
            return None
        return tuple(sorted((agent.casefold() for agent in record.agents)))

    compositions = _compare_categories(
        team_records,
        opponent_records,
        key_for=composition_key,
        label_for=lambda record: " · ".join(record.agents),
    )
    team_agents = [
        GridGameRecord(**{**record.__dict__, "agents": (agent,)})
        for record in team_records
        for agent in record.agents
    ]
    opponent_agents = [
        GridGameRecord(**{**record.__dict__, "agents": (agent,)})
        for record in opponent_records
        for agent in record.agents
    ]
    agent_comparisons = _compare_categories(
        team_agents,
        opponent_agents,
        key_for=lambda record: record.agents[0].casefold() if record.agents else None,
        label_for=lambda record: record.agents[0] if record.agents else "Unknown agent",
    )
    patches = _compare_categories(
        team_records,
        opponent_records,
        key_for=lambda record: record.patch.casefold() if record.patch else None,
        label_for=lambda record: record.patch,
    )
    events = _compare_categories(
        team_records,
        opponent_records,
        key_for=lambda record: (record.event.casefold(), record.stage.casefold())
        if record.event
        else None,
        label_for=lambda record: f"{record.event} · {record.stage}" if record.stage else record.event,
    )
    limitations = []
    if not compositions:
        limitations.append("No identical five-agent compositions were available for a direct GRID comparison.")
    limitations.append(
        "Map, patch, event, stage, and agent summaries use metadata only; round-by-round scouting is streamed separately from selected team feeds."
    )
    return GridComparisonReport(
        team=team_records[0].team,
        opponent=opponent_records[0].team,
        team_games=len(team_records),
        team_wins=sum(record.won for record in team_records),
        team_rounds_for=sum(record.score for record in team_records),
        team_rounds_against=sum(record.opponent_score for record in team_records),
        opponent_games=len(opponent_records),
        opponent_wins=sum(record.won for record in opponent_records),
        opponent_rounds_for=sum(record.score for record in opponent_records),
        opponent_rounds_against=sum(record.opponent_score for record in opponent_records),
        map_comparisons=maps,
        composition_comparisons=compositions,
        agent_comparisons=agent_comparisons,
        patch_comparisons=patches,
        event_comparisons=events,
        limitations=tuple(limitations),
    )