import unittest

from matchprep.analysis import compare_teams
from matchprep.csv_import import RoundRecord


class ExpandedComparisonTests(unittest.TestCase):
    @staticmethod
    def _record(team, opponent, won):
        return RoundRecord(
            team=team,
            opponent=opponent,
            match_id=f"{team}-match-1",
            map_name="Lotus",
            round_number=1,
            side="attack",
            agents=("Jett", "Omen", "Sova", "Raze", "Killjoy"),
            won=won,
            event_tags=("retake", "opening-pick"),
        )

    def test_compares_shared_compositions_and_event_tags(self):
        report = compare_teams(
            [self._record("Alpha", "Bravo", True)],
            [self._record("Bravo", "Alpha", False)],
        )

        self.assertEqual(len(report.composition_comparisons), 1)
        self.assertEqual(report.composition_comparisons[0].team.wins, 1)
        self.assertEqual(
            {item.label for item in report.event_tag_comparisons},
            {"retake", "opening-pick"},
        )
        self.assertTrue(any("Composition" in item for item in report.observations))
        self.assertTrue(any("Event tag" in item for item in report.observations))


if __name__ == "__main__":
    unittest.main()