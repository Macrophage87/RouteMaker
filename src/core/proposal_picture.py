"""A proposed change as one picture to share or print (the advocacy toolkit, 2026-12-04: "map in
general", the proposal page). The connector's what_if draws it when asked (`picture`).

The map shows the change itself, thick green, each trip's calm route today in grey and the trip
through the change in blue, with each trip's start and end numbered; under it a line a trip with
its figures before and after, and the best-case caveat that goes with every answer. Drawn with
the route picture's canvas and base map (core.route_picture), in memory for each ask: nothing
is written or kept.
"""

from __future__ import annotations

from . import preview_basemap, preview_glyphs_small
from .route_picture import (
    BACKGROUND,
    CREDIT,
    INK,
    MAP_BACKGROUND,
    MUTED,
    PAD,
    RULE,
    WHITE,
    WIDTH,
    Canvas,
)
from .share_preview import text_width

MAP_MIN_H, MAP_MAX_H = 420, 700
CHANGE = ((20, 83, 45), (34, 197, 94))  # outline, fill: the change
TODAY = (120, 116, 108)
AFTER = (37, 99, 235)
TRIP_ROW_H = 46
# Characters per line of the caveat at the picture's width (our default).
WRAP = 120


def _wrapped(words: str, width: int = WRAP) -> list[str]:
    lines, line = [], ""
    for word in words.split():
        if line and len(line) + 1 + len(word) > width:
            lines.append(line)
            line = word
        else:
            line = f"{line} {word}".strip()
    return [*lines, line] if line else lines


def draw(proposal: dict) -> bytes | None:
    """The picture: `proposal` is {title, change_line, trips: [{today_line, after_line,
    words}], caveat}; lines are [lon, lat] points. None where there is nothing to draw."""
    change = proposal.get("change_line") or []
    trips = proposal.get("trips") or []
    lines = [change] + [t.get("today_line") or [] for t in trips]
    lines += [t.get("after_line") or [] for t in trips]
    every = [p for line in lines for p in line]
    if len(change) < 2 or not every:
        return None
    world = [preview_basemap.world_xy(p[0], p[1]) for p in every]
    xs, ys = [p[0] for p in world], [p[1] for p in world]
    span_x, span_y = max(xs) - min(xs) or 1e-9, max(ys) - min(ys) or 1e-9
    map_w = WIDTH - 2 * PAD
    inner = map_w - 2 * PAD
    map_h = round(min(MAP_MAX_H, max(MAP_MIN_H, inner * span_y / span_x + 2 * PAD)))
    scale = min(inner / span_x, (map_h - 2 * PAD) / span_y, 256 * 2**17)
    centre = ((max(xs) + min(xs)) / 2, (max(ys) + min(ys)) / 2)

    caveat = _wrapped(str(proposal.get("caveat") or ""))
    head_h, key_h = 96, 40
    rows_h = TRIP_ROW_H * len(trips) + 20
    foot_h = 24 * len(caveat) + 50
    c = Canvas(WIDTH, head_h + map_h + key_h + rows_h + foot_h, BACKGROUND)

    c.text(PAD, 56, str(proposal.get("title") or "What if this were built")[:60], INK, small=False)
    c.text(PAD, 86, str(proposal.get("subtitle") or "")[:110], MUTED)

    top = head_h

    def px(p):
        x, y = preview_basemap.world_xy(p[0], p[1])
        return (
            PAD + map_w / 2 + (x - centre[0]) * scale,
            top + map_h / 2 + (y - centre[1]) * scale,
        )

    tile = Canvas(map_w, map_h, MAP_BACKGROUND)
    places = preview_basemap.paint(tile.px, map_w, map_h, centre, scale)
    for y in range(map_h):
        i, j = y * map_w * 3, ((top + y) * WIDTH + PAD) * 3
        c.px[j : j + map_w * 3] = tile.px[i : i + map_w * 3]
    for trip in trips:
        if len(trip.get("today_line") or []) > 1:
            c.stroke([px(p) for p in trip["today_line"]], 3.5, TODAY)
    for trip in trips:
        if len(trip.get("after_line") or []) > 1:
            c.stroke([px(p) for p in trip["after_line"]], 3.5, AFTER)
    path = [px(p) for p in change]
    c.stroke(path, 9, CHANGE[0])
    c.stroke(path, 6.5, CHANGE[1])
    for n, trip in enumerate(trips, 1):
        ends = trip.get("today_line") or trip.get("after_line") or []
        for p in (ends[:1] + ends[-1:]) if ends else []:
            x, y = px(p)
            c.disc(x, y, 13, WHITE)
            c.disc(x, y, 11, INK)
            c.centred(x, y + 6, str(n), WHITE)
    if places is not None:
        w = text_width(CREDIT, preview_glyphs_small)
        c.rect(PAD + map_w - w - 16, top + map_h - 28, PAD + map_w, top + map_h, WHITE)
        c.text(PAD + map_w - w - 8, top + map_h - 8, CREDIT, MUTED)

    # ---- Key ----
    y = top + map_h + 28
    x = PAD
    for colour, words in (
        (CHANGE[1], "The change"),
        (TODAY, "Calm route today"),
        (AFTER, "Calm route with the change"),
    ):
        c.rect(x, y - 10, x + 26, y - 4, colour)
        x = c.text(x + 34, y, words, INK) + 28

    # ---- A line a trip ----
    y = top + map_h + key_h + 16
    c.rect(PAD, y - 12, WIDTH - PAD, y - 11, RULE)
    for n, trip in enumerate(trips, 1):
        y += TRIP_ROW_H
        c.text(PAD, y - 18, f"{n}. {trip.get('label') or ''}"[:90], INK)
        c.text(PAD + 24, y + 2, str(trip.get("words") or "")[:110], MUTED)
    y += 34
    for line in caveat:
        c.text(PAD, y, line, MUTED)
        y += 24
    return c.png()
