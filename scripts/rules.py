"""The taste of the site, in one file.

judge(item) decides whether a title gets in, and which mood it belongs to.
Nobody reviews anything by hand, so the rules lean strict: when in doubt, leave it out.

item is a dict with: title, overview, genres (names), keywords, makers, networks,
votes, score, minutes, language, type ("series" or "film"), strand (optional).
"""
import re

# Being made by one of these is the strongest signal there is.
TRUSTED_MAKERS = [
    r"natural history unit", r"bbc studios", r"^bbc( (one|two|four|earth|science|worldwide|scotland|wales))?$",
    r"silverback", r"national geographic", r"plimsoll", r"wildstar films", r"humble ?bee films", r"offspring films",
    r"red rock films", r"wild space productions", r"terra mater", r"doclights", r"love nature", r"oxford scientific",
    r"icon films", r"true to nature", r"passion planet", r"freeborne", r"open planet", r"altitude films",
    r"^pbs", r"\bwgbh\b", r"\bgbh\b", r"\bnova\b", r"\bwnet\b", r"^thirteen", r"cosmos studios", r"pioneer productions",
    r"windfall films", r"lion (tv|television)", r"blink films", r"atlantic productions", r"florentine films",
    r"maya vision", r"wall to wall", r"smithsonian", r"^nasa\b", r"imax", r"keo films", r"zcz films",
    r"rare tv", r"360 production", r"nutopia", r"\bnhk\b", r"^arte\b", r"^zdf",
]

# These only ever make natural history, so there is no need to guess the mood.
NATURE_ONLY = r"natural history unit|silverback|wildstar films|humble ?bee films|offspring films|red rock films|wild space productions|" \
              r"terra mater|love nature|true to nature|passion planet"

# Channels that commission good documentaries. Still has to pass every other rule.
TRUSTED_NETWORKS = {"bbc one", "bbc two", "bbc four", "bbc earth", "pbs", "national geographic", "nat geo wild",
                    "sky nature", "smithsonian channel"}

# A platform carrying something proves nothing. These only count alongside good scores.
PLATFORMS = {"netflix", "apple tv", "apple tv+", "disney+", "hbo", "hbo max", "max", "prime video", "hulu",
             "channel 4", "curiositystream", "sky documentaries", "sky history", "discovery+", "discovery", "history",
             "paramount+", "peacock", "nbc"}

# Maker details often arrive late for new titles, but the blurb usually brags about them.
PEDIGREE = r"attenborough|(makers|creators|team|producers) (of|behind) (our planet|planet earth|blue planet|frozen planet|" \
           r"life on our planet|cosmos)|natural history unit|silverback|brian cox|neil degrasse tyson|mary beard|michael wood"

BLOCKED_GENRES = {"crime", "reality", "talk", "news", "music", "kids", "soap", "comedy", "drama", "romance", "horror",
                  "tv movie"}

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
    r"gold (rush|miner|mining)", r"survivalists?", r"off the grid", r"bush people", r"veterinar", r"vets?\b", r"zookeepers?",
    r"commercial fish", r"crab fish", r"truckers?\b", r"storage (wars|unit|locker)", r"pawn (shop|star)", r"treasure hunters?",
    r"home renovation", r"dating (show|app|series)", r"contestants?", r"competition series",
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
              r"octopus(es)?|mammals?|reptiles?|planet earth|life on earth|polar|plants?|fungi|biodiversity|migrations?",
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
_makers = re.compile("|".join(f"(?:{p})" for p in TRUSTED_MAKERS), re.I)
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
    if not strand and "documentary" not in genres:
        return None, "not a documentary"
    bad = genres & BLOCKED_GENRES
    if bad and not strand:
        return None, f"wrong kind of show: {', '.join(sorted(bad))}"
    text = " | ".join([item.get("title", ""), item.get("overview", ""), *item.get("keywords", [])])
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
    if votes >= 20 and score < 6.8:
        return None, f"viewers rate it {score:.1f}"
    maker = next((m for m in item.get("makers", []) if _makers.search(m)), None)
    if maker:
        return mood, f"made by {maker}"
    network = next((n for n in item.get("networks", []) if n.lower() in TRUSTED_NETWORKS), None)
    if network:
        return mood, f"commissioned by {network}"
    if _pedigree.search(item.get("overview", "")) or _pedigree.search(item.get("title", "")):
        return mood, "known makers or presenter"
    on_platform = any(n.lower() in PLATFORMS for n in item.get("networks", []))
    if votes >= (15 if on_platform else 60) and score >= 7.5:
        return mood, f"viewers rate it {score:.1f}"
    return None, "maker not on the trusted list"
