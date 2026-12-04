"""Local demo: hub + 5 simulated players on this machine.

    python demo.py            then open http://localhost:8765
    python demo.py --poe2     the same night in Path of Exile 2
    python demo.py --online   online mode: everything needs the room key (the join link is printed)
"""
import importlib.util
import json
import subprocess
import sys
import time
from pathlib import Path

import access

BASE = Path(__file__).resolve().parent
SIM = BASE / "sim"
PY = sys.executable

# name, class, start zone index (or "endgame"), rng seed, party group
# Kolby and Mira are partied, and each one's level-ups also land in the other's log
# (worst case for character detection: the hub sorts out who is who).
PARTY_LOG = {"Kolby": "mira", "Mira": "kolby"}
PLAYERS = [
    ("Kolby", "Witch", 24, 1, "duo"),
    ("Mira", "Ranger", 24, 1, "duo"),
    ("Thorne", "Juggernaut", "endgame", 7, None),
    ("Sable", "Assassin", "endgame", 3, None),
    ("Oren", "Templar", 0, 5, None),
]
POE2_CLASSES = {"Kolby": "Witch", "Mira": "Ranger", "Thorne": "Warrior", "Sable": "Monk", "Oren": "Sorceress"}


def main() -> None:
    game = "poe2" if "--poe2" in sys.argv[1:] else "poe1"
    online = "--online" in sys.argv[1:]
    if importlib.util.find_spec("aiohttp") is None:
        sys.exit(f"Missing library. Run first:\n  {Path(PY).name} -m pip install -r requirements.txt")
    SIM.mkdir(exist_ok=True)
    for f in SIM.glob("*.txt"):
        f.unlink()
    demo_state = SIM / "demo_state.json"      # never touches the real hub_state.json
    demo_state.unlink(missing_ok=True)
    key = access.new_key() if online else None
    demo_state.write_text(json.dumps({"settings": {"game": game}, **({"key": key} if key else {})}),
                          encoding="utf-8")
    hub = [PY, str(BASE / "hub.py"), "--no-beacon", "--state", str(demo_state)]
    procs = [subprocess.Popen(hub + (["--online"] if online else []))]
    time.sleep(1.5)
    for name, *_ in PLAYERS:
        (SIM / f"{name.lower()}.txt").touch()
    for name, cls, start, rng, group in PLAYERS:
        log = SIM / f"{name.lower()}.txt"
        if game == "poe2":
            cls = POE2_CLASSES[name]
        sim = [PY, str(BASE / "simulator.py"), "--out", str(log), "--name", name, "--cls", cls,
               "--speed", "15", "--rng", str(rng), "--game", game]
        sim += ["--endgame"] if start == "endgame" else ["--start-zone", str(start)]
        if name == "Oren":   # joins late and takes an AFK break: per-player clocks stay fair
            sim += ["--delay", "20", "--afk-after", "4", "--afk-sec", "450"]
        if group:
            sim += ["--group", group]
        if name in PARTY_LOG:
            sim += ["--party-log", str(SIM / f"{PARTY_LOG[name]}.txt")]
        procs.append(subprocess.Popen(sim))
    time.sleep(1.5)   # let the endgame sims back-fill their campaign first
    for name, *_ in PLAYERS:
        log = SIM / f"{name.lower()}.txt"
        procs.append(subprocess.Popen([PY, str(BASE / "agent.py"), "--player", name,
                                       "--log", str(log), "--hub", access.join_link("http://127.0.0.1:8765", key),
                                       "--no-save",
                                       "--game", game]))
    print(f"\nDemo running — open {access.join_link('http://localhost:8765', key)}  (Ctrl+C to stop)\n")
    try:
        while True:
            time.sleep(1)
    except KeyboardInterrupt:
        pass
    finally:
        for p in procs:
            p.terminate()


if __name__ == "__main__":
    main()
