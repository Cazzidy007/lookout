"""Writes the parts of the site that work without JavaScript, so search engines and calendars can read them:
the release calendar page (site/releases/), a calendar feed (site/calendar.ics) and a sitemap."""
import datetime as dt
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BASE = json.loads((ROOT / "config.json").read_text("utf-8"))["site_url"].rstrip("/")
DEFAULT_COVER = {"space": "planet", "nature": "globe", "history": "scroll"}
MOOD = {"space": "Space", "nature": "Nature", "history": "History"}


def h(s):
    return html.escape(s or "", quote=True)


def nice(date):
    if len(date) < 10:
        return f"Sometime in {date[:4]}"
    d = dt.date.fromisoformat(date)
    return f"{d:%B} {d.day}, {d.year}"


def places(t):
    names = [w["name"] for w in t.get("where", [])]
    return ", ".join(names[:-1]) + " and " + names[-1] if len(names) > 1 else "".join(names)


def picture(t):
    if t.get("image"):
        return t["image"].replace("/w1280/", "/w500/")
    return f"../covers/{t.get('cover') or DEFAULT_COVER[t['mood']]}.png"


def item(t):
    where = f" on {h(places(t))}" if places(t) else ""
    return (f'<li><a href="{h(t["link"])}"><img src="{h(picture(t))}" width="320" height="180" alt="" loading="lazy"></a><div>'
            f'<p class="when">{nice(t["date"])}{where}</p><h3><a href="{h(t["link"])}">{h(t["title"])}</a></h3>'
            f'<p>{h(t.get("hook"))}</p><p class="kind">{MOOD[t["mood"]]}, from {h(t["maker"])}</p></div></li>')


def releases(titles, today):
    soon = sorted((t for t in titles if t["date"] > today.isoformat() or t.get("upcoming")), key=lambda t: (len(t["date"]) < 10, t["date"]))
    out = [t for t in titles if len(t["date"]) == 10 and (today - dt.timedelta(days=120)).isoformat() <= t["date"] <= today.isoformat() and not t.get("gone")]
    out.sort(key=lambda t: t["date"], reverse=True)
    years = f"{today.year}" if today.month < 10 else f"{today.year} and {today.year + 1}"
    title = f"New nature, space and history documentaries: {years} release dates"
    blurb = "Every big nature, space and history documentary on the way, with US dates and where to watch. Updated every morning."
    data = {"@context": "https://schema.org", "@type": "ItemList", "name": title, "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "item": {"@type": "TVSeries" if t["type"] == "series" else "Movie", "name": t["title"],
         "description": t.get("hook", ""), "datePublished": t["date"], "url": t["link"]}} for i, t in enumerate(soon + out)]}
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{h(title)}</title>
<meta name="description" content="{h(blurb)}">
<link rel="canonical" href="{BASE}/releases/">
<meta property="og:title" content="{h(title)}">
<meta property="og:description" content="{h(blurb)}">
<meta property="og:image" content="{BASE}/og.png">
<meta property="og:url" content="{BASE}/releases/">
<meta name="twitter:card" content="summary_large_image">
<meta name="theme-color" content="#1D2B7B">
<link rel="stylesheet" href="../style.css">
<script type="application/ld+json">{json.dumps(data, ensure_ascii=False).replace("</", "<\\/")}</script>
</head>
<body>
<header class="top"><p class="mark"><a href="../">Lookout</a></p><a class="next" href="../">Pick something for tonight</a></header>
<main class="dates">
  <h1>New nature, space and history documentaries</h1>
  <p class="intro">{h(blurb)} Last checked {nice(today.isoformat())}. <a href="{BASE.replace("https://", "webcal://")}/calendar.ics">Add these dates to your calendar</a>.</p>
  <h2>Coming up</h2>
  <ul>{"".join(map(item, soon)) or "<li>Nothing good has a release date right now.</li>"}</ul>
  <h2>Recently out</h2>
  <ul>{"".join(map(item, out))}</ul>
</main>
<footer><p>Titles and pictures from <a href="https://www.themoviedb.org/">TMDB</a>. This product uses the TMDB API but is not endorsed or certified by TMDB. Streaming availability from <a href="https://www.justwatch.com/">JustWatch</a>. Some upcoming dates from <a href="https://www.tvmaze.com/">TVmaze</a> (CC BY-SA).</p></footer>
</body>
</html>
"""


def calendar(titles, today):
    clean = lambda s: re.sub(r"([\\;,])", r"\\\1", s or "").replace("\n", "\\n")
    lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Lookout//Documentary releases//EN", "CALSCALE:GREGORIAN", "METHOD:PUBLISH",
             "X-WR-CALNAME:New documentaries (Lookout)", "REFRESH-INTERVAL;VALUE=DURATION:P1D", "X-PUBLISHED-TTL:P1D"]
    for t in sorted(titles, key=lambda t: t["date"]):
        if len(t["date"]) < 10 or t["date"] < (today - dt.timedelta(days=30)).isoformat() or t.get("gone"):
            continue
        d = dt.date.fromisoformat(t["date"])
        lines += ["BEGIN:VEVENT", f"UID:{t['id']}@lookout", f"DTSTAMP:{today:%Y%m%d}T000000Z", f"DTSTART;VALUE=DATE:{d:%Y%m%d}",
                  f"DTEND;VALUE=DATE:{d + dt.timedelta(days=1):%Y%m%d}", "TRANSP:TRANSPARENT",
                  "SUMMARY:" + clean(t["title"] + (f" on {places(t)}" if places(t) else "")), "DESCRIPTION:" + clean(f"{t.get('hook', '')}\n{t['link']}"),
                  f"URL:{t['link']}", "END:VEVENT"]
    folded = []
    for line in lines + ["END:VCALENDAR"]:      # the format allows 75 bytes a line
        raw = line.encode()
        while len(raw) > 74:
            cut = 74
            while raw[cut] & 0xC0 == 0x80:
                cut -= 1
            folded.append(raw[:cut].decode())
            raw = b" " + raw[cut:]
        folded.append(raw.decode())
    return "\r\n".join(folded) + "\r\n"


def write_pages(titles, today):
    site = ROOT / "site"
    (site / "releases").mkdir(exist_ok=True)
    (site / "releases/index.html").write_text(releases(titles, today), "utf-8")
    (site / "calendar.ics").write_bytes(calendar(titles, today).encode())
    (site / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + "".join(
        f"<url><loc>{BASE}/{page}</loc><lastmod>{today}</lastmod></url>\n" for page in ("", "releases/")) + "</urlset>\n", "utf-8")
