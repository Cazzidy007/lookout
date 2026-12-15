"""Sends the alerts. One email at most per day, and only when there is news.

A title can appear up to three times:
  soon     a release date has shown up
  out      it is out today (or was just found, shortly after release)
  arrived  it was not available in the US at first, and now it is

With BUTTONDOWN_API_KEY set, the email goes to everyone subscribed there.
Without it, the alert is posted as an issue on the repo, which GitHub emails to the owner.
"""
import datetime as dt
import html
import json
import os
import random
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TODAY = dt.date.fromisoformat(os.environ["LOOKOUT_TODAY"]) if os.environ.get("LOOKOUT_TODAY") else dt.date.today()
SITE = json.loads((Path(__file__).resolve().parent.parent / "config.json").read_text("utf-8"))["site_url"].rstrip("/")
HOME = f"{SITE}/?from=email"     # lets the site know not to ask for an email address again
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


def subject(news, first=False):
    kind, t = news[0]
    if first:
        return "Your first Lookout: what's out and what's coming"
    more = f" (and {len(news) - 1} more)" if len(news) > 1 else ""
    spot = (t.get("where") or [{}])[0].get("name", "")
    on = f" on {spot}" if spot else ""
    if kind == "soon":
        return f"{t['title']} arrives{on} {day(t['date'], False)}{more}"
    if kind == "arrived":
        return f"You can watch it now: {t['title']}{on}{more}"
    return f"{'Out today' if t['date'] == TODAY.isoformat() else 'Just out'}: {t['title']}{on}{more}"


def when_line(kind, t):
    spot = places(t)
    on = f" on {spot}" if spot else ""
    if kind == "soon":
        days = (dt.date.fromisoformat(t["date"]) - TODAY).days
        near = " (tomorrow)" if days == 1 else f" (in {days} days)" if days < 14 else f" (in {round(days / 7)} weeks)" if days < 70 else ""
        return f"{day(t['date'])}{near}{on}"
    if kind == "arrived":
        return f"Now{on}" if spot else "Now in the US"
    return ("Out today" if t["date"] == TODAY.isoformat() else f"Out since {day(t['date'])}") + on


def about(t):
    """'Silverback Films. 4 episodes, with Anna Lambe.'"""
    if t["type"] == "series":
        size = f"{t['episodes']} episodes" if t.get("episodes") else "Series"
    else:
        size = f"{t['minutes']} minutes" if t.get("minutes") else "One episode" if t.get("strand") else "Film"
    return f"{t['maker']}. {size}{', with ' + t['voice'] if t.get('voice') else ''}."


def note(kind, t):
    return "Not on a US service yet. You'll get another email when it is." if kind == "out" and waiting_for_us(t) else ""


def watch(kind, t):
    """Label for the main link."""
    direct = t.get("link") and not re.search(r"justwatch\.com|themoviedb\.org", t["link"])
    spot = (t.get("where") or [None])[0]
    if kind == "soon":
        return "More about it" if direct else "Where it will be"
    return f"Watch {'free ' if spot['kind'] == 'free' else ''}on {spot['name']}" if direct and spot else "Where to watch"


def calendar_link(t):
    d = dt.date.fromisoformat(t["date"])
    return "https://calendar.google.com/calendar/render?" + urllib.parse.urlencode({
        "action": "TEMPLATE", "text": f"{t['title']} is out" + (f" on {places(t)}" if places(t) else ""),
        "dates": f"{d:%Y%m%d}/{d + dt.timedelta(days=1):%Y%m%d}", "details": f"{t.get('hook', '')}\n\n{t['link']}"})


def picture(t, width):
    if t.get("image"):
        return t["image"].replace("/w1280/", f"/w{width}/")
    cover = t.get("cover") or {"space": "planet", "nature": "globe", "history": "scroll"}[t["mood"]]
    return f"{SITE}/covers/{cover}.png"


