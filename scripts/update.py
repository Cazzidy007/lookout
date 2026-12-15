"""Daily check. Finds new documentaries, applies the rules, writes the data the site reads.

  python scripts/update.py

Needs a free TMDB key in the TMDB_KEY environment variable (either the long "read access
token" or the short "API key" works). Without one it still builds the site from the
hand-picked list in data/curated.json.
"""
import datetime as dt
import difflib
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from rules import judge  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text("utf-8"))
REGION = CONFIG["region"]
API = os.environ.get("TMDB_API", "https://api.themoviedb.org/3")
IMG = "https://image.tmdb.org/t/p/"
KEY = os.environ.get("TMDB_KEY", "").strip()
TODAY = dt.date.fromisoformat(os.environ["LOOKOUT_TODAY"]) if os.environ.get("LOOKOUT_TODAY") else dt.date.today()

BACK, AHEAD = 120, 365          # how far around today to look for new titles, in days
TV_PAGES, FILM_PAGES, GEM_PAGES = 40, 25, 8   # 20 titles per page

# Long-running series where every episode is its own documentary.
STRANDS = {
    "NOVA": {"year": 1974, "link": "https://www.pbs.org/wgbh/nova/"},
    "Nature": {"year": 1982, "link": "https://www.pbs.org/wnet/nature/"},
    "Secrets of the Dead": {"year": 2000, "link": "https://www.pbs.org/show/secrets-of-the-dead/"},
}
# The best makers get their own search, so a quiet release of theirs is never lost in the crowd.
MAKERS = ["BBC Studios Natural History Unit", "BBC Studios", "Silverback Films", "National Geographic", "Plimsoll Productions",
          "Wildstar Films", "Humble Bee Films", "Offspring Films", "Terra Mater", "Lion Television", "Lion TV", "Blink Films",
          "Windfall Films", "Pioneer Productions", "Cosmos Studios", "Florentine Films", "Maya Vision", "Atlantic Productions"]
UK_ONLY = {"bbc one", "bbc two", "bbc three", "bbc four", "bbc iplayer", "itv1", "itv", "channel 4", "channel 5", "5", "sky nature",
           "sky documentaries", "sky history", "more4"}
FREE_SERVICES = {"pbs", "tubi tv", "tubi", "pluto tv", "kanopy", "hoopla", "the roku channel", "youtube free", "plex"}
STREAMER_SITES = ("netflix.com", "disneyplus.com", "tv.apple.com", "hulu.com", "pbs.org", "max.com", "hbomax.com", "amazon.com",
                  "primevideo.com", "peacocktv.com", "paramountplus.com", "curiositystream.com", "nationalgeographic.com",
                  "youtube.com", "plus.nasa.gov", "smithsonianchannel.com")


# ---------------------------------------------------------------- TMDB

def get(path, **params):
    headers = {"Accept": "application/json", "User-Agent": "lookout"}
    if len(KEY) > 40:
        headers["Authorization"] = f"Bearer {KEY}"
    else:
        params["api_key"] = KEY
    url = f"{API}{path}?{urllib.parse.urlencode(params)}"
    for attempt in range(5):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30) as r:
                time.sleep(0.03)
                return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return {}
            if e.code == 401:
                sys.exit("TMDB did not accept the key. Check the TMDB_KEY secret in your repo settings.")
            if e.code != 429 and e.code < 500:
                raise
        except (urllib.error.URLError, TimeoutError):
            pass
        time.sleep(2 ** attempt)
    sys.exit(f"TMDB is not answering ({path}). Nothing was changed; tomorrow's check will try again.")


def discover(kind, pages, **params):
    ids = []
    for language in CONFIG["languages"]:
        for page in range(1, pages + 1):
            r = get(f"/discover/{kind}", with_genres=99, include_adult="false", with_original_language=language, page=page, **params)
            ids += [x["id"] for x in r.get("results", [])]
            if page >= r.get("total_pages", 1):
                break
    return ids


def maker_ids():
    ids = set()
    for name in MAKERS:
        ids |= {c["id"] for c in get("/search/company", query=name).get("results", []) if plain(c["name"]).startswith(plain(name))}
    return "|".join(str(i) for i in sorted(ids)[:80])


def details(kind, tmdb_id):
    return get(f"/{kind}/{tmdb_id}", append_to_response="keywords,watch/providers")


# ---------------------------------------------------------------- shaping

def plain(s):
    s = unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().replace("&", "and")
    return re.sub(r"[^a-z0-9]+", " ", s).strip()


def slug(s):
    return plain(s).replace(" ", "-")


