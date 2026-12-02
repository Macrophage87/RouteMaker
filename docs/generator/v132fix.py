"""v0.13.2: the last of Plan and the route panel in Spanish (#603), street-end cut-through footways (#610) and the
iPhone Home Screen app's location steps (#611). Applied to the built page after v131fix and before v140fix."""
import common

FIXES = {
    "using": [
        # v0.13.2 (#603): Plan's panel, the route panel, charts, Suggest and My routes are in Spanish too.
        ("""Go, Ride, Roam, Settings, the place search and most of Plan (its ride settings, route
file, Layers, Save &amp; load, road info and the map's buttons) are in Spanish. Ride type names and descriptions,
Plan's own panel, the route's summary (the elevation chart, stress figures and the directions' controls), parts of
saved routes and these guides are still in English.""",
         """Go, Ride, Roam, Settings, the place search, Plan and the route's summary (the elevation chart and
its key, stress figures, junction lists and the directions' controls), Suggest, My routes and shared links are in
Spanish. Ride type names and descriptions and these guides are still in English.""", 1),
        # v0.13.2 (#611): the Home Screen app's location steps.
        ("""RouteMaker as the destination.</li>""",
         """RouteMaker as the destination.</li>
<li><strong>Location in an iPhone Home Screen app:</strong> an app added to the Home Screen has its own location
permission, which the iPhone can refuse without asking. Go, Plan, Roam and the ride then say "Your location is blocked
for this Home Screen app. Check Location in iPhone Settings, or search for a place.", with a <strong>How to turn
location on</strong> fold: four steps in the Settings app, then "Still blocked?": delete the app's icon, open the
site in Safari and add it to the Home Screen again.</li>""", 1),
    ],
    "stress": [
        # v0.13.2 (#610): street-end cut-through footways, from the next map update.
        ("""short footway between them counts as LTS 3.""",
         """short footway between them counts as LTS 3. From the next map update, so does a plain footway (paved or of
unknown surface, with no bike tag and no hiking marks) of up to 500 ft [150 m] from a street's dead end to a sidewalk,
crosswalk, street or bike path, such as the path from the end of Flack Street to the Glenmont Metro; dirt paths and
hiking trails are left out.""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if not common.V132:
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
