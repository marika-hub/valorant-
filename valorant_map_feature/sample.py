"""Synthetic GRID-format events, used until real GRID files are added.

Nothing here comes from a real match. Every map gets the same story: a Jett who
repeats an Operator spot on A, and a Sova who starts on A and rotates to B.
"""

from __future__ import annotations

import json
import random
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone

from .maps import Callout, MapDefinition

ROUNDS = 6
PLAYERS = {
    "1": ("Sample Jett", "jett", "defender"),
    "2": ("Sample Sova", "sova", "defender"),
    "3": ("Sample Raze", "raze", "attacker"),
}


def sample_lines(map_definition: MapDefinition) -> Iterator[str]:
    random_source = random.Random(map_definition.map_id)
    start = datetime(2026, 1, 1, 12, tzinfo=timezone.utc)
    game_id = f"sample-{map_definition.map_id}"
    sequence = 0

    def spot(region: str, name: str) -> Callout:
        options = [item for item in map_definition.callouts if item.region == region]
        return next((item for item in options if item.name == name), options[0])

    a_main, a_site, b_main, b_site = (
        spot("A", "Main"),
        spot("A", "Site"),
        spot("B", "Main"),
        spot("B", "Site"),
    )

    def near(callout: Callout) -> dict[str, float]:
        return {
            "x": callout.world_x + random_source.uniform(-35, 35),
            "y": callout.world_y + random_source.uniform(-35, 35),
        }

    def player(player_id: str, position: dict[str, float], delta: dict | None = None) -> dict:
        name, _, side = PLAYERS[player_id]
        state = {"id": player_id, "name": name, "side": side, "game": {"position": position}}
        return {"type": "player", "id": player_id, "state": state, "stateDelta": delta or {}}

    def line(seconds: float, kind: str, actor: dict, target: dict, state: dict | None = None) -> str:
        nonlocal sequence
        sequence += 1
        event = {
            "id": f"{game_id}-{sequence}",
            "type": kind,
            "actor": actor,
            "action": kind.split("-")[1],
            "target": target,
            "seriesState": state or {},
            "includesFullState": state is not None,
        }
        moment = (start + timedelta(seconds=seconds)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        return json.dumps(
            {
                "id": f"envelope-{sequence}",
                "occurredAt": moment,
                "seriesId": "sample",
                "sequenceNumber": sequence,
                "events": [event],
            }
        )

    game = {"type": "game", "id": game_id, "state": {"id": game_id, "map": {"name": map_definition.map_id}}}
    yield line(0, "series-started-game", {"type": "series", "id": "sample"}, game)
    for number in range(1, ROUNDS + 1):
        opened = number * 120
        live = opened + 30
        round_entity = {"type": "round", "id": f"round-{number}", "state": {"sequenceNumber": number}}
        teams = [
            {
                "id": side,
                "side": side,
                "players": [
                    {
                        "id": player_id,
                        "character": {"id": agent},
                        "inventory": {"items": [{"id": "operator" if player_id == "1" else "vandal"}]},
                    }
                    for player_id, (_, agent, player_side) in PLAYERS.items()
                    if player_side == side
                ],
            }
            for side in ("defender", "attacker")
        ]
        yield line(opened, "game-started-round", game, round_entity)
        yield line(
            live,
            "round-ended-freezetime",
            round_entity,
            {"type": "freezetime", "id": "freezetime"},
            {"id": "sample", "valid": True, "games": [{"id": game_id, "teams": teams}]},
        )
        yield line(
            live + 8, "player-used-ability", player("2", near(a_site)), {"type": "ability", "id": "recon-bolt"}
        )
        # The Jett repeats the A spot in four rounds and plays B in the other two.
        hold = a_site if number <= 4 else b_site
        hold_position = near(hold)
        aim_target = near(a_main if number <= 4 else b_main)
        operator_actor = player("1", hold_position)
        operator_actor["state"]["game"]["view"] = {
            "x": aim_target["x"] - hold_position["x"],
            "y": aim_target["y"] - hold_position["y"],
            "z": 0,
        }
        for aim_seconds in (live + 10, live + 15):
            yield line(
                aim_seconds,
                "player-used-ability",
                operator_actor,
                {"type": "ability", "id": "updraft"},
            )
        yield line(
            live + 20 + number,
            "player-killed-player",
            player("1", hold_position, {"round": {"weaponKills": {"operator": 1}}}),
            player("3", near(a_main if number <= 4 else b_main)),
        )
        if number % 2:
            yield line(
                live + 45, "player-used-ability", player("2", near(b_site)), {"type": "ability", "id": "recon-bolt"}
            )
            yield line(live + 60, "team-won-round", {"type": "team", "id": "defender"}, round_entity)


def sample_ability_lines(map_definition: MapDefinition) -> Iterator[str]:
    """Return deterministic supplement records that show a 5-second Operator hold."""

    for line in sample_lines(map_definition):
        envelope = json.loads(line)
        for event in envelope["events"]:
            if event["type"] != "player-used-ability" or str(event.get("actor", {}).get("id")) != "1":
                continue
            actor = event["actor"]
            position = actor["state"]["game"]["position"]
            view = actor["state"]["game"]["view"]
            yield json.dumps(
                {
                    "series_id": "sample",
                    "game_id": f"sample-{map_definition.map_id}",
                    "grid_event_id": event["id"],
                    "in_grid": True,
                    "occurred_at": envelope["occurredAt"],
                    "player_id": "1",
                    "quality": "ok",
                    "interpolated": {
                        "position": {**position, "z": 0},
                        "view": view,
                        "velocity": {"x": 0, "y": 0, "z": 0},
                    },
                }
            )