def tidy(text, limit=240):
    """First sentence or two of a blurb, never cut mid-word."""
    text = re.sub(r"\s*\u2014\s*", ", ", " ".join((text or "").split()))
    if len(text) <= limit:
        return text
    cut = text[:limit]
    stop = max(cut.rfind(". "), cut.rfind("! "), cut.rfind("? "))
    return cut[:stop + 1] if stop > 60 else cut[:cut.rfind(" ")].rstrip(",;:") + "..."


def where_to_watch(d, title):
    """US services carrying it, best first, plus the most direct link we can find."""
    offers = ((d.get("watch/providers") or {}).get("results") or {}).get(REGION, {})
    found, seen = [], set()
    for group, kind in (("free", "free"), ("ads", "free"), ("flatrate", "sub"), ("rent", "rent")):
        for p in offers.get(group, []):
            name = re.sub(r"\s+(Standard )?with Ads$", "", p["provider_name"])
            name = {"Disney Plus": "Disney+", "Apple TV Plus": "Apple TV", "Paramount Plus": "Paramount+", "Tubi TV": "Tubi",
                    "Amazon Prime Video": "Prime Video", "Amazon Video": "Prime Video"}.get(name, name)
            if re.search(r"(Amazon|Apple TV|Roku)( Premium)? Channel$", name) or name.lower() in seen:
                continue
            seen.add(name.lower())
            found.append({"name": name, "kind": "free" if name.lower() in FREE_SERVICES else kind})
    if any(f["kind"] != "rent" for f in found):
        found = [f for f in found if f["kind"] != "rent"]
    landed = bool(found)
    if not found:   # not streaming yet, so name the channel instead
        for n in d.get("networks", []):
            uk = n["name"].lower() in UK_ONLY
            found.append({"name": n["name"] + (" (UK)" if uk else ""), "kind": "uk" if uk else
                          "free" if n["name"].lower() in FREE_SERVICES else "sub"})
    home = d.get("homepage") or ""
    host = urllib.parse.urlparse(home).netloc.lower()
    if home.startswith("https://") and any(host == s or host.endswith("." + s) for s in STREAMER_SITES):
        link = home
    else:
        link = offers.get("link") or justwatch(title)
    return found[:4], link, landed


def justwatch(title):
    return f"https://www.justwatch.com/{REGION.lower()}/search?" + urllib.parse.urlencode({"q": title})


def as_item(kind, d):
    tv = kind == "tv"
    words = d.get("keywords") or {}
    return {
        "title": d.get("name" if tv else "title", ""), "overview": d.get("overview", ""),
        "genres": [g["name"] for g in d.get("genres", [])],
        "keywords": [k["name"] for k in words.get("results", words.get("keywords", []))],
        "makers": [c["name"] for c in d.get("production_companies", [])],
        "networks": [n["name"] for n in d.get("networks", [])],
        "votes": d.get("vote_count"), "score": d.get("vote_average"),
        "minutes": d.get("runtime") if not tv else None, "type": "series" if tv else "film",
        "language": d.get("original_language"),
    }


def pictures(d):
    out = {}
    if d.get("backdrop_path"):
        out["image"] = f"{IMG}w1280{d['backdrop_path']}"
    if d.get("poster_path"):
        out["poster"] = f"{IMG}w342{d['poster_path']}"
    return out


def entry(kind, d, mood, reason, season=None):
    tv = kind == "tv"
    title = name = d["name" if tv else "title"].replace(" \u2014 ", ": ")
    date = d.get("first_air_date" if tv else "release_date") or ""
    episodes = d.get("number_of_episodes") if tv else None
    key = f"{kind}-{d['id']}"
    if season:
        title, date, episodes = f"{title}, season {season['season_number']}", season["air_date"], season.get("episode_count")
        key += f"-s{season['season_number']}"
    where, link, landed = where_to_watch(d, name)
    makers = [c["name"] for c in d.get("production_companies", [])]
    nets = [n["name"] for n in d.get("networks", [])]
    e = {"id": key, "title": title, "mood": mood, "date": date, "type": "series" if tv else "film",
         "maker": (makers or nets or [""])[0], "hook": tidy(season.get("overview") if season else "") or tidy(d.get("overview")),
         "where": where, "link": link, "landed": landed, "why": reason, **pictures(d)}
    if episodes:
        e["episodes"] = episodes
    if not tv and d.get("runtime"):
        e["minutes"] = d["runtime"]
    return e


# ---------------------------------------------------------------- finding things

def window():
    return (TODAY - dt.timedelta(days=BACK)).isoformat(), (TODAY + dt.timedelta(days=AHEAD)).isoformat()


def in_window(date):
    lo, hi = window()
    return bool(date) and lo <= date <= hi


