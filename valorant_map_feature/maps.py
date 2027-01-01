"""Map catalogue: calibration and callouts for every standard Valorant map."""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path


@dataclass(frozen=True, slots=True)
class Callout:
    region: str
    name: str
    world_x: float
    world_y: float

    @property
    def label(self) -> str:
        return f"{self.region.removesuffix(' Side')} {self.name}"


@dataclass(frozen=True, slots=True)
class MapDefinition:
    """One map image together with its game-world to image transform."""

    map_id: str
    name: str
    codename: str
    x_multiplier: float
    y_multiplier: float
    x_offset: float
    y_offset: float
    callouts: tuple[Callout, ...]

    def to_image(self, world_x: float, world_y: float) -> tuple[float, float]:
        """Convert GRID/game coordinates (centimetres) to normalized image points.

        Riot's transform swaps the axes: the image's horizontal axis follows the
        game's y axis, and the vertical axis follows the game's x axis.
        """

        for value in (world_x, world_y):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("coordinates must be finite numbers")
        x = world_y * self.x_multiplier + self.x_offset
        y = world_x * self.y_multiplier + self.y_offset
        if not 0 <= x <= 1 or not 0 <= y <= 1:
            raise ValueError(f"position ({world_x}, {world_y}) is outside {self.name}")
        return x, y

    def nearest_callout(self, world_x: float, world_y: float) -> Callout:
        return min(self.callouts, key=lambda item: math.hypot(item.world_x - world_x, item.world_y - world_y))

    def image_distance(self, metres: float) -> float:
        return metres * 100 * abs(self.x_multiplier)

    def image_direction(self, world_dx: float, world_dy: float) -> float:
        """Convert a game-world direction to clockwise degrees on the map image."""

        for value in (world_dx, world_dy):
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
                raise ValueError("direction components must be finite numbers")
        image_dx = world_dy * self.x_multiplier
        image_dy = world_dx * self.y_multiplier
        if image_dx == 0 and image_dy == 0:
            raise ValueError("direction must not be zero")
        return math.degrees(math.atan2(image_dy, image_dx)) % 360

    def as_dict(self) -> dict[str, object]:
        callouts = []
        for callout in self.callouts:
            x, y = self.to_image(callout.world_x, callout.world_y)
            callouts.append({"label": callout.label, "region": callout.region, "x": x, "y": y})
        return {
            "mapId": self.map_id,
            "mapName": self.name,
            "imageUrl": f"maps/{self.map_id}.png",
            "callouts": callouts,
        }


@lru_cache(maxsize=1)
def load_maps() -> tuple[MapDefinition, ...]:
    content = json.loads(Path(__file__).with_name("maps.json").read_text(encoding="utf-8"))
    return tuple(
        MapDefinition(
            map_id=item["id"],
            name=item["name"],
            codename=item["codename"],
            x_multiplier=item["x_multiplier"],
            y_multiplier=item["y_multiplier"],
            x_offset=item["x_offset"],
            y_offset=item["y_offset"],
            callouts=tuple(Callout(**callout) for callout in item["callouts"]),
        )
        for item in content["maps"]
    )


def find_map(name: str) -> MapDefinition | None:
    """Find a map by display name or by Riot's internal codename."""

    key = name.strip().casefold()
    return next((item for item in load_maps() if key in (item.map_id, item.codename.casefold())), None)
