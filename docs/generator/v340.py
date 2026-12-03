"""v0.34.0: what riders see change in this release.

Go with no signal (#1517): with a map for no signal downloaded, Go plans a new route on the phone when the
planner cannot be reached, shown as an Offline route, and plans it again on the server once there is a signal.
Saved places and search with no signal: Home, Work and favorites kept on the phone while signed in, and each map for
no signal carries its named places, so Go's search finds them offline.
"""

import common

FIXES = {
    "using": [
        ("""With no signal, a ride finds its way back to the route
anywhere in a downloaded area. Each updates when the map does.""",
         """With no signal, a ride finds its way back to the route
anywhere in a downloaded area, and Go plans a new route there too, shown as an <strong>Offline route</strong>: planned
on the phone, it does not know closures or traffic lights (our phone router prices only each stretch's stress), and it
is planned again on the server once there is a signal. Go plans it only when the planner cannot be reached, for a bike
of your own from place to place, at the ride type's own settings (not transit, a share bike, a loop, a set
distance, or a moved stress slider or load). With no signal, the search finds
Home, Work, favorites and recent places (kept on the phone while signed in, cleared on sign-out) and the downloaded
area's streets and named places. Each updates when the map does.""", 1),
        # The downloaded maps hold no one's data, but Home and favorites are now kept on the phone (#1520).
        ("""Each updates when the map does. Map data only, nothing about you.</li>""",
         """Each updates when the map does. The maps hold map data only, nothing about you.</li>""", 1),
        ("""Favorites are kept with your account only, never on the device or in a log, and are deleted with it;""",
         """Favorites are kept with your account, never in a log, and are deleted with it; while you are signed in a copy is
kept on this phone or computer for searching with no signal, and removed when you sign out;""", 1),
        # The ride weather sheet (#1519).
        ("""<p><strong>Weather.</strong> In Go and Plan, the route's warnings include any National
Weather Service alert in force along it while you would ride it, leaving now (a plan set for another time is
not checked), each with an <strong>NWS notice</strong> link to the
NWS's page for the place, and a rain line such as "Rain expected in about 20 min, near mile 5.0 (8.0 km)." with
<strong>Forecast: Open-Meteo</strong> beside it. Start ride never waits for this.""",
         """<p><strong>Weather.</strong> In Go and Plan, one weather line before Start names the most urgent weather on the
route while you would ride it, such as a thunderstorm, ice, heat, strong gusts or a National Weather Service alert, with
"+2" for two more, or just the temperature at the start when nothing is of note. Until it comes, the route's warnings
show any NWS alert in force along it, each with an <strong>NWS notice</strong> link, and a rain line such as "Rain
expected in about 20 min, near mile 5.0 (8.0 km)." with <strong>Forecast: Open-Meteo</strong> beside it. Leaving now,
or at a plan's start time up to 40 hours ahead (not when the plan's traffic is set to a time of week). The line opens
<strong>Ride weather</strong>: <strong>Leaving</strong> (Now, or any half hour in the next day), the most urgent issue and
what it does to a rider, its figure hour by hour over the ride with the hours past its mark highlighted, when it eases
("Dry until 4:00 PM"), the rest folded under "2 more", the sources, and <strong>Share image</strong>, a picture of the
sheet with no place on it but the route's own name, if it has one, and miles along the route. It gives no go or no-go verdict. Start ride never waits for this.""", 1),
        ("""with no signal it says it needs a connection. The <strong>Settings</strong> gear opens""",
         """with no signal it says it needs a connection. <strong>Weather</strong>, after it, opens <strong>Ride weather</strong> (as
before Start) for the rest of the ride from where you are; it never opens by itself during a ride. The <strong>Settings</strong> gear opens""", 1),
        ("""<strong>Topo lines</strong> (the contour icon), just before the gear, is always there.""",
         """<strong>Topo lines</strong> (the contour icon), before Weather and the gear, is always there.""", 1),
    ],
    "routing": [
        ("""(a plan set for another time is not checked
before Start)""",
         """(before Start, a plan's own start time up to 40 hours ahead)""", 1),
        ("""0.1 in [2.5 mm] or more in 15 minutes is heavy.</li>""",
         """0.1 in [2.5 mm] or more in 15 minutes is heavy. The <strong>Ride weather</strong> sheet asks for each route
shown, and again every 10 minutes while it shows, for up to 10 points along it rounded the same way, and gets their hours from the day before to two days ahead:
Open-Meteo's temperature, dew point, wind and gusts, rain and its chance, snow depth, weather code and visibility, and,
for at most 6 of them, the NWS's forecast Wet Bulb Globe Temperature and chance of thunder (its 2.5 km gridded
forecast); where the NWS does not answer, the heat line says it is not available rather than guessing. The same 2
minutes in memory, nothing logged or written.</li>""", 1),
    ],
}


def apply(name: str, html: str) -> str:
    if common.RELEASE < (0, 34, 0):
        return html
    for old, new, n in FIXES.get(name, []):
        assert html.count(old) == n, (name, old[:60], html.count(old))
        html = html.replace(old, new)
    return html
