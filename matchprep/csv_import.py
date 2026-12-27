"""Validate and normalize round-by-round match-history CSV files."""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass


REQUIRED_COLUMNS = (
    "team",
    "opponent",
    "match_id",
    "map",
    "round_number",
    "side",
    "agents",
    "round_result",
    "event_tags",
)


@dataclass(frozen=True)
class RoundRecord:
    team: str
    opponent: str
    match_id: str
    map_name: str
    round_number: int
    side: str
    agents: tuple[str, ...]
    won: bool
    event_tags: tuple[str, ...]


class MatchDataError(ValueError):
    """Raised when a CSV file is malformed or contains unusable match data."""

    def __init__(self, problems: list[str]):
        self.problems = tuple(problems)
        super().__init__("CSV import failed:\n" + "\n".join(f"- {problem}" for problem in problems))


def parse_match_csv(text: str, source: str = "uploaded file") -> list[RoundRecord]:
    """Validate a team's CSV history and return normalized round records."""
    if not text.strip():
        raise MatchDataError([f"{source}: file is empty."])

    reader = csv.DictReader(io.StringIO(text, newline=""))
    if not reader.fieldnames:
        raise MatchDataError([f"{source}: the CSV header row is missing."])

    headers = [header.strip().lower() if header else "" for header in reader.fieldnames]
    problems: list[str] = []
    if len(set(headers)) != len(headers):
        problems.append(f"{source}: column names must be unique (ignoring capitalization and spaces).")
    missing = [column for column in REQUIRED_COLUMNS if column not in headers]
    extra = [column for column in headers if column not in REQUIRED_COLUMNS]
    if missing:
        problems.append(f"{source}: missing required columns: {', '.join(missing)}.")
    if extra:
        problems.append(f"{source}: unsupported columns: {', '.join(extra)}.")
    if problems:
        raise MatchDataError(problems)

    records: list[RoundRecord] = []
    match_details: dict[str, tuple[str, str, tuple[str, ...]]] = {}
    seen_rounds: set[tuple[str, int]] = set()
    teams: set[str] = set()

    try:
        for line_number, raw_row in enumerate(reader, start=2):
            if None in raw_row:
                problems.append(f"{source}, row {line_number}: has more values than the header.")
                continue
            row = {key.strip().lower(): (value or "").strip() for key, value in raw_row.items() if key}
            if not any(row.values()):
                continue

            missing_values = [
                column
                for column in REQUIRED_COLUMNS
                if column != "event_tags" and not row.get(column, "")
            ]
            if missing_values:
                problems.append(f"{source}, row {line_number}: missing values for {', '.join(missing_values)}.")
                continue

            team = row["team"]
            opponent = row["opponent"]
            match_id = row["match_id"]
            map_name = row["map"]
            teams.add(team.casefold())

            try:
                round_number = int(row["round_number"])
                if round_number < 1:
                    raise ValueError
            except ValueError:
                problems.append(f"{source}, row {line_number}: round_number must be a positive whole number.")
                continue

            side = row["side"].casefold()
            if side not in {"attack", "defense"}:
                problems.append(f"{source}, row {line_number}: side must be 'attack' or 'defense'.")
                continue

            result = row["round_result"].upper()
            if result not in {"W", "L"}:
                problems.append(f"{source}, row {line_number}: round_result must be 'W' or 'L'.")
                continue

            agents = tuple(agent.strip() for agent in row["agents"].split("|"))
            if len(agents) != 5 or any(not agent for agent in agents) or len({agent.casefold() for agent in agents}) != 5:
                problems.append(f"{source}, row {line_number}: agents must contain five distinct names separated by '|'.")
                continue

            tags = tuple(tag.strip() for tag in row["event_tags"].split(";") if tag.strip())
            if any(len(tag) > 40 for tag in tags):
                problems.append(f"{source}, row {line_number}: each event tag must be 40 characters or fewer.")
                continue
            if len({tag.casefold() for tag in tags}) != len(tags):
                problems.append(f"{source}, row {line_number}: event_tags must not repeat a tag.")
                continue

            round_key = (match_id.casefold(), round_number)
            if round_key in seen_rounds:
                problems.append(f"{source}, row {line_number}: duplicate round {round_number} for match '{match_id}'.")
                continue
            seen_rounds.add(round_key)

            details = (opponent.casefold(), map_name.casefold(), tuple(agent.casefold() for agent in agents))
            previous_details = match_details.setdefault(match_id.casefold(), details)
            if previous_details != details:
                problems.append(
                    f"{source}, row {line_number}: opponent, map, and agent composition must stay consistent "
                    f"within match '{match_id}'."
                )
                continue

            records.append(
                RoundRecord(
                    team=team,
                    opponent=opponent,
                    match_id=match_id,
                    map_name=map_name,
                    round_number=round_number,
                    side=side,
                    agents=agents,
                    won=result == "W",
                    event_tags=tags,
                )
            )
    except csv.Error as error:
        problems.append(f"{source}: invalid CSV syntax: {error}.")

    if len(teams) > 1:
        problems.append(f"{source}: each file must contain rounds for only one team.")
    if not records and not problems:
        problems.append(f"{source}: no match rounds were found.")
    if problems:
        raise MatchDataError(problems)
    return records
