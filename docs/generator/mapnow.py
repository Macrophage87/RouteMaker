"""What the next map brings, said as done once that map is in service (review 2026-12-02, D6).

A rule that only a rebuilt map carries is said with "From the next map update" until the map built
for its release is the one riders ride on (common.MAP_RELEASE); from then on the page says it plainly.
New sentences use common.next_map(release, soon, now). The ones written before that helper are
listed here, each with the release that first said it (found by building the pages at every
release) and its plain wording; Southwest Florida's "once it opens" waits for the area itself
(common.SWFL_OPEN). tests/test_about_pages_build.py builds the pages with every map in service and
Florida open, and fails on any promise left.
"""

import common

SWFL = "swfl"
# page: [(release whose map carries it, or SWFL; old text; new text; how many times it occurs)]
RETIRED = {
    'acknowledgements': [
        (SWFL, 'Southwest Florida, once it opens: posted',
         'Southwest Florida: posted', 1),
        (SWFL, 'Southwest Florida,\nonce it opens: which trails',
         'Southwest Florida:\nwhich trails', 1),
        ('0.26.0', 'From the next map update, every Arlington\nstreet the index rates',
         'Every Arlington\nstreet the index rates', 1),
    ],
    'architecture': [
        ('0.23.0', 'Road Bike at the weekend, from the next map update; while it is down',
         'Road Bike at the weekend; while it is down', 1),
    ],
    'how-it-works': [
        ('0.17.0', '<p>From the next map update, every road in the region has also been rated again',
         '<p>Every road in the region has also been rated again', 1),
    ],
    'ride-types': [
        ('0.11.0', '"walk your bike here", and, from the same update,\nescalators',
         '"walk your bike here", and\nescalators', 1),
        ('0.13.0', 'From the next map update, an unnamed walkway that OpenStreetMap opens to bikes',
         'An unnamed walkway that OpenStreetMap opens to bikes', 1),
        ('0.24.0', '; from the next map update a plain, open gate not mapped',
         '; a plain, open gate not mapped', 1),
        ('0.23.0', 'From the next map update, at the weekend it rides Beach Drive',
         'At the weekend it rides Beach Drive', 1),
        ('0.24.0', 'From the next map update a plain, open gate\nnot mapped',
         'A plain, open gate\nnot mapped', 1),
        ('0.23.0', 'Road Bike does this on its own map from the next map update.',
         'Road Bike does this on its own map.', 1),
    ],
    'routing': [
        ('0.24.0', 'From the next map update, a plain gate costs nothing',
         'A plain gate costs nothing', 1),
        ('0.32.0', 'From the next map update, a left counts only where',
         'A left counts only where', 1),
        ('0.30.0', 'From the next map update, a short\ncrossing that is open',
         'A short\ncrossing that is open', 1),
        ('0.15.0', 'From the next map rebuild, a route uses such a road only',
         'A route uses such a road only', 1),
        ('0.30.3', '<p>From the next map update, the service roads of schools',
         '<p>The service roads of schools', 1),
        ('0.30.3', 'stay open. From the next map\nupdate, the streets of a gated community',
         'stay open. The\nstreets of a gated community', 1),
        ('0.26.0', 'as before. From the next map\nrebuild, the part of the Patuxent',
         'as before.\nThe part of the Patuxent', 1),
    ],
    'stress': [
        ('0.17.0', '<li>From the next map update, every road in the region has been rated again',
         '<li>Every road in the region has been rated again', 1),
        ('0.17.0', 'From the next map update this includes the\n',
         'This includes the\n', 1),
        ('0.15.3', 'and the bike lane, from the next map update. A protected',
         'and the bike lane. A protected', 1),
        ('0.15.3', 'and whether the road is urban, from the next map update. Urban means',
         'and whether the road is urban. Urban means', 1),
        ('0.24.0', 'keeps its 3; from the next map update, a two-lane road',
         'keeps its 3; a two-lane road', 1),
        ('0.26.0', 'day." From the next map update, every Arlington street',
         'day." Every Arlington street', 1),
        ('0.17.0', '<p>The results take effect from the next map update as <a',
         '<p>The results are in the map as <a', 1),
        ('0.26.0', 'From the next map update, many jobs nearby no longer',
         'Many jobs nearby no longer', 1),
        ('0.26.0', 'From\nthe next map update, step one has an exception',
         'Step\none has an exception', 1),
        ('0.26.0', '<p>From the next map update, an unnamed path or protected lane',
         '<p>An unnamed path or protected lane', 1),
        ('0.23.0', "own way. From the next map update, where the\n      road's own tags",
         "own way. Where the\n      road's own tags", 1),
        ('0.12.5', 'From the next map update, a public parking aisle',
         'A public parking aisle', 1),
        ('0.17.0', 'are LTS 1.5 across the region from the next map update: they',
         'are LTS 1.5 across the region: they', 1),
        ('0.30.3', 'From the next map update, a sidewalk open to bikes beside a',
         'A sidewalk open to bikes beside a', 1),
        ('0.30.3', 'government sites, from the next map update gated communities,',
         'government sites, gated communities,', 1),
        ('0.30.3', 'From the next map update, a sidewalk beside an LTS 4 road',
         'A sidewalk beside an LTS 4 road', 1),
        ('0.13.2', 'LTS 3. From the next map update, so does a plain footway',
         'LTS 3. So does a plain footway', 1),
        ('0.30.0', 'From the next map update, a crosswalk that carries a trail',
         'A crosswalk that carries a trail', 1),
        ('0.30.3', 'From the next map update, a footway of up to 33 ft',
         'A footway of up to 33 ft', 1),
        ('0.14.0', '<p>From the next map update, a short link of 500 ft',
         '<p>A short link of 500 ft', 1),
    ],
    'trails': [
        ('0.14.0', '\nUntil the next map update it reads "S2 or IMBA 2".</li>',
         '</li>', 1),
    ],
    'using': [
        ('0.27.1', '(Settings, Riding; from the next map rebuild) says',
         '(Settings, Riding) says', 1),
        ('0.26.0', 'From the next map rebuild, the\nroads within about a mile',
         'The\nroads within about a mile', 1),
        ('0.30.3', 'From the next map update,\ngated communities are shaded',
         'Gated\ncommunities are shaded', 1),
        ('0.27.0', 'shows too, from the next map rebuild; it does not change',
         'shows too; it does not change', 1),
    ],
}


def _live(when: str) -> bool:
    return common.SWFL_OPEN if when == SWFL else common.map_live(when)


def apply(name: str, html: str) -> str:
    for when, old, new, n in RETIRED.get(name, []):
        if not _live(when):
            continue
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
