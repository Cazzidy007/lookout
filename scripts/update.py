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
from pages import write_pages  # noqa: E402
from rules import judge, mood_scores  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
CONFIG = json.loads((ROOT / "config.json").read_text("utf-8"))
REGION = CONFIG["region"]
API = os.environ.get("TMDB_API", "https://api.themoviedb.org/3")
IMG = "https://image.tmdb.org/t/p/"
KEY = os.environ.get("TMDB_KEY", "").strip()
TVMAZE = os.environ.get("TVMAZE_API", "https://api.tvmaze.com/schedule/full")
TODAY = dt.date.fromisoformat(os.environ["LOOKOUT_TODAY"]) if os.environ.get("LOOKOUT_TODAY") else dt.date.today()

BACK, AHEAD = 120, 365          # how far around today to look for new titles, in days
TV_PAGES, FILM_PAGES = 40, 25   # 20 titles per page
OLD = 400                       # after this many days, the channel it first aired on is no use for finding it

# Long-running series where every episode is its own documentary.
STRANDS = {
    "NOVA": {"year": 1974, "link": "https://www.pbs.org/wgbh/nova/", "since": 2016, "moods": {"space", "history"}},
    "Nature": {"year": 1982, "link": "https://www.pbs.org/wnet/nature/", "since": 2023, "moods": {"nature"}},
    "Secrets of the Dead": {"year": 2000, "link": "https://www.pbs.org/show/secrets-of-the-dead/", "since": 2021, "moods": {"history"}},
}   # since and moods: how far back, and for which moods, older episodes join the library
PBS_FREE_DAYS = 90      # new PBS episodes stream free for a while, then often need a station membership
# The best makers get their own search, so a quiet release of theirs is never lost in the crowd.
MAKERS = ["BBC Studios Natural History Unit", "BBC Studios", "Silverback Films", "National Geographic", "Plimsoll Productions",
          "Wildstar Films", "Humble Bee Films", "Offspring Films", "Terra Mater", "Lion Television", "Lion TV", "Blink Films",
          "Windfall Films", "Pioneer Productions", "Cosmos Studios", "Florentine Films", "Maya Vision", "Atlantic Productions"]
# Studios whose whole back catalog is worth a look, as long as viewers agree.
BACK_CATALOG = ["BBC Studios Natural History Unit", "BBC Natural History Unit", "Silverback Films", "Plimsoll Productions", "Wildstar Films",
                "Humble Bee Films", "Offspring Films", "Red Rock Films", "Wild Space Productions", "Terra Mater", "Cosmos Studios",
                "Florentine Films", "Maya Vision", "Lion Television", "Lion TV", "IMAX"]
BIG_CHANNELS = "4|332|14|43|213|2552|2739"      # BBC One, BBC Two, PBS, Nat Geo, Netflix, Apple TV, Disney+
UK_ONLY = {"bbc one", "bbc two", "bbc three", "bbc four", "bbc iplayer", "itv1", "itv", "channel 4", "channel 5", "5", "sky nature",
           "sky documentaries", "sky history", "more4"}
# One name per service, best known first. Anything not listed only shows when nothing better carries the title.
SERVICES = ["Netflix", "Disney+", "Hulu", "HBO Max", "Apple TV", "Prime Video", "PBS", "Peacock", "Paramount+", "Discovery+", "Tubi", "Pluto TV",
            "Kanopy", "Hoopla", "The Roku Channel", "Plex", "YouTube", "National Geographic", "BBC America", "AMC+", "BBC Select", "BritBox",
            "Curiosity Stream", "Criterion Channel", "History Vault", "Smithsonian Channel", "Science Channel", "NBC", "History", "Discovery"]
ALSO_KNOWN = {"disney plus": "Disney+", "amazon prime video": "Prime Video", "amazon prime video free": "Prime Video", "amazon video": "Prime Video",
              "apple tv plus": "Apple TV", "apple tv+": "Apple TV", "apple tv store": "Apple TV", "max": "HBO Max", "hbo": "HBO Max", "thirteen": "PBS",
              "kqed": "PBS", "weta+": "PBS", "pbs masterpiece": "PBS", "peacock premium": "Peacock", "peacock premium plus": "Peacock",
              "paramount plus": "Paramount+", "discovery +": "Discovery+", "discovery plus": "Discovery+", "tubi tv": "Tubi", "youtube free": "YouTube",
              "britbox": "BritBox", "amc plus": "AMC+", "curiositystream": "Curiosity Stream", "nat geo": "National Geographic"}