def stem(title):
    """'Evolution: First Steps' and 'Evolution, Part 2' both belong to 'evolution'."""
    return plain(re.split(r":|,? \(?part (?:\d+|one|two|three|four|five|six)\b|,? \|", title, maxsplit=1, flags=re.I)[0])


def find_strands():
    """New NOVA, Nature and Secrets of the Dead episodes, each treated as its own title.
    Multi-part specials are folded into one, so they count (and alert) once."""
    out = []
    for name, info in STRANDS.items():
        hits = [r for r in get("/search/tv", query=name, first_air_date_year=info["year"]).get("results", [])
                if plain(r["name"]) == plain(name)]
        if not hits:
            print(f"  could not find {name}, skipping it today")
            continue
        show = details("tv", hits[0]["id"])
        for season in [s for s in show.get("seasons", []) if s["season_number"] > 0][-3:]:
            parts = {}
            for ep in get(f"/tv/{show['id']}/season/{season['season_number']}").get("episodes", []):
                if not ep.get("air_date"):
                    continue
                first = parts.get(stem(ep["name"]))
                if first:
                    first.update(type="series", episodes=first.get("episodes", 1) + 1)
                    first.pop("minutes", None)
                    if plain(first["title"]) != plain(f"{name} {ep['name']}"):
                        first["title"] = f"{name}: {re.split(r':|,? [(]?[Pp]art ', ep['name'])[0].strip()}"
                    continue
                mood, reason = judge({"title": ep["name"], "overview": ep.get("overview", ""), "strand": name, "type": "film"})
                e = {"id": f"ep-{ep['id']}", "title": f"{name}: {ep['name']}", "mood": mood, "date": ep["air_date"], "type": "film",
                     "maker": name, "strand": name, "stem": stem(ep["name"]), "hook": tidy(ep.get("overview")),
                     "where": [{"name": "PBS", "kind": "free"}], "link": info["link"], "landed": True, "why": reason,
                     "fresh": in_window(ep["air_date"])}
                if ep.get("runtime"):
                    e["minutes"] = ep["runtime"]
                if ep.get("still_path"):
                    e["image"] = f"{IMG}w1280{ep['still_path']}"
                elif show.get("backdrop_path"):
                    e["image"] = f"{IMG}w1280{show['backdrop_path']}"
                parts[e["stem"]] = e
                out.append(e)
    return out


def find_new(known_ids):
    lo, hi = window()
    span = {"first_air_date.gte": lo, "first_air_date.lte": hi}
    film_span = {"primary_release_date.gte": lo, "primary_release_date.lte": hi}
    makers = maker_ids()
    tv = set(discover("tv", TV_PAGES, sort_by="popularity.desc", **span))
    returning = set(discover("tv", TV_PAGES, sort_by="popularity.desc", **{"air_date.gte": lo, "air_date.lte": hi})) - tv
    film = set(discover("movie", FILM_PAGES, sort_by="popularity.desc", **film_span))
    if makers:
        tv |= set(discover("tv", TV_PAGES, with_companies=makers, **span))
        film |= set(discover("movie", FILM_PAGES, with_companies=makers, **film_span))
    best = {"sort_by": "vote_average.desc", "vote_average.gte": 7.8}
    tv |= set(discover("tv", GEM_PAGES, **best, **{"vote_count.gte": 80}))
    film |= set(discover("movie", GEM_PAGES, **best, **{"vote_count.gte": 200}))
    tv |= {int(i.split("-")[1]) for i in known_ids if re.fullmatch(r"tv-\d+", i)}
    film |= {int(i.split("-")[1]) for i in known_ids if re.fullmatch(r"movie-\d+", i)}
    print(f"  looking at {len(tv)} series, {len(returning)} returning series and {len(film)} films")

    found, turned_away = [], []
    for kind, ids in (("tv", tv), ("tv", returning), ("movie", film)):
        for i in sorted(ids):
            d = details(kind, i)
            if not d or (kind == "tv" and plain(d["name"]) in {plain(s) for s in STRANDS}):
                continue
            mood, reason = judge(as_item(kind, d))
            if not mood:
                turned_away.append((d.get("name") or d.get("title"), reason))
                continue
            first = d.get("first_air_date") if kind == "tv" else d.get("release_date")
            if first and d.get("overview"):
                found.append(entry(kind, d, mood, reason))
            for s in d.get("seasons", []) if kind == "tv" else []:
                if s["season_number"] > 1 and in_window(s.get("air_date")):
                    found.append(entry(kind, d, mood, reason, season=s))
    return found, turned_away


