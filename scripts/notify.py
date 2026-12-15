"""Sends the alerts. One email at most per day, and only when there is news.

A title can appear up to three times:
  soon     a release date has shown up
  out      it is out today (or was just found, shortly after release)
  arrived  it was not available in the US at first, and now it is

With BUTTONDOWN_API_KEY set, the email goes to everyone subscribed there.
Without it, the alert is posted as an issue on the repo, which GitHub emails to the owner.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date.fromisoformat(os.environ["LOOKOUT_TODAY"]) if os.environ.get("LOOKOUT_TODAY") else dt.date.today()
SITE = os.environ.get("SITE_URL", "").rstrip("/")
LATE = 30        # still worth a "just out" alert if we find it this many days after release
FIRST_RUN = 45   # the very first email also covers what came out recently


def day(d, weekday=True):
    d = dt.date.fromisoformat(d)
    s = f"{d:%B} {d.day}" + (f", {d.year}" if d.year != TODAY.year else "")
    return f"{d:%A}, {s}" if weekday else s


def has_day(t):
    return len(t["date"]) == 10


def places(t):
    names = [w["name"] for w in t.get("where", [])]
    return names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1] if names else ""


def waiting_for_us(t):
    return not t.get("landed") and bool(t.get("where")) and all(w["kind"] == "uk" for w in t["where"])


def nowhere(t):
    return not t.get("where")


def find_news(titles, state):
    """Returns (news, new_state). news is a list of (kind, title)."""
    first = not state.get("sent")
    sent = {k: dict(v) for k, v in state.get("sent", {}).items()}
    news = []
    for t in titles:
        if not has_day(t):
            continue
        name = "title:" + re.sub(r"[^a-z0-9]+", "-", t["title"].lower()).strip("-")
        keys = [t["id"], name, *t.get("also", [])]
        mine = {}
        for k in keys:              # a title keeps its history even if its id changes
            mine.update(sent.get(k, {}))
        date = dt.date.fromisoformat(t["date"])
        age = (TODAY - date).days
        if nowhere(t) and "out" not in mine:
            if age >= 0:                # a festival or cinema release: wait until it can be watched at home
                mine.update(out=TODAY.isoformat(), waiting=True)
        elif age < 0 and "soon" not in mine:
            news.append(("soon", t))
            mine["soon"] = TODAY.isoformat()
        elif age >= 0 and "out" not in mine:
            if age <= (FIRST_RUN if first else LATE):
                news.append(("out", t))
            mine["out"] = TODAY.isoformat()
            if waiting_for_us(t):
                mine["waiting"] = True
        elif mine.get("waiting") and t.get("landed"):
            news.append(("arrived", t))
            mine.pop("waiting")
        if mine:
            sent[t["id"]] = sent[name] = mine
    order = {"out": 0, "arrived": 1, "soon": 2}
    news.sort(key=lambda n: (order[n[0]], n[1]["date"] if n[0] == "soon" else "", n[1]["title"]))
    return news, {"sent": sent}


def subject(news, first):
    if first:
        return "Lookout is on: what's out and what's coming"
    kind, t = news[0]
    more = f", plus {len(news) - 1} more" if len(news) > 1 else ""
    if kind == "soon":
        return f"Coming {day(t['date'], False)}: {t['title']}{more}"
    if kind == "arrived":
        return f"Now streaming: {t['title']}{more}"
    today = t["date"] == TODAY.isoformat()
    return f"{'Out today' if today else 'Just out'}: {t['title']}{more}"


def block(kind, t):
    lines = [f"### {t['title']}"]
    if t.get("image"):
        lines.append(f"![{t['title']}]({t['image']})")
    spot = places(t)
    if kind == "soon":
        when = f"{day(t['date'])}" + (f", on {spot}" if spot else "")
    elif kind == "arrived":
        when = f"Now on {spot}" if spot else "Now available in the US"
    else:
        when = ("Out today" if t["date"] == TODAY.isoformat() else f"Out since {day(t['date'])}") + (f", on {spot}" if spot else "")
    if kind == "out" and waiting_for_us(t):
        when += ". Not on a US service yet. You'll get another email when it is"
    lines.append(f"**{when}.**")
    if t.get("hook"):
        lines.append(t["hook"])
    lines.append(f"[Where to watch]({t['link']})")
    return "\n\n".join(lines)


def write_email(news):
    heads = {"out": "Out now", "arrived": "Now streaming", "soon": "Coming up"}
    parts, last = [], None
    for kind, t in news:
        if kind != last:
            parts.append(f"## {heads[kind]}")
            last = kind
        parts.append(block(kind, t))
    if SITE:
        parts.append(f"---\n\nNot in the mood for these? [Pick something else]({SITE})")
    return "\n\n".join(parts)


def post(url, body, headers):
    req = urllib.request.Request(url, json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "lookout", **headers})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def send(title, body):
    key, token, repo = (os.environ.get(k, "").strip() for k in ("BUTTONDOWN_API_KEY", "GITHUB_TOKEN", "GITHUB_REPOSITORY"))
    if key:
        post("https://api.buttondown.com/v1/emails", {"subject": title, "body": body, "status": "about_to_send"},
             {"Authorization": f"Token {key}", "X-Buttondown-Live-Dangerously": "true"})
        return "Buttondown"
    if token and repo:
        owner = repo.split("/")[0]
        post(f"https://api.github.com/repos/{repo}/issues", {"title": title, "body": f"{body}\n\n@{owner}", "assignees": [owner]},
             {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"})
        return "GitHub"
    return None


def main():
    titles = json.loads((ROOT / "data/titles.json").read_text("utf-8"))
    path = ROOT / "data/alerts.json"
    state = json.loads(path.read_text("utf-8")) if path.exists() else {}
    news, new_state = find_news(titles, state)
    if news:
        title, body = subject(news, not state.get("sent")), write_email(news)
        if "--preview" in sys.argv:
            print(title, "\n\n" + body)
            return
        try:
            via = send(title, body)
        except urllib.error.HTTPError as e:
            # leave alerts.json alone so the same news goes out on the next run
            sys.exit(f"The alert was not sent ({e.code}): {e.read().decode(errors='replace')[:400]}")
        if not via:
            print("Nowhere to send alerts from here. Run this inside GitHub Actions, or use --preview.")
            return
        print(f"Sent through {via}: {title}")
    else:
        print("No news today, so no email.")
    path.write_text(json.dumps(new_state, indent=1, sort_keys=True) + "\n", "utf-8")


if __name__ == "__main__":
    main()
