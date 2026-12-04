"""A proposed change as one picture to share or print (the advocacy toolkit, 2026-12-04: "map in
general", the proposal page). The connector's what_if draws it when asked (`picture`).

The map shows the change itself, thick green, each trip's calm route today dashed grey and the
trip through the change in blue, with each trip's start (a disc) and end (a ring) numbered;
under it a line a trip with its figures before and after, and the best-case caveat that goes
with every answer. Drawn with the route picture's canvas and base map (core.route_picture), in
memory for each ask: nothing is written or kept.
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


# Today's route is dashed, so it reads apart from the route with the change in greyscale or to a
# reader who cannot tell the two colours apart (the review, 2026-12-04).
DASH, GAP = 14.0, 9.0


def _dashed(c: Canvas, path: list[tuple[float, float]], radius: float, colour) -> None:
    on, left = True, DASH
    piece = [path[0]]
    for (x0, y0), (x1, y1) in zip(path, path[1:], strict=False):
        seg = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        done = 0.0
        while seg - done > left:
            done += left
            t = done / seg
            point = (x0 + (x1 - x0) * t, y0 + (y1 - y0) * t)
            if on:
                c.stroke([*piece, point], radius, colour)
            piece = [point]
            on, left = not on, (GAP if on else DASH)
        left -= seg - done
        piece.append((x1, y1))
    if on and len(piece) > 1:
        c.stroke(piece, radius, colour)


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
            _dashed(c, [px(p) for p in trip["today_line"]], 3.5, TODAY)
    for trip in trips:
        if len(trip.get("after_line") or []) > 1:
            c.stroke([px(p) for p in trip["after_line"]], 3.5, AFTER)
    path = [px(p) for p in change]
    if all(p == change[0] for p in change):
        # An intersection made calm: a ringed spot.
        c.disc(*path[0], 16, CHANGE[0])
        c.disc(*path[0], 12.5, CHANGE[1])
    else:
        c.stroke(path, 9, CHANGE[0])
        c.stroke(path, 6.5, CHANGE[1])
    for n, trip in enumerate(trips, 1):
        ends = trip.get("today_line") or trip.get("after_line") or []
        if not ends:
            continue
        # The start is a filled disc, the end a ring, both numbered with the trip.
        for k, p in enumerate((ends[0], ends[-1])):
            x, y = px(p)
            c.disc(x, y, 13, WHITE)
            c.disc(x, y, 11, INK)
            if k:
                c.disc(x, y, 8.5, WHITE)
            c.centred(x, y + 6, str(n), INK if k else WHITE)
    if places is not None:
        w = text_width(CREDIT, preview_glyphs_small)
        c.rect(PAD + map_w - w - 16, top + map_h - 28, PAD + map_w, top + map_h, WHITE)
        c.text(PAD + map_w - w - 8, top + map_h - 8, CREDIT, MUTED)

    # ---- Key ----
    y = top + map_h + 28
    x = PAD
    for colour, words in (
        (CHANGE, "The change"),
        (TODAY, "Calm route today (dashed)"),
        (AFTER, "Calm route with the change"),
        (None, "Trip start (disc) and end (ring)"),
    ):
        if colour is CHANGE:
            # The fill alone on white is too faint (about 2.3:1): outlined as on the map.
            c.rect(x - 1, y - 12, x + 27, y - 2, CHANGE[0])
            c.rect(x + 1, y - 10, x + 25, y - 4, CHANGE[1])
        elif colour is TODAY:
            for k in range(2):
                c.rect(x + k * 15, y - 10, x + k * 15 + 11, y - 4, TODAY)
        elif colour is not None:
            c.rect(x, y - 10, x + 26, y - 4, colour)
        x = c.text(x + 34 if colour is not None else x, y, words, INK) + 28

    # ---- A line a trip ----
    y = top + map_h + key_h + 16
    c.rect(PAD, y - 12, WIDTH - PAD, y - 11, RULE)
    for n, trip in enumerate(trips, 1):
        y += TRIP_ROW_H
        c.text(PAD, y - 18, f"{n}. {trip.get('label') or ''}"[:90], INK)
        c.text(PAD + 24, y + 2, str(trip.get("words") or "")[:140], MUTED)
    y += 34
    for line in caveat:
        c.text(PAD, y, line, MUTED)
        y += 24
    return c.png()
