import gzip
import json
import tempfile
import unittest
from datetime import datetime, timedelta
from pathlib import Path

from valorant_map_feature import (
    AnalysisContext,
    MapService,
    find_map,
    import_grid_lines,
    load_maps,
    pin_from_coordinates,
)
from valorant_map_feature.sample import sample_ability_lines, sample_lines

WEB = Path(__file__).resolve().parent.parent / "valorant_map_feature" / "web"


def edited_sample(change) -> list[str]:
    envelopes = [json.loads(line) for line in sample_lines(find_map("ascent"))]
    return [json.dumps(item) for item in change(envelopes)]


class MapTests(unittest.TestCase):
    def test_ascent_matches_the_reference_picture(self) -> None:
        # Label centres measured on the 860 px valorantmaps.gg reference image.
        expected = {"A Site": (301, 123), "B Site": (245, 634), "Mid Top": (571, 327), "Defender Spawn": (113, 373)}
        ascent = find_map("Ascent")
        for callout in ascent.callouts:
            if callout.label in expected:
                x, y = ascent.to_image(callout.world_x, callout.world_y)
                self.assertAlmostEqual(x * 860, expected[callout.label][0], delta=6)
                self.assertAlmostEqual(y * 860, expected[callout.label][1], delta=6)

    def test_every_map_has_an_image_and_callouts_inside_it(self) -> None:
        self.assertEqual(len(load_maps()), 13)
        for item in load_maps():
            with self.subTest(item.name):
                self.assertTrue((WEB / "maps" / f"{item.map_id}.png").is_file())
                self.assertGreater(len(item.as_dict()["callouts"]), 10)

    def test_codename_finds_the_map(self) -> None:
        self.assertEqual(find_map("Triad").name, "Haven")

    def test_external_coordinates_are_pinned(self) -> None:
        pin = pin_from_coordinates("ascent", 6153.585, -6626.2114, label="Hold")
        self.assertEqual(pin.callout, "A Site")
        with self.assertRaises(ValueError):
            pin_from_coordinates("ascent", 999999, 0, label="Hold")
        with self.assertRaises(ValueError):
            pin_from_coordinates("ascent", None, 0, label="Hold")


