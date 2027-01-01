"""Refresh the bundled map catalogue and minimap images from valorant-api.com.

Run this after Riot releases or reworks a map:

    python scripts/update_maps.py
"""

from __future__ import annotations

import json
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PACKAGE = ROOT / "valorant_map_feature"
SOURCE = "https://valorant-api.com/v1/maps"
HEADERS = {"User-Agent": "valorant-map-feature/0.2"}


def fetch(url: str) -> bytes:
    with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as response:
        return response.read()


def main() -> None:
    images = PACKAGE / "web" / "maps"
    images.mkdir(parents=True, exist_ok=True)
    maps = []
    for entry in json.loads(fetch(SOURCE))["data"]:
        # Team Deathmatch and Skirmish maps are published without a coordinate
        # transform, so positions cannot be placed on them.
        if not entry["displayIcon"] or not entry["xMultiplier"] or not entry["yMultiplier"]:
            print(f"skipped {entry['displayName']}: no coordinate calibration")
            continue
        map_id = entry["displayName"].casefold()
        (images / f"{map_id}.png").write_bytes(fetch(entry["displayIcon"]))
        maps.append(
            {
                "id": map_id,
                "name": entry["displayName"],
                "codename": entry["mapUrl"].rsplit("/", 1)[-1],
                "x_multiplier": entry["xMultiplier"],
                "y_multiplier": entry["yMultiplier"],
                "x_offset": entry["xScalarToAdd"],
                "y_offset": entry["yScalarToAdd"],
                "callouts": [
                    {
                        "region": callout["superRegionName"],
                        "name": callout["regionName"],
                        "world_x": callout["location"]["x"],
                        "world_y": callout["location"]["y"],
                    }
                    for callout in entry["callouts"] or []
                ],
            }
        )
        print(f"updated {entry['displayName']}")

    maps.sort(key=lambda item: item["id"])
    (PACKAGE / "maps.json").write_text(
        json.dumps({"source": SOURCE, "maps": maps}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
    )


if __name__ == "__main__":
    main()