FREE = {"PBS", "Tubi", "Pluto TV", "Kanopy", "Hoopla", "The Roku Channel", "Plex", "YouTube"}
# Live TV bundles carry every channel, and these others are not really US services.
NOT_USEFUL = re.compile(r"google play|philo|fubo|youtube tv|sling|directv|spectrum|mx player|tencent|ondemandkorea|justwatch", re.I)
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


def maker_ids(makers):
    ids = set()
    for name in makers:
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
    """First sentence or two of a blurb, never cut mid-word or at "Dr."."""
    text = re.sub(r"\s*\u2014\s*", ", ", " ".join((text or "").split()))
    if len(text) <= limit:
        return text
    cut = text[:limit]
    ends = [m.start() for m in re.finditer(r"(?<!\bDr)(?<!\bMr)(?<!\bMrs)(?<!\bMs)(?<!\bSt)(?<!\bvs)(?<!\b[A-Z])[.!?] ", cut)]
    return cut[:ends[-1] + 1] if ends and ends[-1] > 60 else cut[:cut.rfind(" ")].rstrip(",;:") + "..."


def service(name):
    name = re.sub(r"\s+(with Ads|(Apple TV|Amazon|Roku)( Premium)? Channel)$", "", re.sub(r"\s+Standard with Ads$", "", name), flags=re.I).strip()
    known = {s.lower(): s for s in SERVICES}
    return ALSO_KNOWN.get(name.lower()) or known.get(name.lower()) or name


def where_to_watch(d, title, date):
    """Returns (services, link, landed). landed means it can be watched in the US right now."""
    offers = ((d.get("watch/providers") or {}).get("results") or {}).get(REGION, {})
    found = {}
    for group in ("free", "ads", "flatrate", "rent", "buy"):
        for p in offers.get(group, []):
            if NOT_USEFUL.search(p["provider_name"]) and p["provider_name"].lower() != "youtube free":
                continue
            name = service(p["provider_name"])
            free = name in FREE or (group in ("free", "ads") and name == "Prime Video")
            found.setdefault(name, "rent" if group in ("rent", "buy") else "free" if free else "sub")
    if any(k != "rent" for k in found.values()):
        found = {n: k for n, k in found.items() if k != "rent"}
    if any(n in SERVICES for n in found):
        found = {n: k for n, k in found.items() if n in SERVICES}
    where = [{"name": n, "kind": k} for n, k in sorted(found.items(), key=lambda x: SERVICES.index(x[0]) if x[0] in SERVICES else 99)][:4]
    landed = bool(where)
    if not where and (TODAY - dt.date.fromisoformat(date)).days < OLD:      # new or upcoming, so the channel tells you where it will be
        where = channels([(n["name"], n.get("origin_country") == "GB") for n in d.get("networks", [])])
    home = d.get("homepage") or ""
    link = home if direct(home) else offers.get("link") or justwatch(title)
    return where, link, landed


def channels(names):
    out = []
    for name, british in names:
        uk = british or name.lower() in UK_ONLY
        name = name if uk else service(name)
        out.append({"name": name + (" (UK)" if uk else ""), "kind": "uk" if uk else "free" if name in FREE else "sub"})
    us = [w for w in out if w["kind"] != "uk"]
    return (us or out)[:3]


def direct(url):
    host = urllib.parse.urlparse(url or "").netloc.lower()
    return (url or "").startswith("https://") and any(host == s or host.endswith("." + s) for s in STREAMER_SITES)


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
        "season": d.get("number_of_seasons") if tv else None,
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
    where, link, landed = where_to_watch(d, name, date)
    makers = [c["name"] for c in d.get("production_companies", [])]
    nets = [n["name"] for n in d.get("networks", [])]
    e = {"id": key, "title": title, "mood": mood, "date": date, "type": "series" if tv else "film",
         "maker": (makers or nets or [""])[0], "hook": tidy(season.get("overview") if season else "") or tidy(d.get("overview")),
         "where": where, "link": link, "landed": landed, "why": reason, **pictures(d)}
    if not where:
        e["gone"] = True        # nowhere to watch it in the US for now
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


