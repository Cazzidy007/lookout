"""Guards data/curated.json, which a weekly task adds to. A bad line here would break the site, so it fails here first."""
import datetime as dt
import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
NEEDED = {"title", "mood", "date", "type", "maker", "hook", "cover"}
ALLOWED = NEEDED | {"episodes", "minutes", "voice", "where", "link", "strand", "upcoming", "aka", "tmdb"}
STRANDS = {"NOVA", "Nature", "Secrets of the Dead"}


class Curated(unittest.TestCase):
    def setUp(self):
        self.titles = json.loads((ROOT / "data/curated.json").read_text("utf-8"))
        code = (ROOT / "site/covers.js").read_text("utf-8")
        drawings = code[code.index("const draw = {"):code.index("const guess = {")]
        self.covers = set(re.findall(r"^    (\w+): \(\) =>", drawings, re.M))

    def test_every_entry_is_well_formed(self):
        self.assertGreater(len(self.covers), 50)
        for t in self.titles:
            with self.subTest(t.get("title")):
                self.assertEqual(NEEDED - t.keys(), set(), "missing fields")
                self.assertEqual(t.keys() - ALLOWED, set(), "unknown fields")
                self.assertIn(t["mood"], {"nature", "space", "history"})
                self.assertIn(t["type"], {"series", "film"})
                self.assertIn(t["cover"], self.covers)
                self.assertRegex(t["date"], r"^\d{4}(-\d{2}-\d{2})?$")
                if len(t["date"]) == 10:
                    dt.date.fromisoformat(t["date"])
                    self.assertNotIn("upcoming", t, "drop 'upcoming' once there is an exact date")
                self.assertTrue(20 <= len(t["hook"]) <= 260, "hook should be one or two sentences")
                self.assertNotIn("—", json.dumps(t, ensure_ascii=False))
                for w in t.get("where", []):
                    self.assertEqual(set(w), {"name", "kind"})
                    self.assertIn(w["kind"], {"free", "sub", "uk"})
                if "link" in t:
                    self.assertTrue(t["link"].startswith("https://"))
                if "strand" in t:
                    self.assertIn(t["strand"], STRANDS)
                    self.assertTrue(t["title"].startswith(t["strand"] + ": "))

    def test_no_title_twice(self):
        names = [(re.sub(r"[^a-z0-9]+", " ", t["title"].lower()).strip(), t["date"][:4]) for t in self.titles]
        self.assertEqual(len(names), len(set(names)))


if __name__ == "__main__":
    unittest.main()
