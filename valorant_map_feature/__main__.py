"""Run the map feature on its own: ``python -m valorant_map_feature``."""

from __future__ import annotations

import argparse
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .ai import client_from_environment
from .service import MapService, pin_from_coordinates

WEB = Path(__file__).with_name("web")
MAX_BODY = 64 * 1024


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, service: MapService, **kwargs) -> None:
        self.service = service
        super().__init__(*args, directory=str(WEB), **kwargs)

    def do_GET(self) -> None:
        url = urlsplit(self.path)
        if url.path == "/api/maps":
            ai_ready = self.service.reader is not None and self.service.narrator is not None
            self._reply(200, {"maps": self.service.maps(), "aiConfigured": ai_ready})
        elif url.path == "/api/analysis":
            query = {key: values[0] for key, values in parse_qs(url.query).items()}
            self._answer(
                lambda: self.service.analyze(
                    query.get("map", ""),
                    query.get("context", "operator_hold"),
                    player_id=query.get("player"),
                    side=query.get("side"),
                    use_ai=query.get("ai") == "1",
                )
            )
        else:
            super().do_GET()

    def do_POST(self) -> None:
        if urlsplit(self.path).path != "/api/pin":
            self._reply(404, {"error": "not found"})
            return
        self._answer(self._pin)

    def _pin(self) -> dict[str, object]:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 < length <= MAX_BODY:
            raise ValueError("request body is missing or too large")
        body = json.loads(self.rfile.read(length))
        if not isinstance(body, dict):
            raise ValueError("request body must be a JSON object")
        return pin_from_coordinates(
            str(body.get("map", "")),
            body.get("x"),
            body.get("y"),
            label=str(body.get("label") or "Marked position"),
            summary=str(body.get("summary") or ""),
            context=body.get("context") or "operator_hold",
        ).as_dict()

    def _answer(self, action) -> None:
        try:
            self._reply(200, action())
        except ValueError as error:
            self._reply(400, {"error": str(error)})

    def _reply(self, status: int, content: object) -> None:
        data = json.dumps(content, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main() -> None:
    parser = argparse.ArgumentParser(description="Valorant map feature")
    parser.add_argument("--data", default=os.environ.get("GRID_DATA_DIR", "grid_data"), help="folder of GRID files")
    parser.add_argument("--port", type=int, default=8020)
    arguments = parser.parse_args()
    service = MapService(
        arguments.data, reader=client_from_environment("reader"), narrator=client_from_environment("narrator")
    )
    server = ThreadingHTTPServer(("127.0.0.1", arguments.port), partial(Handler, service=service))
    print(f"Open http://127.0.0.1:{arguments.port}  (GRID folder: {Path(arguments.data).resolve()})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
