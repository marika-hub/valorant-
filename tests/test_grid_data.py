import csv
import tempfile
import unittest
from pathlib import Path

from matchprep.grid_data import GridDataError, build_grid_report, list_grid_teams, read_grid_games


class GridDataTests(unittest.TestCase):
    GAMES_FIELDS = (
        "title",
        "series_id",
        "game_id",
        "game_number",
        "map",
        "finished",
        "winner_team_id",
        "team1_id",
        "team1_name",
        "team1_side",
        "team1_score",
        "team2_id",
        "team2_name",
        "team2_side",
        "team2_score",
        "patch",
        "started_at",
        "session",
        "session_valid",
    )
    ROSTERS_FIELDS = (
        "title",
        "series_id",
        "game_id",
        "game_number",
        "team_id",
        "team_name",
        "side",
        "character_name",
        "session",
        "participation_status",
    )
    AGENTS = ("Jett", "Omen", "Sova", "Raze", "Killjoy")

    @staticmethod
    def _write_csv(path, fields, rows):
        with path.open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=fields)
            writer.writeheader()
            writer.writerows(rows)

    def _create_data_dir(self, root):
        data_dir = root / "grid-data"
        meta_dir = data_dir / "meta"
        meta_dir.mkdir(parents=True)
        val_dir = data_dir / "val"
        val_dir.mkdir()
        games = [
            {
                "title": "val",
                "series_id": "series-1",
                "game_id": "game-alpha",
                "game_number": "1",
                "map": "Lotus",
                "finished": "true",
                "winner_team_id": "alpha-id",
                "team1_id": "alpha-id",
                "team1_name": "Alpha",
                "team1_side": "attack",
                "team1_score": "13",
                "team2_id": "bravo-id",
                "team2_name": "Bravo",
                "team2_side": "defense",
                "team2_score": "8",
                "patch": "10.04",
                "started_at": "2025-01-16T22:00:00Z",
                "session": "1",
                "session_valid": "true",
            },
            {
                "title": "val",
                "series_id": "series-2",
                "game_id": "game-bravo",
                "game_number": "1",
                "map": "Lotus",
                "finished": "true",
                "winner_team_id": "alpha-id",
                "team1_id": "bravo-id",
                "team1_name": "Bravo",
                "team1_side": "attack",
                "team1_score": "8",
                "team2_id": "alpha-id",
                "team2_name": "Alpha",
                "team2_side": "defense",
                "team2_score": "13",
                "patch": "10.05",
                "started_at": "2025-02-16T22:00:00Z",
                "session": "1",
                "session_valid": "true",
            },
            {
                "title": "val",
                "series_id": "series-invalid",
                "game_id": "game-invalid",
                "game_number": "1",
                "map": "Ascent",
                "finished": "true",
                "winner_team_id": "alpha-id",
                "team1_id": "alpha-id",
                "team1_name": "Alpha",
                "team1_side": "attack",
                "team1_score": "13",
                "team2_id": "bravo-id",
                "team2_name": "Bravo",
                "team2_side": "defense",
                "team2_score": "5",
                "patch": "10.04",
                "started_at": "2025-01-17T22:00:00Z",
                "session": "1",
                "session_valid": "false",
            },
            {
                "title": "lol",
                "series_id": "series-lol",
                "game_id": "game-lol",
                "game_number": "1",
                "map": "Summoner's Rift",
                "finished": "true",
                "winner_team_id": "alpha-id",
                "team1_id": "alpha-id",
                "team1_name": "Alpha",
                "team1_side": "blue",
                "team1_score": "20",
                "team2_id": "bravo-id",
                "team2_name": "Bravo",
                "team2_side": "red",
                "team2_score": "10",
                "patch": "14.01",
                "started_at": "2025-01-17T22:00:00Z",
                "session": "1",
                "session_valid": "true",
            },
        ]
        rosters = []
        for game_id, series_id, alpha_agents, bravo_agents, title in (
            ("game-alpha", "series-1", self.AGENTS, self.AGENTS, "val"),
            ("game-bravo", "series-2", self.AGENTS, self.AGENTS, "val"),
        ):
            for team_id, team_name, agents in (
                ("alpha-id", "Alpha", alpha_agents),
                ("bravo-id", "Bravo", bravo_agents),
            ):
                for agent in agents:
                    rosters.append(
                        {
                            "title": title,
                            "series_id": series_id,
                            "game_id": game_id,
                            "game_number": "1",
                            "team_id": team_id,
                            "team_name": team_name,
                            "side": "attack",
                            "character_name": agent,
                            "session": "1",
                            "participation_status": "played",
                        }
                    )
        self._write_csv(meta_dir / "games.csv", self.GAMES_FIELDS, games)
        self._write_csv(meta_dir / "rosters.csv", self.ROSTERS_FIELDS, rosters)
        with (val_dir / "series.csv").open("w", encoding="utf-8", newline="") as csv_file:
            writer = csv.DictWriter(
                csv_file,
                fieldnames=("series_id", "event", "stage", "scheduled_start", "file", "ability_supplement"),
            )
            writer.writeheader()
            writer.writerows(
                (
                    {
                        "series_id": "series-1",
                        "event": "VCT Americas 2025",
                        "stage": "Playoffs",
                        "scheduled_start": "2025-01-16T22:00:00Z",
                    },
                    {
                        "series_id": "series-2",
                        "event": "VCT Americas 2025",
                        "stage": "Playoffs",
                        "scheduled_start": "2025-02-16T22:00:00Z",
                    },
                    {
                        "series_id": "series-invalid",
                        "event": "VCT Americas 2025",
                        "stage": "Playoffs",
                        "scheduled_start": "2025-01-17T22:00:00Z",
                    },
                    {
                        "series_id": "series-lol",
                        "event": "League",
                        "stage": "Finals",
                        "scheduled_start": "2025-01-17T22:00:00Z",
                    },
                )
            )
        return data_dir

    def test_reads_valid_val_games_and_compares_maps_and_agent_compositions(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            data_dir = self._create_data_dir(Path(temporary_directory))

            games = read_grid_games(data_dir)
            teams = list_grid_teams(games)
            report = build_grid_report(games, "alpha-id", "bravo-id")

        self.assertEqual(len(games), 4)
        self.assertEqual({team["id"] for team in teams}, {"alpha-id", "bravo-id"})
        self.assertEqual(report.team_games, 2)
        self.assertEqual(report.opponent_games, 2)
        self.assertEqual(report.team_wins, 2)
        self.assertEqual(report.opponent_wins, 0)
        self.assertEqual((report.team_rounds_for, report.team_rounds_against), (26, 16))
        self.assertEqual((report.opponent_rounds_for, report.opponent_rounds_against), (16, 26))
        self.assertEqual([item.label for item in report.map_comparisons], ["Lotus"])
        self.assertEqual([item.label for item in report.composition_comparisons], ["Jett · Killjoy · Omen · Raze · Sova"])
        self.assertEqual([item.label for item in report.agent_comparisons], ["Jett", "Killjoy", "Omen", "Raze", "Sova"])
        self.assertEqual([item.label for item in report.patch_comparisons], ["10.04", "10.05"])
        self.assertEqual([item.label for item in report.event_comparisons], ["VCT Americas 2025 · Playoffs"])
        self.assertEqual(games[0].patch, "10.04")
        self.assertEqual(games[0].event, "VCT Americas 2025")
        self.assertEqual(report.map_comparisons[0].team.win_rate, 1.0)
        self.assertEqual(report.map_comparisons[0].opponent.win_rate, 0.0)
        self.assertEqual((report.map_comparisons[0].team.rounds_for, report.map_comparisons[0].team.rounds_against), (26, 16))

    def test_rejects_comparing_a_team_with_itself(self):
        with self.assertRaisesRegex(GridDataError, "different teams"):
            build_grid_report([], "alpha-id", "alpha-id")

    def test_rejects_missing_grid_metadata(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            with self.assertRaisesRegex(GridDataError, "games.csv"):
                read_grid_games(Path(temporary_directory))


if __name__ == "__main__":
    unittest.main()