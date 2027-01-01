import unittest

from valorant_map_feature import (
    AnalysisContext,
    GridDefinition,
    PositionObservation,
    annotation_from_model_response,
    build_context_input,
    find_repeated_operator_holds,
    find_patterns,
    grid_cell_center,
)


def observation(
    evidence_id: str,
    x: float,
    *,
    context: AnalysisContext = AnalysisContext.OPERATOR_HOLD,
    weapon: str | None = "Operator",
    player_id: str | None = "player-1",
    map_id: str = "ascent",
    y: float = 0.4,
    direction: float | None = None,
    hold_seconds: float | None = None,
) -> PositionObservation:
    return PositionObservation(
        evidence_id=evidence_id,
        map_id=map_id,
        context=context,
        x=x,
        y=y,
        round_id=f"round-{evidence_id}",
        player_id=player_id,
        agent="Jett",
        weapon=weapon,
        site="A",
        direction=direction,
        hold_seconds=hold_seconds,
    )


class MapFeatureTests(unittest.TestCase):
    def test_grid_cell_converts_to_normalized_center(self) -> None:
        self.assertEqual(grid_cell_center("C7", GridDefinition("ascent", 8, 12)), (2.5 / 8, 6.5 / 12))

    def test_grid_cell_outside_definition_is_rejected(self) -> None:
        with self.assertRaises(ValueError):
            grid_cell_center("I1", GridDefinition("ascent", 8, 12))

    def test_grid_dimensions_must_be_integers(self) -> None:
        with self.assertRaises(ValueError):
            GridDefinition("ascent", 8.5, 12)

    def test_context_input_filters_to_operator_holds(self) -> None:
        evidence = [
            observation("a", 0.2),
            observation("b", 0.3, weapon="Vandal"),
            observation("c", 0.4, context=AnalysisContext.ROTATION, weapon=None),
        ]

        packet = build_context_input(AnalysisContext.OPERATOR_HOLD, evidence, map_id="ascent")

        self.assertEqual([item["evidence_id"] for item in packet["evidence"]], ["a"])
        self.assertIn("do not invent coordinates", packet["instruction"])

    def test_rotation_context_sorts_timestamped_evidence(self) -> None:
        later = PositionObservation(
            evidence_id="later",
            map_id="ascent",
            context=AnalysisContext.ROTATION,
            x=0.8,
            y=0.4,
            round_id="12",
            timestamp="2026-01-01T10:05:00Z",
        )
        earlier = PositionObservation(
            evidence_id="earlier",
            map_id="ascent",
            context=AnalysisContext.ROTATION,
            x=0.2,
            y=0.4,
            round_id="12",
            timestamp="2026-01-01T10:04:00Z",
        )

        packet = build_context_input(AnalysisContext.ROTATION, [later, earlier])

        self.assertEqual([item["evidence_id"] for item in packet["evidence"]], ["earlier", "later"])

    def test_repeated_operator_hold_uses_observed_medoid(self) -> None:
        cluster, = find_repeated_operator_holds(
            [observation("a", 0.20), observation("b", 0.22), observation("c", 0.23)],
            radius=0.04,
        )

        self.assertEqual(cluster.evidence_ids, ("a", "b", "c"))
        self.assertEqual(cluster.x, 0.22)

    def test_operator_points_merge_at_the_middle_only_when_directions_match(self) -> None:
        patterns = find_patterns(
            AnalysisContext.OPERATOR_HOLD,
            [
                observation("a", 0.20, direction=359),
                observation("b", 0.22, direction=1),
                observation("c", 0.21, direction=180),
            ],
            radius=0.04,
        )

        self.assertEqual(len(patterns), 2)
        merged = next(item for item in patterns if len(item.evidence) == 2)
        self.assertAlmostEqual(merged.pin.x, 0.21)
        self.assertAlmostEqual(merged.pin.direction, 0, delta=0.01)

    def test_annotation_uses_evidence_coordinates_not_model_coordinates(self) -> None:
        supplied = [observation("a", 0.20), observation("b", 0.22)]
        annotation = annotation_from_model_response(
            AnalysisContext.OPERATOR_HOLD,
            {
                "label": "Repeated Operator hold",
                "summary": "The player held this area in two rounds.",
                "confidence": 0.9,
                "evidence_ids": ["a", "b"],
            },
            supplied,
        )

        self.assertEqual(annotation.x, 0.20)
        self.assertEqual(annotation.map_id, "ascent")

    def test_annotation_rejects_model_generated_coordinates(self) -> None:
        with self.assertRaisesRegex(ValueError, "cannot choose coordinates"):
            annotation_from_model_response(
                AnalysisContext.OPERATOR_HOLD,
                {
                    "label": "Hold",
                    "summary": "Observed.",
                    "confidence": 0.8,
                    "evidence_ids": ["a"],
                    "x": 0.99,
                },
                [observation("a", 0.2)],
            )

    def test_annotation_rejects_unknown_evidence(self) -> None:
        with self.assertRaisesRegex(ValueError, "not supplied"):
            annotation_from_model_response(
                AnalysisContext.OPERATOR_HOLD,
                {
                    "label": "Hold",
                    "summary": "Observed.",
                    "confidence": 0.8,
                    "evidence_ids": ["missing"],
                },
                [observation("a", 0.2)],
            )


if __name__ == "__main__":
    unittest.main()