import contextlib
import datetime as dt
import io
import re
import sys
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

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

    def test_nothing_buttondown_would_restyle(self):
        """Buttondown forces its own size and gaps on <p> and headings, and its own color on <a>."""
        notify.TODAY = dt.date.fromisoformat("2026-12-15")
        t = title("x", "2027-01-20", hook="A blurb.", mood="nature", type="film", maker="BBC")
        body = notify.write_html([("soon", t), ("soon", t)], t)
        self.assertNotRegex(body, r"<(p|h[1-6]|li|blockquote)[ >]")
        for link in re.findall(r"<a .*?</a>", body):
            self.assertRegex(link, r'<img |<span style="color:#')


class Sending(unittest.TestCase):
    """With Buttondown switched on, the owner always gets the news one way or the other."""
    def run_it(self, statuses, subscriber="regular", draft=False, refuse=None):
        notify.TODAY = dt.date.fromisoformat("2026-12-15")
        calls, statuses = [], iter(statuses)

        def call(url, headers, body=None):
            calls.append((url.split(".com/", 1)[1], body))
            if url.endswith("/v1/emails"):
                if refuse:
                    raise urllib.error.HTTPError(url, refuse, "no", {}, None)
                return {"id": "em_1"}
            if url.endswith("/accounts/me"):
                return {"email_address": "me@example.com"}
            if "/subscribers/" in url:
                if not subscriber:
                    raise urllib.error.HTTPError(url, 404, "no", {}, None)
                return {"type": subscriber}
            return {"status": next(statuses)} if url.endswith("/emails/em_1") else {}

        env = {"BUTTONDOWN_API_KEY": "k", "GITHUB_TOKEN": "t", "GITHUB_REPOSITORY": "Someone/lookout", "GITHUB_ACTIONS": ""}
        with mock.patch.dict("os.environ", env), mock.patch.object(notify, "call", call), mock.patch("time.sleep"), contextlib.redirect_stdout(io.StringIO()) as said:
            via = notify.send("Hello", [("out", title("x", "2026-12-15", hook="A blurb.", mood="nature", type="film", maker="BBC"))], None, draft)
        self.assertNotIn("me@example.com", said.getvalue())
        issues = [b for u, b in calls if u.endswith("/issues")]
        self.assertFalse(any("me@example.com" in b["body"] for b in issues))
        return via, len(issues), [u for u, _ in calls]

    def test_sent(self):
        self.assertEqual(self.run_it(["about_to_send", "sent"])[:2], ("Buttondown", 0))

    def test_stuck_in_review(self):
        self.assertEqual(self.run_it(["about_to_send"] * 10)[:2], ("GitHub", 1))

    def test_refused(self):
        self.assertEqual(self.run_it([], refuse=403)[:2], ("GitHub", 1))

    def test_owner_not_on_the_list(self):
        self.assertEqual(self.run_it(["sent"], subscriber=None)[:2], ("GitHub", 1))
        self.assertEqual(self.run_it(["sent"], subscriber="unactivated")[:2], ("GitHub", 1))

    def test_sample_goes_to_the_owner_only(self):
        via, issues, urls = self.run_it([], draft=True)
        self.assertEqual((via, issues), ("Buttondown", 0))
        self.assertIn("v1/emails/em_1/send-draft", urls)


if __name__ == "__main__":
    unittest.main()