def belongs(info, ep, mood):
    """Older episodes join the library only when they are squarely on topic."""
    if int(ep["air_date"][:4]) < info["since"] or mood not in info["moods"]:
        return False
    return mood == "nature" or mood_scores({"title": ep["name"], "overview": ep.get("overview", "")})[mood] >= 3


def recent_on_pbs(date):
    return len(date) == 10 and (TODAY - dt.date.fromisoformat(date)).days <= PBS_FREE_DAYS


def on_pbs(date):
    return [{"name": "PBS", "kind": "free" if recent_on_pbs(date) else "sub"}]


def pbs_link(strand, name, date):
    """New episodes are on the show's front page. For older ones, searching PBS is the quickest way there."""
    return STRANDS[strand]["link"] if recent_on_pbs(date) else "https://www.pbs.org/search/?" + urllib.parse.urlencode({"q": f"{strand} {name}"})


def stem(title):
    """'Evolution: First Steps' and 'Evolution, Part 2' both belong to 'evolution'."""
    return plain(re.split(r":|,? \(?part (?:\d+|one|two|three|four|five|six)\b| [-\u2013] ", title, maxsplit=1, flags=re.I)[0])


def find_strands(years):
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
        seasons = [s for s in show.get("seasons", []) if s["season_number"] > 0]
        for season in [s for s in seasons if s in seasons[-3:] or int((s.get("air_date") or "0")[:4]) in years
                       or int((s.get("air_date") or "0")[:4]) >= info["since"]]:
            parts = {}
            for ep in get(f"/tv/{show['id']}/season/{season['season_number']}").get("episodes", []):
                if not ep.get("air_date"):
                    continue
                # "Salvation | Katavi: Africa's Fallen Paradise" is one part of Katavi, and the longer half is the real title
                ep["name"] = re.sub(r"^NOVA Wonders ", "", max((s.strip() for s in ep["name"].split("|")), key=len))
                first = parts.get(stem(ep["name"]))
                if first:
                    first.update(type="series", episodes=first.get("episodes", 1) + 1)
                    first.pop("minutes", None)
                    if plain(first["title"]) != plain(f"{name} {ep['name']}"):
                        first["title"] = f"{name}: {re.split(r':|,? [(]?[Pp]art | [-\u2013] ', ep['name'])[0].strip()}"
                    continue
                mood, reason = judge({"title": ep["name"], "overview": ep.get("overview", ""), "strand": name, "type": "film"})
                e = {"id": f"ep-{ep['id']}", "title": f"{name}: {ep['name']}", "mood": mood, "date": ep["air_date"], "type": "film",
                     "maker": name, "strand": name, "stem": stem(ep["name"]), "hook": tidy(ep.get("overview")),
                     "where": on_pbs(ep["air_date"]), "link": pbs_link(name, ep["name"], ep["air_date"]), "landed": True, "why": reason,
                     "fresh": in_window(ep["air_date"]) or belongs(info, ep, mood)}
                if ep.get("runtime"):
                    e["minutes"] = ep["runtime"]
                if ep.get("still_path"):
                    e["image"] = f"{IMG}w1280{ep['still_path']}"
                parts[e["stem"]] = e
                out.append(e)
    return out


def find_new(known_ids):
    lo, hi = window()
    span = {"first_air_date.gte": lo, "first_air_date.lte": hi}
    film_span = {"primary_release_date.gte": lo, "primary_release_date.lte": hi}
    makers = maker_ids(MAKERS)
    tv = set(discover("tv", TV_PAGES, sort_by="popularity.desc", **span))
    returning = set(discover("tv", TV_PAGES, sort_by="popularity.desc", **{"air_date.gte": lo, "air_date.lte": hi})) - tv
    film = set(discover("movie", FILM_PAGES, sort_by="popularity.desc", **film_span))
    if makers:
        tv |= set(discover("tv", TV_PAGES, with_companies=makers, **span))
        film |= set(discover("movie", FILM_PAGES, with_companies=makers, **film_span))
    # older titles for the library: only what viewers have already rated well
    old = maker_ids(BACK_CATALOG)
    for kind, pile in (("tv", tv), ("movie", film)):
        if old:
            pile |= set(discover(kind, 15, with_companies=old, sort_by="vote_average.desc", **{"vote_average.gte": 7.2, "vote_count.gte": 8}))
    tv |= set(discover("tv", 15, with_networks=BIG_CHANNELS, sort_by="vote_average.desc", **{"vote_average.gte": 7.6, "vote_count.gte": 25}))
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
            if first and d.get("overview") and i not in returning:
                found.append(entry(kind, d, mood, reason))
            for s in d.get("seasons", []) if kind == "tv" else []:
                if s["season_number"] > 1 and in_window(s.get("air_date")):
                    found.append(entry(kind, d, mood, reason, season=s))
    return found, turned_away


