"""The taste of the site, in one file.

judge(item) decides whether a title gets in, and which mood it belongs to.
Nobody reviews anything by hand, so the rules lean strict: when in doubt, leave it out.

item is a dict with: title, overview, genres (names), keywords, makers, networks,
votes, score, minutes, type ("series" or "film"), season (latest one, for series), strand (optional).
"""
import re

# Small studios that only make the good stuff. Their name on it is enough.
BEST_MAKERS = [
    r"natural history unit", r"bbc studios science", r"silverback films", r"plimsoll", r"wildstar films", r"humble ?bee films",
    r"offspring films", r"red rock films", r"wild space productions", r"terra mater", r"^true to nature", r"^passion planet",
    r"^freeborne", r"^open planet", r"oxford scientific", r"cosmos studios", r"florentine films", r"maya vision",
    r"^lion (tv|television)", r"^zcz films", r"^imax",
]

# These only ever make natural history, so there is no need to guess the mood.
NATURE_ONLY = r"natural history unit|silverback films|wildstar films|humble ?bee films|offspring films|red rock films|" \
              r"wild space productions|terra mater|^true to nature|^passion planet"

# Big names make great things and daytime filler. They count only for a new title that is squarely on topic.
BIG_NAMES = {
    "nature": r"^(bbc one|bbc two|bbc four|bbc america|pbs|national geographic( documentary films)?|nat geo|apple tv\+?|netflix|disney\+|hbo( max)?|max)$",
    "space": r"^(bbc one|bbc two|bbc four|bbc america|pbs|national geographic( documentary films)?|nat geo|apple tv\+?|netflix|disney\+|hbo( max)?|max)$",
    "history": r"^(bbc one|bbc two|bbc four|pbs)$",      # elsewhere, history too often means actors in togas
}
MAX_SEASON = 4      # anything still running after this many seasons is a format, not an event

# Maker details often arrive late for new titles, but the blurb usually brags about them.
PEDIGREE = r"attenborough|(makers|creators|team|producers) (of|behind) (our planet|planet earth|blue planet|frozen planet|" \
           r"life on our planet|cosmos)|natural history unit|silverback films|brian cox|neil degrasse tyson|mary beard|michael wood|" \
           r"bettany hughes|alice roberts|david olusoga"

BLOCKED_GENRES = {"crime", "reality", "talk", "news", "music", "kids", "soap", "comedy", "drama", "romance", "horror",
                  "tv movie"}

# Titles that pass every rule but still don't belong. Add a line here to ban one for good.
NEVER = {
    "country music", "benjamin franklin", "the roosevelts: an intimate history", "caligula with mary beard",      # about people
    "nightmares of nature", "underdogs", "welcome to earth",                                                     # gimmicks and celebrity hosts
    "ancient rome: the rise and fall of an empire", "crusades: crescent & the cross",                            # actors in costume
}

BLOCKED = [
    # not actual history
    r"ancient aliens?", r"ancient apocalypse", r"ancient astronauts?", r"ufos?\b", r"uaps?\b", r"alien (abduction|invasion|visit)",
    r"extraterrestrial (visit|contact|encounter)", r"paranormal", r"supernatural", r"ghost hunt", r"haunted (house|place|castle|hotel)",
    r"bigfoot", r"sasquatch", r"cryptid", r"conspirac", r"(city|continent|search|hunt|quest) (of|for) atlantis", r"nostradamus", r"psychic",
    r"occult", r"skinwalker", r"area 51", r"oak island", r"bermuda triangle", r"pseudo-?(history|science|archaeology)",
    # true crime and drama
    r"true crime", r"serial killers?", r"murder (case|investigation|trial|mystery|suspect)", r"murderers?\b", r"homicide", r"cold case",
    r"kidnap", r"drug (cartel|lord|traffick)", r"smuggl", r"prison (break|escape|guard|life)", r"alcatraz", r"inmates?\b", r"cult leader",
    r"docudrama", r"dramati[sz]ed",
    # people, celebrities and everything showbiz
    r"biograph", r"celebrit", r"life and career", r"intimate portrait", r"rapper", r"pop star", r"rock band", r"singers?\b",
    r"musicians?\b", r"influencers?\b", r"comedians?\b", r"hollywood",
    # reality and job shows
    r"hip.?hop", r"behind the scenes", r"(the )?making of", r"gold (rush|miner|mining)", r"survivalists?", r"off the grid", r"bush people", r"veterinar", r"vets?\b", r"zookeepers?",
    r"commercial fish", r"crab fish", r"truckers?\b", r"storage (wars|unit|locker)", r"pawn (shop|star)", r"treasure hunters?",
    r"zoos?\b", r"safari park", r"keepers?\b", r"home renovation", r"dating (show|app|series)", r"contestants?", r"competition series",
    # played for laughs, or for children
    r"quirk", r"oddball", r"hilarious", r"funniest", r"cutest", r"sesame street", r"for kids", r"children's (show|series)",
    # other topics entirely
    r"football", r"basketball", r"olympics?\b", r"championship", r"wrestling", r"cook(ing|book)", r"chefs?\b", r"blue zones?", r"longevity",
    r"life expectancy", r"weight loss", r"wellness", r"elections?\b", r"presidential campaign", r"cryptocurrency", r"start-?ups?\b",
]