def from_the_library(titles, news):
    """One hand-picked classic for tonight, a different one each day."""
    used = {t["id"] for _, t in news}
    pool = sorted((t for t in titles if t.get("picked") and t.get("landed") and t.get("hook") and t["id"] not in used
                   and (TODAY.year - int(t["date"][:4])) >= 1 and any(w["kind"] != "rent" for w in t.get("where", []))), key=lambda t: t["id"])
    return random.Random(TODAY.toordinal()).choice(pool) if pool else None


# ---- the designed email. Tables and inline styles, because that is what mail apps understand.
# Buttondown restyles <p>, <h1> to <h6> and the color of every <a>, so text sits in <div>s and link text in its own <span>.

NIGHT, CHALK, SUN, OXIDE, INK = "#1D2B7B", "#F7F5EE", "#F5B82E", "#A8421F", "#26305E"
SANS = "Calibri,Carlito,'Segoe UI',Helvetica,Arial,sans-serif"
SERIF = "'Young Serif',Georgia,'Times New Roman',serif"


def h(s):
    return html.escape(s or "", quote=True)


def a(url, text, color=NIGHT):
    return f'<a href="{h(url)}" style="text-decoration:none"><span style="color:{color};font-weight:bold;text-decoration:underline">{h(text)}</span></a>'


def button(url, text, solid=True):
    back, ink = (NIGHT, CHALK) if solid else ("#FFFFFF", NIGHT)
    return (f'<a href="{h(url)}" style="display:inline-block;background:{back};border:2px solid {NIGHT};border-radius:4px;padding:11px 18px;margin:0 8px 8px 0;'
            f'font:bold 17px/20px {SANS};text-decoration:none"><span style="color:{ink};text-decoration:none">{h(text)}</span></a>')


def text(words, font, color, gap=0, level=None):
    role = f' role="heading" aria-level="{level}"' if level else ""
    return f'<div{role} style="margin:0 0 {gap}px;font:{font};color:{color}">{words}</div>'


def big(kind, t):
    extra = button(calendar_link(t), "Add to calendar", False) if kind == "soon" else ""
    small = text(h(note(kind, t)), f"16px/23px {SANS}", INK, 14) if note(kind, t) else ""
    return (f'<tr><td style="padding:0 0 8px"><a href="{h(t["link"])}"><img src="{h(picture(t, 780))}" width="600" alt="{h(t["title"])}" '
            f'style="display:block;width:100%;height:auto;border:0;background:{NIGHT}"></a></td></tr><tr><td style="padding:14px 10px 26px">'
            + text(h(when_line(kind, t)), f"bold 17px/23px {SANS}", OXIDE, 6) + text(h(t["title"]), f"normal 32px/36px {SERIF}", NIGHT, 10, 1)
            + text(h(t.get("hook")), f"18px/27px {SANS}", INK, 10) + text(h(about(t)), f"16px/23px {SANS}", INK, 18)
            + f'{small}{button(t["link"], watch(kind, t))}{extra}</td></tr>')


def row(kind, t, lead=None):
    links = a(t["link"], watch(kind, t)) + (" &nbsp; " + a(calendar_link(t), "Add to calendar") if kind == "soon" else "")
    # Two blocks side by side on a computer, stacked on a phone, without needing media queries.
    return (f'<tr><td style="padding:0 10px 24px;font-size:0"><div style="display:inline-block;vertical-align:top;width:100%;max-width:184px">'
            f'<a href="{h(t["link"])}"><img src="{h(picture(t, 300))}" width="168" height="95" alt="" '
            f'style="display:block;width:168px;height:95px;object-fit:cover;border:0;margin:3px 0 10px;background:{NIGHT}"></a></div>'
            f'<div style="display:inline-block;vertical-align:top;width:100%;max-width:340px">'
            + text(h(lead or when_line(kind, t)), f"bold 15px/20px {SANS}", OXIDE, 2) + text(h(t["title"]), f"normal 20px/24px {SERIF}", NIGHT, 4, 3)
            + text(h(f'{t.get("hook") or ""} {note(kind, t)}'.strip()), f"16px/22px {SANS}", INK, 6) + text(links, f"16px/22px {SANS}", NIGHT) + '</div></td></tr>')