class GridImportTests(unittest.TestCase):
    def test_rolled_back_round_is_removed(self) -> None:
        def change(envelopes):
            last = max(i for i, item in enumerate(envelopes) if item["events"][0]["type"] == "team-won-round")
            envelopes[last]["events"][0]["type"] = "game-!started-round"
            return envelopes

        self.assertEqual(import_grid_lines(edited_sample(change)).round_count, 5)

    def test_replayed_round_replaces_the_original(self) -> None:
        def change(envelopes):
            start = max(i for i, item in enumerate(envelopes) if item["events"][0]["type"] == "game-started-round")
            return envelopes + envelopes[start:]

        original = import_grid_lines(sample_lines(find_map("ascent")))
        replayed = import_grid_lines(edited_sample(change))
        self.assertEqual(replayed.observations, original.observations)

    def test_unusable_data_is_counted(self) -> None:
        def change(envelopes):
            kills = [item for item in envelopes if item["events"][0]["type"] == "player-killed-player"]
            kills[0]["events"][0]["actor"]["state"]["game"]["position"] = {"x": -50751, "y": 0}
            kills[1]["events"][0]["actor"]["state"]["game"]["position"] = None
            return envelopes

        lines = edited_sample(change) + ['{"events": [{"type": "player-killed-player"']
        skipped = import_grid_lines(lines).skipped
        self.assertEqual(
            skipped, {"position outside the map": 1, "event without a position": 1, "unreadable line": 1}
        )

    def test_unknown_map_is_reported_instead_of_pinned(self) -> None:
        def change(envelopes):
            for item in envelopes:
                for role in ("actor", "target"):
                    state = item["events"][0][role].get("state", {})
                    if "map" in state:
                        state["map"]["name"] = "newmap"
            return envelopes

        result = import_grid_lines(edited_sample(change))
        self.assertEqual(result.observations, [])
        self.assertEqual(result.skipped["game on unsupported map 'newmap'"], 1)

    def test_operator_shot_is_pinned_but_death_alone_is_not(self) -> None:
        def change(envelopes):
            kills = [item["events"][0] for item in envelopes if item["events"][0]["type"] == "player-killed-player"]
            kills[0]["type"] = "player-damaged-player"
            kills[0]["actor"]["stateDelta"] = {"game": {"damageDealtSources": [{"source": {"name": "operator"}}]}}
            for kill in kills[1:]:
                kill["actor"]["stateDelta"] = {"round": {"weaponKills": {"vandal": 1}}}
            kills[1]["actor"], kills[1]["target"] = kills[1]["target"], kills[1]["actor"]
            return envelopes

        found = [
            item
            for item in import_grid_lines(edited_sample(change)).observations
            if item.context is AnalysisContext.OPERATOR_HOLD
        ]
        self.assertEqual([item.event for item in found], ["player-damaged-player"])
        self.assertIsNotNone(found[0].direction)

    def test_supplement_finds_stationary_operator_holds_over_three_seconds(self) -> None:
        imported = import_grid_lines(
            sample_lines(find_map("ascent")), sample_ability_lines(find_map("ascent"))
        )
        holds = [item for item in imported.observations if item.hold_seconds is not None]

        self.assertTrue(imported.ability_supplement_available)
        self.assertTrue(holds)
        self.assertTrue(all(item.hold_seconds > 3 and item.direction is not None for item in holds))

    def test_exactly_three_seconds_does_not_count_as_a_hold(self) -> None:
        grid = [json.loads(line) for line in sample_lines(find_map("ascent"))]
        supplement = [json.loads(line) for line in sample_ability_lines(find_map("ascent"))]
        events = {event["id"]: envelope for envelope in grid for event in envelope["events"]}
        for index in range(1, len(supplement), 2):
            previous = datetime.fromisoformat(supplement[index - 1]["occurred_at"].replace("Z", "+00:00"))
            timestamp = (previous + timedelta(seconds=3)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
            supplement[index]["occurred_at"] = timestamp
            events[supplement[index]["grid_event_id"]]["occurredAt"] = timestamp

        imported = import_grid_lines(
            [json.dumps(item) for item in grid], [json.dumps(item) for item in supplement]
        )
        self.assertFalse(any(item.hold_seconds is not None for item in imported.observations))

    def test_stationary_hold_rejects_movement_and_turning(self) -> None:
        for change in ("move", "turn"):
            with self.subTest(change=change):
                grid = [json.loads(line) for line in sample_lines(find_map("ascent"))]
                supplement = [json.loads(line) for line in sample_ability_lines(find_map("ascent"))]
                first, second = supplement[:2]
                if change == "move":
                    second["interpolated"]["position"]["x"] += 200
                else:
                    second["interpolated"]["view"]["x"] *= -1
                    second["interpolated"]["view"]["y"] *= -1

                imported = import_grid_lines(
                    [json.dumps(item) for item in grid], [json.dumps(item) for item in supplement]
                )
                first_round = [
                    item for item in imported.observations
                    if item.context is AnalysisContext.OPERATOR_HOLD and item.round_id.endswith(":1")
                ]
                self.assertFalse(any(item.hold_seconds is not None for item in first_round))

    def test_other_weapons_never_create_operator_points(self) -> None:
        def change(envelopes):
            for envelope in envelopes:
                for event in envelope["events"]:
                    if event["type"] == "round-ended-freezetime":
                        for team in event["seriesState"]["games"][0]["teams"]:
                            for player in team["players"]:
                                if player["id"] == "1":
                                    player["inventory"]["items"] = [{"id": "vandal"}]
                    if event["type"] == "player-killed-player":
                        event["actor"]["stateDelta"]["round"]["weaponKills"] = {"vandal": 1}
            return envelopes

        imported = import_grid_lines(
            edited_sample(change), sample_ability_lines(find_map("ascent"))
        )
        self.assertFalse(any(item.context is AnalysisContext.OPERATOR_HOLD for item in imported.observations))

    def test_later_operator_use_can_resolve_unknown_earlier_ownership(self) -> None:
        def remove_inventory(envelopes):
            for envelope in envelopes:
                for event in envelope["events"]:
                    if event["type"] == "round-ended-freezetime":
                        for team in event["seriesState"]["games"][0]["teams"]:
                            for player in team["players"]:
                                if player["id"] == "1":
                                    player.pop("inventory")
            return envelopes

        imported = import_grid_lines(
            edited_sample(remove_inventory), sample_ability_lines(find_map("ascent"))
        )
        self.assertTrue(any(item.hold_seconds is not None for item in imported.observations))

    def test_operator_pickup_and_drop_update_ownership(self) -> None:
        def inject(envelopes, action):
            if action == "pickup":
                for envelope in envelopes:
                    for event in envelope["events"]:
                        if event["type"] == "round-ended-freezetime":
                            for team in event["seriesState"]["games"][0]["teams"]:
                                for player in team["players"]:
                                    if player["id"] == "1":
                                        player["inventory"]["items"] = [{"id": "vandal"}]
            first_ability = next(
                envelope
                for envelope in envelopes
                if envelope["events"][0]["type"] == "player-used-ability"
                and envelope["events"][0]["actor"]["id"] == "1"
            )
            ability = first_ability["events"][0]
            ownership_event = {
                "id": f"{action}-operator",
                "type": "player-pickedUp-item" if action == "pickup" else "player-dropped-item",
                "actor": ability["actor"],
                "target": {"type": "item", "id": "operator", "state": {"id": "operator", "name": "Operator"}},
                "seriesState": {},
            }
            if action == "pickup":
                first_ability["events"].insert(0, ownership_event)
            else:
                first_ability["events"].append(ownership_event)
            return envelopes

        for action in ("pickup", "drop"):
            with self.subTest(action=action):
                imported = import_grid_lines(
                    edited_sample(lambda envelopes: inject(envelopes, action)),
                    sample_ability_lines(find_map("ascent")),
                )
                first_round = [
                    item for item in imported.observations
                    if item.context is AnalysisContext.OPERATOR_HOLD and item.round_id.endswith(":1")
                ]
                if action == "pickup":
                    self.assertTrue(any(item.hold_seconds is not None for item in first_round))
                else:
                    self.assertFalse(any(item.hold_seconds is not None for item in first_round))


class ServiceTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_every_context_works_on_every_map(self) -> None:
        service = MapService(self.folder)
        for item in load_maps():
            for context in AnalysisContext:
                with self.subTest(map=item.name, context=context.value):
                    result = service.analyze(item.map_id, context)
                    self.assertTrue(result["source"]["sample"])
                    self.assertTrue(result["annotations"])

    def test_operator_hold_is_pinned_at_the_repeated_spot(self) -> None:
        result = MapService(self.folder).analyze("ascent", "operator_hold")
        first = result["annotations"][0]
        self.assertEqual((first["callout"], first["facts"]["rounds"]), ("A Site", 4))
        self.assertAlmostEqual(first["x"], 0.350, delta=0.01)
        self.assertAlmostEqual(first["y"], 0.1425, delta=0.01)
        self.assertIsNotNone(first["direction"])
        self.assertIsNone(first["radius"])
        self.assertGreater(first["spread"], 0)

    def test_added_grid_files_replace_the_sample(self) -> None:
        service = MapService(self.folder)
        service.analyze("haven", "operator_hold")
        with gzip.open(self.folder / "events_1_grid.jsonl.gz", "wt", encoding="utf-8") as output:
            output.write("\n".join(sample_lines(find_map("haven"))))

        result = service.analyze("haven", "operator_hold")
        self.assertFalse(result["source"]["sample"])
        self.assertTrue(result["annotations"])
        self.assertEqual(service.analyze("bind", "operator_hold")["annotations"], [])

    def test_supplement_files_are_joined_without_becoming_match_files(self) -> None:
        ability_folder = self.folder / "val-ability-supplements"
        ability_folder.mkdir()
        with gzip.open(self.folder / "events_sample_grid.jsonl.gz", "wt", encoding="utf-8") as output:
            output.write("\n".join(sample_lines(find_map("ascent"))))
        with gzip.open(ability_folder / "sample.jsonl.gz", "wt", encoding="utf-8") as output:
            output.write("\n".join(sample_ability_lines(find_map("ascent"))))

        result = MapService(self.folder).analyze("ascent", "operator_hold")

        self.assertFalse(result["source"]["sample"])
        self.assertEqual(result["source"]["series"], 1)
        self.assertTrue(any(item["facts"].get("max_hold_seconds") for item in result["annotations"]))
        self.assertFalse(any("No ability supplement" in warning for warning in result["warnings"]))

    def test_zstd_file_is_read(self) -> None:
        try:
            from compression import zstd
        except ImportError:
            self.skipTest("needs Python 3.14+")
        with zstd.open(self.folder / "events_1_grid.jsonl.zst", "wt", encoding="utf-8") as output:
            output.write("\n".join(sample_lines(find_map("lotus"))))
        self.assertTrue(MapService(self.folder).analyze("lotus", "rotation")["annotations"])

    def test_two_ais_choose_and_describe_without_moving_the_pin(self) -> None:
        seen = {}

        def reader(instruction, payload):
            seen["reader"] = payload
            return {"findings": [{"pattern_id": "p1", "confidence": 0.9}]}

        def narrator(instruction, payload):
            seen["narrator"] = payload
            return {"annotations": [{"pattern_id": "p1", "label": "A Site Operator", "summary": "Held in 4 of 6 rounds."}]}

        plain = MapService(self.folder).analyze("ascent", "operator_hold")
        result = MapService(self.folder, reader=reader, narrator=narrator).analyze(
            "ascent", "operator_hold", use_ai=True
        )
        only, = result["annotations"]
        self.assertEqual((only["label"], only["confidence"], result["warnings"]), ("A Site Operator", 0.9, []))
        self.assertEqual((only["x"], only["y"]), (plain["annotations"][0]["x"], plain["annotations"][0]["y"]))
        self.assertEqual(len(seen["reader"]["patterns"]), 2)
        self.assertEqual(len(seen["narrator"]["findings"]), 1)

    def test_invented_number_falls_back_to_calculated_text(self) -> None:
        service = MapService(
            self.folder,
            reader=lambda *_: {"findings": [{"pattern_id": "p1", "confidence": 1}]},
            narrator=lambda *_: {"annotations": [{"pattern_id": "p1", "label": "Hold", "summary": "Seen 97 times."}]},
        )
        result = service.analyze("ascent", "operator_hold", use_ai=True)
        self.assertIn("4 of 6", result["annotations"][0]["summary"])
        self.assertIn("number that is not in the data", result["warnings"][0])


if __name__ == "__main__":
    unittest.main()
