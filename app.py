"""Run the local browser demo for Valorant match preparation."""

from __future__ import annotations

import argparse
import json
from dataclasses import asdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlparse

from matchprep.ai_synthesis import AIUnavailableError, AISynthesisError, generate_coaching_possibilities
from matchprep.analysis import compare_teams
from matchprep.csv_import import MatchDataError, parse_match_csv


PROJECT_ROOT = Path(__file__).resolve().parent
MAX_REQUEST_BYTES = 2 * 1024 * 1024
STATIC_FILES = {
    "/": (PROJECT_ROOT / "ui" / "index.html", "text/html; charset=utf-8"),
    "/app.js": (PROJECT_ROOT / "ui" / "app.js", "text/javascript; charset=utf-8"),
    "/styles.css": (PROJECT_ROOT / "ui" / "styles.css", "text/css; charset=utf-8"),
}


class PayloadTooLargeError(ValueError):
    """Raised when an incoming JSON request exceeds the demo size limit."""


class MatchPrepHandler(BaseHTTPRequestHandler):
    server_version = "MatchPrepDemo/1.0"

    def do_GET(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/samples":
            self._send_samples()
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
        if path not in {"/api/analyze", "/api/synthesize"}:
            self._send_json(404, {"error": "API endpoint not found."})
            return

        try:
            payload = self._read_json()
            report = self._build_report(payload)
            if path == "/api/analyze":
                self._send_json(200, asdict(report))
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
                "team_csv": (PROJECT_ROOT / "data" / "cloud9_history.csv").read_text(encoding="utf-8-sig"),
                "opponent_csv": (PROJECT_ROOT / "data" / "opponent.csv").read_text(encoding="utf-8-sig"),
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