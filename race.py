"""Race summary computed on the hub so the TV, desktop and phone all agree:
lane positions and ranking, gap to the fastest at each act and level, tonight's records.

The number of acts comes from the game (games.py): PoE 1 has 10 acts and the endgame is
"act 11"; PoE 2 has 6 (plus the Interludes in Early Access) and the endgame is `game.end`.
"""
from __future__ import annotations

import games

# Act splits = the time each act was FINISHED (speedrun convention): Act N is finished when
# the player enters a later act (normally N+1), the last act when they reach the endgame.
# So split "1" reads the entry time of act "2", ... the last split = campaign time.
LEVELS = [70, 75, 80, 85, 88, 90, 92, 94, 96, 98, 100]


def update_furthest(rec: dict, game: games.Game | None = None) -> None:
    """Remember the furthest campaign zone reached, so a trip back to town doesn't move
    the player's marker backwards. Stored on the hub's player record."""
    st = rec.get("state") or {}
    z = st.get("zone") or {}
    if not st.get("act_reached"):
        rec["furthest"] = None                # new character
    game = game or games.get((st or {}).get("game"))
    act, idx = z.get("act", 0), z.get("index", -1)
    if not (1 <= act <= game.acts) or idx is None or idx < 0 or z.get("kind") not in ("campaign", "town"):
        return
    f = rec.get("furthest")
    if not f or act > f["act"] or (act == f["act"] and idx > f["index"]):
        rec["furthest"] = {"act": act, "index": idx}


def _progress(rec: dict, zone_counts: dict[int, int], act_reached: dict, game: games.Game) -> float:
    """0..1 along the lane. Each act is one segment, plus END; the END cell's centre = finished."""
    segments = game.end
    if act_reached.get(str(game.end)):
        return (segments - 0.5) / segments
    f = rec.get("furthest")
    reached = [int(a) for a in act_reached if int(a) < game.end]
    if reached and (not f or max(reached) > f["act"]):
        f = {"act": max(reached), "index": 0}      # an act with no zone data yet (new PoE 2 act)
    if not f:
        return 0.0
    n = max(1, zone_counts.get(f["act"], 1))
    return (f["act"] - 1 + (min(f["index"], n - 1) + 0.5) / n) / segments


def personal_time(st: dict, field: str, key, pause_away: bool) -> float | None:
    """A player's own time (s) at an act or level: active play time with "pause when away",
    else wall time since their character entered the Twilight Strand. None if unknown."""
    if pause_away:
        v = (st.get("act_active" if field == "act_reached" else "level_active") or {}).get(str(key))
        return float(v) if v is not None else None
    ts = (st.get(field) or {}).get(str(key))
    start = (st.get("clock") or {}).get("start")
    return ts - start if ts and start else None


def _finished(reached: dict, k: int) -> str | None:
    """Key of the act entry that finished act k: k+1, or the next act reached after it
    (a player can skip a segment, e.g. the PoE 2 Interludes)."""
    later = sorted((int(a) for a in reached if int(a) > k), key=lambda a: reached[str(a)])
    return str(later[0]) if later else None


def _columns(players: dict, field: str, keys: list[int], start: float | None,
             since: float | None = None, clock: dict | None = None, shift: int = 0) -> dict:
    """{name: {key: {t, gap}}}; gap = behind the fastest (0 = fastest).

    shared clock:   t = seconds from race start; fastest = reached first.
    personal clock: t = the player's own time; fastest = shortest own time.
    shift=1 (acts): column k = when act k was finished (the next act was entered).
    """
    personal = (clock or {}).get("mode") == "personal"
    pause = (clock or {}).get("pause_away", True)
    values: dict[str, dict[int, float]] = {}
    for name, rec in players.items():
        st = rec.get("state") or {}
        reached = _since(st.get(field), since)
        row = {}
        for k in keys:
            key = _finished(reached, k) if shift else str(k)
            ts = reached.get(key) if key else None
            if not ts:
                continue
            v = personal_time(st, field, key, pause) if personal else ts
            if v is not None:
                row[k] = v
        values[name] = row
    best: dict[int, float] = {}
    for row in values.values():
        for k, v in row.items():
            if k not in best or v < best[k]:
                best[k] = v
    out = {}
    for name, row in values.items():
        out[name] = {str(k): {"t": round(v) if personal else (round(v - start) if start else None),
                              "gap": round(v - best[k])} for k, v in row.items()}
    return out


