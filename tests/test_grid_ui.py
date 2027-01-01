import re
import unittest
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


class GridUITests(unittest.TestCase):
    def test_grid_javascript_targets_exist_in_the_page(self):
        html = (PROJECT_ROOT / "ui" / "index.html").read_text(encoding="utf-8")
        javascript = (PROJECT_ROOT / "ui" / "app.js").read_text(encoding="utf-8")
        page_ids = set(re.findall(r'\bid="([^"]+)"', html))
        referenced_ids = set(re.findall(r'document\.getElementById\("([^"]+)"\)', javascript))

        self.assertEqual(referenced_ids - page_ids, set())
        self.assertIn('id="grid-scouting-signals"', html)
        self.assertIn("renderGridScoutingSignals", javascript)
        self.assertIn('id="ai-conclusion"', html)
        self.assertIn('id="coach-chat-form"', html)
        self.assertIn('requestJson("/api/chat"', javascript)


if __name__ == "__main__":
    unittest.main()