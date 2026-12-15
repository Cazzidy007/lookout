"""What should get in, and what should never get in."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from rules import judge  # noqa: E402


def show(title, overview, makers=(), networks=(), genres=("Documentary",), keywords=(), votes=0, score=0, **kw):
    return dict(title=title, overview=overview, makers=list(makers), networks=list(networks), genres=list(genres),
                keywords=list(keywords), votes=votes, score=score, type=kw.pop("type", "series"), **kw)


GOOD = [
    ("nature", show("Lion", "The true story of a lion cub and his pride on the savanna.", ["National Geographic"], ["National Geographic"])),
    ("nature", show("Wolves Up Close", "A pack of wolves hunts in the Arctic.", ["National Geographic"], type="film", minutes=45)),
    ("nature", show("David Attenborough: A Life on Our Planet", "A witness statement for the natural world.", ["Silverback Films"], genres=("Documentary", "Drama"), type="film", minutes=83)),
    ("history", show("Bettany Hughes' Lost Worlds", "The historian explores ancient temples and ruins.", ["SandStone Global"], ["Channel 4"])),
    ("nature", show("Transparent Earth", "Deep beneath the oceans and volcanoes, how the planet's past shaped its wildlife.", [], ["PBS"])),
    ("nature", show("Africa: Earth's Wild Home", "Discover how all wildlife in Africa is shaped by the place it calls home.", ["National Geographic Studios"], ["National Geographic"])),
    ("nature", show("Arctic", "Polar bears, whales and other wildlife in the fastest-changing place on Earth.", ["Silverback Films"], ["Netflix"])),
    ("nature", show("Arctic", "From the creators of Our Planet, a journey across the Arctic to meet its wildlife: polar bears and whales.", [], ["Netflix"])),
    ("nature", show("Planet Earth IV", "The wonders of the natural world across the planet, from deserts to oceans.", ["BBC Studios Natural History Unit"], ["BBC One"])),
    ("nature", show("The Dinosaurs", "The rise and fall of the dinosaurs, where they came from and how natural selection shaped them.", ["Silverback Films"], ["Netflix"])),
    ("space", show("Solar System", "Brian Cox explores the volcano worlds and ice worlds of the solar system.", ["BBC Studios"], ["BBC Two"])),
    ("space", show("Cosmos: New Worlds", "A journey through the universe, from black holes to distant galaxies.", ["Cosmos Studios"], ["National Geographic"])),
    ("history", show("1177 B.C.: The Sea Peoples", "Archaeologists investigate the Bronze Age collapse and the mysterious Sea Peoples who attacked Egypt.", ["Lion Television"], ["PBS"])),
    ("history", show("Secrets of the Ancient Wonders", "Laser scans of Giza, Petra, Machu Picchu and the Colosseum reveal how ancient builders worked.", ["Blink Films"], ["PBS"])),
    ("history", show("Pompeii: The New Dig", "Archaeologists excavate a block of the Roman city, with radiocarbon dating of what they find.", ["Lion TV"], ["BBC Two"])),
    ("nature", show("Rivers of the World", "Great rivers and the predators that hunt there.", ["BBC Studios Natural History Unit"], ["BBC One"])),
    ("space", dict(title="Ice Moons", overview="A spacecraft heads to Jupiter.", strand="NOVA", type="film")),
    ("space", dict(title="Universe in Motion", overview="Inside the Vera C. Rubin Observatory, whose telescope hunts asteroids.", strand="NOVA", type="film")),
    ("history", dict(title="Viking Grave Mystery", overview="Ritually buried men in a wooden boat on a Baltic island.", strand="NOVA", type="film")),
    ("nature", dict(title="Ballet of the Birds", overview="", strand="Nature", type="film")),
]
SLOP = [
    show("Country Music", "The history of country music across the 20th century.", ["Florentine Films"], ["PBS"], votes=60, score=8.4),
    show("Our Planet: Behind the Scenes", "Filming wildlife in the jungle and ocean.", ["Silverback Films"], ["Netflix"], votes=60, score=8.4),
    # every one of these got through on the first live run
    show("Animal Park", "Ben and Kate help Longleat's keepers with their animals.", ["BBC"], ["BBC One"], season=27),
    show("Texas Parks and Wildlife", "Wildlife and nature in Texas.", [], ["PBS"], season=42),
    show("The Defiant Ones", "The stories of Jimmy Iovine and Dr. Dre, who defied the odds in the music world.", ["Silverback 5150 Pictures"], ["HBO"], votes=200, score=8.2),
    show("Days That Shocked the World", "Historical events that changed history and the 20th century.", ["Bossa Nova Productions"], ["Prime Video"]),
    show("Core Kyoto", "Temples, centuries of history and ancient crafts.", ["NHK"], ["NHK World"]),
    show("Die Tudors", "History of the Tudor dynasty in the 16th century.", ["History Hit"], ["National Geographic"]),
    show("Animal Oddballs", "Nature's quirkiest creatures and their oddball behavior.", ["National Geographic"], ["National Geographic"]),
    show("Sesame Street and the Great Elephant Adventure", "Elephants in the wild.", ["PBS"], ["PBS"]),
    show("Jodorowsky's Dune", "The story of the greatest science fiction film never made.", ["Snowfort Pictures"], type="film", votes=900, score=7.8),
    show("Strip the Cosmos", "How the universe, planets and black holes work.", ["Windfall Films"], ["Science Channel"], season=5),
    show("Ancient Aliens", "Did extraterrestrials visit ancient civilizations?", ["Prometheus Entertainment"], ["History"], votes=900, score=7.6),
    show("Ancient Apocalypse", "Graham Hancock hunts for a lost Ice Age civilization in ancient ruins.", ["ITN Productions"], ["Netflix"], votes=400, score=7.5),
    show("The Curse of Oak Island", "Brothers search for historical treasure on an island with ancient secrets.", ["Prometheus"], ["History"], votes=300, score=7.8),
    show("UFOs: Investigating the Unknown", "Sightings of objects in space.", ["National Geographic"], ["National Geographic"]),
    show("The Tiger King", "A murder-for-hire plot among big cat and tiger owners.", ["Goode Films"], ["Netflix"], genres=("Documentary", "Crime"), votes=1500, score=7.5),
    show("Life Below Zero", "Alaskans survive in the Arctic wilderness.", ["BBC Studios"], ["National Geographic"], genres=("Documentary", "Reality"), votes=200, score=8),
    show("The Blue Zones Evolution", "Dan Buettner looks at healthy life expectancy around the world.", [], ["National Geographic"]),
    show("Popstar: The Life Story", "An intimate portrait of a singer.", ["BBC Studios"], ["BBC One"], votes=50, score=8),
    show("Wild Rescue Vets", "A team of vets treat wild animals.", ["Some Films"], ["National Geographic"]),
    show("Nature's Cheapest Clips", "Animals and wildlife in the forest and ocean.", ["Nobody Productions"], ["Tubi"]),
    show("A Dull Ocean Film", "Marine wildlife in the ocean.", ["BBC Studios"], ["BBC One"], votes=80, score=5.9),
    show("Empire of Drama", "The ancient Roman empire, dramatized.", ["Netflix"], ["Netflix"], votes=500, score=7.9),
    show("Breaking Alcatraz", "New evidence on a historic escape.", [], ["Discovery"]),
    show("The Vault", "A history drama set in ancient Rome.", ["BBC Studios"], ["BBC One"], genres=("Drama",)),
    dict(title="Mystery of Numbers", overview="How humanity learned to count and calculate.", strand="NOVA", type="film"),
]


class Rules(unittest.TestCase):
    def test_good_ones_get_in_under_the_right_mood(self):
        for mood, item in GOOD:
            with self.subTest(item["title"]):
                got, why = judge(item)
                self.assertEqual(got, mood, why)

    def test_slop_stays_out(self):
        for item in SLOP:
            with self.subTest(item["title"]):
                got, why = judge(item)
                self.assertIsNone(got, why)


if __name__ == "__main__":
    unittest.main()
