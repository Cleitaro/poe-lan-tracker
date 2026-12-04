"""Regenerate zones.json from exile-leveling's areas.json.

Source: https://github.com/HeartofPhos/exile-leveling (common/data/json/areas.json)

Usage:
    python tools/build_zones.py path/to/areas.json
"""
import json
import sys
from pathlib import Path

SKIP_SUBSTR = ("Labyrinth", "ffa", "Sanctum")


def main(src: str) -> None:
    areas = json.loads(Path(src).read_text(encoding="utf-8"))
    acts: dict[int, list] = {}
    extra = {}
    for a in areas.values():
        entry = {
            "id": a["id"],
            "name": a["name"],
            "act": a["act"],
            "level": a["level"],
            "waypoint": bool(a["has_waypoint"]),
            "town": bool(a["is_town_area"]),
        }
        if a["act"] <= 10 and not any(s in a["id"] for s in SKIP_SUBSTR):
            acts.setdefault(a["act"], []).append(entry)
        else:
            extra[a["id"]] = entry
    out = {"acts": [], "extra": extra}
    for act in sorted(acts):
        zones = sorted(acts[act], key=lambda z: (not z["town"], z["level"], z["id"]))
        out["acts"].append({"act": act, "zones": zones})
    dst = Path(__file__).resolve().parent.parent / "zones.json"
    dst.write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"wrote {dst} ({sum(len(a['zones']) for a in out['acts'])} campaign zones)")


if __name__ == "__main__":
    main(sys.argv[1])
