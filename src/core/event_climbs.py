"""The climbs closed to bicycles except at events (frontend/src/climb-data/event-climbs.json,
kept by hand: docs/OPERATIONS.md, "Climbs open only at events"), for their card's elevation
profile alone.

The owner, 2027-01-02, of the Mount Washington Auto Road: "I'd put that HC climb on there, but mark
it as a seasonal closure with a message to the specific dates." The map draws it from the same file.
No router has a way up it, so its heights are kept in the file; and the hill seek and the climbs
search read only the Climbs layer's own file (`core.hillseek`), so neither ever offers it.
"""

from __future__ import annotations

import json
import logging
from functools import lru_cache

from . import hillseek

logger = logging.getLogger(__name__)

EVENT_CLIMBS_FILE = hillseek.CLIMBS_FILE.with_name("event-climbs.json")


@lru_cache(maxsize=1)
def load() -> dict[str, tuple[hillseek.Climb, list[float]]]:
    """By id, each climb and its heights every `routing.ELEVATION_INTERVAL_M`, foot to summit;
    none where the file cannot be read, so every other climb keeps its profile."""
    try:
        doc = json.loads(EVENT_CLIMBS_FILE.read_text(encoding="utf-8"))
        climbs = hillseek.parse(doc) or ()
        return {climb.id: (climb, doc["heights"][climb.id]) for climb in climbs}
    except (OSError, ValueError, KeyError):
        logger.warning("the event climbs file %s could not be read", EVENT_CLIMBS_FILE)
        return {}