def _since(reached: dict | None, since: float | None) -> dict:
    """Drop act/level times from before the current race (reset or manual start)."""
    reached = reached or {}
    return {k: v for k, v in reached.items() if not since or v >= since - 5}


def _record(rid: str, label: str, values: dict[str, float], pick, fmt: str) -> dict | None:
    if not values:
        return None
    target = pick(values.values())
    names = [n for n, v in values.items() if v == target]
    return {"id": rid, "label": label, "players": names[:2], "value": target, "format": fmt}


def summary(players: dict, start: float | None, zone_counts: dict[int, int] | None = None,
            since: float | None = None, clock: dict | None = None, game: games.Game | None = None) -> dict:
    game = game or games.get(None)
    zone_counts = zone_counts if zone_counts is not None else game.zone_counts()
    personal = (clock or {}).get("mode") == "personal"
    last, end = str(game.acts), str(game.end)
    acts = _columns(players, "act_reached", list(range(1, game.acts + 1)), start, since, clock, shift=1)
    levels = _columns(players, "level_reached", LEVELS, start, since, clock)

    lanes = []
    for name, rec in players.items():
        st = rec.get("state") or {}
        reached = _since(st.get("act_reached"), since)
        done_ts = reached.get(end)
        last_act = max([int(a) for a in reached if int(a) < game.end], default=0)
        finished = last_act - 1            # last act completed (in Act 7 = Act 6 done)
        if done_ts and last in acts[name]:
            pace = {"campaign": acts[name][last]["t"], "gap": acts[name][last]["gap"]}
        elif finished >= 1 and str(finished) in acts[name]:
            pace = {"act": finished, "gap": acts[name][str(finished)]["gap"]}
        else:
            pace = None
        own = acts[name]
        if personal:   # rank on own times: fastest campaign first, then furthest, then quickest there
            key = (0 if done_ts else 1,
                   own.get(last, {}).get("t", float("inf")) if done_ts else -_progress(rec, zone_counts, reached, game),
                   0 if done_ts else own.get(str(finished), {}).get("t", float("inf")))
        else:
            key = (0 if done_ts else 1,
                   done_ts or -_progress(rec, zone_counts, reached, game),
                   reached.get(str(last_act), float("inf")) if not done_ts else 0)
        lanes.append({
            "name": name,
            "progress": round(_progress(rec, zone_counts, reached, game), 4),
            "done": bool(done_ts),
            "pace": pace,
            "_key": key,
        })
    lanes.sort(key=lambda l: l.pop("_key"))
    for i, lane in enumerate(lanes):
        lane["rank"] = i + 1

    # Tonight's records (ties: up to two names)
    finish = {n: r[last]["t"] for n, r in acts.items() if last in r and r[last]["t"] is not None}
    maps = {n: (r.get("state") or {}).get("endgame", {}).get("runs_total", 0) for n, r in players.items()}
    maps = {n: v for n, v in maps.items() if v}
    deaths = {n: (r.get("state") or {}).get("deaths", 0) for n, r in players.items()
              if (r.get("state") or {}).get("character")}
    avg = {}
    for n, r in players.items():
        eg = (r.get("state") or {}).get("endgame") or {}
        if eg.get("runs_total", 0) >= 3:
            avg[n] = round(eg["map_time"] / eg["runs_total"])
    records = [rec for rec in (
        _record("fastest_campaign" if personal else "first_endgame",
                "FASTEST CAMPAIGN" if personal else "FIRST TO ENDGAME", finish, min, "duration"),
        _record("most_maps", "MOST MAPS", maps, max, "count"),
        _record("fewest_deaths", "FEWEST DEATHS", deaths, min, "count"),
        _record("most_deaths", "MOST DEATHS", {n: d for n, d in deaths.items() if d}, max, "count"),
        _record("fastest_maps", "FASTEST AVG MAP", avg, min, "duration"),
    ) if rec]

    return {"lanes": lanes, "acts": acts, "levels": levels, "level_cols": LEVELS, "records": records,
            "clock": {"mode": "personal" if personal else "shared",
                      "pause_away": (clock or {}).get("pause_away", True)}}
