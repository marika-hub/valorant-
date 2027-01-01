"""Run the local browser demo for Valorant match preparation."""

from __future__ import annotations

import argparse
import json
import os
from dataclasses import asdict
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse

from matchprep.ai_synthesis import (
    AIUnavailableError,
    AISynthesisError,
    answer_coaching_question,
    generate_coaching_possibilities,
)
from matchprep.analysis import compare_teams
from matchprep.csv_import import MatchDataError, RoundRecord, parse_match_csv
from matchprep.grid_deep_analysis import build_grid_event_report
from matchprep.grid_data import GridDataError, build_grid_report, list_grid_teams, read_grid_games


PROJECT_ROOT = Path(__file__).resolve().parent
DATA_DIR = PROJECT_ROOT / "data"
MAX_REQUEST_BYTES = 2 * 1024 * 1024
GRID_LICENSE_END_UTC = datetime(2027, 2, 3, 23, 0, tzinfo=timezone.utc)
STATIC_FILES = {
    "/": (PROJECT_ROOT / "ui" / "index.html", "text/html; charset=utf-8"),
    "/app.js": (PROJECT_ROOT / "ui" / "app.js", "text/javascript; charset=utf-8"),
    "/styles.css": (PROJECT_ROOT / "ui" / "styles.css", "text/css; charset=utf-8"),
}


def _saved_team_histories() -> dict[str, tuple[str, list[RoundRecord]]]:
    histories = {}
    for file_path in sorted(DATA_DIR.glob("*.csv"), key=lambda path: path.name.casefold()):
        try:
            csv_text = file_path.read_text(encoding="utf-8-sig")
            records = parse_match_csv(csv_text, f"Saved history '{file_path.name}'")
        except (OSError, MatchDataError):
            continue
        histories[file_path.name] = (csv_text, records)
    return histories


def list_saved_teams() -> list[dict[str, object]]:
    return [
        {
            "id": team_id,
            "name": records[0].team,
            "match_count": len({record.match_id.casefold() for record in records}),
            "round_count": len(records),
        }
        for team_id, (_, records) in _saved_team_histories().items()
    ]


def get_saved_team_csv(team_id: str) -> str:
    try:
        csv_text, _ = _saved_team_histories()[team_id]
    except KeyError as error:
        raise KeyError(team_id) from error
    return csv_text


def _is_loopback_binding(host: str) -> bool:
    return host.strip("[]").casefold() in {"127.0.0.1", "localhost", "::1"}


def _grid_use_is_active(now: datetime | None = None) -> bool:
    current_time = now or datetime.now(timezone.utc)
    if current_time.tzinfo is None:
        current_time = current_time.replace(tzinfo=timezone.utc)
    return current_time.astimezone(timezone.utc) < GRID_LICENSE_END_UTC


def _grid_data_directory() -> Path:
    if not _grid_use_is_active():
        raise GridDataError("The GRID hackathon license period has ended; stop using this dataset.")
    configured_path = os.environ.get("STL_DATA_DIR", "").strip()
    if not configured_path:
        raise GridDataError("Set STL_DATA_DIR to the local GRID data folder before using GRID scouting.")
    return Path(configured_path)


class PayloadTooLargeError(ValueError):
    """Raised when an incoming JSON request exceeds the demo size limit."""