def heading(words):
    return (f'<tr><td style="padding:8px 10px 16px"><div role="heading" aria-level="2" style="margin:0;padding:18px 0 0;border-top:3px solid {SUN};'
            f'font:normal 24px/28px {SERIF};color:{NIGHT}">{h(words)}</div></td></tr>')


HEADS = {"out": "Also out now", "arrived": "Now streaming", "soon": "Coming up"}


def write_html(news, extra=None):
    first_kind, first = news[0]
    rest = news[1:]
    peek = ", ".join(t["title"] for _, t in rest[:3]) or first.get("hook", "")
    rows, last = [big(first_kind, first)], None
    for kind, t in rest:
        if kind != last:
            rows.append(heading("Also coming up" if kind == first_kind == "soon" else HEADS[kind]))
            last = kind
        rows.append(row(kind, t))
    if extra:
        rows += [heading("Need something for tonight?"), row("out", extra, f"From the library, {extra['date'][:4]}" + (f", on {places(extra)}" if places(extra) else ""))]
    # One unbroken line, so Markdown renderers leave it alone.
    return (f'<div style="display:none;max-height:0;overflow:hidden">{h(peek)}</div>'
            f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" border="0" style="max-width:600px;margin:0 auto;background:#FFFFFF">'
            f'<tr><td><a href="{HOME}"><img src="{SITE}/email-banner.png" width="600" alt="Lookout" style="display:block;width:100%;height:auto;border:0"></a></td></tr>'
            + "".join(rows) +
            f'<tr><td style="padding:20px 18px 24px;background:{SUN};font:16px/23px {SANS};color:#2A1208">Not in the mood for these? '
            + a(HOME, "Let Lookout pick one for you", "#2A1208") + ", or see " + a(f"{SITE}/releases/", "every upcoming release", "#2A1208")
            + ".</td></tr></table>").replace("\n", " ")


# ---- the same news for a GitHub issue, which only allows simple formatting

def write_markdown(news, extra=None):
    kind, t = news[0]
    cal = lambda k, x: f" or [add it to your calendar]({calendar_link(x)})" if k == "soon" else ""
    out = [f'<a href="{t["link"]}"><img src="{picture(t, 780)}" width="600" alt=""></a>', f"## {t['title']}", f"**{when_line(kind, t)}**", t.get("hook", ""),
           about(t), note(kind, t), f"**[{watch(kind, t)}]({t['link']})**{cal(kind, t)}"]
    last = None
    for k, x in news[1:]:
        if k != last:
            out.append(f"---\n\n### {'Also coming up' if k == kind == 'soon' else HEADS[k]}")
            last = k
        out.append(f"**{x['title']}**<br>{when_line(k, x)}<br>{x.get('hook', '')} {note(k, x)}<br>[{watch(k, x)}]({x['link']}){cal(k, x)}")
    if extra:
        out.append(f"---\n\n### Need something for tonight?\n\n**{extra['title']}** ({extra['date'][:4]})<br>{extra['hook']}<br>[{watch('out', extra)}]({extra['link']})")
    out.append(f"---\n\nNot in the mood? [Let Lookout pick one for you]({HOME})")
    return "\n\n".join(x for x in out if x)


def call(url, headers, body=None):
    req = urllib.request.Request(url, None if body is None else json.dumps(body).encode(), {"Content-Type": "application/json", "User-Agent": "lookout", **headers})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.loads(r.read() or b"{}")


def buttondown(path, body=None):
    key = os.environ["BUTTONDOWN_API_KEY"].strip()
    return call(f"https://api.buttondown.com/v1/{path}", {"Authorization": f"Token {key}", "X-Buttondown-Live-Dangerously": "true"}, body)


def my_address():
    me = buttondown("accounts/me")["email_address"]
    if os.environ.get("GITHUB_ACTIONS"):
        print(f"::add-mask::{me}", flush=True)      # the logs are public: GitHub blanks this out everywhere
    return me


