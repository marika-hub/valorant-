"""Deterministic team summaries and evidence-based comparisons."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable, Iterable

from matchprep.csv_import import RoundRecord


MIN_ROUNDS_FOR_SIGNAL = 20
MIN_MATCHES_FOR_SIGNAL = 3


@dataclass(frozen=True)
class CategorySummary:
    label: str
    rounds: int
    wins: int
    losses: int
    matches: int
    win_rate: float
    sample_note: str


@dataclass(frozen=True)
class TeamAnalysis:
    team: str
    total_rounds: int
    total_matches: int
    map_stats: tuple[CategorySummary, ...]
    side_stats: tuple[CategorySummary, ...]
    composition_stats: tuple[CategorySummary, ...]
    event_tag_stats: tuple[CategorySummary, ...]
    sample_note: str


@dataclass(frozen=True)
class RateComparison:
    label: str
    team: CategorySummary
    opponent: CategorySummary
    win_rate_difference: float
    evidence: str
    sample_note: str


@dataclass(frozen=True)
class ComparisonReport:
    team_analysis: TeamAnalysis
    opponent_analysis: TeamAnalysis
    map_comparisons: tuple[RateComparison, ...]
    side_comparisons: tuple[RateComparison, ...]
    composition_comparisons: tuple[RateComparison, ...]
    event_tag_comparisons: tuple[RateComparison, ...]
    observations: tuple[str, ...]
    limitations: tuple[str, ...]


def _sample_note(rounds: int, matches: int) -> str:
    if rounds < MIN_ROUNDS_FOR_SIGNAL or matches < MIN_MATCHES_FOR_SIGNAL:
        return (
            f"Small sample: {rounds} rounds across {matches} matches; treat this as a prompt for review, "
            "not a stable trend."
        )
    return "Sample meets the demo's minimum size for a stronger signal; it is still historical evidence, not a guarantee."


def _summarize(label: str, records: list[RoundRecord]) -> CategorySummary:
    wins = sum(record.won for record in records)
    rounds = len(records)
    matches = len({record.match_id.casefold() for record in records})
    return CategorySummary(
        label=label,
        rounds=rounds,
        wins=wins,
        losses=rounds - wins,
        matches=matches,
        win_rate=wins / rounds if rounds else 0.0,
        sample_note=_sample_note(rounds, matches),
    )


def _group_summaries(
    records: list[RoundRecord],
    key_for: Callable[[RoundRecord], str],
    label_for: Callable[[RoundRecord], str],
) -> tuple[CategorySummary, ...]:
    groups: dict[str, tuple[str, list[RoundRecord]]] = {}
    for record in records:
        key = key_for(record)
        if key not in groups:
            groups[key] = (label_for(record), [])
        groups[key][1].append(record)
    return tuple(
        _summarize(label, grouped_records)
        for label, grouped_records in sorted(groups.values(), key=lambda group: group[0].casefold())
    )


def analyze_team(records: Iterable[RoundRecord]) -> TeamAnalysis:
    """Summarize one team's imported round history without inferring strategy."""
    rounds = list(records)
    if not rounds:
        raise ValueError("Cannot analyze a team with no imported rounds.")

    team_names = {record.team.casefold() for record in rounds}
    if len(team_names) != 1:
        raise ValueError("Each analysis must contain rounds for only one team.")

    team = rounds[0].team
    total_matches = len({record.match_id.casefold() for record in rounds})
    maps = _group_summaries(rounds, lambda row: row.map_name.casefold(), lambda row: row.map_name)
    sides = _group_summaries(rounds, lambda row: row.side.casefold(), lambda row: row.side)

    def composition_key(record: RoundRecord) -> str:
        return "|".join(sorted((agent.casefold() for agent in record.agents)))

    def composition_label(record: RoundRecord) -> str:
        return " | ".join(sorted(record.agents, key=str.casefold))

    compositions = _group_summaries(rounds, composition_key, composition_label)

    tagged_rounds: dict[str, tuple[str, list[RoundRecord]]] = {}
    for record in rounds:
        for tag in set(record.event_tags):
            key = tag.casefold()
            if key not in tagged_rounds:
                tagged_rounds[key] = (tag, [])
            tagged_rounds[key][1].append(record)
    event_tags = tuple(
        _summarize(label, tagged_records)
        for label, tagged_records in sorted(tagged_rounds.values(), key=lambda group: group[0].casefold())
    )

    return TeamAnalysis(
        team=team,
        total_rounds=len(rounds),
        total_matches=total_matches,
        map_stats=maps,
        side_stats=sides,
        composition_stats=compositions,
        event_tag_stats=event_tags,
        sample_note=_sample_note(len(rounds), total_matches),
    )