def look_up(c, year):
    """Finds a hand-picked title on TMDB: right kind and year first, then looser."""
    def closeness(r, names):
        own = [r.get(k) or "" for k in ("name", "original_name", "title", "original_title")]
        same = max(difflib.SequenceMatcher(None, plain(a), plain(b)).ratio() for a in names for b in own)
        y = int((r.get("first_air_date") or r.get("release_date") or "0")[:4] or 0)
        return same - 0.1 * min(abs(y - year), 5)
    names = [c["title"], *c.get("aka", [])]
    kinds = ["tv", "movie"] if c["type"] == "series" else ["movie", "tv"]
    for kind in kinds:
        for extra in ({"first_air_date_year" if kind == "tv" else "primary_release_year": year}, {}):
            results = [r for n in names for r in get(f"/search/{kind}", query=n, **extra).get("results", []) if 99 in r.get("genre_ids", [])]
            if results:
                top = max(results, key=lambda r: closeness(r, names))
                if closeness(top, names) >= 0.85:
                    return kind, top["id"]
    return None, None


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
            if not recent_on_pbs(c["date"]):
                c["where"], c["link"] = on_pbs(c["date"]), pbs_link(c["strand"], c["title"].split(": ", 1)[1], c["date"])
            continue
        year = int(c["date"][:4])
        kind, tmdb_id = c.pop("tmdb").split("-") if c.get("tmdb") else look_up(c, year)
        d = details(kind, tmdb_id) if tmdb_id else {}
        if not d:
            print(f"  no match for {c['title']} ({year})")
            continue
        c["also"] = [f"{kind}-{d['id']}"]
        name, found_year = d.get("name") or d.get("title") or "", (d.get("first_air_date") or d.get("release_date") or "")[:4]
        if plain(name) != plain(c["title"]) or found_year != str(year):
            print(f"  matched {c['title']} ({year}) to {name} ({found_year})")
        c.update(pictures(d))
        aired = c["date"] if len(c["date"]) == 10 else f"{year}-01-01"
        where, link, landed = where_to_watch(d, c["title"], aired)
        if landed or not c.get("where"):
            c["where"] = where
        if not c["where"]:
            c["gone"] = True
        if landed or "link" not in c:
            c["link"] = link
        c["landed"] = landed
        if kind == "movie" and d.get("runtime"):
            c["minutes"] = d["runtime"]


# ---------------------------------------------------------------- TVmaze, for titles TMDB has not heard of yet