def match_curated(curated, episodes):
    """Adds pictures and streaming info to the hand-picked titles. Their own words and dates stay."""
    for c in curated:
        if c.get("strand"):
            short = plain(c["title"].split(":", 1)[1])
            for e in episodes:
                name = plain(e["title"].split(":", 1)[1])
                close = abs(int(e["date"][:4]) - int(c["date"][:4])) <= 1
                if e["strand"] == c["strand"] and close and (name == short or (min(len(name), len(short)) >= 8 and (short in name or name in short))
                                                            or e["stem"] == short):
                    e["taken"] = True
                    c.setdefault("also", []).append(e["id"])
                    if "image" in e:
                        c.setdefault("image", e["image"])
                    if "minutes" in e and c["type"] == "film":
                        c["minutes"] = e["minutes"]
            c["landed"] = True
            continue
        kind, field, yearkey = ("tv", "name", "first_air_date_year") if c["type"] == "series" else ("movie", "title", "primary_release_year")
        year = int(c["date"][:4])
        results = get(f"/search/{kind}", query=c["title"], **{yearkey: year}).get("results", []) or get(f"/search/{kind}", query=c["title"]).get("results", [])
        datekey = "first_air_date" if kind == "tv" else "release_date"
        def closeness(r):
            names = [r.get(field) or "", r.get("original_" + field) or ""]
            same = max(difflib.SequenceMatcher(None, plain(c["title"]), plain(n)).ratio() for n in names)
            y = int((r.get(datekey) or "0")[:4] or 0)
            return same - 0.1 * min(abs(y - year), 5)
        results = sorted((r for r in results if 99 in r.get("genre_ids", [])), key=closeness, reverse=True)
        if not results or closeness(results[0]) < 0.85:
            print(f"  no match for {c['title']} ({year})")
            continue
        d = details(kind, results[0]["id"])
        c["also"] = [f"{kind}-{d['id']}"]
        c.update(pictures(d))
        where, link, landed = where_to_watch(d, c["title"])
        if landed or not c.get("where"):
            c["where"] = where
        if landed or "link" not in c:
            c["link"] = link
        c["landed"] = landed
        if kind == "movie" and d.get("runtime"):
            c["minutes"] = d["runtime"]


# ---------------------------------------------------------------- main

def main():
    curated = json.loads((ROOT / "data/curated.json").read_text("utf-8"))
    for c in curated:
        c["id"] = slug(c["title"]) + "-" + c["date"][:4]
        c["picked"] = True
    saved_path = ROOT / "data/titles.json"
    saved = json.loads(saved_path.read_text("utf-8")) if saved_path.exists() else []
    found = []
    if KEY:
        print("Checking TMDB")
        episodes = find_strands()
        match_curated(curated, episodes)
        taken = {i for c in curated for i in c.get("also", [])}
        new, turned_away = find_new({t["id"] for t in saved if not t.get("picked")} - taken)
        old_eps = {t["id"] for t in saved if t["id"].startswith("ep-")}
        new += [e for e in episodes if e["mood"] and not e.get("taken") and (e["fresh"] or e["id"] in old_eps)]
        names = {(plain(c["title"]), c["date"][:4]) for c in curated}
        have = set()
        for e in new:
            if e["id"] in taken or e["id"] in have or (plain(e["title"]), e["date"][:4]) in names:
                continue
            have.add(e["id"])
            e.pop("fresh", None)
            e.pop("stem", None)
            found.append(e)
        # episodes that have scrolled out of the last few seasons stay in the library
        found += [t for t in saved if t["id"].startswith("ep-") and t["id"] not in have and t["id"] not in taken]
        print(f"  kept {len(found)}, turned away {len(turned_away)}")
        log = ROOT / "data/turned-away.txt"
        log.write_text("Titles the rules kept out on the last check, and why.\n\n" +
                       "\n".join(sorted({f"{t}: {r}" for t, r in turned_away if t})) + "\n", "utf-8")
    else:
        print("No TMDB_KEY yet, so using the hand-picked list only.")

    titles = curated + found
    for t in titles:
        t.setdefault("link", justwatch(t["title"]))
    titles.sort(key=lambda t: (t["date"], t["title"]), reverse=True)
    saved_path.write_text("[\n" + ",\n".join(" " + json.dumps(t, ensure_ascii=False) for t in titles) + "\n]\n", "utf-8")

    keep = ("id", "title", "mood", "date", "type", "episodes", "minutes", "maker", "voice", "hook", "where", "link", "image", "cover", "upcoming")
    site = {"checked": TODAY.isoformat(), "live": bool(KEY), "buttondown": CONFIG.get("buttondown_username", ""),
            "titles": [{k: t[k] for k in keep if k in t} for t in titles]}
    (ROOT / "site/data.js").write_text("window.LOOKOUT = " + json.dumps(site, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n", "utf-8")
    print(f"Wrote {len(titles)} titles")


if __name__ == "__main__":
    main()
