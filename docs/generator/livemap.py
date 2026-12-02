"""v0.12.4: beta's map was rebuilt on 2026-10-26 (build 20261025T224412Z) from 9b4f94cb, the #502 merge,
which holds every map change these pages name (#252 to #502, the #450 median U-turns included). So "from the
next map update" is dropped everywhere (git merge-base --is-ancestor). Climb names and colors come from the
committed climb list, not the map build, so they wait on that list's rebuild."""
import common

FIXES = {
    "acknowledgements": [
        ("trip history (from the next map update), for", "trip history, for"),  # #352
    ],
    "how-it-works": [
        ("RouteMaker's own formula. From the next map update, DDOT's 2020 rating gives way",
         "RouteMaker's own formula. DDOT's 2020 rating gives way"),  # #352
    ],
    "ride-types": [
        ("<li>From the next map update, routes walk into Metro and MARC stations:",
         "<li>Routes walk into Metro and MARC stations:"),  # #293
    ],
    "routing": [
        (" cobblestones and rails (from the next map update), repeated", " cobblestones and rails, repeated"),  # #252
        ("<strong>Cobblestones and rails in the road</strong>, from the next map update, such as",
         "<strong>Cobblestones and rails in the road</strong>, such as"),
        (". From\nthe next map update, the traffic signal lists of the District,",
         ".\nThe traffic signal lists of the District,"),  # #242, #262
        ("<p>From the next map update, a route no longer U-turns round the end of a median. Where",
         "<p>A route no longer U-turns round the end of a median. Where"),  # #450
        ("close the same way, and from the next map\nupdate so do an airport's airfield roads;",
         "close the same way, and so\ndo an airport's airfield roads;"),  # #383
        ("you walk in. From the next map\nupdate, the Washington Monument's plaza,",
         "you walk in.\nThe Washington Monument's plaza,"),  # #502
    ],
    "stress": [
        ("RouteMaker's own formula. From the next map update, Montgomery County's level 5 is\n"
         "    read as LTS 4.5, and a road Maryland rates 5 (bicycles prohibited) is closed to bikes;\n"
         "    until then both are Avoid. The page",
         "RouteMaker's own formula. Montgomery County's level 5 is\n"
         "    read as LTS 4.5, and a road Maryland rates 5 (bicycles prohibited) is closed to bikes. The page"),  # 09914d17, #218
        ("the District's newer bike lanes, so from the next map update, where a bike lane or path is",
         "the District's newer bike lanes, so where a bike lane or path is"),  # #352
        ("LTS 4.5 (very high stress, but allowed), from the next map update; Avoid until then",
         "LTS 4.5 (very high stress, but allowed)"),
        ("Closed to bikes: not drawn or routed, from the next map update; Avoid until then",
         "Closed to bikes: not drawn or routed"),
        ("which RouteMaker reads as\n      4.5 from the next map update.", "which RouteMaker reads as\n      4.5."),
        ("usable for routing. From the next map update they are drawn on the map too.",
         "usable for routing, and drawn on the map."),  # #226
        ("<p>Sidewalks are the exception, from the next map update. A sidewalk", "<p>Sidewalks are the exception. A sidewalk"),  # #294
        ("H Street NE). From the next map update, routes price these roads", "H Street NE). Routes price these roads"),  # #252
        ("Gravel and Mountain Goat ride the ones with no rating, and from the next map\n"
         "    update the green (level 1) ones too.",
         "Gravel and Mountain Goat ride the ones with no rating\n"
         "    and the green (level 1) ones."),  # 1cdde21d, 1cf02bef
        ("are named at zoom 10 and 11 as the long trails are, from the next map update\n    (closer in,",
         "are named at zoom 10 and 11 as the long trails are\n    (closer in,"),  # #383
        ("closed. From the next map update, the walks on the Washington Monument grounds and in",
         "closed. The walks on the Washington Monument grounds and in"),  # #502
        ("    From the next map update, airports are closed too, as working sites:",
         "    Airports are closed too, as working sites:"),  # #383
        ("are usually closed, but from the next map update a short\n    one,", "are usually closed, but a short\n    one,"),  # #413
    ],
    "trails": [
        ("zoom 12 (zoom 10 from the next map update), and from zoom 15", "zoom 10, and from zoom 15"),  # #352
        ("<p>From the next map update, each climb is named from OpenStreetMap",
         "<p>Once the climb list is next rebuilt, each climb is named from OpenStreetMap"),  # #256: climbs.json
        (" when the map is built: by its\nroads", ": by its\nroads"),
        ("<p>Some of this comes with the next map update. Until then, Green trails stay closed to Gravel and\n"
         "Mountain Goat, the trail panel shows only paved or unpaved, every climb draws in the road color, and\n"
         "climbs have no names.</p>",
         "<p>Some of this waits for the climb list to be rebuilt. Until then, every climb draws in the road\n"
         "color and climbs have no names.</p>"),
    ],
    "using": [
        ("junction markers and, from the next map update, the route's hazard marks.",
         "junction markers and the route's hazard marks."),  # #252
        ("drawn above its main roads. From the next map update the\n"
         "busiest bike corridors and long calm streets show there too, the long trails are named from zoom 10,\n"
         "and the well-known corridors at zoom 10 and 11.",
         "drawn above its main roads. The\n"
         "busiest bike corridors and long calm streets show there too, the long trails are named from zoom 10,\n"
         "and the well-known corridors at zoom 10 and 11."),  # #352, #383
        ("until then.\nFrom the next map update the network also joins up.", "until then.\nThe network also joins up."),  # #413
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V124:
        return html
    for old, new in FIXES.get(name, []):
        assert html.count(old) == 1, (name, old[:60])
        html = html.replace(old, new)
    return html
