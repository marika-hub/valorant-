import json
import tempfile
import threading
import unittest
from datetime import datetime, timedelta, timezone
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.request import Request, urlopen
from unittest.mock import patch

from app import (
    GRID_LICENSE_END_UTC,
    MatchPrepHandler,
    _grid_use_is_active,
    _is_loopback_binding,
    get_saved_team_csv,
    list_saved_teams,
)
from matchprep.ai_synthesis import CoachAnswer


CSV_HEADER = (
    "team,opponent,match_id,map,round_number,side,agents,round_result,event_tags\n"
    "{team},{opponent},match-1,Lotus,1,attack,Jett|Omen|Sova|Raze|Killjoy,W,retake\n"
)


class SavedTeamCatalogTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.data_dir = Path(self.temp_dir.name)
        self.catalog_patch = patch("app.DATA_DIR", self.data_dir)
        self.catalog_patch.start()
        self.addCleanup(self.catalog_patch.stop)
        self.addCleanup(self.temp_dir.cleanup)

    def test_lists_valid_team_histories_and_omits_empty_csv_files(self):
        (self.data_dir / "alpha.csv").write_text(
            CSV_HEADER.format(team="Alpha", opponent="Bravo"), encoding="utf-8"
        )
        (self.data_dir / "empty.csv").write_text("", encoding="utf-8")

        teams = list_saved_teams()

        self.assertEqual(teams, [{"id": "alpha.csv", "name": "Alpha", "match_count": 1, "round_count": 1}])
        self.assertIn("team,opponent", get_saved_team_csv("alpha.csv"))
        with self.assertRaises(KeyError):
            get_saved_team_csv("missing.csv")

    def test_api_serves_team_catalog_and_selected_history(self):
        (self.data_dir / "alpha.csv").write_text(
            CSV_HEADER.format(team="Alpha", opponent="Bravo"), encoding="utf-8"
        )
        server = ThreadingHTTPServer(("127.0.0.1", 0), MatchPrepHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            base_url = f"http://127.0.0.1:{server.server_port}"
            with urlopen(f"{base_url}/api/teams") as response:
                catalog = json.loads(response.read().decode("utf-8"))
            with urlopen(f"{base_url}/api/teams/alpha.csv") as response:
                history = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        self.assertEqual(catalog["teams"][0]["name"], "Alpha")
        self.assertIn("Alpha,Bravo", history["team_csv"])

    def test_coach_chat_api_rebuilds_csv_report_and_returns_the_answer(self):
        server = ThreadingHTTPServer(("127.0.0.1", 0), MatchPrepHandler)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        payload = {
            "team_csv": CSV_HEADER.format(team="Alpha", opponent="Bravo"),
            "opponent_csv": CSV_HEADER.format(team="Bravo", opponent="Alpha").replace(",W,", ",L,"),
            "question": "What should we review first?",
            "history": [{"role": "user", "content": "What map is shared?"}],
        }
        try:
            request = Request(
                f"http://127.0.0.1:{server.server_port}/api/chat",
                data=json.dumps(payload).encode("utf-8"),
                headers={"Content-Type": "application/json"},
            )
            with patch(
                "app.answer_coaching_question",
                return_value=CoachAnswer("Review the shared map sample.", ("MAP-01",)),
            ) as answer_question:
                with urlopen(request) as response:
                    result = json.loads(response.read().decode("utf-8"))
        finally:
            server.shutdown()
            server.server_close()
            thread.join()

        self.assertEqual(result, {"answer": "Review the shared map sample.", "evidence_ids": ["MAP-01"]})
        self.assertEqual(answer_question.call_args.args[1], payload["question"])
        self.assertEqual(answer_question.call_args.args[2], payload["history"])

    def test_grid_access_is_limited_to_loopback_server_bindings(self):
        self.assertTrue(_is_loopback_binding("127.0.0.1"))
        self.assertTrue(_is_loopback_binding("localhost"))
        self.assertTrue(_is_loopback_binding("::1"))
        self.assertFalse(_is_loopback_binding("0.0.0.0"))
        self.assertFalse(_is_loopback_binding("192.0.2.10"))

    def test_grid_use_stops_at_the_published_end_of_judging(self):
        self.assertTrue(_grid_use_is_active(GRID_LICENSE_END_UTC - timedelta(seconds=1)))
        self.assertFalse(_grid_use_is_active(GRID_LICENSE_END_UTC))
        self.assertFalse(_grid_use_is_active(datetime(2027, 2, 4, tzinfo=timezone.utc)))


if __name__ == "__main__":
    unittest.main()