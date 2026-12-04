"""Path of Exile 1 zone lookup (kept for older callers). See games.py for both games."""
from __future__ import annotations

import games

_GAME = games.get("poe1")
ZONES = _GAME.zones
EXTRA = _GAME.extra
ENDGAME = _GAME.endgame
_base_dir = games.base_dir


def campaign_layout() -> list[dict]:
    return _GAME.layout


def lookup(area_id: str, fallback_name: str | None = None) -> dict:
    return _GAME.lookup(area_id, fallback_name)
