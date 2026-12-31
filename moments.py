"""What deserves attention: event highlights, "first to Act N", partied players reaching
an act together, full-screen TV takeovers ("moments") and the world map's banners ("notices").

Decided once, on the hub, so every screen shows the same thing.
"""
from __future__ import annotations

import time

import games

MERGE_WINDOW = 90       # s: partied players reaching the same act within this = one event
MAX_MOMENT_AGE = 120    # s: events older than this (sent late after a reconnect) get no takeover


class RaceRules:
    def __init__(self, saved: dict | None = None):
        saved = saved or {}
        self.firsts: dict[str, dict] = saved.get("firsts", {})   # act entered -> {players, ts, moment}
        self.finishers: list[str] = saved.get("finishers", [])  # campaign finish order
        self.next_event = saved.get("next_event", 1)
        self.next_moment = saved.get("next_moment", 1)

    def to_json(self) -> dict:
        return {"firsts": self.firsts, "finishers": self.finishers,
                "next_event": self.next_event, "next_moment": self.next_moment}

    def reset(self) -> None:
        self.firsts, self.finishers = {}, []

    # ------------------------------------------------------------------ helpers
    def _moment(self, kind: str, ev: dict, players: list[str], title: str, **extra) -> dict:
        m = {"id": self.next_moment, "kind": kind, "ts": ev["ts"], "players": players,
             "title": title, **extra}
        self.next_moment += 1
        return m

    # ------------------------------------------------------------------ main
    def process(self, ev: dict, name: str, rec: dict, events: list[dict], settings: dict,
                now: float | None = None, partners: set[str] | None = None,
                reached_before: dict[str, str] | None = None,
                personal: dict | None = None,
                game: games.Game | None = None) -> tuple[dict | None, dict | None, list[dict]]:
        """Classify one event from `name`'s agent.

        partners        players seen in the same instance as `name` in the last minutes
                        (default: rec["together"])
        reached_before  act -> another player who already reached it this race (from the
                        players' act times: covers acts reached while no event was sent)
        personal        per-player clock mode, for an act event: {"own": this player's own
                        time, "best": (name, time) best own time of the others, or None}.
                        Then "first to Act N" becomes "fastest to Act N": a takeover each
                        time someone sets a new best own time (fair for late joiners).

        Returns (new_event, replaced_event, moments):
          new_event       the event to append to the feed (None when merged into another)
          replaced_event  an existing feed event that changed (merged), to re-send
          moments         takeovers to show (a moment with an id seen before is an update)

        An event with "notice": True also gets a banner on the world map. That doesn't depend
        on the takeover switches: every death and finished act has one.
        """
        now = now or time.time()
        game = game or games.get(None)
        tk = settings["takeover"]
        fresh = now - ev.get("ts", now) <= MAX_MOMENT_AGE
        ev.update(player=name, players=[name], highlight=False)
        st = rec.get("state") or {}
        moments: list[dict] = []
        kind = ev.get("kind")
        if fresh and settings["map"]["notices"] and (
                kind in ("death", "boss")
                or kind == "act" and int(ev.get("act", 0)) > 1
                or kind == "level" and int(ev.get("level", 0)) in tk["levels"]):
            ev["notice"] = True

        if kind == "act":
            act = int(ev.get("act", 0))          # the act just ENTERED
            key = str(act)
            done = ev.get("done") or act - 1     # the act just FINISHED (splits use this)
            ev["done"] = done
            label = game.label(done)             # "Act 4", "Interludes"
            upper = label.upper() if label.startswith("Act") else f"THE {label.upper()}"
            label = label if label.startswith("Act") else f"the {label}"
            ev["done_label"] = label
            if act == 1:                         # a character's first steps: nothing to celebrate yet
                ev["id"] = self.next_event
                self.next_event += 1
                return ev, None, moments
            # Partied player reaching the same act a moment ago: one shared event.
            partners = set(partners if partners is not None else rec.get("together") or [])
            if act < game.end and partners:
                for other in reversed(events):
                    if now - other.get("ts", 0) > MERGE_WINDOW:
                        break
                    if (other.get("kind") == "act" and other.get("act") == act
                            and partners & set(other.get("players", [])) and name not in other["players"]):
                        other["players"].append(name)
                        other["text"] = f"finished {label} together"
                        first = self.firsts.get(key)
                        if first and set(first["players"]) & partners:
                            first["players"].append(name)
                            if first.get("moment") and fresh and tk["act_first"]:
                                moments.append({**first["moment"], "players": list(first["players"])})
                        return None, other, moments
            if act < game.end and personal is not None:
                own, best = personal.get("own"), personal.get("best")
                if own is not None and (best is None or own < best[1]):
                    beat = best is not None
                    ev.update(fastest=True, record=beat, highlight=True, t=own,
                              text=f"set the fastest time on {label}" if beat else f"set the first time on {label}")
                    if beat:
                        ev.update(prev=best[0], prev_t=best[1])
                    if fresh and tk["act_first"]:
                        moments.append(self._moment(
                            "act_fastest", ev, [name], f"{'NEW ' if beat else ''}FASTEST TO FINISH {upper}",
                            act=done, t=own, prev=best[0] if beat else None,
                            prev_t=best[1] if beat else None, target=(st.get("zone") or {}).get("name")))
            elif act < game.end:
                earlier = (reached_before or {}).get(key)
                if key not in self.firsts and earlier and earlier not in partners:
                    self.firsts[key] = {"players": [earlier], "ts": ev["ts"]}   # no takeover
                if key not in self.firsts:
                    ev.update(first=True, highlight=True, text=f"finished {label} first")
                    first = {"players": [name], "ts": ev["ts"]}
                    self.firsts[key] = first
                    if fresh and tk["act_first"]:
                        m = self._moment("act_first", ev, [name], f"FIRST TO FINISH {upper}", act=done,
                                         target=(st.get("zone") or {}).get("name"))
                        first["moment"] = {k: v for k, v in m.items() if k != "players"}
                        moments.append(m)
            else:  # the endgame: campaign finished
                if name not in self.finishers:
                    self.finishers.append(name)
                place = self.finishers.index(name) + 1
                if personal is not None and personal.get("own") is not None:
                    # per-player clocks: place by campaign time, not by arrival
                    place = 1 + sum(1 for t in personal.get("others", []) if t < personal["own"])
                    ev["t"] = personal["own"]
                ev.update(place=place, highlight=True, text="finished the campaign")
                if fresh and tk["campaign_done"]:
                    moments.append(self._moment("campaign_done", ev, [name], "CAMPAIGN FINISHED",
                                                place=place, t=ev.get("t")))

        elif kind == "level":
            lvl = int(ev.get("level", 0))
            if lvl in tk["levels"]:
                ev["highlight"] = True
                if fresh and tk["levels_on"]:
                    moments.append(self._moment("level", ev, [name], f"LEVEL {lvl}", level=lvl,
                                                target=st.get("class")))

        elif kind == "death":
            ev["highlight"] = True
            run, tier = ev.get("run"), ev.get("tier") or 0
            if fresh:
                if run == "boss" and tk["boss_death"]:
                    moments.append(self._moment("boss_death", ev, [name], "DEATH IN A BOSS FIGHT",
                                                target=ev.get("boss"), run_deaths=ev.get("run_deaths")))
                elif run == "map" and tk["map_death"] and tier >= tk["map_death_tier"]:
                    moments.append(self._moment("map_death", ev, [name], f"DEATH IN A T{tier} MAP",
                                                target=ev.get("zone"), tier=tier))
                elif tk["every_death"]:
                    moments.append(self._moment("death", ev, [name], "DEATH", target=ev.get("zone")))

        elif kind == "boss":
            ev["highlight"] = True
            if fresh and tk["boss_start"]:
                moments.append(self._moment("boss_start", ev, [name], "BOSS FIGHT",
                                            target=ev.get("boss"), attempt=ev.get("attempt")))

        ev["id"] = self.next_event
        self.next_event += 1
        return ev, None, moments