MOODS = {
    "space": r"space(?!s\b)|solar system|galax(y|ies)|univers(e|al)|cosmos|cosmic|cosmolog\w*|astronom\w*|astrophysic\w*|nasa|apollo \d+|"
             r"the moon|moons|lunar|mars|martian|jupiter|saturn|venus|pluto|planets|planetary|exoplanets?|black holes?|telescopes?|observatory|"
             r"hubble|james webb|asteroids?|comets?|meteorites?|spacecraft|rockets?|orbit\w*|astronauts?|stellar|supernovae?|big bang|"
             r"voyager|milky way|dark matter|dark energy|gravity|interstellar",
    "nature": r"wildlife|wild|animals?|nature|natural (world|history)|species|predators?|prey|oceans?|marine|underwater|whales?|sharks?|"
              r"dolphins?|birds?|forests?|jungles?|rainforests?|savannahs?|savannas?|arctic|antarctica?|ecosystems?|habitats?|elephants?|"
              r"lions?|leopards?|tigers?|wolf|wolves|wolverines?|bears?|apes?|chimps?|chimpanzees?|gorillas?|reefs?|coral|insects?|"
              r"dinosaurs?|dinos|prehistoric|evolution|volcano(es)?|wilderness|national parks?|creatures?|pangolins?|penguins?|orcas?|"
              r"octopus(es)?|mammals?|reptiles?|planet earth|earth|polar|plants?|fungi|biodiversity|migrations?",
    "history": r"ancient|archaeolog\w*|archeolog\w*|empires?|civili[sz]ations?|dynast(y|ies)|pharaohs?|egypt(ian)?s?|rome|romans?|greeks?|"
               r"greece|bronze age|iron age|stone age|neolithic|medieval|middle ages|vikings?|mayas?|mayan|aztecs?|incas?|pompeii|tombs?|"
               r"excavat\w*|ruins|history|historical|historians?|artifacts?|artefacts?|shipwrecks?|silk road|mesopotamia|hittites?|"
               r"sea peoples|troy|carthage|samurai|ottoman|byzanti\w*|crusades?|world war|civil war|\d+(st|nd|rd|th)[- ]century|"
               r"centuries|temples?|pyramids?|lost city",
}
# "Planet Earth" is not a space show and "animal kingdom" is not a history show.
NOT_SPACE = r"(planet earth|(our|blue|green|living|perfect|prehistoric|frozen|wild) planet|across the planet|on the planet|the planet's)"
STRAND_MOOD = {"Nature": "nature", "Secrets of the Dead": "history"}

_blocked = re.compile(r"\b(?:" + "|".join(f"(?:{p})" for p in BLOCKED) + ")", re.I)
_best = re.compile("|".join(f"(?:{p})" for p in BEST_MAKERS), re.I)
_pedigree = re.compile(PEDIGREE, re.I)
_nature_only = re.compile(NATURE_ONLY, re.I)
_moods = {m: re.compile(rf"\b(?:{p})\b", re.I) for m, p in MOODS.items()}


def mood_scores(item):
    title = item.get("title", "")
    overview = item.get("overview", "")
    keywords = " | ".join(item.get("keywords", []))
    out = {}
    for mood, rx in _moods.items():
        strip = (lambda s: re.sub(NOT_SPACE, " ", s, flags=re.I)) if mood == "space" else (lambda s: s)
        hits = lambda s: len({m.group(0).lower() for m in rx.finditer(strip(s))})
        out[mood] = 3 * hits(title) + 2 * hits(keywords) + hits(overview)
    if "history" in {g.lower() for g in item.get("genres", [])}:
        out["history"] += 2
    return out


def judge(item):
    """Returns (mood or None, reason)."""
    genres = {g.lower() for g in item.get("genres", [])}
    strand = item.get("strand")
    if item.get("title", "").lower() in NEVER:
        return None, "on the never list"
    if not strand and "documentary" not in genres:
        return None, "not a documentary"
    text = " | ".join([item.get("title", ""), item.get("overview", ""), *item.get("keywords", [])])
    best = next((m for m in item.get("makers", []) if _best.search(m)), None)
    pedigree = _pedigree.search(f"{item.get('title', '')} | {item.get('overview', '')}")
    bad = genres & BLOCKED_GENRES
    if best or pedigree:
        bad -= {"drama"}        # people do tag Attenborough films as drama
    if bad and not strand:
        return None, f"wrong kind of show: {', '.join(sorted(bad))}"
    hit = _blocked.search(text)
    if hit:
        return None, f"blocked topic: {hit.group(0).lower()}"
    if item.get("type") == "film" and 0 < (item.get("minutes") or 0) < 40:
        return None, "too short"

    scores = mood_scores(item)
    mood = STRAND_MOOD.get(strand) or max(scores, key=scores.get)
    certain = strand in STRAND_MOOD
    if any(_nature_only.search(m) for m in item.get("makers", [])) and scores[mood] < 3:
        mood, certain = "nature", True
    if not certain and scores[mood] < (2 if strand else 3):
        return None, "not clearly nature, space or history"
    if strand:
        return mood, f"part of {strand}"

    votes, score = item.get("votes") or 0, item.get("score") or 0
    season = item.get("season") or 1
    loved = votes >= 15 and score >= 7.5
    if votes >= 20 and score < 6.8:
        return None, f"viewers rate it {score:.1f}"
    if season > MAX_SEASON and not (best and loved):
        return None, f"season {season} of a long-running show"
    if best:
        return mood, f"made by {best}"
    if pedigree:
        return mood, "known makers or presenter"
    # Films have no channel, so the company behind them stands in for it.
    backers = item.get("networks", []) or item.get("makers", [])
    big = next((n for n in backers if re.search(BIG_NAMES[mood], n, re.I)), None)
    if big and scores[mood] >= 4:
        return mood, f"new from {big}"
    if votes >= 60 and score >= 7.8 and scores[mood] >= 4:
        return mood, f"viewers rate it {score:.1f}"
    return None, "maker not on the trusted list"
