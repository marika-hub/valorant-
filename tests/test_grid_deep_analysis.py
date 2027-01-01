import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from matchprep.grid_data import GridGameRecord
from matchprep.grid_deep_analysis import build_grid_event_report


def _event(event_type, actor=None, target=None):
    return {"type": event_type, "actor": actor or {}, "target": target or {}}


def _player(player_id, team_id, round_id):
    return {
        "type": "player",
        "id": player_id,
        "state": {"teamId": team_id, "game": {"id": "g1"}, "round": {"id": round_id}},
    }


class GridDeepAnalysisTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.root = Path(self.temp_dir.name)
        (self.root / "meta").mkdir()
        (self.root / "val").mkdir()
        (self.root / "val-ability-supplements").mkdir()
        with (self.root / "meta" / "rosters.csv").open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(("title", "series_id", "game_id", "team_id", "player_id", "character_name", "session"))
            writer.writerow(("val", "s1", "g1", "A", "pA", "Jett", "1"))
            writer.writerow(("val", "s1", "g1", "B", "pB", "Omen", "1"))
        with (self.root / "val" / "series.csv").open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.writer(csv_file)
            writer.writerow(("series_id", "file", "ability_supplement"))
            writer.writerow(("s1", "val/events_s1_grid.jsonl.zst", "val-ability-supplements/s1.jsonl.zst"))
        self.addCleanup(self.temp_dir.cleanup)

    def test_streams_selected_series_and_summarizes_team_patterns(self):
        feed_events = [
            _event("grid-started-feed"),
            _event(
                "game-started-round",
                {
                    "type": "game",
                    "id": "g1",
                    "state": {
                        "map": {
                            "bounds": {"min": {"x": 0, "y": 0}, "max": {"x": 100, "y": 100}}
                        },
                        "teams": [
                            {"id": "A", "side": "attacker", "loadoutValue": 500},
                            {"id": "B", "side": "defender", "loadoutValue": 450},
                        ],
                    },
                },
                {"type": "round", "id": "r1", "state": {"id": "r1", "sequenceNumber": 1}},
            ),
            _event("player-killed-player", _player("pA", "A", "r1"), _player("pB", "B", "r1")),
            _event("player-damaged-player", _player("pA", "A", "r1"), _player("pB", "B", "r1")),
            _event("player-teamdamaged-player", _player("pA", "A", "r1"), _player("pB", "B", "r1")),
            _event("player-completed-plantBomb", _player("pA", "A", "r1")),
            _event("player-completed-beginDefuseBomb", _player("pB", "B", "r1")),
            _event("player-completed-stopDefuseBomb", _player("pB", "B", "r1")),
            _event("player-completed-captureUltimateOrb", _player("pA", "A", "r1")),
            _event("player-pickedUp-item", _player("pA", "A", "r1")),
            _event("player-dropped-item", _player("pA", "A", "r1")),
            _event(
                "player-used-ability",
                _player("pA", "A", "r1"),
                {"type": "ability", "state": {"name": "Cloudburst"}},
            ),
            _event(
                "team-won-round",
                {
                    "type": "team",
                    "id": "A",
                    "state": {"side": "attacker", "round": {"id": "A", "won": True, "winType": "opponentEliminated"}},
                },
            ),
            _event(
                "game-started-round",
                {
                    "type": "game",
                    "id": "g1",
                    "state": {
                        "map": {
                            "bounds": {"min": {"x": 0, "y": 0}, "max": {"x": 100, "y": 100}}
                        },
                        "teams": [
                            {"id": "A", "side": "defender", "loadoutValue": 1200},
                            {"id": "B", "side": "attacker", "loadoutValue": 1300},
                        ],
                    },
                },
                {"type": "round", "id": "r2", "state": {"id": "r2", "sequenceNumber": 2}},
            ),
            _event(
                "team-won-round",
                {
                    "type": "team",
                    "id": "B",
                    "state": {"side": "attacker", "round": {"id": "B", "won": True, "winType": "bombDefused"}},
                },
            ),
        ]
        feed_text = "\n".join(json.dumps({"events": [event]}) for event in feed_events)
        supplement_text = "\n".join(
            (
                json.dumps(
                    {
                        "game_id": "g1",
                        "player_id": "pA",
                        "quality": "ok",
                        "in_grid": True,
                        "interpolated": {"position": {"x": 25, "y": 25}},
                    }
                ),
                json.dumps(
                    {
                        "game_id": "g1",
                        "player_id": "pB",
                        "quality": "gap_exceeded",
                        "in_grid": True,
                        "interpolated": {"position": {"x": 90, "y": 90}},
                    }
                ),
            )
        )

        def open_stream(path):
            return io.StringIO(feed_text if path.name.startswith("events_") else supplement_text)

        team_record = GridGameRecord("A", "Alpha", "B", "Bravo", "s1", "g1", "1", "Ascent", 13, 8, True, ("Jett",))
        opponent_record = GridGameRecord("B", "Bravo", "A", "Alpha", "s1", "g1", "1", "Ascent", 8, 13, False, ("Omen",))
        with patch("matchprep.grid_deep_analysis._open_zstd_text", side_effect=open_stream):
            report = build_grid_event_report(self.root, [team_record, opponent_record], "A", "B")

        self.assertEqual(report.team_events.rounds_recorded, 2)
        self.assertEqual(report.team_events.round_wins, 1)
        self.assertEqual(report.team_events.attack_rounds, 1)
        self.assertEqual(report.team_events.attack_wins, 1)
        self.assertEqual(report.team_events.defense_rounds, 1)
        self.assertEqual(report.team_events.pistol_wins, 1)
        self.assertEqual(report.team_events.opening_kills, 1)
        self.assertEqual(report.team_events.opening_kill_round_wins, 1)
        self.assertEqual(report.team_events.kills, 1)
        self.assertEqual(report.team_events.damage_events, 1)
        self.assertEqual(report.team_events.team_damage_events, 1)
        self.assertEqual(report.team_events.plants, 1)
        self.assertEqual(report.opponent_events.defuse_attempts, 1)
        self.assertEqual(report.opponent_events.defuse_stops, 1)
        self.assertEqual(report.team_events.ultimate_orbs, 1)
        self.assertEqual(report.team_events.items_picked_up, 1)
        self.assertEqual(report.team_events.items_dropped, 1)
        self.assertEqual(report.team_events.round_win_types[0].label, "opponentEliminated")
        self.assertEqual(report.team_events.ability_casts, 1)
        self.assertEqual(report.team_events.in_grid_supplement_casts, 1)
        self.assertEqual(report.team_events.unmapped_positions, 0)
        self.assertEqual(report.team_events.average_starting_loadout, 850)
        self.assertEqual(report.opponent_events.round_wins, 1)
        self.assertEqual(report.opponent_events.deaths, 1)
        self.assertEqual(report.opponent_events.other_quality_positions, 1)
        self.assertEqual(report.utility_grids[0].team_cells[5], 1)
        self.assertEqual(report.utility_grids[0].opponent_samples, 0)
        self.assertEqual(report.team_events.agent_ability_usage[0].label, "Jett · Cloudburst")

    def test_reports_repeated_player_positions_for_map_overlay(self):
        bounds = {"min": {"x": 0, "y": 0}, "max": {"x": 120, "y": 120}}

        def position_event(round_id):
            state = {
                "id": "g1",
                "map": {"name": "Ascent", "bounds": bounds},
                "teams": [
                    {"id": "A", "players": [{"id": "pA", "position": {"x": 20, "y": 20}}]},
                    {"id": "B", "players": [{"id": "pB", "position": {"x": 90, "y": 90}}]},
                ],
            }
            event = _event(
                "player-killed-player",
                _player("pA", "A", round_id),
                _player("pB", "B", round_id),
            )
            event["seriesState"] = {"games": [state]}
            return event

        feed_events = [
            _event("grid-started-feed"),
            _event(
                "game-started-round",
                {
                    "type": "game",
                    "id": "g1",
                    "state": {
                        "map": {"bounds": bounds},
                        "teams": [{"id": "A", "side": "attacker"}, {"id": "B", "side": "defender"}],
                    },
                },
                {"type": "round", "id": "r1", "state": {"id": "r1"}},
            ),
            position_event("r1"),
            _event(
                "game-started-round",
                {
                    "type": "game",
                    "id": "g1",
                    "state": {
                        "map": {"bounds": bounds},
                        "teams": [{"id": "A", "side": "defender"}, {"id": "B", "side": "attacker"}],
                    },
                },
                {"type": "round", "id": "r2", "state": {"id": "r2"}},
            ),
            position_event("r2"),
        ]
        feed_text = "\n".join(json.dumps({"events": [event]}) for event in feed_events)

        def open_stream(path):
            return io.StringIO(feed_text if path.name.startswith("events_") else "")

        with patch("matchprep.grid_deep_analysis._open_zstd_text", side_effect=open_stream):
            report = build_grid_event_report(
                self.root,
                [
                    GridGameRecord("A", "Alpha", "B", "Bravo", "s1", "g1", "1", "Ascent", 13, 8, True, ("Jett",)),
                    GridGameRecord("B", "Bravo", "A", "Alpha", "s1", "g1", "1", "Ascent", 8, 13, False, ("Omen",)),
                ],
                "A",
                "B",
            )

        self.assertEqual([item.map_name for item in report.position_maps], ["Ascent"])
        alpha_hotspot = next(item for item in report.position_maps[0].hotspots if item.team == "Alpha")
        self.assertEqual(alpha_hotspot.rounds, 2)
        self.assertEqual(alpha_hotspot.appearances, 2)

    def test_reports_contact_timing_trade_window_and_repeated_cast_fingerprints(self):
        bounds = {"min": {"x": 0, "y": 0}, "max": {"x": 100, "y": 100}}

        def game_round(round_id):
            return _event(
                "game-started-round",
                {
                    "type": "game",
                    "id": "g1",
                    "state": {
                        "map": {"bounds": bounds},
                        "teams": [
                            {"id": "A", "side": "attacker"},
                            {"id": "B", "side": "defender"},
                        ],
                    },
                },
                {"type": "round", "id": round_id, "state": {"id": round_id}},
            )

        def player_event(event_type, actor_id, actor_team, target_id, target_team, round_id):
            actor = _player(actor_id, actor_team, round_id)
            target = _player(target_id, target_team, round_id)
            target["state"]["position"] = {"x": 25, "y": 25}
            return _event(event_type, actor, target)

        def at(timestamp, event):
            event["id"] = f"evt-{timestamp}"
            return {"occurredAt": f"2026-01-01T00:00:{timestamp:02d}.000Z", "events": [event]}

        feed_text = "\n".join(
            json.dumps(envelope)
            for envelope in (
                {"events": [_event("grid-started-feed")]},
                at(0, game_round("r1")),
                at(
                    1,
                    _event(
                        "player-used-ability",
                        _player("pA", "A", "r1"),
                        {"type": "ability", "state": {"name": "Cloudburst"}},
                    ),
                ),
                at(3, player_event("player-damaged-player", "pA", "A", "pB", "B", "r1")),
                at(5, player_event("player-killed-player", "pB", "B", "pA", "A", "r1")),
                at(7, player_event("player-killed-player", "pA2", "A", "pB", "B", "r1")),
                at(8, player_event("player-killed-player", "pB", "B", "pA3", "A", "r1")),
                at(12, player_event("player-killed-player", "pA2", "A", "pB", "B", "r1")),
                at(20, game_round("r2")),
                at(
                    21,
                    _event(
                        "player-used-ability",
                        _player("pA", "A", "r2"),
                        {"type": "ability", "state": {"name": "Cloudburst"}},
                    ),
                ),
                at(22, player_event("player-damaged-player", "pA", "A", "pB", "B", "r2")),
            )
        )
        supplement_text = "\n".join(
            json.dumps(
                {
                    "game_id": "g1",
                    "player_id": "pA",
                    "ability": "Cloudburst",
                    "in_grid": True,
                    "quality": "ok",
                    "interpolated": {
                        "position": {"x": 25, "y": 25},
                        "view": {"x": 0.7, "y": 0.7, "z": 0},
                        "velocity": {"x": 250, "y": 0, "z": 0},
                    },
                }
            )
            for _ in range(2)
        )

        def open_stream(path):
            return io.StringIO(feed_text if path.name.startswith("events_") else supplement_text)

        with patch("matchprep.grid_deep_analysis._open_zstd_text", side_effect=open_stream):
            report = build_grid_event_report(
                self.root,
                [
                    GridGameRecord("A", "Alpha", "B", "Bravo", "s1", "g1", "1", "Ascent", 13, 8, True, ("Jett",)),
                    GridGameRecord("B", "Bravo", "A", "Alpha", "s1", "g1", "1", "Ascent", 8, 13, False, ("Omen",)),
                ],
                "A",
                "B",
            )

        alpha = next(item for item in report.scouting_signals if item.team == "Alpha")
        self.assertEqual(alpha.contact_and_cast_rounds, 2)
        self.assertEqual(alpha.casts_before_contact, 2)
        self.assertEqual(alpha.median_contact_to_first_cast_seconds, -1.5)
        self.assertEqual(alpha.timestamped_deaths, 2)
        self.assertEqual(alpha.traded_deaths, 1)
        self.assertEqual(alpha.untraded_deaths, 1)
        self.assertEqual(alpha.untraded_death_rate, 0.5)
        self.assertEqual(alpha.untraded_hotspots[0].deaths, 1)
        self.assertEqual(alpha.ability_fingerprints[0].casts, 2)
        self.assertEqual(alpha.ability_fingerprints[0].aim_sector, "NE")
        self.assertEqual(alpha.ability_fingerprints[0].movement, "moving")


if __name__ == "__main__":
    unittest.main()