class MatchPrepHandler(BaseHTTPRequestHandler):
    server_version = "MatchPrepDemo/1.0"

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/samples":
            self._send_samples()
            return
        if path == "/api/grid/teams":
            if not _is_loopback_binding(self.server.server_address[0]):
                self._send_json(403, {"error": "GRID scouting is available only in the local app."})
                return
            try:
                teams = list_grid_teams(read_grid_games(_grid_data_directory()))
            except GridDataError as error:
                self._send_json(503, {"error": str(error)})
                return
            self._send_json(200, {"teams": teams})
            return
        if path == "/api/teams":
            self._send_json(200, {"teams": list_saved_teams()})
            return
        if path.startswith("/api/teams/"):
            team_id = unquote(path.removeprefix("/api/teams/"))
            try:
                csv_text = get_saved_team_csv(team_id)
            except KeyError:
                self._send_json(404, {"error": "Saved team history not found."})
                return
            self._send_json(200, {"team_csv": csv_text})
            return
        static_file = STATIC_FILES.get(path)
        if not static_file:
            self._send_json(404, {"error": "Page not found."})
            return
        file_path, content_type = static_file
        try:
            body = file_path.read_bytes()
        except OSError:
            self._send_json(500, {"error": "The demo page could not be loaded."})
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self) -> None:
        path = urlparse(self.path).path
        if path not in {"/api/analyze", "/api/synthesize", "/api/chat", "/api/grid/analyze"}:
            self._send_json(404, {"error": "API endpoint not found."})
            return
        if path == "/api/grid/analyze" and not _is_loopback_binding(self.server.server_address[0]):
            self._send_json(403, {"error": "GRID scouting is available only in the local app."})
            return

        try:
            payload = self._read_json()
            if path == "/api/grid/analyze":
                try:
                    data_dir = _grid_data_directory()
                    records = read_grid_games(data_dir)
                except GridDataError as error:
                    self._send_json(503, {"error": str(error)})
                    return
                team_id, opponent_id = payload.get("team_id"), payload.get("opponent_id")
                if not isinstance(team_id, str) or not isinstance(opponent_id, str):
                    self._send_json(400, {"error": "Choose a GRID team and a GRID opponent."})
                    return
                base_report = asdict(build_grid_report(records, team_id, opponent_id))
                event_report = build_grid_event_report(data_dir, records, team_id, opponent_id)
                event_data = asdict(event_report)
                report = {**base_report, **event_data}
                report["limitations"] = base_report["limitations"] + event_data["limitations"]
                self._send_json(200, report)
                return
            report = self._build_report(payload)
            if path == "/api/analyze":
                self._send_json(200, asdict(report))
                return
            if path == "/api/chat":
                result = answer_coaching_question(report, payload.get("question"), payload.get("history"))
                self._send_json(200, asdict(result))
                return
            result = generate_coaching_possibilities(report)
            self._send_json(200, asdict(result))
        except PayloadTooLargeError as error:
            self._send_json(413, {"error": str(error)})
        except (UnicodeDecodeError, json.JSONDecodeError):
            self._send_json(400, {"error": "Request body must be valid JSON encoded as UTF-8."})
        except MatchDataError as error:
            self._send_json(400, {"error": str(error)})
        except AIUnavailableError as error:
            self._send_json(503, {"error": str(error)})
        except AISynthesisError as error:
            self._send_json(502, {"error": str(error)})
        except ValueError as error:
            self._send_json(400, {"error": str(error)})

    def _read_json(self) -> dict:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError as error:
            raise ValueError("Invalid Content-Length header.") from error
        if content_length < 0:
            raise ValueError("Invalid Content-Length header.")
        if content_length > MAX_REQUEST_BYTES:
            raise PayloadTooLargeError("Upload is too large; keep the combined CSV data under 2 MB.")
        payload = json.loads(self.rfile.read(content_length).decode("utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be a JSON object.")
        return payload

    @staticmethod
    def _build_report(payload: dict):
        team_csv = payload.get("team_csv")
        opponent_csv = payload.get("opponent_csv")
        if not isinstance(team_csv, str) or not isinstance(opponent_csv, str):
            raise MatchDataError(["Upload one CSV for your team and one for the upcoming opponent."])
        team_records = parse_match_csv(team_csv, "Your team CSV")
        opponent_records = parse_match_csv(opponent_csv, "Opponent CSV")
        return compare_teams(team_records, opponent_records)

    def _send_samples(self) -> None:
        try:
            samples = {
                "team_csv": (DATA_DIR / "cloud9_history.csv").read_text(encoding="utf-8-sig"),
                "opponent_csv": (DATA_DIR / "opponent.csv").read_text(encoding="utf-8-sig"),
            }
        except OSError:
            self._send_json(500, {"error": "The included sample CSV files could not be loaded."})
            return
        self._send_json(200, samples)

    def _send_json(self, status: int, data: dict) -> None:
        body = json.dumps(data, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    parser = argparse.ArgumentParser(description="Start the local Valorant match-prep demo.")
    parser.add_argument("--host", default="127.0.0.1", help="Interface to bind; defaults to localhost only")
    parser.add_argument("--port", type=int, default=8000, help="HTTP port (default: 8000)")
    args = parser.parse_args()
    server = ThreadingHTTPServer((args.host, args.port), MatchPrepHandler)
    print(f"Valorant Match Prep is running at http://{args.host}:{args.port}/ (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping the demo server.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()