def on_the_list(address):
    """True if this address is a confirmed subscriber."""
    try:
        who = buttondown("subscribers/" + urllib.parse.quote(address))
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return False
        raise
    return (who.get("type") or who.get("subscriber_type")) not in ("unactivated", "unsubscribed", "undeliverable", "complained", "removed", "blocked")


def trouble(email_id, tries=10, wait=30):
    """Waits for Buttondown to send, and returns why the owner won't have received it, or None if all is well."""
    status = ""
    for n in range(tries):
        status = buttondown(f"emails/{email_id}").get("status", "")
        if status in ("sent", "in_flight", "throttled", "resending"):
            return None if on_the_list(my_address()) else "you aren't a confirmed subscriber on Buttondown yet"
        if status in ("errored", "paused", "draft", "deleted"):
            break
        if n < tries - 1:
            time.sleep(wait)
    return f"Buttondown hasn't sent it (its status is '{status}')"


def send_to_list(title, news, extra, draft=False):
    """Returns None if it went out, or a short reason if the owner needs a copy another way."""
    # The comment tells Buttondown to pass our HTML through as it is.
    body = "<!-- buttondown-editor-mode: plaintext -->" + write_html(news, extra)
    made = buttondown("emails", {"subject": title, "body": body, "status": "draft" if draft else "about_to_send"})
    if not draft:
        return trouble(made["id"])
    me = my_address()
    buttondown(f"emails/{made['id']}/send-draft", {"recipients": [me]})
    print("You're on the list, so real alerts will reach you." if on_the_list(me) else "Heads up: you aren't a confirmed subscriber yet, so alerts will come by GitHub until you are.")
    return None


def send(title, news, extra, draft=False):
    key, token, repo = (os.environ.get(k, "").strip() for k in ("BUTTONDOWN_API_KEY", "GITHUB_TOKEN", "GITHUB_REPOSITORY"))
    why = None
    if key:
        try:
            why = send_to_list(title, news, extra, draft)
        except (urllib.error.URLError, KeyError, TimeoutError) as e:
            why = f"Buttondown answered with a problem ({getattr(e, 'code', type(e).__name__)})"
        if not why:
            return "Buttondown"
        print(f"Sending a copy through GitHub too, because {why}.")
        why = f"_This came by GitHub because {why}._"
    if token and repo:
        owner = repo.split("/")[0]
        words = "\n\n".join(x for x in (write_markdown(news, extra), why, f"@{owner}") if x)
        call(f"https://api.github.com/repos/{repo}/issues", {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
             {"title": title, "body": words, "assignees": [owner]})
        return "GitHub"
    return None


def sample(titles):
    """A realistic email made from real titles, for checking the design."""
    dated = [t for t in titles if has_day(t) and t.get("where") and t.get("hook")]
    soon = sorted((t for t in dated if t["date"] > TODAY.isoformat()), key=lambda t: t["date"])[:4]
    out = [t for t in dated if t["date"] <= TODAY.isoformat() and t.get("landed")][:2]
    return [("out", t) for t in out] + [("soon", t) for t in soon]


def main():
    titles = json.loads((ROOT / "data/titles.json").read_text("utf-8"))
    if "--sample" in sys.argv:          # draws attention to nothing and remembers nothing
        news = sample(titles)
        extra = from_the_library(titles, news)
        if "--html" in sys.argv:
            print(write_html(news, extra))
        elif "--markdown" in sys.argv:
            print(write_markdown(news, extra))
        else:
            via = send("[Sample] " + subject(news), news, extra, draft=True)
            print(f"Sample sent to {via}" + (". Only you get it." if via == "Buttondown" else "."))
        return
    path = ROOT / "data/alerts.json"
    state = json.loads(path.read_text("utf-8")) if path.exists() else {}
    news, new_state = find_news(titles, state)
    if news:
        title, extra = subject(news, not state.get("sent")), from_the_library(titles, news)
        if "--preview" in sys.argv:
            print(title, "\n\n" + write_markdown(news, extra))
            return
        try:
            via = send(title, news, extra)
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