def find_on_tvmaze(episodes, turned_away):
    """Reads TVmaze's list of everything scheduled to air. Best effort: if it's down, the check carries on without it."""
    try:
        req = urllib.request.Request(TVMAZE, headers={"User-Agent": "lookout"})
        with urllib.request.urlopen(req, timeout=180) as r:
            schedule = json.load(r)
    except (urllib.error.URLError, TimeoutError, ValueError) as e:
        print(f"  TVmaze is not answering ({e}), skipping it today")
        return []
    words = lambda s: " ".join(re.sub(r"<[^>]+>", " ", s or "").replace("&amp;", "&").split())
    known = {(e["strand"], stem(e["title"].split(": ", 1)[1])) for e in episodes}
    out, looked_at = {}, set()
    for ep in schedule:
        show = (ep.get("_embedded") or {}).get("show") or ep.get("show") or {}
        if show.get("type") != "Documentary" or show.get("language") not in ("English", None) or not in_window(ep.get("airdate")):
            continue
        looked_at.add(show["id"])
        channel = show.get("network") or show.get("webChannel") or {}
        where = channels([(channel["name"], ((channel.get("country") or {}).get("code")) == "GB")]) if channel.get("name") else []
        picture = (ep.get("image") or {}).get("original")
        if show["name"] in STRANDS and channel.get("name") == "PBS":
            name, s = show["name"], stem(ep["name"])
            if (name, s) in known or re.fullmatch(r"(episode \d+|tba|tbd)", s):
                continue
            known.add((name, s))
            mood, reason = judge({"title": ep["name"], "overview": words(ep.get("summary")), "strand": name, "type": "film"})
            e = {"id": f"tvm-ep-{ep['id']}", "title": f"{name}: {ep['name']}", "type": "film", "maker": name, "strand": name,
                 "link": STRANDS[name]["link"], "hook": tidy(words(ep.get("summary"))), "minutes": ep.get("runtime")}
        else:
            key = f"tvm-{show['id']}-s{ep.get('season')}"
            if ep.get("number") != 1 or key in out:
                continue
            blurb = words(show.get("summary")) or words(ep.get("summary"))
            mood, reason = judge({"title": show["name"], "overview": blurb, "genres": ["Documentary"], "type": "series", "makers": [],
                                  "keywords": show.get("genres") or [], "networks": [channel.get("name", "")], "season": ep.get("season")})
            e = {"id": key, "title": show["name"] + (f", season {ep['season']}" if ep.get("season", 1) > 1 else ""), "type": "series",
                 "maker": channel.get("name", ""), "hook": tidy(blurb),
                 "link": show["officialSite"] if direct(show.get("officialSite")) else justwatch(show["name"])}
        if not mood:
            turned_away.append((e["title"], reason))
        elif e["hook"]:
            e.update(mood=mood, date=ep["airdate"], where=where, landed=False, why=f"{reason} (TVmaze)")
            if picture and picture.startswith("https://"):
                e["image"] = picture
            out[e["id"]] = {k: v for k, v in e.items() if v is not None}
    print(f"  TVmaze: looked at {len(looked_at)} documentary shows, kept {len(out)}")
    return list(out.values())


def same(a, b):
    """The same title from two sources: matching names, dates within two months."""
    if plain(a["title"]) != plain(b["title"]):
        return False
    if len(a["date"]) < 10 or len(b["date"]) < 10:
        return a["date"][:4] == b["date"][:4]
    return abs((dt.date.fromisoformat(a["date"]) - dt.date.fromisoformat(b["date"])).days) <= 60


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
        episodes = find_strands({int(c["date"][:4]) for c in curated if c.get("strand")})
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
            if e.get("strand") and any(not o.get("strand") and plain(o["title"]) == plain(e["title"].split(": ", 1)[1])
                                       and abs(int(o["date"][:4]) - int(e["date"][:4])) <= 1 for o in curated + new):
                continue        # PBS showing a series that is already here under its own name
            have.add(e["id"])
            e.pop("fresh", None)
            e.pop("stem", None)
            found.append(e)
        # TVmaze fills the gaps, and whatever it found earlier stays until TMDB catches up
        for e in find_on_tvmaze(episodes, turned_away) + [t for t in saved if t["id"].startswith("tvm-")]:
            if e["id"] not in have and not any(same(e, t) for t in curated + found):
                have.add(e["id"])
                found.append(e)
        # episodes that have scrolled out of the last few seasons stay in the library
        today = {e["id"] for e in episodes}
        for t in saved:
            if t["id"].startswith("ep-") and t["id"] not in have | taken | today and not any(same(t, o) for o in curated + found):
                found.append(t)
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

    keep = ("id", "title", "mood", "date", "type", "episodes", "minutes", "maker", "voice", "hook", "where", "link", "image", "cover", "upcoming", "picked")
    site = {"checked": TODAY.isoformat(), "live": bool(KEY), "buttondown": CONFIG.get("buttondown_username", ""),
            "titles": [{k: t[k] for k in keep if k in t} for t in titles if not t.get("gone")]}
    (ROOT / "site/data.js").write_text("window.LOOKOUT = " + json.dumps(site, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/") + ";\n", "utf-8")
    write_pages(titles, TODAY)
    print(f"Wrote {len(titles)} titles")


if __name__ == "__main__":
    main()
