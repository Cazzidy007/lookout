import datetime as dt
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import notify  # noqa: E402


def title(id, date, **kw):
    return {"id": id, "title": kw.pop("name", id), "date": date, "where": [{"name": "Netflix", "kind": "sub"}], "link": "https://example.com", **kw}


class Alerts(unittest.TestCase):
    def day(self, iso, titles, state):
        notify.TODAY = dt.date.fromisoformat(iso)
        news, state = notify.find_news(titles, state)
        return [(k, t["id"]) for k, t in news], state

    def test_two_alerts_then_silence(self):
        africa = title("africa", "2026-10-02")
        _, state = self.day("2026-09-01", [title("old", "2026-08-30")], {})
        got, state = self.day("2026-09-11", [africa], state)
        self.assertEqual(got, [("soon", "africa")])
        got, state = self.day("2026-09-12", [africa], state)
        self.assertEqual(got, [])
        got, state = self.day("2026-10-02", [africa], state)
        self.assertEqual(got, [("out", "africa")])
        got, state = self.day("2026-10-03", [africa], state)
        self.assertEqual(got, [])

    def test_library_titles_never_alert(self):
        _, state = self.day("2026-09-01", [title("a", "2026-08-30")], {})
        got, _ = self.day("2026-09-02", [title("planet-earth", "2006-03-05"), title("year-only", "2019")], state)
        self.assertEqual(got, [])

    def test_uk_first_then_us(self):
        uk = title("bp", "2026-11-01", where=[{"name": "BBC One (UK)", "kind": "uk"}], landed=False)
        _, state = self.day("2026-09-01", [title("a", "2026-08-30")], {})
        got, state = self.day("2026-11-01", [uk], state)
        self.assertEqual(got, [("out", "bp")])
        self.assertIn("another email", notify.note("out", uk))
        got, state = self.day("2026-12-01", [uk], state)
        self.assertEqual(got, [])
        us = title("bp", "2026-11-01", landed=True)
        got, state = self.day("2027-01-10", [us], state)
        self.assertEqual(got, [("arrived", "bp")])
        got, state = self.day("2027-01-11", [us], state)
        self.assertEqual(got, [])

    def test_cinema_release_waits_until_it_streams(self):
        _, state = self.day("2026-09-01", [title("a", "2026-08-30")], {})
        got, state = self.day("2026-10-01", [title("film", "2026-09-28", where=[], landed=False)], state)
        self.assertEqual(got, [])
        got, state = self.day("2026-12-28", [title("film", "2026-09-28", landed=True)], state)
        self.assertEqual(got, [("arrived", "film")])

    def test_moving_between_sources_does_not_repeat(self):
        _, state = self.day("2026-12-01", [title("a", "2026-11-30"), title("tvm-9-s1", "2027-01-13", name="Transparent Earth")], {})
        got, _ = self.day("2026-12-02", [title("tv-77", "2027-01-13", name="Transparent Earth")], state)
        self.assertEqual(got, [])

    def test_same_title_under_a_new_id_does_not_repeat(self):
        _, state = self.day("2026-09-01", [title("tv-5", "2026-12-16")], {})
        got, _ = self.day("2026-09-02", [title("picked-name", "2026-12-16", also=["tv-5"])], state)
        self.assertEqual(got, [])


class Email(unittest.TestCase):
    def test_it_renders_and_escapes(self):
        notify.TODAY = dt.date.fromisoformat("2026-12-15")
        t = title("x", "2027-01-20", name='Cats & "Dogs" <b>', hook="A <script> in a blurb.", mood="nature", type="series", maker="Silverback Films", cover="lion")
        news = [("soon", t), ("out", {**t, "id": "y", "date": "2026-12-15"})]
        body = notify.write_html(news, t)
        self.assertNotIn("<script>", body)
        self.assertNotIn("\n", body)
        self.assertIn("covers/lion.png", body)
        self.assertIn("calendar.google.com", body)
        self.assertIn("Cats &amp; &quot;Dogs&quot;", body)
        self.assertEqual(notify.subject(news), 'Cats & "Dogs" <b> arrives on Netflix January 20, 2027 (and 1 more)')
        self.assertIn("in 5 weeks", notify.when_line("soon", t))


if __name__ == "__main__":
    unittest.main()
