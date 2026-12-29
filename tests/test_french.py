"""French game client: the translated Client.txt lines give the same state as the English ones.

The French wording comes from the game's own text (PoE 2) and from real French PoE 1 logs.
Area ids ("Generating level ...") are the same in every language.

    python -m unittest discover -s tests -v
"""
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import games  # noqa: E402
from logparse import Tracker  # noqa: E402

AFK_ON = {"en": ': AFK mode is now ON. Autoreply "This player is AFK."',
          "fr": ": Le mode Absent (AFK) est désormais activé. Réponse automatique : «\u00a0Ce joueur est absent.\u00a0»"}
AFK_OFF = {"en": ": AFK mode is now OFF.", "fr": ": Le mode Absent (AFK) est désactivé."}
DND_ON = {"en": ': DND mode is now ON. Autoreply "Busy."',
          "fr": ": Le mode Ne Pas Déranger (DND) est désormais activé. Réponse automatique : «\u00a0Occupé.\u00a0»"}
SLAIN = {"en": ": Akiléïne has been slain.", "fr": ": Akiléïne vient de mourir."}


def L(t, msg, lv="INFO"):
    return f"2026/12/11 {t} 1 cffb0734 [{lv} Client 42] {msg}"


def gen(t, area, level, seed=5):
    return L(t, f'Generating level {level} area "{area}" with seed {seed}', "DEBUG")


def level(lang, n):
    # Same class name in both, so the two states can be compared as a whole.
    return f": Akiléïne (Héritière) " + {"en": f"is now level {n}", "fr": f"a atteint le niveau {n}."}[lang]


def play(lang, game="poe1"):
    start, last, fight = {"poe1": ("1_1_1", "2_10_1", "MapWorldsDunes"),
                          "poe2": ("G1_1", "G6_1", "MapBackwash")}[game]
    speaker = {"en": "Strange Voice", "fr": "Voix étrange"}[lang]
    tr, evs = Tracker(None, game), []
    for line in [
        gen("20:00:00", start, 1),
        L("20:01:00", level(lang, 2)),
        L("20:05:00", SLAIN[lang]),
        L("20:10:00", AFK_ON[lang]),
        L("20:15:00", AFK_OFF[lang]),
        L("20:16:00", DND_ON[lang]),
        L("20:20:00", level(lang, 3)),
        gen("21:00:00", last, 62),
        gen("22:00:00", fight, 75),
        L("22:01:00", f"{speaker}: ..."),
        L("22:02:00", SLAIN[lang]),
    ]:
        evs += tr.feed(line)
    return tr, evs


class FrenchClientTest(unittest.TestCase):
    def test_same_state_and_events_as_the_english_client(self):
        for game in ("poe1", "poe2"):
            with self.subTest(game=game):
                (en, en_evs), (fr, fr_evs) = play("en", game), play("fr", game)
                self.assertEqual(copy.deepcopy(fr.state), en.state)
                self.assertEqual(fr_evs, en_evs)

    def test_death_afk_level_and_mechanic(self):
        tr, evs = play("fr")
        st = tr.state
        self.assertEqual((st["character"], st["class"], st["level"], st["deaths"]), ("Akiléïne", "Héritière", 3, 2))
        self.assertEqual([e["kind"] for e in evs if e["kind"] == "death"], ["death", "death"])
        self.assertEqual(st["endgame"]["current"]["deaths"], 1)
        self.assertEqual(st["endgame"]["current"]["mechanics"], ["Delirium"])
        # The 5 minutes AFK don't count; "do not disturb" does. 20:00 -> 20:20 = 15 min played.
        self.assertEqual(st["level_active"]["3"], 15 * 60)

    def test_lines_that_look_like_a_death_or_a_level(self):
        tr, _ = play("fr")
        before = copy.deepcopy(tr.state)
        for msg in (": Votre personnage est mort 21 fois.",                                     # /deaths
                    ": Kolby (Niveau 30) vient de mourir à la 12e place du classement.",         # hardcore ladder
                    ": Vous ne pouvez pas parler dans le tchat 1 avant d'avoir atteint le niveau 10.",
                    "#Kolby: Akiléïne vient de mourir."):                                       # chat
            self.assertEqual(tr.feed(L("22:02:00", msg)), [])
        self.assertEqual(tr.state, before)

    def test_name_of_an_unknown_area(self):
        # The real line starts with display tags.
        for msg in (": <<set:M>><<set:S>><<set:MS>>Vous êtes à présent dans : Le Rivage du crépuscule.",
                    ": Vous êtes à présent dans : Le Rivage du crépuscule."):
            tr = Tracker("Kolby")
            tr.feed(gen("20:00:00", "SomethingNew", 70))
            self.assertEqual(tr.state["zone"]["name"], "SomethingNew")
            tr.feed(L("20:00:01", msg))
            self.assertEqual(tr.state["zone"]["name"], "Le Rivage du crépuscule")

    def test_french_mechanics_use_known_labels(self):
        for gid, pairs in {"poe1": {"Einhar, Maître des Bêtes": "Einhar, Beastmaster",
                                    "Sœur Cassia": "Sister Cassia", "La Prodige": "The Maven"},
                           "poe2": {"Voix étrange": "Strange Voice"}}.items():
            m = games.get(gid).mechanics
            for fr, en in pairs.items():
                self.assertEqual(m[fr], m[en])


if __name__ == "__main__":
    unittest.main()