def _compare_categories(
    team_categories: tuple[CategorySummary, ...],
    opponent_categories: tuple[CategorySummary, ...],
    team_name: str,
    opponent_name: str,
) -> tuple[RateComparison, ...]:
    team_by_label = {item.label.casefold(): item for item in team_categories}
    opponent_by_label = {item.label.casefold(): item for item in opponent_categories}
    comparisons: list[RateComparison] = []
    for key in sorted(team_by_label.keys() & opponent_by_label.keys()):
        team_stats = team_by_label[key]
        opponent_stats = opponent_by_label[key]
        evidence = (
            f"{team_name}: {team_stats.wins}/{team_stats.rounds} round wins "
            f"({team_stats.win_rate:.0%}) across {team_stats.matches} matches; "
            f"{opponent_name}: {opponent_stats.wins}/{opponent_stats.rounds} "
            f"({opponent_stats.win_rate:.0%}) across {opponent_stats.matches} matches."
        )
        notes = []
        if team_stats.sample_note.startswith("Small sample"):
            notes.append(f"{team_name}: {team_stats.sample_note}")
        if opponent_stats.sample_note.startswith("Small sample"):
            notes.append(f"{opponent_name}: {opponent_stats.sample_note}")
        comparisons.append(
            RateComparison(
                label=team_stats.label,
                team=team_stats,
                opponent=opponent_stats,
                win_rate_difference=team_stats.win_rate - opponent_stats.win_rate,
                evidence=evidence,
                sample_note=" ".join(notes),
            )
        )
    return tuple(comparisons)


def compare_teams(team_records: Iterable[RoundRecord], opponent_records: Iterable[RoundRecord]) -> ComparisonReport:
    """Compare imported histories and retain the counts behind each observation."""
    team_analysis = analyze_team(team_records)
    opponent_analysis = analyze_team(opponent_records)
    if team_analysis.team.casefold() == opponent_analysis.team.casefold():
        raise ValueError("The two imported histories must belong to different teams.")

    maps = _compare_categories(
        team_analysis.map_stats,
        opponent_analysis.map_stats,
        team_analysis.team,
        opponent_analysis.team,
    )
    sides = _compare_categories(
        team_analysis.side_stats,
        opponent_analysis.side_stats,
        team_analysis.team,
        opponent_analysis.team,
    )
    compositions = _compare_categories(
        team_analysis.composition_stats,
        opponent_analysis.composition_stats,
        team_analysis.team,
        opponent_analysis.team,
    )
    event_tags = _compare_categories(
        team_analysis.event_tag_stats,
        opponent_analysis.event_tag_stats,
        team_analysis.team,
        opponent_analysis.team,
    )
    observations = tuple(
        f"{scope} {comparison.label}: {comparison.evidence}"
        for scope, comparisons in (
            ("Map", maps),
            ("Side", sides),
            ("Composition", compositions),
            ("Event tag", event_tags),
        )
        for comparison in comparisons
    )
    limitations = [
        f"{team_analysis.team}: {team_analysis.sample_note}",
        f"{opponent_analysis.team}: {opponent_analysis.sample_note}",
    ]
    if not maps:
        limitations.append("No maps appear in both histories, so map-specific rates cannot be compared.")
    if not compositions:
        limitations.append("No exact agent compositions appear in both histories, so composition-specific rates cannot be compared.")
    if not event_tags:
        limitations.append("No event tags appear in both histories, so tagged-round rates cannot be compared.")
    limitations.extend(
        f"{scope} {comparison.label}: {comparison.sample_note}"
        for scope, comparisons in (
            ("Map", maps),
            ("Side", sides),
            ("Composition", compositions),
            ("Event tag", event_tags),
        )
        for comparison in comparisons
        if comparison.sample_note
    )

    return ComparisonReport(
        team_analysis=team_analysis,
        opponent_analysis=opponent_analysis,
        map_comparisons=maps,
        side_comparisons=sides,
        composition_comparisons=compositions,
        event_tag_comparisons=event_tags,
        observations=observations,
        limitations=tuple(limitations),
    )